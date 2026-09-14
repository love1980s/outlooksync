[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [string]$Targets = "Codex,Doubao,Antigravity",
    [string]$DoubaoWorkspace,
    [string]$AntigravityWorkspace,
    [string]$McpExecutable,
    [string]$CodexRoot,
    [string]$AntigravityConfig,
    [string]$StateRoot,
    [string]$SourceRoot
)

$ErrorActionPreference = "Stop"
$requestedTargets = @($Targets.Split(",", [StringSplitOptions]::RemoveEmptyEntries) | ForEach-Object { $_.Trim() })
$unknownTargets = @($requestedTargets | Where-Object { $_ -notin @("Codex", "Doubao", "Antigravity") })
if ($unknownTargets.Count) { throw "Unsupported target(s): $($unknownTargets -join ', ')" }
$SourceRoot = if ($SourceRoot) { $SourceRoot } else { $PSScriptRoot }
$userProfilePath = [Environment]::GetFolderPath("UserProfile")
$localAppDataPath = [Environment]::GetFolderPath("LocalApplicationData")
$sourcePath = [IO.Path]::GetFullPath($SourceRoot)
$skillSource = Join-Path $sourcePath "skill\outlook-office"
$clientSource = Join-Path $sourcePath "client"
$repositoryRoot = [IO.Path]::GetFullPath((Join-Path $sourcePath "..\.."))
$versionText = Get-Content -LiteralPath (Join-Path $repositoryRoot "src\version.py") -Raw
$integrationVersion = [regex]::Match($versionText, 'APP_VERSION = "([^"]+)"').Groups[1].Value
if (-not $integrationVersion) { throw "Unable to determine OutlookSync version." }
if (-not (Test-Path -LiteralPath (Join-Path $skillSource "SKILL.md"))) { throw "Skill source is missing." }
if (-not (Test-Path -LiteralPath (Join-Path $clientSource "outlook_client.py"))) { throw "CLI source is missing." }

if (-not $StateRoot) { $StateRoot = Join-Path $localAppDataPath "OutlookSync\agent-integrations" }
$statePath = [IO.Path]::GetFullPath($StateRoot)
$timestamp = Get-Date -Format "yyyyMMdd-HHmmss-fff"
$backupRoot = Join-Path $statePath "backups\$timestamp"
$manifestPath = Join-Path $statePath "install-manifest.json"
$previousManifest = if (Test-Path -LiteralPath $manifestPath) { Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json } else { $null }
$installed = @()
$failures = @()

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
        $relative = Get-RelativeFilePath $Path $_.FullName
        "$relative=$(Get-FileDigest $_.FullName)"
    }
    $bytes = [Text.Encoding]::UTF8.GetBytes(($entries -join "`n"))
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($sha.ComputeHash($bytes))).Replace("-", "") } finally { $sha.Dispose() }
}

function Get-DesiredSkillDigest {
    $entries = @()
    $entries += Get-ChildItem -LiteralPath $skillSource -File -Recurse | ForEach-Object {
        "$(Get-RelativeFilePath $skillSource $_.FullName)=$(Get-FileDigest $_.FullName)"
    }
    $entries += Get-ChildItem -LiteralPath $clientSource -File -Recurse | ForEach-Object {
        "client\$(Get-RelativeFilePath $clientSource $_.FullName)=$(Get-FileDigest $_.FullName)"
    }
    $bytes = [Text.Encoding]::UTF8.GetBytes((($entries | Sort-Object) -join "`n"))
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($sha.ComputeHash($bytes))).Replace("-", "") } finally { $sha.Dispose() }
}

