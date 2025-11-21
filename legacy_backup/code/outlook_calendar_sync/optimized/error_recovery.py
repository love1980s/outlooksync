"""
错误恢复机制模块
提供自动重试、故障转移、错误处理、熔断器等功能
"""

import asyncio
import time
import threading
import logging
import json
import hashlib
from typing import (
    Dict, List, Any, Optional, Callable, Union, 
    Tuple, Type, Generic, TypeVar
)
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from contextlib import contextmanager
from collections import deque, defaultdict
from enum import Enum
import uuid
import traceback
import psutil

from .logger import get_logger
from .performance_monitor import profile_function


T = TypeVar('T')


class ErrorType(Enum):
    """错误类型"""
    NETWORK_ERROR = "network_error"
    TIMEOUT_ERROR = "timeout_error"
    CONNECTION_ERROR = "connection_error"
    AUTHENTICATION_ERROR = "authentication_error"
    AUTHORIZATION_ERROR = "authorization_error"
    RATE_LIMIT_ERROR = "rate_limit_error"
    SERVICE_UNAVAILABLE = "service_unavailable"
    DATA_CORRUPTION = "data_corruption"
    VALIDATION_ERROR = "validation_error"
    SYSTEM_ERROR = "system_error"
    UNKNOWN_ERROR = "unknown_error"


class RecoveryStrategy(Enum):
    """恢复策略"""
    RETRY = "retry"
    FAILOVER = "failover"
    CIRCUIT_BREAKER = "circuit_breaker"
    BACKOFF = "backoff"
    SKIP = "skip"
    MANUAL = "manual"


@dataclass
class ErrorInfo:
    """错误信息"""
    error_id: str
    error_type: ErrorType
    message: str
    exception: Exception
    timestamp: datetime
    context: Dict[str, Any] = field(default_factory=dict)
    stack_trace: str = ""
    recoverable: bool = False
    recovery_suggestions: List[str] = field(default_factory=list)


@dataclass
class RetryConfig:
    """重试配置"""
    max_attempts: int = 3
    base_delay: float = 1.0
    max_delay: float = 60.0
    backoff_factor: float = 2.0
    jitter: bool = True
    retryable_exceptions: List[Type[Exception]] = field(default_factory=list)
    retryable_errors: List[ErrorType] = field(default_factory=list)


@dataclass
class CircuitBreakerState:
    """熔断器状态"""
    state: str = "CLOSED"  # CLOSED, OPEN, HALF_OPEN
    failure_count: int = 0
    success_count: int = 0
    last_failure_time: Optional[datetime] = None
    last_success_time: Optional[datetime] = None
    recovery_timeout: float = 60.0
    failure_threshold: int = 5
    success_threshold: int = 3


class CircuitBreaker:
    """熔断器"""
    
    def __init__(self, 
                 name: str,
                 failure_threshold: int = 5,
                 recovery_timeout: float = 60.0,
                 success_threshold: int = 3):
        self.name = name
        self.config = CircuitBreakerState(
            failure_threshold=failure_threshold,
            recovery_timeout=recovery_timeout,
            success_threshold=success_threshold
        )
        self.logger = get_logger(f'circuit_breaker_{name}')
        self.lock = threading.RLock()
    
    def call(self, func: Callable, *args, **kwargs):
        """通过熔断器调用函数"""
        with self.lock:
            if self.config.state == "OPEN":
                if self._should_attempt_reset():
                    self.config.state = "HALF_OPEN"
                    self.logger.info(f"熔断器 {self.name} 进入半开状态")
                else:
                    raise Exception(f"熔断器 {self.name} 开启，拒绝调用")
            
            try:
                # 尝试调用函数
                result = func(*args, **kwargs)
                self._on_success()
                return result
                
            except Exception as e:
                self._on_failure()
                raise
    
    def _should_attempt_reset(self) -> bool:
        """检查是否应该尝试重置"""
        if not self.config.last_failure_time:
            return True
        
        time_since_failure = (datetime.now() - self.config.last_failure_time).total_seconds()
        return time_since_failure >= self.config.recovery_timeout
    
    def _on_success(self):
        """成功回调"""
        self.config.success_count += 1
        self.config.last_success_time = datetime.now()
        
        if self.config.state == "HALF_OPEN":
            if self.config.success_count >= self.config.success_threshold:
                self.config.state = "CLOSED"
                self.config.failure_count = 0
                self.config.success_count = 0
                self.logger.info(f"熔断器 {self.name} 关闭，恢复正常")
    
    def _on_failure(self):
        """失败回调"""
        self.config.failure_count += 1
        self.config.last_failure_time = datetime.now()
        
        if self.config.failure_count >= self.config.failure_threshold:
            self.config.state = "OPEN"
            self.logger.warning(f"熔断器 {self.name} 开启，由于失败次数过多")
    
    def get_state(self) -> Dict[str, Any]:
        """获取熔断器状态"""
        with self.lock:
            return {
                'name': self.name,
                'state': self.config.state,
                'failure_count': self.config.failure_count,
                'success_count': self.config.success_count,
                'last_failure_time': self.config.last_failure_time.isoformat() 
                                    if self.config.last_failure_time else None,
                'last_success_time': self.config.last_success_time.isoformat() 
                                   if self.config.last_success_time else None
            }


