"""
性能监控和诊断工具
提供实时性能监控、内存泄漏检测、性能分析和诊断功能
"""

import os
import sys
import time
import psutil
import threading
import traceback
import gc
import tracemalloc
from typing import Dict, List, Any, Optional, Callable, Union
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from collections import defaultdict, deque
from contextlib import contextmanager
import logging
import weakref
import functools
import json
from pathlib import Path

from .logger import get_logger


@dataclass
class PerformanceMetrics:
    """性能指标数据类"""
    timestamp: datetime
    cpu_percent: float
    memory_usage_mb: float
    memory_percent: float
    disk_io_read: int
    disk_io_write: int
    network_sent: int
    network_recv: int
    active_threads: int
    gc_collections: Dict[int, int]
    custom_metrics: Dict[str, Any] = field(default_factory=dict)


@dataclass
class MemorySnapshot:
    """内存快照"""
    timestamp: datetime
    current_memory: int
    peak_memory: int
    allocated_objects: int
    frame_info: List[Dict[str, Any]] = field(default_factory=list)
    object_counts: Dict[str, int] = field(default_factory=dict)


@dataclass
class PerformanceAlert:
    """性能告警"""
    timestamp: datetime
    alert_type: str
    severity: str  # INFO, WARNING, CRITICAL
    message: str
    current_value: float
    threshold: float
    duration_seconds: float


