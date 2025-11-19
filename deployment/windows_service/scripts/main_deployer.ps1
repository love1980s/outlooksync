# Windows服务主部署脚本
# 整合所有部署功能的一键部署解决方案

param(
    [Parameter(Mandatory=$false)]
    [string]$Action = "install",  # install, uninstall, rollback, recovery, batch, health, status
    
    [Parameter(Mandatory=$false)]
    [string]$ServiceName = "WindowsService",
    
    [Parameter(Mandatory=$false)]
    [string]$ServiceDisplayName = "Windows Service Application",
    
    [Parameter(Mandatory=$false)]
    [string]$ServiceDescription = "Production-grade Windows Service",
    
    [Parameter(Mandatory=$false)]
    [string]$InstallPath = "C:\Services\WindowsService",
    
    [Parameter(Mandatory=$false)]
    [string]$ConfigFile = "",
    
    [Parameter(Mandatory=$false)]
    [string]$BackupPath = "",
    
    [Parameter(Mandatory=$false)]
    [string]$ComputersFile = "",
    
    [Parameter(Mandatory=$false)]
    [string[]]$Computers = @(),
    
    [Parameter(Mandatory=$false)]
    [string]$ConfigType = "production",  # default, development, production, minimal, enterprise
    
    [Parameter(Mandatory=$false)]
    [int]$MaxConcurrentJobs = 5,
    
    [Parameter(Mandatory=$false)]
    [int]$TimeoutSeconds = 600,
    
    [Parameter(Mandatory=$false)]
    [switch]$Parallel = $true,
    
    [Parameter(Mandatory=$false)]
    [switch]$Interactive = $false,
    
    [Parameter(Mandatory=$false)]
    [switch]$Force = $false,
    
    [Parameter(Mandatory=$false)]
    [switch]$DryRun = $false,
    
    [Parameter(Mandatory=$false)]
    [switch]$KeepLogs = $false,
    
    [Parameter(Mandatory=$false)]
    [switch]$KeepConfig = $false,
    
    [Parameter(Mandatory=$false)]
    [switch]$ValidateOnly = $false,
    
    [Parameter(Mandatory=$false)]
    [string]$LogPath = "C:\Services\Logs\windows_service_deployment.log"
)

$ErrorActionPreference = "Stop"

# 获取脚本目录
$ScriptRoot = Split-Path $MyInvocation.MyCommand.Path -Parent
$ParentRoot = Split-Path $ScriptRoot -Parent

# 加载工具模块
$utilsPath = Join-Path $ScriptRoot "..\utils\logger.ps1"
if (Test-Path $utilsPath) { . $utilsPath }

$envCheckPath = Join-Path $ScriptRoot "..\utils\environment_check.ps1"
if (Test-Path $envCheckPath) { . $envCheckPath }

$serviceControllerPath = Join-Path $ScriptRoot "service_controller.ps1"
if (Test-Path $serviceControllerPath) { . $serviceControllerPath }

$configGeneratorPath = Join-Path $ScriptRoot "config_generator.ps1"
if (Test-Path $configGeneratorPath) { . $configGeneratorPath }

$uninstallPath = Join-Path $ScriptRoot "uninstall_service.ps1"
if (Test-Path $uninstallPath) { . $uninstallPath }

$rollbackPath = Join-Path $ScriptRoot "rollback_recovery.ps1"
if (Test-Path $rollbackPath) { . $rollbackPath }

$batchDeployPath = Join-Path $ParentRoot "batch\batch_deploy.ps1"
if (Test-Path $batchDeployPath) { . $batchDeployPath }

