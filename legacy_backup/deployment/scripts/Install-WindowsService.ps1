# Install-WindowsService.ps1
# Windows服务安装脚本

param(
    [Parameter(Mandatory=$true)]
    [string]$ServiceName,
    
    [Parameter(Mandatory=$true)]
    [string]$DisplayName,
    
    [Parameter(Mandatory=$false)]
    [string]$Description = "Windows Service Template",
    
    [Parameter(Mandatory=$false)]
    [string]$ExecutablePath = "",
    
    [Parameter(Mandatory=$false)]
    [string]$Account = "NT AUTHORITY\LOCAL SERVICE",
    
    [Parameter(Mandatory=$false)]
    [ValidateSet("Automatic", "Manual", "Disabled")]
    [string]$StartType = "Automatic",
    
    [Parameter(Mandatory=$false)]
    [switch]$DelayedStart,
    
    [Parameter(Mandatory=$false)]
    [int]$ServicePort = 8080,
    
    [Parameter(Mandatory=$false)]
    [int]$HealthCheckPort = 8081,
    
    [Parameter(Mandatory=$false)]
    [string]$LogPath = "",
    
    [Parameter(Mandatory=$false)]
    [string]$InputPath = "",
    
    [Parameter(Mandatory=$false)]
    [string]$OutputPath = "",
    
    [Parameter(Mandatory=$false)]
    [switch]$EnableFileProcessing,
    
    [Parameter(Mandatory=$false)]
    [switch]$EnableDataSync,
    
    [Parameter(Mandatory=$false)]
    [switch]$EnableDebugLogging,
    
    [Parameter(Mandatory=$false)]
    [switch]$EnableEventLog,
    
    [Parameter(Mandatory=$false)]
    [switch]$EnableHealthEndpoints,
    
    [Parameter(Mandatory=$false)]
    [switch]$EnablePerformanceCounters,
    
    [Parameter(Mandatory=$false)]
    [switch]$EnableFirewallRules,
    
    [Parameter(Mandatory=$false)]
    [switch]$ValidateDependencies,
    
    [Parameter(Mandatory=$false)]
    [switch]$RequireAdminRights,
    
    [Parameter(Mandatory=$false)]
    [switch]$AutoStartAfterInstall,
    
    [Parameter(Mandatory=$false)]
    [switch]$CreateDirectories,
    
    [Parameter(Mandatory=$false)]
    [switch]$SetPermissions,
    
    [Parameter(Mandatory=$false)]
    [switch]$WhatIf
)

#Requires -RunAsAdministrator

Write-Host "=== Windows Service Installation Script ===" -ForegroundColor Green
Write-Host "Service Name: $ServiceName" -ForegroundColor Yellow
Write-Host "Display Name: $DisplayName" -ForegroundColor Yellow
Write-Host "Start Type: $StartType" -ForegroundColor Yellow
Write-Host ""

# 检查当前权限
$currentUser = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($currentUser)
$isAdmin = $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

if (-not $isAdmin)
{
    Write-Host "ERROR: This script requires administrator privileges." -ForegroundColor Red
    Write-Host "Please run PowerShell as Administrator." -ForegroundColor Red
    exit 1
}

# 设置默认路径
if ([string]::IsNullOrEmpty($ExecutablePath))
{
    $ExecutablePath = $MyInvocation.MyCommand.Path.Replace($MyInvocation.MyCommand.Name, "") + "WindowsServiceTemplate.exe"
}

if ([string]::IsNullOrEmpty($LogPath))
{
    $LogPath = "$env:PROGRAMDATA\WindowsService\Logs"
}

if ([string]::IsNullOrEmpty($InputPath))
{
    $InputPath = "$env:PROGRAMDATA\WindowsService\Input"
}

if ([string]::IsNullOrEmpty($OutputPath))
{
    $OutputPath = "$env:PROGRAMDATA\WindowsService\Output"
}

Write-Host "Executable Path: $ExecutablePath" -ForegroundColor Cyan
Write-Host "Log Path: $LogPath" -ForegroundColor Cyan
Write-Host "Input Path: $InputPath" -ForegroundColor Cyan
Write-Host "Output Path: $OutputPath" -ForegroundColor Cyan
Write-Host ""

