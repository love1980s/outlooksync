"""
并发处理优化模块
提供线程池管理、异步操作、任务调度、并发控制等功能
"""

import asyncio
import threading
import time
import queue
import logging
from typing import (
    Dict, List, Any, Optional, Callable, Union, 
    Awaitable, Future, Iterator, Tuple
)
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from contextlib import asynccontextmanager, contextmanager
from concurrent.futures import (
    ThreadPoolExecutor, ProcessPoolExecutor, as_completed,
    Future as FutureType, TimeoutError as FutureTimeoutError
)
from collections import deque, defaultdict
from enum import Enum
import weakref
import psutil
import resource
import gc

from .logger import get_logger
from .performance_monitor import profile_function


class TaskPriority(Enum):
    """任务优先级"""
    LOW = 1
    NORMAL = 2
    HIGH = 3
    CRITICAL = 4


class TaskStatus(Enum):
    """任务状态"""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class Task:
    """任务数据类"""
    id: str
    func: Callable
    args: tuple = field(default_factory=tuple)
    kwargs: Dict[str, Any] = field(default_factory=dict)
    priority: TaskPriority = TaskPriority.NORMAL
    timeout: Optional[float] = None
    max_retries: int = 0
    callback: Optional[Callable] = None
    status: TaskStatus = TaskStatus.PENDING
    created_at: datetime = field(default_factory=datetime.now)
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    result: Any = None
    error: Optional[Exception] = None
    retry_count: int = 0
    execution_time: float = 0.0
    
    def __lt__(self, other):
        """支持优先级排序"""
        if self.priority != other.priority:
            return self.priority.value > other.priority.value  # 高优先级在前
        return self.created_at < other.created_at  # 先创建的在前


@dataclass
class WorkerStats:
    """工作线程统计"""
    worker_id: str
    is_alive: bool
    current_task_id: Optional[str] = None
    tasks_completed: int = 0
    tasks_failed: int = 0
    total_execution_time: float = 0.0
    last_activity: Optional[datetime] = None
    cpu_usage: float = 0.0
    memory_usage_mb: float = 0.0


