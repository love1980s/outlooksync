"""
进程生命周期管理模块
管理进程的启动、停止、监控和故障恢复
"""
import os
import sys
import time
import psutil
import threading
import subprocess
import signal
from typing import Dict, List, Optional, Callable, Any
from dataclasses import dataclass, field
from enum import Enum
from datetime import datetime, timedelta
from logger import get_logger
from concurrent.futures import ThreadPoolExecutor, Future


class ProcessState(Enum):
    """进程状态"""
    UNKNOWN = "unknown"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"
    FAILED = "failed"
    RESTARTING = "restarting"


class RestartPolicy(Enum):
    """重启策略"""
    NEVER = "never"
    ALWAYS = "always"
    ON_FAILURE = "on_failure"
    DELAYED = "delayed"


@dataclass
class ProcessConfig:
    """进程配置"""
    name: str
    command: List[str]
    cwd: Optional[str] = None
    env: Dict[str, str] = field(default_factory=dict)
    auto_start: bool = True
    restart_policy: RestartPolicy = RestartPolicy.ON_FAILURE
    restart_delay: float = 5.0
    max_restarts: int = 3
    timeout: float = 30.0
    working_directory: Optional[str] = None
    priority: Optional[int] = None
    start_timeout: float = 10.0
    stop_timeout: float = 10.0
    health_check: Optional[Callable] = None
    health_check_interval: float = 30.0
    health_check_retries: int = 3
    stdout_file: Optional[str] = None
    stderr_file: Optional[str] = None


@dataclass
class ProcessInfo:
    """进程信息"""
    config: ProcessConfig
    state: ProcessState = ProcessState.UNKNOWN
    pid: Optional[int] = None
    process: Optional[subprocess.Popen] = None
    start_time: Optional[datetime] = None
    last_health_check: Optional[datetime] = None
    health_status: Dict[str, Any] = field(default_factory=dict)
    restart_count: int = 0
    last_restart: Optional[datetime] = None
    error_message: Optional[str] = None
    resource_usage: Dict[str, float] = field(default_factory=dict)


