# Windows服务卸载脚本
# 安全地卸载Windows服务和相关文件

param(
    [Parameter(Mandatory=$false)]
    [string]$ServiceName = "WindowsService",
    
    [Parameter(Mandatory=$false)]
    [string]$InstallPath = "C:\Services\WindowsService",
    
    [Parameter(Mandatory=$false)]
    [string]$BackupPath = "",
    
    [Parameter(Mandatory=$false)]
    [switch]$Force = $false,
    
    [Parameter(Mandatory=$false)]
    [switch]$KeepLogs = $false,
    
    [Parameter(Mandatory=$false)]
    [switch]$KeepConfig = $false,
    
    [Parameter(Mandatory=$false)]
    [int]$TimeoutSeconds = 60,
    
    [Parameter(Mandatory=$false)]
    [string]$LogPath = "C:\Services\Logs\uninstall.log"
)

$ErrorActionPreference = "Stop"

# 加载工具模块
$loggerPath = Join-Path $PSScriptRoot "..\utils\logger.ps1"
if (Test-Path $loggerPath) { . $loggerPath }

$serviceControllerPath = Join-Path $PSScriptRoot "service_controller.ps1"
if (Test-Path $serviceControllerPath) { . $serviceControllerPath }

function Initialize-Uninstaller {
    param(
        [string]$ServiceName,
        [string]$InstallPath,
        [string]$BackupPath,
        [string]$LogPath
    )
    
    # 初始化日志
    Initialize-Logger -LogPath $LogPath
    Write-Log "INFO" "Windows服务卸载器初始化"
    Write-Log "INFO" "服务名称: $ServiceName"
    Write-Log "INFO" "安装路径: $InstallPath"
    Write-Log "INFO" "备份路径: $BackupPath"
    
    # 检查管理员权限
    if (-NOT ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole] "Administrator")) {
        throw "需要管理员权限运行卸载脚本"
    }
    
    # 验证路径
    if (-not (Test-Path $InstallPath)) {
        Write-Log "WARNING" "安装路径不存在: $InstallPath"
        $installExists = $false
    } else {
        $installExists = $true
    }
    
    # 检查服务是否存在
    try {
        $service = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
        $serviceExists = $service -ne $null
    } catch {
        $serviceExists = $false
    }
    
    return @{
        InstallExists = $installExists
        ServiceExists = $serviceExists
        Service = if ($serviceExists) { $service } else { $null }
    }
}

