# 日志记录模块
# 提供统一的日志记录功能

# 全局变量
$global:LogPath = ""
$global:LogFileName = ""
$global:LogLevel = "INFO"

# 日志级别配置
$LogLevels = @{
    DEBUG = 0
    INFO = 1
    WARNING = 2
    ERROR = 3
    CRITICAL = 4
}

function Initialize-Logger {
    param(
        [Parameter(Mandatory=$true)]
        [string]$LogPath,
        
        [Parameter(Mandatory=$false)]
        [string]$LogLevel = "INFO"
    )
    
    try {
        # 设置全局变量
        $global:LogPath = $LogPath
        $global:LogLevel = $LogLevel
        
        # 创建日志目录
        $logDir = Split-Path $LogPath -Parent
        if (-not (Test-Path $logDir)) {
            New-Item -ItemType Directory -Path $logDir -Force | Out-Null
        }
        
        # 创建日志文件（如果不存在）
        if (-not (Test-Path $LogPath)) {
            $initialContent = @"
# Windows Service Deployment Log
# 创建时间: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')
# 日志级别: $LogLevel
# 

"@
            $initialContent | Out-File -FilePath $LogPath -Encoding UTF8
        }
        
        Write-Log "INFO" "日志系统初始化完成"
        Write-Log "INFO" "日志路径: $LogPath"
        Write-Log "INFO" "日志级别: $LogLevel"
        
        return $true
        
    } catch {
        Write-Host "初始化日志系统失败: $_" -ForegroundColor Red
        return $false
    }
}

function Write-Log {
    param(
        [Parameter(Mandatory=$true)]
        [string]$Level,
        
        [Parameter(Mandatory=$true)]
        [string]$Message,
        
        [Parameter(Mandatory=$false)]
        [string]$Component = "Deployment"
    )
    
    # 检查日志级别
    if ($LogLevels[$Level] -lt $LogLevels[$global:LogLevel]) {
        return
    }
    
    # 构建日志条目
    $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $logEntry = "[$timestamp] [$Level] [$Component] $Message"
    
    # 写入控制台
    switch ($Level) {
        "DEBUG" { Write-Host $logEntry -ForegroundColor Gray }
        "INFO" { Write-Host $logEntry -ForegroundColor White }
        "WARNING" { Write-Host $logEntry -ForegroundColor Yellow }
        "ERROR" { Write-Host $logEntry -ForegroundColor Red }
        "CRITICAL" { Write-Host $logEntry -ForegroundColor Magenta -BackgroundColor White }
    }
    
    # 写入文件
    try {
        Add-Content -Path $global:LogPath -Value $logEntry -Encoding UTF8
    } catch {
        Write-Host "写入日志失败: $_" -ForegroundColor Red
    }
}

function Start-LogRotation {
    param(
        [Parameter(Mandatory=$false)]
        [int]$MaxSizeMB = 10,
        
        [Parameter(Mandatory=$false)]
        [int]$MaxFiles = 5
    )
    
    try {
        if (-not (Test-Path $global:LogPath)) {
            return
        }
        
        $logFile = Get-Item $global:LogPath
        $sizeMB = $logFile.Length / 1MB
        
        if ($sizeMB -gt $MaxSizeMB) {
            Write-Log "INFO" "开始日志轮转，当前大小: $sizeMB MB"
            
            # 轮转现有文件
            for ($i = $MaxFiles - 1; $i -gt 0; $i--) {
                $oldLog = "$($logFile.FullName).$i"
                $newLog = "$($logFile.FullName).$($i + 1)"
                
                if (Test-Path $oldLog) {
                    Move-Item $oldLog $newLog -Force
                }
            }
            
            # 重命名当前日志文件
            $firstBackup = "$($logFile.FullName).1"
            Move-Item $logFile.FullName $firstBackup -Force
            
            # 创建新的日志文件
            Initialize-Logger -LogPath $global:LogPath -LogLevel $global:LogLevel
            
            Write-Log "INFO" "日志轮转完成"
        }
        
    } catch {
        Write-Log "ERROR" "日志轮转失败: $_"
    }
}

