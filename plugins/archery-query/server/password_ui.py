"""Password entry through an MCP App with one-use encrypted submissions."""
import base64
import binascii
import os
from pathlib import Path
import secrets
import threading
import time

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import profile_store
from environments import ENVIRONMENTS
from profile_store import ArcheryError


URI = "ui://archery-query/password.html"
MIME = "text/html;profile=mcp-app"
TTL = 300
MAX_SESSIONS = 16
_sessions = {}
_lock = threading.Lock()


def _spec(name, title, properties, required=(), resource=False):
    ui = {"visibility": ["app"]}
    if resource:
        ui["resourceUri"] = URI
    return {
        "name": name, "title": title, "description": title,
        "inputSchema": {"type": "object", "properties": properties,
                        "required": list(required), "additionalProperties": False},
        "_meta": {"ui": ui},
    }


_text = {"type": "string", "minLength": 1, "maxLength": 10000}
TOOLS = {
    **{f"configure_password__{env}": _spec(f"configure_password__{env}",
       f"配置 {env.upper()} 密码", {}, resource=True) for env in ("uat", "prod")},
    "begin_password_save": _spec("begin_password_save", "准备保存密码", {
        "environment": {"type": "string", "enum": ["uat", "prod"]},
        "revision": _text,
    }, ("environment", "revision")),
    "save_password_secure": _spec("save_password_secure", "保存加密密码", {
        "session_id": _text, "encrypted_key": _text, "iv": _text,
        "ciphertext": {"type": "string", "minLength": 1, "maxLength": 22000},
    }, ("session_id", "encrypted_key", "iv", "ciphertext")),
    "open_keycloak_account": _spec("open_keycloak_account", "打开 Keycloak 账号管理", {
        "environment": {"type": "string", "enum": ["uat", "prod"]},
    }, ("environment",)),
}


def resource_list():
    return {"resources": [{"uri": URI, "name": "Archery Password", "mimeType": MIME,
                           "_meta": {"ui": {"csp": {"connectDomains": [], "resourceDomains": []}}}}]}


def resource():
    return {"contents": [{"uri": URI, "mimeType": MIME,
                          "text": (Path(__file__).parent / "assets" / "password.html").read_text(encoding="utf-8"),
                          "_meta": {"ui": {"csp": {"connectDomains": [], "resourceDomains": []}}}}]}


def _result(value):
    return {"content": [], "structuredContent": value}


def _decode(value, length):
    if not isinstance(value, str) or len(value) > length * 2:
        raise ValueError("invalid ciphertext")
    data = base64.b64decode(value, validate=True)
    if len(data) > length:
        raise ValueError("invalid ciphertext")
    return data


def _begin(environment, revision):
    if environment not in ("uat", "prod") or not isinstance(revision, str):
        raise ArcheryError("环境或配置版本无效，请重新打开密码设置。")
    if profile_store.profile_revision(environment) != revision:
        raise ArcheryError("环境配置已改变，请重新打开密码设置。")
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    identifier = secrets.token_urlsafe(32)
    now = time.monotonic()
    with _lock:
        for key in [key for key, value in _sessions.items() if value["expires"] <= now]:
            del _sessions[key]
        if len(_sessions) >= MAX_SESSIONS:
            raise ArcheryError("密码设置窗口过多，请稍后再试。")
        _sessions[identifier] = {"key": private_key, "expires": now + TTL,
                                 "environment": environment, "revision": revision}
    return {"session_id": identifier, "public_key_spki": base64.b64encode(public_key).decode("ascii")}


def _save(session_id, encrypted_key, iv, ciphertext):
    if not isinstance(session_id, str) or len(session_id) > 128:
        raise ArcheryError("密码设置会话无效，请重新打开设置。")
    with _lock:
        session = _sessions.pop(session_id, None)
    if not session or session["expires"] <= time.monotonic():
        raise ArcheryError("密码设置会话已过期或已使用，请重试。")
    try:
        wrapped = _decode(encrypted_key, 256)
        nonce = _decode(iv, 12)
        encrypted = _decode(ciphertext, 16384 + 16)
        if len(wrapped) != 256 or len(nonce) != 12 or len(encrypted) < 17:
            raise ValueError("invalid ciphertext")
        key = session["key"].decrypt(wrapped, padding.OAEP(
            mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
        if len(key) != 32:
            raise ValueError("invalid key")
        password = AESGCM(key).decrypt(nonce, encrypted, session_id.encode("utf-8")).decode("utf-8")
        if not password or len(password) > 4096:
            raise ValueError("invalid password")
    except (ValueError, TypeError, UnicodeError, binascii.Error, OverflowError):
        raise ArcheryError("密码提交无效，请重新输入。") from None
    except Exception:
        raise ArcheryError("密码提交无效，请重新输入。") from None
    profile_store.save_settings(session["environment"], {"password": password},
                                expected_revision=session["revision"])
    return {"saved": True, "environment": session["environment"]}


def call(name, arguments):
    try:
        if not isinstance(arguments, dict) or name not in TOOLS:
            raise ArcheryError("密码设置请求无效。")
        schema = TOOLS[name]["inputSchema"]
        if set(arguments) - set(schema["properties"]) or set(schema["required"]) - set(arguments):
            raise ArcheryError("密码设置请求无效。")
        if name.startswith("configure_password__"):
            environment = name.removeprefix("configure_password__")
            return _result({"action": "set_password", "environment": environment,
                            "revision": profile_store.profile_revision(environment)})
        if name == "begin_password_save":
            return _result(_begin(arguments["environment"], arguments["revision"]))
        if name == "save_password_secure":
            return _result(_save(**arguments))
        if name == "open_keycloak_account":
            environment = arguments["environment"]
            if environment not in ("uat", "prod"):
                raise ArcheryError("环境无效，请重新打开密码设置。")
            try:
                os.startfile(ENVIRONMENTS[environment]["issuer"].rstrip("/") + "/account/")
            except (AttributeError, OSError):
                raise ArcheryError("无法打开系统浏览器，请检查默认浏览器设置。") from None
            return _result({"opened": True})
        raise ArcheryError("密码设置请求无效。")
    except ArcheryError as exc:
        return {"isError": True, "content": [{"type": "text", "text": str(exc)}]}