class ThreadPoolManager:
    """线程池管理器"""
    
    def __init__(self, 
                 max_workers: Optional[int] = None,
                 thread_name_prefix: str = "Worker",
                 enable_monitoring: bool = True):
        """
        初始化线程池管理器
        
        Args:
            max_workers: 最大工作线程数，None表示自动检测
            thread_name_prefix: 线程名前缀
            enable_monitoring: 是否启用监控
        """
        self.max_workers = max_workers or self._auto_detect_workers()
        self.thread_name_prefix = thread_name_prefix
        self.enable_monitoring = enable_monitoring
        
        self.logger = get_logger('thread_pool_manager')
        
        # 线程池
        self.thread_pool = ThreadPoolExecutor(
            max_workers=self.max_workers,
            thread_name_prefix=thread_name_prefix
        )
        
        # 任务管理
        self.tasks: Dict[str, Task] = {}
        self.task_queue = queue.PriorityQueue()
        self.completed_tasks = deque(maxlen=1000)
        
        # 工作线程管理
        self.workers: Dict[str, threading.Thread] = {}
        self.worker_stats: Dict[str, WorkerStats] = {}
        self.worker_lock = threading.Lock()
        
        # 控制标志
        self._shutdown = False
        self._workers_started = False
        
        # 统计信息
        self.total_tasks_submitted = 0
        self.total_tasks_completed = 0
        self.total_tasks_failed = 0
        
        self.logger.info(f"线程池管理器初始化完成，最大工作线程数: {self.max_workers}")
    
    def _auto_detect_workers(self) -> int:
        """自动检测合适的线程数"""
        cpu_count = psutil.cpu_count()
        memory_gb = psutil.virtual_memory().total / 1024 / 1024 / 1024
        
        # 基于CPU核心数，但不超过内存限制
        suggested_workers = min(cpu_count * 2, int(memory_gb * 2))
        
        # 在合理范围内
        return max(2, min(suggested_workers, 16))
    
    def start_workers(self):
        """启动工作线程"""
        if self._workers_started:
            return
        
        with self.worker_lock:
            if self._workers_started:
                return
            
            # 启动监控线程
            if self.enable_monitoring:
                monitor_thread = threading.Thread(
                    target=self._monitor_workers,
                    daemon=True,
                    name=f"{self.thread_name_prefix}-Monitor"
                )
                monitor_thread.start()
            
            # 启动工作线程
            for i in range(self.max_workers):
                worker_id = f"{self.thread_name_prefix}-{i:02d}"
                worker_thread = threading.Thread(
                    target=self._worker_loop,
                    args=(worker_id,),
                    daemon=True,
                    name=worker_id
                )
                worker_thread.start()
                
                self.workers[worker_id] = worker_thread
                self.worker_stats[worker_id] = WorkerStats(
                    worker_id=worker_id,
                    is_alive=True
                )
            
            self._workers_started = True
            self.logger.info(f"已启动 {self.max_workers} 个工作线程")
    
    def _worker_loop(self, worker_id: str):
        """工作线程主循环"""
        while not self._shutdown:
            try:
                # 从队列获取任务
                try:
                    # 使用超时避免死锁
                    priority, task = self.task_queue.get(timeout=1.0)
                except queue.Empty:
                    continue
                
                # 执行任务
                self._execute_task(worker_id, task)
                
                # 标记任务完成
                self.task_queue.task_done()
                
            except Exception as e:
                self.logger.error(f"工作线程 {worker_id} 异常: {e}")
                time.sleep(1)  # 避免快速循环
    
    def _execute_task(self, worker_id: str, task: Task):
        """执行任务"""
        task.status = TaskStatus.RUNNING
        task.started_at = datetime.now()
        
        # 更新工作线程统计
        with self.worker_lock:
            if worker_id in self.worker_stats:
                self.worker_stats[worker_id].current_task_id = task.id
                self.worker_stats[worker_id].last_activity = datetime.now()
        
        start_time = time.perf_counter()
        
        try:
            # 执行任务函数
            result = task.func(*task.args, **task.kwargs)
            task.result = result
            
            # 检查超时
            if task.timeout and (time.perf_counter() - start_time) > task.timeout:
                raise FutureTimeoutError("任务执行超时")
            
            task.status = TaskStatus.COMPLETED
            task.execution_time = time.perf_counter() - start_time
            
            # 调用回调
            if task.callback:
                try:
                    task.callback(task)
                except Exception as e:
                    self.logger.error(f"任务回调执行失败: {e}")
            
            # 更新统计
            with self.worker_lock:
                self.total_tasks_completed += 1
                if worker_id in self.worker_stats:
                    stats = self.worker_stats[worker_id]
                    stats.tasks_completed += 1
                    stats.total_execution_time += task.execution_time
            
            self.logger.debug(f"任务 {task.id} 执行完成")
            
        except Exception as e:
            task.status = TaskStatus.FAILED
            task.error = e
            task.execution_time = time.perf_counter() - start_time
            
            # 重试逻辑
            if task.retry_count < task.max_retries:
                task.retry_count += 1
                task.status = TaskStatus.PENDING
                self.submit_task(task)  # 重新提交
                self.logger.info(f"任务 {task.id} 失败，重试 {task.retry_count}/{task.max_retries}")
                return
            
            # 更新统计
            with self.worker_lock:
                self.total_tasks_failed += 1
                if worker_id in self.worker_stats:
                    stats = self.worker_stats[worker_id]
                    stats.tasks_failed += 1
            
            self.logger.error(f"任务 {task.id} 执行失败: {e}")
        
        finally:
            task.completed_at = datetime.now()
            
            # 更新工作线程统计
            with self.worker_lock:
                if worker_id in self.worker_stats:
                    stats = self.worker_stats[worker_id]
                    stats.current_task_id = None
                    stats.last_activity = datetime.now()
            
            # 保存到完成队列
            self.completed_tasks.append(task)
    
    def submit_task(self, task: Task) -> str:
        """提交任务"""
        if self._shutdown:
            raise RuntimeError("线程池已关闭，无法提交新任务")
        
        if not self._workers_started:
            self.start_workers()
        
        self.tasks[task.id] = task
        self.total_tasks_submitted += 1
        
        # 添加到优先级队列（负优先级用于实现最大堆）
        self.task_queue.put((-task.priority.value, task))
        
        self.logger.debug(f"任务 {task.id} 已提交，优先级: {task.priority.name}")
        return task.id
    
    def submit_function(self, 
                       func: Callable,
                       task_id: Optional[str] = None,
                       args: tuple = (),
                       kwargs: Dict[str, Any] = None,
                       priority: TaskPriority = TaskPriority.NORMAL,
                       timeout: Optional[float] = None,
                       max_retries: int = 0,
                       callback: Optional[Callable] = None) -> str:
        """提交函数任务"""
        import uuid
        
        if kwargs is None:
            kwargs = {}
        
        if not task_id:
            task_id = str(uuid.uuid4())
        
        task = Task(
            id=task_id,
            func=func,
            args=args,
            kwargs=kwargs,
            priority=priority,
            timeout=timeout,
            max_retries=max_retries,
            callback=callback
        )
        
        return self.submit_task(task)
    
    def get_task_status(self, task_id: str) -> Optional[Dict[str, Any]]:
        """获取任务状态"""
        if task_id not in self.tasks:
            return None
        
        task = self.tasks[task_id]
        return {
            'id': task.id,
            'status': task.status.value,
            'priority': task.priority.name,
            'created_at': task.created_at.isoformat(),
            'started_at': task.started_at.isoformat() if task.started_at else None,
            'completed_at': task.completed_at.isoformat() if task.completed_at else None,
            'execution_time': task.execution_time,
            'retry_count': task.retry_count,
            'has_result': task.result is not None,
            'has_error': task.error is not None
        }
    
    def wait_for_task(self, task_id: str, timeout: Optional[float] = None) -> Any:
        """等待任务完成并获取结果"""
        start_time = time.time()
        
        while True:
            task = self.tasks.get(task_id)
            if not task:
                raise ValueError(f"任务 {task_id} 不存在")
            
            if task.status in [TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED]:
                if task.status == TaskStatus.COMPLETED:
                    return task.result
                else:
                    raise task.error if task.error else RuntimeError("任务执行失败")
            
            # 检查超时
            if timeout and (time.time() - start_time) > timeout:
                raise FutureTimeoutError(f"等待任务 {task_id} 超时")
            
            time.sleep(0.1)
    
    def cancel_task(self, task_id: str) -> bool:
        """取消任务"""
        if task_id not in self.tasks:
            return False
        
        task = self.tasks[task_id]
        if task.status == TaskStatus.PENDING:
            task.status = TaskStatus.CANCELLED
            return True
        
        return False
    
    def _monitor_workers(self):
        """监控工作线程"""
        while not self._shutdown:
            try:
                current_time = datetime.now()
                
                with self.worker_lock:
                    for worker_id, stats in self.worker_stats.items():
                        # 检查线程是否存活
                        if worker_id in self.workers:
                            thread = self.workers[worker_id]
                            if not thread.is_alive():
                                stats.is_alive = False
                                self.logger.warning(f"工作线程 {worker_id} 已停止")
                        
                        # 检查长时间无活动的线程
                        if (stats.last_activity and 
                            (current_time - stats.last_activity).total_seconds() > 300):  # 5分钟
                            self.logger.info(f"工作线程 {worker_id} 长时间无活动")
                
                time.sleep(30)  # 30秒检查一次
                
            except Exception as e:
                self.logger.error(f"工作线程监控异常: {e}")
                time.sleep(30)
    
    def get_stats(self) -> Dict[str, Any]:
        """获取线程池统计"""
        with self.worker_lock:
            active_workers = sum(1 for stats in self.worker_stats.values() if stats.is_alive)
            total_cpu = sum(stats.cpu_usage for stats in self.worker_stats.values())
            total_memory = sum(stats.memory_usage_mb for stats in self.worker_stats.values())
            
            return {
                'max_workers': self.max_workers,
                'active_workers': active_workers,
                'total_tasks_submitted': self.total_tasks_submitted,
                'total_tasks_completed': self.total_tasks_completed,
                'total_tasks_failed': self.total_tasks_failed,
                'pending_tasks': self.task_queue.qsize(),
                'active_tasks': sum(1 for task in self.tasks.values() 
                                  if task.status == TaskStatus.RUNNING),
                'total_cpu_usage': total_cpu,
                'total_memory_usage_mb': total_memory,
                'success_rate': (self.total_tasks_completed / self.total_tasks_submitted 
                               if self.total_tasks_submitted > 0 else 0),
                'worker_stats': [
                    {
                        'worker_id': stats.worker_id,
                        'is_alive': stats.is_alive,
                        'current_task_id': stats.current_task_id,
                        'tasks_completed': stats.tasks_completed,
                        'tasks_failed': stats.tasks_failed,
                        'total_execution_time': stats.total_execution_time,
                        'last_activity': stats.last_activity.isoformat() if stats.last_activity else None
                    }
                    for stats in self.worker_stats.values()
                ]
            }
    
    def shutdown(self, wait: bool = True, timeout: float = 30.0):
        """关闭线程池"""
        if self._shutdown:
            return
        
        self.logger.info("开始关闭线程池管理器...")
        
        self._shutdown = True
        
        # 等待所有工作线程完成
        if wait:
            start_time = time.time()
            while time.time() - start_time < timeout:
                if not any(worker.is_alive() for worker in self.workers.values()):
                    break
                time.sleep(0.1)
        
        # 关闭线程池
        self.thread_pool.shutdown(wait=wait)
        
        self.logger.info("线程池管理器已关闭")
    
    def __enter__(self):
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        self.shutdown()


