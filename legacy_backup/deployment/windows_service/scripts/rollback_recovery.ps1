# 回滚和恢复脚本
# 提供Windows服务的回滚和恢复功能

param(
    [Parameter(Mandatory=$false)]
    [string]$ServiceName = "WindowsService",
    
    [Parameter(Mandatory=$false)]
    [string]$InstallPath = "C:\Services\WindowsService",
    
    [Parameter(Mandatory=$false)]
    [string]$BackupPath = "",
    
    [Parameter(Mandatory=$false)]
    [string]$RecoveryMode = "latest",  # latest, specific, rollback
    
    [Parameter(Mandatory=$false)]
    [string]$TargetVersion = "",
    
    [Parameter(Mandatory=$false)]
    [switch]$KeepCurrentBackup = $false,
    
    [Parameter(Mandatory=$false)]
    [switch]$Force = $false,
    
    [Parameter(Mandatory=$false)]
    [int]$TimeoutSeconds = 300,
    
    [Parameter(Mandatory=$false)]
    [string]$LogPath = "C:\Services\Logs\rollback_recovery.log"
)

$ErrorActionPreference = "Stop"

# 加载工具模块
$loggerPath = Join-Path $PSScriptRoot "..\utils\logger.ps1"
if (Test-Path $loggerPath) { . $loggerPath }

$serviceControllerPath = Join-Path $PSScriptRoot "service_controller.ps1"
if (Test-Path $serviceControllerPath) { . $serviceControllerPath }

function Initialize-RollbackRecovery {
    param(
        [string]$ServiceName,
        [string]$InstallPath,
        [string]$BackupPath,
        [string]$LogPath
    )
    
    # 初始化日志
    Initialize-Logger -LogPath $LogPath
    Write-Log "INFO" "回滚和恢复管理器初始化"
    Write-Log "INFO" "服务名称: $ServiceName"
    Write-Log "INFO" "安装路径: $InstallPath"
    Write-Log "INFO" "备份路径: $BackupPath"
    
    # 检查管理员权限
    if (-NOT ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole] "Administrator")) {
        throw "需要管理员权限运行回滚/恢复脚本"
    }
    
    # 检查当前服务状态
    $currentService = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
    $serviceStatus = @{
        Exists = $currentService -ne $null
        Status = if ($currentService) { $currentService.Status.ToString() } else { "NotFound" }
        CanStart = if ($currentService) { $currentService.CanStart } else { $false }
        CanStop = if ($currentService) { $currentService.CanStop } else { $false }
    }
    
    # 检查安装路径
    $installExists = Test-Path $InstallPath
    $installInfo = @{
        Exists = $installExists
        Files = if ($installExists) { (Get-ChildItem $InstallPath -Recurse -File).Count } else { 0 }
        Size = if ($installExists) { (Get-ChildItem $InstallPath -Recurse -File | Measure-Object -Property Length -Sum).Sum } else { 0 }
    }
    
    # 查找可用备份
    $availableBackups = Find-AvailableBackups -ServiceName $ServiceName -BackupPath $BackupPath
    
    return @{
        ServiceStatus = $serviceStatus
        InstallInfo = $installInfo
        AvailableBackups = $availableBackups
        Timestamp = Get-Date
    }
}

