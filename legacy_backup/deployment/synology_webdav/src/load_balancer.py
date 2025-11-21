#!/usr/bin/env python3
"""
负载均衡器模块 - 提供多种负载均衡策略
支持健康检查、故障转移、动态扩缩容等功能
"""

import asyncio
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Optional, Tuple, Any
from urllib.parse import urlparse

import aiohttp
from rich.console import Console

from .utils.logger import get_logger
from .utils.exceptions import LoadBalancerError


class BackendStatus(Enum):
    """后端服务器状态"""
    HEALTHY = "healthy"
    UNHEALTHY = "unhealthy"
    MAINTENANCE = "maintenance"
    UNKNOWN = "unknown"


class LoadBalanceStrategy(Enum):
    """负载均衡策略"""
    ROUND_ROBIN = "round_robin"
    LEAST_CONNECTIONS = "least_connections"
    WEIGHTED_ROUND_ROBIN = "weighted_round_robin"
    IP_HASH = "ip_hash"
    RANDOM = "random"
    FASTEST_RESPONSE = "fastest_response"


@dataclass
class BackendServer:
    """后端服务器"""
    id: str
    url: str
    weight: int = 1
    status: BackendStatus = BackendStatus.UNKNOWN
    current_connections: int = 0
    total_requests: int = 0
    failed_requests: int = 0
    avg_response_time: float = 0.0
    last_health_check: Optional[float] = None
    created_at: float = None
    updated_at: float = None
    
    def __post_init__(self):
        current_time = time.time()
        if self.created_at is None:
            self.created_at = current_time
        self.updated_at = current_time
        if self.status == BackendStatus.UNKNOWN:
            self.status = BackendStatus.HEALTHY
    
    @property
    def health_score(self) -> float:
        """计算健康分数"""
        if self.status == BackendStatus.HEALTHY:
            success_rate = (self.total_requests - self.failed_requests) / max(self.total_requests, 1)
            health_score = success_rate * 0.7 + (1.0 - min(self.avg_response_time / 10.0, 1.0)) * 0.3
            return max(health_score, 0.1)
        else:
            return 0.0
    
    @property
    def is_healthy(self) -> bool:
        """是否健康"""
        return self.status == BackendStatus.HEALTHY
    
    def update_stats(self, response_time: float, success: bool):
        """更新统计信息"""
        self.total_requests += 1
        if not success:
            self.failed_requests += 1
        
        # 更新平均响应时间 (指数移动平均)
        alpha = 0.1
        self.avg_response_time = (alpha * response_time + 
                                (1 - alpha) * self.avg_response_time)
        
        self.updated_at = time.time()


class LoadBalancingStrategy(ABC):
    """负载均衡策略抽象类"""
    
    def __init__(self, backends: List[BackendServer]):
        self.backends = backends
        self.current_index = 0
    
    @abstractmethod
    async def select_backend(self, request_context: Dict[str, Any]) -> Optional[BackendServer]:
        """选择后端服务器"""
        pass
    
    def get_healthy_backends(self) -> List[BackendServer]:
        """获取健康的后端服务器"""
        return [backend for backend in self.backends if backend.is_healthy]


class RoundRobinStrategy(LoadBalancingStrategy):
    """轮询策略"""
    
    def __init__(self, backends: List[BackendServer]):
        super().__init__(backends)
    
    async def select_backend(self, request_context: Dict[str, Any]) -> Optional[BackendServer]:
        healthy_backends = self.get_healthy_backends()
        if not healthy_backends:
            return None
        
        backend = healthy_backends[self.current_index % len(healthy_backends)]
        self.current_index += 1
        return backend


class LeastConnectionsStrategy(LoadBalancingStrategy):
    """最少连接策略"""
    
    def __init__(self, backends: List[BackendServer]):
        super().__init__(backends)
    
    async def select_backend(self, request_context: Dict[str, Any]) -> Optional[BackendServer]:
        healthy_backends = self.get_healthy_backends()
        if not healthy_backends:
            return None
        
        # 选择连接数最少的服务器
        return min(healthy_backends, key=lambda b: b.current_connections)


