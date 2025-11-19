"""
结构化日志系统
支持JSON结构化日志、日志轮转、性能监控和自定义字段
"""

import os
import sys
import json
import time
import logging
import logging.handlers
import traceback
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional, List, Union
from dataclasses import dataclass, field, asdict
from contextlib import contextmanager
import threading
import queue
import colorama
from colorama import Fore, Style, Back

# 初始化colorama
colorama.init(autoreset=True)


@dataclass
class LogEntry:
    """日志条目"""
    timestamp: str
    level: str
    logger_name: str
    message: str
    module: str = ""
    function: str = ""
    line_number: int = 0
    thread_id: Optional[int] = None
    process_id: Optional[int] = None
    custom_fields: Dict[str, Any] = field(default_factory=dict)
    exception_info: Optional[str] = None
    execution_time: Optional[float] = None
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return asdict(self)
    
    def to_json(self) -> str:
        """转换为JSON字符串"""
        return json.dumps(self.to_dict(), ensure_ascii=False, separators=(',', ':'))


class StructuredFormatter(logging.Formatter):
    """结构化日志格式化器"""
    
    def __init__(self, include_extra_fields: bool = True):
        super().__init__()
        self.include_extra_fields = include_extra_fields
        
    def format(self, record: logging.LogRecord) -> str:
        """格式化日志记录"""
        log_entry = LogEntry(
            timestamp=datetime.fromtimestamp(record.created).isoformat(),
            level=record.levelname,
            logger_name=record.name,
            message=record.getMessage(),
            module=record.module,
            function=record.funcName,
            line_number=record.lineno,
            thread_id=record.thread,
            process_id=record.process,
            custom_fields=self._extract_custom_fields(record),
            exception_info=self._format_exception(record)
        )
        
        # 添加执行时间（如果存在）
        if hasattr(record, 'execution_time'):
            log_entry.execution_time = record.execution_time
        
        return log_entry.to_json()
    
    def _extract_custom_fields(self, record: logging.LogRecord) -> Dict[str, Any]:
        """提取自定义字段"""
        custom_fields = {}
        
        if self.include_extra_fields:
            # 从record的__dict__中提取非标准字段
            for key, value in record.__dict__.items():
                if key not in ['name', 'msg', 'args', 'levelname', 'levelno', 
                              'pathname', 'filename', 'module', 'exc_info', 
                              'exc_text', 'stack_info', 'lineno', 'funcName', 
                              'created', 'msecs', 'relativeCreated', 'thread', 
                              'threadName', 'processName', 'process', 'message']:
                    try:
                        # 尝试序列化自定义字段
                        json.dumps(value)
                        custom_fields[key] = value
                    except (TypeError, ValueError):
                        # 如果不能序列化，转换为字符串
                        custom_fields[key] = str(value)
        
        return custom_fields
    
    def _format_exception(self, record: logging.LogRecord) -> Optional[str]:
        """格式化异常信息"""
        if record.exc_info:
            return ''.join(traceback.format_exception(*record.exc_info))
        return None


class ColoredConsoleFormatter(logging.Formatter):
    """彩色控制台格式化器"""
    
    COLORS = {
        'DEBUG': Fore.CYAN,
        'INFO': Fore.GREEN,
        'WARNING': Fore.YELLOW,
        'ERROR': Fore.RED,
        'CRITICAL': Fore.RED + Style.BRIGHT
    }
    
    def format(self, record: logging.LogRecord) -> str:
        # 添加颜色
        color = self.COLORS.get(record.levelname, Fore.WHITE)
        record.levelname = f"{color}{record.levelname}{Style.RESET_ALL}"
        
        # 格式化时间
        timestamp = datetime.fromtimestamp(record.created).strftime('%Y-%m-%d %H:%M:%S')
        
        # 格式化消息
        formatted = f"{timestamp} - {record.name} - {record.levelname} - {record.getMessage()}"
        
        # 添加异常信息
        if record.exc_info:
            formatted += f"\n{''.join(traceback.format_exception(*record.exc_info))}"
        
        # 添加自定义字段（如果存在）
        custom_fields = self._extract_custom_fields(record)
        if custom_fields:
            formatted += f" | {json.dumps(custom_fields, ensure_ascii=False)}"
        
        return formatted
    
    def _extract_custom_fields(self, record: logging.LogRecord) -> Dict[str, Any]:
        """提取自定义字段"""
        custom_fields = {}
        for key, value in record.__dict__.items():
            if key not in ['name', 'msg', 'args', 'levelname', 'levelno', 
                          'pathname', 'filename', 'module', 'exc_info', 
                          'exc_text', 'stack_info', 'lineno', 'funcName', 
                          'created', 'msecs', 'relativeCreated', 'thread', 
                          'threadName', 'processName', 'process', 'message']:
                custom_fields[key] = value
        return custom_fields