function Find-AvailableBackups {
    param(
        [string]$ServiceName,
        [string]$BackupPath = ""
    )
    
    $backups = @()
    
    try {
        if (-not $BackupPath) {
            $BackupPath = Join-Path $PSScriptRoot "..\backups\$ServiceName"
        }
        
        if (-not (Test-Path $BackupPath)) {
            Write-Log "WARNING" "备份目录不存在: $BackupPath"
            return @()
        }
        
        # 查找所有备份子目录
        $backupDirs = Get-ChildItem $BackupPath -Directory -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending
        
        foreach ($dir in $backupDirs) {
            try {
                $manifestPath = Join-Path $dir.FullName "backup_manifest.json"
                $installDir = Join-Path $dir.FullName "install"
                
                if (Test-Path $manifestPath) {
                    $manifest = Get-Content $manifestPath | ConvertFrom-Json
                    
                    $backup = @{
                        Path = $dir.FullName
                        Name = $dir.Name
                        Timestamp = $dir.LastWriteTime
                        Size = (Get-ChildItem $dir.FullName -Recurse -File | Measure-Object -Property Length -Sum).Sum
                        HasManifest = $true
                        HasInstall = (Test-Path $installDir)
                        ServiceName = if ($manifest.serviceName) { $manifest.serviceName } else { $ServiceName }
                        Version = if ($manifest.version) { $manifest.version } else { "Unknown" }
                        Manifest = $manifest
                    }
                    
                    $backups += $backup
                } else {
                    # 没有清单文件的备份（可能是手动创建的）
                    $backup = @{
                        Path = $dir.FullName
                        Name = $dir.Name
                        Timestamp = $dir.LastWriteTime
                        Size = (Get-ChildItem $dir.FullName -Recurse -File | Measure-Object -Property Length -Sum).Sum
                        HasManifest = $false
                        HasInstall = (Test-Path $installDir)
                        ServiceName = $ServiceName
                        Version = "Unknown"
                        Manifest = $null
                    }
                    
                    $backups += $backup
                }
            } catch {
                Write-Log "WARNING" "处理备份目录失败: $($dir.FullName) - $_"
            }
        }
        
        Write-Log "INFO" "找到 $($backups.Count) 个可用备份"
        
    } catch {
        Write-Log "ERROR" "查找可用备份失败: $_"
        return @()
    }
    
    return $backups
}

function Backup-CurrentState {
    param(
        [string]$ServiceName,
        [string]$InstallPath,
        [string]$BackupPath
    )
    
    try {
        Write-Log "INFO" "备份当前服务状态"
        
        $timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
        if (-not $BackupPath) {
            $BackupPath = Join-Path $PSScriptRoot "..\backups\$ServiceName\pre_rollback_$timestamp"
        }
        
        # 创建备份目录
        if (-not (Test-Path $BackupPath)) {
            New-Item -ItemType Directory -Path $BackupPath -Force | Out-Null
        }
        
        $backupItems = @()
        
        # 备份服务注册信息
        try {
            $serviceInfo = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
            if ($serviceInfo) {
                $serviceData = @{
                    name = $serviceInfo.Name
                    displayName = $serviceInfo.DisplayName
                    status = $serviceInfo.Status.ToString()
                    startType = $serviceInfo.StartType.ToString()
                    canStart = $serviceInfo.CanStart
                    canStop = $serviceInfo.CanStop
                }
                
                $serviceJson = $serviceData | ConvertTo-Json
                $servicePath = Join-Path $BackupPath "service_info.json"
                $serviceJson | Out-File -FilePath $servicePath -Encoding UTF8
                
                $backupItems += "服务信息"
            }
        } catch {
            Write-Log "WARNING" "备份服务信息失败: $_"
        }
        
        # 备份安装文件
        if (Test-Path $InstallPath) {
            $installBackup = Join-Path $BackupPath "install"
            Copy-Item $InstallPath $installBackup -Recurse -Force
            $backupItems += "安装文件 ($InstallPath)"
        }
        
        # 备份Windows事件日志
        try {
            $eventBackup = Join-Path $BackupPath "event_logs"
            New-Item -ItemType Directory -Path $eventBackup -Force | Out-Null
            
            # 获取最近的日志条目
            $recentEvents = Get-WinEvent -MaxEvents 1000 -ErrorAction SilentlyContinue | Where-Object {
                $_.Message -like "*$ServiceName*" -or 
                $_.ProviderName -like "*$ServiceName*" -or
                $_.Source -like "*$ServiceName*"
            }
            
            if ($recentEvents) {
                $eventsData = $recentEvents | ForEach-Object {
                    @{
                        TimeCreated = $_.TimeCreated
                        LevelDisplayName = $_.LevelDisplayName
                        Message = $_.Message
                        ProviderName = $_.ProviderName
                        Source = $_.Source
                    }
                }
                
                $eventsJson = $eventsData | ConvertTo-Json -Depth 3
                $eventsPath = Join-Path $eventBackup "service_events.json"
                $eventsJson | Out-File -FilePath $eventsPath -Encoding UTF8
                
                $backupItems += "事件日志 ($($recentEvents.Count) 条)"
            }
        } catch {
            Write-Log "WARNING" "备份事件日志失败: $_"
        }
        
        # 生成备份清单
        $manifest = @{
            timestamp = Get-Date
            type = "PreRollbackBackup"
            serviceName = $ServiceName
            backupPath = $BackupPath
            backedUpItems = $backupItems
            originalInstallPath = $InstallPath
            fileCount = (Get-ChildItem $BackupPath -Recurse -File).Count
            totalSize = (Get-ChildItem $BackupPath -Recurse -File | Measure-Object -Property Length -Sum).Sum
        }
        
        $manifestJson = $manifest | ConvertTo-Json -Depth 3
        $manifestPath = Join-Path $BackupPath "backup_manifest.json"
        $manifestJson | Out-File -FilePath $manifestPath -Encoding UTF8
        
        Write-Log "INFO" "当前状态备份完成: $BackupPath"
        Write-Log "INFO" "备份项目: $($backupItems -join ', ')"
        
        return @{
            Success = $true
            BackupPath = $BackupPath
            Manifest = $manifest
            Items = $backupItems
        }
        
    } catch {
        Write-Log "ERROR" "备份当前状态失败: $_"
        return @{
            Success = $false
            Message = $_.Exception.Message
        }
    }
}