class AsyncTaskManager:
    """异步任务管理器"""
    
    def __init__(self, max_concurrent: int = 100):
        self.max_concurrent = max_concurrent
        self.logger = get_logger('async_task_manager')
        
        # 活动任务跟踪
        self.active_tasks: Dict[str, asyncio.Task] = {}
        self.completed_tasks = deque(maxlen=1000)
        self.task_semaphore = asyncio.Semaphore(max_concurrent)
        
        # 统计信息
        self.total_tasks_created = 0
        self.total_tasks_completed = 0
        self.total_tasks_failed = 0
    
    async def submit_async_task(self, 
                               coro: Awaitable,
                               task_id: Optional[str] = None,
                               timeout: Optional[float] = None,
                               callback: Optional[Callable] = None) -> str:
        """提交异步任务"""
        import uuid
        
        if not task_id:
            task_id = str(uuid.uuid4())
        
        self.total_tasks_created += 1
        
        async def _execute_with_semaphore():
            async with self.task_semaphore:
                task = asyncio.create_task(coro)
                self.active_tasks[task_id] = task
                
                try:
                    result = await asyncio.wait_for(task, timeout=timeout)
                    
                    # 任务完成
                    if task_id in self.active_tasks:
                        del self.active_tasks[task_id]
                    
                    self.completed_tasks.append({
                        'task_id': task_id,
                        'result': result,
                        'status': 'completed',
                        'timestamp': datetime.now()
                    })
                    
                    self.total_tasks_completed += 1
                    
                    # 调用回调
                    if callback:
                        try:
                            callback(result)
                        except Exception as e:
                            self.logger.error(f"异步任务回调失败: {e}")
                    
                    return result
                    
                except asyncio.TimeoutError:
                    # 任务超时
                    if task_id in self.active_tasks:
                        del self.active_tasks[task_id]
                    
                    self.completed_tasks.append({
                        'task_id': task_id,
                        'error': 'TimeoutError',
                        'status': 'timeout',
                        'timestamp': datetime.now()
                    })
                    
                    self.total_tasks_failed += 1
                    raise
                    
                except Exception as e:
                    # 任务异常
                    if task_id in self.active_tasks:
                        del self.active_tasks[task_id]
                    
                    self.completed_tasks.append({
                        'task_id': task_id,
                        'error': str(e),
                        'status': 'failed',
                        'timestamp': datetime.now()
                    })
                    
                    self.total_tasks_failed += 1
                    raise
        
        # 执行任务
        try:
            await _execute_with_semaphore()
            return task_id
        except Exception as e:
            self.logger.error(f"异步任务 {task_id} 执行失败: {e}")
            raise
    
    def get_active_task_count(self) -> int:
        """获取活动任务数量"""
        return len(self.active_tasks)
    
    def get_stats(self) -> Dict[str, Any]:
        """获取异步任务统计"""
        return {
            'max_concurrent': self.max_concurrent,
            'active_tasks': len(self.active_tasks),
            'completed_tasks': len(self.completed_tasks),
            'total_tasks_created': self.total_tasks_created,
            'total_tasks_completed': self.total_tasks_completed,
            'total_tasks_failed': self.total_tasks_failed,
            'success_rate': (self.total_tasks_completed / self.total_tasks_created 
                           if self.total_tasks_created > 0 else 0)
        }