class PerformanceMonitor:
    """性能监控器"""
    
    def __init__(self, 
                 collection_interval: float = 1.0,
                 memory_threshold_mb: int = 512,
                 cpu_threshold: float = 80.0,
                 enable_memory_tracking: bool = True,
                 enable_gc_tracking: bool = True):
        """
        初始化性能监控器
        
        Args:
            collection_interval: 指标收集间隔（秒）
            memory_threshold_mb: 内存告警阈值（MB）
            cpu_threshold: CPU使用率告警阈值（%）
            enable_memory_tracking: 是否启用内存跟踪
            enable_gc_tracking: 是否启用垃圾回收跟踪
        """
        self.collection_interval = collection_interval
        self.memory_threshold_mb = memory_threshold_mb
        self.cpu_threshold = cpu_threshold
        self.enable_memory_tracking = enable_memory_tracking
        self.enable_gc_tracking = enable_gc_tracking
        
        self.logger = get_logger('performance_monitor')
        
        # 监控状态
        self.is_running = False
        self.start_time = None
        
        # 性能指标存储
        self.metrics_history: deque = deque(maxlen=1000)
        self.memory_snapshots: deque = deque(maxlen=100)
        
        # 告警管理
        self.alerts: deque = deque(maxlen=500)
        self.alert_thresholds = {
            'memory_mb': memory_threshold_mb,
            'cpu_percent': cpu_threshold,
            'memory_growth_rate': 50.0,  # MB/分钟
            'response_time_ms': 5000,
            'error_rate': 0.05  # 5%
        }
        
        # 回调函数
        self.alert_callbacks: List[Callable] = []
        
        # 线程管理
        self.monitor_thread = None
        self.lock = threading.RLock()
        
        # GC统计
        self.gc_stats_before = {}
        if self.enable_gc_tracking:
            self.gc_stats_before = self._get_gc_stats()
        
        # 内存跟踪
        self.traced_objects = weakref.WeakSet()
        self.traced_functions = []
        
        self.logger.info("性能监控器初始化完成")
    
    def start_monitoring(self):
        """开始性能监控"""
        if self.is_running:
            self.logger.warning("性能监控已在运行")
            return
        
        self.is_running = True
        self.start_time = datetime.now()
        
        # 启动监控线程
        self.monitor_thread = threading.Thread(target=self._monitor_loop, daemon=True)
        self.monitor_thread.start()
        
        self.logger.info("性能监控已启动")
    
    def stop_monitoring(self):
        """停止性能监控"""
        if not self.is_running:
            return
        
        self.is_running = False
        
        if self.monitor_thread and self.monitor_thread.is_alive():
            self.monitor_thread.join(timeout=5.0)
        
        self.logger.info("性能监控已停止")
    
    def _monitor_loop(self):
        """监控循环"""
        while self.is_running:
            try:
                # 收集性能指标
                metrics = self._collect_metrics()
                
                # 存储指标
                with self.lock:
                    self.metrics_history.append(metrics)
                
                # 检查告警
                self._check_alerts(metrics)
                
                # 内存跟踪
                if self.enable_memory_tracking:
                    self._track_memory()
                
                # 垃圾回收跟踪
                if self.enable_gc_tracking:
                    self._track_gc()
                
                time.sleep(self.collection_interval)
                
            except Exception as e:
                self.logger.error(f"监控循环异常: {e}")
                time.sleep(self.collection_interval)
    
    def _collect_metrics(self) -> PerformanceMetrics:
        """收集性能指标"""
        # CPU和内存
        cpu_percent = psutil.cpu_percent(interval=None)
        memory = psutil.virtual_memory()
        
        # 磁盘I/O
        disk_io = psutil.disk_io_counters()
        disk_read = disk_io.read_bytes if disk_io else 0
        disk_write = disk_io.write_bytes if disk_io else 0
        
        # 网络I/O
        network_io = psutil.net_io_counters()
        network_sent = network_io.bytes_sent if network_io else 0
        network_recv = network_io.bytes_recv if network_io else 0
        
        # 线程数
        active_threads = threading.active_count()
        
        # GC统计
        gc_collections = self._get_gc_stats()
        
        return PerformanceMetrics(
            timestamp=datetime.now(),
            cpu_percent=cpu_percent,
            memory_usage_mb=memory.used / 1024 / 1024,
            memory_percent=memory.percent,
            disk_io_read=disk_read,
            disk_io_write=disk_write,
            network_sent=network_sent,
            network_recv=network_recv,
            active_threads=active_threads,
            gc_collections=gc_collections
        )
    
    def _get_gc_stats(self) -> Dict[int, int]:
        """获取GC统计信息"""
        stats = {}
        for i in range(3):
            stats[i] = gc.get_count()[i]
        return stats
    
    def _track_memory(self):
        """跟踪内存使用"""
        try:
            # 获取当前内存使用
            current, peak = tracemalloc.get_traced_memory()
            
            snapshot = MemorySnapshot(
                timestamp=datetime.now(),
                current_memory=current,
                peak_memory=peak,
                allocated_objects=tracemalloc.get_traced_memory()[1]
            )
            
            # 获取前10个内存占用最大的调用栈
            top_stats = tracemalloc.take_snapshot().stats('lineno', 10)
            if top_stats:
                snapshot.frame_info = [
                    {
                        'filename': stat.traceback.format()[-1],
                        'size_mb': stat.size / 1024 / 1024,
                        'count': stat.count
                    }
                    for stat in top_stats
                ]
            
            with self.lock:
                self.memory_snapshots.append(snapshot)
                
        except Exception as e:
            self.logger.warning(f"内存跟踪失败: {e}")
    
    def _track_gc(self):
        """跟踪垃圾回收"""
        current_stats = self._get_gc_stats()
        
        # 计算增量
        for gen in range(3):
            current = current_stats.get(gen, 0)
            before = self.gc_stats_before.get(gen, 0)
            if current > before:
                self.logger.debug(f"GC Gen {gen} 触发 {current - before} 次")
        
        self.gc_stats_before = current_stats
    
    def _check_alerts(self, metrics: PerformanceMetrics):
        """检查性能告警"""
        current_time = datetime.now()
        
        # 内存使用告警
        if metrics.memory_usage_mb > self.alert_thresholds['memory_mb']:
            self._create_alert(
                'memory_mb', 'WARNING', 
                f"内存使用量超过阈值: {metrics.memory_usage_mb:.1f}MB > {self.alert_thresholds['memory_mb']}MB",
                metrics.memory_usage_mb, self.alert_thresholds['memory_mb']
            )
        
        # CPU使用率告警
        if metrics.cpu_percent > self.alert_thresholds['cpu_percent']:
            self._create_alert(
                'cpu_percent', 'WARNING',
                f"CPU使用率超过阈值: {metrics.cpu_percent:.1f}% > {self.alert_thresholds['cpu_percent']}%",
                metrics.cpu_percent, self.alert_thresholds['cpu_percent']
            )
        
        # 内存增长率告警
        memory_growth_rate = self._calculate_memory_growth_rate()
        if memory_growth_rate > self.alert_thresholds['memory_growth_rate']:
            self._create_alert(
                'memory_growth_rate', 'CRITICAL',
                f"内存增长率过高: {memory_growth_rate:.1f}MB/分钟 > {self.alert_thresholds['memory_growth_rate']}MB/分钟",
                memory_growth_rate, self.alert_thresholds['memory_growth_rate']
            )
    
    def _calculate_memory_growth_rate(self) -> float:
        """计算内存增长率（MB/分钟）"""
        with self.lock:
            if len(self.memory_snapshots) < 2:
                return 0.0
            
            recent_snapshots = list(self.memory_snapshots)[-5:]  # 最近5个快照
            if len(recent_snapshots) < 2:
                return 0.0
            
            time_diff_minutes = (recent_snapshots[-1].timestamp - recent_snapshots[0].timestamp).total_seconds() / 60
            memory_diff = recent_snapshots[-1].current_memory - recent_snapshots[0].current_memory
            
            return memory_diff / time_diff_minutes / 1024 / 1024 if time_diff_minutes > 0 else 0.0
    
    def _create_alert(self, alert_type: str, severity: str, message: str, 
                     current_value: float, threshold: float):
        """创建告警"""
        alert = PerformanceAlert(
            timestamp=datetime.now(),
            alert_type=alert_type,
            severity=severity,
            message=message,
            current_value=current_value,
            threshold=threshold,
            duration_seconds=0.0
        )
        
        with self.lock:
            self.alerts.append(alert)
        
        # 调用告警回调
        for callback in self.alert_callbacks:
            try:
                callback(alert)
            except Exception as e:
                self.logger.error(f"告警回调执行失败: {e}")
        
        # 记录日志
        log_level = {
            'INFO': self.logger.info,
            'WARNING': self.logger.warning,
            'CRITICAL': self.logger.error
        }.get(severity, self.logger.info)
        
        log_level(f"性能告警: {message}")
    
    def add_alert_callback(self, callback: Callable[[PerformanceAlert], None]):
        """添加告警回调函数"""
        self.alert_callbacks.append(callback)
    
    def get_current_metrics(self) -> Optional[PerformanceMetrics]:
        """获取当前性能指标"""
        with self.lock:
            return self.metrics_history[-1] if self.metrics_history else None
    
    def get_metrics_summary(self, minutes: int = 5) -> Dict[str, Any]:
        """获取性能指标摘要"""
        cutoff_time = datetime.now() - timedelta(minutes=minutes)
        
        with self.lock:
            recent_metrics = [
                m for m in self.metrics_history 
                if m.timestamp >= cutoff_time
            ]
        
        if not recent_metrics:
            return {}
        
        # 计算统计信息
        cpu_values = [m.cpu_percent for m in recent_metrics]
        memory_values = [m.memory_usage_mb for m in recent_metrics]
        
        return {
            'time_range_minutes': minutes,
            'sample_count': len(recent_metrics),
            'cpu_percent': {
                'avg': sum(cpu_values) / len(cpu_values),
                'max': max(cpu_values),
                'min': min(cpu_values)
            },
            'memory_mb': {
                'avg': sum(memory_values) / len(memory_values),
                'max': max(memory_values),
                'min': min(memory_values),
                'current': memory_values[-1] if memory_values else 0
            },
            'memory_growth_rate_mb_per_min': self._calculate_memory_growth_rate(),
            'timestamp': datetime.now().isoformat()
        }
    
    def get_memory_analysis(self) -> Dict[str, Any]:
        """获取内存分析报告"""
        with self.lock:
            if not self.memory_snapshots:
                return {}
            
            latest = self.memory_snapshots[-1]
            oldest = self.memory_snapshots[0]
            
            # 内存增长分析
            time_diff_hours = (latest.timestamp - oldest.timestamp).total_seconds() / 3600
            memory_growth_mb = (latest.current_memory - oldest.current_memory) / 1024 / 1024
            growth_rate_mb_per_hour = memory_growth_mb / time_diff_hours if time_diff_hours > 0 else 0
            
            # GC效率分析
            gc_stats = latest.gc_collections if hasattr(latest, 'gc_collections') else {}
            
            return {
                'current_memory_mb': latest.current_memory / 1024 / 1024,
                'peak_memory_mb': latest.peak_memory / 1024 / 1024,
                'memory_growth_mb': memory_growth_mb,
                'growth_rate_mb_per_hour': growth_rate_mb_per_hour,
                'snapshot_count': len(self.memory_snapshots),
                'time_span_hours': time_diff_hours,
                'top_memory_consumers': latest.frame_info[:5] if latest.frame_info else [],
                'gc_stats': gc_stats,
                'estimated_leak_probability': self._estimate_leak_probability()
            }
    
    def _estimate_leak_probability(self) -> float:
        """估算内存泄漏概率"""
        with self.lock:
            if len(self.memory_snapshots) < 10:
                return 0.0
            
            # 分析最近10个快照的内存趋势
            recent_snapshots = list(self.memory_snapshots)[-10:]
            memory_values = [s.current_memory for s in recent_snapshots]
            
            # 简单线性回归分析增长趋势
            n = len(memory_values)
            if n < 2:
                return 0.0
            
            x = list(range(n))
            y = memory_values
            
            # 计算斜率
            x_mean = sum(x) / n
            y_mean = sum(y) / n
            
            numerator = sum((x[i] - x_mean) * (y[i] - y_mean) for i in range(n))
            denominator = sum((x[i] - x_mean) ** 2 for i in range(n))
            
            slope = numerator / denominator if denominator != 0 else 0
            
            # 标准化斜率（相对于平均内存使用）
            normalized_slope = abs(slope) / (y_mean / n) if y_mean > 0 else 0
            
            # 返回概率（0-1）
            return min(normalized_slope, 1.0)
    
    def generate_performance_report(self, output_path: str):
        """生成性能报告"""
        report = {
            'generated_at': datetime.now().isoformat(),
            'monitoring_duration': str(datetime.now() - self.start_time) if self.start_time else 'Unknown',
            'current_metrics': self.get_current_metrics().__dict__ if self.get_current_metrics() else {},
            'metrics_summary': self.get_metrics_summary(),
            'memory_analysis': self.get_memory_analysis(),
            'recent_alerts': [alert.__dict__ for alert in list(self.alerts)[-20:]],
            'system_info': {
                'cpu_count': psutil.cpu_count(),
                'memory_total_gb': psutil.virtual_memory().total / 1024 / 1024 / 1024,
                'python_version': sys.version,
                'platform': sys.platform
            }
        }
        
        # 确保目录存在
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=2, default=str)
        
        self.logger.info(f"性能报告已生成: {output_path}")
    
    def clear_history(self):
        """清空历史数据"""
        with self.lock:
            self.metrics_history.clear()
            self.memory_snapshots.clear()
            self.alerts.clear()
        
        self.logger.info("性能监控历史数据已清空")


