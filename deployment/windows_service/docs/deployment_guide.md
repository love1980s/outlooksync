# Windows Service 部署指南

## 概述

这是一个完整的Windows服务自动化部署解决方案，提供了从安装、配置、管理到回滚的全生命周期管理功能。

## 特性

- ✅ 自动化安装和配置
- ✅ 服务生命周期管理
- ✅ 批量部署支持
- ✅ 配置文件生成和验证
- ✅ 健康检查和监控
- ✅ 回滚和恢复机制
- ✅ 详细的日志记录
- ✅ 生产级安全配置

## 目录结构

```
deployment/windows_service/
├── install/
│   └── install_service.ps1          # 主安装脚本
├── config/
│   └── config_template.json         # 配置文件模板
├── scripts/
│   ├── main_deployer.ps1            # 主部署脚本（一键部署）
│   ├── service_controller.ps1       # 服务控制器
│   ├── config_generator.ps1         # 配置生成器
│   ├── uninstall_service.ps1        # 卸载脚本
│   └── rollback_recovery.ps1        # 回滚恢复脚本
├── utils/
│   ├── logger.ps1                   # 日志记录模块
│   └── environment_check.ps1        # 环境检查模块
├── batch/
│   └── batch_deploy.ps1             # 批量部署脚本
├── docs/
│   └── deployment_guide.md          # 本文档
├── logs/                            # 日志目录
└── backups/                         # 备份目录
```

## 快速开始

### 1. 基本安装

```powershell
# 以管理员权限运行PowerShell
.\main_deployer.ps1 -Action install -ServiceName "MyService" -ConfigType production
```

### 2. 交互式安装

```powershell
.\main_deployer.ps1 -Interactive
```

### 3. 使用配置文件安装

```powershell
.\main_deployer.ps1 -Action install -ServiceName "MyService" -ConfigFile "C:\configs\my_service.json" -ConfigType production
```

## 详细用法

### 安装服务

```powershell
# 生产环境安装
.\main_deployer.ps1 -Action install `
    -ServiceName "MyApp" `
    -ServiceDisplayName "My Application Service" `
    -ServiceDescription "My application running as Windows Service" `
    -InstallPath "D:\Services\MyApp" `
    -ConfigType "production"

# 开发环境安装
.\main_deployer.ps1 -Action install `
    -ServiceName "DevService" `
    -ConfigType "development" `
    -InstallPath "C:\Services\DevService"

# 最小配置安装
.\main_deployer.ps1 -Action install `
    -ServiceName "LightService" `
    -ConfigType "minimal"
```

### 服务管理

```powershell
# 查看服务状态
.\main_deployer.ps1 -Action status -ServiceName "MyService"

# 健康检查
.\main_deployer.ps1 -Action health -ServiceName "MyService"

# 手动控制服务
.\scripts\service_controller.ps1 -ServiceName "MyService" -Action start
.\scripts\service_controller.ps1 -ServiceName "MyService" -Action stop
.\scripts\service_controller.ps1 -ServiceName "MyService" -Action restart
```

### 配置管理

```powershell
# 生成配置文件
.\scripts\config_generator.ps1 -ServiceName "MyService" -InstallPath "C:\Services\MyService" -ConfigType production

# 验证配置文件
.\main_deployer.ps1 -Action validate -ConfigFile "C:\configs\my_service.json"

# 仅验证配置，不执行其他操作
.\main_deployer.ps1 -ValidateOnly -ConfigFile "C:\configs\my_service.json"
```

### 回滚和恢复

```powershell
# 回滚到最新备份
.\main_deployer.ps1 -Action rollback -ServiceName "MyService"

# 恢复特定版本
.\main_deployer.ps1 -Action recovery -ServiceName "MyService" -RecoveryMode "specific" -TargetVersion "1.0.0"

# 交互式回滚
.\main_deployer.ps1 -Action rollback -Interactive
```

### 卸载服务

```powershell
# 标准卸载
.\main_deployer.ps1 -Action uninstall -ServiceName "MyService"

# 保留日志和配置文件
.\main_deployer.ps1 -Action uninstall -ServiceName "MyService" -KeepLogs -KeepConfig

# 强制卸载（跳过确认）
.\main_deployer.ps1 -Action uninstall -ServiceName "MyService" -Force
```

### 批量部署

```powershell
# 部署到多台服务器
.\main_deployer.ps1 -Action batch `
    -Computers @("server1", "server2", "server3") `
    -ServiceName "MyService" `
    -InstallPath "C:\Services\MyService" `
    -MaxConcurrentJobs 3

# 从文件读取计算机列表
.\main_deployer.ps1 -Action batch `
    -ComputersFile "C:\configs\servers.txt" `
    -ServiceName "MyService"

# 串行部署
.\main_deployer.ps1 -Action batch `
    -Computers @("server1", "server2") `
    -Parallel:$false

# 试运行模式
.\main_deployer.ps1 -Action batch `
    -Computers @("server1", "server2") `
    -DryRun
```

## 配置类型说明

### 1. default（默认）
- 标准配置，适合大多数场景
- 包含基本日志记录、监控功能
- 自动启动和重启

### 2. development（开发）
- 调试友好的配置
- 详细的日志记录
- 较长的超时时间
- 禁用生产级安全特性

### 3. production（生产）
- 优化性能和稳定性
- 启用安全特性
- 完整的监控和告警
- 资源限制和保护

