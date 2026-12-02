"""Local stdio MCP server. RPC messages and credentials are never logged."""
import json
import re
import subprocess
import sys

import jsonschema
import requests

from archery_client import Archery
from profile_store import ArcheryError, load_profile, profile_path
import settings
import password_ui


def string(description):
    return {"type": "string", "minLength": 1, "description": description}


def tool(name, description, fields, required):
    return {
        "name": name, "description": description,
        "inputSchema": {"type": "object", "properties": {
            "environment": {"type": "string", "enum": ["uat", "prod"]}, **fields},
            "required": ["environment", *required], "additionalProperties": False},
    }


instance = string("Exact registered Archery instance name")
database = string("Database name")
TOOLS = {item["name"]: item for item in (
    tool("archery_instances", "List instances visible to the user; optionally filter by project.", {
        "project": string("Instance-name substring, ignoring case and separators; RPT means Rate Parity")
    }, []),
    tool("archery_schema", "List visible databases, tables (including Mongo collections), or columns.", {
        "instance_name": instance, "resource_type": {"enum": ["database", "table", "column"]},
        "db_name": database, "tb_name": string("Table or collection name"),
        "schema_name": string("Optional schema for engines with separate namespaces")
    }, ["instance_name", "resource_type"]),
    tool("archery_query", "Run a single SELECT using Archery's audited query API; return columns, rows and metadata.", {
        "instance_name": instance, "db_name": database, "sql_content": string("Single SELECT statement"),
        "limit_num": {"type": "integer", "minimum": 1, "maximum": 1000, "default": 50},
        "schema_name": string("Optional schema")
    }, ["instance_name", "db_name", "sql_content"]),
)}


SETTINGS_TOOLS = [
    {"name": "settings_read", "title": "读取 Archery 设置", "description": "Read native settings.",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
     "outputSchema": {"type": "object", "properties": {
         "schema": {"type": "object"}, "values": {"type": "object"}, "layout": {"type": "array"}
     }, "required": ["schema", "values", "layout"]},
     "_meta": {"ui": {"visibility": ["app"]}}},
    {"name": "settings_update", "title": "保存 Archery 设置", "description": "Save non-secret settings.",
     "inputSchema": {"type": "object", "properties": {
         "set": {"type": "object", "additionalProperties": {"type": "string"}}
     }, "required": ["set"], "additionalProperties": False},
     "outputSchema": {"type": "object", "properties": {"values": {"type": "object"}}, "required": ["values"]},
     "_meta": {"ui": {"visibility": ["app"]}}},
]
SETTINGS_EXTENSION = {"readTool": "settings_read", "updateTool": "settings_update"}

clients = {}


def call(name, args):
    if name not in TOOLS:
        raise ArcheryError("Unknown tool.")
    if not jsonschema.Draft202012Validator(TOOLS[name]["inputSchema"]).is_valid(args):
        raise ArcheryError("Invalid tool arguments. Check the tool's input schema.")
    env = args["environment"]
    payload = {k: v for k, v in args.items() if k != "environment"}
    if name == "archery_schema":
        if payload["resource_type"] in ("table", "column") and not payload.get("db_name"):
            raise ArcheryError("db_name is required for tables and columns.")
        if payload["resource_type"] == "column" and not payload.get("tb_name"):
            raise ArcheryError("tb_name is required for columns.")
    if name == "archery_query":
        sql = payload["sql_content"].strip().removesuffix(";").rstrip()
        if not re.match(r"^SELECT\b", sql, re.I) or ";" in sql:
            raise ArcheryError("Use a single SELECT; query permissions and SQL checks are enforced by Archery.")
        payload.setdefault("limit_num", 50)
    path = profile_path(env)
    if not path.is_file():
        raise ArcheryError(f"请在 Codex 的 Archery 插件设置中配置 {env} 环境。")
    stamp = path.stat().st_mtime_ns
    cached = clients.get(env)
    if not cached or cached[0] != stamp:
        if cached:
            cached[1].session.close()
        profile = load_profile(path)
        client = Archery(profile["site"], profile["issuer"])
        clients[env] = (stamp, client)
        # Discard the decrypted configuration after this call.
        client.login(profile)
    else:
        client = cached[1]
    endpoint = {"archery_instances": "scope/", "archery_schema": "schema/", "archery_query": ""}[name]
    result = client.api(endpoint, None if name == "archery_instances" else payload, lambda: load_profile(path))
    if name == "archery_instances":
        def normalized(value):
            return "".join(c for c in value.casefold() if c.isalnum())

        project = normalized(payload.get("project", ""))
        aliases = ("rpt", "rateparity") if project in ("rpt", "rateparity") else (project,)
        return {"instances": [{"instance_name": i["instance_name"], "db_type": i["db_type"]}
                              for i in result["instances"]
                              if any(a in normalized(i["instance_name"]) for a in aliases)]}
    return result


def handle(msg):
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid request"}}
    if "id" not in msg:
        return None
    reply = {"jsonrpc": "2.0", "id": msg["id"]}
    params = msg.get("params", {})
    method = msg.get("method")
    if method == "initialize":
        supported = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
        version = params.get("protocolVersion")
        result = {"protocolVersion": version if version in supported else supported[-1],
                  "capabilities": {"tools": {}, "resources": {}, "experimental": {"openai/settings": SETTINGS_EXTENSION, "io.modelcontextprotocol/ui": {}}}, "serverInfo": {"name": "archery-query", "version": "1.3.0"}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": list(TOOLS.values()) + SETTINGS_TOOLS + list(password_ui.TOOLS.values())}
    elif method == "resources/list":
        result = password_ui.resource_list()
    elif method == "resources/read":
        if params.get("uri") != password_ui.URI:
            return dict(reply, error={"code": -32602, "message": "Unknown resource"})
        result = password_ui.resource()
    elif method == "tools/call":
        try:
            name = params.get("name")
            args = params.get("arguments", {})
            if name in password_ui.TOOLS:
                return dict(reply, result=password_ui.call(name, args))
            if name == "settings_read":
                if args:
                    raise ArcheryError("无效设置参数。")
                value = settings.read()
            elif name == "settings_update":
                if set(args) != {"set"}:
                    raise ArcheryError("无效设置参数。")
                value = settings.update(args["set"])
            else:
                value = call(name, args)
            result = {"content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False)}]}
            if name in ("settings_read", "settings_update"):
                result["structuredContent"] = value
        except ArcheryError as exc:
            result = {"isError": True, "content": [{"type": "text", "text": str(exc)}]}
        except (requests.RequestException, ValueError, KeyError, OSError, subprocess.SubprocessError):
            result = {"isError": True, "content": [{"type": "text", "text": "Archery request or local credential read failed. Check network, profile and API availability."}]}
    else:
        return dict(reply, error={"code": -32601, "message": "Method not found"})
    return dict(reply, result=result)


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    for line in sys.stdin:
        try:
            response = handle(json.loads(line))
        except (ValueError, TypeError, AttributeError):
            response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid request"}}
        if response is not None:
            print(json.dumps(response, ensure_ascii=False), flush=True)
