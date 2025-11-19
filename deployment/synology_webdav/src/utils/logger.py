#!/usr/bin/env python3
"""
日志配置模块
配置结构化日志和性能日志
"""

import logging
import sys
from pathlib import Path
from typing import Optional
import json
from datetime import datetime

from rich.console import Console
from rich.logging import RichHandler
from rich.traceback import install
import structlog


class JSONFormatter(logging.Formatter):
    """JSON格式日志格式化器"""
    
    def format(self, record):
        log_entry = {
            'timestamp': datetime.utcnow().isoformat(),
            'level': record.levelname,
            'logger': record.name,
            'message': record.getMessage(),
            'module': record.module,
            'function': record.funcName,
            'line': record.lineno,
            'thread': record.thread,
            'process': record.process,
        }
        
        # 添加异常信息
        if record.exc_info:
            log_entry['exception'] = self.formatException(record.exc_info)
        
        # 添加额外字段
        for key, value in record.__dict__.items():
            if key not in ['name', 'msg', 'args', 'levelname', 'levelno', 
                          'pathname', 'filename', 'module', 'exc_info', 
                          'exc_text', 'stack_info', 'lineno', 'funcName', 
                          'created', 'msecs', 'relativeCreated', 'thread', 
                          'threadName', 'processName', 'process', 'getMessage', 'message']:
                log_entry[key] = value
        
        return json.dumps(log_entry, ensure_ascii=False, default=str)


class ColoredFormatter(logging.Formatter):
    """彩色日志格式化器"""
    
    COLORS = {
        'DEBUG': '\033[36m',    # Cyan
        'INFO': '\033[32m',     # Green
        'WARNING': '\033[33m',  # Yellow
        'ERROR': '\033[31m',    # Red
        'CRITICAL': '\033[35m', # Magenta
        'RESET': '\033[0m'      # Reset
    }
    
    def format(self, record):
        color = self.COLORS.get(record.levelname, self.COLORS['RESET'])
        reset = self.COLORS['RESET']
        
        # 格式化时间
        timestamp = datetime.fromtimestamp(record.created).strftime('%H:%M:%S')
        
        # 格式化消息
        formatted = f"{color}[{timestamp}] {record.levelname:8} {record.name}: {record.getMessage()}{reset}"
        
        # 添加异常信息
        if record.exc_info:
            formatted += '\n' + self.formatException(record.exc_info)
        
        return formatted


def setup_structured_logging(log_level: str = "INFO", log_file: Optional[str] = None):
    """设置结构化日志"""
    # 配置structlog
    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.stdlib.PositionalArgumentsFormatter(),
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.UnicodeDecoder(),
            structlog.processors.JSONRenderer()
        ],
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )
    
    # 设置标准库日志
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=getattr(logging, log_level.upper()),
        force=True
    )


def setup_logging(log_level: str = "INFO", log_file: Optional[str] = None) -> logging.Logger:
    """设置日志系统"""
    
    # 创建logger
    logger = logging.getLogger("webdav_proxy")
    logger.setLevel(getattr(logging, log_level.upper()))
    
    # 清除现有的处理器
    logger.handlers.clear()
    
    # 创建控制台处理器
    if log_file is None:
        # 使用Rich处理器（彩色输出）
        console = Console(file=sys.stdout)
        console_handler = RichHandler(
            console=console,
            rich_tracebacks=True,
            show_time=False,
            show_path=False
        )
        console_handler.setLevel(getattr(logging, log_level.upper()))
        logger.addHandler(console_handler)
    else:
        # 使用标准格式化器
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(getattr(logging, log_level.upper()))
        console_handler.setFormatter(ColoredFormatter())
        logger.addHandler(console_handler)
    
    # 创建文件处理器
    if log_file:
        # 确保目录存在
        Path(log_file).parent.mkdir(parents=True, exist_ok=True)
        
        file_handler = logging.FileHandler(log_file, encoding='utf-8')
        file_handler.setLevel(getattr(logging, log_level.upper()))
        file_handler.setFormatter(JSONFormatter())
        logger.addHandler(file_handler)
    
    # 设置第三方库日志级别
    logging.getLogger("aiohttp").setLevel(logging.WARNING)
    logging.getLogger("asyncio").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    
    # 安装Rich回溯显示
    install(console=None, show_locals=True)
    
    return logger


