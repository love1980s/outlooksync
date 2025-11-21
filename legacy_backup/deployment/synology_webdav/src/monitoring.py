#!/usr/bin/env python3
"""
监控模块
收集系统指标、性能数据和业务指标
"""

import asyncio
import time
import psutil
import gc
from datetime import datetime, timedelta
from typing import Dict, Any, List
from collections import defaultdict, deque
from contextlib import asynccontextmanager

import aiohttp
from prometheus_client import (
    Counter, Histogram, Gauge, Summary, 
    generate_latest, CONTENT_TYPE_LATEST,
    CollectorRegistry, start_http_server
)

from .config import Settings


class MetricsCollector:
    """指标收集器"""
    
    def __init__(self, config: Settings):
        self.config = config
        self.process = psutil.Process()
        self.start_time = time.time()
        
        # 性能指标
        self.request_count = Counter(
            'webdav_requests_total',
            'Total WebDAV requests',
            ['method', 'endpoint', 'status_code']
        )
        
        self.request_duration = Histogram(
            'webdav_request_duration_seconds',
            'Request duration in seconds',
            ['method', 'endpoint'],
            buckets=(0.1, 0.25, 0.5, 0.75, 1.0, 2.5, 5.0, 7.5, 10.0, float('inf'))
        )
        
        self.active_connections = Gauge(
            'webdav_active_connections',
            'Number of active connections'
        )
        
        # 缓存指标
        self.cache_operations = Counter(
            'webdav_cache_operations_total',
            'Cache operations by type',
            ['operation', 'cache_level', 'result']
        )
        
        self.cache_hit_rate = Gauge(
            'webdav_cache_hit_rate',
            'Cache hit rate by level',
            ['level']
        )
        
        # 系统指标
        self.memory_usage = Gauge(
            'webdav_memory_usage_bytes',
            'Memory usage in bytes'
        )
        
        self.cpu_usage = Gauge(
            'webdav_cpu_usage_percent',
            'CPU usage percentage'
        )
        
        self.disk_usage = Gauge(
            'webdav_disk_usage_bytes',
            'Disk usage in bytes'
        )
        
        # 业务指标
        self.files_uploaded = Counter(
            'webdav_files_uploaded_total',
            'Total files uploaded'
        )
        
        self.files_downloaded = Counter(
            'webdav_files_downloaded_total',
            'Total files downloaded'
        )
        
        self.storage_used = Gauge(
            'webdav_storage_used_bytes',
            'Storage space used in bytes'
        )
        
        # 错误指标
        self.errors_total = Counter(
            'webdav_errors_total',
            'Total errors by type',
            ['error_type']
        )
        
        # 负载均衡指标
        self.backend_requests = Counter(
            'webdav_backend_requests_total',
            'Requests to backend servers',
            ['backend', 'status']
        )
        
        self.backend_response_time = Histogram(
            'webdav_backend_response_time_seconds',
            'Backend response time',
            ['backend']
        )
        
        # 认证指标
        self.auth_attempts = Counter(
            'webdav_auth_attempts_total',
            'Authentication attempts',
            ['method', 'result']
        )
        
        self.active_sessions = Gauge(
            'webdav_active_sessions',
            'Number of active user sessions'
        )
        
        # 响应时间追踪
        self.response_times = deque(maxlen=1000)
        self.error_times = deque(maxlen=100)
        
        # 系统监控数据
        self.system_metrics = {
            'cpu_percent': deque(maxlen=60),
            'memory_percent': deque(maxlen=60),
            'disk_io': defaultdict(deque),
            'network_io': defaultdict(deque),
            'load_average': deque(maxlen=60)
        }
    
    async def initialize(self):
        """初始化指标收集器"""
        if self.config.monitoring.prometheus_enabled:
            # 启动Prometheus指标服务器
            start_http_server(self.config.monitoring.prometheus_port)
            print(f"Prometheus指标服务器启动在端口 {self.config.monitoring.prometheus_port}")
    
    async def record_request(self, method: str, endpoint: str, status_code: int, duration: float):
        """记录请求指标"""
        self.request_count.labels(
            method=method,
            endpoint=endpoint,
            status_code=status_code
        ).inc()
        
        self.request_duration.labels(
            method=method,
            endpoint=endpoint
        ).observe(duration)
        
        # 记录响应时间
        self.response_times.append(duration)
        
        # 检查错误率
        if 500 <= status_code < 600:
            self.errors_total.labels(error_type='server_error').inc()
            self.error_times.append(time.time())
    
    async def record_cache_operation(self, operation: str, cache_level: str, result: str):
        """记录缓存操作"""
        self.cache_operations.labels(
            operation=operation,
            cache_level=cache_level,
            result=result
        ).inc()
    
    async def record_cache_hit_rate(self, level: str, hit_rate: float):
        """记录缓存命中率"""
        self.cache_hit_rate.labels(level=level).set(hit_rate)
    
    async def record_file_operation(self, operation: str, file_size: int = 0):
        """记录文件操作"""
        if operation == 'upload':
            self.files_uploaded.inc()
        elif operation == 'download':
            self.files_downloaded.inc()
        
        if file_size > 0:
            # 可以记录文件大小相关的指标
            pass
    
    async def record_backend_request(self, backend: str, status: str, duration: float):
        """记录后端请求"""
        self.backend_requests.labels(
            backend=backend,
            status=status
        ).inc()
        
        self.backend_response_time.labels(backend=backend).observe(duration)
    
    async def record_auth_attempt(self, method: str, result: str):
        """记录认证尝试"""
        self.auth_attempts.labels(
            method=method,
            result=result
        ).inc()
    
    async def update_active_sessions(self, count: int):
        """更新活跃会话数"""
        self.active_sessions.set(count)
    
    async def update_system_metrics(self):
        """更新系统指标"""
        try:
            # CPU使用率
            cpu_percent = self.process.cpu_percent()
            self.cpu_usage.set(cpu_percent)
            self.system_metrics['cpu_percent'].append(cpu_percent)
            
            # 内存使用
            memory_info = self.process.memory_info()
            self.memory_usage.set(memory_info.rss)
            
            memory_percent = self.process.memory_percent()
            self.system_metrics['memory_percent'].append(memory_percent)
            
            # 磁盘使用
            disk_usage = psutil.disk_usage('/')
            self.disk_usage.set(disk_usage.used)
            
            # 进程信息
            connections = len(self.process.connections())
            self.active_connections.set(connections)
            
            # 系统负载平均值（仅Linux/macOS）
            if hasattr(psutil, 'getloadavg'):
                load_avg = psutil.getloadavg()
                self.system_metrics['load_average'].append(load_avg[0])
            
            # 垃圾回收统计
            gc_stats = gc.get_stats()
            # 可以记录GC相关的指标
            
        except Exception as e:
            print(f"更新系统指标时出错: {e}")
    
    async def get_performance_summary(self) -> Dict[str, Any]:
        """获取性能摘要"""
        if not self.response_times:
            return {}
        
        response_times = list(self.response_times)
        
        return {
            'total_requests': self.request_count._value.sum(),
            'avg_response_time': sum(response_times) / len(response_times),
            'min_response_time': min(response_times),
            'max_response_time': max(response_times),
            'p50_response_time': self._percentile(response_times, 50),
            'p95_response_time': self._percentile(response_times, 95),
            'p99_response_time': self._percentile(response_times, 99),
            'error_rate': len(self.error_times) / len(self.response_times) if self.response_times else 0,
            'current_cpu_usage': self.cpu_usage._value._value._value,
            'current_memory_usage': self.memory_usage._value._value._value,
            'active_connections': self.active_connections._value._value._value
        }
    
    def _percentile(self, data: List[float], percentile: int) -> float:
        """计算百分位数"""
        if not data:
            return 0.0
        
        sorted_data = sorted(data)
        index = int(len(sorted_data) * percentile / 100)
        return sorted_data[min(index, len(sorted_data) - 1)]
    
    async def generate_metrics(self) -> str:
        """生成Prometheus格式的指标"""
        return generate_latest()
    
    async def export_metrics_json(self) -> Dict[str, Any]:
        """导出JSON格式的指标"""
        return {
            'timestamp': datetime.utcnow().isoformat(),
            'requests': {
                'total': self.request_count._value.sum(),
                'by_method': dict(self.request_count._value._metrics),
                'response_times': {
                    'avg': sum(self.response_times) / len(self.response_times) if self.response_times else 0,
                    'min': min(self.response_times) if self.response_times else 0,
                    'max': max(self.response_times) if self.response_times else 0,
                    'p95': self._percentile(list(self.response_times), 95),
                    'p99': self._percentile(list(self.response_times), 99)
                }
            },
            'cache': {
                'operations': dict(self.cache_operations._value._metrics),
                'hit_rates': {
                    'l1': self.cache_hit_rate._value._value._value_by_label.get({'level': 'L1'}, 0),
                    'l2': self.cache_hit_rate._value._value._value_by_label.get({'level': 'L2'}, 0),
                    'l3': self.cache_hit_rate._value._value._value_by_label.get({'level': 'L3'}, 0)
                }
            },
            'system': {
                'cpu_usage': self.cpu_usage._value._value._value,
                'memory_usage': self.memory_usage._value._value._value,
                'active_connections': self.active_connections._value._value._value,
                'disk_usage': self.disk_usage._value._value._value
            },
            'business': {
                'files_uploaded': self.files_uploaded._value.sum(),
                'files_downloaded': self.files_downloaded._value.sum(),
                'active_sessions': self.active_sessions._value._value._value
            },
            'errors': {
                'total': self.errors_total._value.sum(),
                'by_type': dict(self.errors_total._value._metrics)
            },
            'backends': {
                'requests': dict(self.backend_requests._value._metrics),
                'response_times': {
                    'avg_by_backend': dict(self.backend_response_time._value._metrics)
                }
            },
            'authentication': {
                'attempts': dict(self.auth_attempts._value._metrics)
            }
        }
    
    def get_alerts(self) -> List[Dict[str, Any]]:
        """获取需要告警的指标"""
        alerts = []
        
        # CPU使用率告警
        cpu_usage = self.cpu_usage._value._value._value
        if cpu_usage > 80:
            alerts.append({
                'type': 'high_cpu_usage',
                'severity': 'warning',
                'value': cpu_usage,
                'threshold': 80,
                'message': f'CPU使用率过高: {cpu_usage}%'
            })
        
        # 内存使用告警
        memory_usage = self.memory_usage._value._value._value
        if memory_usage > 1024 * 1024 * 1024:  # 1GB
            alerts.append({
                'type': 'high_memory_usage',
                'severity': 'warning',
                'value': memory_usage,
                'threshold': 1024 * 1024 * 1024,
                'message': f'内存使用过高: {memory_usage / 1024 / 1024 / 1024:.2f}GB'
            })
        
        # 错误率告警
        if self.response_times:
            error_rate = len(self.error_times) / len(self.response_times)
            if error_rate > 0.05:  # 5%
                alerts.append({
                    'type': 'high_error_rate',
                    'severity': 'critical',
                    'value': error_rate,
                    'threshold': 0.05,
                    'message': f'错误率过高: {error_rate * 100:.2f}%'
                })
        
        # 响应时间告警
        if self.response_times:
            avg_response_time = sum(self.response_times) / len(self.response_times)
            if avg_response_time > 1.0:  # 1秒
                alerts.append({
                    'type': 'high_response_time',
                    'severity': 'warning',
                    'value': avg_response_time,
                    'threshold': 1.0,
                    'message': f'平均响应时间过高: {avg_response_time:.3f}s'
                })
        
        return alerts


