# 依赖安装和修复指南

## 问题诊断

刚才遇到的错误是因为 `requirements_fixed.txt` 文件中缺少了以下关键依赖：

1. **pydantic>=2.4.0** - 配置验证和数据模型（被 `config.py` 使用）
2. **psutil>=5.9.0** - 系统监控和资源管理（被健康检查使用）

## 修复步骤

我已经更新了 `requirements_fixed.txt` 文件，现在请按以下步骤操作：

### 1. 重新安装依赖

```bash
cd code/outlook_calendar_sync
pip install -r ../../docs/requirements_fixed.txt
```

### 2. 验证关键依赖

```bash
cd code/outlook_calendar_sync
python -c "import pydantic; print('pydantic version:', pydantic.__version__)"
python -c "import psutil; print('psutil version:', psutil.__version__)"
python -c "import logger; print('logger module loaded successfully')"
python -c "import config; print('config module loaded successfully')"
```

### 3. 安装Windows服务

```bash
cd code/outlook_calendar_sync
python install_service.py install
```

## 如果仍有问题

如果仍然遇到导入错误，请尝试：

1. **检查Python路径**：
   ```bash
   cd code/outlook_calendar_sync
   python -c "import sys; print('\\n'.join(sys.path))"
   ```

2. **检查文件权限**：
   确保当前用户有足够的权限访问所有文件。

3. **管理员权限运行**：
   Windows服务安装需要管理员权限，请以管理员身份运行命令提示符。

## 预期结果

如果一切正常，您应该看到类似以下的输出：
- pydantic version: 2.x.x
- psutil version: 5.x.x  
- logger module loaded successfully
- config module loaded successfully
- 服务安装成功的确认信息