class ProcessManager:
    """进程管理器"""
    
    def __init__(self, max_workers: int = 4):
        self.logger = get_logger("process_manager")
        self.max_workers = max_workers
        self.processes: Dict[str, ProcessInfo] = {}
        self.executor = ThreadPoolExecutor(max_workers=max_workers)
        self.monitoring_thread: Optional[threading.Thread] = None
        self.monitoring_active = False
        self._lock = threading.Lock()
        
        # 启动监控
        self.start_monitoring()
    
    def add_process(self, config: ProcessConfig) -> bool:
        """
        添加进程
        
        Args:
            config: 进程配置
            
        Returns:
            是否添加成功
        """
        with self._lock:
            if config.name in self.processes:
                self.logger.warning(
                    "Process already exists",
                    process_name=config.name
                )
                return False
            
            process_info = ProcessInfo(config=config)
            self.processes[config.name] = process_info
            
            self.logger.info(
                "Process added",
                process_name=config.name,
                command=config.command
            )
            
            # 如果配置为自动启动，启动进程
            if config.auto_start:
                self.start_process(config.name)
            
            return True
    
    def remove_process(self, name: str, force: bool = False) -> bool:
        """
        移除进程
        
        Args:
            name: 进程名称
            force: 是否强制移除
            
        Returns:
            是否移除成功
        """
        with self._lock:
            if name not in self.processes:
                self.logger.warning(
                    "Process not found",
                    process_name=name
                )
                return False
            
            process_info = self.processes[name]
            
            # 如果进程正在运行，先停止
            if process_info.state in [ProcessState.RUNNING, ProcessState.STARTING]:
                if not self.stop_process(name, force=force):
                    self.logger.warning(
                        "Failed to stop process during removal",
                        process_name=name
                    )
                    if not force:
                        return False
            
            # 从管理器中移除
            del self.processes[name]
            
            self.logger.info(
                "Process removed",
                process_name=name
            )
            
            return True
    
    def start_process(self, name: str, timeout: Optional[float] = None) -> bool:
        """
        启动进程
        
        Args:
            name: 进程名称
            timeout: 超时时间
            
        Returns:
            是否启动成功
        """
        with self._lock:
            if name not in self.processes:
                self.logger.error(
                    "Process not found",
                    process_name=name
                )
                return False
            
            process_info = self.processes[name]
            config = process_info.config
            
            # 检查进程是否已经在运行
            if process_info.state in [ProcessState.RUNNING, ProcessState.STARTING]:
                self.logger.info(
                    "Process already running",
                    process_name=name,
                    state=process_info.state.value
                )
                return True
            
            self.logger.info(
                "Starting process",
                process_name=name,
                command=config.command
            )
            
            process_info.state = ProcessState.STARTING
            process_info.error_message = None
            
            try:
                # 准备环境变量
                env = os.environ.copy()
                env.update(config.env)
                
                # 准备启动参数
                kwargs = {
                    'args': config.command,
                    'cwd': config.cwd or config.working_directory,
                    'env': env,
                    'stdout': subprocess.PIPE,
                    'stderr': subprocess.PIPE,
                    'stdin': subprocess.PIPE
                }
                
                # 设置优先级
                if config.priority is not None:
                    kwargs['creationflags'] = config.priority
                
                # 设置输出文件
                if config.stdout_file:
                    kwargs['stdout'] = open(config.stdout_file, 'w', buffering=1, encoding='utf-8')
                if config.stderr_file:
                    kwargs['stderr'] = open(config.stderr_file, 'w', buffering=1, encoding='utf-8')
                
                # 启动进程
                process = subprocess.Popen(**kwargs)
                process_info.process = process
                process_info.pid = process.pid
                process_info.start_time = datetime.utcnow()
                
                # 等待进程启动
                wait_timeout = timeout or config.start_timeout
                try:
                    process.wait(timeout=wait_timeout)
                    # 进程立即退出了
                    process_info.state = ProcessState.FAILED
                    process_info.error_message = f"Process exited immediately with code {process.returncode}"
                    self.logger.error(
                        "Process exited immediately",
                        process_name=name,
                        return_code=process.returncode
                    )
                    return False
                    
                except subprocess.TimeoutExpired:
                    # 进程正在运行
                    process_info.state = ProcessState.RUNNING
                    self.logger.info(
                        "Process started successfully",
                        process_name=name,
                        pid=process.pid
                    )
                    return True
                    
            except Exception as e:
                process_info.state = ProcessState.FAILED
                process_info.error_message = str(e)
                
                self.logger.error(
                    "Failed to start process",
                    process_name=name,
                    error=str(e),
                    exc_info=True
                )
                return False
    
    def stop_process(self, name: str, timeout: Optional[float] = None, force: bool = False) -> bool:
        """
        停止进程
        
        Args:
            name: 进程名称
            timeout: 超时时间
            force: 是否强制停止
            
        Returns:
            是否停止成功
        """
        with self._lock:
            if name not in self.processes:
                self.logger.warning(
                    "Process not found",
                    process_name=name
                )
                return False
            
            process_info = self.processes[name]
            config = process_info.config
            
            if process_info.state not in [ProcessState.RUNNING, ProcessState.STARTING]:
                self.logger.info(
                    "Process not running",
                    process_name=name,
                    state=process_info.state.value
                )
                return True
            
            self.logger.info(
                "Stopping process",
                process_name=name,
                force=force
            )
            
            process_info.state = ProcessState.STOPPING
            
            try:
                process = process_info.process
                if not process:
                    process_info.state = ProcessState.STOPPED
                    return True
                
                wait_timeout = timeout or config.stop_timeout
                
                if not force:
                    # 优雅停止
                    try:
                        process.terminate()
                        process.wait(timeout=wait_timeout)
                        process_info.state = ProcessState.STOPPED
                        self.logger.info(
                            "Process terminated gracefully",
                            process_name=name
                        )
                        return True
                        
                    except subprocess.TimeoutExpired:
                        if not force:
                            self.logger.warning(
                                "Process did not terminate gracefully, forcing",
                                process_name=name
                            )
                        # 继续强制停止
                
                # 强制停止
                try:
                    process.kill()
                    process.wait(timeout=5)
                    process_info.state = ProcessState.STOPPED
                    self.logger.info(
                        "Process killed",
                        process_name=name
                    )
                    return True
                    
                except subprocess.TimeoutExpired:
                    # 进程无法强制停止
                    process_info.state = ProcessState.FAILED
                    process_info.error_message = "Failed to kill process"
                    self.logger.error(
                        "Failed to kill process",
                        process_name=name
                    )
                    return False
                    
            except Exception as e:
                process_info.state = ProcessState.FAILED
                process_info.error_message = str(e)
                
                self.logger.error(
                    "Error stopping process",
                    process_name=name,
                    error=str(e),
                    exc_info=True
                )
                return False
    
    def restart_process(self, name: str) -> bool:
        """
        重启进程
        
        Args:
            name: 进程名称
            
        Returns:
            是否重启成功
        """
        with self._lock:
            if name not in self.processes:
                self.logger.warning(
                    "Process not found",
                    process_name=name
                )
                return False
            
            process_info = self.processes[name]
            config = process_info.config
            
            # 检查重启次数限制
            if process_info.restart_count >= config.max_restarts:
                self.logger.error(
                    "Maximum restart count reached",
                    process_name=name,
                    restart_count=process_info.restart_count,
                    max_restarts=config.max_restarts
                )
                return False
            
            self.logger.info(
                "Restarting process",
                process_name=name,
                restart_count=process_info.restart_count + 1
            )
            
            process_info.state = ProcessState.RESTARTING
            process_info.restart_count += 1
            process_info.last_restart = datetime.utcnow()
            
            # 停止现有进程
            if not self.stop_process(name):
                self.logger.warning(
                    "Failed to stop process for restart",
                    process_name=name
                )
                return False
            
            # 延迟重启
            if config.restart_delay > 0:
                time.sleep(config.restart_delay)
            
            # 启动新进程
            success = self.start_process(name)
            
            if not success:
                self.logger.error(
                    "Failed to restart process",
                    process_name=name
                )
                process_info.state = ProcessState.FAILED
            
            return success
    
    def get_process_info(self, name: str) -> Optional[ProcessInfo]:
        """获取进程信息"""
        return self.processes.get(name)
    
    def list_processes(self) -> List[ProcessInfo]:
        """列出所有进程"""
        return list(self.processes.values())
    
    def get_running_processes(self) -> List[ProcessInfo]:
        """获取运行中的进程"""
        return [p for p in self.processes.values() if p.state == ProcessState.RUNNING]
    
    def check_process_health(self, process_info: ProcessInfo) -> bool:
        """检查进程健康状态"""
        if not process_info.config.health_check:
            return True
        
        try:
            # 检查进程是否还在运行
            if process_info.process:
                poll = process_info.process.poll()
                if poll is not None:
                    # 进程已经退出
                    return False
            
            # 执行自定义健康检查
            result = process_info.config.health_check(process_info)
            process_info.last_health_check = datetime.utcnow()
            process_info.health_status = {
                "healthy": result,
                "timestamp": process_info.last_health_check.isoformat()
            }
            
            return result
            
        except Exception as e:
            self.logger.error(
                "Health check failed",
                process_name=process_info.config.name,
                error=str(e),
                exc_info=True
            )
            process_info.health_status = {
                "healthy": False,
                "error": str(e),
                "timestamp": datetime.utcnow().isoformat()
            }
            return False
    
    def start_monitoring(self):
        """启动监控"""
        if self.monitoring_active:
            return
        
        self.monitoring_active = True
        self.monitoring_thread = threading.Thread(
            target=self._monitoring_loop,
            name="ProcessMonitor"
        )
        self.monitoring_thread.daemon = True
        self.monitoring_thread.start()
        
        self.logger.info("Process monitoring started")
    
    def stop_monitoring(self):
        """停止监控"""
        self.monitoring_active = False
        
        if self.monitoring_thread:
            self.monitoring_thread.join(timeout=5)
        
        self.logger.info("Process monitoring stopped")
    
    def _monitoring_loop(self):
        """监控循环"""
        while self.monitoring_active:
            try:
                current_time = datetime.utcnow()
                
                for name, process_info in list(self.processes.items()):
                    try:
                        # 检查运行中的进程
                        if process_info.state == ProcessState.RUNNING:
                            # 检查进程是否仍在运行
                            if process_info.process:
                                poll = process_info.process.poll()
                                if poll is not None:
                                    # 进程已经退出
                                    process_info.state = ProcessState.FAILED
                                    process_info.error_message = f"Process exited with code {poll}"
                                    
                                    self.logger.warning(
                                        "Process unexpectedly exited",
                                        process_name=name,
                                        exit_code=poll
                                    )
                                    
                                    # 根据重启策略处理
                                    self._handle_process_failure(process_info)
                                    
                                    continue
                            
                            # 检查资源使用情况
                            self._update_resource_usage(process_info)
                            
                            # 执行健康检查
                            if process_info.config.health_check_interval > 0:
                                time_since_last_check = (
                                    current_time - (process_info.last_health_check or datetime.min)
                                ).total_seconds()
                                
                                if time_since_last_check >= process_info.config.health_check_interval:
                                    healthy = self.check_process_health(process_info)
                                    
                                    if not healthy:
                                        self.logger.warning(
                                            "Process health check failed",
                                            process_name=name
                                        )
                                        
                                        # 可以实现健康检查失败的重启逻辑
                        
                    except Exception as e:
                        self.logger.error(
                            "Error monitoring process",
                            process_name=name,
                            error=str(e),
                            exc_info=True
                        )
                
                time.sleep(5)  # 每5秒检查一次
                
            except Exception as e:
                self.logger.error(
                    "Error in monitoring loop",
                    error=str(e),
                    exc_info=True
                )
                time.sleep(10)
    
    def _handle_process_failure(self, process_info: ProcessInfo):
        """处理进程失败"""
        config = process_info.config
        
        # 根据重启策略决定是否重启
        should_restart = False
        
        if config.restart_policy == RestartPolicy.ALWAYS:
            should_restart = True
        elif config.restart_policy == RestartPolicy.ON_FAILURE:
            should_restart = True
        elif config.restart_policy == RestartPolicy.DELAYED:
            # 延迟重启逻辑
            should_restart = True
        
        if should_restart and process_info.restart_count < config.max_restarts:
            self.logger.info(
                "Scheduling process restart",
                process_name=config.name,
                restart_count=process_info.restart_count + 1
            )
            
            # 在后台线程中执行重启
            def restart_worker():
                time.sleep(config.restart_delay)
                self.restart_process(config.name)
            
            thread = threading.Thread(target=restart_worker)
            thread.daemon = True
            thread.start()
        else:
            process_info.state = ProcessState.FAILED
    
    def _update_resource_usage(self, process_info: ProcessInfo):
        """更新资源使用情况"""
        try:
            if process_info.process and process_info.pid:
                try:
                    psutil_process = psutil.Process(process_info.pid)
                    process_info.resource_usage = {
                        "cpu_percent": psutil_process.cpu_percent(),
                        "memory_percent": psutil_process.memory_percent(),
                        "memory_info": psutil_process.memory_info()._asdict(),
                        "num_threads": psutil_process.num_threads(),
                        "create_time": psutil_process.create_time(),
                        "status": psutil_process.status()
                    }
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    # 进程可能已经不存在或没有权限访问
                    pass
        except Exception as e:
            self.logger.debug(
                "Error updating resource usage",
                process_name=process_info.config.name,
                error=str(e)
            )
    
    def shutdown(self):
        """关闭进程管理器"""
        self.logger.info("Shutting down process manager")
        
        # 停止监控
        self.stop_monitoring()
        
        # 停止所有进程
        with self._lock:
            for name in list(self.processes.keys()):
                self.stop_process(name, force=True)
        
        # 关闭线程池
        self.executor.shutdown(wait=True)
        
        self.logger.info("Process manager shutdown complete")