class MemoryProfiler:
    """内存分析器"""
    
    def __init__(self):
        self.logger = get_logger('memory_profiler')
        self.traced_objects = weakref.WeakSet()
        self.function_calls = {}
        self.start_tracing()
    
    def start_tracing(self):
        """开始内存跟踪"""
        if not tracemalloc.is_tracing():
            tracemalloc.start()
        self.logger.info("内存跟踪已启动")
    
    def stop_tracing(self):
        """停止内存跟踪"""
        if tracemalloc.is_tracing():
            tracemalloc.stop()
        self.logger.info("内存跟踪已停止")
    
    def take_snapshot(self) -> str:
        """拍摄内存快照"""
        snapshot = tracemalloc.take_snapshot()
        
        # 分析前10个内存占用最大的统计信息
        top_stats = snapshot.statistics('lineno')[:10]
        
        analysis = {
            'timestamp': datetime.now().isoformat(),
            'current_memory': tracemalloc.get_traced_memory()[0],
            'peak_memory': tracemalloc.get_traced_memory()[1],
            'top_memory_consumers': []
        }
        
        for stat in top_stats:
            analysis['top_memory_consumers'].append({
                'filename': stat.traceback.format()[-1],
                'size_mb': stat.size / 1024 / 1024,
                'count': stat.count,
                'average_size_kb': stat.size / stat.count / 1024 if stat.count > 0 else 0
            })
        
        return json.dumps(analysis, ensure_ascii=False, indent=2)
    
    def compare_snapshots(self, snapshot1: str, snapshot2: str) -> str:
        """比较两个内存快照"""
        # 这里简化处理，实际应用中需要解析快照数据
        return "快照比较功能需要完整实现"
    
    def track_object(self, obj):
        """跟踪对象创建"""
        self.traced_objects.add(obj)
    
    @contextmanager
    def profile_memory(self, operation_name: str):
        """内存分析上下文管理器"""
        # 开始时拍摄快照
        start_snapshot = tracemalloc.take_snapshot()
        start_memory = tracemalloc.get_traced_memory()[0]
        
        try:
            yield
        finally:
            # 结束时拍摄快照并分析
            end_snapshot = tracemalloc.take_snapshot()
            end_memory = tracemalloc.get_traced_memory()[0]
            
            # 计算差异
            top_stats = end_snapshot.compare_to(start_snapshot, 'lineno')[:5]
            
            memory_diff_mb = (end_memory - start_memory) / 1024 / 1024
            
            self.logger.info(
                f"内存分析 - {operation_name}",
                operation=operation_name,
                memory_before_mb=start_memory / 1024 / 1024,
                memory_after_mb=end_memory / 1024 / 1024,
                memory_diff_mb=memory_diff_mb,
                top_memory_changes=[
                    {
                        'trace': stat.traceback.format()[-1],
                        'size_diff_mb': stat.size_diff / 1024 / 1024,
                        'count_diff': stat.count_diff
                    }
                    for stat in top_stats
                ]
            )