function Initialize-MainDeployer {
    param(
        [string]$Action,
        [string]$ServiceName,
        [string]$LogPath
    )
    
    # 初始化日志
    Initialize-Logger -LogPath $LogPath
    
    Write-Host @"

╔══════════════════════════════════════════════════════════════╗
║              Windows Service 部署管理器                      ║
║                    版本 2.0                                    ║
║            生产级自动化部署解决方案                           ║
╚══════════════════════════════════════════════════════════════╝

"@ -ForegroundColor Cyan
    
    Write-Log "INFO" "=== Windows Service 主部署脚本启动 ==="
    Write-Log "INFO" "操作类型: $Action"
    Write-Log "INFO" "服务名称: $ServiceName"
    Write-Log "INFO" "安装路径: $InstallPath"
    Write-Log "INFO" "配置文件: $ConfigFile"
    Write-Log "INFO" "配置类型: $ConfigType"
    Write-Log "INFO" "日志路径: $LogPath"
    
    # 系统信息
    $systemInfo = Get-SystemInfo
    Write-Log "INFO" "操作系统: $($systemInfo.OperatingSystem.Caption)"
    Write-Log "INFO" "PowerShell版本: $($PSVersionTable.PSVersion)"
    
    # 检查管理员权限
    if (-NOT ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole] "Administrator")) {
        Write-Host "❌ 错误: 需要管理员权限运行此脚本" -ForegroundColor Red
        Write-Log "ERROR" "缺少管理员权限"
        exit 1
    }
    
    Write-Log "INFO" "管理员权限检查: 通过"
    return $true
}

function Show-MainMenu {
    Write-Host "`n=== 可用操作 ===" -ForegroundColor Cyan
    Write-Host "install    - 安装Windows服务" -ForegroundColor White
    Write-Host "uninstall  - 卸载Windows服务" -ForegroundColor White
    Write-Host "rollback   - 回滚服务版本" -ForegroundColor White
    Write-Host "recovery   - 恢复服务" -ForegroundColor White
    Write-Host "batch      - 批量部署" -ForegroundColor White
    Write-Host "health     - 健康检查" -ForegroundColor White
    Write-Host "status     - 查看状态" -ForegroundColor White
    Write-Host "validate   - 验证配置" -ForegroundColor White
    Write-Host "help       - 显示帮助" -ForegroundColor White
    Write-Host "quit       - 退出" -ForegroundColor White
    
    if ($Interactive) {
        do {
            $choice = Read-Host "`n请选择操作"
            if ($choice -match "^(install|uninstall|rollback|recovery|batch|health|status|validate|help|quit)$") {
                return $choice
            }
            Write-Host "无效选择，请重试" -ForegroundColor Red
        } while ($true)
    }
    
    return $Action
}

function Show-Help {
    Write-Host @"

╔══════════════════════════════════════════════════════════════╗
║                    Windows Service 部署脚本使用说明           ║
╚══════════════════════════════════════════════════════════════╝

1. 基本用法:
   .\main_deployer.ps1 -Action install

2. 详细参数:
   .\main_deployer.ps1 -Action install -ServiceName "MyService" -ConfigType production

3. 批量部署:
   .\main_deployer.ps1 -Action batch -Computers @("server1", "server2")

4. 回滚操作:
   .\main_deployer.ps1 -Action rollback -RecoveryMode latest

5. 健康检查:
   .\main_deployer.ps1 -Action health -ServiceName "MyService"

参数说明:
  -Action           操作类型 (install/uninstall/rollback/recovery/batch/health/status/validate)
  -ServiceName      服务名称
  -InstallPath      安装路径
  -ConfigFile       配置文件路径
  -ConfigType       配置类型 (default/development/production/minimal/enterprise)
  -Computers        目标计算机列表 (用于批量部署)
  -Interactive      交互模式
  -Force            强制执行
  -DryRun           试运行模式

配置类型说明:
  default       - 默认配置，适合大多数场景
  development   - 开发环境配置，启用调试日志
  production    - 生产环境配置，优化性能和安全性
  minimal       - 最小配置，仅包含必需功能
  enterprise    - 企业级配置，包含高级功能

脚本位置:
  安装脚本:     .\install\install_service.ps1
  服务控制:     .\scripts\service_controller.ps1
  配置生成:     .\scripts\config_generator.ps1
  卸载脚本:     .\scripts\uninstall_service.ps1
  回滚恢复:     .\scripts\rollback_recovery.ps1
  批量部署:     .\batch\batch_deploy.ps1

示例用法:
  # 安装服务
  .\main_deployer.ps1 -Action install -ServiceName "MyApp" -ConfigType production

  # 卸载服务
  .\main_deployer.ps1 -Action uninstall -ServiceName "MyApp" -Force

  # 批量部署
  .\main_deployer.ps1 -Action batch -Computers @("server1", "server2")

  # 健康检查
  .\main_deployer.ps1 -Action health -ServiceName "MyApp"

详细文档请参考: .\docs\deployment_guide.md

"@ -ForegroundColor Cyan
}