function Start-Rollback {
    param(
        [string]$ServiceName,
        [string]$InstallPath,
        [string]$TargetBackupPath,
        [hashtable]$CurrentState,
        [switch]$KeepCurrentBackup,
        [int]$TimeoutSeconds
    )
    
    try {
        Write-Log "INFO" "开始回滚过程"
        Write-Log "INFO" "目标备份: $TargetBackupPath"
        
        # 备份当前状态
        $backupResult = Backup-CurrentState -ServiceName $ServiceName -InstallPath $InstallPath -BackupPath ""
        if (-not $backupResult.Success) {
            Write-Log "WARNING" "备份当前状态失败，但继续回滚"
        }
        
        # 验证目标备份
        if (-not (Test-Path $TargetBackupPath)) {
            throw "目标备份不存在: $TargetBackupPath"
        }
        
        $installBackup = Join-Path $TargetBackupPath "install"
        if (-not (Test-Path $installBackup)) {
            throw "目标备份中缺少安装文件: $installBackup"
        }
        
        # 停止当前服务
        if ($CurrentState.ServiceStatus.Exists -and $CurrentState.ServiceStatus.Status -eq "Running") {
            Write-Log "INFO" "停止当前服务..."
            try {
                Stop-Service -Name $ServiceName -Force -ErrorAction Stop
                Start-Sleep -Seconds 5
                Write-Log "INFO" "当前服务已停止"
            } catch {
                Write-Log "WARNING" "停止当前服务失败: $_"
            }
        }
        
        # 删除当前服务
        Write-Log "INFO" "删除当前服务..."
        try {
            $deleteResult = sc.exe delete $ServiceName
            if ($LASTEXITCODE -eq 0) {
                Write-Log "INFO" "当前服务已删除"
                Start-Sleep -Seconds 3
            } else {
                Write-Log "WARNING" "删除当前服务失败，但继续"
            }
        } catch {
            Write-Log "WARNING" "删除当前服务异常: $_"
        }
        
        # 清理当前安装
        if (Test-Path $InstallPath) {
            Write-Log "INFO" "清理当前安装目录..."
            try {
                Remove-Item $InstallPath -Recurse -Force
                Write-Log "INFO" "当前安装目录已清理"
            } catch {
                Write-Log "WARNING" "清理当前安装目录失败: $_"
            }
        }
        
        # 恢复备份文件
        Write-Log "INFO" "恢复备份文件..."
        try {
            Copy-Item $installBackup $InstallPath -Recurse -Force
            Write-Log "INFO" "备份文件已恢复"
        } catch {
            throw "恢复备份文件失败: $_"
        }
        
        # 重新注册服务
        Write-Log "INFO" "重新注册服务..."
        $servicePath = Join-Path $InstallPath "WindowsService.exe"
        $serviceArgs = "-ExecutionPolicy Bypass -File `"$InstallPath\service_controller.ps1`""
        
        if (Test-Path $servicePath) {
            $createResult = sc.exe create $ServiceName binPath= $servicePath DisplayName= "$ServiceName Service" start= auto
        } else {
            $createResult = sc.exe create $ServiceName binPath= "powershell.exe $serviceArgs" DisplayName= "$ServiceName Service" start= auto
        }
        
        if ($LASTEXITCODE -eq 0) {
            Write-Log "INFO" "服务重新注册成功"
        } else {
            throw "服务重新注册失败"
        }
        
        # 设置服务描述
        sc.exe description $ServiceName "Windows Service (Rollback)"
        
        # 设置恢复选项
        sc.exe failure $ServiceName reset= 86400 actions= restart/60000/restart/60000/restart/60000
        
        # 启动服务
        Write-Log "INFO" "启动服务..."
        try {
            Start-Service -Name $ServiceName -ErrorAction Stop
            Start-Sleep -Seconds 5
            
            $service = Get-Service -Name $ServiceName
            if ($service.Status -eq "Running") {
                Write-Log "INFO" "服务启动成功"
            } else {
                Write-Log "WARNING" "服务启动后状态异常: $($service.Status)"
            }
        } catch {
            Write-Log "WARNING" "启动服务失败: $_"
        }
        
        # 验证回滚结果
        $rollbackResult = @{
            Success = $true
            ServiceStatus = "Unknown"
            FilesRestored = $true
            VerificationErrors = @()
        }
        
        # 验证服务状态
        try {
            $service = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
            if ($service) {
                $rollbackResult.ServiceStatus = $service.Status.ToString()
            } else {
                $rollbackResult.ServiceStatus = "NotFound"
                $rollbackResult.VerificationErrors += "服务未找到"
            }
        } catch {
            $rollbackResult.ServiceStatus = "Error"
            $rollbackResult.VerificationErrors += "服务状态查询失败"
        }
        
        # 验证文件
        try {
            if ((Get-ChildItem $InstallPath -Recurse -File).Count -eq 0) {
                $rollbackResult.VerificationErrors += "安装目录为空"
            }
        } catch {
            $rollbackResult.VerificationErrors += "验证安装文件失败"
        }
        
        Write-Log "INFO" "回滚过程完成"
        return $rollbackResult
        
    } catch {
        Write-Log "ERROR" "回滚过程失败: $_"
        return @{
            Success = $false
            ServiceStatus = "Failed"
            FilesRestored = $false
            VerificationErrors = @($_.Exception.Message)
        }
    }
}

function Start-Recovery {
    param(
        [string]$ServiceName,
        [string]$InstallPath,
        [string]$TargetBackupPath,
        [hashtable]$CurrentState,
        [int]$TimeoutSeconds
    )
    
    try {
        Write-Log "INFO" "开始恢复过程"
        Write-Log "INFO" "目标备份: $TargetBackupPath"
        
        # 验证目标备份
        if (-not (Test-Path $TargetBackupPath)) {
            throw "目标备份不存在: $TargetBackupPath"
        }
        
        $installBackup = Join-Path $TargetBackupPath "install"
        if (-not (Test-Path $installBackup)) {
            throw "目标备份中缺少安装文件: $installBackup"
        }
        
        # 检查是否需要停止服务
        if ($CurrentState.ServiceStatus.Exists -and $CurrentState.ServiceStatus.Status -eq "Running") {
            $confirmRecovery = $true
            if (-not $Force) {
                $response = Read-Host "服务正在运行，确定要恢复吗? (y/N)"
                $confirmRecovery = ($response -eq "y" -or $response -eq "Y")
            }
            
            if ($confirmRecovery) {
                Write-Log "INFO" "停止当前服务以进行恢复..."
                try {
                    Stop-Service -Name $ServiceName -Force -ErrorAction Stop
                    Start-Sleep -Seconds 5
                } catch {
                    Write-Log "WARNING" "停止当前服务失败: $_"
                }
            } else {
                Write-Log "INFO" "恢复操作已取消"
                return @{
                    Success = $false
                    Message = "用户取消恢复操作"
                }
            }
        }
        
        # 恢复备份文件
        Write-Log "INFO" "恢复备份文件..."
        try {
            if (Test-Path $InstallPath) {
                Remove-Item $InstallPath -Recurse -Force
            }
            Copy-Item $installBackup $InstallPath -Recurse -Force
            Write-Log "INFO" "备份文件已恢复"
        } catch {
            throw "恢复备份文件失败: $_"
        }
        
        # 恢复服务注册（如果需要）
        try {
            $service = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
            if (-not $service) {
                Write-Log "INFO" "重新注册服务..."
                $servicePath = Join-Path $InstallPath "WindowsService.exe"
                $serviceArgs = "-ExecutionPolicy Bypass -File `"$InstallPath\service_controller.ps1`""
                
                if (Test-Path $servicePath) {
                    sc.exe create $ServiceName binPath= $servicePath DisplayName= "$ServiceName Service" start= auto
                } else {
                    sc.exe create $ServiceName binPath= "powershell.exe $serviceArgs" DisplayName= "$ServiceName Service" start= auto
                }
                
                if ($LASTEXITCODE -eq 0) {
                    Write-Log "INFO" "服务注册成功"
                }
            }
        } catch {
            Write-Log "WARNING" "服务注册失败: $_"
        }
        
        # 启动服务
        Write-Log "INFO" "启动服务..."
        try {
            Start-Service -Name $ServiceName -ErrorAction Stop
            Start-Sleep -Seconds 5
            
            $service = Get-Service -Name $ServiceName
            if ($service.Status -eq "Running") {
                Write-Log "INFO" "服务启动成功"
            }
        } catch {
            Write-Log "WARNING" "启动服务失败: $_"
        }
        
        Write-Log "INFO" "恢复过程完成"
        return @{
            Success = $true
            Message = "恢复完成"
        }
        
    } catch {
        Write-Log "ERROR" "恢复过程失败: $_"
        return @{
            Success = $false
            Message = $_.Exception.Message
        }
    }
}

