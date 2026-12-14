param(
    [string]$Destination = (Join-Path ([Environment]::GetFolderPath("MyDocuments")) "outlooksync-runtime")
)

$ErrorActionPreference = "Stop"
$source = Split-Path -Parent $MyInvocation.MyCommand.Path
$destinationPath = [System.IO.Path]::GetFullPath($Destination)
$expectedParent = [System.IO.Path]::GetFullPath(
    (Join-Path ([Environment]::GetFolderPath("MyDocuments")) ".")
)

if (-not $destinationPath.StartsWith($expectedParent, [StringComparison]::OrdinalIgnoreCase)) {
    throw "Runtime directory must remain under Documents: $destinationPath"
}

New-Item -ItemType Directory -Force -Path $destinationPath | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $destinationPath "src") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $destinationPath "tools") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $destinationPath "config") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $destinationPath "logs") | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $destinationPath "backups") | Out-Null

Copy-Item (Join-Path $source "src\*.py") (Join-Path $destinationPath "src") -Force
Copy-Item (Join-Path $source "tools\*.py") (Join-Path $destinationPath "tools") -Force
Copy-Item (Join-Path $source "config\config.example.yaml") (Join-Path $destinationPath "config") -Force
$localConfigSource = Join-Path $source "config\config.local.yaml"
$localConfigDestination = Join-Path $destinationPath "config\config.local.yaml"
if ((Test-Path $localConfigSource) -and -not (Test-Path $localConfigDestination)) {
    Copy-Item $localConfigSource $localConfigDestination
}
Copy-Item (Join-Path $source "requirements.txt") $destinationPath -Force
Copy-Item (Join-Path $source "outlooksync.py") $destinationPath -Force
Copy-Item (Join-Path $source "mcp_bridge.py") $destinationPath -Force
Copy-Item (Join-Path $source "run_daemon.py") $destinationPath -Force
Copy-Item (Join-Path $source "run_sync_once.py") $destinationPath -Force
Copy-Item (Join-Path $source "start_sync.bat") $destinationPath -Force

$venvPython = Join-Path $destinationPath ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        & $pyLauncher.Source -3 -m venv (Join-Path $destinationPath ".venv")
    } else {
        $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
        if (-not $pythonCommand) {
            throw "Python 3.10 or newer was not found."
        }
        & $pythonCommand.Source -m venv (Join-Path $destinationPath ".venv")
    }
}

& $venvPython -m pip install -r (Join-Path $destinationPath "requirements.txt")
if ($LASTEXITCODE -ne 0) {
    throw "Dependency installation failed."
}

Write-Output "RUNTIME_READY=$destinationPath"
