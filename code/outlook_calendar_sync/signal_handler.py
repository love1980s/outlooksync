"""
信号处理和优雅关闭模块
处理系统信号，确保服务能够优雅地关闭
"""
import signal
import sys
import threading
import time
import atexit
from typing import Callable, Optional, Dict, Any
from dataclasses import dataclass
from enum import Enum
from logger import get_logger


class SignalType(Enum):
    """信号类型"""
    SIGTERM = "SIGTERM"
    SIGINT = "SIGINT" 
    SIGBREAK = "SIGBREAK"
    SIGABRT = "SIGABRT"


class ShutdownPhase(Enum):
    """关闭阶段"""
    REQUESTED = "requested"
    PREPARING = "preparing"
    STOPPING_SERVICES = "stopping_services"
    CLEANING_RESOURCES = "cleaning_resources"
    FINALIZING = "finalizing"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class ShutdownContext:
    """关闭上下文"""
    phase: ShutdownPhase
    start_time: float
    timeout: float
    forced: bool = False
    error: Optional[str] = None
    steps_completed: list = None
    
    def __post_init__(self):
        if self.steps_completed is None:
            self.steps_completed = []


class SignalHandler:
    """信号处理器"""
    
    def __init__(self, shutdown_timeout: float = 30.0):
        self.logger = get_logger("signal_handler")
        self.shutdown_timeout = shutdown_timeout
        self.shutdown_context: Optional[ShutdownContext] = None
        self.shutdown_event = threading.Event()
        self._shutdown_handlers: list[Callable] = []
        self._main_thread_lock = threading.Lock()
        self._shutdown_initiated = False
        
        # 注册退出处理器
        atexit.register(self._atexit_handler)
        
        # 注册信号处理器
        self._register_signal_handlers()
    
    def _register_signal_handlers(self):
        """注册信号处理器"""
        if sys.platform == "win32":
            # Windows 信号
            signal.signal(signal.SIGTERM, self._signal_handler)
            signal.signal(signal.SIGINT, self._signal_handler)
            signal.signal(signal.SIGBREAK, self._signal_handler)
        else:
            # Unix 信号
            signal.signal(signal.SIGTERM, self._signal_handler)
            signal.signal(signal.SIGINT, self._signal_handler)
            signal.signal(signal.SIGQUIT, self._signal_handler)
            signal.signal(signal.SIGHUP, self._signal_handler)
    
    def _signal_handler(self, signum, frame):
        """信号处理器"""
        signal_name = SignalType(signum).name if hasattr(signal, str(signum)) else str(signum)
        
        self.logger.info(
            "Received shutdown signal",
            signal=signal_name,
            signal_number=signum
        )
        
        # 启动关闭流程
        self.initiate_shutdown(signal_name)
    
    def _atexit_handler(self):
        """退出处理器"""
        if self._shutdown_initiated:
            self.logger.info("Application exit completed")
        else:
            self.logger.warning("Application exit without proper shutdown")
    
    def register_shutdown_handler(self, handler: Callable, priority: int = 0):
        """
        注册关闭处理器
        
        Args:
            handler: 关闭处理器函数，会接收ShutdownContext参数
            priority: 优先级，数字越小优先级越高
        """
        self._shutdown_handlers.append((priority, handler))
        # 按优先级排序
        self._shutdown_handlers.sort(key=lambda x: x[0])
    
    def initiate_shutdown(self, reason: str = "signal", timeout: Optional[float] = None):
        """启动关闭流程"""
        if self._shutdown_initiated:
            self.logger.warning("Shutdown already initiated, ignoring additional request")
            return
        
        with self._main_thread_lock:
            if self._shutdown_initiated:
                return
            
            self._shutdown_initiated = True
        
        self.logger.info(
            "Initiating graceful shutdown",
            reason=reason,
            timeout=timeout or self.shutdown_timeout
        )
        
        # 设置关闭上下文
        self.shutdown_context = ShutdownContext(
            phase=ShutdownPhase.REQUESTED,
            start_time=time.time(),
            timeout=timeout or self.shutdown_timeout
        )
        
        # 在单独线程中执行关闭，避免阻塞信号处理
        shutdown_thread = threading.Thread(target=self._execute_shutdown, name="ShutdownThread")
        shutdown_thread.daemon = True
        shutdown_thread.start()
        
        # 设置关闭事件
        self.shutdown_event.set()
    
    def _execute_shutdown(self):
        """执行关闭流程"""
        if not self.shutdown_context:
            return
        
        context = self.shutdown_context
        context.phase = ShutdownPhase.PREPARING
        
        try:
            self.logger.info("Starting graceful shutdown sequence")
            
            # 阶段1: 停止服务
            context.phase = ShutdownPhase.STOPPING_SERVICES
            self._execute_shutdown_handlers("stopping_services")
            
            # 阶段2: 清理资源
            context.phase = ShutdownPhase.CLEANING_RESOURCES
            self._execute_shutdown_handlers("cleaning_resources")
            
            # 阶段3: 最终化
            context.phase = ShutdownPhase.FINALIZING
            self._execute_shutdown_handlers("finalizing")
            
            context.phase = ShutdownPhase.COMPLETED
            
            self.logger.info("Graceful shutdown completed successfully")
            
        except Exception as e:
            context.phase = ShutdownPhase.FAILED
            context.error = str(e)
            
            self.logger.error(
                "Graceful shutdown failed, forcing exit",
                error=str(e),
                exc_info=True
            )
            
            # 如果优雅关闭失败，强制退出
            self._force_exit()
    
    def _execute_shutdown_handlers(self, phase_name: str):
        """执行关闭处理器"""
        if not self.shutdown_context:
            return
        
        context = self.shutdown_context
        context.steps_completed.append(phase_name)
        
        self.logger.info(
            f"Executing {phase_name} handlers",
            handlers_count=len(self._shutdown_handlers)
        )
        
        for priority, handler in self._shutdown_handlers:
            try:
                start_time = time.time()
                
                # 设置当前阶段
                context.phase = ShutdownPhase(phase_name)
                
                # 执行处理器
                handler(context)
                
                elapsed = time.time() - start_time
                self.logger.debug(
                    f"Handler completed for {phase_name}",
                    handler=handler.__name__,
                    elapsed_ms=elapsed * 1000
                )
                
                # 检查是否超时
                if time.time() - context.start_time > context.timeout:
                    self.logger.warning(
                        f"Shutdown timeout reached during {phase_name}",
                        elapsed=(time.time() - context.start_time)
                    )
                    break
                    
            except Exception as e:
                self.logger.error(
                    f"Handler failed for {phase_name}",
                    handler=handler.__name__,
                    error=str(e),
                    exc_info=True
                )
                
                # 继续执行其他处理器
    
    def _force_exit(self):
        """强制退出"""
        self.logger.warning("Forcing application exit")
        # 给一小段时间让日志写入
        time.sleep(0.1)
        sys.exit(1)
    
    def wait_for_shutdown(self, timeout: Optional[float] = None) -> bool:
        """
        等待关闭完成
        
        Args:
            timeout: 超时时间
            
        Returns:
            是否在超时前完成关闭
        """
        if not self._shutdown_initiated:
            return False
        
        timeout = timeout or self.shutdown_timeout
        return self.shutdown_event.wait(timeout)
    
    def is_shutdown_requested(self) -> bool:
        """检查是否请求了关闭"""
        return self._shutdown_initiated
    
    def get_shutdown_status(self) -> Optional[Dict[str, Any]]:
        """获取关闭状态"""
        if not self.shutdown_context:
            return None
        
        elapsed = time.time() - self.shutdown_context.start_time
        
        return {
            "phase": self.shutdown_context.phase.value,
            "elapsed_seconds": elapsed,
            "timeout_seconds": self.shutdown_context.timeout,
            "forced": self.shutdown_context.forced,
            "error": self.shutdown_context.error,
            "steps_completed": self.shutdown_context.steps_completed,
            "completed": self.shutdown_context.phase == ShutdownPhase.COMPLETED
        }