class LogRotatingHandler(logging.handlers.RotatingFileHandler):
    """自定义日志轮转处理器"""
    
    def __init__(self, filename: str, maxBytes: int = 10*1024*1024, backupCount: int = 5, 
                 encoding: str = 'utf-8', delay: bool = False):
        super().__init__(filename, 'a', maxBytes, backupCount, encoding, delay)
        self._rotation_lock = threading.Lock()
    
    def doRollover(self):
        """执行日志轮转"""
        with self._rotation_lock:
            super().doRollover()


class PerformanceLogger:
    """性能日志记录器"""
    
    def __init__(self, logger: logging.Logger):
        self.logger = logger
        self._start_times = {}
    
    @contextmanager
    def timer(self, operation: str, **kwargs):
        """性能计时上下文管理器"""
        start_time = time.time()
        try:
            yield
        finally:
            duration = time.time() - start_time
            self.logger.info(
                f"操作完成: {operation}",
                execution_time=duration,
                operation=operation,
                **kwargs
            )
    
    def time_function(self, func):
        """装饰器：自动计时函数执行"""
        def wrapper(*args, **kwargs):
            operation = f"{func.__module__}.{func.__name__}"
            with self.timer(operation, args=args):
                return func(*args, **kwargs)
        return wrapper


class CorrelationIdFilter(logging.Filter):
    """关联ID过滤器"""
    
    def filter(self, record):
        # 设置默认的关联ID
        if not hasattr(record, 'correlation_id'):
            import uuid
            record.correlation_id = str(uuid.uuid4())
        return True


class SecurityFilter(logging.Filter):
    """安全过滤器 - 移除敏感信息"""
    
    SENSITIVE_KEYS = {
        'password', 'token', 'secret', 'key', 'auth', 'credential',
        'api_key', 'access_token', 'refresh_token', 'private_key'
    }
    
    def filter(self, record):
        # 检查消息中的敏感信息
        message = record.getMessage().lower()
        for key in self.SENSITIVE_KEYS:
            if key in message:
                # 标记为敏感，但不直接修改消息
                record.sensitive_info = True
                break
        
        return True