class PerformanceMonitor:
    """性能监控器"""
    
    def __init__(self, metrics_collector: MetricsCollector):
        self.metrics = metrics_collector
        self.thresholds = {
            'cpu_usage': 80,
            'memory_usage': 85,
            'response_time': 1.0,
            'error_rate': 0.05,
            'disk_usage': 90
        }
    
    async def check_performance_health(self) -> Dict[str, Any]:
        """检查性能健康状况"""
        summary = await self.metrics.get_performance_summary()
        
        health_status = {
            'overall': 'healthy',
            'issues': [],
            'metrics': summary
        }
        
        # 检查各项指标
        issues = []
        
        if summary.get('current_cpu_usage', 0) > self.thresholds['cpu_usage']:
            issues.append({
                'type': 'high_cpu',
                'current': summary['current_cpu_usage'],
                'threshold': self.thresholds['cpu_usage']
            })
        
        if summary.get('error_rate', 0) > self.thresholds['error_rate']:
            issues.append({
                'type': 'high_error_rate',
                'current': summary['error_rate'],
                'threshold': self.thresholds['error_rate']
            })
        
        if summary.get('p95_response_time', 0) > self.thresholds['response_time']:
            issues.append({
                'type': 'high_response_time',
                'current': summary['p95_response_time'],
                'threshold': self.thresholds['response_time']
            })
        
        # 确定整体健康状态
        if issues:
            if any(issue['type'] in ['high_error_rate'] for issue in issues):
                health_status['overall'] = 'critical'
            else:
                health_status['overall'] = 'warning'
        
        health_status['issues'] = issues
        return health_status
    
    async def run_performance_benchmark(self, duration: int = 60) -> Dict[str, Any]:
        """运行性能基准测试"""
        start_time = time.time()
        end_time = start_time + duration
        
        request_count = 0
        error_count = 0
        response_times = []
        
        print(f"开始性能基准测试，持续时间: {duration}秒")
        
        while time.time() < end_time:
            # 这里应该模拟实际的WebDAV请求
            # 简化版本：记录模拟的性能指标
            
            request_start = time.time()
            
            # 模拟请求处理时间
            await asyncio.sleep(0.01)  # 10ms模拟处理时间
            request_end = time.time()
            
            duration = request_end - request_start
            response_times.append(duration)
            request_count += 1
            
            # 模拟错误率
            import random
            if random.random() < 0.01:  # 1%错误率
                error_count += 1
            
            await asyncio.sleep(0.1)  # 100ms间隔
        
        # 计算测试结果
        if response_times:
            benchmark_result = {
                'duration': duration,
                'total_requests': request_count,
                'successful_requests': request_count - error_count,
                'error_count': error_count,
                'error_rate': error_count / request_count,
                'requests_per_second': request_count / duration,
                'avg_response_time': sum(response_times) / len(response_times),
                'min_response_time': min(response_times),
                'max_response_time': max(response_times),
                'p95_response_time': self.metrics._percentile(response_times, 95),
                'p99_response_time': self.metrics._percentile(response_times, 99)
            }
        else:
            benchmark_result = {
                'duration': duration,
                'error': '没有收集到响应时间数据'
            }
        
        print(f"性能基准测试完成: {benchmark_result['requests_per_second']:.2f} req/s")
        return benchmark_result


