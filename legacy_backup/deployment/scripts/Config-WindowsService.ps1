# Config-WindowsService.ps1
# Windows服务配置管理脚本

param(
    [Parameter(Mandatory=$false)]
    [string]$ServiceName = "WindowsServiceTemplate",
    
    [Parameter(Mandatory=$false)]
    [ValidateSet("Show", "Update", "Reset", "Backup", "Restore")]
    [string]$Action = "Show",
    
    [Parameter(Mandatory=$false)]
    [string]$ConfigPath = "",
    
    [Parameter(Mandatory=$false)]
    [hashtable]$Configuration = @{},
    
    [Parameter(Mandatory=$false)]
    [string]$BackupPath = "",
    
    [Parameter(Mandatory=$false)]
    [switch]$Validate,
    
    [Parameter(Mandatory=$false)]
    [switch]$RestartRequired
)

Write-Host "=== Windows Service Configuration Management ===" -ForegroundColor Green
Write-Host "Service Name: $ServiceName" -ForegroundColor Yellow
Write-Host "Action: $Action" -ForegroundColor Yellow
Write-Host ""

# 设置配置路径
if ([string]::IsNullOrEmpty($ConfigPath))
{
    $ConfigPath = "$env:APPDATA\WindowsService\config.json"
}

$configDir = Split-Path $ConfigPath -Parent

# 检查配置目录
if (-not (Test-Path $configDir) -and $Action -ne "Restore")
{
    Write-Host "WARNING: Configuration directory does not exist: $configDir" -ForegroundColor Yellow
    Write-Host "Creating configuration directory..." -ForegroundColor Cyan
    New-Item -ItemType Directory -Force -Path $configDir | Out-Null
}

# 加载当前配置
$currentConfig = Get-CurrentConfiguration -ConfigPath $ConfigPath

switch ($Action)
{
    "Show"
    {
        Show-Configuration -Config $currentConfig
    }
    
    "Update"
    {
        Update-Configuration -ConfigPath $ConfigPath -NewConfig $Configuration -ServiceName $ServiceName -RestartRequired:$RestartRequired
    }
    
    "Reset"
    {
        Reset-Configuration -ConfigPath $ConfigPath -ServiceName $ServiceName -RestartRequired:$RestartRequired
    }
    
    "Backup"
    {
        Backup-Configuration -ConfigPath $ConfigPath -BackupPath $BackupPath
    }
    
    "Restore"
    {
        Restore-Configuration -ConfigPath $ConfigPath -BackupPath $BackupPath
    }
}

# 辅助函数
function Get-CurrentConfiguration {
    param([string]$ConfigPath)
    
    if (Test-Path $ConfigPath)
    {
        try
        {
            $json = Get-Content $ConfigPath -Raw -ErrorAction Stop
            $config = $json | ConvertFrom-Json -ErrorAction Stop
            Write-Host "Loaded configuration from: $ConfigPath" -ForegroundColor Green
            return $config
        }
        catch
        {
            Write-Host "WARNING: Failed to load configuration - $_" -ForegroundColor Yellow
            Write-Host "Using default configuration" -ForegroundColor Yellow
        }
    }
    else
    {
        Write-Host "Configuration file does not exist: $ConfigPath" -ForegroundColor Yellow
        Write-Host "Using default configuration" -ForegroundColor Yellow
    }
    
    # 返回默认配置
    return Get-DefaultConfiguration -ServiceName $ServiceName
}

function Get-DefaultConfiguration {
    param([string]$ServiceName)
    
    return @{
        serviceName = $ServiceName
        serviceDisplayName = "Windows Service Template"
        workIntervalMs = 5000
        maxFilesPerCycle = 5
        maxLogSizeMB = 100
        logRetentionDays = 30
        minDiskSpacePercentage = 10
        maxMemoryUsageMB = 512
        fileProcessingEnabled = $false
        dataSyncEnabled = $false
        enableDebugLogging = $false
        enableEventLog = $true
        enableHealthEndpoints = $true
        enablePerformanceCounters = $true
        validateDependencies = $true
        requireAdminRights = $false
        enableFirewallRules = $false
        servicePort = 8080
        healthCheckPort = 8081
        inputPath = "$env:PROGRAMDATA\WindowsService\Input"
        outputPath = "$env:PROGRAMDATA\WindowsService\Output"
        logPath = "$env:PROGRAMDATA\WindowsService\Logs"
    }
}

