# 群晖NAS WebDAV中转服务 Docker镜像
FROM python:3.11-slim

# 设置工作目录
WORKDIR /app

# 设置环境变量
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# 安装系统依赖
RUN apt-get update && apt-get install -y \
    build-essential \
    libffi-dev \
    libssl-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

# 复制依赖文件
COPY requirements.txt .

# 安装Python依赖
RUN pip install --upgrade pip setuptools wheel
RUN pip install -r requirements.txt

# 创建应用用户
RUN groupadd -r webdav && useradd -r -g webdav webdav

# 创建必要的目录
RUN mkdir -p /app/logs /app/cache /app/config /app/data \
    && chown -R webdav:webdav /app

# 复制应用源码
COPY src/ ./src/
COPY config/ ./config/

# 设置权限
RUN chown -R webdav:webdav /app/src /app/config

# 暴露端口
EXPOSE 8000 8001

# 健康检查
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# 切换到应用用户
USER webdav

# 启动命令
CMD ["python", "src/webdav_proxy.py"]