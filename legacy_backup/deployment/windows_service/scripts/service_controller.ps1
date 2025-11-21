# Windows服务控制器
# 提供服务的启动、停止、状态检查等控制功能

param(
    [Parameter(Mandatory=$false)]
    [string]$ServiceName = "WindowsService",
    
    [Parameter(Mandatory=$false)]
    [string]$Action = "status",
    
    [Parameter(Mandatory=$false)]
    [int]$TimeoutSeconds = 60,
    
    [Parameter(Mandatory=$false)]
    [string]$LogPath = ""
)

$ErrorActionPreference = "Stop"

# 加载日志模块
$loggerPath = Join-Path $PSScriptRoot "..\utils\logger.ps1"
if (Test-Path $loggerPath) { . $loggerPath }

function Initialize-ServiceController {
    param(
        [string]$ServiceName,
        [string]$LogPath = ""
    )
    
    if (-not $LogPath) {
        $LogPath = "C:\Services\Logs\service_controller.log"
    }
    
    # 初始化日志
    Initialize-Logger -LogPath $LogPath
    Write-Log "INFO" "服务控制器初始化完成"
    Write-Log "INFO" "目标服务: $ServiceName"
}

function Get-ServiceStatus {
    param(
        [string]$ServiceName
    )
    
    try {
        $service = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
        
        if (-not $service) {
            return @{
                Exists = $false
                Status = "NotFound"
                CanStart = $false
                CanStop = $false
                Message = "服务不存在"
            }
        }
        
        $statusInfo = @{
            Exists = $true
            Name = $service.Name
            DisplayName = $service.DisplayName
            Status = $service.Status.ToString()
            StartType = $service.StartType.ToString()
            CanStart = $service.CanStart
            CanStop = $service.CanStop
            ProcessId = 0
            MemoryUsage = 0
            CPUPercent = 0
            Message = "服务状态正常"
        }
        
        # 获取进程信息
        try {
            $process = Get-WmiObject -Class Win32_Service | Where-Object { $_.Name -eq $ServiceName } | Select-Object -First 1
            if ($process -and $process.ProcessId -gt 0) {
                $proc = Get-Process -Id $process.ProcessId -ErrorAction SilentlyContinue
                if ($proc) {
                    $statusInfo.ProcessId = $proc.Id
                    $statusInfo.MemoryUsage = [math]::Round($proc.WorkingSet / 1MB, 2)
                    
                    # CPU使用率需要一些时间采样
                    $statusInfo.CPUPercent = -1  # 需要单独计算
                }
            }
        } catch {
            Write-Log "WARNING" "获取进程信息失败: $_"
        }
        
        Write-Log "INFO" "服务状态查询: $($statusInfo.Status)"
        return $statusInfo
        
    } catch {
        Write-Log "ERROR" "获取服务状态失败: $_"
        return @{
            Exists = $false
            Status = "Error"
            Message = "查询失败: $($_.Exception.Message)"
        }
    }
}

function Start-WindowsService {
    param(
        [string]$ServiceName,
        [int]$TimeoutSeconds = 60
    )
    
    try {
        Write-Log "INFO" "开始启动服务: $ServiceName"
        
        $service = Get-Service -Name $ServiceName -ErrorAction Stop
        
        if ($service.Status -eq "Running") {
            Write-Log "INFO" "服务已经在运行中"
            return @{
                Success = $true
                Message = "服务已在运行"
                Waited = 0
            }
        }
        
        # 启动服务
        Start-Service -Name $ServiceName -ErrorAction Stop
        Write-Log "INFO" "服务启动命令已发送"
        
        # 等待服务启动
        $waitSeconds = 0
        $checkInterval = 1
        
        while ($waitSeconds -lt $TimeoutSeconds) {
            Start-Sleep -Seconds $checkInterval
            $waitSeconds += $checkInterval
            
            $currentStatus = Get-ServiceStatus -ServiceName $ServiceName
            
            if ($currentStatus.Status -eq "Running") {
                Write-Log "INFO" "服务启动成功，耗时: $waitSeconds 秒"
                return @{
                    Success = $true
                    Message = "服务启动成功"
                    Waited = $waitSeconds
                }
            } elseif ($currentStatus.Status -eq "Stopped") {
                Write-Log "WARNING" "服务启动失败，已停止"
                return @{
                    Success = $false
                    Message = "服务启动失败"
                    Waited = $waitSeconds
                }
            }
        }
        
        # 超时
        Write-Log "ERROR" "服务启动超时: $TimeoutSeconds 秒"
        return @{
            Success = $false
            Message = "服务启动超时"
            Waited = $TimeoutSeconds
        }
        
    } catch {
        Write-Log "ERROR" "启动服务失败: $_"
        return @{
            Success = $false
            Message = "启动失败: $($_.Exception.Message)"
        }
    }
}

