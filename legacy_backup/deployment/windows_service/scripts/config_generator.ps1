# 配置文件生成器
# 生成和管理Windows服务的配置文件

param(
    [Parameter(Mandatory=$false)]
    [string]$ServiceName = "WindowsService",
    
    [Parameter(Mandatory=$false)]
    [string]$InstallPath = "C:\Services\WindowsService",
    
    [Parameter(Mandatory=$false)]
    [string]$ConfigType = "default",
    
    [Parameter(Mandatory=$false)]
    [string]$OutputPath = "",
    
    [Parameter(Mandatory=$false)]
    [switch]$Validate = $false,
    
    [Parameter(Mandatory=$false)]
    [switch]$Interactive = $false
)

$ErrorActionPreference = "Stop"

# 加载工具模块
$loggerPath = Join-Path $PSScriptRoot "..\utils\logger.ps1"
if (Test-Path $loggerPath) { . $loggerPath }

$envCheckPath = Join-Path $PSScriptRoot "..\utils\environment_check.ps1"
if (Test-Path $envCheckPath) { . $envCheckPath }

function Generate-ServiceConfig {
    param(
        [string]$ServiceName,
        [string]$InstallPath,
        [string]$ConfigType = "default",
        [string]$OutputPath = ""
    )
    
    try {
        Write-Log "INFO" "开始生成服务配置文件"
        Write-Log "INFO" "服务名称: $ServiceName"
        Write-Log "INFO" "安装路径: $InstallPath"
        Write-Log "INFO" "配置类型: $ConfigType"
        
        # 默认配置
        $config = Get-DefaultConfig -ServiceName $ServiceName -InstallPath $InstallPath
        
        # 根据类型调整配置
        switch ($ConfigType.ToLower()) {
            "development" {
                $config = Merge-Configs $config (Get-DevelopmentConfig)
            }
            "production" {
                $config = Merge-Configs $config (Get-ProductionConfig)
            }
            "minimal" {
                $config = Merge-Configs $config (Get-MinimalConfig)
            }
            "enterprise" {
                $config = Merge-Configs $config (Get-EnterpriseConfig)
            }
        }
        
        # 生成路径
        if (-not $OutputPath) {
            $OutputPath = Join-Path $InstallPath "config.json"
        }
        
        # 确保目录存在
        $configDir = Split-Path $OutputPath -Parent
        if (-not (Test-Path $configDir)) {
            New-Item -ItemType Directory -Path $configDir -Force | Out-Null
        }
        
        # 验证配置
        $validation = Validate-Config $config
        if (-not $validation.IsValid) {
            throw "配置验证失败: $($validation.Errors -join ', ')"
        }
        
        # 写入配置文件
        $jsonContent = $config | ConvertTo-Json -Depth 5
        $jsonContent | Out-File -FilePath $OutputPath -Encoding UTF8
        
        Write-Log "INFO" "配置文件生成完成: $OutputPath"
        Write-Log "INFO" "配置文件大小: $((Get-Item $OutputPath).Length) 字节"
        
        # 生成配置文件摘要
        $summary = @{
            generated = Get-Date
            serviceName = $ServiceName
            configPath = $OutputPath
            configType = $ConfigType
            fileSize = (Get-Item $OutputPath).Length
            sections = ($config.PSObject.Properties.Name | Sort-Object)
        }
        
        $summaryJson = $summary | ConvertTo-Json -Depth 2
        $summaryPath = Join-Path $configDir "config_summary.json"
        $summaryJson | Out-File -FilePath $summaryPath -Encoding UTF8
        
        return @{
            Success = $true
            ConfigPath = $OutputPath
            Summary = $summary
            Message = "配置文件生成成功"
        }
        
    } catch {
        Write-Log "ERROR" "生成配置文件失败: $_"
        return @{
            Success = $false
            Message = $_.Exception.Message
        }
    }
}

