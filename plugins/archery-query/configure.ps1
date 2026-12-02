param([Parameter(Mandatory=$true)][ValidateSet("uat","prod")][string]$Environment,
      [string]$ArcheryOrigin, [string]$Issuer, [ValidateNotNullOrEmpty()][string]$ClientId = 'archery')
$ErrorActionPreference = "Stop"
$root = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE ".codex" }
$dir = Join-Path $root "archery-query"
$origins = Join-Path $root "skills/archery-query/references/environments.json"
$profile = Join-Path $dir "$Environment.clixml"
if (Test-Path -LiteralPath $profile) {
    $previous = Import-Clixml -LiteralPath $profile
    if (!$ArcheryOrigin) { $ArcheryOrigin = $previous.site }
    if (!$Issuer) { $Issuer = $previous.issuer }
    if (!$PSBoundParameters.ContainsKey('ClientId') -and $previous.client_id) { $ClientId = $previous.client_id }
}
if (!$ArcheryOrigin -and (Test-Path -LiteralPath $origins)) {
    $ArcheryOrigin = (Get-Content -Raw -LiteralPath $origins | ConvertFrom-Json).$Environment
}
$realms = Join-Path $dir "issuers.json"
if (!$Issuer -and (Test-Path -LiteralPath $realms)) {
    $Issuer = (Get-Content -Raw -LiteralPath $realms | ConvertFrom-Json).$Environment
}
if (!$ArcheryOrigin) { $ArcheryOrigin = Read-Host "$Environment Archery HTTPS origin" }
if (!$Issuer) { $Issuer = Read-Host "$Environment Keycloak issuer (https://host/realms/realm)" }
$site = [uri]$ArcheryOrigin
$idp = [uri]$Issuer
if ($site.Scheme -ne 'https' -or $site.AbsolutePath -ne '/' -or $site.UserInfo -or $site.Query -or $site.Fragment -or
    $idp.Scheme -ne 'https' -or $idp.UserInfo -or $idp.Query -or $idp.Fragment -or $idp.AbsolutePath.TrimEnd('/') -notmatch '^/realms/[A-Za-z0-9._-]+$') { throw 'Invalid HTTPS origin or Keycloak realm issuer.' }
$Issuer = $idp.AbsoluteUri.TrimEnd('/')
Write-Host "Environment: $Environment"
Write-Host "Client ID: $ClientId (usually no change needed; override with -ClientId only if your deployment requires it)."
Write-Host "Archery: $($site.GetLeftPart([UriPartial]::Authority))"
Write-Host "Set or change your Keycloak password under Account security / Signing in:"
Write-Host "$Issuer/account/"
$user = Read-Host "$Environment Keycloak username"
if ([string]::IsNullOrWhiteSpace($user)) { throw 'Username required.' }
$password = Read-Host "Keycloak password (hidden)" -AsSecureString
if (!$password.Length) { throw 'Password required.' }
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$tmp = Join-Path $dir ([guid]::NewGuid().ToString() + '.tmp')
try {
    [pscustomobject]@{site=$site.GetLeftPart([UriPartial]::Authority);issuer=$Issuer;client_id=$ClientId;credential=[pscredential]::new($user.Trim(),$password)} | Export-Clixml -LiteralPath $tmp
    if ([IO.File]::Exists($profile)) { [IO.File]::Replace($tmp,$profile,[System.Management.Automation.Language.NullString]::Value) } else { [IO.File]::Move($tmp,$profile) }
} finally { if ([IO.File]::Exists($tmp)) { [IO.File]::Delete($tmp) } }
Write-Host "Saved for this Windows user. You can now query $Environment in Codex."