function Stop-WindowsService {
    param(
        [string]$ServiceName,
        [int]$TimeoutSeconds = 60
    )
    
    try {
        Write-Log "INFO" "开始停止服务: $ServiceName"
        
        $service = Get-Service -Name $ServiceName -ErrorAction Stop
        
        if ($service.Status -eq "Stopped") {
            Write-Log "INFO" "服务已经停止"
            return @{
                Success = $true
                Message = "服务已停止"
            }
        }
        
        # 停止服务
        Stop-Service -Name $ServiceName -ErrorAction Stop
        Write-Log "INFO" "服务停止命令已发送"
        
        # 等待服务停止
        $waitSeconds = 0
        $checkInterval = 1
        
        while ($waitSeconds -lt $TimeoutSeconds) {
            Start-Sleep -Seconds $checkInterval
            $waitSeconds += $checkInterval
            
            $currentStatus = Get-ServiceStatus -ServiceName $ServiceName
            
            if ($currentStatus.Status -eq "Stopped") {
                Write-Log "INFO" "服务停止成功，耗时: $waitSeconds 秒"
                return @{
                    Success = $true
                    Message = "服务停止成功"
                    Waited = $waitSeconds
                }
            }
        }
        
        # 强制停止
        Write-Log "WARNING" "服务停止超时，尝试强制停止"
        Stop-Service -Name $ServiceName -Force -ErrorAction SilentlyContinue
        
        Start-Sleep -Seconds 5
        $finalStatus = Get-ServiceStatus -ServiceName $ServiceName
        
        if ($finalStatus.Status -eq "Stopped") {
            Write-Log "INFO" "服务强制停止成功"
            return @{
                Success = $true
                Message = "服务强制停止成功"
            }
        } else {
            Write-Log "ERROR" "服务停止失败"
            return @{
                Success = $false
                Message = "服务停止失败"
            }
        }
        
    } catch {
        Write-Log "ERROR" "停止服务失败: $_"
        return @{
            Success = $false
            Message = "停止失败: $($_.Exception.Message)"
        }
    }
}

function Restart-WindowsService {
    param(
        [string]$ServiceName,
        [int]$TimeoutSeconds = 90
    )
    
    try {
        Write-Log "INFO" "重启服务: $ServiceName"
        
        # 停止服务
        $stopResult = Stop-WindowsService -ServiceName $ServiceName -TimeoutSeconds ($TimeoutSeconds / 2)
        if (-not $stopResult.Success) {
            return @{
                Success = $false
                Message = "停止服务失败: $($stopResult.Message)"
            }
        }
        
        # 等待短暂时间
        Start-Sleep -Seconds 3
        
        # 启动服务
        $startResult = Start-WindowsService -ServiceName $ServiceName -TimeoutSeconds ($TimeoutSeconds / 2)
        if (-not $startResult.Success) {
            return @{
                Success = $false
                Message = "启动服务失败: $($startResult.Message)"
            }
        }
        
        Write-Log "INFO" "服务重启成功"
        return @{
            Success = $true
            Message = "服务重启成功"
        }
        
    } catch {
        Write-Log "ERROR" "重启服务失败: $_"
        return @{
            Success = $false
            Message = "重启失败: $($_.Exception.Message)"
        }
    }
}