function Get-DefaultConfig {
    param(
        [string]$ServiceName,
        [string]$InstallPath
    )
    
    return @{
        service = @{
            name = $ServiceName
            displayName = "$ServiceName Service"
            description = "Windows Service Application"
            version = "1.0.0"
            author = "System Administrator"
        }
        paths = @{
            install = $InstallPath
            logs = Join-Path $InstallPath "Logs"
            data = Join-Path $InstallPath "Data"
            temp = Join-Path $InstallPath "Temp"
            backup = Join-Path $InstallPath "Backup"
            config = Join-Path $InstallPath "config.json"
        }
        logging = @{
            level = "INFO"
            format = "json"
            maxSize = 100MB
            maxFiles = 10
            rotation = @{
                enabled = $true
                daily = $true
                size = 10MB
            }
            targets = @(
                @{
                    type = "file"
                    path = Join-Path $InstallPath "Logs\service.log"
                    level = "INFO"
                    format = "text"
                },
                @{
                    type = "eventlog"
                    level = "WARNING"
                    source = $ServiceName
                }
            )
        }
        runtime = @{
            startupTimeout = 30
            shutdownTimeout = 30
            healthCheckInterval = 30
            maxMemoryUsage = 512MB
            maxCpuUsage = 50
            workingDirectory = $InstallPath
            environment = @{
                PATH = $env:PATH
                SystemRoot = $env:SystemRoot
            }
        }
        database = @{
            enabled = $false
            type = "sqlite"
            connectionString = Join-Path $InstallPath "Data\service.db"
            poolSize = 10
            timeout = 30
        }
        network = @{
            enabled = $false
            port = 8080
            ssl = @{
                enabled = $false
                certificatePath = ""
                privateKeyPath = ""
            }
            cors = @{
                enabled = $false
                origins = @("*")
            }
        }
        security = @{
            encryption = @{
                enabled = $false
                algorithm = "AES256"
                keyRotation = 365
            }
            authentication = @{
                enabled = $false
                method = "windows"
            }
            auditing = @{
                enabled = $true
                level = "standard"
            }
        }
        monitoring = @{
            metrics = @{
                enabled = $true
                endpoint = "/metrics"
            }
            performanceCounters = @{
                enabled = $true
                counters = @(
                    "Processor"
                    "Memory"
                    "Disk"
                    "Network"
                )
            }
            alerting = @{
                enabled = $false
                email = @{
                    smtpServer = ""
                    recipients = @()
                }
            }
        }
        features = @{
            autoStart = $true
            autoRestart = $true
            logRotation = $true
            healthChecks = $true
            performanceMonitoring = $true
            backupOnUpgrade = $true
        }
        advanced = @{
            threading = @{
                maxThreads = 10
                threadPoolSize = 5
            }
            caching = @{
                enabled = $true
                maxSize = 100
                expiration = 3600
            }
            compression = @{
                enabled = $false
                level = 6
            }
        }
    }
}

function Get-DevelopmentConfig {
    return @{
        logging = @{
            level = "DEBUG"
            format = "text"
        }
        runtime = @{
            startupTimeout = 60
            maxMemoryUsage = 256MB
        }
        database = @{
            connectionString = "Data\service_dev.db"
        }
        security = @{
            encryption = @{
                enabled = $false
            }
        }
        features = @{
            autoStart = $false
            healthChecks = $true
        }
    }
}

function Get-ProductionConfig {
    return @{
        logging = @{
            level = "INFO"
            format = "json"
            maxSize = "500MB"
            maxFiles = 20
        }
        runtime = @{
            startupTimeout = 60
            shutdownTimeout = 60
            maxMemoryUsage = "1GB"
            maxCpuUsage = 30
        }
        database = @{
            connectionString = ""
            poolSize = 20
        }
        security = @{
            encryption = @{
                enabled = $true
                algorithm = "AES256"
            }
            authentication = @{
                enabled = $true
                method = "windows"
            }
        }
        monitoring = @{
            metrics = @{
                enabled = $true
            }
            performanceCounters = @{
                enabled = $true
            }
            alerting = @{
                enabled = $true
            }
        }
        features = @{
            autoStart = $true
            autoRestart = $true
            logRotation = $true
            healthChecks = $true
            performanceMonitoring = $true
            backupOnUpgrade = $true
        }
    }
}

function Get-MinimalConfig {
    return @{
        logging = @{
            level = "INFO"
            format = "text"
            targets = @(
                @{
                    type = "file"
                    path = "logs\service.log"
                    level = "INFO"
                    format = "text"
                }
            )
        }
        runtime = @{
            startupTimeout = 30
            shutdownTimeout = 30
            maxMemoryUsage = "128MB"
        }
        database = @{
            enabled = $false
        }
        network = @{
            enabled = $false
        }
        security = @{
            auditing = @{
                enabled = $false
            }
        }
        monitoring = @{
            metrics = @{
                enabled = $false
            }
            performanceCounters = @{
                enabled = $false
            }
        }
        features = @{
            autoStart = $true
            autoRestart = $true
            logRotation = $false
            healthChecks = $false
            performanceMonitoring = $false
            backupOnUpgrade = $false
        }
    }
}