class PerformanceLogger:
    """性能日志记录器"""
    
    def __init__(self, logger: logging.Logger):
        self.logger = logger
    
    def log_request(self, method: str, path: str, status_code: int, 
                   duration: float, user_id: Optional[str] = None, 
                   client_ip: Optional[str] = None):
        """记录请求性能"""
        self.logger.info(
            "HTTP request",
            method=method,
            path=path,
            status_code=status_code,
            duration=duration,
            user_id=user_id,
            client_ip=client_ip,
            category="performance"
        )
    
    def log_cache_operation(self, operation: str, key: str, cache_level: str, 
                           duration: float, hit: bool = None):
        """记录缓存操作"""
        self.logger.info(
            "Cache operation",
            operation=operation,
            key=key,
            cache_level=cache_level,
            duration=duration,
            hit=hit,
            category="cache"
        )
    
    def log_database_operation(self, operation: str, table: str, 
                              duration: float, rows_affected: int = None):
        """记录数据库操作"""
        self.logger.info(
            "Database operation",
            operation=operation,
            table=table,
            duration=duration,
            rows_affected=rows_affected,
            category="database"
        )
    
    def log_backend_request(self, backend: str, method: str, path: str,
                           status_code: int, duration: float):
        """记录后端请求"""
        self.logger.info(
            "Backend request",
            backend=backend,
            method=method,
            path=path,
            status_code=status_code,
            duration=duration,
            category="backend"
        )
    
    def log_system_metrics(self, cpu_usage: float, memory_usage: int, 
                          disk_usage: float, network_io: dict):
        """记录系统指标"""
        self.logger.info(
            "System metrics",
            cpu_usage=cpu_usage,
            memory_usage=memory_usage,
            disk_usage=disk_usage,
            network_io=network_io,
            category="system"
        )


class SecurityLogger:
    """安全日志记录器"""
    
    def __init__(self, logger: logging.Logger):
        self.logger = logger
    
    def log_auth_attempt(self, username: str, success: bool, 
                        client_ip: str, user_agent: str = None,
                        failure_reason: str = None):
        """记录认证尝试"""
        level = logging.INFO if success else logging.WARNING
        
        self.logger.log(
            level,
            "Authentication attempt",
            username=username,
            success=success,
            client_ip=client_ip,
            user_agent=user_agent,
            failure_reason=failure_reason,
            category="security"
        )
    
    def log_authorization_failure(self, user_id: str, resource: str, 
                                action: str, client_ip: str):
        """记录授权失败"""
        self.logger.warning(
            "Authorization failure",
            user_id=user_id,
            resource=resource,
            action=action,
            client_ip=client_ip,
            category="security"
        )
    
    def log_rate_limit_exceeded(self, client_ip: str, endpoint: str):
        """记录速率限制超限"""
        self.logger.warning(
            "Rate limit exceeded",
            client_ip=client_ip,
            endpoint=endpoint,
            category="security"
        )
    
    def log_suspicious_activity(self, activity_type: str, details: dict):
        """记录可疑活动"""
        self.logger.critical(
            "Suspicious activity",
            activity_type=activity_type,
            details=details,
            category="security"
        )
    
    def log_security_event(self, event_type: str, severity: str, details: dict):
        """记录安全事件"""
        level = logging.CRITICAL if severity == "critical" else logging.WARNING
        
        self.logger.log(
            level,
            "Security event",
            event_type=event_type,
            severity=severity,
            details=details,
            category="security"
        )


class AuditLogger:
    """审计日志记录器"""
    
    def __init__(self, logger: logging.Logger):
        self.logger = logger
    
    def log_file_operation(self, user_id: str, operation: str, 
                          file_path: str, file_size: int = None,
                          client_ip: str = None):
        """记录文件操作"""
        self.logger.info(
            "File operation audit",
            user_id=user_id,
            operation=operation,
            file_path=file_path,
            file_size=file_size,
            client_ip=client_ip,
            category="audit"
        )
    
    def log_user_action(self, user_id: str, action: str, resource: str,
                       client_ip: str = None, details: dict = None):
        """记录用户操作"""
        self.logger.info(
            "User action audit",
            user_id=user_id,
            action=action,
            resource=resource,
            client_ip=client_ip,
            details=details,
            category="audit"
        )
    
    def log_configuration_change(self, user_id: str, change_type: str,
                                old_value: any, new_value: any,
                                client_ip: str = None):
        """记录配置变更"""
        self.logger.info(
            "Configuration change audit",
            user_id=user_id,
            change_type=change_type,
            old_value=old_value,
            new_value=new_value,
            client_ip=client_ip,
            category="audit"
        )
    
    def log_data_access(self, user_id: str, data_type: str, 
                       record_count: int, client_ip: str = None):
        """记录数据访问"""
        self.logger.info(
            "Data access audit",
            user_id=user_id,
            data_type=data_type,
            record_count=record_count,
            client_ip=client_ip,
            category="audit"
        )


def create_loggers(config) -> tuple:
    """创建各种类型的日志记录器"""
    # 主日志记录器
    main_logger = setup_logging(
        config.monitoring.log_level,
        config.monitoring.log_file
    )
    
    # 性能日志记录器
    perf_logger = PerformanceLogger(main_logger)
    
    # 安全日志记录器
    security_logger = SecurityLogger(main_logger)
    
    # 审计日志记录器
    audit_logger = AuditLogger(main_logger)
    
    return main_logger, perf_logger, security_logger, audit_logger
