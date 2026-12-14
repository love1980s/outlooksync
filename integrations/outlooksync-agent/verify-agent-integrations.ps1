[CmdletBinding()]
param(
    [string]$StateRoot,
    [string]$Python
)

$ErrorActionPreference = "Stop"
$localAppDataPath = [Environment]::GetFolderPath("LocalApplicationData")
if (-not $StateRoot) { $StateRoot = Join-Path $localAppDataPath "OutlookSync\agent-integrations" }
$manifestPath = Join-Path ([IO.Path]::GetFullPath($StateRoot)) "install-manifest.json"
if (-not (Test-Path -LiteralPath $manifestPath)) { throw "OutlookSync Agent installation manifest was not found." }
$manifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
$servicePath = Join-Path $localAppDataPath "OutlookSync\service.json"
if (-not (Test-Path -LiteralPath $servicePath)) { throw "The active OutlookSync service locator was not found." }
$service = Get-Content -LiteralPath $servicePath -Raw | ConvertFrom-Json

$targetResults = @()
foreach ($target in $manifest.targets) {
    $skillExists = Test-Path -LiteralPath (Join-Path $target.skill_path "SKILL.md")
    $clientExists = Test-Path -LiteralPath (Join-Path $target.skill_path "client\outlook_client.py")
    $targetResults += [pscustomobject]@{
        agent = $target.agent
        skill_path = $target.skill_path
        skill_exists = $skillExists
        client_exists = $clientExists
    }
}

if (-not $Python) {
    $Python = (Get-Command py -ErrorAction SilentlyContinue).Source
    if (-not $Python) { $Python = (Get-Command python -ErrorAction SilentlyContinue).Source }
}
$health = $null
if ($Python -and $manifest.targets.Count -gt 0) {
    $client = Join-Path $manifest.targets[0].skill_path "client\outlook_client.py"
    if (Test-Path -LiteralPath $client) {
        $arguments = if ([IO.Path]::GetFileNameWithoutExtension($Python) -eq "py") { @("-3", $client, "health") } else { @($client, "health") }
        $raw = & $Python @arguments
        if ($LASTEXITCODE -ne 0) { throw "OutlookSync CLI health check failed." }
        $health = $raw | ConvertFrom-Json
    }
}

$result = [ordered]@{
    schema_version = 1
    integration_version = $manifest.integration_version
    service_version = $service.app_version
    service_data_dir = $service.data_dir
    health = $health
    targets = $targetResults
    ok = (($targetResults | Where-Object { -not $_.skill_exists -or -not $_.client_exists }).Count -eq 0 -and $health.status -eq "ok")
}
$result | ConvertTo-Json -Depth 10
if (-not $result.ok) { exit 1 }
