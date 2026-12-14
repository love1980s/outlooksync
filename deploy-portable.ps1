[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [Parameter(Mandatory = $true)]
    [string]$PackageRoot,
    [string]$InstallRoot,
    [string]$BackupRoot,
    [switch]$NoStart
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$packagePath = [IO.Path]::GetFullPath($PackageRoot)
$installPath = [IO.Path]::GetFullPath($(if ($InstallRoot) { $InstallRoot } else { Join-Path $projectRoot "dist\OutlookSync" }))
$backupBase = [IO.Path]::GetFullPath($(if ($BackupRoot) { $BackupRoot } else { Join-Path $projectRoot "deployment-backups" }))

if (-not (Test-Path -LiteralPath (Join-Path $packagePath "OutlookSync.exe"))) {
    throw "PackageRoot does not contain OutlookSync.exe."
}
if ($packagePath -eq $installPath) { throw "PackageRoot and InstallRoot must differ." }

$installParent = Split-Path -Parent $installPath
$stagePath = Join-Path $installParent (".outlooksync-deploy-" + [guid]::NewGuid().ToString("N"))
$backupPath = Join-Path $backupBase ("before-" + (Get-Date -Format "yyyyMMdd-HHmmss-fff"))
$liveData = Join-Path $installPath "data"
$stageData = Join-Path $stagePath "data"

if (-not $PSCmdlet.ShouldProcess($installPath, "Deploy OutlookSync package from $packagePath and preserve the active data directory")) {
    [ordered]@{
        package_root = $packagePath
        install_root = $installPath
        backup_path = $backupPath
        preserves_data = (Test-Path -LiteralPath $liveData)
        what_if = $true
    } | ConvertTo-Json
    return
}

try {
    New-Item -ItemType Directory -Force -Path $installParent | Out-Null
    Copy-Item -LiteralPath $packagePath -Destination $stagePath -Recurse

    if (Test-Path -LiteralPath $installPath) {
        New-Item -ItemType Directory -Force -Path $backupBase | Out-Null
        Copy-Item -LiteralPath $installPath -Destination $backupPath -Recurse

        if (Test-Path -LiteralPath $liveData) {
            if ([IO.Path]::GetFullPath($stageData).StartsWith($stagePath, [StringComparison]::OrdinalIgnoreCase) -ne $true) {
                throw "Unsafe staging data path."
            }
            if (Test-Path -LiteralPath $stageData) { Remove-Item -LiteralPath $stageData -Recurse -Force }
            New-Item -ItemType Directory -Force -Path $stageData | Out-Null
            foreach ($item in Get-ChildItem -LiteralPath $liveData -Force) {
                Copy-Item -LiteralPath $item.FullName -Destination $stageData -Recurse -Force
            }
        }

        if ([IO.Path]::GetFullPath($installPath) -ne $installPath) { throw "Install path changed unexpectedly." }
        for ($attempt = 1; $attempt -le 5; $attempt++) {
            $processes = Get-Process -Name "OutlookSync", "OutlookSyncMCP" -ErrorAction SilentlyContinue | Where-Object {
                $_.Path -and $_.Path.StartsWith($installPath, [StringComparison]::OrdinalIgnoreCase)
            }
            foreach ($process in $processes) { Stop-Process -Id $process.Id -Force }
            if ($processes) { Start-Sleep -Milliseconds 500 }
            try {
                Remove-Item -LiteralPath $installPath -Recurse -Force
                break
            }
            catch {
                if ($attempt -eq 5) { throw }
                Start-Sleep -Milliseconds 500
            }
        }
    }

    Move-Item -LiteralPath $stagePath -Destination $installPath
    if (-not $NoStart) {
        Start-Process -FilePath (Join-Path $installPath "OutlookSync.exe") -WorkingDirectory $installPath -WindowStyle Hidden
    }

    [ordered]@{
        package_root = $packagePath
        install_root = $installPath
        backup_path = $(if (Test-Path -LiteralPath $backupPath) { $backupPath } else { $null })
        data_dir = Join-Path $installPath "data"
        started = (-not $NoStart)
        ok = $true
    } | ConvertTo-Json
}
catch {
    if (Test-Path -LiteralPath $stagePath) { Remove-Item -LiteralPath $stagePath -Recurse -Force }
    throw
}