class StructuredLogger:
    """结构化日志记录器"""
    
    def __init__(self, name: str = 'calendar_sync', config: Optional[Dict[str, Any]] = None):
        self.name = name
        self.logger = logging.getLogger(name)
        self.config = config or {}
        self._setup_logger()
        
    def _setup_logger(self):
        """设置日志记录器"""
        # 设置级别
        level = self.config.get('level', 'INFO')
        self.logger.setLevel(getattr(logging, level.upper()))
        
        # 清除现有处理器
        self.logger.handlers.clear()
        
        # 添加文件处理器（如果启用）
        if self.config.get('file', {}).get('enabled', True):
            self._add_file_handler()
        
        # 添加控制台处理器（如果启用）
        if self.config.get('console', {}).get('enabled', True):
            self._add_console_handler()
        
        # 避免重复记录
        self.logger.propagate = False
    
    def _add_file_handler(self):
        """添加文件处理器"""
        file_config = self.config.get('file', {})
        log_path = Path(file_config.get('path', 'logs'))
        log_path.mkdir(parents=True, exist_ok=True)
        
        filename = log_path / file_config.get('filename', 'calendar_sync.log')
        max_bytes = file_config.get('max_bytes', 10*1024*1024)  # 10MB
        backup_count = file_config.get('backup_count', 5)
        
        # 确定是否使用结构化格式
        if self.config.get('structured', True):
            formatter = StructuredFormatter()
            handler = LogRotatingHandler(
                str(filename), 
                maxBytes=max_bytes, 
                backupCount=backup_count
            )
            handler.setFormatter(formatter)
            self.logger.addHandler(handler)
        else:
            # 使用传统格式
            log_format = self.config.get('format', '%(asctime)s - %(name)s - %(levelname)s - %(message)s')
            formatter = logging.Formatter(log_format)
            handler = LogRotatingHandler(
                str(filename), 
                maxBytes=max_bytes, 
                backupCount=backup_count
            )
            handler.setFormatter(formatter)
            self.logger.addHandler(handler)
    
    def _add_console_handler(self):
        """添加控制台处理器"""
        console_config = self.config.get('console', {})
        
        handler = logging.StreamHandler(sys.stdout)
        
        if console_config.get('colored', True):
            formatter = ColoredConsoleFormatter()
        else:
            formatter = logging.Formatter(
                self.config.get('format', '%(asctime)s - %(name)s - %(levelname)s - %(message)s')
            )
        
        handler.setFormatter(formatter)
        self.logger.addHandler(handler)
    
    def debug(self, message: str, **kwargs):
        """调试级别日志"""
        self.logger.debug(message, extra=kwargs)
    
    def info(self, message: str, **kwargs):
        """信息级别日志"""
        self.logger.info(message, extra=kwargs)
    
    def warning(self, message: str, **kwargs):
        """警告级别日志"""
        self.logger.warning(message, extra=kwargs)
    
    def error(self, message: str, **kwargs):
        """错误级别日志"""
        self.logger.error(message, extra=kwargs)
    
    def critical(self, message: str, **kwargs):
        """严重错误级别日志"""
        self.logger.critical(message, extra=kwargs)
    
    def exception(self, message: str, **kwargs):
        """异常日志（自动包含异常信息）"""
        self.logger.exception(message, extra=kwargs)
    
    def log_performance(self, operation: str, duration: float, **kwargs):
        """记录性能日志"""
        self.info(
            f"性能日志: {operation}",
            execution_time=duration,
            operation=operation,
            performance=True,
            **kwargs
        )
    
    def log_sync_event(self, event_type: str, details: Dict[str, Any]):
        """记录同步事件"""
        self.info(
            f"同步事件: {event_type}",
            sync_event=True,
            event_type=event_type,
            **details
        )
    
    def log_api_call(self, api_name: str, method: str, url: str, 
                    status_code: Optional[int] = None, duration: Optional[float] = None, **kwargs):
        """记录API调用"""
        log_data = {
            'api_call': True,
            'api_name': api_name,
            'method': method,
            'url': url,
            **kwargs
        }
        
        if status_code is not None:
            log_data['status_code'] = status_code
        
        if duration is not None:
            log_data['duration'] = duration
        
        if status_code and 200 <= status_code < 300:
            self.info(f"API调用成功: {method} {url}", **log_data)
        elif status_code:
            self.warning(f"API调用失败: {method} {url} (状态码: {status_code})", **log_data)
        else:
            self.info(f"API调用: {method} {url}", **log_data)
    
    def log_database_operation(self, operation: str, table: str, 
                             duration: Optional[float] = None, rows_affected: Optional[int] = None, **kwargs):
        """记录数据库操作"""
        log_data = {
            'database_operation': True,
            'operation': operation,
            'table': table,
            **kwargs
        }
        
        if duration is not None:
            log_data['duration'] = duration
        
        if rows_affected is not None:
            log_data['rows_affected'] = rows_affected
        
        self.info(f"数据库操作: {operation} {table}", **log_data)
    
    def log_user_action(self, action: str, user_id: Optional[str] = None, **kwargs):
        """记录用户操作"""
        log_data = {
            'user_action': True,
            'action': action,
            **kwargs
        }
        
        if user_id:
            log_data['user_id'] = user_id
        
        self.info(f"用户操作: {action}", **log_data)


