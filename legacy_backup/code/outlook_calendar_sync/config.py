"""
配置管理模块
支持从JSON文件、环境变量和命令行参数加载配置
"""
import os
import json
import platform
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field, validator


class ServiceConfig(BaseModel):
    """服务配置"""
    service_name: str = Field("OutlookCalendarSync", env="SERVICE_NAME")
    display_name: str = Field("Outlook Calendar Sync Service", env="DISPLAY_NAME")
    description: str = Field("Windows service for Outlook calendar synchronization", env="DESCRIPTION")
    
    # 端口配置
    service_port: int = Field(8080, ge=1024, le=65535, env="SERVICE_PORT")
    health_check_port: int = Field(8081, ge=1024, le=65535, env="HEALTH_CHECK_PORT")
    
    # 工作配置
    work_interval_ms: int = Field(5000, ge=100, le=3600000, env="WORK_INTERVAL_MS")
    max_work_threads: int = Field(4, ge=1, le=32, env="MAX_WORK_THREADS")
    max_files_per_cycle: int = Field(5, ge=1, le=100, env="MAX_FILES_PER_CYCLE")
    
    # 路径配置
    log_path: str = Field("", env="LOG_PATH")
    input_path: str = Field("", env="INPUT_PATH")
    output_path: str = Field("", env="OUTPUT_PATH")
    
    # 功能开关
    file_processing_enabled: bool = Field(False, env="FILE_PROCESSING_ENABLED")
    data_sync_enabled: bool = Field(False, env="DATA_SYNC_ENABLED")
    sync_endpoint: str = Field("", env="SYNC_ENDPOINT")
    sync_interval_minutes: int = Field(15, ge=1, le=1440, env="SYNC_INTERVAL_MINUTES")
    
    # 调试和监控
    enable_debug_logging: bool = Field(False, env="ENABLE_DEBUG_LOGGING")
    enable_event_log: bool = Field(True, env="ENABLE_EVENT_LOG")
    enable_health_endpoints: bool = Field(True, env="ENABLE_HEALTH_ENDPOINTS")
    enable_performance_counters: bool = Field(True, env="ENABLE_PERFORMANCE_COUNTERS")
    
    # 安全配置
    enable_firewall_rules: bool = Field(False, env="ENABLE_FIREWALL_RULES")
    validate_dependencies: bool = Field(True, env="VALIDATE_DEPENDENCIES")
    require_admin_rights: bool = Field(False, env="REQUIRE_ADMIN_RIGHTS")
    
    # 资源限制
    max_log_size_mb: int = Field(100, ge=1, le=1000, env="MAX_LOG_SIZE_MB")
    log_retention_days: int = Field(30, ge=1, le=365, env="LOG_RETENTION_DAYS")
    min_disk_space_percentage: int = Field(10, ge=1, le=50, env="MIN_DISK_SPACE_PERCENTAGE")
    max_memory_usage_mb: int = Field(512, ge=64, le=4096, env="MAX_MEMORY_USAGE_MB")
    
    # 高级配置
    startup_timeout: int = Field(60, ge=10, le=300, env="STARTUP_TIMEOUT")
    shutdown_timeout: int = Field(30, ge=5, le=120, env="SHUTDOWN_TIMEOUT")
    max_concurrent_tasks: int = Field(4, ge=1, le=16, env="MAX_CONCURRENT_TASKS")
    queue_size_limit: int = Field(1000, ge=100, le=10000, env="QUEUE_SIZE_LIMIT")
    
    # Outlook集成配置
    outlook_enabled: bool = Field(True, env="OUTLOOK_ENABLED")
    outlook_profile: str = Field("Outlook", env="OUTLOOK_PROFILE")
    calendar_folder: str = Field("Calendar", env="CALENDAR_FOLDER")
    
    # 日历同步配置
    sync_direction: str = Field("both", env="SYNC_DIRECTION")  # inbound, outbound, both
    conflict_resolution: str = Field("newest", env="CONFLICT_RESOLUTION")  # newest, source, manual
    batch_size: int = Field(100, ge=1, le=1000, env="BATCH_SIZE")
    
    # Webhook配置
    webhook_enabled: bool = Field(False, env="WEBHOOK_ENABLED")
    webhook_secret: str = Field("", env="WEBHOOK_SECRET")
    webhook_validation: bool = Field(True, env="WEBHOOK_VALIDATION")
    
    @validator('log_path')
    def set_default_log_path(cls, v):
        if not v:
            if platform.system() == "Windows":
                return os.path.join(os.environ.get('PROGRAMDATA', 'C:\\ProgramData'), 'OutlookCalendarSync', 'Logs')
            else:
                return "/var/log/outlook-calendar-sync"
        return v
    
    @validator('input_path')
    def set_default_input_path(cls, v):
        if not v:
            if platform.system() == "Windows":
                return os.path.join(os.environ.get('PROGRAMDATA', 'C:\\ProgramData'), 'OutlookCalendarSync', 'Input')
            else:
                return "/var/lib/outlook-calendar-sync/input"
        return v
    
    @validator('output_path')
    def set_default_output_path(cls, v):
        if not v:
            if platform.system() == "Windows":
                return os.path.join(os.environ.get('PROGRAMDATA', 'C:\\ProgramData'), 'OutlookCalendarSync', 'Output')
            else:
                return "/var/lib/outlook-calendar-sync/output"
        return v
    
    @validator('sync_direction')
    def validate_sync_direction(cls, v):
        valid_directions = ['inbound', 'outbound', 'both']
        if v not in valid_directions:
            raise ValueError(f'sync_direction must be one of {valid_directions}')
        return v
    
    @validator('conflict_resolution')
    def validate_conflict_resolution(cls, v):
        valid_resolutions = ['newest', 'source', 'manual']
        if v not in valid_resolutions:
            raise ValueError(f'conflict_resolution must be one of {valid_resolutions}')
        return v
    
    class Config:
        env_prefix = ""
        case_sensitive = False