function Get-ServiceHealthCheck {
    param(
        [string]$ServiceName
    )
    
    try {
        $status = Get-ServiceStatus -ServiceName $ServiceName
        $health = @{
            OverallStatus = "Healthy"
            Checks = @()
            Issues = @()
        }
        
        # 检查服务存在性
        if (-not $status.Exists) {
            $health.OverallStatus = "Critical"
            $health.Checks += @{
                Name = "ServiceExistence"
                Status = "Failed"
                Message = "服务不存在"
            }
            $health.Issues += "服务不存在: $ServiceName"
        } else {
            $health.Checks += @{
                Name = "ServiceExistence"
                Status = "Passed"
                Message = "服务存在"
            }
        }
        
        # 检查服务状态
        if ($status.Status -eq "Running") {
            $health.Checks += @{
                Name = "ServiceStatus"
                Status = "Passed"
                Message = "服务正在运行"
            }
        } elseif ($status.Status -eq "Stopped") {
            $health.OverallStatus = "Warning"
            $health.Checks += @{
                Name = "ServiceStatus"
                Status = "Warning"
                Message = "服务已停止"
            }
            $health.Issues += "服务已停止: $ServiceName"
        } else {
            $health.OverallStatus = "Critical"
            $health.Checks += @{
                Name = "ServiceStatus"
                Status = "Failed"
                Message = "服务状态异常: $($status.Status)"
            }
            $health.Issues += "服务状态异常: $($status.Status)"
        }
        
        # 检查进程信息
        if ($status.ProcessId -gt 0) {
            $health.Checks += @{
                Name = "ProcessRunning"
                Status = "Passed"
                Message = "进程运行正常，PID: $($status.ProcessId)"
                Details = @{
                    ProcessId = $status.ProcessId
                    MemoryUsageMB = $status.MemoryUsage
                }
            }
        } else {
            $health.OverallStatus = "Warning"
            $health.Checks += @{
                Name = "ProcessRunning"
                Status = "Warning"
                Message = "未检测到进程信息"
            }
            $health.Issues += "进程信息缺失"
        }
        
        # 检查启动类型
        if ($status.StartType -eq "Automatic") {
            $health.Checks += @{
                Name = "StartType"
                Status = "Passed"
                Message = "自动启动配置正确"
            }
        } else {
            $health.Checks += @{
                Name = "StartType"
                Status = "Warning"
                Message = "启动类型: $($status.StartType)"
            }
        }
        
        Write-Log "INFO" "健康检查完成，状态: $($health.OverallStatus)"
        return $health
        
    } catch {
        Write-Log "ERROR" "健康检查失败: $_"
        return @{
            OverallStatus = "Error"
            Checks = @()
            Issues = @("健康检查过程异常: $($_.Exception.Message)")
        }
    }
}

function Get-ServiceLogs {
    param(
        [string]$ServiceName,
        [int]$Lines = 100,
        [string]$Level = "ALL"
    )
    
    try {
        # 查找Windows事件日志
        $eventLogs = @("System", "Application")
        $events = @()
        
        foreach ($logName in $eventLogs) {
            try {
                $logEvents = Get-WinEvent -FilterHashtable @{
                    LogName = $logName
                    StartTime = (Get-Date).AddHours(-24)
                } -MaxEvents $Lines -ErrorAction SilentlyContinue | Where-Object {
                    $_.Message -like "*$ServiceName*" -or $_.ProviderName -like "*$ServiceName*"
                }
                
                if ($logEvents) {
                    $events += $logEvents
                }
            } catch {
                Write-Log "WARNING" "读取事件日志失败: $logName - $_"
            }
        }
        
        # 按时间排序
        $events = $events | Sort-Object TimeCreated -Descending | Select-Object -First $Lines
        
        Write-Log "INFO" "获取服务日志完成，事件数量: $($events.Count)"
        
        return $events
        
    } catch {
        Write-Log "ERROR" "获取服务日志失败: $_"
        return @()
    }
}