function Show-BackupList {
    param(
        [hashtable[]]$Backups,
        [string]$ServiceName
    )
    
    Write-Host "`n=== 可用备份列表 ===" -ForegroundColor Cyan
    Write-Host "服务: $ServiceName" -ForegroundColor White
    Write-Host "备份数量: $($Backups.Count)" -ForegroundColor White
    
    if ($Backups.Count -eq 0) {
        Write-Host "没有找到可用的备份" -ForegroundColor Yellow
        return
    }
    
    Write-Host "`n备份详情:" -ForegroundColor Cyan
    
    for ($i = 0; $i -lt $Backups.Count; $i++) {
        $backup = $Backups[$i]
        $index = $i + 1
        
        $sizeMB = [math]::Round($backup.Size / 1MB, 2)
        $timestamp = $backup.Timestamp.ToString("yyyy-MM-dd HH:mm:ss")
        
        Write-Host "`n[$index] $($backup.Name)" -ForegroundColor White
        Write-Host "    时间: $timestamp" -ForegroundColor Gray
        Write-Host "    大小: $sizeMB MB" -ForegroundColor Gray
        Write-Host "    版本: $($backup.Version)" -ForegroundColor Gray
        Write-Host "    路径: $($backup.Path)" -ForegroundColor Gray
        
        if ($backup.Manifest) {
            Write-Host "    类型: $($backup.Manifest.type)" -ForegroundColor Gray
        }
    }
    
    Write-Host "`n使用说明:" -ForegroundColor Yellow
    Write-Host "  - 输入数字选择特定备份" -ForegroundColor Yellow
    Write-Host "  - 输入 'latest' 使用最新备份" -ForegroundColor Yellow
    Write-Host "  - 输入 'rollback' 启用回滚模式" -ForegroundColor Yellow
    Write-Host "  - 输入 'quit' 退出" -ForegroundColor Yellow
}