class WeightedRoundRobinStrategy(LoadBalancingStrategy):
    """加权轮询策略"""
    
    def __init__(self, backends: List[BackendServer]):
        super().__init__(backends)
        self.current_weights = {backend.id: 0 for backend in backends}
    
    async def select_backend(self, request_context: Dict[str, Any]) -> Optional[BackendServer]:
        healthy_backends = self.get_healthy_backends()
        if not healthy_backends:
            return None
        
        total_weight = sum(backend.weight for backend in healthy_backends)
        
        # 更新权重
        for backend in healthy_backends:
            self.current_weights[backend.id] += backend.weight
        
        # 选择权重最高的服务器
        best_backend = max(healthy_backends, key=lambda b: self.current_weights[b.id])
        
        # 减少该服务器的权重
        self.current_weights[best_backend.id] -= total_weight
        
        return best_backend


class IPHashStrategy(LoadBalancingStrategy):
    """IP哈希策略"""
    
    def __init__(self, backends: List[BackendServer]):
        super().__init__(backends)
    
    async def select_backend(self, request_context: Dict[str, Any]) -> Optional[BackendServer]:
        healthy_backends = self.get_healthy_backends()
        if not healthy_backends:
            return None
        
        # 基于客户端IP哈希选择服务器
        client_ip = request_context.get('client_ip', '127.0.0.1')
        hash_value = hash(client_ip)
        
        backend_index = hash_value % len(healthy_backends)
        return healthy_backends[backend_index]


class RandomStrategy(LoadBalancingStrategy):
    """随机策略"""
    
    def __init__(self, backends: List[BackendServer]):
        super().__init__(backends)
    
    async def select_backend(self, request_context: Dict[str, Any]) -> Optional[BackendServer]:
        import random
        healthy_backends = self.get_healthy_backends()
        if not healthy_backends:
            return None
        
        return random.choice(healthy_backends)


class FastestResponseStrategy(LoadBalancingStrategy):
    """最快响应策略"""
    
    def __init__(self, backends: List[BackendServer]):
        super().__init__(backends)
    
    async def select_backend(self, request_context: Dict[str, Any]) -> Optional[BackendServer]:
        healthy_backends = self.get_healthy_backends()
        if not healthy_backends:
            return None
        
        # 选择平均响应时间最快的服务器
        return min(healthy_backends, key=lambda b: b.avg_response_time)


