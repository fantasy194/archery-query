"""Native Codex settings. Passwords are submitted through the settings App."""
from threading import RLock

from profile_store import ArcheryError

_lock = RLock()


def settings_values(environment):
    from profile_store import settings_values as load
    return load(environment)


def save_settings(environment, changes):
    from profile_store import save_settings as save
    return save(environment, changes)


def read():
    properties, values, layout = {}, {}, []
    with _lock:
        for env, label in (("uat", "UAT"), ("prod", "PROD")):
            profile = settings_values(env)
            key = env + "__username"
            properties[key] = {"type": "string", "title": "Keycloak 用户名",
                               "description": "更换用户名后需要重新保存密码。"}
            values[key] = profile.get("username") or ""
            status = "密码已设置" if profile.get("has_password") else "密码未设置"
            items = [{"kind": "property", "property": key},
                     {"kind": "tool", "tool": "configure_password__" + env, "description": status}]
            layout.append({"kind": "group", "title": label, "items": items})
    return {"schema": {"type": "object", "properties": properties}, "values": values, "layout": layout}


def update(changes):
    if not isinstance(changes, dict) or not changes:
        raise ArcheryError("没有要保存的设置。")
    grouped = {}
    for key, value in changes.items():
        if not isinstance(key, str) or not isinstance(value, str) or len(value) > 4096:
            raise ArcheryError("设置项无效。")
        environment, sep, field = key.partition("__")
        if not sep or environment not in ("uat", "prod") or field != "username":
            raise ArcheryError("包含未知设置项，请使用密码设置按钮设置密码。")
        if any(ord(char) < 32 for char in value):
            raise ArcheryError("设置不能包含控制字符。")
        grouped.setdefault(environment, {})[field] = value
    with _lock:
        saved = 0
        try:
            for environment, patch in grouped.items():
                save_settings(environment, patch)
                saved += 1
        except Exception:
            if saved:
                raise ArcheryError("部分设置可能已保存，请刷新检查后重试。") from None
            raise
        return {"values": read()["values"]}