class RetryManager:
    """重试管理器"""
    
    def __init__(self, default_config: Optional[RetryConfig] = None):
        self.default_config = default_config or RetryConfig()
        self.logger = get_logger('retry_manager')
        self.retry_stats: Dict[str, Dict[str, Any]] = defaultdict(lambda: {
            'total_attempts': 0,
            'successful_retries': 0,
            'failed_retries': 0,
            'total_delay': 0.0,
            'avg_delay': 0.0
        })
    
    def classify_error(self, exception: Exception) -> ErrorType:
        """分类错误类型"""
        error_type_mapping = {
            'TimeoutError': ErrorType.TIMEOUT_ERROR,
            'ConnectionError': ErrorType.CONNECTION_ERROR,
            'ConnectionRefusedError': ErrorType.CONNECTION_ERROR,
            'ConnectionResetError': ErrorType.CONNECTION_ERROR,
            'OSError': ErrorType.NETWORK_ERROR,
            'BrokenPipeError': ErrorType.NETWORK_ERROR,
            'requests.exceptions.ConnectTimeout': ErrorType.TIMEOUT_ERROR,
            'requests.exceptions.ReadTimeout': ErrorType.TIMEOUT_ERROR,
            'requests.exceptions.ConnectionError': ErrorType.CONNECTION_ERROR,
            'requests.exceptions.HTTPError': ErrorType.SERVICE_UNAVAILABLE,
            'requests.exceptions.TooManyRedirects': ErrorType.SERVICE_UNAVAILABLE,
            'AuthenticationError': ErrorType.AUTHENTICATION_ERROR,
            'PermissionError': ErrorType.AUTHORIZATION_ERROR
        }
        
        exception_type_name = type(exception).__name__
        full_exception_name = f"{exception.__class__.__module__}.{exception_type_name}"
        
        # 尝试精确匹配
        if full_exception_name in error_type_mapping:
            return error_type_mapping[full_exception_name]
        
        # 尝试类型名匹配
        if exception_type_name in error_type_mapping:
            return error_type_mapping[exception_type_name]
        
        # HTTP状态码错误
        if hasattr(exception, 'response'):
            response = exception.response
            if response:
                status_code = response.status_code
                if status_code == 401:
                    return ErrorType.AUTHENTICATION_ERROR
                elif status_code == 403:
                    return ErrorType.AUTHORIZATION_ERROR
                elif status_code == 429:
                    return ErrorType.RATE_LIMIT_ERROR
                elif status_code >= 500:
                    return ErrorType.SERVICE_UNAVAILABLE
        
        return ErrorType.UNKNOWN_ERROR
    
    def is_retryable(self, exception: Exception, config: Optional[RetryConfig] = None) -> bool:
        """判断错误是否可重试"""
        config = config or self.default_config
        
        # 检查异常类型
        for exc_type in config.retryable_exceptions:
            if isinstance(exception, exc_type):
                return True
        
        # 检查错误类型
        error_type = self.classify_error(exception)
        if error_type in config.retryable_errors:
            return True
        
        # 默认可重试的网络相关错误
        default_retryable_errors = [
            ErrorType.NETWORK_ERROR,
            ErrorType.TIMEOUT_ERROR,
            ErrorType.CONNECTION_ERROR,
            ErrorType.SERVICE_UNAVAILABLE,
            ErrorType.RATE_LIMIT_ERROR
        ]
        
        return error_type in default_retryable_errors
    
    def calculate_delay(self, attempt: int, config: Optional[RetryConfig] = None) -> float:
        """计算重试延迟"""
        config = config or self.default_config
        
        # 指数退避
        delay = config.base_delay * (config.backoff_factor ** attempt)
        
        # 限制最大延迟
        delay = min(delay, config.max_delay)
        
        # 添加随机抖动
        if config.jitter:
            import random
            jitter_range = delay * 0.1
            delay += random.uniform(-jitter_range, jitter_range)
        
        return max(0, delay)
    
    @profile_function
    def execute_with_retry(self, 
                          func: Callable,
                          *args,
                          retry_config: Optional[RetryConfig] = None,
                          operation_name: str = "operation",
                          **kwargs) -> Any:
        """执行函数并处理重试"""
        retry_config = retry_config or self.default_config
        last_exception = None
        
        for attempt in range(retry_config.max_attempts + 1):
            try:
                start_time = time.perf_counter()
                result = func(*args, **kwargs)
                execution_time = time.perf_counter() - start_time
                
                # 记录成功
                self._record_retry_stats(operation_name, True, 0, execution_time)
                
                if attempt > 0:
                    self.logger.info(
                        f"{operation_name} 在第 {attempt + 1} 次尝试后成功",
                        attempt=attempt + 1,
                        execution_time=execution_time
                    )
                
                return result
                
            except Exception as e:
                last_exception = e
                execution_time = time.perf_counter() - start_time
                
                # 记录失败
                self._record_retry_stats(operation_name, False, attempt, execution_time)
                
                # 检查是否应该重试
                if attempt >= retry_config.max_attempts:
                    break
                
                if not self.is_retryable(e, retry_config):
                    self.logger.info(
                        f"{operation_name} 错误不可重试，提前结束",
                        exception=str(e),
                        attempt=attempt + 1
                    )
                    break
                
                # 计算延迟并等待
                delay = self.calculate_delay(attempt, retry_config)
                self.logger.warning(
                    f"{operation_name} 失败，{delay:.2f}秒后重试 (尝试 {attempt + 1}/{retry_config.max_attempts + 1})",
                    exception=str(e),
                    attempt=attempt + 1,
                    max_attempts=retry_config.max_attempts + 1,
                    delay=delay
                )
                
                if isinstance(delay, (int, float)) and delay > 0:
                    time.sleep(delay)
        
        # 所有重试都失败了
        self.logger.error(
            f"{operation_name} 在 {retry_config.max_attempts + 1} 次尝试后仍然失败",
            exception=str(last_exception),
            total_attempts=retry_config.max_attempts + 1
        )
        
        raise last_exception
    
    def _record_retry_stats(self, operation_name: str, success: bool, 
                           attempt: int, execution_time: float):
        """记录重试统计"""
        stats = self.retry_stats[operation_name]
        stats['total_attempts'] += 1
        
        if success:
            stats['successful_retries'] += 1
        else:
            stats['failed_retries'] += 1
        
        stats['total_delay'] += 0  # 简化处理
        stats['avg_delay'] = stats['total_delay'] / stats['total_attempts']
    
    def get_retry_stats(self, operation_name: Optional[str] = None) -> Dict[str, Any]:
        """获取重试统计"""
        if operation_name:
            return dict(self.retry_stats.get(operation_name, {}))
        else:
            return dict(self.retry_stats)