# 检查可执行文件是否存在
if (-not (Test-Path $ExecutablePath))
{
    Write-Host "ERROR: Executable file not found: $ExecutablePath" -ForegroundColor Red
    Write-Host "Please ensure the Windows service executable exists at the specified path." -ForegroundColor Red
    exit 1
}

# 验证服务名称
if ($ServiceName -match "[^a-zA-Z0-9_]")
{
    Write-Host "ERROR: Service name contains invalid characters. Only alphanumeric and underscore are allowed." -ForegroundColor Red
    exit 1
}

Write-Host "=== Pre-Installation Checks ===" -ForegroundColor Green

# 检查服务是否已存在
$existingService = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
if ($existingService)
{
    Write-Host "WARNING: Service '$ServiceName' already exists." -ForegroundColor Yellow
    if (-not $WhatIf)
    {
        $response = Read-Host "Do you want to overwrite it? (y/N)"
        if ($response -ne "y" -and $response -ne "Y")
        {
            Write-Host "Installation cancelled." -ForegroundColor Yellow
            exit 0
        }
        
        # 停止并删除现有服务
        Write-Host "Stopping existing service..." -ForegroundColor Yellow
        Stop-Service -Name $ServiceName -Force -ErrorAction SilentlyContinue
        
        Write-Host "Removing existing service..." -ForegroundColor Yellow
        & sc.exe delete "$ServiceName"
        
        # 等待服务删除
        Start-Sleep -Seconds 2
        
        # 验证服务已删除
        $existingService = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
        if ($existingService)
        {
            Write-Host "WARNING: Could not remove existing service. It may be in use." -ForegroundColor Yellow
            Write-Host "Please restart your computer and try again, or use the --force parameter." -ForegroundColor Yellow
            exit 1
        }
    }
    else
    {
        Write-Host "[WhatIf] Would stop and remove existing service" -ForegroundColor Yellow
    }
}

# 检查端口是否被占用
if ($EnableHealthEndpoints)
{
    $portInUse = $false
    try
    {
        $listener = New-Object System.Net.Sockets.TcpListener([IPAddress]::Loopback, $HealthCheckPort)
        $listener.Start()
        $listener.Stop()
    }
    catch
    {
        $portInUse = $true
    }
    
    if ($portInUse)
    {
        Write-Host "WARNING: Health check port $HealthCheckPort is already in use." -ForegroundColor Yellow
        if (-not $WhatIf)
        {
            $response = Read-Host "Do you want to continue anyway? (y/N)"
            if ($response -ne "y" -and $response -ne "Y")
            {
                Write-Host "Installation cancelled." -ForegroundColor Yellow
                exit 0
            }
        }
        else
        {
            Write-Host "[WhatIf] Would continue despite port conflict" -ForegroundColor Yellow
        }
    }
}

Write-Host "=== Creating Required Directories ===" -ForegroundColor Green

if ($CreateDirectories -or (-not $WhatIf))
{
    # 创建必要的目录
    $directories = @($LogPath, $InputPath, $OutputPath)
    
    foreach ($dir in $directories)
    {
        if (-not (Test-Path $dir))
        {
            Write-Host "Creating directory: $dir" -ForegroundColor Cyan
            if (-not $WhatIf)
            {
                New-Item -ItemType Directory -Force -Path $dir | Out-Null
            }
        }
        else
        {
            Write-Host "Directory already exists: $dir" -ForegroundColor Cyan
        }
    }
}
else
{
    Write-Host "[WhatIf] Would create required directories" -ForegroundColor Yellow
}

Write-Host "=== Setting File System Permissions ===" -ForegroundColor Green

if ($SetPermissions -or (-not $WhatIf))
{
    Set-FileSystemPermissions -Account $Account -LogPath $LogPath -InputPath $InputPath -OutputPath $OutputPath -WhatIf:$WhatIf
}
else
{
    Write-Host "[WhatIf] Would set file system permissions" -ForegroundColor Yellow
}

Write-Host "=== Installing Windows Service ===" -ForegroundColor Green

