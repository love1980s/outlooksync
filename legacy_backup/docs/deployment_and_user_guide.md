# Outlook日历同步 Windows 服务:部署与使用完整指南 (路径修正版)

## 前言与读者定位

本指南面向最终用户、部署工程师、IT 运维人员(DevOps)与技术支持团队,目标是在 Windows 环境中以 Windows 服务方式可靠部署、配置并运维"Outlook 日历同步"系统。内容覆盖从系统要求、安装部署、5 分钟快速开始,到配置详解、日常运维、故障排除、性能优化与安全最佳实践,并附上常用命令与端点速查。阅读本指南前,建议读者具备基本的 Windows 操作与 PowerShell/命令行知识,以及 Outlook 使用经验。

⚠️ **重要路径说明**：本指南已修正所有文件路径。请确保按照本指南执行命令，所有Python脚本位于 `code/outlook_calendar_sync/` 目录中。

系统概述:本项目提供以 Windows 服务运行的"Outlook 日历同步"解决方案,包含服务生命周期管理、进程与任务池控制、健康检查(存活/就绪/启动/指标)、结构化日志、配置分层加载与验证,以及 Outlook(通过 COM)的集成。服务支持控制台调试模式与服务模式统一入口,便于快速定位问题与稳定运行。

为避免歧义,本文约定使用以下术语:
- Windows 服务(Windows Service):Windows 操作系统下的后台服务。
- 控制台模式(Console Mode):在命令行直接运行主程序,便于调试。
- 健康检查(Health Check):HTTP 端点报告服务运行健康状态。
- 就绪/存活/启动检查(Liveness/Readiness/Startup):常见的容器化/服务化健康探测语义,用于判断服务是否运行正常、是否可对外服务、是否完成启动。

信息边界与已知缺口说明:
- 项目提供 requirements.txt 依赖清单,位于 `code/outlook_calendar_sync/` 目录中,包含所需依赖及其版本建议。
- 未提供仓库 <repository-url>,本文不提供直接 git clone 的地址。
- 未提供项目 LICENSE 文件链接与具体许可证类型。
- 未提供生产环境基线硬件资源规格(CPU/内存/磁盘)及企业级监控接入细节。
- 未给出组织层面的安全合规基线(加密算法、证书、审计策略等)。
- 未包含 macOS/Linux 部署参考,本文聚焦 Windows。
- Windows 服务账户与 Outlook 账户绑定策略以"最小权限"为原则,具体绑定与权限细化需结合组织安全策略执行。

在上述前提下,本文以当前项目资料为依据,提供可操作的部署与运维指南。

---

## 系统安装指南(Windows)

### 运行环境与系统要求

系统支持与版本建议:
- 客户端/桌面操作系统:Windows 10 或 Windows 11。
- 服务器操作系统:Windows Server 2016 及以上版本。
- Python 版本:Python 3.8 及以上。
- 关键依赖:pywin32(用于 Windows 服务支持)。

Outlook 集成要求:
- 需安装并可正常启动 Microsoft Outlook,以确保 COM 集成可用。
- 服务账户必须有足够的权限访问 Outlook 的配置文件与 COM 接口。

目录与权限说明:
- 核心文件位置:所有 Python 脚本位于 `code/outlook_calendar_sync/` 目录
- 默认配置目录:项目目录下的 `code/outlook_calendar_sync/config.yaml` 或 `code/outlook_calendar_sync/config.ini`
- 默认日志目录:项目目录下的 `code/outlook_calendar_sync/logs/`
- 防火墙与端口:健康检查端点默认监听 localhost,服务端口与健康检查端口需避免外部暴露。

### Python 环境与依赖安装

1) 检查与安装 Python 3.8+  
请在可联网的环境下安装或更新 Python,并确保安装时勾选"Add Python to PATH"。安装完成后,打开命令行执行:
```
python --version
```
若输出显示为 Python 3.8 或更高版本,则满足要求。

2) 进入项目核心目录  
```
cd code/outlook_calendar_sync
```

3) 安装项目依赖  
在 `code/outlook_calendar_sync` 目录中执行:
```
pip install -r requirements.txt
```
说明:requirements.txt 文件包含完整的依赖清单及版本建议。如安装过程中出现版本冲突,可使用虚拟环境隔离或遵循组织内部"依赖版本基线"策略。

如果遇到编码问题,可使用修正版本:
```
pip install -r ../../docs/requirements_fixed.txt
```

4) 安装 pywin32  
requirements.txt 已包含 pywin32 依赖;如安装失败,可单独执行:
```
pip install pywin32
```
pywin32 提供 Windows 服务与 COM 集成所需的系统接口绑定。

### 服务部署(安装、启动、停止、卸载)

⚠️ **重要**:以下所有命令都应在 `code/outlook_calendar_sync` 目录中执行！

统一入口 main.py 支持服务安装、卸载、控制台调试与状态查询。使用 install_service.py 可实现自动化安装。

**首先导航到正确的目录**:
```
cd code/outlook_calendar_sync
```

常用服务管理命令(建议以管理员权限运行命令提示符或 PowerShell):
- 安装服务  
```
python main.py --install-service
```
或使用安装脚本:
```
python install_service.py install
```

- 卸载服务  
```
python main.py --uninstall-service
```

- 启动/停止/查询服务  
```
net start OutlookCalendarSync
net stop OutlookCalendarSync
sc query OutlookCalendarSync
```

- 控制台运行(用于联机调试)  
```
python main.py --console
```

- 检查服务状态  
```
python main.py --status
```

- 创建默认配置文件  
```
python main.py --create-config
```

- 启用调试日志  
```
python main.py --debug
```

上述命令成功后,服务即以"OutlookCalendarSync"名称注册到系统,支持通过 Windows 服务管理器进行基本生命周期操作。