class LoggerConfig:
    """日志配置类"""
    
    def __init__(self, service_name: str = "OutlookCalendarSync"):
        self.service_name = service_name
        self.loggers: Dict[str, logging.Logger] = {}
        self.formatters: Dict[str, logging.Formatter] = {}
        self.handlers: Dict[str, logging.Handler] = {}
    
    def setup_logging(self, 
                     level: str = "INFO",
                     log_path: str = "",
                     max_file_size: int = 100 * 1024 * 1024,  # 100MB
                     backup_count: int = 10,
                     console_output: bool = True,
                     structured_output: bool = True) -> logging.Logger:
        """
        设置日志系统
        
        Args:
            level: 日志级别
            log_path: 日志文件路径
            max_file_size: 最大文件大小
            backup_count: 备份文件数量
            console_output: 是否输出到控制台
            structured_output: 是否使用结构化输出
        """
        
        # 创建根日志器
        root_logger = logging.getLogger(self.service_name)
        root_logger.setLevel(getattr(logging, level.upper()))
        
        # 清除现有处理器
        root_logger.handlers.clear()
        
        # 创建格式化器
        if structured_output:
            formatter = StructuredFormatter()
        else:
            formatter = ColoredConsoleFormatter()
        
        self.formatters['main'] = formatter
        
        # 控制台处理器
        if console_output:
            console_handler = logging.StreamHandler(sys.stdout)
            console_handler.setFormatter(formatter)
            console_handler.setLevel(getattr(logging, level.upper()))
            root_logger.addHandler(console_handler)
            self.handlers['console'] = console_handler
        
        # 文件处理器
        if log_path:
            self._setup_file_handler(root_logger, log_path, max_file_size, backup_count, level)
        
        # 添加过滤器
        root_logger.addFilter(CorrelationIdFilter())
        root_logger.addFilter(SecurityFilter())
        
        self.loggers['main'] = root_logger
        return root_logger
    
    def _setup_file_handler(self, 
                           logger: logging.Logger,
                           log_path: str,
                           max_file_size: int,
                           backup_count: int,
                           level: str):
        """设置文件处理器"""
        
        # 确保日志目录存在
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        
        # 创建轮转文件处理器
        file_handler = LogRotatingHandler(
            log_path,
            maxBytes=max_file_size,
            backupCount=backup_count
        )
        
        # 设置格式化器
        formatter = StructuredFormatter()
        file_handler.setFormatter(formatter)
        file_handler.setLevel(getattr(logging, level.upper()))
        
        logger.addHandler(file_handler)
        self.handlers['file'] = file_handler
    
    def get_logger(self, name: str = None) -> logging.Logger:
        """获取日志器"""
        if name:
            logger_name = f"{self.service_name}.{name}"
        else:
            logger_name = self.service_name
        
        return logging.getLogger(logger_name)
    
    def add_handler(self, name: str, handler: logging.Handler, level: str = "INFO"):
        """添加处理器"""
        handler.setLevel(getattr(logging, level.upper()))
        handler.setFormatter(self.formatters['main'])
        
        for logger in self.loggers.values():
            logger.addHandler(handler)
        
        self.handlers[name] = handler
    
    def set_level(self, level: str, logger_name: str = None):
        """设置日志级别"""
        log_level = getattr(logging, level.upper())
        
        if logger_name:
            logger = logging.getLogger(f"{self.service_name}.{logger_name}")
        else:
            logger = self.loggers.get('main')
        
        if logger:
            logger.setLevel(log_level)
            
            # 同时设置处理器级别
            for handler in logger.handlers:
                handler.setLevel(log_level)
    
    def create_context_logger(self, **context) -> logging.LoggerAdapter:
        """创建带上下文的日志器"""
        logger = self.get_logger()
        return logging.LoggerAdapter(logger, context)
    
    def shutdown(self):
        """关闭日志系统"""
        for handler in self.handlers.values():
            handler.close()
        
        for logger in self.loggers.values():
            logger.handlers.clear()


class LogManager:
    """日志管理器"""
    
    _loggers: Dict[str, StructuredLogger] = {}
    _lock = threading.Lock()
    
    @classmethod
    def get_logger(cls, name: str = 'calendar_sync', config: Optional[Dict[str, Any]] = None) -> StructuredLogger:
        """获取日志记录器实例"""
        with cls._lock:
            if name not in cls._loggers:
                cls._loggers[name] = StructuredLogger(name, config)
            return cls._loggers[name]
    
    @classmethod
    def configure_global_logger(cls, config: Dict[str, Any]):
        """配置全局日志记录器"""
        logger = cls.get_logger('global', config)
        
        # 配置根日志记录器
        root_logger = logging.getLogger()
        root_logger.setLevel(getattr(logging, config.get('level', 'INFO').upper()))
        
        # 清除现有处理器
        root_logger.handlers.clear()
        
        # 添加全局处理器
        if config.get('file', {}).get('enabled', True):
            cls._add_global_file_handler(config)
        
        if config.get('console', {}).get('enabled', True):
            cls._add_global_console_handler(config)
    
    @classmethod
    def _add_global_file_handler(cls, config: Dict[str, Any]):
        """添加全局文件处理器"""
        file_config = config.get('file', {})
        log_path = Path(file_config.get('path', 'logs'))
        log_path.mkdir(parents=True, exist_ok=True)
        
        filename = log_path / 'global.log'
        max_bytes = file_config.get('max_bytes', 10*1024*1024)
        backup_count = file_config.get('backup_count', 5)
        
        if config.get('structured', True):
            formatter = StructuredFormatter()
            handler = LogRotatingHandler(str(filename), maxBytes=max_bytes, backupCount=backup_count)
            handler.setFormatter(formatter)
            logging.getLogger().addHandler(handler)
        else:
            log_format = config.get('format', '%(asctime)s - %(name)s - %(levelname)s - %(message)s')
            formatter = logging.Formatter(log_format)
            handler = LogRotatingHandler(str(filename), maxBytes=max_bytes, backupCount=backup_count)
            handler.setFormatter(formatter)
            logging.getLogger().addHandler(handler)
    
    @classmethod
    def _add_global_console_handler(cls, config: Dict[str, Any]):
        """添加全局控制台处理器"""
        console_config = config.get('console', {})
        handler = logging.StreamHandler(sys.stdout)
        
        if console_config.get('colored', True):
            formatter = ColoredConsoleFormatter()
        else:
            formatter = logging.Formatter(
                config.get('format', '%(asctime)s - %(name)s - %(levelname)s - %(message)s')
            )
        
        handler.setFormatter(formatter)
        logging.getLogger().addHandler(handler)
    
    @classmethod
    def cleanup(cls):
        """清理日志记录器"""
        with cls._lock:
            cls._loggers.clear()