class DatabaseConfig(BaseModel):
    """数据库配置"""
    enabled: bool = Field(False, env="DATABASE_ENABLED")
    connection_string: str = Field("", env="DATABASE_CONNECTION_STRING")
    timeout: int = Field(30, ge=5, le=300, env="DATABASE_TIMEOUT")
    pool_size: int = Field(10, ge=1, le=100, env="DATABASE_POOL_SIZE")
    max_overflow: int = Field(20, ge=0, le=100, env="DATABASE_MAX_OVERFLOW")


class ExternalServiceConfig(BaseModel):
    """外部服务配置"""
    enabled: bool = Field(False, env="EXTERNAL_SERVICE_ENABLED")
    name: str = Field("ExternalAPI", env="EXTERNAL_SERVICE_NAME")
    url: str = Field("", env="EXTERNAL_SERVICE_URL")
    timeout: int = Field(10, ge=1, le=60, env="EXTERNAL_SERVICE_TIMEOUT")
    retry_count: int = Field(3, ge=0, le=10, env="EXTERNAL_SERVICE_RETRY_COUNT")
    api_key: str = Field("", env="EXTERNAL_SERVICE_API_KEY")


class SecurityConfig(BaseModel):
    """安全配置"""
    encryption_enabled: bool = Field(False, env="ENCRYPTION_ENABLED")
    audit_trail_enabled: bool = Field(True, env="AUDIT_TRAIL_ENABLED")
    require_authentication: bool = Field(False, env="REQUIRE_AUTHENTICATION")
    allowed_users: list = Field([], env="ALLOWED_USERS")
    allowed_groups: list = Field([], env="ALLOWED_GROUPS")
    token_expiry_hours: int = Field(24, ge=1, le=168, env="TOKEN_EXPIRY_HOURS")