class WorkerPool:
    """工作进程池"""
    
    def __init__(self, 
                 max_workers: int = 4,
                 worker_config: Optional[ProcessConfig] = None):
        self.max_workers = max_workers
        self.worker_config = worker_config or ProcessConfig(
            name="worker",
            command=[sys.executable, "-m", "worker"],
        )
        self.process_manager = ProcessManager(max_workers=max_workers)
        self.logger = get_logger("worker_pool")
    
    def start_pool(self):
        """启动工作进程池"""
        self.logger.info(
            "Starting worker pool",
            max_workers=self.max_workers
        )
        
        # 创建工作进程
        for i in range(self.max_workers):
            worker_config = ProcessConfig(
                name=f"worker-{i}",
                command=self.worker_config.command,
                cwd=self.worker_config.cwd,
                env=self.worker_config.env,
                auto_start=True,
                restart_policy=RestartPolicy.ON_FAILURE,
                max_restarts=10,  # 工作进程可以更多次重启
            )
            
            self.process_manager.add_process(worker_config)
    
    def stop_pool(self):
        """停止工作进程池"""
        self.logger.info("Stopping worker pool")
        self.process_manager.shutdown()
    
    def get_worker_status(self) -> Dict[str, Any]:
        """获取工作进程状态"""
        workers = self.process_manager.list_processes()
        return {
            "total_workers": len(workers),
            "running_workers": len(self.process_manager.get_running_processes()),
            "workers": [
                {
                    "name": w.config.name,
                    "state": w.state.value,
                    "pid": w.pid,
                    "restart_count": w.restart_count,
                    "resource_usage": w.resource_usage
                }
                for w in workers
            ]
        }