class FailoverManager:
    """故障转移管理器"""
    
    def __init__(self):
        self.logger = get_logger('failover_manager')
        self.services: Dict[str, Dict[str, Any]] = {}
        self.circuit_breakers: Dict[str, CircuitBreaker] = {}
        self.failover_stats: Dict[str, Dict[str, Any]] = defaultdict(lambda: {
            'total_requests': 0,
            'failover_count': 0,
            'current_primary': None,
            'primary_failures': 0,
            'total_failover_time': 0.0
        })
    
    def register_service(self, 
                        service_name: str,
                        endpoints: List[str],
                        health_check_func: Optional[Callable] = None,
                        circuit_breaker_config: Optional[Dict[str, Any]] = None):
        """注册服务"""
        self.services[service_name] = {
            'endpoints': endpoints,
            'primary': endpoints[0] if endpoints else None,
            'health_check_func': health_check_func,
            'current_endpoint_index': 0,
            'available_endpoints': set(endpoints)
        }
        
        # 创建熔断器
        if circuit_breaker_config:
            self.circuit_breakers[service_name] = CircuitBreaker(
                name=service_name,
                **circuit_breaker_config
            )
        
        self.logger.info(f"服务 {service_name} 已注册，端点数量: {len(endpoints)}")
    
    def get_service_endpoint(self, service_name: str) -> Optional[str]:
        """获取服务端点"""
        if service_name not in self.services:
            return None
        
        service_info = self.services[service_name]
        available_endpoints = service_info['available_endpoints']
        
        if not available_endpoints:
            return None
        
        # 按优先级选择端点
        primary = service_info['primary']
        if primary and primary in available_endpoints:
            return primary
        
        # 选择第一个可用的端点
        endpoint = list(available_endpoints)[0]
        service_info['current_endpoint_index'] = service_info['available_endpoints'].index(endpoint)
        
        return endpoint
    
    def mark_endpoint_failed(self, service_name: str, endpoint: str):
        """标记端点失败"""
        if service_name not in self.services:
            return
        
        service_info = self.services[service_name]
        available_endpoints = service_info['available_endpoints']
        
        if endpoint in available_endpoints:
            available_endpoints.remove(endpoint)
            
            # 更新统计
            stats = self.failover_stats[service_name]
            stats['primary_failures'] += 1
            stats['failover_count'] += 1
            
            # 尝试故障转移到其他端点
            new_endpoint = self.get_service_endpoint(service_name)
            if new_endpoint != endpoint:
                stats['current_primary'] = new_endpoint
                self.logger.warning(
                    f"服务 {service_name} 故障转移到端点: {new_endpoint}",
                    failed_endpoint=endpoint,
                    new_endpoint=new_endpoint
                )
    
    def mark_endpoint_recovered(self, service_name: str, endpoint: str):
        """标记端点恢复"""
        if service_name not in self.services:
            return
        
        service_info = self.services[service_name]
        available_endpoints = service_info['available_endpoints']
        
        if endpoint not in available_endpoints:
            available_endpoints.add(endpoint)
            self.logger.info(f"服务 {service_name} 端点恢复: {endpoint}")
    
    def execute_with_failover(self, 
                             service_name: str,
                             func: Callable,
                             *args, 
                             use_circuit_breaker: bool = True,
                             **kwargs) -> Any:
        """执行带故障转移的函数"""
        if service_name not in self.services:
            return func(*args, **kwargs)
        
        service_info = self.services[service_name]
        last_exception = None
        
        # 尝试所有可用端点
        available_endpoints = list(service_info['available_endpoints'])
        if not available_endpoints:
            # 如果没有可用端点，尝试主端点
            available_endpoints = service_info['endpoints']
        
        for endpoint in available_endpoints:
            try:
                # 设置端点到上下文
                kwargs['_current_endpoint'] = endpoint
                
                if use_circuit_breaker and service_name in self.circuit_breakers:
                    # 使用熔断器
                    cb = self.circuit_breakers[service_name]
                    result = cb.call(func, *args, **kwargs)
                else:
                    result = func(*args, **kwargs)
                
                # 端点成功，标记为可用
                self.mark_endpoint_recovered(service_name, endpoint)
                return result
                
            except Exception as e:
                last_exception = e
                self.logger.warning(
                    f"端点 {endpoint} 执行失败",
                    service=service_name,
                    endpoint=endpoint,
                    error=str(e)
                )
                
                # 标记端点失败
                self.mark_endpoint_failed(service_name, endpoint)
                continue
        
        # 所有端点都失败了
        self.logger.error(f"服务 {service_name} 所有端点都失败")
        raise last_exception or Exception(f"服务 {service_name} 不可用")
    
    def check_service_health(self, service_name: str) -> Dict[str, Any]:
        """检查服务健康状态"""
        if service_name not in self.services:
            return {'status': 'unknown', 'message': 'Service not registered'}
        
        service_info = self.services[service_name]
        available_endpoints = service_info['available_endpoints']
        
        health_info = {
            'service_name': service_name,
            'total_endpoints': len(service_info['endpoints']),
            'available_endpoints': len(available_endpoints),
            'unavailable_endpoints': len(service_info['endpoints']) - len(available_endpoints),
            'current_primary': service_info.get('primary'),
            'available_list': list(available_endpoints),
            'status': 'healthy' if available_endpoints else 'unhealthy'
        }
        
        # 执行健康检查函数
        if service_info['health_check_func']:
            try:
                health_result = service_info['health_check_func'](service_name)
                health_info['health_check_result'] = health_result
            except Exception as e:
                health_info['health_check_error'] = str(e)
        
        return health_info
    
    def get_failover_stats(self, service_name: Optional[str] = None) -> Dict[str, Any]:
        """获取故障转移统计"""
        if service_name:
            return dict(self.failover_stats.get(service_name, {}))
        else:
            return dict(self.failover_stats)


