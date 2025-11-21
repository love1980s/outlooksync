# Outlook日历同步Windows服务系统

这是一个完整的Windows服务系统，专门用于Outlook日历同步功能。该系统提供了Windows服务的安装、配置、监控和管理功能，支持自动启动和故障恢复。

## 系统架构

### 核心组件

1. **主程序入口 (main.py)**
   - 提供命令行接口
   - 支持Windows服务和控制台模式
   - 统一的服务生命周期管理

2. **Windows服务包装器 (windows_service.py)**
   - Windows服务基类实现
   - 服务安装和卸载功能
   - 跨平台兼容性支持

3. **进程生命周期管理 (process_manager.py)**
   - 多进程管理
   - 故障自动恢复
   - 资源监控和健康检查

4. **信号处理和优雅关闭 (signal_handler.py)**
   - 系统信号处理
   - 优雅的服务关闭流程
   - 多阶段关闭处理

5. **健康检查端点 (health_check.py)**
   - HTTP健康检查接口
   - 多维度健康状态检查
   - 系统资源监控

6. **主服务实现 (service.py)**
   - Outlook集成功能
   - 日历同步引擎
   - 工作任务管理

7. **安装脚本 (install_service.py)**
   - 自动化服务安装
   - 配置管理
   - 服务状态管理

### 配置管理 (config.py)

- 支持从JSON文件、环境变量和命令行参数加载配置
- Pydantic模型验证配置
- 分层配置覆盖机制

### 日志系统 (logger.py)

- 结构化日志输出（JSON格式）
- 支持文件轮转
- 关联ID跟踪
- 安全信息过滤

## 功能特性

### ✅ 已实现功能

1. **Windows服务支持**
   - 完整的Windows服务生命周期管理
   - 服务安装、启动、停止、卸载
   - 自动启动和延迟启动配置
   - 故障恢复配置

2. **进程管理**
   - 多进程工作池
   - 进程健康监控
   - 自动重启机制
   - 资源使用监控

3. **信号处理**
   - 支持SIGTERM、SIGINT等系统信号
   - 优雅关闭流程
   - 多阶段资源清理
   - 超时保护机制

4. **健康检查**
   - HTTP健康检查端点
   - 系统资源监控（CPU、内存、磁盘）
   - 进程状态检查
   - 网络连接检查
   - 自定义健康检查

5. **日志系统**
   - 结构化日志输出
   - 多级别日志记录
   - 文件轮转和压缩
   - 控制台彩色输出

6. **配置管理**
   - 配置文件支持
   - 环境变量覆盖
   - 配置验证
   - 热重载支持

7. **Outlook集成**
   - Outlook COM对象访问
   - 日历事件CRUD操作
   - 批量同步处理
   - 错误处理和重试

## 安装和使用

### 系统要求

- Windows 10/11 或 Windows Server 2016+
- Python 3.8+
- pywin32 (Windows服务支持)
- 其他依赖详见requirements.txt

### 快速安装

1. **克隆代码**
```bash
git clone <repository-url>
cd outlook_calendar_sync
```

2. **安装依赖**
```bash
pip install -r requirements.txt
```

3. **安装Windows服务**
```bash
python install_service.py install
```

4. **启动服务**
```bash
net start OutlookCalendarSync
```

### 详细使用说明

#### 服务管理命令

```bash
# 安装服务
python main.py --install-service

# 卸载服务
python main.py --uninstall-service

# 控制台模式运行
python main.py --console

# 检查服务状态
python main.py --status

# 创建默认配置文件
python main.py --create-config

# 启用调试日志
python main.py --debug
```

#### 配置文件

默认配置文件位于：`%APPDATA%\\OutlookCalendarSync\\config.json`

关键配置项：

```json
{
  "service": {
    "service_name": "OutlookCalendarSync",
    "service_port": 8080,
    "health_check_port": 8081,
    "work_interval_ms": 5000,
    "max_concurrent_tasks": 4,
    "outlook_enabled": true,
    "sync_interval_minutes": 15,
    "max_memory_usage_mb": 512
  },
  "logging": {
    "level": "INFO",
    "format": "json",
    "max_file_size_mb": 100
  },
  "performance": {
    "cpu_threshold": 80,
    "memory_threshold": 80,
    "disk_space_threshold": 10
  }
}
```

#### 健康检查端点

服务启动后，可以通过以下端点进行健康检查：

- `GET /health/` - 综合健康状态
- `GET /health/live` - 存活检查
- `GET /health/ready` - 就绪检查
- `GET /health/startup` - 启动检查
- `GET /health/metrics` - 性能指标

示例：
```bash
curl http://127.0.0.1:8081/health/
```

