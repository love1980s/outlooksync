# Test-WindowsServiceHealth.ps1
# Windows服务健康检查和诊断脚本

param(
    [Parameter(Mandatory=$false)]
    [string]$ServiceName = "WindowsServiceTemplate",
    
    [Parameter(Mandatory=$false)]
    [int]$HealthCheckPort = 8081,
    
    [Parameter(Mandatory=$false)]
    [switch]$CheckEventLogs,
    
    [Parameter(Mandatory=$false)]
    [switch]$CheckFilePermissions,
    
    [Parameter(Mandatory=$false)]
    [switch]$CheckPerformance,
    
    [Parameter(Mandatory=$false)]
    [switch]$CheckDependencies,
    
    [Parameter(Mandatory=$false)]
    [switch]$Detailed,
    
    [Parameter(Mandatory=$false)]
    [switch]$ExportReport,
    
    [Parameter(Mandatory=$false)]
    [string]$ReportPath = ""
)

Write-Host "=== Windows Service Health Check ===" -ForegroundColor Green
Write-Host "Service Name: $ServiceName" -ForegroundColor Yellow
Write-Host ""

$startTime = Get-Date
$healthResults = @{
    OverallStatus = "Unknown"
    Checks = @{}
    Issues = @()
    Warnings = @()
    Summary = @{}
}

# 1. 检查服务状态
Write-Host "=== Service Status Check ===" -ForegroundColor Green
$serviceResult = Check-ServiceStatus -ServiceName $ServiceName
$healthResults.Checks["ServiceStatus"] = $serviceResult

if (-not $serviceResult.IsHealthy)
{
    $healthResults.OverallStatus = "Unhealthy"
    $healthResults.Issues += "Service is not running"
}

# 2. 检查健康端点
Write-Host ""
Write-Host "=== Health Endpoint Check ===" -ForegroundColor Green
$endpointResult = Check-HealthEndpoint -ServiceName $ServiceName -Port $HealthCheckPort
$healthResults.Checks["HealthEndpoint"] = $endpointResult

if (-not $endpointResult.IsHealthy)
{
    $healthResults.OverallStatus = "Unhealthy"
    $healthResults.Issues += "Health endpoint is not responding"
}

# 3. 检查文件权限
if ($CheckFilePermissions)
{
    Write-Host ""
    Write-Host "=== File Permissions Check ===" -ForegroundColor Green
    $permissionsResult = Check-FilePermissions -ServiceName $ServiceName
    $healthResults.Checks["FilePermissions"] = $permissionsResult
    
    if (-not $permissionsResult.IsHealthy)
    {
        $healthResults.Warnings += "File permission issues detected"
    }
}

# 4. 检查事件日志
if ($CheckEventLogs)
{
    Write-Host ""
    Write-Host "=== Event Log Check ===" -ForegroundColor Green
    $eventLogResult = Check-EventLogs -ServiceName $ServiceName
    $healthResults.Checks["EventLogs"] = $eventLogResult
    
    if ($eventLogResult.ErrorCount -gt 0)
    {
        $healthResults.Warnings += "$($eventLogResult.ErrorCount) error events found in logs"
    }
}

# 5. 检查性能指标
if ($CheckPerformance)
{
    Write-Host ""
    Write-Host "=== Performance Check ===" -ForegroundColor Green
    $performanceResult = Check-Performance -ServiceName $ServiceName
    $healthResults.Checks["Performance"] = $performanceResult
    
    if (-not $performanceResult.IsHealthy)
    {
        $healthResults.Warnings += "Performance issues detected"
    }
}

# 6. 检查依赖
if ($CheckDependencies)
{
    Write-Host ""
    Write-Host "=== Dependencies Check ===" -ForegroundColor Green
    $dependenciesResult = Check-Dependencies -ServiceName $ServiceName
    $healthResults.Checks["Dependencies"] = $dependenciesResult
    
    if (-not $dependenciesResult.IsHealthy)
    {
        $healthResults.Issues += "Service dependencies are not available"
    }
}

# 计算整体健康状态
if ($healthResults.Issues.Count -eq 0 -and $healthResults.Warnings.Count -eq 0)
{
    $healthResults.OverallStatus = "Healthy"
}
elseif ($healthResults.Issues.Count -eq 0 -and $healthResults.Warnings.Count -gt 0)
{
    $healthResults.OverallStatus = "Warning"
}

# 生成报告摘要
$endTime = Get-Date
$healthResults.Summary = @{
    ServiceName = $ServiceName
    HealthStatus = $healthResults.OverallStatus
    CheckTime = $endTime
    Duration = ($endTime - $startTime).TotalSeconds
    IssuesCount = $healthResults.Issues.Count
    WarningsCount = $healthResults.Warnings.Count
    ChecksCount = $healthResults.Checks.Count
}

# 显示结果
Write-Host ""
Write-Host "=== Health Check Results ===" -ForegroundColor Green

