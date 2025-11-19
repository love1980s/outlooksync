# 批量部署脚本
# 支持在多台Windows机器上批量部署Windows服务

param(
    [Parameter(Mandatory=$false)]
    [string]$ComputersFile = "",
    
    [Parameter(Mandatory=$false)]
    [string[]]$Computers = @(),
    
    [Parameter(Mandatory=$false)]
    [string]$DeploymentConfig = "",
    
    [Parameter(Mandatory=$false)]
    [string]$ServiceName = "WindowsService",
    
    [Parameter(Mandatory=$false)]
    [string]$InstallPath = "C:\Services\WindowsService",
    
    [Parameter(Mandatory=$false)]
    [int]$MaxConcurrentJobs = 5,
    
    [Parameter(Mandatory=$false)]
    [int]$TimeoutSeconds = 600,
    
    [Parameter(Mandatory=$false)]
    [switch]$Parallel = $true,
    
    [Parameter(Mandatory=$false)]
    [switch]$Interactive = $false,
    
    [Parameter(Mandatory=$false)]
    [switch]$DryRun = $false,
    
    [Parameter(Mandatory=$false)]
    [string]$LogPath = "C:\Services\Logs\batch_deployment.log"
)

$ErrorActionPreference = "Stop"

# 加载工具模块
$loggerPath = Join-Path $PSScriptRoot "..\utils\logger.ps1"
if (Test-Path $loggerPath) { . $loggerPath }

$envCheckPath = Join-Path $PSScriptRoot "..\utils\environment_check.ps1"
if (Test-Path $envCheckPath) { . $envCheckPath }

# 全局变量
$script:DeploymentResults = @()
$script:DeploymentJobs = @()

function Initialize-BatchDeployment {
    param(
        [string]$ComputersFile,
        [string[]]$Computers,
        [string]$LogPath
    )
    
    # 初始化日志
    Initialize-Logger -LogPath $LogPath
    Write-Log "INFO" "批量部署器初始化"
    Write-Log "INFO" "并行模式: $Parallel"
    Write-Log "INFO" "最大并发作业: $MaxConcurrentJobs"
    Write-Log "INFO" "超时时间: $TimeoutSeconds 秒"
    
    $targetComputers = @()
    
    # 从文件读取计算机列表
    if ($ComputersFile -and (Test-Path $ComputersFile)) {
        Write-Log "INFO" "从文件读取计算机列表: $ComputersFile"
        $fileContent = Get-Content $ComputersFile -ErrorAction SilentlyContinue
        foreach ($line in $fileContent) {
            $line = $line.Trim()
            if ($line -and $line -notmatch "^#" -and $line -notmatch "^//") {
                $targetComputers += $line
            }
        }
    }
    
    # 添加命令行传入的计算机
    if ($Computers.Count -gt 0) {
        $targetComputers += $Computers
    }
    
    # 去除重复项
    $targetComputers = $targetComputers | Select-Object -Unique
    
    Write-Log "INFO" "目标计算机数量: $($targetComputers.Count)"
    if ($targetComputers.Count -eq 0) {
        throw "没有指定目标计算机"
    }
    
    # 测试连通性
    Write-Log "INFO" "测试计算机连通性..."
    $reachableComputers = @()
    $unreachableComputers = @()
    
    foreach ($computer in $targetComputers) {
        try {
            if (Test-Connection -ComputerName $computer -Count 1 -Quiet -TimeoutSeconds 5) {
                $reachableComputers += $computer
                Write-Log "INFO" "计算机连通正常: $computer"
            } else {
                $unreachableComputers += $computer
                Write-Log "WARNING" "计算机无法连通: $computer"
            }
        } catch {
            $unreachableComputers += $computer
            Write-Log "WARNING" "连通性测试失败: $computer - $_"
        }
    }
    
    Write-Log "INFO" "可连通计算机: $($reachableComputers.Count)"
    Write-Log "WARNING" "无法连通计算机: $($unreachableComputers.Count)"
    
    return @{
        TargetComputers = $reachableComputers
        UnreachableComputers = $unreachableComputers
        TotalTargetCount = $targetComputers.Count
    }
}