#### 服务状态检查

```bash
# 查看服务状态
sc query OutlookCalendarSync

# 查看服务日志
eventvwr.msc  # 打开事件查看器

# 查看应用日志
type "%PROGRAMDATA%\\OutlookCalendarSync\\logs\\*.log"
```

## 开发指南

### 代码结构

```
code/outlook_calendar_sync/
├── main.py                 # 主程序入口
├── config.py              # 配置管理
├── logger.py              # 日志系统
├── signal_handler.py      # 信号处理
├── process_manager.py     # 进程管理
├── health_check.py        # 健康检查
├── windows_service.py     # Windows服务包装
├── service.py             # 主服务实现
├── install_service.py     # 安装脚本
└── README.md             # 本文档
```

### 添加新的健康检查

```python
from health_check import HealthChecker, HealthStatus, CheckType

class CustomHealthChecker(HealthChecker):
    def __init__(self):
        super().__init__("custom_check", CheckType.HEALTH)
    
    def _perform_check(self):
        # 实现检查逻辑
        return {
            "status": HealthStatus.HEALTHY,
            "message": "Custom check passed",
            "details": {"key": "value"}
        }

# 注册到健康检查管理器
health_manager.add_checker(CustomHealthChecker())
```

### 添加新的服务任务

```python
from service import OutlookCalendarSyncService

class CustomSyncService(OutlookCalendarSyncService):
    def _execute_work_cycle(self):
        # 执行自定义工作逻辑
        self._custom_task()
    
    def _custom_task(self):
        # 实现具体任务
        pass
```

### 扩展配置

```python
from config import BaseModel, Field

class CustomConfig(BaseModel):
    custom_setting: str = Field("default", env="CUSTOM_SETTING")
    
    class Config:
        env_prefix = "CUSTOM_"
```

## 故障排除

### 常见问题

1. **服务无法启动**
   - 检查Python路径配置
   - 验证依赖安装
   - 查看Windows事件日志

2. **Outlook集成失败**
   - 确保Outlook已安装并可正常启动
   - 检查COM对象权限
   - 验证服务账户权限

3. **健康检查失败**
   - 检查端口占用情况
   - 验证防火墙设置
   - 查看服务运行状态

4. **内存使用过高**
   - 调整`max_concurrent_tasks`配置
   - 检查工作循环频率
   - 监控资源使用情况

### 日志分析

日志文件位置：`%PROGRAMDATA%\\OutlookCalendarSync\\logs\\`

关键日志级别：
- `ERROR`: 严重错误，需要立即处理
- `WARNING`: 警告信息，可能影响服务性能
- `INFO`: 一般信息，记录重要操作
- `DEBUG`: 调试信息，用于问题排查

### 性能调优

1. **调整工作间隔**
   ```json
   {
     "service": {
       "work_interval_ms": 10000  // 增加工作间隔
     }
   }
   ```

2. **限制并发任务**
   ```json
   {
     "service": {
       "max_concurrent_tasks": 2  // 减少并发任务数
     }
   }
   ```

3. **内存限制**
   ```json
   {
     "service": {
       "max_memory_usage_mb": 256  // 降低内存限制
     }
   }
   ```

## 安全考虑

1. **服务账户权限**
   - 使用最小权限原则
   - 限制文件系统访问权限
   - 避免使用管理员权限

2. **网络安全**
   - 健康检查端点仅监听localhost
   - 防火墙配置限制外部访问
   - 敏感信息不在日志中记录

3. **数据保护**
   - Outlook数据访问权限控制
   - 配置文件加密存储
   - 日志敏感信息过滤

## 监控和告警

### 内置监控

- 系统资源使用率
- 服务运行状态
- 进程健康状态
- 同步任务执行情况

### 扩展监控

可以通过健康检查端点集成外部监控系统：

```bash
# Prometheus集成示例
curl -s http://127.0.0.1:8081/health/metrics | \
  jq '.summary.healthy_count'
```

## 许可证

本项目遵循相关开源许可证。详见LICENSE文件。

## 贡献指南

欢迎提交Issue和Pull Request来改进这个项目。

### 开发环境设置

1. 克隆仓库
2. 安装开发依赖：`pip install -r requirements-dev.txt`
3. 运行测试：`python -m pytest`
4. 代码格式化：`black *.py`

### 提交规范

- 使用语义化的提交信息
- 添加必要的测试用例
- 更新相关文档
- 确保通过所有CI检查

---

## 支持

如有问题或建议，请：

1. 查看本文档的故障排除部分
2. 搜索现有的Issue
3. 创建新的Issue并提供详细信息
4. 联系项目维护者

感谢使用Outlook日历同步Windows服务系统！