#!/usr/bin/env python3
"""
配置管理模块
提供配置加载、验证和管理功能
"""

import os
import yaml
from pathlib import Path
from typing import Optional, Dict, Any, List
from datetime import timedelta
from pydantic import BaseSettings, Field, validator
from functools import lru_cache

__version__ = "1.0.0"


class DatabaseConfig(BaseSettings):
    """数据库配置"""
    url: str = Field("sqlite:///./webdav.db", description="数据库连接URL")
    pool_size: int = Field(10, description="连接池大小")
    max_overflow: int = Field(20, description="最大溢出连接")
    pool_timeout: int = Field(30, description="连接池超时")
    pool_recycle: int = Field(3600, description="连接回收时间")


class CacheConfig(BaseSettings):
    """缓存配置"""
    # L1 内存缓存
    l1_enabled: bool = Field(True, description="启用L1缓存")
    l1_max_size: int = Field(1000, description="L1缓存最大条目数")
    l1_ttl: int = Field(300, description="L1缓存TTL（秒）")
    
    # L2 Redis缓存
    l2_enabled: bool = Field(True, description="启用L2缓存")
    l2_host: str = Field("localhost", description="Redis主机")
    l2_port: int = Field(6379, description="Redis端口")
    l2_db: int = Field(0, description="Redis数据库编号")
    l2_password: Optional[str] = Field(None, description="Redis密码")
    l2_ttl: int = Field(3600, description="L2缓存TTL（秒）")
    l2_max_connections: int = Field(50, description="Redis最大连接数")
    
    # L3 磁盘缓存
    l3_enabled: bool = Field(True, description="启用L3缓存")
    l3_path: str = Field("./cache", description="磁盘缓存路径")
    l3_max_size: int = Field(Field(1073741824, description="磁盘缓存最大大小（字节）"))
    l3_ttl: int = Field(86400, description="L3缓存TTL（秒）")


class AuthConfig(BaseSettings):
    """认证配置"""
    # Basic Auth
    basic_auth_enabled: bool = Field(True, description="启用Basic认证")
    session_timeout: int = Field(3600, description="会话超时（秒）")
    
    # JWT配置
    jwt_enabled: bool = Field(True, description="启用JWT认证")
    jwt_secret_key: str = Field(..., description="JWT密钥", env="JWT_SECRET_KEY")
    jwt_algorithm: str = Field("HS256", description="JWT算法")
    jwt_access_token_expire_minutes: int = Field(30, description="JWT访问令牌过期时间")
    jwt_refresh_token_expire_days: int = Field(7, description="JWT刷新令牌过期时间")
    
    # API Key认证
    api_key_enabled: bool = Field(True, description="启用API Key认证")
    
    # 双因素认证
    two_factor_enabled: bool = Field(False, description="启用双因素认证")
    
    # 密码策略
    min_password_length: int = Field(8, description="最小密码长度")
    require_uppercase: bool = Field(True, description="需要大写字母")
    require_lowercase: bool = Field(True, description="需要小写字母")
    require_numbers: bool = Field(True, description="需要数字")
    require_special_chars: bool = Field(True, description="需要特殊字符")
    
    # 账户锁定
    max_login_attempts: int = Field(5, description="最大登录尝试次数")
    lockout_duration: int = Field(1800, description="账户锁定时间（秒）")


class LoadBalancerConfig(BaseSettings):
    """负载均衡配置"""
    strategy: str = Field("round_robin", description="负载均衡策略")
    health_check_interval: int = Field(30, description="健康检查间隔（秒）")
    health_check_timeout: int = Field(5, description="健康检查超时（秒）")
    max_retries: int = Field(3, description="最大重试次数")
    retry_timeout: int = Field(10, description="重试超时（秒）")


class MonitoringConfig(BaseSettings):
    """监控配置"""
    # Prometheus
    prometheus_enabled: bool = Field(True, description="启用Prometheus指标")
    prometheus_port: int = Field(8001, description="Prometheus指标端口")
    
    # 日志
    log_level: str = Field("INFO", description="日志级别")
    log_file: Optional[str] = Field(None, description="日志文件路径")
    log_max_size: int = Field(10485760, description="日志文件最大大小（字节）")
    log_backup_count: int = Field(5, description="日志备份文件数量")
    structured_logging: bool = Field(True, description="结构化日志")
    
    # 性能监控
    performance_monitoring: bool = Field(True, description="性能监控")
    metrics_interval: int = Field(60, description="指标收集间隔（秒）")
    
    # 告警
    alert_enabled: bool = Field(False, description="启用告警")
    alert_email: Optional[str] = Field(None, description="告警邮箱")
    alert_webhook: Optional[str] = Field(None, description="告警Webhook URL")


