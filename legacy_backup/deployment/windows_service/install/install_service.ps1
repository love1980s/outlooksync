# Windows Service 自动安装脚本
# 作者: Windows Service Deployment Team
# 版本: 2.0
# 描述: 生产级Windows服务自动化部署解决方案

param(
    [Parameter(Mandatory=$false)]
    [string]$ServiceName = "WindowsService",

    [Parameter(Mandatory=$false)]
    [string]$ServiceDisplayName = "Windows Service",

    [Parameter(Mandatory=$false)]
    [string]$ServiceDescription = "Windows Service Application",

    [Parameter(Mandatory=$false)]
    [string]$InstallDir = "C:\Services\WindowsService",

    [Parameter(Mandatory=$false)]
    [string]$ConfigFile = "",

    [Parameter(Mandatory=$false)]
    [switch]$Interactive = $false,

    [Parameter(Mandatory=$false)]
    [string]$LogPath = "C:\Services\Logs\deployment.log"
)

# 导入模块和脚本
$ErrorActionPreference = "Stop"
Set-PSDebug -Strict

# 加载工具脚本
$utilsPath = Join-Path $PSScriptRoot "..\utils\logger.ps1"
if (Test-Path $utilsPath) { . $utilsPath }

$envCheckPath = Join-Path $PSScriptRoot "..\utils\environment_check.ps1"
if (Test-Path $envCheckPath) { . $envCheckPath }

$configPath = Join-Path $PSScriptRoot "..\scripts\config_generator.ps1"
if (Test-Path $configPath) { . $configPath }

# 初始化日志
Initialize-Logger -LogPath $LogPath

try {
    Write-Log "INFO" "开始Windows服务安装过程..."
    Write-Log "INFO" "服务名称: $ServiceName"
    Write-Log "INFO" "安装路径: $InstallDir"
    Write-Log "INFO" "日志路径: $LogPath"

    # 检查管理员权限
    if (-NOT ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole] "Administrator")) {
        throw "需要管理员权限运行此脚本"
    }

    # 环境检查
    Write-Log "INFO" "执行环境检查..."
    $envResult = Invoke-EnvironmentCheck
    if (-not $envResult.Success) {
        throw "环境检查失败: $($envResult.Message)"
    }
    Write-Log "INFO" "环境检查完成: $($envResult.Message)"

    # 创建安装目录
    Write-Log "INFO" "创建安装目录..."
    if (-not (Test-Path $InstallDir)) {
        New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
        Write-Log "INFO" "创建目录: $InstallDir"
    }

    # 复制服务文件
    Write-Log "INFO" "复制服务文件..."
    $sourceFiles = @(
        "..\scripts\service_controller.ps1",
        "..\config\config_template.json",
        "..\utils\*.ps1"
    )

    foreach ($file in $sourceFiles) {
        $sourcePath = Join-Path $PSScriptRoot $file
        if (Test-Path $sourcePath) {
            Copy-Item $sourcePath $InstallDir -Force -Recurse
            Write-Log "INFO" "复制文件: $sourcePath"
        }
    }

    # 生成配置文件
    if ($ConfigFile) {
        Write-Log "INFO" "使用指定配置文件: $ConfigFile"
        if (Test-Path $ConfigFile) {
            Copy-Item $ConfigFile (Join-Path $InstallDir "config.json") -Force
        } else {
            Write-Log "WARNING" "配置文件不存在，使用模板生成"
            $configData = @{
                service = @{
                    name = $ServiceName
                    displayName = $ServiceDisplayName
                    description = $ServiceDescription
                }
                settings = @{
                    logLevel = "INFO"
                    logPath = "$InstallDir\Logs"
                    dataPath = "$InstallDir\Data"
                    maxLogFiles = 10
                }
            }
            $configData | ConvertTo-Json -Depth 3 | Set-Content (Join-Path $InstallDir "config.json")
        }
    } else {
        Write-Log "INFO" "生成配置文件..."
        Generate-ServiceConfig -ServiceName $ServiceName -InstallPath $InstallDir
    }

    # 注册Windows服务
    Write-Log "INFO" "注册Windows服务..."
    $servicePath = Join-Path $InstallDir "WindowsService.exe"
    
    # 检查是否存在可执行文件
    if (-not (Test-Path $servicePath)) {
        Write-Log "WARNING" "未找到服务可执行文件，尝试使用PowerShell版本"
        $servicePath = "powershell.exe"
        $serviceArgs = "-ExecutionPolicy Bypass -File `"$InstallDir\service_controller.ps1`""
        
        sc.exe create $ServiceName binPath= "$servicePath $serviceArgs" DisplayName= $ServiceDisplayName start= auto
        if ($LASTEXITCODE -ne 0) {
            throw "服务注册失败"
        }
    } else {
        sc.exe create $ServiceName binPath= $servicePath DisplayName= $ServiceDisplayName start= auto
        if ($LASTEXITCODE -ne 0) {
            throw "服务注册失败"
        }
    }

    # 设置服务描述
    sc.exe description $ServiceName $ServiceDescription

    # 设置恢复选项
    sc.exe failure $ServiceName reset= 86400 actions= restart/60000/restart/60000/restart/60000

    # 创建日志目录
    $logDir = Join-Path $InstallDir "Logs"
    if (-not (Test-Path $logDir)) {
        New-Item -ItemType Directory -Path $logDir -Force | Out-Null
    }

    # 创建数据目录
    $dataDir = Join-Path $InstallDir "Data"
    if (-not (Test-Path $dataDir)) {
        New-Item -ItemType Directory -Path $dataDir -Force | Out-Null
    }

    # 设置目录权限
    Write-Log "INFO" "设置目录权限..."
    $acl = Get-Acl $InstallDir
    $accessRule = New-Object System.Security.AccessControl.FileSystemAccessRule("NT AUTHORITY\LOCAL SERVICE","FullControl","ContainerInherit,ObjectInherit","None","Allow")
    $acl.SetAccessRule($accessRule)
    Set-Acl $InstallDir $acl

    # 启动服务
    Write-Log "INFO" "启动服务..."
    Start-Service $ServiceName
    Start-Sleep -Seconds 5

    # 验证服务状态
    Write-Log "INFO" "验证服务状态..."
    $service = Get-Service -Name $ServiceName
    if ($service.Status -eq "Running") {
        Write-Log "INFO" "服务安装和启动成功"
    } else {
        throw "服务启动失败，状态: $($service.Status)"
    }

    # 生成安装报告
    Write-Log "INFO" "生成安装报告..."
    $report = @{
        timestamp = Get-Date
        serviceName = $ServiceName
        installPath = $InstallDir
        status = "Success"
        version = "2.0"
    }
    $report | ConvertTo-Json | Set-Content (Join-Path $InstallDir "install_report.json")

    Write-Host "`n✅ Windows服务安装完成！" -ForegroundColor Green
    Write-Host "服务名称: $ServiceName" -ForegroundColor Cyan
    Write-Host "安装路径: $InstallDir" -ForegroundColor Cyan
    Write-Host "状态: 运行中" -ForegroundColor Green
    
} catch {
    Write-Log "ERROR" "安装过程发生错误: $_"
    Write-Host "❌ 安装失败: $_" -ForegroundColor Red
    exit 1
} finally {
    Write-Log "INFO" "Windows服务安装脚本执行完成"
}