param(
    [string]$Python = "py",
    [string]$Version = ""
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $Version) {
    $versionSource = Get-Content -LiteralPath (Join-Path $projectRoot "src\version.py") -Raw
    $Version = [regex]::Match($versionSource, 'APP_VERSION = "([^"]+)"').Groups[1].Value
    if (-not $Version) { throw "Application version is missing" }
}
Set-Location -LiteralPath $projectRoot
$buildEnvironment = Join-Path $projectRoot ".venv-build"
$pythonExecutable = if (
    [System.IO.Path]::GetExtension($Python) -eq ".exe" -and
    (Test-Path -LiteralPath $Python)
) {
    (Resolve-Path -LiteralPath $Python).Path
}
else {
    Join-Path $buildEnvironment "Scripts\python.exe"
}
$releaseRoot = Join-Path $projectRoot "release"
$packageRoot = Join-Path $releaseRoot "OutlookSync"
$zipPath = Join-Path $releaseRoot "OutlookSync-v$Version-windows-x64-portable.zip"

if (-not (Test-Path -LiteralPath $pythonExecutable)) {
    if ([System.IO.Path]::GetFileNameWithoutExtension($Python) -eq "py") {
        & $Python -3 -m venv $buildEnvironment
    }
    else {
        & $Python -m venv $buildEnvironment
    }
    if ($LASTEXITCODE -ne 0) {
        throw "Unable to create the build environment."
    }
}

& $pythonExecutable -m pip install --upgrade pip
& $pythonExecutable -m pip install -r (Join-Path $projectRoot "requirements-dev.txt")
& $pythonExecutable -m pytest
if ($LASTEXITCODE -ne 0) {
    throw "OutlookSync tests failed."
}

New-Item -ItemType Directory -Force -Path $releaseRoot | Out-Null
& $pythonExecutable -m PyInstaller --clean --noconfirm `
    --distpath $releaseRoot `
    --workpath (Join-Path $projectRoot "build") `
    (Join-Path $projectRoot "outlooksync.spec")

if ($LASTEXITCODE -ne 0) {
    throw "OutlookSync build failed."
}

& (Join-Path $packageRoot "OutlookSyncMCP.exe") --self-test
if ($LASTEXITCODE -ne 0) {
    throw "Packaged OutlookSync runtime self-test failed."
}

$dataRoot = Join-Path $packageRoot "data"
foreach ($directory in @("logs", "attachments", "backups")) {
    New-Item -ItemType Directory -Force -Path (
        Join-Path $dataRoot $directory
    ) | Out-Null
}
@"
OutlookSync will create or migrate portable runtime files in this directory
the first time OutlookSync.exe starts. Do not copy this placeholder over an
existing data directory during upgrades.
"@ | Set-Content (Join-Path $dataRoot "README.txt") -Encoding UTF8
Copy-Item (
    Join-Path $projectRoot "config\config.example.yaml"
) (Join-Path $packageRoot "config.example.yaml") -Force
Copy-Item (Join-Path $projectRoot "README.md") $packageRoot -Force
Copy-Item (Join-Path $projectRoot "deploy-portable.ps1") $packageRoot -Force
New-Item -ItemType Directory -Force -Path (Join-Path $packageRoot "documentation") | Out-Null
Copy-Item (Join-Path $projectRoot "documentation\*") (Join-Path $packageRoot "documentation") -Recurse -Force
New-Item -ItemType Directory -Force -Path (Join-Path $packageRoot "integrations") | Out-Null
Copy-Item (Join-Path $projectRoot "integrations\outlooksync-agent") (Join-Path $packageRoot "integrations") -Recurse -Force
New-Item -ItemType Directory -Force -Path (Join-Path $packageRoot "catalog") | Out-Null
Copy-Item (Join-Path $projectRoot "catalog\tools.yaml") (Join-Path $packageRoot "catalog") -Force

if (Test-Path -LiteralPath $zipPath) {
    Remove-Item -LiteralPath $zipPath -Force
}
Compress-Archive -LiteralPath $packageRoot -DestinationPath $zipPath `
    -CompressionLevel Optimal
$hash = Get-FileHash -LiteralPath $zipPath -Algorithm SHA256

Write-Output "BUILD_READY=$packageRoot"
Write-Output "PORTABLE_ZIP=$zipPath"
Write-Output "ZIP_SIZE=$((Get-Item -LiteralPath $zipPath).Length)"
Write-Output "ZIP_SHA256=$($hash.Hash)"