function Test-Configuration {
    param(
        [string]$ConfigFile,
        [string]$ServiceName,
        [string]$InstallPath
    )
    
    try {
        Write-Log "INFO" "开始配置验证"
        
        if ($ConfigFile) {
            if (-not (Test-Path $ConfigFile)) {
                throw "配置文件不存在: $ConfigFile"
            }
            
            Write-Host "`n📋 验证配置文件: $ConfigFile" -ForegroundColor Cyan
            $config = Get-Content $ConfigFile | ConvertFrom-Json
            $validationResult = Validate-Config $config
            
            if ($validationResult.IsValid) {
                Write-Host "✅ 配置文件验证通过" -ForegroundColor Green
            } else {
                Write-Host "❌ 配置文件验证失败" -ForegroundColor Red
                $validationResult.Errors | ForEach-Object { Write-Host "  错误: $_" -ForegroundColor Red }
                return $false
            }
            
            if ($validationResult.Warnings.Count -gt 0) {
                Write-Host "⚠️ 配置警告:" -ForegroundColor Yellow
                $validationResult.Warnings | ForEach-Object { Write-Host "  警告: $_" -ForegroundColor Yellow }
            }
        } else {
            Write-Host "`n📋 生成默认配置" -ForegroundColor Cyan
            $result = Generate-ServiceConfig -ServiceName $ServiceName -InstallPath $InstallPath -ConfigType $ConfigType -OutputPath ""
            if ($result.Success) {
                Write-Host "✅ 配置生成成功: $($result.ConfigPath)" -ForegroundColor Green
                Write-Host "   大小: $($result.Summary.fileSize) 字节" -ForegroundColor Gray
            } else {
                Write-Host "❌ 配置生成失败: $($result.Message)" -ForegroundColor Red
                return $false
            }
        }
        
        return $true
        
    } catch {
        Write-Log "ERROR" "配置验证失败: $_"
        Write-Host "❌ 配置验证失败: $_" -ForegroundColor Red
        return $false
    }
}

function Show-DeploymentSummary {
    param(
        [string]$Action,
        [hashtable]$Result
    )
    
    Write-Host "`n=== 操作结果摘要 ===" -ForegroundColor Cyan
    
    $success = $Result.Success
    $status = if ($success) { "✅ 成功" } else { "❌ 失败" }
    
    Write-Host "操作: $Action" -ForegroundColor White
    Write-Host "状态: $status" -ForegroundColor $(if($success) {"Green"} else {"Red"})
    Write-Host "时间: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" -ForegroundColor Gray
    
    if ($Result.Message) {
        Write-Host "消息: $($Result.Message)" -ForegroundColor Gray
    }
    
    if ($Result.Details) {
        Write-Host "`n详细信息:" -ForegroundColor Cyan
        foreach ($detail in $Result.Details.Keys) {
            Write-Host "  $detail : $($Result.Details[$detail])" -ForegroundColor White
        }
    }
    
    Write-Host "`n详细日志请查看: $LogPath" -ForegroundColor Gray
}

