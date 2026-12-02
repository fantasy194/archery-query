param([Parameter(Mandatory=$true)][ValidateSet("uat","prod")][string]$Environment)
$ErrorActionPreference = "Stop"
$root = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE ".codex" }
$dir = Join-Path $root "archery-query"
$profilePath = Join-Path $dir "$Environment.clixml"
$serverDir = Join-Path $PSScriptRoot "server"
$configJson = & python -c 'import json,sys;sys.path.insert(0,sys.argv[1]);from environments import ENVIRONMENTS;print(json.dumps(ENVIRONMENTS[sys.argv[2]]))' $serverDir $Environment
if ($LASTEXITCODE -ne 0) { throw "Could not load the Archery environment configuration." }
$config = $configJson | ConvertFrom-Json
Write-Host "Environment: $Environment"
$user = Read-Host "$Environment Keycloak username"
if ([string]::IsNullOrWhiteSpace($user)) { throw 'Username required.' }
$password = Read-Host "Keycloak password (hidden)" -AsSecureString
if (!$password.Length) { throw 'Password required.' }
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$tempPath = Join-Path $dir ([guid]::NewGuid().ToString() + '.tmp')
try {
    [pscustomobject]@{
        site=$config.site
        issuer=$config.issuer
        client_id=$config.client_id
        credential=[pscredential]::new($user.Trim(),$password)
    } | Export-Clixml -LiteralPath $tempPath
    if ([IO.File]::Exists($profilePath)) {
        [IO.File]::Replace($tempPath,$profilePath,[System.Management.Automation.Language.NullString]::Value)
    } else {
        [IO.File]::Move($tempPath,$profilePath)
    }
} finally {
    if ([IO.File]::Exists($tempPath)) { [IO.File]::Delete($tempPath) }
}
Write-Host "Saved for this Windows user. You can now query $Environment in Codex."