class ConcurrentProcessor:
    """并发处理器"""
    
    def __init__(self, 
                 max_workers: int = 4,
                 max_concurrent_async: int = 100,
                 enable_monitoring: bool = True):
        """
        初始化并发处理器
        
        Args:
            max_workers: 最大线程工作数
            max_concurrent_async: 最大异步并发数
            enable_monitoring: 是否启用监控
        """
        self.max_workers = max_workers
        self.enable_monitoring = enable_monitoring
        
        self.logger = get_logger('concurrent_processor')
        
        # 线程池管理器
        self.thread_pool = ThreadPoolManager(
            max_workers=max_workers,
            enable_monitoring=enable_monitoring
        )
        
        # 异步任务管理器
        self.async_manager = AsyncTaskManager(max_concurrent=max_concurrent_async)
        
        self.logger.info("并发处理器初始化完成")
    
    def process_batch_sync(self, 
                          items: List[Any],
                          process_func: Callable,
                          batch_size: Optional[int] = None,
                          show_progress: bool = False) -> List[Any]:
        """批量同步处理"""
        if not items:
            return []
        
        batch_size = batch_size or min(len(items), self.max_workers * 2)
        
        results = []
        
        # 分批处理
        for i in range(0, len(items), batch_size):
            batch = items[i:i + batch_size]
            batch_results = []
            
            # 提交批次中的每个项目
            futures = []
            for j, item in enumerate(batch):
                task_id = f"batch_{i//batch_size}_item_{j}"
                
                def process_item(item_copy, task_id_copy):
                    return process_func(item_copy)
                
                future_id = self.thread_pool.submit_function(
                    process_item,
                    task_id,
                    (item,),
                    priority=TaskPriority.NORMAL
                )
                futures.append((task_id, future_id))
            
            # 等待批次完成
            for task_id, future_id in futures:
                try:
                    result = self.thread_pool.wait_for_task(future_id, timeout=300)
                    batch_results.append(result)
                except Exception as e:
                    self.logger.error(f"批次处理失败 {task_id}: {e}")
                    batch_results.append(None)
            
            results.extend(batch_results)
            
            if show_progress:
                progress = min(100, (i + batch_size) / len(items) * 100)
                self.logger.info(f"处理进度: {progress:.1f}% ({i + len(batch)}/{len(items)})")
        
        return results
    
    async def process_batch_async(self,
                                 items: List[Any],
                                 process_func: Callable[[Any], Awaitable],
                                 batch_size: Optional[int] = None,
                                 show_progress: bool = False) -> List[Any]:
        """批量异步处理"""
        if not items:
            return []
        
        batch_size = batch_size or self.async_manager.max_concurrent
        
        results = []
        
        # 分批处理
        for i in range(0, len(items), batch_size):
            batch = items[i:i + batch_size]
            
            # 创建异步任务
            tasks = []
            for j, item in enumerate(batch):
                async def process_item_async(item_copy):
                    return await process_func(item_copy)
                
                task_id = f"async_batch_{i//batch_size}_item_{j}"
                task = self.async_manager.submit_async_task(
                    process_item_async(item),
                    task_id
                )
                tasks.append(task)
            
            # 等待批次完成
            batch_results = await asyncio.gather(*tasks, return_exceptions=True)
            
            # 处理结果
            for result in batch_results:
                if isinstance(result, Exception):
                    self.logger.error(f"异步处理失败: {result}")
                    results.append(None)
                else:
                    results.append(result)
            
            if show_progress:
                progress = min(100, (i + batch_size) / len(items) * 100)
                self.logger.info(f"异步处理进度: {progress:.1f}% ({i + len(batch)}/{len(items)})")
        
        return results
    
    def get_performance_stats(self) -> Dict[str, Any]:
        """获取性能统计"""
        thread_stats = self.thread_pool.get_stats()
        async_stats = self.async_manager.get_stats()
        
        return {
            'timestamp': datetime.now().isoformat(),
            'thread_pool': thread_stats,
            'async_tasks': async_stats,
            'system_info': {
                'cpu_count': psutil.cpu_count(),
                'memory_total_gb': psutil.virtual_memory().total / 1024 / 1024 / 1024,
                'cpu_usage': psutil.cpu_percent(),
                'memory_usage_percent': psutil.virtual_memory().percent
            }
        }
    
    def shutdown(self):
        """关闭并发处理器"""
        self.logger.info("关闭并发处理器...")
        self.thread_pool.shutdown()
        self.logger.info("并发处理器已关闭")