class PerformanceConfig(BaseModel):
    """性能配置"""
    cpu_threshold: int = Field(80, ge=10, le=100, env="CPU_THRESHOLD")
    memory_threshold: int = Field(80, ge=10, le=100, env="MEMORY_THRESHOLD")
    disk_space_threshold: int = Field(10, ge=5, le=50, env="DISK_SPACE_THRESHOLD")
    response_time_threshold: int = Field(5000, ge=100, le=30000, env="RESPONSE_TIME_THRESHOLD")
    enable_metrics_collection: bool = Field(True, env="ENABLE_METRICS_COLLECTION")
    metrics_collection_interval: int = Field(60, ge=10, le=3600, env="METRICS_COLLECTION_INTERVAL")


class LoggingConfig(BaseModel):
    """日志配置"""
    level: str = Field("INFO", env="LOG_LEVEL")
    format: str = Field("json", env="LOG_FORMAT")
    include_timestamp: bool = Field(True, env="LOG_INCLUDE_TIMESTAMP")
    include_service_name: bool = Field(True, env="LOG_INCLUDE_SERVICE_NAME")
    max_concurrent_logs: int = Field(10, ge=1, le=100, env="LOG_MAX_CONCURRENT")


class Config:
    """主配置类"""
    
    def __init__(self):
        self.service = ServiceConfig()
        self.database = DatabaseConfig()
        self.external_service = ExternalServiceConfig()
        self.security = SecurityConfig()
        self.performance = PerformanceConfig()
        self.logging = LoggingConfig()
        self.environment = os.getenv('ENVIRONMENT', 'production')
    
    @classmethod
    def from_file(cls, config_path: str) -> 'Config':
        """从配置文件加载"""
        config = cls()
        
        if os.path.exists(config_path):
            try:
                with open(config_path, 'r', encoding='utf-8') as f:
                    file_config = json.load(f)
                
                # 更新各个配置部分
                for section_name, section_data in file_config.items():
                    if hasattr(config, section_name):
                        section_config = getattr(config, section_name)
                        for key, value in section_data.items():
                            if hasattr(section_config, key):
                                setattr(section_config, key, value)
            except Exception as e:
                print(f"Warning: Failed to load config from {config_path}: {e}")
        
        return config
    
    @classmethod
    def from_environment(cls) -> 'Config':
        """从环境变量加载"""
        return cls()
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            'service': self.service.dict(),
            'database': self.database.dict(),
            'external_service': self.external_service.dict(),
            'security': self.security.dict(),
            'performance': self.performance.dict(),
            'logging': self.logging.dict(),
            'environment': self.environment
        }
    
    def save_to_file(self, config_path: str):
        """保存到文件"""
        config_dict = self.to_dict()
        
        # 确保目录存在
        os.makedirs(os.path.dirname(config_path), exist_ok=True)
        
        with open(config_path, 'w', encoding='utf-8') as f:
            json.dump(config_dict, f, indent=2, ensure_ascii=False)
    
    def validate(self) -> list[str]:
        """验证配置，返回错误列表"""
        errors = []
        
        # 验证端口冲突
        if self.service.service_port == self.service.health_check_port:
            errors.append("Service port and health check port cannot be the same")
        
        # 验证路径
        for path_name in ['log_path', 'input_path', 'output_path']:
            path = getattr(self.service, path_name)
            if path:
                try:
                    os.makedirs(path, exist_ok=True)
                except Exception as e:
                    errors.append(f"Cannot create {path_name} path {path}: {e}")
        
        # 验证数据库配置
        if self.database.enabled and not self.database.connection_string:
            errors.append("Database connection string is required when database is enabled")
        
        # 验证外部服务配置
        if self.external_service.enabled and not self.external_service.url:
            errors.append("External service URL is required when external service is enabled")
        
        # 验证Outlook配置
        if self.service.outlook_enabled:
            # 检查Windows平台
            if platform.system() != "Windows":
                errors.append("Outlook integration is only available on Windows")
        
        return errors