function Backup-ServiceData {
    param(
        [string]$ServiceName,
        [string]$InstallPath,
        [string]$BackupPath
    )
    
    try {
        Write-Log "INFO" "开始备份服务数据"
        
        if (-not $BackupPath) {
            $BackupPath = Join-Path $PSScriptRoot "..\backups\$ServiceName\$(Get-Date -Format 'yyyyMMdd_HHmmss')"
        }
        
        # 创建备份目录
        if (-not (Test-Path $BackupPath)) {
            New-Item -ItemType Directory -Path $BackupPath -Force | Out-Null
            Write-Log "INFO" "创建备份目录: $BackupPath"
        }
        
        # 备份文件列表
        $backupItems = @()
        
        # 备份安装目录
        if (Test-Path $InstallPath) {
            $installBackup = Join-Path $BackupPath "install"
            Copy-Item $InstallPath $installBackup -Recurse -Force
            $backupItems += "安装目录 ($InstallPath)"
            Write-Log "INFO" "备份安装目录完成"
        }
        
        # 备份Windows事件日志
        try {
            $eventLogs = Get-WinEvent -ListLog * -ErrorAction SilentlyContinue | Where-Object {
                $_.RecordCount -gt 0 -and (
                    $_.LogName -eq "System" -or 
                    $_.LogName -eq "Application" -or 
                    $_.LogName -eq "Security"
                )
            }
            
            $eventBackup = Join-Path $BackupPath "event_logs"
            New-Item -ItemType Directory -Path $eventBackup -Force | Out-Null
            
            foreach ($log in $eventLogs) {
                try {
                    $logFile = $log.LogFilePath
                    if (Test-Path $logFile) {
                        $backupFile = Join-Path $eventBackup "$(Split-Path $logFile -Leaf)"
                        Copy-Item $logFile $backupFile -Force
                        $backupItems += "事件日志 ($($log.LogName))"
                    }
                } catch {
                    Write-Log "WARNING" "备份事件日志失败: $($log.LogName) - $_"
                }
            }
            Write-Log "INFO" "备份事件日志完成"
        } catch {
            Write-Log "WARNING" "事件日志备份失败: $_"
        }
        
        # 生成备份清单
        $backupManifest = @{
            timestamp = Get-Date
            serviceName = $ServiceName
            installPath = $InstallPath
            backupPath = $BackupPath
            backedUpItems = $backupItems
            fileCount = (Get-ChildItem $BackupPath -Recurse -File).Count
            totalSize = (Get-ChildItem $BackupPath -Recurse -File | Measure-Object -Property Length -Sum).Sum
            checksum = (Get-ChildItem $BackupPath -Recurse -File | ForEach-Object { $_.Name + ":" + $_.Length } | Get-Hash | ForEach-Object { $_.HashString })
        }
        
        $manifestJson = $backupManifest | ConvertTo-Json -Depth 3
        $manifestPath = Join-Path $BackupPath "backup_manifest.json"
        $manifestJson | Out-File -FilePath $manifestPath -Encoding UTF8
        
        Write-Log "INFO" "备份完成，文件数: $($backupManifest.fileCount)，总大小: $($backupManifest.totalSize) 字节"
        Write-Log "INFO" "备份清单: $manifestPath"
        
        return @{
            Success = $true
            BackupPath = $BackupPath
            ManifestPath = $manifestPath
            Items = $backupItems
            FileCount = $backupManifest.fileCount
            TotalSize = $backupManifest.totalSize
        }
        
    } catch {
        Write-Log "ERROR" "备份数据失败: $_"
        return @{
            Success = $false
            Message = $_.Exception.Message
        }
    }
}

function Stop-AndRemoveService {
    param(
        [string]$ServiceName,
        [int]$TimeoutSeconds = 60
    )
    
    try {
        Write-Log "INFO" "停止并删除服务: $ServiceName"
        
        # 检查服务是否存在
        try {
            $service = Get-Service -Name $ServiceName -ErrorAction Stop
            $serviceExists = $true
        } catch {
            Write-Log "INFO" "服务不存在: $ServiceName"
            return @{
                Success = $true
                Message = "服务不存在"
                AlreadyStopped = $true
            }
        }
        
        # 停止服务
        if ($service.Status -eq "Running") {
            Write-Log "INFO" "停止运行中的服务..."
            $service | Stop-Service -Force -ErrorAction Stop
            
            # 等待服务停止
            $waitSeconds = 0
            while ($waitSeconds -lt $TimeoutSeconds) {
                Start-Sleep -Seconds 2
                $waitSeconds += 2
                
                try {
                    $currentService = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
                    if (-not $currentService -or $currentService.Status -eq "Stopped") {
                        Write-Log "INFO" "服务停止成功，耗时: $waitSeconds 秒"
                        break
                    }
                } catch {
                    Write-Log "INFO" "服务已停止"
                    break
                }
            }
        } else {
            Write-Log "INFO" "服务未运行，状态: $($service.Status)"
        }
        
        # 禁用服务
        try {
            Set-Service -Name $ServiceName -StartupType Disabled -ErrorAction SilentlyContinue
            Write-Log "INFO" "服务已禁用"
        } catch {
            Write-Log "WARNING" "禁用服务失败: $_"
        }
        
        # 删除服务
        try {
            $result = sc.exe delete $ServiceName
            if ($LASTEXITCODE -eq 0) {
                Write-Log "INFO" "服务删除成功"
                
                # 等待一下确保服务完全删除
                Start-Sleep -Seconds 3
                
                # 验证服务已删除
                try {
                    Get-Service -Name $ServiceName -ErrorAction Stop
                    Write-Log "WARNING" "服务可能未完全删除，但命令执行成功"
                } catch {
                    Write-Log "INFO" "服务已确认删除"
                }
                
                return @{
                    Success = $true
                    Message = "服务删除成功"
                }
            } else {
                throw "SC.exe 删除服务失败"
            }
        } catch {
            Write-Log "ERROR" "删除服务失败: $_"
            return @{
                Success = $false
                Message = $_.Exception.Message
            }
        }
        
    } catch {
        Write-Log "ERROR" "停止和删除服务失败: $_"
        return @{
            Success = $false
            Message = $_.Exception.Message
        }
    }
}