### 验证部署与健康检查

部署完成后,建议依次验证以下项:

1) 服务状态  
在命令行执行:
```
sc query OutlookCalendarSync
```
期望结果为"RUNNING"状态(若已启动)。

2) 应用日志  
日志目录位于:
```
code/outlook_calendar_sync/logs/
```

3) 健康检查端点  
服务启动后,可访问以下端点进行健康检查:
```
http://127.0.0.1:8081/health
```

---

## 5分钟快速开始

### 步骤1:准备环境
```bash
# 确保 Python 安装
python --version

# 进入项目核心目录
cd code/outlook_calendar_sync
```

### 步骤2:安装依赖
```bash
pip install -r requirements.txt
```

### 步骤3:安装 Windows 服务
```bash
python install_service.py install
```

### 步骤4:启动服务
```bash
net start OutlookCalendarSync
```

### 步骤5:验证安装
```bash
# 检查服务状态
python main.py --status

# 查看健康检查
curl http://127.0.0.1:8081/health
```

---

## 配置文件详解

### 配置文件位置
- 主配置文件: `code/outlook_calendar_sync/config.yaml`
- 备用配置文件: `code/outlook_calendar_sync/config.ini`

### 生成配置文件
在 `code/outlook_calendar_sync` 目录中执行:
```bash
python main.py --create-config
```

### 配置内容说明
配置文件包含以下关键配置项:
- Outlook 连接设置(邮箱地址、PST文件路径)
- CalDAV 服务器配置(端口、认证)
- 同步频率和参数
- 日志级别和路径
- 健康检查端口设置

---

## 日常运维与监控

### 服务状态检查
```bash
# 检查 Windows 服务状态
sc query OutlookCalendarSync

# 使用 Python 脚本检查
cd code/outlook_calendar_sync
python main.py --status
```

### 日志监控
```bash
# 查看实时日志
cd code/outlook_calendar_sync
tail -f logs/outlook_sync.log

# 查看错误日志
tail -f logs/error.log
```

### 重启服务
```bash
# 重启服务
net stop OutlookCalendarSync
net start OutlookCalendarSync

# 或使用 Python 脚本
cd code/outlook_calendar_sync
python main.py --restart
```

---

## 故障排除与快速修复

### 常见错误排查

1) 服务安装失败
- 检查 Python 是否在 PATH 环境变量中
- 确认 pywin32 安装成功
- 以管理员权限运行命令提示符

2) 服务启动失败
- 检查 Outlook 是否已安装并可正常启动
- 查看服务日志: `code/outlook_calendar_sync/logs/`
- 尝试控制台模式运行查看详细错误:
```
cd code/outlook_calendar_sync
python main.py --console
```

3) 健康检查失败
- 检查端口占用: `netstat -ano | findstr :8081`
- 检查防火墙设置
- 确认服务是否正常运行

4) 同步功能异常
- 检查 Outlook COM 连接权限
- 查看同步相关日志
- 验证配置文件设置

### 常见快速故障排查

- 若服务安装后无法启动,先检查 Python 是否在 PATH、服务依赖是否完整;随后在控制台模式运行以查看详细错误:
```
cd code/outlook_calendar_sync
python main.py --console
```

- 如健康检查失败,检查端口占用、防火墙策略与进程状态:
```
netstat -ano | findstr :8081
sc query OutlookCalendarSync
```

- 若 COM 连接失败,检查 Outlook 是否已启动并关闭了所有安全弹窗

---

## 完整命令速查

### 目录导航
```bash
# 进入工作目录（必须先执行）
cd code/outlook_calendar_sync
```

### 安装与卸载
```bash
# 安装服务
python main.py --install-service
python install_service.py install

# 卸载服务
python main.py --uninstall-service
```

### 服务控制
```bash
# 启动/停止/重启服务
net start OutlookCalendarSync
net stop OutlookCalendarSync
net restart OutlookCalendarSync

# 查询服务状态
sc query OutlookCalendarSync
python main.py --status
```

### 调试与配置
```bash
# 控制台调试(用于联机排查)
python main.py --console

# 配置管理
python main.py --create-config
python main.py --debug
```

### 健康检查端点
```
http://127.0.0.1:8081/health      # 基本健康状态
http://127.0.0.1:8081/ready       # 就绪检查
http://127.0.0.1:8081/metrics     # 性能指标
```

---

## 重要提示

1. **目录导航**:所有 Python 命令都必须在 `code/outlook_calendar_sync` 目录中执行
2. **权限要求**:安装和启动 Windows 服务需要管理员权限
3. **Outlook 要求**:服务启动前需要确保 Outlook 已安装并可正常运行
4. **配置文件**:根据需要进行配置调整,主要配置文件在 `code/outlook_calendar_sync/config.yaml`
5. **日志监控**:定期检查日志文件以确保系统正常运行

---

## 文件结构说明

```
项目根目录/
├── code/outlook_calendar_sync/     # 核心程序目录 ⭐
│   ├── main.py                    # 主程序入口
│   ├── install_service.py         # 安装脚本
│   ├── outlook_connector.py       # Outlook 连接器
│   ├── config_manager.py          # 配置管理
│   ├── logger.py                  # 日志系统
│   ├── health_check.py            # 健康检查
│   ├── requirements.txt           # 依赖清单
│   ├── config.yaml               # 主配置文件
│   └── logs/                     # 日志目录
├── docs/                         # 文档目录
│   ├── requirements_fixed.txt    # 修正的依赖清单
│   └── deployment_and_user_guide.md # 本指南
└── 其他目录...
```

⚠️ **特别提醒**:请严格按照本指南中的路径执行命令,所有核心操作都在 `code/outlook_calendar_sync/` 目录中完成。