# 状态摘要
switch ($healthResults.OverallStatus)
{
    "Healthy"
    {
        Write-Host "Overall Status: HEALTHY" -ForegroundColor Green
    }
    "Warning"
    {
        Write-Host "Overall Status: WARNING" -ForegroundColor Yellow
    }
    "Unhealthy"
    {
        Write-Host "Overall Status: UNHEALTHY" -ForegroundColor Red
    }
    default
    {
        Write-Host "Overall Status: UNKNOWN" -ForegroundColor Gray
    }
}

# 检查结果
foreach ($checkName in $healthResults.Checks.Keys)
{
    $check = $healthResults.Checks[$checkName]
    $status = if ($check.IsHealthy) { "PASS" } else { "FAIL" }
    $color = if ($check.IsHealthy) { "Green" } else { "Red" }
    
    Write-Host "  $checkName`: $status" -ForegroundColor $color
}

# 问题详情
if ($healthResults.Issues.Count -gt 0)
{
    Write-Host ""
    Write-Host "Issues:" -ForegroundColor Red
    foreach ($issue in $healthResults.Issues)
    {
        Write-Host "  - $issue" -ForegroundColor Red
    }
}

if ($healthResults.Warnings.Count -gt 0)
{
    Write-Host ""
    Write-Host "Warnings:" -ForegroundColor Yellow
    foreach ($warning in $healthResults.Warnings)
    {
        Write-Host "  - $warning" -ForegroundColor Yellow
    }
}

# 详细报告
if ($Detailed)
{
    Write-Host ""
    Write-Host "=== Detailed Check Results ===" -ForegroundColor Green
    
    foreach ($checkName in $healthResults.Checks.Keys)
    {
        $check = $healthResults.Checks[$checkName]
        Write-Host ""
        Write-Host "$checkName Details:" -ForegroundColor Cyan
        
        foreach ($detail in $check.Details.Keys)
        {
            Write-Host "  $detail`: $($check.Details[$detail])" -ForegroundColor White
        }
    }
}

# 导出报告
if ($ExportReport)
{
    if ([string]::IsNullOrEmpty($ReportPath))
    {
        $timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
        $ReportPath = "$env:TEMP\WindowsServiceHealth_$ServiceName`_$timestamp.json"
    }
    
    Write-Host ""
    Write-Host "=== Exporting Health Report ===" -ForegroundColor Green
    Write-Host "Report Path: $ReportPath" -ForegroundColor Cyan
    
    try
    {
        $report = @{
            GeneratedAt = Get-Date
            ServiceName = $ServiceName
            Results = $healthResults
        }
        
        $report | ConvertTo-Json -Depth 10 | Set-Content -Path $ReportPath -Encoding UTF8
        Write-Host "Health report exported successfully" -ForegroundColor Green
    }
    catch
    {
        Write-Host "WARNING: Failed to export health report - $_" -ForegroundColor Yellow
    }
}

Write-Host ""
Write-Host "=== Health Check Completed ===" -ForegroundColor Green

# 设置退出代码
switch ($healthResults.OverallStatus)
{
    "Healthy" { exit 0 }
    "Warning" { exit 1 }
    "Unhealthy" { exit 2 }
    default { exit 3 }
}

# 辅助函数
function Check-ServiceStatus {
    param([string]$ServiceName)
    
    try
    {
        $service = Get-Service -Name $ServiceName -ErrorAction Stop
        $isHealthy = $service.Status -eq "Running"
        
        return @{
            IsHealthy = $isHealthy
            Details = @{
                Status = $service.Status
                StartType = $service.StartType
                StatusChangedOn = $service.StatusChangedOn
            }
        }
    }
    catch
    {
        return @{
            IsHealthy = $false
            Details = @{
                Error = "Service not found or inaccessible"
            }
        }
    }
}

function Check-HealthEndpoint {
    param(
        [string]$ServiceName,
        [int]$Port
    )
    
    try
    {
        $uri = "http://localhost:$Port/health/"
        $response = Invoke-WebRequest -Uri $uri -TimeoutSec 10 -ErrorAction Stop
        
        $isHealthy = $response.StatusCode -eq 200
        
        try
        {
            $healthData = $response.Content | ConvertFrom-Json -ErrorAction Stop
            $details = @{
                StatusCode = $response.StatusCode
                ResponseTime = $response.ResponseTime.TotalMilliseconds
                HealthStatus = $healthData.status
                IsHealthy = $healthData.isHealthy
                Uptime = $healthData.uptime
            }
        }
        catch
        {
            $details = @{
                StatusCode = $response.StatusCode
                ResponseTime = $response.ResponseTime.TotalMilliseconds
                RawResponse = $response.Content
            }
        }
        
        return @{
            IsHealthy = $isHealthy
            Details = $details
        }
    }
    catch
    {
        return @{
            IsHealthy = $false
            Details = @{
                Error = "Health endpoint not accessible"
                Exception = $_.Exception.Message
            }
        }
    }
}