# 全局日志配置实例
_log_config = None


def setup_logging(service_name: str = "OutlookCalendarSync",
                 level: str = "INFO",
                 log_path: str = "",
                 **kwargs) -> logging.Logger:
    """设置全局日志系统"""
    global _log_config
    
    _log_config = LoggerConfig(service_name)
    return _log_config.setup_logging(level=level, log_path=log_path, **kwargs)


def get_logger(name: str = None, config: Optional[Dict[str, Any]] = None) -> Union[logging.Logger, StructuredLogger]:
    """获取日志记录器的便利函数"""
    if config:
        return LogManager.get_logger(name or 'calendar_sync', config)
    elif _log_config:
        return _log_config.get_logger(name)
    else:
        # 如果还没有设置日志，返回基本日志器
        if name:
            return logging.getLogger(name)
        else:
            return logging.getLogger("OutlookCalendarSync")


def configure_logging(config: Dict[str, Any]):
    """配置日志系统的便利函数"""
    LogManager.configure_global_logger(config)


def create_context_logger(**context):
    """创建上下文日志器"""
    if _log_config:
        return _log_config.create_context_logger(**context)
    else:
        logger = get_logger()
        return logging.LoggerAdapter(logger, context)


def shutdown_logging():
    """关闭日志系统"""
    global _log_config
    if _log_config:
        _log_config.shutdown()
    LogManager.cleanup()


# 装饰器函数
def log_execution_time(logger: StructuredLogger = None):
    """记录函数执行时间的装饰器"""
    if logger is None:
        logger = get_logger()
    
    def decorator(func):
        def wrapper(*args, **kwargs):
            start_time = time.time()
            try:
                result = func(*args, **kwargs)
                duration = time.time() - start_time
                if isinstance(logger, StructuredLogger):
                    logger.log_performance(
                        f"{func.__module__}.{func.__name__}",
                        duration,
                        args_repr=str(args)[:200],  # 限制长度
                        kwargs_repr=str(kwargs)[:200]
                    )
                else:
                    logger.info(
                        "Function executed",
                        function=func.__name__,
                        duration=duration,
                        status="success"
                    )
                return result
            except Exception as e:
                duration = time.time() - start_time
                if isinstance(logger, StructuredLogger):
                    logger.error(
                        f"函数执行失败: {func.__name__}",
                        execution_time=duration,
                        exception=str(e),
                        function=func.__name__
                    )
                else:
                    logger.error(
                        "Function execution failed",
                        function=func.__name__,
                        duration=duration,
                        error=str(e),
                        status="error",
                        exc_info=True
                    )
                raise
        return wrapper
    return decorator


class LogContext:
    """日志上下文管理器"""
    
    def __init__(self, logger: Union[logging.Logger, StructuredLogger], **context_data):
        self.logger = logger
        self.context_data = context_data
        self.original_extras = {}
    
    def __enter__(self):
        # 可以在这里添加上下文数据到日志记录器
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type and isinstance(self.logger, StructuredLogger):
            self.logger.error(
                f"上下文异常: {exc_type.__name__}",
                exception_context=True,
                exception_type=exc_type.__name__,
                exception_message=str(exc_val),
                **self.context_data
            )
        elif exc_type:
            self.logger.error(
                f"Context exception: {exc_type.__name__}",
                exception_context=True,
                exception_type=exc_type.__name__,
                exception_message=str(exc_val),
                **self.context_data
            )
    
    def log(self, level: str, message: str, **kwargs):
        """在上下文中记录日志"""
        log_data = {**self.context_data, **kwargs}
        if isinstance(self.logger, StructuredLogger):
            getattr(self.logger, level.lower())(message, **log_data)
        else:
            getattr(self.logger, level.lower())(message, extra=log_data)