class PerformanceProfiler:
    """性能分析器"""
    
    def __init__(self):
        self.logger = get_logger('performance_profiler')
        self.call_stats = defaultdict(list)
        self.active_calls = {}
    
    def profile_function(self, func: Callable) -> Callable:
        """函数性能分析装饰器"""
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            func_name = f"{func.__module__}.{func.__name__}"
            
            start_time = time.perf_counter()
            start_memory = tracemalloc.get_traced_memory()[0] if tracemalloc.is_tracing() else 0
            
            try:
                result = func(*args, **kwargs)
                
                # 记录成功调用
                end_time = time.perf_counter()
                end_memory = tracemalloc.get_traced_memory()[0] if tracemalloc.is_tracing() else 0
                
                duration = end_time - start_time
                memory_diff = (end_memory - start_memory) / 1024 / 1024  # MB
                
                self.call_stats[func_name].append({
                    'timestamp': datetime.now().isoformat(),
                    'duration': duration,
                    'memory_diff_mb': memory_diff,
                    'status': 'success',
                    'args_hash': hash(str(args) + str(kwargs))
                })
                
                # 保持最近100次调用记录
                if len(self.call_stats[func_name]) > 100:
                    self.call_stats[func_name] = self.call_stats[func_name][-100:]
                
                self.logger.debug(
                    f"函数调用完成: {func_name}",
                    function=func_name,
                    duration_ms=duration * 1000,
                    memory_diff_mb=memory_diff,
                    status='success'
                )
                
                return result
                
            except Exception as e:
                # 记录失败调用
                end_time = time.perf_counter()
                duration = end_time - start_time
                
                self.call_stats[func_name].append({
                    'timestamp': datetime.now().isoformat(),
                    'duration': duration,
                    'memory_diff_mb': 0,
                    'status': 'error',
                    'error': str(e)
                })
                
                self.logger.error(
                    f"函数调用失败: {func_name}",
                    function=func_name,
                    duration_ms=duration * 1000,
                    error=str(e),
                    status='error',
                    exc_info=True
                )
                
                raise
        
        return wrapper
    
    def get_function_stats(self, func_name: str) -> Dict[str, Any]:
        """获取函数统计信息"""
        calls = self.call_stats.get(func_name, [])
        
        if not calls:
            return {'function': func_name, 'call_count': 0}
        
        successful_calls = [c for c in calls if c['status'] == 'success']
        failed_calls = [c for c in calls if c['status'] == 'error']
        
        if successful_calls:
            durations = [c['duration'] for c in successful_calls]
            memory_diffs = [c['memory_diff_mb'] for c in successful_calls]
            
            stats = {
                'function': func_name,
                'call_count': len(calls),
                'success_count': len(successful_calls),
                'error_count': len(failed_calls),
                'success_rate': len(successful_calls) / len(calls),
                'avg_duration_ms': sum(durations) / len(durations) * 1000,
                'min_duration_ms': min(durations) * 1000,
                'max_duration_ms': max(durations) * 1000,
                'avg_memory_diff_mb': sum(memory_diffs) / len(memory_diffs),
                'last_call': calls[-1]['timestamp']
            }
        else:
            stats = {
                'function': func_name,
                'call_count': len(calls),
                'success_count': 0,
                'error_count': len(failed_calls),
                'success_rate': 0.0,
                'last_call': calls[-1]['timestamp']
            }
        
        return stats
    
    def get_all_stats(self) -> Dict[str, Any]:
        """获取所有函数统计信息"""
        return {
            func_name: self.get_function_stats(func_name)
            for func_name in self.call_stats.keys()
        }
    
    def generate_profile_report(self, output_path: str):
        """生成性能分析报告"""
        report = {
            'generated_at': datetime.now().isoformat(),
            'function_stats': self.get_all_stats(),
            'summary': self._generate_summary()
        }
        
        # 确保目录存在
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=2, default=str)
        
        self.logger.info(f"性能分析报告已生成: {output_path}")
    
    def _generate_summary(self) -> Dict[str, Any]:
        """生成摘要信息"""
        total_calls = sum(len(calls) for calls in self.call_stats.values())
        total_errors = sum(1 for calls in self.call_stats.values() 
                          for call in calls if call['status'] == 'error')
        
        if not self.call_stats:
            return {'total_calls': 0, 'total_errors': 0, 'error_rate': 0.0}
        
        # 找出最慢的函数
        slowest_func = None
        slowest_time = 0
        for func_name, calls in self.call_stats.items():
            for call in calls:
                if call['status'] == 'success' and call['duration'] > slowest_time:
                    slowest_time = call['duration']
                    slowest_func = func_name
        
        # 找出错误率最高的函数
        highest_error_func = None
        highest_error_rate = 0
        for func_name, calls in self.call_stats.items():
            if calls:
                error_count = sum(1 for call in calls if call['status'] == 'error')
                error_rate = error_count / len(calls)
                if error_rate > highest_error_rate:
                    highest_error_rate = error_rate
                    highest_error_func = func_name
        
        return {
            'total_calls': total_calls,
            'total_errors': total_errors,
            'error_rate': total_errors / total_calls if total_calls > 0 else 0,
            'slowest_function': slowest_func,
            'slowest_duration_ms': slowest_time * 1000 if slowest_func else 0,
            'highest_error_function': highest_error_func,
            'highest_error_rate': highest_error_rate,
            'monitored_functions': len(self.call_stats)
        }