class ErrorRecoveryManager:
    """错误恢复管理器"""
    
    def __init__(self):
        self.logger = get_logger('error_recovery')
        
        # 组件初始化
        self.retry_manager = RetryManager()
        self.failover_manager = FailoverManager()
        
        # 错误历史
        self.error_history: deque = deque(maxlen=1000)
        self.error_patterns: Dict[str, int] = defaultdict(int)
        
        # 错误恢复统计
        self.recovery_stats = {
            'total_errors': 0,
            'recovered_errors': 0,
            'unrecoverable_errors': 0,
            'average_recovery_time': 0.0
        }
        self.lock = threading.RLock()
    
    def create_error_info(self, 
                         exception: Exception,
                         context: Dict[str, Any] = None,
                         operation_name: str = "operation") -> ErrorInfo:
        """创建错误信息"""
        error_type = self.retry_manager.classify_error(exception)
        error_id = str(uuid.uuid4())
        
        error_info = ErrorInfo(
            error_id=error_id,
            error_type=error_type,
            message=str(exception),
            exception=exception,
            timestamp=datetime.now(),
            context=context or {},
            stack_trace=traceback.format_exc(),
            recoverable=self.retry_manager.is_retryable(exception)
        )
        
        # 生成恢复建议
        error_info.recovery_suggestions = self._generate_recovery_suggestions(error_info)
        
        return error_info
    
    def _generate_recovery_suggestions(self, error_info: ErrorInfo) -> List[str]:
        """生成恢复建议"""
        suggestions = []
        
        error_type = error_info.error_type
        
        if error_type == ErrorType.NETWORK_ERROR:
            suggestions.extend([
                "检查网络连接",
                "验证服务器地址和端口",
                "考虑使用故障转移机制"
            ])
        elif error_type == ErrorType.TIMEOUT_ERROR:
            suggestions.extend([
                "增加超时时间",
                "优化网络延迟",
                "检查服务器响应性能"
            ])
        elif error_type == ErrorType.CONNECTION_ERROR:
            suggestions.extend([
                "检查服务器是否运行",
                "验证防火墙设置",
                "尝试重新连接"
            ])
        elif error_type == ErrorType.AUTHENTICATION_ERROR:
            suggestions.extend([
                "验证认证凭据",
                "检查令牌是否过期",
                "刷新认证令牌"
            ])
        elif error_type == ErrorType.RATE_LIMIT_ERROR:
            suggestions.extend([
                "实施请求速率限制",
                "增加重试延迟",
                "使用队列管理请求"
            ])
        elif error_type == ErrorType.SERVICE_UNAVAILABLE:
            suggestions.extend([
                "检查服务状态",
                "使用故障转移",
                "等待服务恢复"
            ])
        
        return suggestions
    
    def execute_with_recovery(self,
                             func: Callable,
                             *args,
                             operation_name: str = "operation",
                             context: Dict[str, Any] = None,
                             retry_config: Optional[RetryConfig] = None,
                             use_failover: bool = False,
                             service_name: Optional[str] = None,
                             **kwargs) -> Any:
        """执行函数并处理错误恢复"""
        error_info = None
        start_time = time.time()
        
        try:
            # 优先使用故障转移
            if use_failover and service_name:
                result = self.failover_manager.execute_with_failover(
                    service_name, func, *args, **kwargs
                )
            else:
                # 使用重试机制
                result = self.retry_manager.execute_with_retry(
                    func, *args, retry_config=retry_config, 
                    operation_name=operation_name, **kwargs
                )
            
            # 记录成功恢复
            with self.lock:
                self.recovery_stats['total_errors'] += 1
                self.recovery_stats['recovered_errors'] += 1
            
            return result
            
        except Exception as e:
            # 创建错误信息
            error_info = self.create_error_info(e, context, operation_name)
            
            # 记录错误历史
            with self.lock:
                self.error_history.append(error_info)
                error_key = f"{error_info.error_type.value}:{error_info.message[:100]}"
                self.error_patterns[error_key] += 1
                self.recovery_stats['total_errors'] += 1
                self.recovery_stats['unrecoverable_errors'] += 1
            
            # 计算恢复时间
            recovery_time = time.time() - start_time
            self._update_recovery_time(recovery_time)
            
            # 记录错误日志
            self.logger.error(
                f"错误恢复失败: {operation_name}",
                error_id=error_info.error_id,
                error_type=error_info.error_type.value,
                error_message=error_info.message,
                recoverable=error_info.recoverable,
                recovery_suggestions=error_info.recovery_suggestions,
                recovery_time=recovery_time
            )
            
            raise e
    
    def _update_recovery_time(self, recovery_time: float):
        """更新平均恢复时间"""
        stats = self.recovery_stats
        current_avg = stats['average_recovery_time']
        total_errors = stats['total_errors']
        
        if total_errors == 1:
            stats['average_recovery_time'] = recovery_time
        else:
            # 移动平均
            new_avg = ((current_avg * (total_errors - 1)) + recovery_time) / total_errors
            stats['average_recovery_time'] = new_avg
    
    def get_error_patterns(self, limit: int = 10) -> List[Tuple[str, int]]:
        """获取错误模式统计"""
        with self.lock:
            patterns = sorted(self.error_patterns.items(), key=lambda x: x[1], reverse=True)
            return patterns[:limit]
    
    def get_recovery_stats(self) -> Dict[str, Any]:
        """获取恢复统计"""
        with self.lock:
            return {
                **self.recovery_stats,
                'error_patterns': dict(self.get_error_patterns(5)),
                'total_errors_recorded': len(self.error_history),
                'recent_errors': [
                    {
                        'error_id': error.error_id,
                        'error_type': error.error_type.value,
                        'message': error.message[:100],
                        'timestamp': error.timestamp.isoformat(),
                        'recoverable': error.recoverable
                    }
                    for error in list(self.error_history)[-10:]
                ]
            }
    
    def register_service_for_failover(self,
                                     service_name: str,
                                     endpoints: List[str],
                                     health_check_func: Optional[Callable] = None):
        """注册故障转移服务"""
        self.failover_manager.register_service(
            service_name, endpoints, health_check_func
        )
    
    def generate_error_report(self, output_path: str):
        """生成错误报告"""
        report = {
            'generated_at': datetime.now().isoformat(),
            'recovery_stats': self.get_recovery_stats(),
            'error_patterns': self.get_error_patterns(20),
            'retry_stats': self.retry_manager.get_retry_stats(),
            'failover_stats': self.failover_manager.get_failover_stats()
        }
        
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=2, default=str)
        
        self.logger.info(f"错误报告已生成: {output_path}")