class SecurityConfig(BaseSettings):
    """安全配置"""
    # SSL/TLS
    ssl_enabled: bool = Field(False, description="启用SSL")
    ssl_cert_path: Optional[str] = Field(None, description="SSL证书路径")
    ssl_key_path: Optional[str] = Field(None, description="SSL私钥路径")
    ssl_ca_path: Optional[str] = Field(None, description="CA证书路径")
    
    # CORS
    cors_enabled: bool = Field(False, description="启用CORS")
    cors_origins: List[str] = Field(["*"], description="CORS允许的源")
    
    # 速率限制
    rate_limit_enabled: bool = Field(True, description="启用速率限制")
    rate_limit_requests: int = Field(100, description="速率限制请求数")
    rate_limit_window: int = Field(60, description="速率限制时间窗口（秒）")
    
    # IP白名单/黑名单
    ip_whitelist: List[str] = Field([], description="IP白名单")
    ip_blacklist: List[str] = Field([], description="IP黑名单")


class WebDAVBackendConfig(BaseSettings):
    """WebDAV后端配置"""
    name: str = Field(..., description="后端名称")
    url: str = Field(..., description="后端URL")
    username: Optional[str] = Field(None, description="后端用户名")
    password: Optional[str] = Field(None, description="后端密码", env="BACKEND_PASSWORD")
    weight: int = Field(1, description="权重")
    max_connections: int = Field(50, description="最大连接数")
    timeout: int = Field(30, description="超时时间（秒）")
    health_check_url: str = Field("/", description="健康检查URL")
    backup: bool = Field(False, description="是否为备份服务器")


class Settings(BaseSettings):
    """主配置类"""
    
    # 基础配置
    version: str = Field(__version__, description="版本号")
    host: str = Field("0.0.0.0", description="绑定主机")
    port: int = Field(8000, description="绑定端口")
    debug: bool = Field(False, description="调试模式")
    workers: int = Field(1, description="工作进程数")
    
    # WebDAV配置
    max_request_size: int = Field(100, description="最大请求大小（MB）")
    request_timeout: int = Field(30, description="请求超时（秒）")
    socket_read_timeout: int = Field(60, description="Socket读取超时（秒）")
    
    # 连接池配置
    connection_pool_size: int = Field(100, description="连接池大小")
    connection_pool_per_host: int = Field(10, description="每主机连接池大小")
    
    # WebDAV特定配置
    use_backend_auth: bool = Field(False, description="使用后端认证")
    temp_dir: str = Field("/tmp/webdav", description="临时目录")
    static_path: str = Field("./static", description="静态文件路径")
    
    # 子配置
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    cache: CacheConfig = Field(default_factory=CacheConfig)
    auth: AuthConfig = Field(default_factory=AuthConfig)
    load_balancer: LoadBalancerConfig = Field(default_factory=LoadBalancerConfig)
    monitoring: MonitoringConfig = Field(default_factory=MonitoringConfig)
    security: SecurityConfig = Field(default_factory=SecurityConfig)
    
    # 后端服务器列表
    backends: List[WebDAVBackendConfig] = Field([], description="后端服务器列表")
    
    # 扩展配置
    custom_config: Dict[str, Any] = Field(default_factory=dict, description="自定义配置")
    
    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = False
    
    @validator("log_level")
    def validate_log_level(cls, v):
        valid_levels = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
        if v.upper() not in valid_levels:
            raise ValueError(f"无效的日志级别: {v}")
        return v.upper()
    
    @validator("strategy")
    def validate_load_balancer_strategy(cls, v):
        valid_strategies = ["round_robin", "least_connections", "weighted_round_robin", "ip_hash"]
        if v not in valid_strategies:
            raise ValueError(f"无效的负载均衡策略: {v}")
        return v
    
    @validator("port")
    def validate_port(cls, v):
        if not (1 <= v <= 65535):
            raise ValueError("端口号必须在1-65535之间")
        return v
    
    def get_backend_config(self, name: str) -> Optional[WebDAVBackendConfig]:
        """获取后端配置"""
        for backend in self.backends:
            if backend.name == name:
                return backend
        return None
    
    def get_healthy_backends(self) -> List[WebDAVBackendConfig]:
        """获取健康的后端服务器"""
        # 这里应该实现健康检查逻辑
        return [backend for backend in self.backends if not backend.backup]
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return self.dict()
    
    def save_to_file(self, file_path: str):
        """保存配置到文件"""
        with open(file_path, 'w', encoding='utf-8') as f:
            yaml.dump(self.dict(), f, default_flow_style=False, allow_unicode=True)


