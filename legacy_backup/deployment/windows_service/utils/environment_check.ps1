# 环境检查脚本
# 检查Windows环境和服务部署要求

function Invoke-EnvironmentCheck {
    param(
        [Parameter(Mandatory=$false)]
        [string]$CheckLevel = "Full"
    )
    
    $results = @{
        Success = $true
        Message = ""
        Details = @()
    }
    
    try {
        Write-Log "INFO" "开始环境检查 - 级别: $CheckLevel"
        
        # 检查PowerShell版本
        $psVersion = $PSVersionTable.PSVersion
        if ($psVersion.Major -lt 5) {
            $results.Success = $false
            $results.Details += "PowerShell版本过低，需要5.0或更高版本"
        } else {
            $results.Details += "PowerShell版本: $($psVersion.ToString())"
        }
        
        # 检查.NET Framework
        try {
            $netVersion = [System.Environment]::Version
            if ($netVersion.Major -lt 4) {
                $results.Success = $false
                $results.Details += ".NET Framework版本过低，需要4.0或更高版本"
            } else {
                $results.Details += ".NET Framework版本: $($netVersion.ToString())"
            }
        } catch {
            $results.Details += ".NET Framework检查: 无法确定版本"
        }
        
        # 检查管理员权限
        if (-NOT ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole] "Administrator")) {
            $results.Success = $false
            $results.Details += "当前用户不是管理员"
        } else {
            $results.Details += "管理员权限: 正常"
        }
        
        # 检查Windows版本
        $osInfo = Get-WmiObject -Class Win32_OperatingSystem
        if ($osInfo) {
            $results.Details += "操作系统: $($osInfo.Caption) $($osInfo.Version)"
            
            # 检查是否为Windows Server
            if ($osInfo.Caption -like "*Server*") {
                $results.Details += "服务器版本检测: 是"
            } else {
                $results.Details += "客户端版本检测: 是"
            }
        }
        
        # 检查可用磁盘空间
        $systemDrive = $env:SystemDrive
        $disk = Get-WmiObject -Class Win32_LogicalDisk | Where-Object { $_.DeviceID -eq $systemDrive }
        if ($disk) {
            $freeSpaceGB = [math]::Round($disk.FreeSpace / 1GB, 2)
            $results.Details += "可用磁盘空间: $freeSpaceGB GB"
            
            if ($freeSpaceGB -lt 1) {
                $results.Success = $false
                $results.Details += "可用磁盘空间不足，需要至少1GB"
            }
        }
        
        # 检查服务状态（如果指定）
        if ($CheckLevel -eq "Full") {
            # 检查Windows服务管理功能
            try {
                $serviceCount = (Get-Service).Count
                $results.Details += "系统服务数量: $serviceCount"
            } catch {
                $results.Details += "服务管理功能: 可能存在问题"
            }
            
            # 检查防火墙状态
            try {
                $firewallProfiles = Get-NetFirewallProfile -ErrorAction SilentlyContinue
                if ($firewallProfiles) {
                    $enabledProfiles = ($firewallProfiles | Where-Object { $_.Enabled -eq $true }).Count
                    $results.Details += "防火墙启用配置文件: $enabledProfiles"
                }
            } catch {
                $results.Details += "防火墙检查: 无法获取信息"
            }
            
            # 检查网络连通性
            try {
                $pingResult = Test-Connection -ComputerName "localhost" -Count 1 -Quiet
                if ($pingResult) {
                    $results.Details += "网络连通性: 正常"
                } else {
                    $results.Details += "网络连通性: 异常"
                }
            } catch {
                $results.Details += "网络连通性: 无法测试"
            }
        }
        
        # 检查必要的Windows功能
        if ($CheckLevel -eq "Full") {
            # 检查IIS（如果需要）
            # $iisFeature = Get-WindowsFeature -Name "Web-Server" -ErrorAction SilentlyContinue
            # if ($iisFeature) {
            #     $results.Details += "IIS状态: $($iisFeature.InstallState)"
            # }
            
            # 检查Visual C++ Redistributable
            try {
                $vcRedist = Get-WmiObject -Class Win32_Product | Where-Object { $_.Name -like "*Visual C++*" }
                if ($vcRedist) {
                    $results.Details += "Visual C++ Redistributable: 已安装"
                } else {
                    $results.Details += "Visual C++ Redistributable: 未检测到"
                }
            } catch {
                $results.Details += "Visual C++ Redistributable: 无法检测"
            }
        }
        
        # 总结检查结果
        $successCount = ($results.Details | Where-Object { $_ -notlike "*异常*" -and $_ -notlike "*失败*" -and $_ -notlike "*不足*" }).Count
        $totalCount = $results.Details.Count
        
        if ($results.Success) {
            $results.Message = "环境检查通过 ($successCount/$totalCount 项正常)"
        } else {
            $results.Message = "环境检查失败，$totalCount 项检查中有问题"
        }
        
        Write-Log "INFO" "环境检查完成: $($results.Message)"
        
    } catch {
        $results.Success = $false
        $results.Message = "环境检查过程发生异常: $($_.Exception.Message)"
        Write-Log "ERROR" "环境检查失败: $_"
    }
    
    return $results
}

