"""List Mongo collections exposed by the authenticated Archery schema API."""
import argparse
import json
import os
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def collect(origin, token, database=None, *, list_databases=False, project=None):
    parts = urlsplit(origin)
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None
            or parts.path not in ("", "/") or parts.query or parts.fragment):
        raise ValueError("Expected a configured HTTPS origin")
    opener = build_opener(NoRedirect())

    def api(path, payload=None):
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        data = None if payload is None else json.dumps(payload).encode()
        req = Request(origin.rstrip("/") + path, data=data, headers=headers)
        with opener.open(req, timeout=25) as response:
            result = json.load(response)
        if result.get("status") != 0 or result.get("code") != "OK":
            raise ValueError("Archery returned " + str(result.get("code", "unknown")))
        return result

    scope = api("/api/v1/query/scope/")
    def normalize(name):
        return "".join(char for char in name.casefold() if char.isalnum())

    instances = [
        i["instance_name"] for i in scope["instances"]
        if (list_databases or i["db_type"] == "mongo")
        and (not project or normalize(project) in normalize(i["instance_name"]))
    ]
    for name in instances:
        def schema(kind, **fields):
            return api("/api/v1/query/schema/", {"instance_name": name, "resource_type": kind, **fields})

        databases = schema("database")
        visible = databases["result"]
        yield {"instance": name, "databases": visible, "filtered": databases["filtered_by_privilege"]}
        if list_databases:
            continue
        for db in visible:
            if database and database != db:
                continue
            tables = schema("table", db_name=db)
            yield {"instance": name, "database": db, "collections": tables["result"],
                   "filtered": tables["filtered_by_privilege"]}
    if not instances:
        yield {("matching_instances" if list_databases else "visible_mongo_instances"): []}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env", required=True, choices=["prod", "uat"])
    parser.add_argument("--database")
    parser.add_argument("--list-databases", action="store_true", help="List databases across matching instances of all engine types")
    parser.add_argument("--project", help="Match instance names ignoring case and separators")
    args = parser.parse_args()
    if args.database and args.list_databases:
        parser.error("--database selects a database for collection listing")
    root = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    config = root / "skills/archery-query/references/environments.json"
    var = "ARCHERY_" + args.env.upper() + "_ACCESS_TOKEN"
    token = os.environ.get(var)
    if not token:
        print(f"{var} is not configured; no HTTP request sent.", file=sys.stderr)
        return 1
    try:
        origin = json.loads(config.read_text(encoding="utf-8-sig"))[args.env]
        for row in collect(origin, token, args.database, list_databases=args.list_databases, project=args.project):
            print(json.dumps(row, ensure_ascii=False), flush=True)
    except HTTPError as exc:
        print(f"Archery HTTP {exc.code}. Check user authentication and query permissions. "
              f"User bearer token source: {var}.", file=sys.stderr)
        return 1
    except (ValueError, OSError, URLError, KeyError) as exc:
        print(f"Could not finish schema lookup: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