function Get-EnterpriseConfig {
    return @{
        logging = @{
            level = "INFO"
            format = "json"
            maxSize = "1GB"
            maxFiles = 50
            targets = @(
                @{
                    type = "file"
                    path = "logs\service.log"
                    level = "INFO"
                    format = "json"
                },
                @{
                    type = "eventlog"
                    level = "WARNING"
                    source = "EnterpriseService"
                },
                @{
                    type = "syslog"
                    level = "ERROR"
                    server = "logs.company.com"
                    port = 514
                }
            )
        }
        runtime = @{
            startupTimeout = 120
            shutdownTimeout = 120
            maxMemoryUsage = "2GB"
            maxCpuUsage = 25
        }
        database = @{
            enabled = $true
            type = "sqlserver"
            connectionString = ""
            poolSize = 50
            timeout = 60
        }
        network = @{
            enabled = $true
            port = 8443
            ssl = @{
                enabled = $true
                certificatePath = "certs\server.crt"
                privateKeyPath = "certs\server.key"
            }
            cors = @{
                enabled = $true
                origins = @("https://app.company.com")
            }
        }
        security = @{
            encryption = @{
                enabled = $true
                algorithm = "AES256"
                keyRotation = 90
            }
            authentication = @{
                enabled = $true
                method = "ldap"
                ldap = @{
                    server = "ldap.company.com"
                    baseDN = "DC=company,DC=com"
                }
            }
            auditing = @{
                enabled = $true
                level = "detailed"
                retention = 2555
            }
        }
        monitoring = @{
            metrics = @{
                enabled = $true
                endpoint = "/metrics"
                auth = $true
            }
            performanceCounters = @{
                enabled = $true
                counters = @(
                    "Processor"
                    "Memory"
                    "Disk"
                    "Network"
                    "Process"
                    "Thread"
                    "Handle"
                )
            }
            alerting = @{
                enabled = $true
                email = @{
                    smtpServer = "smtp.company.com"
                    port = 587
                    useSSL = $true
                    recipients = @("ops@company.com", "admin@company.com")
                }
                thresholds = @{
                    cpuPercent = 80
                    memoryMB = 1024
                    diskPercent = 90
                    responseTime = 5000
                }
            }
        }
        features = @{
            autoStart = $true
            autoRestart = $true
            logRotation = $true
            healthChecks = $true
            performanceMonitoring = $true
            backupOnUpgrade = $true
            highAvailability = $true
            loadBalancing = $true
        }
        advanced = @{
            threading = @{
                maxThreads = 20
                threadPoolSize = 10
            }
            caching = @{
                enabled = $true
                maxSize = 500
                expiration = 7200
                distributed = $true
            }
            compression = @{
                enabled = $true
                level = 9
            }
        }
    }
}

function Merge-Configs {
    param(
        [hashtable]$Base,
        [hashtable]$Override
    )
    
    $result = $Base.Clone()
    
    foreach ($key in $Override.Keys) {
        if ($result.ContainsKey($key) -and 
            $result[$key] -is [hashtable] -and 
            $Override[$key] -is [hashtable]) {
            $result[$key] = Merge-Configs $result[$key] $Override[$key]
        } else {
            $result[$key] = $Override[$key]
        }
    }
    
    return $result
}