# 主函数
function Main {
    Initialize-ServiceController -ServiceName $ServiceName -LogPath $LogPath
    
    Write-Log "INFO" "服务控制器执行 - 操作: $Action"
    
    switch ($Action.ToLower()) {
        "status" {
            $result = Get-ServiceStatus -ServiceName $ServiceName
            Write-Host "`n服务状态:" -ForegroundColor Cyan
            Write-Host "名称: $($result.Name)" -ForegroundColor White
            Write-Host "显示名称: $($result.DisplayName)" -ForegroundColor White
            Write-Host "状态: $($result.Status)" -ForegroundColor $(if($result.Status -eq "Running") {"Green"} else {"Yellow"})
            Write-Host "启动类型: $($result.StartType)" -ForegroundColor White
            if ($result.ProcessId -gt 0) {
                Write-Host "进程ID: $($result.ProcessId)" -ForegroundColor White
                Write-Host "内存使用: $($result.MemoryUsage) MB" -ForegroundColor White
            }
        }
        
        "start" {
            $result = Start-WindowsService -ServiceName $ServiceName -TimeoutSeconds $TimeoutSeconds
            if ($result.Success) {
                Write-Host "`n✅ 服务启动成功" -ForegroundColor Green
            } else {
                Write-Host "`n❌ 服务启动失败: $($result.Message)" -ForegroundColor Red
                exit 1
            }
        }
        
        "stop" {
            $result = Stop-WindowsService -ServiceName $ServiceName -TimeoutSeconds $TimeoutSeconds
            if ($result.Success) {
                Write-Host "`n✅ 服务停止成功" -ForegroundColor Green
            } else {
                Write-Host "`n❌ 服务停止失败: $($result.Message)" -ForegroundColor Red
                exit 1
            }
        }
        
        "restart" {
            $result = Restart-WindowsService -ServiceName $ServiceName -TimeoutSeconds $TimeoutSeconds
            if ($result.Success) {
                Write-Host "`n✅ 服务重启成功" -ForegroundColor Green
            } else {
                Write-Host "`n❌ 服务重启失败: $($result.Message)" -ForegroundColor Red
                exit 1
            }
        }
        
        "health" {
            $health = Get-ServiceHealthCheck -ServiceName $ServiceName
            Write-Host "`n健康检查结果:" -ForegroundColor Cyan
            Write-Host "总体状态: $($health.OverallStatus)" -ForegroundColor $(switch($health.OverallStatus) {
                "Healthy" {"Green"}
                "Warning" {"Yellow"} 
                "Critical" {"Red"}
                default {"White"}
            })
            
            Write-Host "`n检查项目:" -ForegroundColor Cyan
            foreach ($check in $health.Checks) {
                $color = switch($check.Status) {
                    "Passed" {"Green"}
                    "Warning" {"Yellow"}
                    "Failed" {"Red"}
                    default {"White"}
                }
                Write-Host "  $($check.Name): $($check.Message)" -ForegroundColor $color
            }
            
            if ($health.Issues.Count -gt 0) {
                Write-Host "`n发现问题:" -ForegroundColor Red
                foreach ($issue in $health.Issues) {
                    Write-Host "  - $issue" -ForegroundColor Red
                }
            }
        }
        
        "logs" {
            $events = Get-ServiceLogs -ServiceName $ServiceName -Lines $Lines
            Write-Host "`n最近的服务日志 ($($events.Count) 条):" -ForegroundColor Cyan
            foreach ($event in $events) {
                $timestamp = $event.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss')
                Write-Host "[$timestamp] $($event.Message)" -ForegroundColor White
            }
        }
        
        default {
            Write-Host "不支持的操作: $Action" -ForegroundColor Red
            Write-Host "支持的操作: status, start, stop, restart, health, logs" -ForegroundColor Yellow
            exit 1
        }
    }
}

# 执行主函数
if ($MyInvocation.InvocationName -ne '.') {
    Main
}