"""Store per-environment profiles using Windows user-bound DPAPI encryption."""
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from environments import ENVIRONMENTS


class ArcheryError(Exception):
    pass


def profile_path(env):
    if env not in ("uat", "prod"):
        raise ArcheryError("Environment must be uat or prod.")
    root = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    return root / "archery-query" / (env + ".clixml")


def _run_store(mode, path, changes=None):
    script = Path(__file__).with_name("profile_store.ps1")
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-File", str(script),
             "-Mode", mode, "-ProfilePath", str(path)],
            input=json.dumps(changes or {}, ensure_ascii=False),
            capture_output=True, encoding="utf-8", timeout=20,
        )
        if result.returncode:
            raise ArcheryError("Could not access the local profile for the current Windows user.")
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise ArcheryError("Could not access the local profile for the current Windows user.") from exc


def _validated_url(value, *, issuer=False):
    if not value:
        return ""
    try:
        if any(ord(char) < 33 for char in value):
            raise ValueError
        parsed = urlsplit(value)
        path = parsed.path.rstrip("/")
        valid_path = bool(re.fullmatch(r"/realms/[A-Za-z0-9._-]+", path)) if issuer else not path
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                or parsed.password is not None or parsed.query or parsed.fragment or not valid_path):
            raise ValueError
        parsed.port
    except ValueError as exc:
        raise ArcheryError("Use an HTTPS Archery origin or a Keycloak realm URL.") from exc
    return value.rstrip("/")


def _environment_defaults(env):
    try:
        return ENVIRONMENTS[env].copy()
    except KeyError as exc:
        raise ArcheryError("Environment must be uat or prod.") from exc


def _matches_destination(values, expected):
    try:
        return all(
            _validated_url(values.get(name, ""), issuer=name == "issuer") == expected[name]
            for name in ("site", "issuer")
        )
    except ArcheryError:
        return False


def settings_values(env):
    path = profile_path(env)
    defaults = _environment_defaults(env)
    values = (_run_store("Get", path) if path.is_file()
              else {"site": "", "issuer": "", "username": "", "has_password": False})
    if not _matches_destination(values, defaults):
        values["has_password"] = False
    values.update(defaults)
    return values


def profile_revision(env):
    path = profile_path(env)
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except FileNotFoundError:
        return "missing"


def save_settings(env, changes, expected_revision=None):
    if not isinstance(changes, dict):
        raise ArcheryError("Invalid settings.")
    allowed = {"username", "password"}
    if set(changes) - allowed or any(not isinstance(value, str) for value in changes.values()):
        raise ArcheryError("Invalid settings.")
    changes = changes.copy()
    if "username" in changes:
        changes["username"] = changes["username"].strip()
    if "password" in changes and not changes["password"]:
        del changes["password"]
    changes.update(_environment_defaults(env))
    result = _run_store("Save", profile_path(env), {
        "changes": changes, "expected_revision": expected_revision,
    })
    if result.get("error") == "PROFILE_CHANGED":
        raise ArcheryError("Profile changed while settings were open. Reopen the password form and try again.")
    return result


def load_profile(path):
    if not path.is_file():
        raise ArcheryError("Configure this environment in the Archery plugin settings first.")
    profile = _run_store("Load", path)
    defaults = _environment_defaults(path.stem)
    if not _matches_destination(profile, defaults):
        raise ArcheryError("The saved password belongs to a different destination. Set it again in plugin settings.")
    if not all(profile.get(name) for name in ("username", "password")):
        raise ArcheryError("Complete the Keycloak username and password in plugin settings.")
    profile.update(defaults)
    return profile