class HealthChecker:
    """健康检查器"""
    
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.logger = get_logger(__name__)
        self.check_interval = config.get('health_check_interval', 30)
        self.timeout = config.get('health_check_timeout', 5)
        self.max_failures = config.get('max_failures', 3)
        self.failure_threshold = config.get('failure_threshold', 0.5)
        
        self.backends: Dict[str, BackendServer] = {}
        self.failure_counts: Dict[str, int] = {}
    
    async def add_backend(self, backend: BackendServer):
        """添加后端服务器"""
        self.backends[backend.id] = backend
        self.failure_counts[backend.id] = 0
        self.logger.info(f"添加后端服务器: {backend.id} -> {backend.url}")
    
    async def remove_backend(self, backend_id: str):
        """移除后端服务器"""
        if backend_id in self.backends:
            del self.backends[backend_id]
        if backend_id in self.failure_counts:
            del self.failure_counts[backend_id]
        self.logger.info(f"移除后端服务器: {backend_id}")
    
    async def start_health_checks(self):
        """启动健康检查"""
        asyncio.create_task(self._health_check_loop())
        self.logger.info("健康检查已启动")
    
    async def _health_check_loop(self):
        """健康检查循环"""
        while True:
            try:
                for backend_id, backend in self.backends.items():
                    await self._check_backend_health(backend_id)
                
                await asyncio.sleep(self.check_interval)
                
            except Exception as e:
                self.logger.error(f"健康检查循环错误: {e}")
                await asyncio.sleep(self.check_interval)
    
    async def _check_backend_health(self, backend_id: str):
        """检查单个后端健康状态"""
        backend = self.backends.get(backend_id)
        if not backend:
            return
        
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=self.timeout)) as session:
                async with session.get(backend.url + '/health', ssl=False) as response:
                    if response.status == 200:
                        backend.status = BackendStatus.HEALTHY
                        backend.last_health_check = time.time()
                        self.failure_counts[backend_id] = 0
                    else:
                        await self._handle_backend_failure(backend_id)
                        
        except Exception as e:
            await self._handle_backend_failure(backend_id)
            self.logger.debug(f"健康检查失败 {backend_id}: {e}")
    
    async def _handle_backend_failure(self, backend_id: str):
        """处理后端失败"""
        self.failure_counts[backend_id] += 1
        backend = self.backends.get(backend_id)
        
        if self.failure_counts[backend_id] >= self.max_failures:
            backend.status = BackendStatus.UNHEALTHY
            self.logger.warning(f"后端服务器标记为不健康: {backend_id}")
    
    def get_healthy_backends(self) -> List[BackendServer]:
        """获取健康的后端服务器"""
        return [backend for backend in self.backends.values() if backend.is_healthy]
    
    def get_all_backends(self) -> List[BackendServer]:
        """获取所有后端服务器"""
        return list(self.backends.values())