function Install-OutlookSkill([string]$Agent, [string]$Destination) {
    $destinationPath = [IO.Path]::GetFullPath($Destination)
    $backupPath = Join-Path $backupRoot "$Agent\outlook-office"
    $desiredHash = Get-DesiredSkillDigest
    if ((Get-TreeDigest $destinationPath) -eq $desiredHash) {
        return [pscustomobject]@{ agent = $Agent; skill_path = $destinationPath; skill_backup = $null; skill_hash = $desiredHash; unchanged = $true }
    }
    if (-not $PSCmdlet.ShouldProcess($destinationPath, "Install OutlookSync Skill $integrationVersion")) {
        return [pscustomobject]@{ agent = $Agent; skill_path = $destinationPath; what_if = $true }
    }
    $skillBackup = $null
    if (Test-Path -LiteralPath $destinationPath) {
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $backupPath) | Out-Null
        Copy-Item -LiteralPath $destinationPath -Destination $backupPath -Recurse
        $skillBackup = $backupPath
        Remove-Item -LiteralPath $destinationPath -Recurse -Force
    }
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $destinationPath) | Out-Null
    Copy-Item -LiteralPath $skillSource -Destination $destinationPath -Recurse
    Copy-Item -LiteralPath $clientSource -Destination (Join-Path $destinationPath "client") -Recurse
    return [pscustomobject]@{
        agent = $Agent
        skill_path = $destinationPath
        skill_backup = $skillBackup
        skill_hash = Get-TreeDigest $destinationPath
    }
}

function Backup-Config([string]$Agent, [string]$ConfigPath) {
    $backup = Join-Path $backupRoot "$Agent\config.backup"
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $backup) | Out-Null
    if (Test-Path -LiteralPath $ConfigPath) {
        Copy-Item -LiteralPath $ConfigPath -Destination $backup
        return $backup
    }
    New-Item -ItemType File -Path ($backup + ".missing") | Out-Null
    return $null
}

