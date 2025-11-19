"""
网络连接优化模块
提供连接池、超时处理、重试机制、网络监控等功能
"""

import asyncio
import time
import random
import logging
import threading
import weakref
from typing import Dict, Any, Optional, Callable, List, Union, Tuple
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from contextlib import asynccontextmanager, contextmanager
from urllib.parse import urlparse
import aiohttp
import requests
from requests.adapters import HTTPAdapter
from requests.packages.urllib3.util.retry import Retry
from requests.exceptions import (
    RequestException, ConnectTimeout, ReadTimeout, 
    ConnectionError as RequestsConnectionError, HTTPError
)

from .logger import get_logger


@dataclass
class NetworkMetrics:
    """网络指标数据"""
    timestamp: datetime
    total_requests: int
    successful_requests: int
    failed_requests: int
    average_response_time: float
    total_bytes_sent: int
    total_bytes_received: int
    active_connections: int
    connection_pool_size: int
    connection_errors: int
    timeout_errors: int
    retry_count: int


@dataclass
class ConnectionConfig:
    """连接配置"""
    max_connections: int = 100
    max_connections_per_host: int = 50
    connection_timeout: float = 30.0
    read_timeout: float = 60.0
    total_timeout: float = 120.0
    retry_attempts: int = 3
    retry_backoff_factor: float = 1.0
    retry_status_forcelist: List[int] = field(default_factory=lambda: [500, 502, 503, 504])
    keepalive_timeout: float = 30.0
    enable_connection_pooling: bool = True
    enable_retry_mechanism: bool = True
    enable_timeout_handling: bool = True


class ConnectionPool:
    """连接池管理"""
    
    def __init__(self, config: ConnectionConfig):
        self.config = config
        self.logger = get_logger('connection_pool')
        
        # 连接池存储
        self._pools: Dict[str, aiohttp.TCPConnector] = {}
        self._pool_locks: Dict[str, threading.Lock] = {}
        self._pool_usage: Dict[str, int] = {}
        
        # 统计数据
        self._total_connections_created = 0
        self._total_connections_reused = 0
        self._connection_errors = 0
        self._timeout_errors = 0
        
        self.logger.info("连接池初始化完成")
    
    def get_pool(self, host: str) -> aiohttp.TCPConnector:
        """获取指定主机的连接池"""
        if host not in self._pool_locks:
            self._pool_locks[host] = threading.Lock()
        
        with self._pool_locks[host]:
            if host not in self._pools:
                connector = aiohttp.TCPConnector(
                    limit=self.config.max_connections_per_host,
                    limit_per_host=self.config.max_connections_per_host,
                    ttl_dns_cache=300,
                    use_dns_cache=True,
                    keepalive_timeout=self.config.keepalive_timeout,
                    enable_cleanup_closed=True
                )
                
                self._pools[host] = connector
                self._pool_usage[host] = 0
                self._total_connections_created += 1
                
                self.logger.debug(f"为主机创建新连接池: {host}")
            
            self._pool_usage[host] += 1
            return self._pools[host]
    
    def get_pool_usage(self) -> Dict[str, int]:
        """获取连接池使用统计"""
        return self._pool_usage.copy()
    
    def get_connection_stats(self) -> Dict[str, Any]:
        """获取连接统计"""
        return {
            'total_pools': len(self._pools),
            'total_connections_created': self._total_connections_created,
            'total_connections_reused': self._total_connections_reused,
            'connection_errors': self._connection_errors,
            'timeout_errors': self._timeout_errors,
            'pool_usage': self._pool_usage.copy()
        }
    
    def cleanup(self):
        """清理所有连接池"""
        for host, connector in self._pools.items():
            try:
                connector.close()
                self.logger.debug(f"已关闭连接池: {host}")
            except Exception as e:
                self.logger.warning(f"关闭连接池失败 {host}: {e}")
        
        self._pools.clear()
        self._pool_usage.clear()
        self.logger.info("所有连接池已清理")


