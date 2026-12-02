"""Native Codex settings. Passwords are submitted through the settings App."""
from threading import RLock

from profile_store import ArcheryError

_lock = RLock()
FIELDS = {
    "site": ("Archery 地址", "Archery 的 HTTPS 地址。更改地址会清除已保存的密码。"),
    "issuer": ("Keycloak Realm 地址", "输入当前环境的 Keycloak Realm HTTPS 地址。更改地址会清除已保存的密码。"),
    "username": ("Keycloak 用户名", "用于登录此环境的用户账号。更改账号会清除已保存的密码。"),
    "client_id": ("Client ID", "默认为 archery，通常无需修改。"),
}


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
            items = []
            for name, (title, description) in FIELDS.items():
                key = env + "__" + name
                properties[key] = {"type": "string", "title": title, "description": description}
                values[key] = profile.get(name) or ("archery" if name == "client_id" else "")
                items.append({"kind": "property", "property": key})
            status = "已设置" if profile.get("has_password") else "未设置"
            issuer = profile.get("issuer", "").rstrip("/")
            description = "密码" + status
            if issuer:
                description += "。设置或修改 Keycloak 密码：" + issuer + "/account/"
            items.append({"kind": "tool", "tool": "configure_password__" + env, "description": description})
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
        if not sep or environment not in ("uat", "prod") or field not in FIELDS:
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
