"""Read the current Windows user's DPAPI-protected, environment-specific profile."""
import json
import os
import subprocess
from pathlib import Path


class ArcheryError(Exception):
    pass


def profile_path(env):
    if env not in ("uat", "prod"):
        raise ArcheryError("Environment must be uat or prod.")
    root = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    return root / "archery-query" / (env + ".clixml")


def load_profile(path):
    if not path.is_file():
        raise ArcheryError(f"Configure {path.stem} with the plugin's configure.ps1 first.")
    command = (
        "$ErrorActionPreference='Stop';"
        "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false);"
        "$p=Import-Clixml -LiteralPath $env:ARCHERY_PROFILE_PATH;"
        "@{site=$p.site;issuer=$p.issuer;username=$p.credential.UserName;"
        "password=$p.credential.GetNetworkCredential().Password}|ConvertTo-Json -Compress"
    )
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
        env=dict(os.environ, ARCHERY_PROFILE_PATH=str(path)),
        capture_output=True, encoding="utf-8", timeout=20,
    )
    if result.returncode:
        raise ArcheryError("Could not open the profile for the current Windows user.")
    return json.loads(result.stdout)