class AlertManager:
    """告警管理器"""
    
    def __init__(self, metrics_collector: MetricsCollector):
        self.metrics = metrics_collector
        self.alert_handlers = []
    
    def add_alert_handler(self, handler):
        """添加告警处理器"""
        self.alert_handlers.append(handler)
    
    async def check_and_send_alerts(self):
        """检查并发送告警"""
        alerts = self.metrics.get_alerts()
        
        for alert in alerts:
            # 发送告警到各个处理器
            for handler in self.alert_handlers:
                try:
                    await handler(alert)
                except Exception as e:
                    print(f"告警处理器错误: {e}")
    
    async def send_email_alert(self, alert: Dict[str, Any]):
        """发送邮件告警"""
        if not self.metrics.config.monitoring.alert_email:
            return
        
        # 这里实现邮件发送逻辑
        # 可以使用smtplib或第三方邮件服务
        print(f"邮件告警: {alert['message']}")
    
    async def send_webhook_alert(self, alert: Dict[str, Any]):
        """发送Webhook告警"""
        if not self.metrics.config.monitoring.alert_webhook:
            return
        
        # 发送HTTP POST请求到Webhook URL
        async with aiohttp.ClientSession() as session:
            try:
                async with session.post(
                    self.metrics.config.monitoring.alert_webhook,
                    json=alert
                ) as response:
                    if response.status == 200:
                        print(f"Webhook告警发送成功: {alert['type']}")
                    else:
                        print(f"Webhook告警发送失败: {response.status}")
            except Exception as e:
                print(f"Webhook告警发送错误: {e}")
    
    async def send_slack_alert(self, alert: Dict[str, Any]):
        """发送Slack告警"""
        # 这里实现Slack告警逻辑
        print(f"Slack告警: {alert['message']}")


# 示例告警处理器
async def default_alert_handler(alert: Dict[str, Any]):
    """默认告警处理器"""
    severity_colors = {
        'info': '🟢',
        'warning': '🟡',
        'critical': '🔴'
    }
    
    color = severity_colors.get(alert.get('severity', 'info'), '⚪')
    
    print(f"{color} 告警 [{alert['type']}]: {alert['message']}")


async def main_monitoring_loop(metrics_collector: MetricsCollector, alert_manager: AlertManager):
    """主监控循环"""
    # 添加默认告警处理器
    alert_manager.add_alert_handler(default_alert_handler)
    alert_manager.add_alert_handler(alert_manager.send_email_alert)
    alert_manager.add_alert_handler(alert_manager.send_webhook_alert)
    
    while True:
        try:
            # 更新系统指标
            await metrics_collector.update_system_metrics()
            
            # 检查并发送告警
            await alert_manager.check_and_send_alerts()
            
            # 等待下次检查
            await asyncio.sleep(metrics_collector.config.monitoring.metrics_interval)
            
        except Exception as e:
            print(f"监控循环错误: {e}")
            await asyncio.sleep(10)