# 全局错误恢复管理器实例
_error_recovery_manager: Optional[ErrorRecoveryManager] = None
_recovery_lock = threading.Lock()


def get_error_recovery_manager() -> ErrorRecoveryManager:
    """获取错误恢复管理器实例"""
    global _error_recovery_manager
    
    with _recovery_lock:
        if _error_recovery_manager is None:
            _error_recovery_manager = ErrorRecoveryManager()
        return _error_recovery_manager


@profile_function
def execute_with_error_recovery(func: Callable, *args, **kwargs) -> Any:
    """执行函数并处理错误的便利函数"""
    recovery_manager = get_error_recovery_manager()
    
    # 从kwargs中提取恢复相关参数
    operation_name = kwargs.pop('operation_name', f"{func.__module__}.{func.__name__}")
    context = kwargs.pop('context', {})
    retry_config = kwargs.pop('retry_config', None)
    use_failover = kwargs.pop('use_failover', False)
    service_name = kwargs.pop('service_name', None)
    
    return recovery_manager.execute_with_recovery(
        func, *args,
        operation_name=operation_name,
        context=context,
        retry_config=retry_config,
        use_failover=use_failover,
        service_name=service_name,
        **kwargs
    )


if __name__ == "__main__":
    import random
    
    # 测试重试机制
    def test_retry_function(failure_rate: float = 0.7):
        """测试重试的函数"""
        if random.random() < failure_rate:
            raise ConnectionError("模拟网络连接失败")
        return "成功"
    
    # 测试故障转移
    def test_failover_function(endpoint):
        """测试故障转移的函数"""
        if "bad" in endpoint:
            raise ConnectionError("端点不可用")
        return f"端点 {endpoint} 响应成功"
    
    def test_error_recovery():
        """测试错误恢复机制"""
        recovery_manager = get_error_recovery_manager()
        
        print("1. 测试重试机制...")
        
        # 配置重试
        retry_config = RetryConfig(
            max_attempts=3,
            base_delay=0.5,
            retryable_exceptions=[ConnectionError]
        )
        
        try:
            result = recovery_manager.execute_with_recovery(
                test_retry_function,
                retry_config=retry_config,
                operation_name="test_retry",
                context={'test_param': 'value'}
            )
            print(f"重试测试成功: {result}")
        except Exception as e:
            print(f"重试测试失败: {e}")
        
        print("\n2. 测试故障转移...")
        
        # 注册服务
        recovery_manager.register_service_for_failover(
            "test_service",
            ["good_endpoint_1", "good_endpoint_2", "bad_endpoint"],
            health_check_func=lambda name: True
        )
        
        try:
            result = recovery_manager.execute_with_recovery(
                test_failover_function,
                use_failover=True,
                service_name="test_service",
                operation_name="test_failover"
            )
            print(f"故障转移测试成功: {result}")
        except Exception as e:
            print(f"故障转移测试失败: {e}")
        
        print("\n3. 错误统计...")
        
        stats = recovery_manager.get_recovery_stats()
        print(f"恢复统计: {json.dumps(stats, indent=2, default=str)}")
        
        print("\n4. 错误模式...")
        
        patterns = recovery_manager.get_error_patterns()
        print(f"错误模式: {patterns}")
        
        # 生成报告
        recovery_manager.generate_error_report("error_recovery_report.json")
        print("\n错误报告已生成: error_recovery_report.json")
    
    # 运行测试
    print("错误恢复机制测试")
    print("=" * 50)
    test_error_recovery()