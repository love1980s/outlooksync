# Windows Service 自动化部署解决方案

[![PowerShell](https://img.shields.io/badge/PowerShell-5.0+-blue.svg)](https://docs.microsoft.com/en-us/powershell/)
[![.NET](https://img.shields.io/badge/.NET-4.0+-purple.svg)](https://dotnet.microsoft.com/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Version](https://img.shields.io/badge/Version-2.0-orange.svg)](CHANGELOG.md)

## 简介

这是一个完整的Windows服务自动化部署解决方案，提供从安装、配置、管理到回滚的全生命周期管理功能。适用于企业级生产环境，支持批量部署、高可用性和安全合规要求。

## ✨ 核心特性

### 🚀 自动化部署
- 一键安装和配置
- 智能依赖检查
- 配置文件自动生成
- 静默安装支持

### 🔧 完整生命周期管理
- 服务安装/卸载
- 启动/停止/重启
- 健康检查和监控
- 状态查询和报告

### 🌐 批量部署
- 并行部署多台服务器
- 进度跟踪和错误处理
- 部署结果汇总
- 试运行模式

### 🔄 回滚和恢复
- 自动备份
- 版本回滚
- 快速恢复
- 数据保护

### 📊 监控和日志
- 分级日志记录
- 实时健康监控
- 性能指标收集
- 告警和通知

### 🔐 安全和合规
- 最小权限原则
- 数据加密
- 审计日志
- 安全配置

## 📋 系统要求

- **操作系统**: Windows Server 2012 R2+ / Windows 10+
- **PowerShell**: 5.0+
- **.NET Framework**: 4.0+
- **权限**: 管理员权限
- **磁盘空间**: 至少1GB可用空间

## 🏗️ 项目结构

```
deployment/windows_service/
├── 📁 install/                  # 安装模块
│   └── install_service.ps1      # 主安装脚本
├── 📁 config/                   # 配置模板
│   └── config_template.json     # 配置文件模板
├── 📁 scripts/                  # 核心脚本
│   ├── main_deployer.ps1        # 🚀 主部署脚本（一键部署）
│   ├── service_controller.ps1   # 服务控制器
│   ├── config_generator.ps1     # 配置生成器
│   ├── uninstall_service.ps1    # 卸载脚本
│   └── rollback_recovery.ps1    # 回滚恢复脚本
├── 📁 utils/                    # 工具模块
│   ├── logger.ps1               # 日志记录模块
│   └── environment_check.ps1    # 环境检查模块
├── 📁 batch/                    # 批量部署
│   └── batch_deploy.ps1         # 批量部署脚本
├── 📁 docs/                     # 文档
│   └── deployment_guide.md      # 详细部署指南
├── 📁 logs/                     # 日志目录
└── 📁 backups/                  # 备份目录
```

## 🚀 快速开始

### 1. 基本安装

```powershell
# 以管理员权限运行PowerShell
.\scripts\main_deployer.ps1 -Action install -ServiceName "MyService" -ConfigType production
```

### 2. 交互式安装

```powershell
.\scripts\main_deployer.ps1 -Interactive
```

### 3. 使用配置文件

```powershell
.\scripts\main_deployer.ps1 -Action install `
    -ServiceName "MyApp" `
    -ConfigFile "C:\configs\my_service.json" `
    -ConfigType "production"
```

## 📖 详细用法

### 服务管理

```powershell
# 查看服务状态
.\scripts\main_deployer.ps1 -Action status -ServiceName "MyService"

# 健康检查
.\scripts\main_deployer.ps1 -Action health -ServiceName "MyService"

# 启动/停止/重启服务
.\scripts\service_controller.ps1 -ServiceName "MyService" -Action start
.\scripts\service_controller.ps1 -ServiceName "MyService" -Action stop
.\scripts\service_controller.ps1 -ServiceName "MyService" -Action restart
```

### 配置管理

```powershell
# 生成配置文件
.\scripts\config_generator.ps1 -ServiceName "MyService" -ConfigType production

# 验证配置文件
.\scripts\main_deployer.ps1 -Action validate -ConfigFile "C:\configs\my_service.json"

# 仅验证配置
.\scripts\main_deployer.ps1 -ValidateOnly -ConfigFile "C:\configs\my_service.json"
```

### 回滚和恢复

```powershell
# 回滚到最新备份
.\scripts\main_deployer.ps1 -Action rollback -ServiceName "MyService"

# 恢复特定版本
.\scripts\main_deployer.ps1 -Action recovery -RecoveryMode specific -TargetVersion "1.0.0"

# 交互式恢复
.\scripts\main_deployer.ps1 -Action recovery -Interactive
```

### 批量部署

```powershell
# 部署到多台服务器
.\scripts\main_deployer.ps1 -Action batch `
    -Computers @("server1", "server2", "server3") `
    -ServiceName "MyService" `
    -MaxConcurrentJobs 3

# 从文件读取服务器列表
.\scripts\main_deployer.ps1 -Action batch `
    -ComputersFile "C:\configs\servers.txt" `
    -ServiceName "MyService"

# 试运行模式
.\scripts\main_deployer.ps1 -Action batch `
    -Computers @("server1", "server2") `
    -DryRun
```

## ⚙️ 配置类型

| 类型 | 描述 | 适用场景 |
|------|------|----------|
| **default** | 标准配置，包含基本功能 | 一般应用场景 |
| **development** | 开发环境配置，启用调试 | 开发测试环境 |
| **production** | 生产环境配置，优化性能 | 生产环境部署 |
| **minimal** | 最小配置，仅必需功能 | 资源受限环境 |
| **enterprise** | 企业级配置，完整功能 | 大型企业部署 |

## 🔧 配置选项

### 基本配置

```json
{
  "service": {
    "name": "MyService",
    "displayName": "My Service Application",
    "description": "My service description"
  },
  "paths": {
    "install": "C:\\Services\\MyService",
    "logs": "C:\\Services\\MyService\\Logs",
    "data": "C:\\Services\\MyService\\Data"
  },
  "logging": {
    "level": "INFO",
    "maxSize": "100MB",
    "maxFiles": 10
  },
  "runtime": {
    "startupTimeout": 30,
    "maxMemoryUsage": "512MB"
  }
}
```

### 高级配置选项

- **安全配置**: 加密、认证、授权
- **网络配置**: SSL、负载均衡、限流
- **监控配置**: 指标、告警、健康检查
- **数据库配置**: 连接池、备份、恢复
- **性能配置**: 线程池、缓存、压缩

## 📊 监控和日志

### 日志级别
- **DEBUG**: 调试信息
- **INFO**: 一般信息  
- **WARNING**: 警告信息
- **ERROR**: 错误信息
- **CRITICAL**: 严重错误

### 健康检查
- 服务状态
- 进程监控
- 资源使用
- 网络连通性
- 磁盘空间

## 🔐 安全特性

- ✅ 最小权限原则
- ✅ 数据加密存储
- ✅ 审计日志记录
- ✅ 安全配置检查
- ✅ 网络安全保护
- ✅ 合规性支持

## 🛠️ 故障排除

### 常见问题

1. **权限不足**
   ```powershell
   # 确保以管理员身份运行
   # 检查权限
   whoami /priv
   ```

2. **服务安装失败**
   ```powershell
   # 查看详细日志
   Get-Content "C:\Services\Logs\windows_service_deployment.log"
   
   # 验证配置
   .\scripts\main_deployer.ps1 -Action validate
   ```

3. **服务启动失败**
   ```powershell
   # 检查服务状态
   .\scripts\main_deployer.ps1 -Action status
   
   # 查看服务日志
   .\scripts\service_controller.ps1 -Action logs
   ```

### 调试模式

```powershell
# 启用详细日志
.\scripts\main_deployer.ps1 -Action install -ServiceName "MyService" -LogLevel "DEBUG"

# 试运行模式
.\scripts\main_deployer.ps1 -Action install -ServiceName "MyService" -DryRun

# 仅验证配置
.\scripts\main_deployer.ps1 -ValidateOnly -ConfigFile "config.json"
```

## 📈 性能优化

### 生产环境优化
- 启用日志轮转
- 配置资源限制
- 优化线程池设置
- 启用性能监控
- 配置告警阈值

### 批量部署优化
- 并行部署限制
- 网络超时设置
- 错误重试机制
- 进度监控

## 🔄 版本历史

### v2.0 (2025-01-13)
- ✅ 完整重构，支持所有功能
- ✅ 批量部署和回滚恢复
- ✅ 企业级安全配置
- ✅ 详细的监控和日志
- ✅ 完整的文档和示例

### v1.0 (Previous)
- 基础安装和卸载功能
- 简单的配置管理

## 🤝 贡献指南

欢迎提交Issue和Pull Request！

### 开发环境设置
```powershell
# 克隆项目
git clone <repository-url>
cd windows-service-deployment

# 设置执行策略
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser

# 运行测试
.\testing\run_tests.ps1
```

### 代码规范
- 遵循PowerShell最佳实践
- 添加适当的注释和文档
- 确保向后兼容性
- 包含适当的错误处理

## 📝 许可证

本项目采用MIT许可证。详情请参阅 [LICENSE](LICENSE) 文件。

## 🆘 支持

### 获取帮助
```powershell
# 显示帮助信息
.\scripts\main_deployer.ps1 -Action help

# 查看详细文档
Get-Help .\docs\deployment_guide.md -Full
```

### 问题报告
如遇到问题，请：
1. 查看日志文件
2. 运行健康检查
3. 收集错误信息
4. 提交Issue

## 📞 联系方式

- 项目主页: [GitHub Repository](https://github.com/your-org/windows-service-deployment)
- 文档站点: [Documentation](https://docs.your-domain.com/windows-service)
- 问题反馈: [Issues](https://github.com/your-org/windows-service-deployment/issues)

---

## 🎯 核心价值

✅ **生产就绪**: 企业级功能和最佳实践  
✅ **自动化**: 减少手动操作和人为错误  
✅ **可监控**: 完整的日志和健康检查  
✅ **易维护**: 简洁的配置和清晰的结构  
✅ **可扩展**: 支持自定义扩展和集成  
✅ **安全**: 遵循安全最佳实践  

---

**开始使用**: `.\scripts\main_deployer.ps1 -Interactive`