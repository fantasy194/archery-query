param(
    [Parameter(Mandatory=$true)][ValidateSet("Get","Load","Save")][string]$Mode,
    [Parameter(Mandatory=$true)][string]$ProfilePath
)
$ErrorActionPreference = "Stop"
[Console]::InputEncoding = [Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$incoming = [Console]::In.ReadToEnd() | ConvertFrom-Json

function Read-Profile {
    $current = @{site=""; issuer=""; username=""; client_id="archery"; password=$null}
    if ([IO.File]::Exists($ProfilePath)) {
        $p = Import-Clixml -LiteralPath $ProfilePath
        foreach ($name in @("site", "issuer", "client_id", "username", "password")) {
            if ($null -ne $p.$name) { $current[$name] = $p.$name }
        }
        if ($p.credential) {
            if (!$current.username) { $current.username = $p.credential.UserName }
            if (!$current.password) { $current.password = $p.credential.Password }
        }
    }
    if (!$current.client_id) { $current.client_id = "archery" }
    return $current
}

$lock = $null
$temp = $null
try {
    if ($Mode -eq "Save") {
        $dir = [IO.Path]::GetDirectoryName($ProfilePath)
        [IO.Directory]::CreateDirectory($dir) | Out-Null
        for ($attempt = 0; $attempt -lt 50; $attempt++) {
            try {
                $lock = [IO.File]::Open($ProfilePath + ".lock", [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
                break
            } catch [IO.IOException] { Start-Sleep -Milliseconds 100 }
        }
        if (!$lock) { throw "Could not acquire the profile lock." }
        if ($null -ne $incoming.expected_revision) {
            $revision = if ([IO.File]::Exists($ProfilePath)) {
                $hasher = [Security.Cryptography.SHA256]::Create()
                try {
                    [BitConverter]::ToString($hasher.ComputeHash([IO.File]::ReadAllBytes($ProfilePath))).Replace("-", "").ToLowerInvariant()
                } finally { $hasher.Dispose() }
            } else { "missing" }
            if ($revision -cne $incoming.expected_revision) {
                @{error="PROFILE_CHANGED"} | ConvertTo-Json -Compress
                exit 0
            }
        }
    }
    $current = Read-Profile
    if ($Mode -eq "Save") {
        foreach ($name in @("site", "issuer")) {
            if (!$current[$name] -and $incoming.defaults.$name) { $current[$name] = $incoming.defaults.$name }
        }
        $changes = $incoming.changes
        foreach ($name in @("site", "issuer", "username")) {
            if (($changes.PSObject.Properties.Name -contains $name) -and
                ![string]::Equals([string]$current[$name], [string]$changes.$name, [StringComparison]::Ordinal)) {
                $current.password = $null
            }
        }
        foreach ($name in @("site", "issuer", "username", "client_id")) {
            if ($changes.PSObject.Properties.Name -contains $name) { $current[$name] = $changes.$name }
        }
        if (($changes.PSObject.Properties.Name -contains "password") -and $changes.password) {
            $secured = [Security.SecureString]::new()
            foreach ($character in $changes.password.ToCharArray()) { $secured.AppendChar($character) }
            $secured.MakeReadOnly()
            $current.password = $secured
        }
        $temp = [IO.Path]::Combine([IO.Path]::GetDirectoryName($ProfilePath), [guid]::NewGuid().ToString() + ".tmp")
        [pscustomobject]$current | Export-Clixml -LiteralPath $temp
        if ([IO.File]::Exists($ProfilePath)) {
            [IO.File]::Replace($temp, $ProfilePath, [System.Management.Automation.Language.NullString]::Value)
        } else {
            [IO.File]::Move($temp, $ProfilePath)
        }
        $temp = $null
    }
    $result = @{
        site = $current.site
        issuer = $current.issuer
        username = $current.username
        client_id = $current.client_id
        has_password = [bool]($current.password -and $current.password.Length)
    }
    if ($Mode -eq "Load" -and $result.has_password) {
        $result.password = [pscredential]::new("profile", $current.password).GetNetworkCredential().Password
    }
    $result | ConvertTo-Json -Compress
} finally {
    if ($temp -and [IO.File]::Exists($temp)) { [IO.File]::Delete($temp) }
    if ($lock) { $lock.Dispose() }
}