# 全局并发处理器实例
_concurrent_processor: Optional[ConcurrentProcessor] = None
_processor_lock = threading.Lock()


def get_concurrent_processor(config: Optional[Dict[str, Any]] = None) -> ConcurrentProcessor:
    """获取并发处理器实例"""
    global _concurrent_processor
    
    with _processor_lock:
        if _concurrent_processor is None:
            if config:
                max_workers = config.get('max_workers', 4)
                max_concurrent_async = config.get('max_concurrent_async', 100)
            else:
                max_workers = min(psutil.cpu_count() * 2, 8)
                max_concurrent_async = 100
            
            _concurrent_processor = ConcurrentProcessor(
                max_workers=max_workers,
                max_concurrent_async=max_concurrent_async
            )
        
        return _concurrent_processor


@profile_function
def process_in_parallel(items: List[Any], 
                       process_func: Callable,
                       use_async: bool = False,
                       **kwargs) -> List[Any]:
    """并行处理便利函数"""
    processor = get_concurrent_processor()
    
    if use_async:
        # 异步处理需要事件循环
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                # 在新线程中运行异步处理
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor() as executor:
                    future = executor.submit(
                        asyncio.run,
                        processor.process_batch_async(items, process_func, **kwargs)
                    )
                    return future.result()
            else:
                return asyncio.run(
                    processor.process_batch_async(items, process_func, **kwargs)
                )
        except RuntimeError:
            # 没有事件循环，创建一个新的
            return asyncio.run(
                processor.process_batch_async(items, process_func, **kwargs)
            )
    else:
        return processor.process_batch_sync(items, process_func, **kwargs)