function Show-Configuration {
    param($Config)
    
    Write-Host "=== Current Configuration ===" -ForegroundColor Green
    
    $configHash = @{}
    $config.PSObject.Properties | ForEach-Object { $configHash[$_.Name] = $_.Value }
    
    # 按类别分组显示
    $categories = @{
        "Basic Settings" = @("serviceName", "serviceDisplayName", "workIntervalMs")
        "Performance" = @("maxFilesPerCycle", "maxMemoryUsageMB", "minDiskSpacePercentage")
        "Features" = @("fileProcessingEnabled", "dataSyncEnabled", "enableDebugLogging", "enableEventLog")
        "Monitoring" = @("enableHealthEndpoints", "enablePerformanceCounters", "validateDependencies")
        "Paths" = @("inputPath", "outputPath", "logPath")
        "Network" = @("servicePort", "healthCheckPort", "enableFirewallRules")
        "Retention" = @("maxLogSizeMB", "logRetentionDays")
        "Security" = @("requireAdminRights")
    }
    
    foreach ($category in $categories.Keys)
    {
        Write-Host ""
        Write-Host "$category:" -ForegroundColor Cyan
        foreach ($key in $categories[$category])
        {
            if ($configHash.ContainsKey($key))
            {
                $value = $configHash[$key]
                if ($value -is [string] -and $value.Length -gt 50)
                {
                    $value = "$($value.Substring(0, 47))..."
                }
                Write-Host "  $($key): $value" -ForegroundColor White
            }
        }
    }
}

function Update-Configuration {
    param(
        [string]$ConfigPath,
        [hashtable]$NewConfig,
        [string]$ServiceName,
        [switch]$RestartRequired
    )
    
    $currentConfig = Get-CurrentConfiguration -ConfigPath $ConfigPath
    $updatedConfig = $currentConfig.PSObject.Copy()
    
    Write-Host "=== Updating Configuration ===" -ForegroundColor Green
    Write-Host "Updating $($NewConfig.Count) configuration values..." -ForegroundColor Cyan
    
    $changes = @()
    
    foreach ($key in $NewConfig.Keys)
    {
        $oldValue = $updatedConfig.$key
        $newValue = $NewConfig[$key]
        
        if ($oldValue -ne $newValue)
        {
            $changes += "$key`: $oldValue -> $newValue"
            $updatedConfig.$key = $newValue
            Write-Host "  $key`: $oldValue -> $newValue" -ForegroundColor Yellow
        }
    }
    
    if ($changes.Count -eq 0)
    {
        Write-Host "No changes to apply" -ForegroundColor Green
        return
    }
    
    # 验证配置
    if ($Validate)
    {
        Write-Host ""
        Write-Host "=== Validating Configuration ===" -ForegroundColor Green
        $validationResult = Validate-Configuration $updatedConfig
        if (-not $validationResult.IsValid)
        {
            Write-Host "ERROR: Configuration validation failed:" -ForegroundColor Red
            foreach ($error in $validationResult.Errors)
            {
                Write-Host "  - $error" -ForegroundColor Red
            }
            exit 1
        }
        Write-Host "Configuration validation passed" -ForegroundColor Green
    }
    
    # 备份当前配置
    Write-Host ""
    Write-Host "=== Backing Up Current Configuration ===" -ForegroundColor Green
    $backupPath = Backup-ConfigurationInternal -ConfigPath $ConfigPath
    
    # 保存新配置
    Write-Host ""
    Write-Host "=== Saving Configuration ===" -ForegroundColor Green
    
    try
    {
        $json = $updatedConfig | ConvertTo-Json -Depth 10
        $json | Set-Content -Path $ConfigPath -Encoding UTF8
        Write-Host "Configuration saved successfully to: $ConfigPath" -ForegroundColor Green
    }
    catch
    {
        Write-Host "ERROR: Failed to save configuration - $_" -ForegroundColor Red
        
        # 恢复备份
        Write-Host "Restoring backup..." -ForegroundColor Yellow
        Restore-ConfigurationInternal -BackupPath $backupPath -ConfigPath $ConfigPath
        exit 1
    }
    
    Write-Host ""
    Write-Host "Configuration updated successfully" -ForegroundColor Green
    
    if ($RestartRequired)
    {
        Write-Host ""
        Write-Host "WARNING: Service restart may be required for changes to take effect" -ForegroundColor Yellow
        $service = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
        if ($service)
        {
            $response = Read-Host "Do you want to restart the service now? (y/N)"
            if ($response -eq "y" -or $response -eq "Y")
            {
                Write-Host "Restarting service..." -ForegroundColor Cyan
                Restart-Service -Name $ServiceName -Force
                Write-Host "Service restarted successfully" -ForegroundColor Green
            }
        }
    }
}

function Reset-Configuration {
    param(
        [string]$ConfigPath,
        [string]$ServiceName,
        [switch]$RestartRequired
    )
    
    Write-Host "=== Resetting Configuration ===" -ForegroundColor Green
    
    $defaultConfig = Get-DefaultConfiguration -ServiceName $ServiceName
    Update-Configuration -ConfigPath $ConfigPath -NewConfig $defaultConfig -ServiceName $ServiceName -RestartRequired:$RestartRequired
}