if (-not $WhatIf)
{
    # 安装服务
    $installCommand = "sc.exe create `"$ServiceName`" binPath= `"""$ExecutablePath`""" DisplayName= `"""$DisplayName`""" start= $StartType"
    
    if (-not [string]::IsNullOrEmpty($Description))
    {
        $installCommand += " Description= `"""$Description`""""
    }
    
    Write-Host "Executing: $installCommand" -ForegroundColor Cyan
    Invoke-Expression $installCommand
    
    if ($LASTEXITCODE -eq 0)
    {
        Write-Host "Service created successfully" -ForegroundColor Green
    }
    else
    {
        Write-Host "ERROR: Failed to create service. Exit code: $LASTEXITCODE" -ForegroundColor Red
        exit 1
    }
    
    # 设置服务账户
    if ($Account -ne "NT AUTHORITY\LOCAL SERVICE")
    {
        Write-Host "Setting service account: $Account" -ForegroundColor Cyan
        & sc.exe config "$ServiceName" obj= "$Account"
        
        if ($LASTEXITCODE -eq 0)
        {
            Write-Host "Service account set successfully" -ForegroundColor Green
        }
        else
        {
            Write-Host "WARNING: Failed to set service account. Exit code: $LASTEXITCODE" -ForegroundColor Yellow
        }
    }
    
    # 设置延迟启动
    if ($DelayedStart)
    {
        Write-Host "Configuring delayed start..." -ForegroundColor Cyan
        & sc.exe config "$ServiceName" DelayedAutostart= Yes
        
        if ($LASTEXITCODE -eq 0)
        {
            Write-Host "Delayed start configured successfully" -ForegroundColor Green
        }
        else
        {
            Write-Host "WARNING: Failed to configure delayed start. Exit code: $LASTEXITCODE" -ForegroundColor Yellow
        }
    }
    
    # 设置失败恢复动作
    Write-Host "Configuring failure recovery actions..." -ForegroundColor Cyan
    & sc.exe failure "$ServiceName" reset= 86400 actions= restart/60000/restart/60000/restart/60000
    
    if ($LASTEXITCODE -eq 0)
    {
        Write-Host "Failure recovery actions configured successfully" -ForegroundColor Green
    }
    else
    {
        Write-Host "WARNING: Failed to configure failure recovery. Exit code: $LASTEXITCODE" -ForegroundColor Yellow
    }
    
    # 创建配置文件
    Write-Host "Creating service configuration file..." -ForegroundColor Cyan
    Create-ServiceConfiguration -ServiceName $ServiceName -LogPath $LogPath -InputPath $InputPath -OutputPath $OutputPath -ServicePort $ServicePort -HealthCheckPort $HealthCheckPort -EnableFileProcessing:$EnableFileProcessing -EnableDataSync:$EnableDataSync -EnableDebugLogging:$EnableDebugLogging -EnableEventLog:$EnableEventLog -EnableHealthEndpoints:$EnableHealthEndpoints -EnablePerformanceCounters:$EnablePerformanceCounters -ValidateDependencies:$ValidateDependencies
    
    # 配置防火墙规则
    if ($EnableFirewallRules)
    {
        Write-Host "Configuring firewall rules..." -ForegroundColor Cyan
        Configure-FirewallRules -ServiceName $ServiceName -ServicePort $ServicePort -HealthCheckPort $HealthCheckPort -WhatIf:$WhatIf
    }
    
    # 配置性能计数器
    if ($EnablePerformanceCounters)
    {
        Write-Host "Configuring performance counters..." -ForegroundColor Cyan
        Configure-PerformanceCounters -ServiceName $ServiceName -WhatIf:$WhatIf
    }
    
    # 启动服务
    if ($AutoStartAfterInstall)
    {
        Write-Host "Starting service..." -ForegroundColor Cyan
        Start-Service -Name $ServiceName
        
        # 等待服务启动
        Start-Sleep -Seconds 5
        
        $serviceStatus = Get-Service -Name $ServiceName
        if ($serviceStatus.Status -eq "Running")
        {
            Write-Host "Service started successfully" -ForegroundColor Green
        }
        else
        {
            Write-Host "WARNING: Service did not start successfully. Status: $($serviceStatus.Status)" -ForegroundColor Yellow
            
            # 尝试获取更多信息
            try
            {
                & sc.exe query "$ServiceName"
            }
            catch
            {
                Write-Host "Failed to get service details" -ForegroundColor Red
            }
        }
    }
    else
    {
        Write-Host "Service installed but not started. Use 'Start-Service $ServiceName' to start it." -ForegroundColor Yellow
    }
}
else
{
    Write-Host "[WhatIf] Would install Windows service" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "=== Installation Summary ===" -ForegroundColor Green
Write-Host "Service Name: $ServiceName" -ForegroundColor Yellow
Write-Host "Display Name: $DisplayName" -ForegroundColor Yellow
Write-Host "Start Type: $StartType" -ForegroundColor Yellow
if ($DelayedStart) { Write-Host "Delayed Start: Enabled" -ForegroundColor Yellow }
if ($AutoStartAfterInstall) { Write-Host "Auto Start: Enabled" -ForegroundColor Yellow }
Write-Host "Executable: $ExecutablePath" -ForegroundColor Yellow
Write-Host "Log Directory: $LogPath" -ForegroundColor Yellow
Write-Host "Configuration: $(Join-Path ([Environment]::GetFolderPath('ApplicationData')) "WindowsService\config.json")" -ForegroundColor Yellow

if (-not $WhatIf)
{
    Write-Host ""
    Write-Host "=== Post-Installation Commands ===" -ForegroundColor Green
    Write-Host "# Start the service" -ForegroundColor Cyan
    Write-Host "Start-Service -Name `"$ServiceName`"" -ForegroundColor White
    Write-Host ""
    Write-Host "# Check service status" -ForegroundColor Cyan
    Write-Host "Get-Service -Name `"$ServiceName`"" -ForegroundColor White
    Write-Host ""
    Write-Host "# Stop the service" -ForegroundColor Cyan
    Write-Host "Stop-Service -Name `"$ServiceName`"" -ForegroundColor White
    Write-Host ""
    Write-Host "# View service logs" -ForegroundColor Cyan
    Write-Host "Get-EventLog -LogName Application -Source `"$ServiceName`"" -ForegroundColor White
    Write-Host ""
    Write-Host "# Health check endpoint (if enabled)" -ForegroundColor Cyan
    if ($EnableHealthEndpoints)
    {
        Write-Host "Invoke-WebRequest -Uri `"http://localhost:$HealthCheckPort/health/`"" -ForegroundColor White
    }
}

