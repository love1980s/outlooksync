# 依赖安装问题解决方案

## 当前问题
`install_service.py` 在安装依赖时尝试安装 `aiohttp` 包，但网络连接失败。

## 解决方案

### 方案1：使用国内镜像源（推荐）

在安装依赖之前，设置pip镜像源：

```powershell
# 设置清华大学镜像源
pip config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple
pip config set global.trusted-host pypi.tuna.tsinghua.edu.cn

# 然后重新安装依赖
cd C:\outlooktoios\code\outlook_calendar_sync
pip install -r ../../docs/requirements_fixed.txt

# 重新安装服务
python install_service.py install
```

### 方案2：使用阿里云镜像源

```powershell
# 设置阿里云镜像源
pip config set global.index-url https://mirrors.aliyun.com/pypi/simple
pip config set global.trusted-host mirrors.aliyun.com

# 然后重新安装依赖和服务
cd C:\outlooktoios\code\outlook_calendar_sync
pip install -r ../../docs/requirements_fixed.txt
python install_service.py install
```

### 方案3：跳过在线依赖安装

如果网络持续有问题，可以修改安装脚本跳过在线依赖安装：

```powershell
cd C:\outlooktoios\code\outlook_calendar_sync

# 直接运行安装，跳过依赖安装
python install_service.py install --no-deps
```

### 方案4：离线安装aiohttp

如果网络有问题，可以手动下载和安装：

```powershell
# 下载aiohttp wheel文件
pip download aiohttp -d ./packages/

# 从本地安装
pip install ./packages/aiohttp*.whl
```

## 推荐操作步骤

1. **首先尝试方案1**（清华镜像源）
2. 如果失败，尝试方案2（阿里云镜像源）  
3. 如果仍然失败，请告诉我具体的错误信息

请按顺序尝试这些方案，然后告诉我结果。