class RetryManager:
    """重试管理器"""
    
    def __init__(self, config: ConnectionConfig):
        self.config = config
        self.logger = get_logger('retry_manager')
        
        # 重试策略配置
        self.retry_config = {
            'total': config.retry_attempts,
            'read': config.retry_attempts,
            'connect': config.retry_attempts,
            'backoff_factor': config.retry_backoff_factor,
            'status_forcelist': config.retry_status_forcelist,
            'allowed_methods': ['GET', 'POST', 'PUT', 'DELETE', 'PATCH']
        }
        
        # 统计数据
        self._retry_attempts = 0
        self._successful_retries = 0
        self._failed_retries = 0
    
    def should_retry(self, exception: Exception, attempt: int) -> bool:
        """判断是否应该重试"""
        if attempt >= self.config.retry_attempts:
            return False
        
        # 网络相关异常应该重试
        retry_exceptions = (
            ConnectTimeout, ReadTimeout, RequestsConnectionError,
            ConnectionError, OSError
        )
        
        # HTTP状态码错误应该重试（某些状态码）
        if isinstance(exception, HTTPError):
            response = getattr(exception, 'response', None)
            if response and response.status_code in [429, 500, 502, 503, 504]:
                return True
        
        # 其他网络异常
        if isinstance(exception, retry_exceptions):
            return True
        
        return False
    
    def get_retry_delay(self, attempt: int, exception: Exception) -> float:
        """计算重试延迟"""
        # 指数退避策略
        base_delay = self.config.retry_backoff_factor * (2 ** attempt)
        
        # 添加随机抖动，避免雪崩效应
        jitter = random.uniform(0.1, 0.9)
        
        # 对于特定异常的额外延迟
        if isinstance(exception, (ConnectTimeout, ReadTimeout)):
            return base_delay + jitter * 2
        elif isinstance(exception, RequestsConnectionError):
            return base_delay + jitter * 1.5
        
        return base_delay + jitter
    
    async def execute_with_retry(self, coro_func: Callable, *args, **kwargs) -> Any:
        """执行异步操作并处理重试"""
        last_exception = None
        
        for attempt in range(self.config.retry_attempts + 1):
            try:
                return await coro_func(*args, **kwargs)
            except Exception as e:
                last_exception = e
                self._retry_attempts += 1
                
                if not self.should_retry(e, attempt):
                    break
                
                if attempt < self.config.retry_attempts:
                    delay = self.get_retry_delay(attempt, e)
                    self.logger.warning(
                        f"操作失败，{delay:.2f}秒后重试 (尝试 {attempt + 1}/{self.config.retry_attempts})",
                        attempt=attempt + 1,
                        max_attempts=self.config.retry_attempts,
                        delay=delay,
                        exception=str(e)
                    )
                    await asyncio.sleep(delay)
        
        # 所有重试都失败了
        self._failed_retries += 1
        self.logger.error(f"操作重试 {self.config.retry_attempts} 次后仍然失败")
        raise last_exception
    
    def execute_with_retry_sync(self, func: Callable, *args, **kwargs) -> Any:
        """执行同步操作并处理重试"""
        last_exception = None
        
        for attempt in range(self.config.retry_attempts + 1):
            try:
                return func(*args, **kwargs)
            except Exception as e:
                last_exception = e
                self._retry_attempts += 1
                
                if not self.should_retry(e, attempt):
                    break
                
                if attempt < self.config.retry_attempts:
                    delay = self.get_retry_delay(attempt, e)
                    self.logger.warning(
                        f"操作失败，{delay:.2f}秒后重试 (尝试 {attempt + 1}/{self.config.retry_attempts})",
                        attempt=attempt + 1,
                        max_attempts=self.config.retry_attempts,
                        delay=delay,
                        exception=str(e)
                    )
                    time.sleep(delay)
        
        # 所有重试都失败了
        self._failed_retries += 1
        self.logger.error(f"操作重试 {self.config.retry_attempts} 次后仍然失败")
        raise last_exception
    
    def get_retry_stats(self) -> Dict[str, Any]:
        """获取重试统计"""
        return {
            'retry_attempts': self._retry_attempts,
            'successful_retries': self._successful_retries,
            'failed_retries': self._failed_retries,
            'success_rate': self._successful_retries / self._retry_attempts if self._retry_attempts > 0 else 0
        }