# 主函数
function Main {
    try {
        Write-Log "INFO" "开始回滚和恢复过程"
        
        # 初始化管理器
        $initResult = Initialize-RollbackRecovery -ServiceName $ServiceName -InstallPath $InstallPath -BackupPath $BackupPath -LogPath $LogPath
        
        Write-Host "`n=== 回滚和恢复管理器 ===" -ForegroundColor Cyan
        Write-Host "服务: $ServiceName" -ForegroundColor White
        Write-Host "当前状态: $($initResult.ServiceStatus.Status)" -ForegroundColor White
        Write-Host "安装路径: $InstallPath" -ForegroundColor White
        
        if ($initResult.InstallInfo.Exists) {
            Write-Host "安装文件: $($initResult.InstallInfo.Files) 个文件" -ForegroundColor White
            Write-Host "安装大小: $([math]::Round($initResult.InstallInfo.Size / 1MB, 2)) MB" -ForegroundColor White
        }
        
        # 确定操作模式
        $operation = $RecoveryMode
        $targetBackup = ""
        
        if ($RecoveryMode -eq "latest" -or -not $operation) {
            if ($initResult.AvailableBackups.Count -eq 0) {
                throw "没有可用的备份"
            }
            
            $targetBackup = $initResult.AvailableBackups[0]  # 最新的备份
            Write-Host "`n✅ 找到最新备份: $($targetBackup.Name)" -ForegroundColor Green
        } elseif ($RecoveryMode -eq "specific") {
            if (-not $TargetVersion) {
                # 显示备份列表供用户选择
                Show-BackupList -Backups $initResult.AvailableBackups -ServiceName $ServiceName
                
                do {
                    $choice = Read-Host "`n请选择操作"
                    
                    if ($choice -eq "quit") {
                        Write-Host "操作已取消" -ForegroundColor Yellow
                        return
                    } elseif ($choice -eq "latest") {
                        if ($initResult.AvailableBackups.Count -gt 0) {
                            $targetBackup = $initResult.AvailableBackups[0]
                            break
                        }
                    } elseif ($choice -match "^\d+$") {
                        $index = [int]$choice - 1
                        if ($index -ge 0 -and $index -lt $initResult.AvailableBackups.Count) {
                            $targetBackup = $initResult.AvailableBackups[$index]
                            break
                        }
                    }
                    
                    Write-Host "无效选择，请重试" -ForegroundColor Red
                } while ($true)
            } else {
                # 根据版本号查找备份
                $targetBackup = $initResult.AvailableBackups | Where-Object { $_.Version -eq $TargetVersion }
                if (-not $targetBackup) {
                    throw "未找到指定版本的备份: $TargetVersion"
                }
            }
        } elseif ($RecoveryMode -eq "rollback") {
            Write-Host "🔄 启用回滚模式" -ForegroundColor Yellow
            $operation = "rollback"
        }
        
        if ($targetBackup) {
            Write-Host "`n选择的目标备份:" -ForegroundColor Cyan
            Write-Host "名称: $($targetBackup.Name)" -ForegroundColor White
            Write-Host "时间: $($targetBackup.Timestamp.ToString('yyyy-MM-dd HH:mm:ss'))" -ForegroundColor White
            Write-Host "大小: $([math]::Round($targetBackup.Size / 1MB, 2)) MB" -ForegroundColor White
            Write-Host "路径: $($targetBackup.Path)" -ForegroundColor White
        }
        
        # 确认操作
        if (-not $Force) {
            if ($operation -eq "rollback") {
                $confirmMsg = "确定要执行回滚操作吗? 这将恢复到之前的状态"
            } else {
                $confirmMsg = "确定要执行恢复操作吗?"
            }
            
            $response = Read-Host "`n$confirmMsg (y/N)"
            if ($response -ne "y" -and $response -ne "Y") {
                Write-Host "操作已取消" -ForegroundColor Yellow
                return
            }
        }
        
        # 执行操作
        if ($operation -eq "rollback") {
            Write-Host "`n🔄 开始回滚过程..." -ForegroundColor Yellow
            $result = Start-Rollback -ServiceName $ServiceName -InstallPath $InstallPath -TargetBackupPath $targetBackup.Path -CurrentState $initResult -KeepCurrentBackup $KeepCurrentBackup -TimeoutSeconds $TimeoutSeconds
            
            if ($result.Success) {
                Write-Host "`n✅ 回滚完成" -ForegroundColor Green
                Write-Host "服务状态: $($result.ServiceStatus)" -ForegroundColor Green
            } else {
                Write-Host "`n❌ 回滚失败" -ForegroundColor Red
                foreach ($error in $result.VerificationErrors) {
                    Write-Host "  - $error" -ForegroundColor Red
                }
            }
        } else {
            Write-Host "`n📁 开始恢复过程..." -ForegroundColor Green
            $result = Start-Recovery -ServiceName $ServiceName -InstallPath $InstallPath -TargetBackupPath $targetBackup.Path -CurrentState $initResult -TimeoutSeconds $TimeoutSeconds
            
            if ($result.Success) {
                Write-Host "`n✅ 恢复完成" -ForegroundColor Green
            } else {
                Write-Host "`n❌ 恢复失败: $($result.Message)" -ForegroundColor Red
            }
        }
        
    } catch {
        Write-Log "ERROR" "回滚/恢复过程发生错误: $_"
        Write-Host "`n❌ 操作失败: $_" -ForegroundColor Red
        exit 1
    } finally {
        Write-Log "INFO" "回滚和恢复脚本执行完成"
    }
}

# 执行主函数
Main