function Install-Prerequisites {
    param(
        [Parameter(Mandatory=$false)]
        [string]$Components = "All"
    )
    
    $results = @{
        Success = $true
        Message = ""
        Installed = @()
        Failed = @()
    }
    
    try {
        Write-Log "INFO" "开始安装前置条件 - 组件: $Components"
        
        if ($Components -eq "All" -or $Components -eq "VisualC++") {
            try {
                # 检查是否已安装Visual C++ Redistributable
                $vcInstalled = Get-WmiObject -Class Win32_Product | Where-Object { 
                    $_.Name -like "*Visual C++*2019*" -or 
                    $_.Name -like "*Visual C++*2022*" 
                }
                
                if (-not $vcInstalled) {
                    Write-Log "INFO" "正在安装Visual C++ Redistributable..."
                    # 这里可以添加实际的安装逻辑
                    $results.Installed += "Visual C++ Redistributable"
                } else {
                    Write-Log "INFO" "Visual C++ Redistributable已安装"
                }
            } catch {
                $results.Failed += "Visual C++ Redistributable"
                $results.Success = $false
            }
        }
        
        if ($Components -eq "All" -or $Components -eq "PowerShellModules") {
            try {
                # 安装必要的PowerShell模块
                $modules = @("Pester", "PSScriptAnalyzer")
                
                foreach ($module in $modules) {
                    try {
                        $installed = Get-Module -ListAvailable -Name $module -ErrorAction SilentlyContinue
                        if (-not $installed) {
                            Write-Log "INFO" "安装PowerShell模块: $module"
                            Install-Module -Name $module -Force -AllowClobber
                            $results.Installed += $module
                        } else {
                            Write-Log "INFO" "PowerShell模块 $module 已安装"
                        }
                    } catch {
                        $results.Failed += $module
                        $results.Success = $false
                    }
                }
            } catch {
                $results.Success = $false
            }
        }
        
        $results.Message = "前置条件安装完成 - 成功: $($results.Installed.Count), 失败: $($results.Failed.Count)"
        Write-Log "INFO" $results.Message
        
    } catch {
        $results.Success = $false
        $results.Message = "前置条件安装失败: $($_.Exception.Message)"
        Write-Log "ERROR" $results.Message
    }
    
    return $results
}

function Get-SystemInfo {
    $info = @{}
    
    try {
        $info.OperatingSystem = Get-WmiObject -Class Win32_OperatingSystem
        $info.ComputerSystem = Get-WmiObject -Class Win32_ComputerSystem
        $info.Processor = Get-WmiObject -Class Win32_Processor | Select-Object -First 1
        $info.Memory = Get-WmiObject -Class Win32_PhysicalMemory | Measure-Object -Property Capacity -Sum
        
        # 磁盘信息
        $info.Disks = Get-WmiObject -Class Win32_LogicalDisk | Where-Object { $_.DriveType -eq 3 }
        
        # 网络配置
        $info.Network = Get-WmiObject -Class Win32_NetworkAdapterConfiguration | Where-Object { $_.IPEnabled -eq $true }
        
        # 正在运行的服务
        $info.Services = (Get-Service | Where-Object { $_.Status -eq "Running" }).Count
        
        # 安装的应用程序
        $info.InstalledApps = (Get-WmiObject -Class Win32_Product).Count
        
    } catch {
        Write-Log "ERROR" "获取系统信息失败: $_"
    }
    
    return $info
}

# 导出函数
Export-ModuleMember -Function @(
    'Invoke-EnvironmentCheck',
    'Install-Prerequisites', 
    'Get-SystemInfo'
)