class NetworkOptimizer:
    """网络优化器主类"""
    
    def __init__(self, config: Optional[ConnectionConfig] = None):
        self.config = config or ConnectionConfig()
        self.logger = get_logger('network_optimizer')
        
        # 组件初始化
        self.connection_pool = ConnectionPool(self.config)
        self.retry_manager = RetryManager(self.config)
        
        # 会话管理
        self._session: Optional[aiohttp.ClientSession] = None
        self._requests_session: Optional[requests.Session] = None
        self._session_lock = threading.Lock()
        
        # 网络指标
        self._network_metrics = NetworkMetrics(
            timestamp=datetime.now(),
            total_requests=0,
            successful_requests=0,
            failed_requests=0,
            average_response_time=0.0,
            total_bytes_sent=0,
            total_bytes_received=0,
            active_connections=0,
            connection_pool_size=0,
            connection_errors=0,
            timeout_errors=0,
            retry_count=0
        )
        
        self._metrics_lock = threading.Lock()
        self._response_times = []
        
        self.logger.info("网络优化器初始化完成")
    
    def get_async_session(self) -> aiohttp.ClientSession:
        """获取异步HTTP会话"""
        with self._session_lock:
            if self._session is None or self._session.closed:
                # 创建超时配置
                timeout = aiohttp.ClientTimeout(
                    total=self.config.total_timeout,
                    connect=self.config.connection_timeout,
                    sock_read=self.config.read_timeout
                )
                
                # 创建连接器
                connector = self.connection_pool.get_pool("default")
                
                # 创建会话
                self._session = aiohttp.ClientSession(
                    connector=connector,
                    timeout=timeout,
                    headers={'User-Agent': 'Outlook-Calendar-Sync/1.0'}
                )
                
                self.logger.debug("创建新的异步HTTP会话")
            
            return self._session
    
    def get_sync_session(self) -> requests.Session:
        """获取同步HTTP会话"""
        with self._session_lock:
            if self._requests_session is None:
                # 创建会话
                session = requests.Session()
                
                # 配置重试策略
                if self.config.enable_retry_mechanism:
                    retry_strategy = Retry(**self.retry_manager.retry_config)
                    adapter = HTTPAdapter(max_retries=retry_strategy)
                    session.mount("http://", adapter)
                    session.mount("https://", adapter)
                
                # 设置默认超时
                session.request = self._wrap_request_with_timeout(session.request)
                
                self._requests_session = session
                self.logger.debug("创建新的同步HTTP会话")
            
            return self._requests_session
    
    def _wrap_request_with_timeout(self, original_request):
        """包装请求方法以添加超时处理"""
        def request_with_timeout(method, url, **kwargs):
            # 设置默认超时
            if 'timeout' not in kwargs:
                kwargs['timeout'] = (self.config.connection_timeout, self.config.read_timeout)
            
            return original_request(method, url, **kwargs)
        
        return request_with_timeout
    
    @asynccontextmanager
    async def async_request(self):
        """异步请求上下文管理器"""
        session = self.get_async_session()
        try:
            yield session
        finally:
            # 不在这里关闭会话，让会话保持复用
            pass
    
    @contextmanager
    def sync_request(self):
        """同步请求上下文管理器"""
        session = self.get_sync_session()
        try:
            yield session
        finally:
            # 不在这里关闭会话，让会话保持复用
            pass
    
    async def make_async_request(self, method: str, url: str, **kwargs) -> aiohttp.ClientResponse:
        """发起异步HTTP请求"""
        start_time = time.perf_counter()
        
        async with self.async_request() as session:
            # 计算重试包装函数
            async def request_func():
                return await session.request(method, url, **kwargs)
            
            try:
                # 执行重试逻辑
                response = await self.retry_manager.execute_with_retry(request_func)
                
                # 更新指标
                self._update_success_metrics(start_time, len(response.content) if response.content else 0)
                
                return response
                
            except Exception as e:
                # 更新失败指标
                self._update_failure_metrics(start_time, e)
                raise
    
    def make_sync_request(self, method: str, url: str, **kwargs) -> requests.Response:
        """发起同步HTTP请求"""
        start_time = time.perf_counter()
        
        with self.sync_request() as session:
            # 计算重试包装函数
            def request_func():
                return session.request(method, url, **kwargs)
            
            try:
                # 执行重试逻辑
                response = self.retry_manager.execute_with_retry_sync(request_func)
                
                # 更新指标
                self._update_success_metrics(start_time, len(response.content) if response.content else 0)
                
                return response
                
            except Exception as e:
                # 更新失败指标
                self._update_failure_metrics(start_time, e)
                raise
    
    def _update_success_metrics(self, start_time: float, content_length: int):
        """更新成功请求指标"""
        with self._metrics_lock:
            response_time = time.perf_counter() - start_time
            
            self._response_times.append(response_time)
            if len(self._response_times) > 100:  # 保持最近100次请求的时间
                self._response_times.pop(0)
            
            # 更新网络指标
            self._network_metrics.timestamp = datetime.now()
            self._network_metrics.total_requests += 1
            self._network_metrics.successful_requests += 1
            self._network_metrics.average_response_time = sum(self._response_times) / len(self._response_times)
            self._network_metrics.total_bytes_received += content_length
            self._network_metrics.active_connections = len(self.connection_pool.get_pool_usage())
    
    def _update_failure_metrics(self, start_time: float, exception: Exception):
        """更新失败请求指标"""
        with self._metrics_lock:
            self._network_metrics.timestamp = datetime.now()
            self._network_metrics.total_requests += 1
            self._network_metrics.failed_requests += 1
            
            if isinstance(exception, (ConnectTimeout, ReadTimeout)):
                self._network_metrics.timeout_errors += 1
            elif isinstance(exception, (RequestsConnectionError, ConnectionError)):
                self._network_metrics.connection_errors += 1
    
    def get_network_metrics(self) -> NetworkMetrics:
        """获取网络指标"""
        with self._metrics_lock:
            # 更新当前活跃连接数
            self._network_metrics.active_connections = sum(
                self.connection_pool.get_pool_usage().values()
            )
            self._network_metrics.connection_pool_size = len(self.connection_pool._pools)
            
            return self._network_metrics
    
    def get_performance_summary(self) -> Dict[str, Any]:
        """获取网络性能摘要"""
        metrics = self.get_network_metrics()
        retry_stats = self.retry_manager.get_retry_stats()
        connection_stats = self.connection_pool.get_connection_stats()
        
        return {
            'timestamp': datetime.now().isoformat(),
            'requests': {
                'total': metrics.total_requests,
                'successful': metrics.successful_requests,
                'failed': metrics.failed_requests,
                'success_rate': metrics.successful_requests / metrics.total_requests if metrics.total_requests > 0 else 0,
                'average_response_time_ms': metrics.average_response_time * 1000
            },
            'network': {
                'bytes_sent': metrics.total_bytes_sent,
                'bytes_received': metrics.total_bytes_received,
                'active_connections': metrics.active_connections
            },
            'retry': retry_stats,
            'connection_pool': connection_stats,
            'errors': {
                'connection_errors': metrics.connection_errors,
                'timeout_errors': metrics.timeout_errors
            }
        }
    
    def close(self):
        """关闭网络优化器"""
        # 关闭会话
        if self._session and not self._session.closed:
            asyncio.create_task(self._session.close())
        
        if self._requests_session:
            self._requests_session.close()
        
        # 清理连接池
        self.connection_pool.cleanup()
        
        self.logger.info("网络优化器已关闭")


