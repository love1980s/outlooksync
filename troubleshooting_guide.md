# Windows服务安装故障排除指南

## 当前状态检查

我已经确认所有之前的修复都已正确应用：
- ✅ python_path参数已添加到_create_windows_service方法签名
- ✅ install方法正确传递python_path参数
- ✅ HandleCommandLine错误已移除

## 如果安装命令"没有反应"的解决方法

### 步骤1: 验证当前目录
```powershell
pwd
# 应该显示: C:\outlooktoios\code\outlook_calendar_sync
```

### 步骤2: 验证Python环境
```powershell
python --version
# 应该显示Python 3.x版本

python -c "import sys; print('Python executable:', sys.executable)"
```

### 步骤3: 验证所有依赖已安装
```powershell
python -c "import pydantic; print('pydantic OK, version:', pydantic.__version__)"
python -c "import psutil; print('psutil OK, version:', psutil.__version__)"
python -c "import aiohttp; print('aiohttp OK, version:', aiohttp.__version__)"
python -c "import structlog; print('structlog OK, version:', structlog.__version__)"
python -c "import win32service; print('win32service OK')"
```

### 步骤4: 详细运行安装命令
使用详细的输出模式运行安装：
```powershell
python -v install_service.py install
```

或者：
```powershell
python -u install_service.py install
```

### 步骤5: 检查权限
确保您是以管理员身份运行PowerShell：
```powershell
# 检查当前用户是否为管理员
whoami /groups | findstr "S-1-5-32-544"
# 应该显示Administrators组
```

## 如果仍然没有输出

### 检查脚本是否可以执行
```powershell
# 测试脚本是否可以导入
python -c "import install_service; print('install_service imported successfully')"
```

### 使用Python调试模式
```powershell
python -d install_service.py install
```

### 直接调用类方法
```powershell
python -c "
import sys, os
sys.path.insert(0, '.')
from install_service import ServiceInstaller
installer = ServiceInstaller()
result = installer.install()
print('Installation result:', result)
"
```

## 预期输出

成功安装应该显示以下消息序列：
```
[INFO] Starting Windows service installation
[INFO] Checking platform: Windows
[INFO] Checking administrator privileges: Administrator
[INFO] Dependencies installed successfully
[DEBUG] Created directory: C:\ProgramData\OutlookCalendarSync
[DEBUG] Created directory: C:\ProgramData\OutlookCalendarSync\config
[DEBUG] Created directory: C:\ProgramData\OutlookCalendarSync\logs
[DEBUG] Created directory: C:\ProgramData\OutlookCalendarSync\data
[INFO] Default configuration created
[INFO] Service script created
[INFO] Windows service created successfully
[INFO] Service permissions configured
[INFO] Windows service installation completed successfully
```

## 如果问题仍然存在

请提供以下信息：
1. 完整的PowerShell窗口内容
2. Python版本信息
3. 管理员权限确认结果
4. 依赖包验证结果