class LoadBalancer:
    """负载均衡器主类"""
    
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.logger = get_logger(__name__)
        
        # 后端服务器列表
        self.backends: List[BackendServer] = []
        
        # 负载均衡策略
        self.strategy_name = config.get('strategy', 'round_robin')
        self.strategies = {
            LoadBalanceStrategy.ROUND_ROBIN: RoundRobinStrategy,
            LoadBalanceStrategy.LEAST_CONNECTIONS: LeastConnectionsStrategy,
            LoadBalanceStrategy.WEIGHTED_ROUND_ROBIN: WeightedRoundRobinStrategy,
            LoadBalanceStrategy.IP_HASH: IPHashStrategy,
            LoadBalanceStrategy.RANDOM: RandomStrategy,
            LoadBalanceStrategy.FASTEST_RESPONSE: FastestResponseStrategy
        }
        
        # 健康检查器
        self.health_checker = HealthChecker(config)
        
        # 统计信息
        self.stats = {
            'total_requests': 0,
            'successful_requests': 0,
            'failed_requests': 0,
            'avg_response_time': 0.0,
            'backend_stats': {}
        }
        
        self._request_times = []
    
    async def initialize(self):
        """初始化负载均衡器"""
        self.logger.info("初始化负载均衡器...")
        
        # 添加配置的后端服务器
        for backend_config in self.config.get('backends', []):
            backend = BackendServer(
                id=backend_config['id'],
                url=backend_config['url'],
                weight=backend_config.get('weight', 1)
            )
            await self.health_checker.add_backend(backend)
            self.backends.append(backend)
        
        # 启动健康检查
        await self.health_checker.start_health_checks()
        
        self.logger.info(f"负载均衡器初始化完成，策略: {self.strategy_name}")
    
    def get_strategy(self, request_context: Dict[str, Any]) -> LoadBalancingStrategy:
        """获取负载均衡策略"""
        strategy_class = self.strategies.get(LoadBalanceStrategy(self.strategy_name), RoundRobinStrategy)
        return strategy_class(self.backends)
    
    async def select_backend(self, request_context: Dict[str, Any]) -> Optional[BackendServer]:
        """选择后端服务器"""
        strategy = self.get_strategy(request_context)
        return await strategy.select_backend(request_context)
    
    async def forward_request(self, request_context: Dict[str, Any]) -> Tuple[Any, BackendServer]:
        """转发请求"""
        start_time = time.time()
        
        try:
            # 选择后端服务器
            backend = await self.select_backend(request_context)
            if not backend:
                raise LoadBalancerError("没有可用的后端服务器")
            
            # 增加连接计数
            backend.current_connections += 1
            
            try:
                # 记录请求开始
                self.stats['total_requests'] += 1
                
                # 转发请求 (这里需要根据具体需求实现)
                response = await self._send_to_backend(backend, request_context)
                
                # 更新统计信息
                response_time = time.time() - start_time
                backend.update_stats(response_time, True)
                
                self.stats['successful_requests'] += 1
                self._update_avg_response_time(response_time)
                
                return response, backend
                
            finally:
                # 减少连接计数
                backend.current_connections -= 1
                
        except Exception as e:
            # 更新失败统计
            response_time = time.time() - start_time
            if backend:
                backend.update_stats(response_time, False)
                backend.current_connections -= 1
            
            self.stats['failed_requests'] += 1
            self.logger.error(f"请求转发失败: {e}")
            raise
    
    async def _send_to_backend(self, backend: BackendServer, request_context: Dict[str, Any]) -> Any:
        """发送请求到后端服务器"""
        # 这里应该实现实际的网络请求逻辑
        # 简化实现，返回模拟响应
        await asyncio.sleep(0.1)  # 模拟网络延迟
        return {"status": "success", "backend": backend.id}
    
    def _update_avg_response_time(self, response_time: float):
        """更新平均响应时间"""
        self._request_times.append(response_time)
        if len(self._request_times) > 100:  # 保持最近100次请求的时间
            self._request_times.pop(0)
        
        self.stats['avg_response_time'] = sum(self._request_times) / len(self._request_times)
    
    async def get_backend_stats(self) -> Dict[str, Any]:
        """获取后端统计信息"""
        stats = {}
        for backend in self.backends:
            stats[backend.id] = {
                'url': backend.url,
                'status': backend.status.value,
                'weight': backend.weight,
                'connections': backend.current_connections,
                'total_requests': backend.total_requests,
                'failed_requests': backend.failed_requests,
                'avg_response_time': backend.avg_response_time,
                'success_rate': (backend.total_requests - backend.failed_requests) / max(backend.total_requests, 1),
                'health_score': backend.health_score,
                'last_health_check': backend.last_health_check
            }
        
        return stats
    
    async def get_stats(self) -> Dict[str, Any]:
        """获取负载均衡器统计信息"""
        success_rate = (self.stats['successful_requests'] - self.stats['failed_requests']) / max(self.stats['total_requests'], 1)
        
        return {
            'strategy': self.strategy_name,
            'total_backends': len(self.backends),
            'healthy_backends': len(self.health_checker.get_healthy_backends()),
            'total_requests': self.stats['total_requests'],
            'successful_requests': self.stats['successful_requests'],
            'failed_requests': self.stats['failed_requests'],
            'success_rate': success_rate,
            'avg_response_time': self.stats['avg_response_time'],
            'backend_stats': await self.get_backend_stats()
        }
    
    async def add_backend(self, backend_config: Dict[str, Any]):
        """添加后端服务器"""
        backend = BackendServer(
            id=backend_config['id'],
            url=backend_config['url'],
            weight=backend_config.get('weight', 1)
        )
        
        await self.health_checker.add_backend(backend)
        self.backends.append(backend)
        
        self.logger.info(f"动态添加后端服务器: {backend.id}")
    
    async def remove_backend(self, backend_id: str):
        """移除后端服务器"""
        await self.health_checker.remove_backend(backend_id)
        self.backends = [b for b in self.backends if b.id != backend_id]
        
        self.logger.info(f"动态移除后端服务器: {backend_id}")
    
    async def update_backend_weight(self, backend_id: str, weight: int):
        """更新后端服务器权重"""
        backend = next((b for b in self.backends if b.id == backend_id), None)
        if backend:
            backend.weight = weight
            self.logger.info(f"更新后端服务器权重: {backend_id} -> {weight}")
    
    async def health_check(self) -> bool:
        """健康检查"""
        try:
            healthy_backends = self.health_checker.get_healthy_backends()
            total_backends = len(self.backends)
            
            # 至少需要50%的后端服务器健康
            return len(healthy_backends) >= max(1, total_backends // 2)
            
        except Exception as e:
            self.logger.error(f"负载均衡器健康检查失败: {e}")
            return False
    
    async def shutdown(self):
        """关闭负载均衡器"""
        self.logger.info("关闭负载均衡器...")
        # 健康检查器会在应用关闭时自动停止
        self.logger.info("负载均衡器已关闭")


class AutoScaler:
    """自动扩缩容器"""
    
    def __init__(self, load_balancer: LoadBalancer, config: Dict[str, Any]):
        self.load_balancer = load_balancer
        self.config = config
        self.logger = get_logger(__name__)
        
        self.min_backends = config.get('min_backends', 1)
        self.max_backends = config.get('max_backends', 10)
        self.scale_up_threshold = config.get('scale_up_threshold', 80)  # CPU使用率
        self.scale_down_threshold = config.get('scale_down_threshold', 30)
        self.check_interval = config.get('scale_check_interval', 60)
    
    async def start_auto_scaling(self):
        """启动自动扩缩容"""
        asyncio.create_task(self._scaling_loop())
        self.logger.info("自动扩缩容已启动")
    
    async def _scaling_loop(self):
        """扩缩容循环"""
        while True:
            try:
                await asyncio.sleep(self.check_interval)
                
                # 获取系统负载指标
                load_metrics = await self._get_system_metrics()
                
                # 决策扩缩容
                if await self._should_scale_up(load_metrics):
                    await self._scale_up()
                elif await self._should_scale_down(load_metrics):
                    await self._scale_down()
                    
            except Exception as e:
                self.logger.error(f"自动扩缩容循环错误: {e}")
                await asyncio.sleep(self.check_interval)
    
    async def _get_system_metrics(self) -> Dict[str, float]:
        """获取系统负载指标"""
        # 这里应该实现真实的系统指标收集
        # 简化实现，返回模拟数据
        import random
        return {
            'cpu_usage': random.uniform(10, 90),
            'memory_usage': random.uniform(20, 80),
            'request_rate': random.uniform(10, 100),
            'response_time': random.uniform(0.1, 2.0)
        }
    
    async def _should_scale_up(self, metrics: Dict[str, float]) -> bool:
        """判断是否需要扩容"""
        current_backends = len(self.load_balancer.backends)
        
        if current_backends >= self.max_backends:
            return False
        
        # 基于多个指标判断
        high_load = (
            metrics['cpu_usage'] > self.scale_up_threshold or
            metrics['response_time'] > 1.0 or
            metrics['request_rate'] > 50
        )
        
        return high_load
    
    async def _should_scale_down(self, metrics: Dict[str, float]) -> bool:
        """判断是否需要缩容"""
        current_backends = len(self.load_balancer.backends)
        
        if current_backends <= self.min_backends:
            return False
        
        # 基于多个指标判断
        low_load = (
            metrics['cpu_usage'] < self.scale_down_threshold and
            metrics['response_time'] < 0.5 and
            metrics['request_rate'] < 20
        )
        
        return low_load
    
    async def _scale_up(self):
        """扩容"""
        # 这里应该调用云服务API或其他方式添加新的后端服务器
        self.logger.info("执行扩容操作")
    
    async def _scale_down(self):
        """缩容"""
        # 这里应该调用云服务API或其他方式移除后端服务器
        self.logger.info("执行缩容操作")