class NetworkMonitor:
    """网络监控器"""
    
    def __init__(self, optimizer: NetworkOptimizer):
        self.optimizer = optimizer
        self.logger = get_logger('network_monitor')
        self._monitoring = False
        self._monitor_thread = None
        self._callbacks: List[Callable] = []
    
    def start_monitoring(self, interval: float = 30.0):
        """开始网络监控"""
        if self._monitoring:
            return
        
        self._monitoring = True
        self._monitor_thread = threading.Thread(
            target=self._monitor_loop, 
            args=(interval,), 
            daemon=True
        )
        self._monitor_thread.start()
        
        self.logger.info(f"网络监控已启动，间隔: {interval}秒")
    
    def stop_monitoring(self):
        """停止网络监控"""
        self._monitoring = False
        
        if self._monitor_thread and self._monitor_thread.is_alive():
            self._monitor_thread.join(timeout=5.0)
        
        self.logger.info("网络监控已停止")
    
    def _monitor_loop(self, interval: float):
        """监控循环"""
        while self._monitoring:
            try:
                # 获取网络指标
                metrics = self.optimizer.get_network_metrics()
                
                # 检查网络状态
                self._check_network_health(metrics)
                
                # 调用回调函数
                for callback in self._callbacks:
                    try:
                        callback(metrics)
                    except Exception as e:
                        self.logger.error(f"网络监控回调失败: {e}")
                
                time.sleep(interval)
                
            except Exception as e:
                self.logger.error(f"网络监控异常: {e}")
                time.sleep(interval)
    
    def _check_network_health(self, metrics: NetworkMetrics):
        """检查网络健康状态"""
        # 检查失败率
        if metrics.total_requests > 0:
            failure_rate = metrics.failed_requests / metrics.total_requests
            if failure_rate > 0.1:  # 失败率超过10%
                self.logger.warning(
                    f"网络请求失败率过高: {failure_rate:.1%}",
                    failure_rate=failure_rate,
                    failed_requests=metrics.failed_requests,
                    total_requests=metrics.total_requests
                )
        
        # 检查响应时间
        if metrics.average_response_time > 5.0:  # 平均响应时间超过5秒
            self.logger.warning(
                f"网络响应时间过长: {metrics.average_response_time:.2f}秒",
                average_response_time=metrics.average_response_time
            )
        
        # 检查连接错误
        if metrics.connection_errors > 10:  # 连接错误超过10次
            self.logger.warning(
                f"连接错误次数过多: {metrics.connection_errors}",
                connection_errors=metrics.connection_errors
            )
    
    def add_callback(self, callback: Callable[[NetworkMetrics], None]):
        """添加监控回调函数"""
        self._callbacks.append(callback)


