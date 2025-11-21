# 依赖安装说明

## requirements.txt 文件位置

**requirements.txt** 文件已放置在项目根目录下，路径为：
```
/requirements.txt
```

## 依赖安装方法

### 1. 进入项目根目录
```bash
cd /path/to/your/project
```

### 2. 安装所有依赖
```bash
pip install -r requirements.txt
```

## 依赖清单内容

requirements.txt 文件包含以下主要依赖分类：

### Outlook连接器依赖
- pywin32>=305 (Windows COM集成)
- python-dateutil>=2.8.2 (日期处理)
- icalendar>=5.0.11 (iCalendar格式支持)
- pytz>=2023.3 (时区处理)
- requests>=2.31.0 (HTTP请求)
- apscheduler>=3.10.4 (任务调度)

### Windows服务组件依赖
- psutil>=5.9.0 (系统监控)
- pydantic>=2.4.0 (配置验证)
- aiohttp>=3.8.0 (异步HTTP)
- fastapi>=0.104.0 (Web框架)
- uvicorn>=0.24.0 (ASGI服务器)

### 配置管理和日志系统依赖
- PyYAML>=6.0 (YAML配置)
- cryptography>=41.0.0 (加密)
- colorama>=0.4.6 (终端颜色)
- python-json-logger>=2.0.0 (JSON日志)

### CalDAV服务器依赖
- radicale>=3.1.8 (CalDAV服务器)
- python-caldav>=0.11.1 (CalDAV客户端)

### 数据库依赖
- sqlalchemy>=2.0.0 (ORM框架)
- alembic>=1.12.0 (数据库迁移)

### 开发依赖
- pytest>=7.4.0 (测试框架)
- pytest-cov>=4.1.0 (测试覆盖率)
- black>=23.7.0 (代码格式化)
- flake8>=6.0.0 (代码检查)
- mypy>=1.5.0 (类型检查)

## 安装注意事项

1. **虚拟环境建议**: 建议使用Python虚拟环境隔离依赖
   ```bash
   python -m venv venv
   venv\Scripts\activate  # Windows
   # 或
   source venv/bin/activate  # Linux/Mac
   ```

2. **权限要求**: 安装pywin32可能需要管理员权限(Windows)

3. **版本冲突**: 如遇到版本冲突，可使用 `--user` 参数：
   ```bash
   pip install -r requirements.txt --user
   ```

4. **网络问题**: 如无法下载依赖，可配置国内镜像：
   ```bash
   pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple/
   ```