class GracefulServer:
    """优雅服务器基类"""
    
    def __init__(self, shutdown_timeout: float = 30.0):
        self.logger = get_logger("graceful_server")
        self.signal_handler = SignalHandler(shutdown_timeout)
        self._running = False
        
        # 注册基本关闭处理器
        self.signal_handler.register_shutdown_handler(self._stop_services, priority=10)
        self.signal_handler.register_shutdown_handler(self._cleanup_resources, priority=20)
        self.signal_handler.register_shutdown_handler(self._finalize, priority=30)
    
    def start(self):
        """启动服务器"""
        self.logger.info("Starting graceful server")
        self._running = True
        
        try:
            self._run()
        except KeyboardInterrupt:
            self.logger.info("Received keyboard interrupt")
        finally:
            self._running = False
            self.logger.info("Server stopped")
    
    def _run(self):
        """运行服务器主循环"""
        while self._running and not self.signal_handler.is_shutdown_requested():
            try:
                self._main_loop_iteration()
                time.sleep(0.1)  # 避免CPU占用过高
            except Exception as e:
                self.logger.error(
                    "Error in main loop",
                    error=str(e),
                    exc_info=True
                )
                time.sleep(1)  # 出错时稍作等待
    
    def _main_loop_iteration(self):
        """主循环迭代 - 子类实现"""
        pass
    
    def stop(self):
        """停止服务器"""
        self.logger.info("Stopping graceful server")
        self._running = False
        self.signal_handler.initiate_shutdown("manual_stop")
    
    def _stop_services(self, context):
        """停止服务 - 子类实现"""
        self.logger.info("Stopping services")
    
    def _cleanup_resources(self, context):
        """清理资源 - 子类实现"""
        self.logger.info("Cleaning up resources")
    
    def _finalize(self, context):
        """最终化 - 子类实现"""
        self.logger.info("Finalizing shutdown")