# 全局网络优化器实例
_network_optimizer: Optional[NetworkOptimizer] = None
_network_monitor: Optional[NetworkMonitor] = None
_network_lock = threading.Lock()


def get_network_optimizer(config: Optional[ConnectionConfig] = None) -> NetworkOptimizer:
    """获取网络优化器实例"""
    global _network_optimizer
    
    with _network_lock:
        if _network_optimizer is None:
            _network_optimizer = NetworkOptimizer(config)
        return _network_optimizer


def get_network_monitor() -> NetworkMonitor:
    """获取网络监控器实例"""
    global _network_monitor, _network_optimizer
    
    if _network_optimizer is None:
        _network_optimizer = get_network_optimizer()
    
    if _network_monitor is None:
        _network_monitor = NetworkMonitor(_network_optimizer)
    
    return _network_monitor


async def make_async_request(method: str, url: str, **kwargs) -> aiohttp.ClientResponse:
    """便利函数：发起异步请求"""
    optimizer = get_network_optimizer()
    return await optimizer.make_async_request(method, url, **kwargs)


def make_sync_request(method: str, url: str, **kwargs) -> requests.Response:
    """便利函数：发起同步请求"""
    optimizer = get_network_optimizer()
    return optimizer.make_sync_request(method, url, **kwargs)


def get_network_performance_summary() -> Dict[str, Any]:
    """便利函数：获取网络性能摘要"""
    optimizer = get_network_optimizer()
    return optimizer.get_performance_summary()


if __name__ == "__main__":
    import asyncio
    
    async def test_async_requests():
        """测试异步请求"""
        optimizer = get_network_optimizer(ConnectionConfig(
            max_connections=10,
            connection_timeout=10.0,
            retry_attempts=2
        ))
        
        try:
            # 测试GET请求
            print("测试异步GET请求...")
            response = await make_async_request('GET', 'https://httpbin.org/get')
            print(f"状态码: {response.status}")
            print(f"响应大小: {len(await response.read())} 字节")
            
            # 测试带重试的失败请求
            print("测试重试机制...")
            try:
                # 故意使用不存在的URL来测试重试
                await make_async_request('GET', 'https://nonexistent-domain-12345.com/')
            except Exception as e:
                print(f"预期的重试失败: {type(e).__name__}")
            
        finally:
            optimizer.close()
    
    def test_sync_requests():
        """测试同步请求"""
        optimizer = get_network_optimizer(ConnectionConfig(
            max_connections=10,
            connection_timeout=10.0,
            retry_attempts=2
        ))
        
        try:
            # 测试GET请求
            print("测试同步GET请求...")
            response = make_sync_request('GET', 'https://httpbin.org/get')
            print(f"状态码: {response.status_code}")
            print(f"响应大小: {len(response.content)} 字节")
            
        finally:
            optimizer.close()
    
    def test_network_monitoring():
        """测试网络监控"""
        optimizer = get_network_optimizer()
        monitor = get_network_monitor()
        
        def metrics_callback(metrics: NetworkMetrics):
            print(f"网络监控 - 请求数: {metrics.total_requests}, "
                  f"成功率: {metrics.successful_requests}/{metrics.total_requests}")
        
        monitor.add_callback(metrics_callback)
        monitor.start_monitoring(5.0)
        
        try:
            # 运行一段时间
            time.sleep(15)
            
            # 获取性能摘要
            summary = get_network_performance_summary()
            print("网络性能摘要:")
            print(json.dumps(summary, indent=2, default=str))
            
        finally:
            monitor.stop_monitoring()
            optimizer.close()
    
    # 运行测试
    print("网络优化器测试")
    print("=" * 50)
    
    # 测试同步请求
    print("\n1. 测试同步请求:")
    test_sync_requests()
    
    # 测试异步请求
    print("\n2. 测试异步请求:")
    asyncio.run(test_async_requests())
    
    # 测试网络监控
    print("\n3. 测试网络监控:")
    test_network_monitoring()
    
    print("\n网络优化器测试完成")