function Remove-ServiceFiles {
    param(
        [string]$InstallPath,
        [bool]$KeepLogs = $false,
        [bool]$KeepConfig = $false
    )
    
    try {
        Write-Log "INFO" "清理服务文件"
        
        if (-not (Test-Path $InstallPath)) {
            Write-Log "INFO" "安装路径不存在，跳过文件清理"
            return @{
                Success = $true
                Message = "安装路径不存在"
            }
        }
        
        # 构建要保留的路径列表
        $keepPaths = @()
        if ($KeepLogs) {
            $keepPaths += Join-Path $InstallPath "Logs"
        }
        if ($KeepConfig) {
            $keepPaths += Join-Path $InstallPath "config*.json"
            $keepPaths += Join-Path $InstallPath "*.config"
        }
        
        $removedItems = @()
        $totalSize = 0
        
        # 删除文件和目录
        $items = Get-ChildItem $InstallPath -Recurse
        
        foreach ($item in $items) {
            try {
                $shouldKeep = $false
                
                # 检查是否应该保留
                foreach ($keepPath in $keepPaths) {
                    if ($item.FullName -like $keepPath -or $item.FullName.StartsWith($keepPath)) {
                        $shouldKeep = $true
                        break
                    }
                }
                
                if (-not $shouldKeep) {
                    if ($item.PSIsContainer) {
                        Remove-Item $item.FullName -Recurse -Force
                        $removedItems += "目录: $($item.Name)"
                        Write-Log "INFO" "删除目录: $($item.FullName)"
                    } else {
                        $totalSize += $item.Length
                        Remove-Item $item.FullName -Force
                        $removedItems += "文件: $($item.Name)"
                        Write-Log "INFO" "删除文件: $($item.FullName)"
                    }
                }
            } catch {
                Write-Log "WARNING" "删除项目失败: $($item.FullName) - $_"
            }
        }
        
        # 删除根目录（如果为空）
        try {
            if ((Get-ChildItem $InstallPath -Force).Count -eq 0) {
                Remove-Item $InstallPath -Force
                $removedItems += "根目录: $InstallPath"
                Write-Log "INFO" "删除空根目录: $InstallPath"
            }
        } catch {
            Write-Log "WARNING" "删除根目录失败: $InstallPath - $_"
        }
        
        Write-Log "INFO" "文件清理完成，删除了 $($removedItems.Count) 个项目，释放空间: $totalSize 字节"
        
        return @{
            Success = $true
            RemovedItems = $removedItems
            TotalSize = $totalSize
        }
        
    } catch {
        Write-Log "ERROR" "清理服务文件失败: $_"
        return @{
            Success = $false
            Message = $_.Exception.Message
        }
    }
}

