param(
    [string]$Python = "py"
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$buildEnvironment = Join-Path $projectRoot ".venv-build"
$pythonExecutable = Join-Path $buildEnvironment "Scripts\python.exe"

if (-not (Test-Path $pythonExecutable)) {
    & $Python -3 -m venv $buildEnvironment
    if ($LASTEXITCODE -ne 0) {
        throw "Unable to create the build environment."
    }
}

& $pythonExecutable -m pip install --upgrade pip
& $pythonExecutable -m pip install -r (Join-Path $projectRoot "requirements-dev.txt")
& $pythonExecutable -m pytest
& $pythonExecutable -m PyInstaller --clean --noconfirm (
    Join-Path $projectRoot "outlooksync.spec"
)

if ($LASTEXITCODE -ne 0) {
    throw "OutlookSync build failed."
}

Write-Output "BUILD_READY=$(Join-Path $projectRoot 'dist\OutlookSync')"