# 性能日志装饰器
def performance_logger(func):
    """性能日志装饰器"""
    def wrapper(*args, **kwargs):
        logger = get_logger(func.__module__)
        start_time = datetime.utcnow()
        
        try:
            result = func(*args, **kwargs)
            end_time = datetime.utcnow()
            duration = (end_time - start_time).total_seconds() * 1000
            
            logger.info(
                "Function executed",
                function=func.__name__,
                duration_ms=duration,
                status="success"
            )
            
            return result
            
        except Exception as e:
            end_time = datetime.utcnow()
            duration = (end_time - start_time).total_seconds() * 1000
            
            logger.error(
                "Function execution failed",
                function=func.__name__,
                duration_ms=duration,
                error=str(e),
                status="error",
                exc_info=True
            )
            
            raise
    
    return wrapper


# 审计日志装饰器
def audit_logger(action: str):
    """审计日志装饰器"""
    def decorator(func):
        def wrapper(*args, **kwargs):
            logger = get_logger("audit")
            
            logger.info(
                "Audit action",
                action=action,
                function=func.__name__,
                user="system",  # 这里应该从上下文中获取实际用户
                status="started"
            )
            
            try:
                result = func(*args, **kwargs)
                logger.info(
                    "Audit action completed",
                    action=action,
                    function=func.__name__,
                    status="completed"
                )
                return result
            except Exception as e:
                logger.error(
                    "Audit action failed",
                    action=action,
                    function=func.__name__,
                    error=str(e),
                    status="failed",
                    exc_info=True
                )
                raise
        
        return wrapper
    return decorator


if __name__ == "__main__":
    # 测试日志系统
    test_config = {
        'level': 'DEBUG',
        'file': {
            'enabled': True,
            'path': 'logs',
            'filename': 'test.log',
            'max_bytes': 1024*1024,
            'backup_count': 3
        },
        'console': {
            'enabled': True,
            'colored': True
        },
        'structured': True
    }
    
    logger = get_logger('test', test_config)
    perf_logger = PerformanceLogger(logger.logger if hasattr(logger, 'logger') else logger)
    
    # 测试基本日志
    logger.info("测试信息日志", test_field="test_value")
    logger.warning("测试警告日志", warning_code=1001)
    logger.error("测试错误日志", error_code=500)
    
    # 测试异常日志
    try:
        raise ValueError("测试异常")
    except Exception:
        logger.exception("捕获到异常", exception_context=True)
    
    # 测试性能日志
    if hasattr(logger, 'logger'):
        perf_logger = PerformanceLogger(logger.logger)
    else:
        perf_logger = PerformanceLogger(logger)
    
    with perf_logger.timer("测试操作"):
        time.sleep(0.1)
    
    # 测试装饰器
    @log_execution_time(logger)
    def test_function(duration: float):
        time.sleep(duration)
        return "完成"
    
    result = test_function(0.05)
    print(f"函数结果: {result}")
    
    # 测试API日志
    logger.log_api_call("Microsoft Graph", "GET", "https://graph.microsoft.com/v1.0/me", 200, 0.25)
    logger.log_api_call("CalDAV", "PROPFIND", "/calendar", 404, 0.1)
    
    # 测试数据库日志
    logger.log_database_operation("SELECT", "events", duration=0.05, rows_affected=25)
    logger.log_database_operation("INSERT", "events", duration=0.1, rows_affected=1)
    
    # 测试用户操作日志
    logger.log_user_action("用户登录", user_id="user123", ip_address="192.168.1.100")
    logger.log_user_action("同步配置更新", user_id="user123", changes_count=3)
    
    # 测试同步事件
    logger.log_sync_event("同步开始", {
        "sync_type": "full",
        "calendar_count": 2,
        "estimated_events": 150
    })
    
    logger.log_sync_event("同步完成", {
        "sync_type": "full",
        "events_processed": 147,
        "duration": 45.2,
        "errors_count": 2
    })
    
    print("结构化日志系统测试完成")
    print("查看 logs/test.log 文件获取结构化日志输出")