function Clean-ServiceArtifacts {
    param(
        [string]$ServiceName
    )
    
    try {
        Write-Log "INFO" "清理服务相关工件"
        
        $cleanedItems = @()
        
        # 清理Windows事件日志
        try {
            # 这里可以添加清理特定事件日志的逻辑
            # 由于权限限制，通常不直接清理系统事件日志
            
            Write-Log "INFO" "事件日志清理完成（保留系统日志）"
        } catch {
            Write-Log "WARNING" "事件日志清理失败: $_"
        }
        
        # 清理注册表（如果有）
        try {
            # 常见的注册表路径
            $registryPaths = @(
                "HKLM:\SYSTEM\CurrentControlSet\Services\$ServiceName",
                "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\$ServiceName"
            )
            
            foreach ($regPath in $registryPaths) {
                if (Test-Path $regPath) {
                    try {
                        Remove-Item $regPath -Recurse -Force
                        $cleanedItems += "注册表: $regPath"
                        Write-Log "INFO" "删除注册表项: $regPath"
                    } catch {
                        Write-Log "WARNING" "删除注册表项失败: $regPath - $_"
                    }
                }
            }
        } catch {
            Write-Log "WARNING" "注册表清理失败: $_"
        }
        
        # 清理计划任务（如果有）
        try {
            # 检查是否有相关的计划任务
            $tasks = Get-ScheduledTask | Where-Object { $_.TaskName -like "*$ServiceName*" }
            foreach ($task in $tasks) {
                try {
                    Unregister-ScheduledTask -TaskName $task.TaskName -Confirm:$false -ErrorAction SilentlyContinue
                    $cleanedItems += "计划任务: $($task.TaskName)"
                    Write-Log "INFO" "删除计划任务: $($task.TaskName)"
                } catch {
                    Write-Log "WARNING" "删除计划任务失败: $($task.TaskName) - $_"
                }
            }
        } catch {
            Write-Log "WARNING" "计划任务清理失败: $_"
        }
        
        # 清理环境变量（如果有）
        try {
            $envVars = @("PATH", "TEMP", "TMP") | ForEach-Object { 
                $val = [Environment]::GetEnvironmentVariable($_, "Machine")
                if ($val -and $val -like "*$InstallPath*") {
                    $newVal = $val -replace [regex]::Escape($InstallPath), ""
                    [Environment]::SetEnvironmentVariable($_, $newVal, "Machine")
                    $cleanedItems += "环境变量: $_"
                    Write-Log "INFO" "清理环境变量: $_"
                }
            }
        } catch {
            Write-Log "WARNING" "环境变量清理失败: $_"
        }
        
        Write-Log "INFO" "工件清理完成，清理了 $($cleanedItems.Count) 个项目"
        
        return @{
            Success = $true
            CleanedItems = $cleanedItems
        }
        
    } catch {
        Write-Log "ERROR" "清理服务工件失败: $_"
        return @{
            Success = $false
            Message = $_.Exception.Message
        }
    }
}

function Generate-UninstallReport {
    param(
        [string]$ServiceName,
        [hashtable]$Results,
        [string]$BackupPath,
        [string]$OutputPath
    )
    
    try {
        $report = @{
            timestamp = Get-Date
            serviceName = $ServiceName
            success = $Results.Success
            backupPath = $BackupPath
            operations = @{
                backup = $Results.Backup
                stopService = $Results.StopService
                removeFiles = $Results.RemoveFiles
                cleanArtifacts = $Results.CleanArtifacts
            }
            summary = @{
                totalOperations = 4
                successfulOperations = ($Results.PSObject.Properties | Where-Object { $_.Value.Success -eq $true }).Count
                totalFilesRemoved = if ($Results.RemoveFiles.Success) { $Results.RemoveFiles.RemovedItems.Count } else { 0 }
                spaceFreed = if ($Results.RemoveFiles.Success) { $Results.RemoveFiles.TotalSize } else { 0 }
            }
        }
        
        $reportJson = $report | ConvertTo-Json -Depth 3
        $reportJson | Out-File -FilePath $OutputPath -Encoding UTF8
        
        Write-Log "INFO" "卸载报告生成完成: $OutputPath"
        return $true
        
    } catch {
        Write-Log "ERROR" "生成卸载报告失败: $_"
        return $false
    }
}

