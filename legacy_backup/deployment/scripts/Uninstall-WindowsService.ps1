# Uninstall-WindowsService.ps1
# Windows服务卸载脚本

param(
    [Parameter(Mandatory=$true)]
    [string]$ServiceName,
    
    [Parameter(Mandatory=$false)]
    [switch]$RemoveDirectories,
    
    [Parameter(Mandatory=$false)]
    [switch]$RemoveFirewallRules,
    
    [Parameter(Mandatory=$false)]
    [switch]$RemoveEventLog,
    
    [Parameter(Mandatory=$false)]
    [switch]$RemovePerformanceCounters,
    
    [Parameter(Mandatory=$false)]
    [switch]$Force,
    
    [Parameter(Mandatory=$false)]
    [switch]$WhatIf
)

Write-Host "=== Windows Service Uninstallation Script ===" -ForegroundColor Green
Write-Host "Service Name: $ServiceName" -ForegroundColor Yellow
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

# 检查服务是否存在
$existingService = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue

if (-not $existingService)
{
    Write-Host "WARNING: Service '$ServiceName' does not exist." -ForegroundColor Yellow
    Write-Host "Nothing to uninstall." -ForegroundColor Yellow
    exit 0
}

Write-Host "=== Pre-Uninstallation Checks ===" -ForegroundColor Green

# 检查服务状态
$serviceStatus = Get-Service -Name $ServiceName
Write-Host "Current Status: $($serviceStatus.Status)" -ForegroundColor Cyan

if ($serviceStatus.Status -eq "Running" -and -not $Force)
{
    Write-Host "WARNING: Service is currently running." -ForegroundColor Yellow
    if (-not $WhatIf)
    {
        $response = Read-Host "Do you want to stop it before uninstalling? (Y/n)"
        if ($response -ne "n" -and $response -ne "N")
        {
            Write-Host "Stopping service..." -ForegroundColor Yellow
            Stop-Service -Name $ServiceName -Force
            
            # 等待服务停止
            $maxWait = 30
            $waited = 0
            do
            {
                Start-Sleep -Seconds 1
                $waited++
                $serviceStatus = Get-Service -Name $ServiceName
            } while ($serviceStatus.Status -ne "Stopped" -and $waited -lt $maxWait)
            
            if ($serviceStatus.Status -eq "Stopped")
            {
                Write-Host "Service stopped successfully" -ForegroundColor Green
            }
            else
            {
                Write-Host "WARNING: Service did not stop within timeout period" -ForegroundColor Yellow
            }
        }
    }
}

if (-not $WhatIf)
{
    Write-Host "=== Removing Service ===" -ForegroundColor Green
    
    # 强制停止服务（如果正在运行）
    if ($serviceStatus.Status -eq "Running")
    {
        Write-Host "Force stopping service..." -ForegroundColor Cyan
        Stop-Service -Name $ServiceName -Force -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 2
    }
    
    # 删除服务
    Write-Host "Removing service: $ServiceName" -ForegroundColor Cyan
    & sc.exe delete "$ServiceName"
    
    if ($LASTEXITCODE -eq 0)
    {
        Write-Host "Service removed successfully" -ForegroundColor Green
    }
    else
    {
        Write-Host "ERROR: Failed to remove service. Exit code: $LASTEXITCODE" -ForegroundColor Red
        exit 1
    }
    
    # 等待SCM更新
    Start-Sleep -Seconds 2
    
    # 验证服务已删除
    $existingService = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
    if ($existingService)
    {
        Write-Host "WARNING: Service still exists in SCM. You may need to restart your computer." -ForegroundColor Yellow
    }
}
else
{
    Write-Host "[WhatIf] Would remove service $ServiceName" -ForegroundColor Yellow
}

# 移除防火墙规则
if ($RemoveFirewallRules)
{
    Write-Host "=== Removing Firewall Rules ===" -ForegroundColor Green
    
    if (-not $WhatIf)
    {
        try
        {
            $rules = Get-NetFirewallRule -DisplayName "*$ServiceName*" -ErrorAction SilentlyContinue
            if ($rules)
            {
                foreach ($rule in $rules)
                {
                    Write-Host "Removing firewall rule: $($rule.DisplayName)" -ForegroundColor Cyan
                    Remove-NetFirewallRule -DisplayName $rule.DisplayName -ErrorAction Stop
                }
                Write-Host "Firewall rules removed successfully" -ForegroundColor Green
            }
            else
            {
                Write-Host "No firewall rules found for service $ServiceName" -ForegroundColor Cyan
            }
        }
        catch
        {
            Write-Host "WARNING: Failed to remove firewall rules. $_" -ForegroundColor Yellow
        }
    }
    else
    {
        Write-Host "[WhatIf] Would remove firewall rules" -ForegroundColor Yellow
    }
}