# 全局实例
performance_monitor = PerformanceMonitor()
memory_profiler = MemoryProfiler()
performance_profiler = PerformanceProfiler()


def start_performance_monitoring(**kwargs):
    """启动性能监控的便利函数"""
    global performance_monitor
    
    # 更新配置
    for key, value in kwargs.items():
        if hasattr(performance_monitor, key):
            setattr(performance_monitor, key, value)
    
    performance_monitor.start_monitoring()
    return performance_monitor


def profile_function(func):
    """函数性能分析装饰器的便利函数"""
    return performance_profiler.profile_function(func)


@contextmanager
def profile_memory(operation_name: str):
    """内存分析上下文管理器的便利函数"""
    with memory_profiler.profile_memory(operation_name):
        yield


def get_performance_summary(minutes: int = 5) -> Dict[str, Any]:
    """获取性能摘要的便利函数"""
    return performance_monitor.get_metrics_summary(minutes)


def generate_performance_report(output_path: str):
    """生成性能报告的便利函数"""
    performance_monitor.generate_performance_report(output_path)


if __name__ == "__main__":
    # 测试性能监控系统
    
    # 启动监控
    monitor = start_performance_monitoring(
        collection_interval=0.5,
        memory_threshold_mb=100,
        cpu_threshold=50.0
    )
    
    # 添加告警回调
    def alert_handler(alert: PerformanceAlert):
        print(f"性能告警: {alert.severity} - {alert.message}")
    
    monitor.add_alert_callback(alert_handler)
    
    try:
        # 运行一段时间收集数据
        print("开始性能监控测试...")
        time.sleep(10)
        
        # 获取当前指标
        current = monitor.get_current_metrics()
        if current:
            print(f"当前CPU使用率: {current.cpu_percent:.1f}%")
            print(f"当前内存使用: {current.memory_usage_mb:.1f}MB")
        
        # 获取摘要
        summary = monitor.get_metrics_summary(1)
        if summary:
            print(f"过去1分钟平均CPU: {summary['cpu_percent']['avg']:.1f}%")
            print(f"过去1分钟平均内存: {summary['memory_mb']['avg']:.1f}MB")
        
        # 生成报告
        generate_performance_report("performance_report.json")
        print("性能报告已生成: performance_report.json")
        
        # 测试内存分析
        print("\n测试内存分析...")
        with profile_memory("测试操作"):
            # 模拟内存使用
            data = [i for i in range(10000)]
            time.sleep(0.5)
            del data
        
        # 测试性能分析
        print("\n测试性能分析...")
        
        @profile_function
        def test_function(duration: float):
            time.sleep(duration)
            return "完成"
        
        for i in range(5):
            test_function(0.1)
        
        # 获取函数统计
        stats = performance_profiler.get_function_stats("__main__.test_function")
        print(f"测试函数统计: {stats}")
        
        # 生成性能分析报告
        performance_profiler.generate_profile_report("profile_report.json")
        print("性能分析报告已生成: profile_report.json")
        
    finally:
        monitor.stop_monitoring()
        print("性能监控测试完成")