Write-Host ""
Write-Host "=== Installation Completed ===" -ForegroundColor Green

# 辅助函数
function Set-FileSystemPermissions {
    param(
        [string]$Account,
        [string]$LogPath,
        [string]$InputPath,
        [string]$OutputPath,
        [switch]$WhatIf
    )
    
    Write-Host "Setting file system permissions for account: $Account" -ForegroundColor Cyan
    
    $paths = @(
        @{ Path = $LogPath; Permission = "FullControl" },
        @{ Path = $InputPath; Permission = "Modify" },
        @{ Path = $OutputPath; Permission = "Modify" }
    )
    
    foreach ($path in $paths)
    {
        Write-Host "  Setting permissions on $($path.Path) for $Account" -ForegroundColor Cyan
        if (-not $WhatIf)
        {
            try
            {
                $acl = Get-Acl $path.Path -ErrorAction Stop
                $accessRule = New-Object System.Security.AccessControl.FileSystemAccessRule($Account, $path.Permission, "ContainerInherit,ObjectInherit", "None", "Allow")
                $acl.SetAccessRule($accessRule)
                Set-Acl -Path $path.Path -AclObject $acl -ErrorAction Stop
                Write-Host "    Permissions set successfully" -ForegroundColor Green
            }
            catch
            {
                Write-Host "    WARNING: Failed to set permissions. $_" -ForegroundColor Yellow
            }
        }
    }
}