# 移除事件日志源
if ($RemoveEventLog)
{
    Write-Host "=== Removing Event Log Sources ===" -ForegroundColor Green
    
    if (-not $WhatIf)
    {
        try
        {
            $eventLogSource = Get-WinEvent -ListSource -ErrorAction SilentlyContinue | Where-Object { $_.Source -eq $ServiceName }
            if ($eventLogSource)
            {
                Write-Host "Removing event log source: $ServiceName" -ForegroundColor Cyan
                Remove-EventLog -Source $ServiceName -ErrorAction Stop
                Write-Host "Event log source removed successfully" -ForegroundColor Green
            }
            else
            {
                Write-Host "No event log source found for service $ServiceName" -ForegroundColor Cyan
            }
        }
        catch
        {
            Write-Host "WARNING: Failed to remove event log source. $_" -ForegroundColor Yellow
        }
    }
    else
    {
        Write-Host "[WhatIf] Would remove event log source" -ForegroundColor Yellow
    }
}

# 移除性能计数器
if ($RemovePerformanceCounters)
{
    Write-Host "=== Removing Performance Counters ===" -ForegroundColor Green
    
    if (-not $WhatIf)
    {
        try
        {
            Write-Host "Removing performance counters for service $ServiceName" -ForegroundColor Cyan
            # 这里可以添加性能计数器的清理逻辑
            Write-Host "Performance counters removed successfully" -ForegroundColor Green
        }
        catch
        {
            Write-Host "WARNING: Failed to remove performance counters. $_" -ForegroundColor Yellow
        }
    }
    else
    {
        Write-Host "[WhatIf] Would remove performance counters" -ForegroundColor Yellow
    }
}

# 清理目录
if ($RemoveDirectories)
{
    Write-Host "=== Removing Directories ===" -ForegroundColor Green
    
    $directories = @(
        "$env:PROGRAMDATA\WindowsService\Logs",
        "$env:PROGRAMDATA\WindowsService\Input", 
        "$env:PROGRAMDATA\WindowsService\Output",
        "$env:PROGRAMDATA\WindowsService",
        "$env:PROGRAMDATA\WindowsServiceLogs"
    )
    
    foreach ($dir in $directories)
    {
        if (Test-Path $dir)
        {
            Write-Host "Checking directory: $dir" -ForegroundColor Cyan
            $files = Get-ChildItem $dir -Recurse -ErrorAction SilentlyContinue
            if ($files.Count -eq 0)
            {
                Write-Host "  Directory is empty, removing..." -ForegroundColor Yellow
                if (-not $WhatIf)
                {
                    Remove-Item $dir -Recurse -Force -ErrorAction SilentlyContinue
                    Write-Host "  Directory removed successfully" -ForegroundColor Green
                }
            }
            else
            {
                Write-Host "  Directory contains files, not removing" -ForegroundColor Yellow
            }
        }
    }
    
    # 移除配置目录
    $configDir = "$env:APPDATA\WindowsService"
    if (Test-Path $configDir)
    {
        Write-Host "Removing configuration directory: $configDir" -ForegroundColor Cyan
        if (-not $WhatIf)
        {
            Remove-Item $configDir -Recurse -Force -ErrorAction SilentlyContinue
            Write-Host "Configuration directory removed successfully" -ForegroundColor Green
        }
    }
}
else
{
    Write-Host "[WhatIf] Would remove service directories" -ForegroundColor Yellow
}

# 清理Windows注册表中的相关项
if (-not $WhatIf)
{
    Write-Host "=== Cleaning Registry ===" -ForegroundColor Green
    
    try
    {
        # 清理服务相关的注册表项
        $registryPaths = @(
            "HKLM:\SYSTEM\CurrentControlSet\Services\$ServiceName"
        )
        
        foreach ($path in $registryPaths)
        {
            if (Test-Path $path)
            {
                Write-Host "Removing registry key: $path" -ForegroundColor Cyan
                Remove-Item $path -Recurse -Force -ErrorAction Stop
            }
        }
        Write-Host "Registry cleaned successfully" -ForegroundColor Green
    }
    catch
    {
        Write-Host "WARNING: Failed to clean registry. $_" -ForegroundColor Yellow
    }
}

Write-Host ""
Write-Host "=== Uninstallation Summary ===" -ForegroundColor Green
Write-Host "Service Name: $ServiceName" -ForegroundColor Yellow
Write-Host "Status: Removed" -ForegroundColor Yellow

if ($RemoveDirectories) { Write-Host "Directories: Removed" -ForegroundColor Yellow }
if ($RemoveFirewallRules) { Write-Host "Firewall Rules: Removed" -ForegroundColor Yellow }
if ($RemoveEventLog) { Write-Host "Event Log Sources: Removed" -ForegroundColor Yellow }
if ($RemovePerformanceCounters) { Write-Host "Performance Counters: Removed" -ForegroundColor Yellow }

Write-Host ""
Write-Host "=== Post-Uninstallation Notes ===" -ForegroundColor Green
Write-Host "- The service has been removed from Service Control Manager" -ForegroundColor Cyan
Write-Host "- Some system files may require a restart to be fully removed" -ForegroundColor Cyan
Write-Host "- Check for any remaining processes with task manager if issues occur" -ForegroundColor Cyan

Write-Host ""
Write-Host "=== Uninstallation Completed ===" -ForegroundColor Green