@lru_cache()
def get_settings() -> Settings:
    """获取缓存的配置实例"""
    return Settings()


async def load_config(config_path: Optional[str] = None) -> Settings:
    """加载配置"""
    if config_path and os.path.exists(config_path):
        # 从文件加载
        with open(config_path, 'r', encoding='utf-8') as f:
            config_data = yaml.safe_load(f)
        return Settings(**config_data)
    else:
        # 使用环境变量和默认值
        return get_settings()


def load_config_from_env() -> Dict[str, Any]:
    """从环境变量加载配置"""
    config = {}
    
    # 基础配置
    if os.getenv("WEBDAV_HOST"):
        config["host"] = os.getenv("WEBDAV_HOST")
    if os.getenv("WEBDAV_PORT"):
        config["port"] = int(os.getenv("WEBDAV_PORT"))
    if os.getenv("WEBDAV_DEBUG"):
        config["debug"] = os.getenv("WEBDAV_DEBUG").lower() == "true"
    
    # 数据库配置
    if os.getenv("DATABASE_URL"):
        config["database"] = {"url": os.getenv("DATABASE_URL")}
    
    # 缓存配置
    if os.getenv("REDIS_URL"):
        config["cache"] = {
            "l2_host": os.getenv("REDIS_HOST", "localhost"),
            "l2_port": int(os.getenv("REDIS_PORT", "6379")),
            "l2_password": os.getenv("REDIS_PASSWORD")
        }
    
    # 认证配置
    if os.getenv("JWT_SECRET_KEY"):
        config["auth"] = {"jwt_secret_key": os.getenv("JWT_SECRET_KEY")}
    
    return config


def create_default_config(file_path: str = "config.yaml"):
    """创建默认配置文件"""
    settings = Settings()
    settings.save_to_file(file_path)
    print(f"默认配置文件已创建: {file_path}")


# 示例配置模板
DEFAULT_CONFIG_TEMPLATE = """
# WebDAV Proxy 配置文件
# 详细配置说明请参考官方文档

# 基础配置
version: "{version}"
host: "0.0.0.0"
port: 8000
debug: false

# WebDAV配置
max_request_size: 100
request_timeout: 30
use_backend_auth: false

# 连接池配置
connection_pool_size: 100
connection_pool_per_host: 10

# 数据库配置
database:
  url: "sqlite:///./webdav.db"
  pool_size: 10
  max_overflow: 20

# 缓存配置
cache:
  l1_enabled: true
  l1_max_size: 1000
  l1_ttl: 300
  
  l2_enabled: true
  l2_host: "localhost"
  l2_port: 6379
  l2_ttl: 3600
  
  l3_enabled: true
  l3_path: "./cache"
  l3_max_size: 1073741824
  l3_ttl: 86400

# 认证配置
auth:
  basic_auth_enabled: true
  jwt_enabled: true
  session_timeout: 3600
  max_login_attempts: 5

# 负载均衡配置
load_balancer:
  strategy: "round_robin"
  health_check_interval: 30
  max_retries: 3

# 监控配置
monitoring:
  prometheus_enabled: true
  log_level: "INFO"
  structured_logging: true

# 安全配置
security:
  cors_enabled: false
  rate_limit_enabled: true
  rate_limit_requests: 100
  rate_limit_window: 60

# 后端服务器配置
backends:
  - name: "synology_nas"
    url: "http://192.168.1.100:5006"
    username: "admin"
    weight: 1
    max_connections: 50
    timeout: 30
    health_check_url: "/"
  
  - name: "synology_backup"
    url: "http://192.168.1.101:5006"
    username: "admin"
    weight: 1
    backup: true
    max_connections: 50
    timeout: 30
    health_check_url: "/"
""".format(version=__version__)


def save_default_config_template(file_path: str = "config.yaml"):
    """保存默认配置模板"""
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(DEFAULT_CONFIG_TEMPLATE)
    print(f"默认配置模板已保存到: {file_path}")


if __name__ == "__main__":
    # 创建默认配置文件
    save_default_config_template("config.yaml")
