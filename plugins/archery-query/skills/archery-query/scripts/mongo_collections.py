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


def collect(origin, token, database=None):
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
    instances = [i["instance_name"] for i in scope["instances"] if i["db_type"] == "mongo"]
    for name in instances:
        def schema(kind, **fields):
            return api("/api/v1/query/schema/", {"instance_name": name, "resource_type": kind, **fields})

        databases = schema("database")
        visible = databases["result"]
        yield {"instance": name, "databases": visible, "filtered": databases["filtered_by_privilege"]}
        for db in visible:
            if database and database != db:
                continue
            tables = schema("table", db_name=db)
            yield {"instance": name, "database": db, "collections": tables["result"],
                   "filtered": tables["filtered_by_privilege"]}
    if not instances:
        yield {"visible_mongo_instances": []}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env", required=True, choices=["prod", "uat"])
    parser.add_argument("--database")
    args = parser.parse_args()
    root = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    config = root / "skills/archery-query/references/environments.json"
    var = "ARCHERY_" + args.env.upper() + "_ACCESS_TOKEN"
    try:
        origin = json.loads(config.read_text(encoding="utf-8-sig"))[args.env]
        for row in collect(origin, os.environ.get(var), args.database):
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