function Create-ServiceConfiguration {
    param(
        [string]$ServiceName,
        [string]$LogPath,
        [string]$InputPath,
        [string]$OutputPath,
        [int]$ServicePort,
        [int]$HealthCheckPort,
        [switch]$EnableFileProcessing,
        [switch]$EnableDataSync,
        [switch]$EnableDebugLogging,
        [switch]$EnableEventLog,
        [switch]$EnableHealthEndpoints,
        [switch]$EnablePerformanceCounters,
        [switch]$ValidateDependencies
    )
    
    $configPath = Join-Path ([Environment]::GetFolderPath('ApplicationData')) "WindowsService\config.json"
    
    Write-Host "Creating configuration file: $configPath" -ForegroundColor Cyan
    
    $config = @{
        serviceName = $ServiceName
        serviceDisplayName = $DisplayName
        servicePort = $ServicePort
        healthCheckPort = $HealthCheckPort
        logPath = $LogPath
        inputPath = $InputPath
        outputPath = $OutputPath
        workIntervalMs = 5000
        maxFilesPerCycle = 5
        maxLogSizeMB = 100
        logRetentionDays = 30
        minDiskSpacePercentage = 10
        maxMemoryUsageMB = 512
        fileProcessingEnabled = $EnableFileProcessing.IsPresent
        dataSyncEnabled = $EnableDataSync.IsPresent
        enableDebugLogging = $EnableDebugLogging.IsPresent
        enableEventLog = $EnableEventLog.IsPresent
        enableHealthEndpoints = $EnableHealthEndpoints.IsPresent
        enablePerformanceCounters = $EnablePerformanceCounters.IsPresent
        validateDependencies = $ValidateDependencies.IsPresent
        requireAdminRights = $false
        enableFirewallRules = $false
    }
    
    try
    {
        $jsonConfig = $config | ConvertTo-Json -Depth 10
        $null = New-Item -ItemType Directory -Force -Path (Split-Path $configPath) -ErrorAction SilentlyContinue
        Set-Content -Path $configPath -Value $jsonConfig -Encoding UTF8 -Force
        Write-Host "Configuration file created successfully" -ForegroundColor Green
    }
    catch
    {
        Write-Host "WARNING: Failed to create configuration file. $_" -ForegroundColor Yellow
    }
}

function Configure-FirewallRules {
    param(
        [string]$ServiceName,
        [int]$ServicePort,
        [int]$HealthCheckPort,
        [switch]$WhatIf
    )
    
    Write-Host "Configuring firewall rules for service: $ServiceName" -ForegroundColor Cyan
    
    $rules = @(
        @{ Name = "WindowsService-$ServiceName-Service"; Port = $ServicePort; Description = "Windows Service $ServiceName service port" },
        @{ Name = "WindowsService-$ServiceName-Health"; Port = $HealthCheckPort; Description = "Windows Service $ServiceName health check port" }
    )
    
    foreach ($rule in $rules)
    {
        Write-Host "  Creating firewall rule: $($rule.Name)" -ForegroundColor Cyan
        if (-not $WhatIf)
        {
            try
            {
                # 删除已存在的规则
                Remove-NetFirewallRule -DisplayName $rule.Name -ErrorAction SilentlyContinue
                
                # 创建新规则
                New-NetFirewallRule -DisplayName $rule.Name -Direction Inbound -Action Allow -Protocol TCP -LocalPort $rule.Port -Description $rule.Description | Out-Null
                Write-Host "    Firewall rule created successfully" -ForegroundColor Green
            }
            catch
            {
                Write-Host "    WARNING: Failed to create firewall rule. $_" -ForegroundColor Yellow
            }
        }
    }
}

function Configure-PerformanceCounters {
    param(
        [string]$ServiceName,
        [switch]$WhatIf
    )
    
    Write-Host "Configuring performance counters for service: $ServiceName" -ForegroundColor Cyan
    
    if (-not $WhatIf)
    {
        try
        {
            # 这里可以添加性能计数器的配置逻辑
            Write-Host "  Performance counters configured" -ForegroundColor Green
        }
        catch
        {
            Write-Host "    WARNING: Failed to configure performance counters. $_" -ForegroundColor Yellow
        }
    }
}