function Set-CodexMcp([string]$ConfigPath, [string]$Executable) {
    $path = [IO.Path]::GetFullPath($ConfigPath)
    $escaped = $Executable.Replace("'", "''")
    $block = "[mcp_servers.outlooksync]`r`ncommand = '$escaped'`r`nargs = [`"--mcp`"]`r`n"
    $current = if (Test-Path -LiteralPath $path) { Get-Content -LiteralPath $path -Raw } else { "" }
    $pattern = '(?ms)^\[mcp_servers\.outlooksync\]\r?\n.*?(?=^\[|\z)'
    $existing = [regex]::Match($current, $pattern).Value
    if ($existing -and $existing.Contains("command = '$escaped'") -and $existing -match '(?m)^args\s*=\s*\[\s*"--mcp"\s*\]\s*$') {
        return [pscustomobject]@{ path = $path; backup = $null; hash = Get-FileDigest $path; unchanged = $true }
    }
    $updated = if ([regex]::IsMatch($current, $pattern)) {
        [regex]::Replace($current, $pattern, $block + "`r`n", 1)
    } else {
        $current.TrimEnd() + "`r`n`r`n" + $block
    }
    if ($updated -eq $current) { return [pscustomobject]@{ path = $path; backup = $null; hash = Get-FileDigest $path } }
    if (-not $PSCmdlet.ShouldProcess($path, "Configure OutlookSync MCP for Codex")) { return [pscustomobject]@{ path = $path; what_if = $true } }
    $backup = Backup-Config "Codex" $path
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $path) | Out-Null
    Set-Content -LiteralPath $path -Value $updated -Encoding UTF8 -NoNewline
    return [pscustomobject]@{ path = $path; backup = $backup; hash = Get-FileDigest $path }
}

function Set-AntigravityMcp([string]$ConfigPath, [string]$Executable) {
    $path = [IO.Path]::GetFullPath($ConfigPath)
    $document = if (Test-Path -LiteralPath $path) {
        Get-Content -LiteralPath $path -Raw | ConvertFrom-Json
    } else { [pscustomobject]@{} }
    if (-not $document.mcpServers) { $document | Add-Member -NotePropertyName mcpServers -NotePropertyValue ([pscustomobject]@{}) }
    $server = [pscustomobject]@{ command = $Executable; args = @("--mcp"); disabled = $false }
    if ($document.mcpServers.PSObject.Properties.Name -contains "outlooksync") {
        $document.mcpServers.outlooksync = $server
    } else {
        $document.mcpServers | Add-Member -NotePropertyName outlooksync -NotePropertyValue $server
    }
    $updated = $document | ConvertTo-Json -Depth 100
    $current = if (Test-Path -LiteralPath $path) { Get-Content -LiteralPath $path -Raw } else { "" }
    if ($updated.Trim() -eq $current.Trim()) { return [pscustomobject]@{ path = $path; backup = $null; hash = Get-FileDigest $path } }
    if (-not $PSCmdlet.ShouldProcess($path, "Configure OutlookSync MCP for Antigravity")) { return [pscustomobject]@{ path = $path; what_if = $true } }
    $backup = Backup-Config "Antigravity" $path
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $path) | Out-Null
    Set-Content -LiteralPath $path -Value $updated -Encoding UTF8
    return [pscustomobject]@{ path = $path; backup = $backup; hash = Get-FileDigest $path }
}

if (-not $McpExecutable) {
    $serviceFile = Join-Path $localAppDataPath "OutlookSync\service.json"
    if (Test-Path -LiteralPath $serviceFile) {
        $service = Get-Content -LiteralPath $serviceFile -Raw | ConvertFrom-Json
        $McpExecutable = Join-Path $service.source_dir "OutlookSyncMCP.exe"
    }
}

foreach ($target in $requestedTargets) {
    try {
        switch ($target) {
            "Codex" {
                if (-not $McpExecutable -or -not (Test-Path -LiteralPath $McpExecutable)) { throw "A valid -McpExecutable is required." }
                if (-not $CodexRoot) {
                    $CodexRoot = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $userProfilePath ".codex" }
                }
                $entry = Install-OutlookSkill "Codex" (Join-Path $CodexRoot "skills\outlook-office")
                $config = Set-CodexMcp (Join-Path $CodexRoot "config.toml") ([IO.Path]::GetFullPath($McpExecutable))
                $entry | Add-Member -NotePropertyName config -NotePropertyValue $config
                $installed += $entry
            }
            "Doubao" {
                if (-not $DoubaoWorkspace) { throw "-DoubaoWorkspace is required for Doubao." }
                $installed += Install-OutlookSkill "Doubao" (Join-Path ([IO.Path]::GetFullPath($DoubaoWorkspace)) ".user_skills\outlook-office")
            }
            "Antigravity" {
                if (-not $McpExecutable -or -not (Test-Path -LiteralPath $McpExecutable)) { throw "A valid -McpExecutable is required." }
                if (-not $AntigravityWorkspace) { $AntigravityWorkspace = Join-Path $repositoryRoot "antigravity_outlook_ai" }
                if (-not $AntigravityConfig) { $AntigravityConfig = Join-Path $userProfilePath ".gemini\config\mcp_config.json" }
                $entry = Install-OutlookSkill "Antigravity" (Join-Path ([IO.Path]::GetFullPath($AntigravityWorkspace)) ".agents\skills\outlook-office")
                $config = Set-AntigravityMcp $AntigravityConfig ([IO.Path]::GetFullPath($McpExecutable))
                $entry | Add-Member -NotePropertyName config -NotePropertyValue $config
                $installed += $entry
            }
        }
    } catch {
        $failures += [pscustomobject]@{ agent = $target; error = $_.Exception.Message }
    }
}

$manifest = [ordered]@{
    schema_version = 1
    integration_version = $integrationVersion
    installed_at = (Get-Date).ToUniversalTime().ToString("o")
    source_root = $sourcePath
    targets = $installed
    failures = $failures
}
if ($previousManifest) {
    foreach ($entry in $installed) {
        $previous = $previousManifest.targets | Where-Object agent -eq $entry.agent | Select-Object -First 1
        if (-not $previous) { continue }
        if (-not $entry.skill_backup -and $previous.skill_backup) { $entry.skill_backup = $previous.skill_backup }
        if ($entry.config -and $previous.config -and -not $entry.config.backup -and $previous.config.backup) {
            $entry.config.backup = $previous.config.backup
        }
    }
}
if (-not $WhatIfPreference -and $installed.Count -gt 0) {
    New-Item -ItemType Directory -Force -Path $statePath | Out-Null
    $manifest | ConvertTo-Json -Depth 20 | Set-Content -LiteralPath $manifestPath -Encoding UTF8
}
$manifest | ConvertTo-Json -Depth 20
if ($failures.Count -gt 0) { exit 1 }