# 主执行函数
function Main {
    try {
        # 初始化
        $initResult = Initialize-MainDeployer -Action $Action -ServiceName $ServiceName -LogPath $LogPath
        
        # 如果是交互模式，显示菜单
        if ($Interactive -and -not $Action) {
            $Action = Show-MainMenu
            if ($Action -eq "quit") {
                Write-Host "已退出" -ForegroundColor Yellow
                return
            } elseif ($Action -eq "help") {
                Show-Help
                return
            }
        }
        
        # 如果是help操作，显示帮助
        if ($Action -eq "help") {
            Show-Help
            return
        }
        
        # 验证配置（可选）
        if ($ValidateOnly) {
            $configValid = Test-Configuration -ConfigFile $ConfigFile -ServiceName $ServiceName -InstallPath $InstallPath
            if (-not $configValid) {
                exit 1
            }
            return
        }
        
        $deploymentResult = @{
            Success = $false
            Message = ""
            Details = @{}
        }
        
        # 执行操作
        switch ($Action.ToLower()) {
            "install" {
                Write-Host "`n🚀 开始安装Windows服务..." -ForegroundColor Green
                
                if ($DryRun) {
                    Write-Host "🔍 试运行模式 - 不会实际执行安装" -ForegroundColor Yellow
                    $deploymentResult.Success = $true
                    $deploymentResult.Message = "试运行完成"
                } else {
                    # 验证配置
                    if ($ConfigFile -or $ConfigType) {
                        $configValid = Test-Configuration -ConfigFile $ConfigFile -ServiceName $ServiceName -InstallPath $InstallPath
                        if (-not $configValid) {
                            $deploymentResult.Message = "配置验证失败"
                            break
                        }
                    }
                    
                    # 导入安装脚本
                    $installScript = Join-Path $ScriptRoot "..\install\install_service.ps1"
                    if (Test-Path $installScript) {
                        & $installScript -ServiceName $ServiceName -ServiceDisplayName $ServiceDisplayName -ServiceDescription $ServiceDescription -InstallDir $InstallPath -ConfigFile $ConfigFile -Interactive:$Interactive
                        
                        if ($LASTEXITCODE -eq 0) {
                            $deploymentResult.Success = $true
                            $deploymentResult.Message = "安装完成"
                            $deploymentResult.Details.InstallPath = $InstallPath
                        } else {
                            $deploymentResult.Message = "安装脚本执行失败"
                        }
                    } else {
                        $deploymentResult.Message = "安装脚本不存在"
                    }
                }
            }
            
            "uninstall" {
                Write-Host "`n🗑️ 开始卸载Windows服务..." -ForegroundColor Yellow
                
                if ($DryRun) {
                    Write-Host "🔍 试运行模式 - 不会实际执行卸载" -ForegroundColor Yellow
                    $deploymentResult.Success = $true
                    $deploymentResult.Message = "试运行完成"
                } else {
                    $uninstallScript = Join-Path $ScriptRoot "uninstall_service.ps1"
                    if (Test-Path $uninstallScript) {
                        & $uninstallScript -ServiceName $ServiceName -InstallPath $InstallPath -BackupPath $BackupPath -Force:$Force -KeepLogs:$KeepLogs -KeepConfig:$KeepConfig -TimeoutSeconds $TimeoutSeconds
                        
                        if ($LASTEXITCODE -eq 0) {
                            $deploymentResult.Success = $true
                            $deploymentResult.Message = "卸载完成"
                        } else {
                            $deploymentResult.Message = "卸载脚本执行失败"
                        }
                    } else {
                        $deploymentResult.Message = "卸载脚本不存在"
                    }
                }
            }
            
            "rollback" {
                Write-Host "`n🔄 开始回滚操作..." -ForegroundColor Yellow
                
                if ($DryRun) {
                    Write-Host "🔍 试运行模式 - 不会实际执行回滚" -ForegroundColor Yellow
                    $deploymentResult.Success = $true
                    $deploymentResult.Message = "试运行完成"
                } else {
                    $rollbackScript = Join-Path $ScriptRoot "rollback_recovery.ps1"
                    if (Test-Path $rollbackScript) {
                        & $rollbackScript -ServiceName $ServiceName -InstallPath $InstallPath -BackupPath $BackupPath -RecoveryMode "rollback" -Force:$Force -TimeoutSeconds $TimeoutSeconds
                        
                        if ($LASTEXITCODE -eq 0) {
                            $deploymentResult.Success = $true
                            $deploymentResult.Message = "回滚完成"
                        } else {
                            $deploymentResult.Message = "回滚脚本执行失败"
                        }
                    } else {
                        $deploymentResult.Message = "回滚脚本不存在"
                    }
                }
            }
            
            "recovery" {
                Write-Host "`n📁 开始恢复操作..." -ForegroundColor Green
                
                if ($DryRun) {
                    Write-Host "🔍 试运行模式 - 不会实际执行恢复" -ForegroundColor Yellow
                    $deploymentResult.Success = $true
                    $deploymentResult.Message = "试运行完成"
                } else {
                    $rollbackScript = Join-Path $ScriptRoot "rollback_recovery.ps1"
                    if (Test-Path $rollbackScript) {
                        & $rollbackScript -ServiceName $ServiceName -InstallPath $InstallPath -BackupPath $BackupPath -RecoveryMode "latest" -Force:$Force -TimeoutSeconds $TimeoutSeconds
                        
                        if ($LASTEXITCODE -eq 0) {
                            $deploymentResult.Success = $true
                            $deploymentResult.Message = "恢复完成"
                        } else {
                            $deploymentResult.Message = "恢复脚本执行失败"
                        }
                    } else {
                        $deploymentResult.Message = "恢复脚本不存在"
                    }
                }
            }
            
            "batch" {
                Write-Host "`n🌐 开始批量部署..." -ForegroundColor Green
                
                if ($DryRun) {
                    Write-Host "🔍 试运行模式 - 不会实际执行批量部署" -ForegroundColor Yellow
                    $deploymentResult.Success = $true
                    $deploymentResult.Message = "试运行完成"
                } else {
                    $batchScript = Join-Path $ScriptRoot "..\batch\batch_deploy.ps1"
                    if (Test-Path $batchScript) {
                        & $batchScript -ComputersFile $ComputersFile -Computers $Computers -ServiceName $ServiceName -InstallPath $InstallPath -MaxConcurrentJobs $MaxConcurrentJobs -TimeoutSeconds $TimeoutSeconds -Parallel:$Parallel -Interactive:$Interactive -DryRun:$DryRun
                        
                        if ($LASTEXITCODE -eq 0) {
                            $deploymentResult.Success = $true
                            $deploymentResult.Message = "批量部署完成"
                        } else {
                            $deploymentResult.Message = "批量部署脚本执行失败"
                        }
                    } else {
                        $deploymentResult.Message = "批量部署脚本不存在"
                    }
                }
            }
            
            "health" {
                Write-Host "`n❤️ 开始健康检查..." -ForegroundColor Cyan
                
                $healthResult = Get-ServiceHealthCheck -ServiceName $ServiceName
                
                Write-Host "总体状态: $($healthResult.OverallStatus)" -ForegroundColor $(switch($healthResult.OverallStatus) {
                    "Healthy" {"Green"}
                    "Warning" {"Yellow"}
                    "Critical" {"Red"}
                    default {"White"}
                })
                
                foreach ($check in $healthResult.Checks) {
                    $color = switch($check.Status) {
                        "Passed" {"Green"}
                        "Warning" {"Yellow"}
                        "Failed" {"Red"}
                        default {"White"}
                    }
                    Write-Host "  $($check.Name): $($check.Message)" -ForegroundColor $color
                }
                
                $deploymentResult.Success = $healthResult.OverallStatus -eq "Healthy"
                $deploymentResult.Message = "健康检查完成"
            }
            
            "status" {
                Write-Host "`n📊 查看服务状态..." -ForegroundColor Cyan
                
                $statusResult = Get-ServiceStatus -ServiceName $ServiceName
                
                Write-Host "名称: $($statusResult.Name)" -ForegroundColor White
                Write-Host "显示名称: $($statusResult.DisplayName)" -ForegroundColor White
                Write-Host "状态: $($statusResult.Status)" -ForegroundColor $(if($statusResult.Status -eq "Running") {"Green"} else {"Yellow"})
                Write-Host "启动类型: $($statusResult.StartType)" -ForegroundColor White
                
                if ($statusResult.ProcessId -gt 0) {
                    Write-Host "进程ID: $($statusResult.ProcessId)" -ForegroundColor White
                    Write-Host "内存使用: $($statusResult.MemoryUsage) MB" -ForegroundColor White
                }
                
                $deploymentResult.Success = $true
                $deploymentResult.Message = "状态查询完成"
            }
            
            "validate" {
                Write-Host "`n🔍 验证配置..." -ForegroundColor Cyan
                
                $configValid = Test-Configuration -ConfigFile $ConfigFile -ServiceName $ServiceName -InstallPath $InstallPath
                
                $deploymentResult.Success = $configValid
                $deploymentResult.Message = if ($configValid) { "配置验证通过" } else { "配置验证失败" }
            }
            
            default {
                Write-Host "❌ 不支持的操作: $Action" -ForegroundColor Red
                Show-Help
                $deploymentResult.Message = "不支持的操作"
            }
        }
        
        # 显示结果
        Show-DeploymentSummary -Action $Action -Result $deploymentResult
        
        # 设置退出代码
        exit $(if ($deploymentResult.Success) { 0 } else { 1 })
        
    } catch {
        Write-Log "ERROR" "主部署脚本执行失败: $_"
        Write-Host "`n❌ 执行失败: $_" -ForegroundColor Red
        Write-Host "详细日志请查看: $LogPath" -ForegroundColor Gray
        exit 1
    } finally {
        Write-Log "INFO" "=== 主部署脚本执行完成 ==="
    }
}

# 执行主函数
Main