class WindowsSignalHandler(SignalHandler):
    """Windows特定的信号处理器"""
    
    def __init__(self, shutdown_timeout: float = 30.0):
        super().__init__(shutdown_timeout)
        self.logger = get_logger("windows_signal_handler")
    
    def _register_signal_handlers(self):
        """注册Windows信号处理器"""
        # Windows 特定的信号
        signal.signal(signal.SIGTERM, self._signal_handler)
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGBREAK, self._signal_handler)
        
        # 注册Windows控制台事件处理器
        if sys.platform == "win32":
            try:
                import msvcrt
                import win32api
                win32api.SetConsoleCtrlHandler(self._console_ctrl_handler, True)
            except ImportError:
                self.logger.warning("pywin32 not available, console event handling limited")
    
    def _console_ctrl_handler(self, ctrl_type):
        """Windows控制台事件处理器"""
        ctrl_types = {
            0: "CTRL_C_EVENT",
            1: "CTRL_BREAK_EVENT", 
            2: "CTRL_CLOSE_EVENT",
            3: "CTRL_LOGOFF_EVENT",
            5: "CTRL_SHUTDOWN_EVENT"
        }
        
        event_name = ctrl_types.get(ctrl_type, f"UNKNOWN_{ctrl_type}")
        
        self.logger.info(
            "Windows console event received",
            event=event_name,
            ctrl_type=ctrl_type
        )
        
        # 启动关闭流程
        self.initiate_shutdown(f"console_{event_name.lower()}")
        
        # 返回True表示已处理事件
        return True


# 便捷函数
def create_signal_handler(shutdown_timeout: float = 30.0) -> SignalHandler:
    """创建信号处理器"""
    if sys.platform == "win32":
        return WindowsSignalHandler(shutdown_timeout)
    else:
        return SignalHandler(shutdown_timeout)


def wait_for_signal(shutdown_timeout: float = 30.0) -> bool:
    """
    等待关闭信号
    
    Args:
        shutdown_timeout: 关闭超时时间
        
    Returns:
        是否收到关闭信号
    """
    handler = create_signal_handler(shutdown_timeout)
    return handler.shutdown_event.wait(shutdown_timeout)