function Get-LogContent {
    param(
        [Parameter(Mandatory=$false)]
        [int]$Lines = 100,
        
        [Parameter(Mandatory=$false)]
        [string]$Level = "ALL",
        
        [Parameter(Mandatory=$false)]
        [datetime]$Since = $null
    )
    
    try {
        if (-not (Test-Path $global:LogPath)) {
            return @()
        }
        
        $content = Get-Content $global:LogPath -Encoding UTF8
        
        # 按级别过滤
        if ($Level -ne "ALL") {
            $content = $content | Where-Object { $_ -match "\[$Level\]" }
        }
        
        # 按时间过滤
        if ($Since) {
            $content = $content | Where-Object { 
                $timestampStr = $_ -replace '^\[([^]]+)\].*', '$1'
                try {
                    $timestamp = [datetime]::ParseExact($timestampStr, 'yyyy-MM-dd HH:mm:ss', $null)
                    $timestamp -ge $Since
                } catch {
                    $true
                }
            }
        }
        
        # 限制行数
        if ($Lines -gt 0) {
            $content = $content | Select-Object -Last $Lines
        }
        
        return $content
        
    } catch {
        Write-Log "ERROR" "读取日志内容失败: $_"
        return @()
    }
}

function Export-LogReport {
    param(
        [Parameter(Mandatory=$true)]
        [string]$OutputPath,
        
        [Parameter(Mandatory=$false)]
        [datetime]$StartTime = (Get-Date).AddHours(-24),
        
        [Parameter(Mandatory=$false)]
        [datetime]$EndTime = (Get-Date)
    )
    
    try {
        $content = Get-Content $global:LogPath -Encoding UTF8
        
        # 过滤指定时间范围的日志
        $filteredContent = @()
        foreach ($line in $content) {
            $timestampStr = $line -replace '^\[([^]]+)\].*', '$1'
            try {
                $timestamp = [datetime]::ParseExact($timestampStr, 'yyyy-MM-dd HH:mm:ss', $null)
                if ($timestamp -ge $StartTime -and $timestamp -le $EndTime) {
                    $filteredContent += $line
                }
            } catch {
                # 忽略无法解析的行
            }
        }
        
        # 生成报告内容
        $report = @"
# Windows Service 部署日志报告
生成时间: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')
报告时间范围: $($StartTime.ToString('yyyy-MM-dd HH:mm:ss')) - $($EndTime.ToString('yyyy-MM-dd HH:mm:ss'))
日志文件: $global:LogPath

## 日志统计
总记录数: $($filteredContent.Count)
DEBUG: $(($filteredContent | Where-Object { $_ -match '\[DEBUG\]' }).Count)
INFO: $(($filteredContent | Where-Object { $_ -match '\[INFO\]' }).Count)
WARNING: $(($filteredContent | Where-Object { $_ -match '\[WARNING\]' }).Count)
ERROR: $(($filteredContent | Where-Object { $_ -match '\[ERROR\]' }).Count)
CRITICAL: $(($filteredContent | Where-Object { $_ -match '\[CRITICAL\]' }).Count)

## 详细日志

"@
        $report += $filteredContent -join "`n"
        
        # 保存报告
        $report | Out-File -FilePath $OutputPath -Encoding UTF8
        
        Write-Log "INFO" "日志报告已导出到: $OutputPath"
        return $true
        
    } catch {
        Write-Log "ERROR" "导出日志报告失败: $_"
        return $false
    }
}

function Clear-OldLogs {
    param(
        [Parameter(Mandatory=$false)]
        [int]$DaysToKeep = 30
    )
    
    try {
        $logDir = Split-Path $global:LogPath -Parent
        $cutoffDate = (Get-Date).AddDays(-$DaysToKeep)
        
        $deletedCount = 0
        $files = Get-ChildItem $logDir -Filter "*.log*" -File
        
        foreach ($file in $files) {
            if ($file.LastWriteTime -lt $cutoffDate) {
                $file.Delete()
                $deletedCount++
                Write-Log "INFO" "删除旧日志文件: $($file.Name)"
            }
        }
        
        Write-Log "INFO" "清理完成，删除 $deletedCount 个旧日志文件"
        return $true
        
    } catch {
        Write-Log "ERROR" "清理旧日志失败: $_"
        return $false
    }
}

# 导出函数
Export-ModuleMember -Function @(
    'Initialize-Logger',
    'Write-Log',
    'Start-LogRotation', 
    'Get-LogContent',
    'Export-LogReport',
    'Clear-OldLogs'
)