function Check-FilePermissions {
    param([string]$ServiceName)
    
    $paths = @(
        "$env:PROGRAMDATA\WindowsService\Logs",
        "$env:PROGRAMDATA\WindowsService\Input",
        "$env:PROGRAMDATA\WindowsService\Output"
    )
    
    $permissionsResult = @{
        IsHealthy = $true
        Details = @{}
    }
    
    foreach ($path in $paths)
    {
        if (Test-Path $path)
        {
            try
            {
                $acl = Get-Acl $path -ErrorAction Stop
                $permissionsResult.Details[$path] = "Accessible"
                
                # 检查服务账户权限
                $account = "NT AUTHORITY\LOCAL SERVICE"
                $hasPermission = $false
                
                foreach ($accessRule in $acl.Access)
                {
                    if ($accessRule.IdentityReference -eq $account)
                    {
                        $hasPermission = $true
                        $permissionsResult.Details[$path] += " - Account has access"
                        break
                    }
                }
                
                if (-not $hasPermission)
                {
                    $permissionsResult.Details[$path] += " - WARNING: Service account may not have access"
                    $permissionsResult.IsHealthy = $false
                }
            }
            catch
            {
                $permissionsResult.Details[$path] = "ERROR: $_"
                $permissionsResult.IsHealthy = $false
            }
        }
        else
        {
            $permissionsResult.Details[$path] = "Directory not found"
            $permissionsResult.IsHealthy = $false
        }
    }
    
    return $permissionsResult
}

function Check-EventLogs {
    param([string]$ServiceName)
    
    try
    {
        $events = Get-WinEvent -FilterHashtable @{
            LogName = "Application"
            Source = $ServiceName
        } -MaxEvents 100 -ErrorAction SilentlyContinue
        
        $errorCount = $events | Where-Object { $_.LevelDisplayName -eq "Error" } | Measure-Object | Select-Object -ExpandProperty Count
        $warningCount = $events | Where-Object { $_.LevelDisplayName -eq "Warning" } | Measure-Object | Select-Object -ExpandProperty Count
        
        return @{
            IsHealthy = $errorCount -eq 0
            Details = @{
                TotalEvents = $events.Count
                ErrorCount = $errorCount
                WarningCount = $warningCount
                LastEvent = if ($events.Count -gt 0) { $events[0].TimeCreated } else { "No events" }
            }
        }
    }
    catch
    {
        return @{
            IsHealthy = $false
            Details = @{
                Error = "Failed to access event logs"
                Exception = $_.Exception.Message
            }
        }
    }
}

function Check-Performance {
    param([string]$ServiceName)
    
    try
    {
        $process = Get-Process -Name $ServiceName -ErrorAction SilentlyContinue
        $isHealthy = $true
        $details = @{}
        
        if ($process)
        {
            $memoryMB = $process.WorkingSet64 / 1024 / 1024
            $cpuTime = $process.TotalProcessorTime.TotalMilliseconds
            
            $details.MemoryUsageMB = $memoryMB
            $details.CPUTimeMs = $cpuTime
            $details.ThreadCount = $process.Threads.Count
            $details.HandleCount = $process.HandleCount
            
            # 检查内存使用
            if ($memoryMB -gt 512) # 假设512MB是阈值
            {
                $isHealthy = $false
                $details.MemoryWarning = "High memory usage"
            }
        }
        else
        {
            $details.Error = "Service process not found"
            $isHealthy = $false
        }
        
        return @{
            IsHealthy = $isHealthy
            Details = $details
        }
    }
    catch
    {
        return @{
            IsHealthy = $false
            Details = @{
                Error = "Failed to collect performance data"
                Exception = $_.Exception.Message
            }
        }
    }
}

function Check-Dependencies {
    param([string]$ServiceName)
    
    try
    {
        $service = Get-Service -Name $ServiceName -ErrorAction Stop
        $dependencies = $service.ServicesDependedOn
        
        $isHealthy = $true
        $details = @{}
        
        if ($dependencies.Count -gt 0)
        {
            foreach ($dep in $dependencies)
            {
                $depService = Get-Service -Name $dep.Name -ErrorAction SilentlyContinue
                if ($depService)
                {
                    $details[$dep.Name] = $depService.Status
                    if ($depService.Status -ne "Running")
                    {
                        $isHealthy = $false
                        $details[$dep.Name] += " (Not Running)"
                    }
                }
                else
                {
                    $details[$dep.Name] = "Not Found"
                    $isHealthy = $false
                }
            }
        }
        else
        {
            $details.NoDependencies = "No dependencies configured"
        }
        
        return @{
            IsHealthy = $isHealthy
            Details = $details
        }
    }
    catch
    {
        return @{
            IsHealthy = $false
            Details = @{
                Error = "Failed to check dependencies"
                Exception = $_.Exception.Message
            }
        }
    }
}