if __name__ == "__main__":
    import time
    import random
    
    def test_task(x):
        """测试任务函数"""
        time.sleep(random.uniform(0.1, 0.5))
        return x * 2
    
    async def test_async_task(x):
        """测试异步任务函数"""
        await asyncio.sleep(random.uniform(0.1, 0.5))
        return x * 3
    
    def test_concurrent_processor():
        """测试并发处理器"""
        processor = get_concurrent_processor()
        
        # 测试数据
        test_items = list(range(20))
        
        print("1. 测试同步批量处理...")
        start_time = time.time()
        results_sync = processor.process_batch_sync(
            test_items, 
            test_task, 
            batch_size=5, 
            show_progress=True
        )
        sync_time = time.time() - start_time
        print(f"同步处理完成，耗时: {sync_time:.2f}秒，结果数: {len(results_sync)}")
        
        print("\n2. 测试异步批量处理...")
        start_time = time.time()
        
        async def run_async_test():
            return await processor.process_batch_async(
                test_items, 
                test_async_task, 
                batch_size=5, 
                show_progress=True
            )
        
        results_async = asyncio.run(run_async_test())
        async_time = time.time() - start_time
        print(f"异步处理完成，耗时: {async_time:.2f}秒，结果数: {len(results_async)}")
        
        print("\n3. 性能统计...")
        stats = processor.get_performance_stats()
        print(f"性能统计: {json.dumps(stats, indent=2, default=str)}")
        
        # 关闭处理器
        processor.shutdown()
        print("\n并发处理器测试完成")
    
    # 运行测试
    print("并发处理优化测试")
    print("=" * 50)
    test_concurrent_processor()