function Validate-Config {
    param(
        [hashtable]$Config
    )
    
    $validation = @{
        IsValid = $true
        Errors = @()
        Warnings = @()
    }
    
    try {
        # 验证必需的配置节
        $requiredSections = @("service", "paths", "logging", "runtime", "features")
        foreach ($section in $requiredSections) {
            if (-not $Config.ContainsKey($section)) {
                $validation.Errors += "缺少必需的配置节: $section"
                $validation.IsValid = $false
            }
        }
        
        # 验证服务配置
        if ($Config.ContainsKey("service")) {
            $service = $Config.service
            if (-not $service.name) {
                $validation.Errors += "服务名称不能为空"
                $validation.IsValid = $false
            }
        }
        
        # 验证路径配置
        if ($Config.ContainsKey("paths")) {
            $paths = $Config.paths
            $pathKeys = @("install", "logs", "data", "temp", "backup")
            foreach ($key in $pathKeys) {
                if (-not $paths[$key]) {
                    $validation.Warnings += "路径配置缺少: $key"
                }
            }
        }
        
        # 验证日志配置
        if ($Config.ContainsKey("logging")) {
            $logging = $Config.logging
            $validLevels = @("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
            if ($logging.level -and $validLevels -notcontains $logging.level.ToUpper()) {
                $validation.Warnings += "无效的日志级别: $($logging.level)"
            }
        }
        
        # 验证网络配置
        if ($Config.ContainsKey("network") -and $Config.network.enabled) {
            $network = $Config.network
            if ($network.port -and ($network.port -lt 1 -or $network.port -gt 65535)) {
                $validation.Errors += "无效的端口号: $($network.port)"
                $validation.IsValid = $false
            }
        }
        
        # 验证安全配置
        if ($Config.ContainsKey("security")) {
            $security = $Config.security
            if ($security.encryption.enabled -and -not $security.encryption.algorithm) {
                $validation.Warnings += "启用了加密但未指定算法"
            }
        }
        
    } catch {
        $validation.Errors += "配置验证过程异常: $($_.Exception.Message)"
        $validation.IsValid = $false
    }
    
    return $validation
}

function Export-ConfigTemplate {
    param(
        [string]$OutputPath,
        [string]$TemplateType = "complete"
    )
    
    try {
        $templates = @{
            complete = @{
                description = "完整配置模板，包含所有可用选项"
                sections = @("service", "paths", "logging", "runtime", "database", "network", "security", "monitoring", "features", "advanced")
            }
            minimal = @{
                description = "最小配置模板，仅包含必需选项"
                sections = @("service", "paths", "logging", "runtime")
            }
            development = @{
                description = "开发环境配置模板"
                sections = @("service", "paths", "logging", "runtime", "database")
            }
            production = @{
                description = "生产环境配置模板"
                sections = @("service", "paths", "logging", "runtime", "database", "network", "security", "monitoring", "features")
            }
        }
        
        if (-not $templates.ContainsKey($TemplateType)) {
            throw "不支持的模板类型: $TemplateType"
        }
        
        $template = $templates[$TemplateType]
        $config = Get-DefaultConfig "TemplateService" "C:\Services"
        
        # 生成注释
        $comments = @"
# Windows Service 配置模板
# 模板类型: $($template.description)
# 生成时间: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')
# 使用说明: 根据实际需求修改配置值，删除不需要的节

$($config | ConvertTo-Json -Depth 5)
"@
        
        $comments | Out-File -FilePath $OutputPath -Encoding UTF8
        
        Write-Log "INFO" "配置模板导出完成: $OutputPath"
        return $true
        
    } catch {
        Write-Log "ERROR" "导出配置模板失败: $_"
        return $false
    }
}

# 主函数
function Main {
    Write-Log "INFO" "配置文件生成器启动"
    
    if ($Validate) {
        Write-Log "INFO" "验证配置文件"
        if (Test-Path $OutputPath) {
            $config = Get-Content $OutputPath | ConvertFrom-Json
            $result = Validate-Config $config
            
            Write-Host "`n配置验证结果:" -ForegroundColor Cyan
            if ($result.IsValid) {
                Write-Host "✅ 配置验证通过" -ForegroundColor Green
            } else {
                Write-Host "❌ 配置验证失败" -ForegroundColor Red
            }
            
            if ($result.Errors.Count -gt 0) {
                Write-Host "`n错误:" -ForegroundColor Red
                $result.Errors | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red }
            }
            
            if ($result.Warnings.Count -gt 0) {
                Write-Host "`n警告:" -ForegroundColor Yellow
                $result.Warnings | ForEach-Object { Write-Host "  - $_" -ForegroundColor Yellow }
            }
        } else {
            Write-Host "配置文件不存在: $OutputPath" -ForegroundColor Red
            exit 1
        }
    } else {
        # 生成配置
        $result = Generate-ServiceConfig -ServiceName $ServiceName -InstallPath $InstallPath -ConfigType $ConfigType -OutputPath $OutputPath
        
        if ($result.Success) {
            Write-Host "`n✅ 配置文件生成成功" -ForegroundColor Green
            Write-Host "路径: $($result.ConfigPath)" -ForegroundColor Cyan
            Write-Host "摘要: $($result.Summary | ConvertTo-Json)" -ForegroundColor White
        } else {
            Write-Host "`n❌ 配置文件生成失败: $($result.Message)" -ForegroundColor Red
            exit 1
        }
    }
}

# 执行主函数
Main