### 4. minimal（最小）
- 最小的功能集
- 仅包含必需功能
- 适合资源受限环境

### 5. enterprise（企业）
- 企业级功能
- 高级安全特性
- 完整的监控和合规性
- 高可用性和负载均衡

## 配置文件结构

配置文件采用JSON格式，主要包含以下部分：

```json
{
  "service": {
    "name": "ServiceName",
    "displayName": "Display Name",
    "description": "Service Description"
  },
  "paths": {
    "install": "C:\\Services\\ServiceName",
    "logs": "C:\\Services\\ServiceName\\Logs",
    "data": "C:\\Services\\ServiceName\\Data"
  },
  "logging": {
    "level": "INFO",
    "maxSize": "100MB",
    "maxFiles": 10
  },
  "runtime": {
    "startupTimeout": 30,
    "maxMemoryUsage": "512MB"
  },
  "security": {
    "encryption": {
      "enabled": false
    },
    "authentication": {
      "enabled": false
    }
  }
}
```

## 高级功能

### 1. 环境检查

脚本会自动检查以下环境要求：
- PowerShell版本（需要5.0+）
- .NET Framework版本
- 管理员权限
- 磁盘空间
- 网络连通性

```powershell
# 手动环境检查
Invoke-EnvironmentCheck -CheckLevel "Full"
```

### 2. 日志管理

系统提供完整的日志记录功能：
- 分级日志记录
- 日志轮转
- 日志分析报告
- 错误跟踪

```powershell
# 获取日志内容
Get-LogContent -Lines 100 -Level "ERROR"

# 导出日志报告
Export-LogReport -OutputPath "C:\Reports\log_report.html" -StartTime (Get-Date).AddDays(-1)

# 清理旧日志
Clear-OldLogs -DaysToKeep 30
```

### 3. 健康检查

系统提供多种健康检查：
- 服务状态检查
- 进程监控
- 磁盘空间检查
- 内存使用监控
- 网络连通性测试

```powershell
# 获取详细健康报告
Get-ServiceHealthCheck -ServiceName "MyService"
```

### 4. 备份和恢复

自动备份功能：
- 安装前备份
- 定期备份
- 版本管理
- 快速恢复

```powershell
# 查看可用备份
.\scripts\rollback_recovery.ps1 -ServiceName "MyService" -RecoveryMode "latest"

# 手动备份当前状态
Backup-ServiceData -ServiceName "MyService" -InstallPath "C:\Services\MyService"
```

### 5. 批量部署

批量部署功能：
- 并行部署
- 进度跟踪
- 错误处理
- 结果汇总

```powershell
# 查看批量部署帮助
Get-Help .\batch\batch_deploy.ps1 -Full
```

## 故障排除

### 常见问题

1. **权限不足**
   ```powershell
   # 确保以管理员身份运行PowerShell
   # 检查当前用户权限
   [Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()
   ```

2. **服务安装失败**
   ```powershell
   # 检查日志文件
   Get-Content "C:\Services\Logs\windows_service_deployment.log"
   
   # 验证配置文件
   .\main_deployer.ps1 -Action validate -ConfigFile "your_config.json"
   ```

3. **服务启动失败**
   ```powershell
   # 查看服务状态
   .\main_deployer.ps1 -Action status -ServiceName "MyService"
   
   # 检查事件日志
   .\scripts\service_controller.ps1 -ServiceName "MyService" -Action "logs"
   ```

4. **配置问题**
   ```powershell
   # 重新生成配置
   .\scripts\config_generator.ps1 -ServiceName "MyService" -ConfigType "production"
   ```

### 日志分析

日志文件位置：
- 主日志：`C:\Services\Logs\windows_service_deployment.log`
- 服务日志：`C:\Services\WindowsService\Logs\service.log`
- 错误日志：`C:\Services\Logs\errors.log`

日志级别：
- DEBUG：调试信息
- INFO：一般信息
- WARNING：警告信息
- ERROR：错误信息
- CRITICAL：严重错误

## 最佳实践

### 1. 安装前准备
- 备份现有配置和数据
- 验证环境要求
- 准备配置文件
- 确认网络连通性

### 2. 部署策略
- 先在测试环境验证
- 使用最小权限原则
- 启用详细的日志记录
- 设置适当的监控

### 3. 运维管理
- 定期检查服务健康状态
- 监控资源使用情况
- 定期备份重要数据
- 及时更新安全补丁

### 4. 应急处理
- 建立回滚计划
- 准备故障恢复流程
- 维护备用环境
- 培训运维人员

## 安全考虑

1. **权限控制**
   - 使用最小权限账户运行服务
   - 限制文件访问权限
   - 启用审计日志

2. **网络安全**
   - 限制网络访问
   - 使用加密通信
   - 定期更新证书

3. **数据保护**
   - 加密敏感数据
   - 安全的备份存储
   - 数据传输加密

4. **审计合规**
   - 启用详细审计
   - 定期安全检查
   - 保持合规性记录

## 技术支持

如需技术支持，请：
1. 查看部署日志文件
2. 运行健康检查
3. 收集错误信息
4. 提交问题报告

## 许可证

本项目采用MIT许可证，详见LICENSE文件。

---

**注意**：在生产环境中使用前，请务必在测试环境中充分验证所有功能。