function Test-RemoteDeploymentRequirements {
    param(
        [string]$Computer,
        [string]$ServiceName
    )
    
    $result = @{
        Success = $true
        Requirements = @{
            AdminAccess = $false
            PowerShell = $false
            WinRM = $false
            Available = $false
            Requirements = @()
            Issues = @()
        }
    }
    
    try {
        Write-Log "INFO" "检查远程部署要求: $Computer"
        
        # 测试管理员权限
        try {
            $adminTest = Invoke-Command -ComputerName $Computer -ScriptBlock {
                [Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()
            } | Select-Object -First 1 -ExpandProperty IsInRole
            
            $result.Requirements.AdminAccess = $adminTest
            if ($adminTest) {
                $result.Requirements.Requirements += "管理员权限: 通过"
            } else {
                $result.Requirements.Issues += "缺少管理员权限"
                $result.Success = $false
            }
        } catch {
            $result.Requirements.Issues += "管理员权限检查失败: $_"
            $result.Success = $false
        }
        
        # 测试PowerShell版本
        try {
            $psVersion = Invoke-Command -ComputerName $Computer -ScriptBlock { $PSVersionTable.PSVersion }
            if ($psVersion.Major -ge 5) {
                $result.Requirements.PowerShell = $true
                $result.Requirements.Requirements += "PowerShell 5.0+: 通过"
            } else {
                $result.Requirements.Issues += "PowerShell版本过低: $($psVersion.ToString())"
                $result.Success = $false
            }
        } catch {
            $result.Requirements.Issues += "PowerShell版本检查失败: $_"
            $result.Success = $false
        }
        
        # 测试WinRM服务
        try {
            $winrmStatus = Get-Service -ComputerName $Computer -Name WinRM -ErrorAction SilentlyContinue
            if ($winrmStatus -and $winrmStatus.Status -eq "Running") {
                $result.Requirements.WinRM = $true
                $result.Requirements.Requirements += "WinRM服务: 运行中"
            } else {
                $result.Requirements.Issues += "WinRM服务未运行"
                $result.Success = $false
            }
        } catch {
            $result.Requirements.Issues += "WinRM服务检查失败: $_"
            $result.Success = $false
        }
        
        # 测试可用空间
        try {
            $disk = Get-WmiObject -Class Win32_LogicalDisk -ComputerName $Computer | Where-Object { 
                $_.DeviceID -eq "C:" 
            }
            if ($disk) {
                $freeSpaceGB = [math]::Round($disk.FreeSpace / 1GB, 2)
                if ($freeSpaceGB -ge 1) {
                    $result.Requirements.Available = $true
                    $result.Requirements.Requirements += "可用空间: $freeSpaceGB GB"
                } else {
                    $result.Requirements.Issues += "可用空间不足: $freeSpaceGB GB"
                    $result.Success = $false
                }
            }
        } catch {
            $result.Requirements.Issues += "磁盘空间检查失败: $_"
            $result.Success = $false
        }
        
        # 检查服务是否已存在
        try {
            $service = Get-Service -ComputerName $Computer -Name $ServiceName -ErrorAction SilentlyContinue
            if ($service) {
                $result.Requirements.Issues += "服务已存在: $ServiceName"
                $result.Requirements.Requirements += "现有服务状态: $($service.Status)"
            }
        } catch {
            # 忽略检查失败
        }
        
        Write-Log "INFO" "要求检查完成: $Computer - $($result.Success ? '通过' : '失败')"
        
    } catch {
        $result.Success = $false
        $result.Requirements.Issues += "要求检查过程异常: $($_.Exception.Message)"
        Write-Log "ERROR" "远程要求检查失败: $Computer - $_"
    }
    
    return $result
}

function Invoke-RemoteDeployment {
    param(
        [string]$Computer,
        [string]$ServiceName,
        [string]$InstallPath,
        [hashtable]$DeploymentScript
    )
    
    $result = @{
        Computer = $Computer
        Success = $false
        StartTime = Get-Date
        EndTime = $null
        Duration = 0
        StepResults = @{
            Connection = $false
            Environment = $false
            Installation = $false
            Verification = $false
        }
        Output = ""
        Error = ""
    }
    
    try {
        Write-Log "INFO" "开始远程部署: $Computer"
        
        # 部署脚本
        $deploymentScriptBlock = {
            param($ServiceName, $InstallPath, $ScriptPath)
            
            $ErrorActionPreference = "Stop"
            $output = @()
            $errors = @()
            
            function Write-OutputLog {
                param($Message)
                $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
                $logEntry = "[$timestamp] [REMOTE] $Message"
                $script:RemoteOutput += $logEntry + "`n"
                Write-Host $logEntry
            }
            
            try {
                Write-OutputLog "开始远程部署过程"
                
                # 检查环境
                Write-OutputLog "检查环境要求..."
                # 这里可以调用本地环境检查脚本的逻辑
                
                # 创建安装目录
                if (-not (Test-Path $InstallPath)) {
                    New-Item -ItemType Directory -Path $InstallPath -Force
                    Write-OutputLog "创建安装目录: $InstallPath"
                }
                
                # 复制部署文件
                $sourceFiles = @(
                    "service_controller.ps1",
                    "config_generator.ps1"
                )
                
                foreach ($file in $sourceFiles) {
                    $sourcePath = Join-Path $ScriptPath $file
                    if (Test-Path $sourcePath) {
                        $destPath = Join-Path $InstallPath $file
                        Copy-Item $sourcePath $destPath -Force
                        Write-OutputLog "复制文件: $file"
                    }
                }
                
                # 生成配置文件
                Write-OutputLog "生成配置文件..."
                $configPath = Join-Path $InstallPath "config.json"
                
                # 创建服务（这里简化处理）
                Write-OutputLog "注册Windows服务..."
                
                # 模拟服务注册（实际环境中需要真正的服务可执行文件）
                $servicePath = "powershell.exe"
                $serviceArgs = "-ExecutionPolicy Bypass -File `"$InstallPath\service_controller.ps1`""
                
                $createResult = sc.exe create $ServiceName binPath= "$servicePath $serviceArgs" DisplayName= "$ServiceName Service" start= auto
                if ($LASTEXITCODE -eq 0) {
                    Write-OutputLog "服务创建成功"
                } else {
                    throw "服务创建失败: $createResult"
                }
                
                # 验证服务
                Write-OutputLog "验证服务状态..."
                Start-Sleep -Seconds 3
                $service = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
                
                if ($service) {
                    Write-OutputLog "服务验证通过: $($service.Status)"
                } else {
                    throw "服务验证失败"
                }
                
                Write-OutputLog "远程部署完成"
                return @{ Success = $true; Output = $script:RemoteOutput }
                
            } catch {
                Write-OutputLog "远程部署失败: $_"
                return @{ Success = $false; Error = $_.Exception.Message; Output = $script:RemoteOutput }
            }
        }
        
        # 获取当前脚本路径
        $scriptPath = Split-Path $PSScriptRoot -Parent
        
        # 执行远程部署
        $deploymentResult = Invoke-Command -ComputerName $Computer -ScriptBlock $deploymentScriptBlock -ArgumentList $ServiceName, $InstallPath, $scriptPath
        
        $result.Output = $deploymentResult.Output
        if (-not $deploymentResult.Success) {
            $result.Error = $deploymentResult.Error
            Write-Log "ERROR" "远程部署失败: $Computer - $($deploymentResult.Error)"
        } else {
            $result.Success = $true
            Write-Log "INFO" "远程部署成功: $Computer"
        }
        
    } catch {
        $result.Error = $_.Exception.Message
        Write-Log "ERROR" "远程部署异常: $Computer - $_"
    } finally {
        $result.EndTime = Get-Date
        $result.Duration = ($result.EndTime - $result.StartTime).TotalSeconds
    }
    
    return $result
}

function Start-BatchDeployment {
    param(
        [string[]]$Computers,
        [string]$ServiceName,
        [string]$InstallPath,
        [bool]$Parallel,
        [int]$MaxConcurrentJobs,
        [int]$TimeoutSeconds
    )
    
    Write-Log "INFO" "开始批量部署过程"
    
    $deploymentResults = @()
    $activeJobs = @()
    $computerIndex = 0
    
    while ($computerIndex -lt $Computers.Count -or $activeJobs.Count -gt 0) {
        # 启动新作业（如果未达到并发限制）
        while ($Parallel -and $activeJobs.Count -lt $MaxConcurrentJobs -and $computerIndex -lt $Computers.Count) {
            $computer = $Computers[$computerIndex]
            
            Write-Log "INFO" "启动部署作业: $computer"
            
            $job = Start-Job -ScriptBlock {
                param($Computer, $ServiceName, $InstallPath, $ScriptPath)
                
                # 加载必要的函数
                . (Join-Path $ScriptPath "..\utils\logger.ps1")
                . (Join-Path $ScriptPath "service_controller.ps1")
                
                # 执行远程部署
                return Invoke-RemoteDeployment -Computer $Computer -ServiceName $ServiceName -InstallPath $InstallPath
                
            } -ArgumentList $computer, $ServiceName, $InstallPath, $PSScriptRoot
            
            $activeJobs += @{
                Job = $job
                Computer = $computer
                StartTime = Get-Date
            }
            
            $computerIndex++
        }
        
        # 检查作业状态
        $completedJobs = @()
        foreach ($jobInfo in $activeJobs) {
            if ($jobInfo.Job.State -eq "Completed") {
                $completedJobs += $jobInfo
            } elseif ($jobInfo.Job.State -eq "Failed") {
                $completedJobs += $jobInfo
            }
        }
        
        # 处理完成的作业
        foreach ($jobInfo in $completedJobs) {
            try {
                $result = Receive-Job -Job $jobInfo.Job
                $result.Computer = $jobInfo.Computer
                $result.StartTime = $jobInfo.StartTime
                $result.EndTime = Get-Date
                $result.Duration = ($result.EndTime - $jobInfo.StartTime).TotalSeconds
                
                $deploymentResults += $result
                
                Write-Log "INFO" "作业完成: $($jobInfo.Computer) - $($result.Success ? '成功' : '失败')"
                
                # 显示结果
                $status = if ($result.Success) { "✅" } else { "❌" }
                $duration = [math]::Round($result.Duration, 1)
                Write-Host "$status $($jobInfo.Computer) - $duration 秒" -ForegroundColor $(if($result.Success) {"Green"} else {"Red"})
                
                if (-not $result.Success -and $result.Error) {
                    Write-Host "   错误: $($result.Error)" -ForegroundColor Red
                }
                
            } catch {
                Write-Log "ERROR" "处理作业结果失败: $($jobInfo.Computer) - $_"
            }
            
            # 清理作业
            Remove-Job -Job $jobInfo.Job -Force
            $activeJobs = $activeJobs | Where-Object { $_ -ne $jobInfo }
        }
        
        # 等待一下再检查
        if ($computerIndex -lt $Computers.Count -or $activeJobs.Count -gt 0) {
            Start-Sleep -Seconds 2
        }
    }
    
    Write-Log "INFO" "批量部署过程完成，总共处理了 $($deploymentResults.Count) 台计算机"
    
    return $deploymentResults
}

function Generate-DeploymentReport {
    param(
        [hashtable[]]$Results,
        [string]$OutputPath
    )
    
    try {
        $report = @{
            timestamp = Get-Date
            summary = @{
                totalComputers = $Results.Count
                successful = ($Results | Where-Object { $_.Success }).Count
                failed = ($Results | Where-Object { -not $_.Success }).Count
                averageDuration = [math]::Round(($Results | Measure-Object -Property Duration -Average).Average, 2)
                totalDuration = [math]::Round(($Results | Measure-Object -Property Duration -Sum).Sum, 2)
            }
            details = $Results
        }
        
        $reportJson = $report | ConvertTo-Json -Depth 4
        $reportJson | Out-File -FilePath $OutputPath -Encoding UTF8
        
        Write-Log "INFO" "部署报告生成完成: $OutputPath"
        return $true
        
    } catch {
        Write-Log "ERROR" "生成部署报告失败: $_"
        return $false
    }
}

function Show-DeploymentSummary {
    param(
        [hashtable[]]$Results,
        [hashtable]$InitResult
    )
    
    Write-Host "`n=== 批量部署摘要 ===" -ForegroundColor Cyan
    
    # 总体统计
    $successful = ($Results | Where-Object { $_.Success }).Count
    $failed = ($Results | Where-Object { -not $_.Success }).Count
    $total = $Results.Count
    
    Write-Host "目标计算机: $($InitResult.TotalTargetCount)" -ForegroundColor White
    Write-Host "可连通计算机: $($InitResult.TargetComputers.Count)" -ForegroundColor White
    Write-Host "已部署计算机: $total" -ForegroundColor White
    Write-Host "成功: $successful" -ForegroundColor Green
    Write-Host "失败: $failed" -ForegroundColor Red
    Write-Host "成功率: $([math]::Round(($successful / $total) * 100, 1))%" -ForegroundColor $(if($successful -eq $total) {"Green"} else {"Yellow"})
    
    if ($InitResult.UnreachableComputers.Count -gt 0) {
        Write-Host "`n无法连通的计算机:" -ForegroundColor Yellow
        foreach ($computer in $InitResult.UnreachableComputers) {
            Write-Host "  - $computer" -ForegroundColor Red
        }
    }
    
    if ($failed -gt 0) {
        Write-Host "`n失败的部署:" -ForegroundColor Red
        $failedResults = $Results | Where-Object { -not $_.Success }
        foreach ($result in $failedResults) {
            Write-Host "  - $($result.Computer): $($result.Error)" -ForegroundColor Red
        }
    }
    
    Write-Host "`n详细报告已保存到日志文件" -ForegroundColor Cyan
}

# 主函数
function Main {
    try {
        Write-Log "INFO" "开始批量部署Windows服务"
        
        # 初始化部署器
        $initResult = Initialize-BatchDeployment -ComputersFile $ComputersFile -Computers $Computers -LogPath $LogPath
        
        if ($initResult.TargetComputers.Count -eq 0) {
            throw "没有可用的目标计算机"
        }
        
        if ($DryRun) {
            Write-Host "`n🔍 试运行模式 - 不会实际执行部署" -ForegroundColor Yellow
            Write-Host "目标计算机:" -ForegroundColor Cyan
            foreach ($computer in $initResult.TargetComputers) {
                Write-Host "  - $computer" -ForegroundColor White
            }
            return
        }
        
        if (-not $Interactive) {
            $response = Read-Host "`n确定要在 $($initResult.TargetComputers.Count) 台计算机上部署服务吗? (y/N)"
            if ($response -ne "y" -and $response -ne "Y") {
                Write-Host "部署已取消" -ForegroundColor Yellow
                return
            }
        }
        
        # 执行批量部署
        Write-Host "`n🚀 开始批量部署..." -ForegroundColor Green
        $deploymentResults = Start-BatchDeployment -Computers $initResult.TargetComputers -ServiceName $ServiceName -InstallPath $InstallPath -Parallel $Parallel -MaxConcurrentJobs $MaxConcurrentJobs -TimeoutSeconds $TimeoutSeconds
        
        # 生成报告
        $reportPath = "C:\Services\Logs\batch_deployment_report_$(Get-Date -Format 'yyyyMMdd_HHmmss').json"
        Generate-DeploymentReport -Results $deploymentResults -OutputPath $reportPath
        
        # 显示摘要
        Show-DeploymentSummary -Results $deploymentResults -InitResult $initResult
        
    } catch {
        Write-Log "ERROR" "批量部署过程发生错误: $_"
        Write-Host "`n❌ 批量部署失败: $_" -ForegroundColor Red
        exit 1
    } finally {
        Write-Log "INFO" "批量部署脚本执行完成"
    }
}

# 执行主函数
Main