function Backup-Configuration {
    param(
        [string]$ConfigPath,
        [string]$BackupPath
    )
    
    if ([string]::IsNullOrEmpty($BackupPath))
    {
        $timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
        $backupPath = "$env:TEMP\WindowsServiceConfig_$timestamp.json"
    }
    
    Write-Host "=== Backing Up Configuration ===" -ForegroundColor Green
    Write-Host "Backup path: $BackupPath" -ForegroundColor Cyan
    
    $backupResult = Backup-ConfigurationInternal -ConfigPath $ConfigPath -BackupPath $BackupPath
    
    if ($backupResult.Success)
    {
        Write-Host "Configuration backed up successfully" -ForegroundColor Green
    }
    else
    {
        Write-Host "ERROR: Failed to backup configuration" -ForegroundColor Red
        exit 1
    }
}

function Restore-Configuration {
    param(
        [string]$ConfigPath,
        [string]$BackupPath
    )
    
    Write-Host "=== Restoring Configuration ===" -ForegroundColor Green
    Write-Host "Backup path: $BackupPath" -ForegroundColor Cyan
    
    if (-not (Test-Path $BackupPath))
    {
        Write-Host "ERROR: Backup file not found: $BackupPath" -ForegroundColor Red
        exit 1
    }
    
    $restoreResult = Restore-ConfigurationInternal -BackupPath $BackupPath -ConfigPath $ConfigPath
    
    if ($restoreResult.Success)
    {
        Write-Host "Configuration restored successfully" -ForegroundColor Green
    }
    else
    {
        Write-Host "ERROR: Failed to restore configuration" -ForegroundColor Red
        exit 1
    }
}

function Validate-Configuration {
    param($Config)
    
    $result = @{
        IsValid = $true
        Errors = @()
    }
    
    # 基本验证
    if ([string]::IsNullOrEmpty($Config.serviceName))
    {
        $result.Errors += "ServiceName cannot be empty"
        $result.IsValid = $false
    }
    
    if ($Config.workIntervalMs -lt 1000)
    {
        $result.Errors += "WorkIntervalMs must be at least 1000"
        $result.IsValid = $false
    }
    
    if ($Config.maxFilesPerCycle -lt 1 -or $Config.maxFilesPerCycle -gt 100)
    {
        $result.Errors += "MaxFilesPerCycle must be between 1 and 100"
        $result.IsValid = $false
    }
    
    if ($Config.maxLogSizeMB -lt 1)
    {
        $result.Errors += "MaxLogSizeMB must be at least 1"
        $result.IsValid = $false
    }
    
    if ($Config.logRetentionDays -lt 1)
    {
        $result.Errors += "LogRetentionDays must be at least 1"
        $result.IsValid = $false
    }
    
    if ($Config.servicePort -lt 1 -or $Config.servicePort -gt 65535)
    {
        $result.Errors += "ServicePort must be between 1 and 65535"
        $result.IsValid = $false
    }
    
    if ($Config.healthCheckPort -lt 1 -or $Config.healthCheckPort -gt 65535)
    {
        $result.Errors += "HealthCheckPort must be between 1 and 65535"
        $result.IsValid = $false
    }
    
    # 路径验证
    if (-not [string]::IsNullOrEmpty($Config.logPath) -and -not (Test-Path $Config.logPath))
    {
        $result.Errors += "LogPath does not exist: $($Config.logPath)"
        $result.IsValid = $false
    }
    
    if (-not [string]::IsNullOrEmpty($Config.inputPath) -and -not (Test-Path $Config.inputPath))
    {
        $result.Errors += "InputPath does not exist: $($Config.inputPath)"
        $result.IsValid = $false
    }
    
    if (-not [string]::IsNullOrEmpty($Config.outputPath) -and -not (Test-Path $Config.outputPath))
    {
        $result.Errors += "OutputPath does not exist: $($Config.outputPath)"
        $result.IsValid = $false
    }
    
    return $result
}

function Backup-ConfigurationInternal {
    param(
        [string]$ConfigPath,
        [string]$BackupPath
    )
    
    try
    {
        if (Test-Path $ConfigPath)
        {
            Copy-Item -Path $ConfigPath -Destination $BackupPath -Force
            return @{ Success = $true }
        }
        else
        {
            Write-Host "WARNING: Configuration file not found for backup" -ForegroundColor Yellow
            return @{ Success = $true }
        }
    }
    catch
    {
        Write-Host "ERROR: Backup failed - $_" -ForegroundColor Red
        return @{ Success = $false }
    }
}

function Restore-ConfigurationInternal {
    param(
        [string]$BackupPath,
        [string]$ConfigPath
    )
    
    try
    {
        Copy-Item -Path $BackupPath -Destination $ConfigPath -Force
        
        # 确保配置目录存在
        $configDir = Split-Path $ConfigPath -Parent
        if (-not (Test-Path $configDir))
        {
            New-Item -ItemType Directory -Force -Path $configDir | Out-Null
        }
        
        return @{ Success = $true }
    }
    catch
    {
        Write-Host "ERROR: Restore failed - $_" -ForegroundColor Red
        return @{ Success = $false }
    }
}

Write-Host ""
Write-Host "=== Configuration Management Completed ===" -ForegroundColor Green
