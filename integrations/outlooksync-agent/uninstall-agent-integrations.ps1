[CmdletBinding(SupportsShouldProcess = $true)]
param([string]$StateRoot)

$ErrorActionPreference = "Stop"
$localAppDataPath = [Environment]::GetFolderPath("LocalApplicationData")
if (-not $StateRoot) { $StateRoot = Join-Path $localAppDataPath "OutlookSync\agent-integrations" }
$statePath = [IO.Path]::GetFullPath($StateRoot)
$manifestPath = Join-Path $statePath "install-manifest.json"
if (-not (Test-Path -LiteralPath $manifestPath)) { throw "Installation manifest was not found." }
$manifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
$results = @()

function Get-FileDigest([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $null }
    $stream = [IO.File]::OpenRead($Path)
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($sha.ComputeHash($stream))).Replace("-", "") } finally { $sha.Dispose(); $stream.Dispose() }
}

function Get-RelativeFilePath([string]$Base, [string]$Full) {
    $baseUri = New-Object Uri(($Base.TrimEnd("\") + "\"))
    $fullUri = New-Object Uri($Full)
    return [Uri]::UnescapeDataString($baseUri.MakeRelativeUri($fullUri).ToString()).Replace("/", "\")
}

function Get-TreeDigest([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return "" }
    $entries = Get-ChildItem -LiteralPath $Path -File -Recurse | Sort-Object FullName | ForEach-Object {
        "$(Get-RelativeFilePath $Path $_.FullName)=$(Get-FileDigest $_.FullName)"
    }
    $bytes = [Text.Encoding]::UTF8.GetBytes(($entries -join "`n"))
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($sha.ComputeHash($bytes))).Replace("-", "") } finally { $sha.Dispose() }
}

foreach ($target in $manifest.targets) {
    $status = "unchanged"
    if ((Get-TreeDigest $target.skill_path) -ne $target.skill_hash) {
        $status = "skill_changed_since_install; left_in_place"
    } elseif ($PSCmdlet.ShouldProcess($target.skill_path, "Uninstall OutlookSync Skill")) {
        if (Test-Path -LiteralPath $target.skill_path) { Remove-Item -LiteralPath $target.skill_path -Recurse -Force }
        if ($target.skill_backup -and (Test-Path -LiteralPath $target.skill_backup)) {
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target.skill_path) | Out-Null
            Copy-Item -LiteralPath $target.skill_backup -Destination $target.skill_path -Recurse
        }
        $status = "skill_restored"
    }
    if ($target.config -and $target.config.path -and $target.config.hash) {
        $currentHash = Get-FileDigest $target.config.path
        if ($currentHash -ne $target.config.hash) {
            $status = "config_changed_since_install; left_in_place"
        } elseif ($PSCmdlet.ShouldProcess($target.config.path, "Restore Agent configuration")) {
            if ($target.config.backup -and (Test-Path -LiteralPath $target.config.backup)) {
                Copy-Item -LiteralPath $target.config.backup -Destination $target.config.path -Force
            } else {
                Remove-Item -LiteralPath $target.config.path -Force
            }
            $status = "skill_and_config_restored"
        }
    }
    $results += [pscustomobject]@{ agent = $target.agent; status = $status }
}
$results | ConvertTo-Json -Depth 5