# 主函数
function Main {
    try {
        Write-Log "INFO" "开始Windows服务卸载过程"
        
        # 初始化卸载器
        $initResult = Initialize-Uninstaller -ServiceName $ServiceName -InstallPath $InstallPath -BackupPath $BackupPath -LogPath $LogPath
        
        # 如果服务不存在且不是强制模式，直接退出
        if (-not $initResult.ServiceExists -and -not $initResult.InstallExists -and -not $Force) {
            Write-Host "服务不存在，跳过卸载" -ForegroundColor Yellow
            return
        }
        
        # 确认卸载（如果非强制模式）
        if (-not $Force -and -not $Interactive) {
            $response = Read-Host "确定要卸载服务 '$ServiceName' 吗? (y/N)"
            if ($response -ne "y" -and $response -ne "Y") {
                Write-Host "卸载已取消" -ForegroundColor Yellow
                return
            }
        }
        
        $results = @{
            Success = $true
            Backup = @{ Success = $true }
            StopService = @{ Success = $true }
            RemoveFiles = @{ Success = $true }
            CleanArtifacts = @{ Success = $true }
        }
        
        # 1. 备份数据
        $backupResult = Backup-ServiceData -ServiceName $ServiceName -InstallPath $InstallPath -BackupPath $BackupPath
        $results.Backup = $backupResult
        if (-not $backupResult.Success) {
            $results.Success = $false
            Write-Log "WARNING" "备份失败，但继续卸载过程"
        }
        
        # 2. 停止并删除服务
        $stopResult = Stop-AndRemoveService -ServiceName $ServiceName -TimeoutSeconds $TimeoutSeconds
        $results.StopService = $stopResult
        if (-not $stopResult.Success) {
            $results.Success = $false
            Write-Log "ERROR" "停止服务失败"
        }
        
        # 3. 清理服务文件
        $removeResult = Remove-ServiceFiles -InstallPath $InstallPath -KeepLogs $KeepLogs -KeepConfig $KeepConfig
        $results.RemoveFiles = $removeResult
        if (-not $removeResult.Success) {
            $results.Success = $false
            Write-Log "ERROR" "删除文件失败"
        }
        
        # 4. 清理工件
        $cleanResult = Clean-ServiceArtifacts -ServiceName $ServiceName
        $results.CleanArtifacts = $cleanResult
        if (-not $cleanResult.Success) {
            $results.Success = $false
            Write-Log "WARNING" "清理工件失败"
        }
        
        # 生成卸载报告
        $reportPath = Join-Path $InstallPath "uninstall_report.json"
        Generate-UninstallReport -ServiceName $ServiceName -Results $results -BackupPath $backupResult.BackupPath -OutputPath $reportPath
        
        # 输出结果
        if ($results.Success) {
            Write-Host "`n✅ Windows服务卸载完成" -ForegroundColor Green
            Write-Host "服务名称: $ServiceName" -ForegroundColor Cyan
            Write-Host "备份位置: $($backupResult.BackupPath)" -ForegroundColor Cyan
            Write-Host "清理文件数: $($results.RemoveFiles.RemovedItems.Count)" -ForegroundColor Cyan
            Write-Host "释放空间: $($results.RemoveFiles.TotalSize) 字节" -ForegroundColor Cyan
            Write-Host "卸载报告: $reportPath" -ForegroundColor Cyan
        } else {
            Write-Host "`n⚠️ Windows服务卸载完成，但有部分操作失败" -ForegroundColor Yellow
            Write-Host "详细日志请查看: $LogPath" -ForegroundColor Yellow
            Write-Host "卸载报告: $reportPath" -ForegroundColor Yellow
        }
        
    } catch {
        Write-Log "ERROR" "卸载过程发生未处理的错误: $_"
        Write-Host "`n❌ 卸载失败: $_" -ForegroundColor Red
        exit 1
    } finally {
        Write-Log "INFO" "Windows服务卸载脚本执行完成"
    }
}

# 执行主函数
Main