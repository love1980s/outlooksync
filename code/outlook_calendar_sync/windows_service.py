"""
Windows服务包装器模块
提供Windows服务的实现，支持服务安装、启动、停止和配置
"""
import os
import sys
import time
import threading
import logging
from typing import Optional, Dict, Any
from datetime import datetime

# Windows特定导入
try:
    import win32serviceutil
    import win32service
    import win32event
    import win32timezone
    import servicemanager
    import pywintypes
    WINDOWS_AVAILABLE = True
except ImportError:
    WINDOWS_AVAILABLE = False
    win32service = None
    win32event = None

from logger import get_logger
from signal_handler import SignalHandler, ShutdownContext
from config import Config


class WindowsService(win32serviceutil.ServiceFramework if WINDOWS_AVAILABLE else object):
    """Windows服务基类"""
    
    if WINDOWS_AVAILABLE:
        _svc_name_ = "OutlookCalendarSync"
        _svc_display_name_ = "Outlook Calendar Sync Service"
        _svc_description_ = "Windows service for Outlook calendar synchronization"
    
    def __init__(self, args=None):
        if not WINDOWS_AVAILABLE:
            raise ImportError("pywin32 not available. Windows service requires Windows platform.")
        
        super().__init__(args)
        self.logger = get_logger("windows_service")
        self.config = Config.from_environment()
        self.signal_handler = SignalHandler(shutdown_timeout=30.0)
        self.service_stopped = win32event.CreateEvent(None, 0, 0, None)
        self.is_running = False
        self.service_thread: Optional[threading.Thread] = None
        
        # 注册关闭处理器
        self.signal_handler.register_shutdown_handler(self._service_shutdown_handler, priority=10)
        
        self.logger.info(
            "Windows service initialized",
            service_name=self._svc_name_
        )
    
    def SvcStop(self):
        """停止服务"""
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
        self.is_running = False
        
        self.logger.info("Windows service stop requested")
        
        # 触发停止事件
        win32event.SetEvent(self.service_stopped)
        
        # 启动关闭流程
        self.signal_handler.initiate_shutdown("service_stop")
    
    def SvcShutdown(self):
        """系统关闭时的服务处理"""
        self.logger.info("Windows system shutdown detected")
        self.SvcStop()
    
    def SvcDoRun(self):
        """服务运行主循环"""
        self.ReportServiceStatus(win32service.SERVICE_RUNNING)
        
        self.logger.info("Windows service started")
        
        try:
            # 服务启动处理
            self._service_startup()
            
            # 运行主循环
            self._service_main_loop()
            
        except Exception as e:
            self.logger.error(
                "Windows service error",
                error=str(e),
                exc_info=True
            )
        finally:
            # 服务关闭处理
            self._service_shutdown()
    
    def _service_startup(self):
        """服务启动处理"""
        self.is_running = True
        
        # 验证配置
        config_errors = self.config.validate()
        if config_errors:
            for error in config_errors:
                self.logger.error(f"Configuration error: {error}")
            raise RuntimeError("Service configuration is invalid")
        
        # 启动监控服务
        if self.config.service.enable_health_endpoints:
            self._start_health_service()
        
        # 启动工作线程
        self.service_thread = threading.Thread(
            target=self._service_worker_thread,
            name="ServiceWorker"
        )
        self.service_thread.daemon = True
        self.service_thread.start()
        
        # 记录服务状态
        self._log_service_status("started")
    
    def _service_main_loop(self):
        """服务主循环"""
        try:
            while self.is_running:
                # 等待停止信号或超时
                rc = win32event.WaitForSingleObject(
                    self.service_stopped, 
                    self.config.service.work_interval_ms
                )
                
                # 检查关闭状态
                if self.signal_handler.is_shutdown_requested():
                    break
                
                # 检查服务状态
                if not self.is_running:
                    break
                
                # 定期健康检查
                self._perform_periodic_health_check()
                
                # 写入心跳日志
                self._log_service_heartbeat()
                
        except Exception as e:
            self.logger.error(
                "Error in service main loop",
                error=str(e),
                exc_info=True
            )
    
    def _service_worker_thread(self):
        """服务工作线程"""
        try:
            self.logger.info("Service worker thread started")
            
            while self.is_running and not self.signal_handler.is_shutdown_requested():
                try:
                    # 执行工作逻辑
                    self._execute_work_cycle()
                    
                    # 等待下一次执行
                    time.sleep(self.config.service.work_interval_ms / 1000.0)
                    
                except Exception as e:
                    self.logger.error(
                        "Error in work cycle",
                        error=str(e),
                        exc_info=True
                    )
                    
                    # 工作循环错误时短暂等待
                    time.sleep(5)
            
            self.logger.info("Service worker thread stopped")
            
        except Exception as e:
            self.logger.error(
                "Service worker thread error",
                error=str(e),
                exc_info=True
            )
    
    def _service_shutdown(self):
        """服务关闭处理"""
        self.logger.info("Windows service shutting down")
        
        self.is_running = False
        
        # 等待工作线程结束
        if self.service_thread and self.service_thread.is_alive():
            self.service_thread.join(timeout=10)
        
        # 关闭健康检查服务
        self._stop_health_service()
        
        # 记录服务状态
        self._log_service_status("stopped")
        
        self.logger.info("Windows service shutdown complete")
    
    def _service_shutdown_handler(self, context: ShutdownContext):
        """服务关闭处理器"""
        self.logger.info(
            "Service shutdown handler called",
            phase=context.phase.value
        )
        
        if context.phase.value == "stopping_services":
            self.is_running = False
            win32event.SetEvent(self.service_stopped)
    
    def _start_health_service(self):
        """启动健康检查服务"""
        try:
            # 这里应该启动健康检查HTTP服务器
            # 由于在服务中运行，需要在单独的线程中启动
            health_thread = threading.Thread(
                target=self._run_health_server,
                name="HealthServer",
                daemon=True
            )
            health_thread.start()
            
            self.logger.info("Health check service started")
            
        except Exception as e:
            self.logger.error(
                "Failed to start health check service",
                error=str(e),
                exc_info=True
            )
    
    def _stop_health_service(self):
        """停止健康检查服务"""
        self.logger.info("Stopping health check service")
        # 健康检查服务会在主服务停止时自动关闭
    
    def _run_health_server(self):
        """运行健康检查服务器"""
        try:
            from health_check import HealthCheckServer, create_default_health_manager
            
            health_manager = create_default_health_manager()
            health_server = HealthCheckServer(
                host="127.0.0.1",
                port=self.config.service.health_check_port,
                health_manager=health_manager
            )
            
            health_server.start()
            
        except Exception as e:
            self.logger.error(
                "Health check server error",
                error=str(e),
                exc_info=True
            )
    
    def _execute_work_cycle(self):
        """执行工作周期"""
        try:
            # 这里实现具体的工作逻辑
            # 例如：检查Outlook、同步日历等
            
            # 模拟工作负载
            work_start = time.time()
            
            # TODO: 实现Outlook集成和日历同步逻辑
            self._simulate_work()
            
            work_duration = time.time() - work_start
            
            self.logger.debug(
                "Work cycle completed",
                duration_ms=work_duration * 1000
            )
            
        except Exception as e:
            self.logger.error(
                "Work cycle error",
                error=str(e),
                exc_info=True
            )
    
    def _simulate_work(self):
        """模拟工作负载 - 实际实现中替换为真实逻辑"""
        # 短暂休眠模拟工作
        time.sleep(0.1)
        
        # 随机抛出异常模拟故障
        import random
        if random.random() < 0.01:  # 1%概率出错
            raise RuntimeError("Simulated work error")
    
    def _perform_periodic_health_check(self):
        """执行定期健康检查"""
        try:
            # 检查内存使用
            import psutil
            process = psutil.Process()
            memory_mb = process.memory_info().rss / (1024 * 1024)
            
            if memory_mb > self.config.service.max_memory_usage_mb:
                self.logger.warning(
                    f"Memory usage exceeds limit: {memory_mb:.1f}MB > {self.config.service.max_memory_usage_mb}MB"
                )
            
            # 检查磁盘空间
            disk_usage = psutil.disk_usage('/')
            disk_percent = (disk_usage.used / disk_usage.total) * 100
            
            if disk_percent > (100 - self.config.service.min_disk_space_percentage):
                self.logger.warning(
                    f"Disk space low: {disk_percent:.1f}% used"
                )
            
        except Exception as e:
            self.logger.debug(
                "Health check error",
                error=str(e)
            )
    
    def _log_service_status(self, status: str):
        """记录服务状态"""
        try:
            import psutil
            
            process = psutil.Process()
            memory_mb = process.memory_info().rss / (1024 * 1024)
            
            self.logger.info(
                "Service status update",
                status=status,
                pid=process.pid,
                memory_mb=memory_mb,
                uptime_seconds=time.time() - process.create_time()
            )
            
        except Exception as e:
            self.logger.debug(
                "Status logging error",
                error=str(e)
            )
    
    def _log_service_heartbeat(self):
        """记录服务心跳"""
        self.logger.debug("Service heartbeat")
    
    def GetPerformanceCounter(self):
        """获取性能计数器"""
        return {
            "service_name": self._svc_name_,
            "status": "running" if self.is_running else "stopped",
            "timestamp": datetime.utcnow().isoformat()
        }


class WindowsServiceInstaller:
    """Windows服务安装器"""
    
    def __init__(self, config: Optional[Config] = None):
        self.config = config or Config.from_environment()
        self.logger = get_logger("service_installer")
    
    def install_service(self, 
                       service_class: type,
                       service_name: str = None,
                       display_name: str = None,
                       description: str = None,
                       start_type: str = "automatic",
                       dependencies: list = None) -> bool:
        """
        安装Windows服务
        
        Args:
            service_class: 服务类
            service_name: 服务名称
            display_name: 显示名称
            description: 描述
            start_type: 启动类型 (automatic, manual, disabled)
            dependencies: 依赖服务
            
        Returns:
            是否安装成功
        """
        if not WINDOWS_AVAILABLE:
            self.logger.error("Windows service installation requires Windows platform")
            return False
        
        try:
            service_name = service_name or service_class._svc_name_
            display_name = display_name or service_class._svc_display_name_
            description = description or service_class._svc_description_
            
            # 安装服务
            win32serviceutil.InstallService(
                service_class._reg_clsid_,
                service_class._svc_reg_class_,
                service_name,
                display_name=display_name,
                description=description,
                startType=start_type,
                dependencies=dependencies or []
            )
            
            self.logger.info(
                "Windows service installed",
                service_name=service_name,
                display_name=display_name
            )
            
            return True
            
        except Exception as e:
            self.logger.error(
                "Failed to install Windows service",
                error=str(e),
                exc_info=True
            )
            return False
    
    def uninstall_service(self, service_name: str) -> bool:
        """
        卸载Windows服务
        
        Args:
            service_name: 服务名称
            
        Returns:
            是否卸载成功
        """
        if not WINDOWS_AVAILABLE:
            self.logger.error("Windows service uninstallation requires Windows platform")
            return False
        
        try:
            # 停止服务
            try:
                win32serviceutil.StopService(service_name)
                time.sleep(2)
            except Exception:
                pass  # 服务可能已经停止
            
            # 卸载服务
            win32serviceutil.RemoveService(service_name)
            
            self.logger.info(
                "Windows service uninstalled",
                service_name=service_name
            )
            
            return True
            
        except Exception as e:
            self.logger.error(
                "Failed to uninstall Windows service",
                error=str(e),
                exc_info=True
            )
            return False
    
    def start_service(self, service_name: str) -> bool:
        """启动服务"""
        if not WINDOWS_AVAILABLE:
            return False
        
        try:
            win32serviceutil.StartService(service_name)
            self.logger.info(
                "Windows service started",
                service_name=service_name
            )
            return True
            
        except Exception as e:
            self.logger.error(
                "Failed to start Windows service",
                error=str(e),
                exc_info=True
            )
            return False
    
    def stop_service(self, service_name: str) -> bool:
        """停止服务"""
        if not WINDOWS_AVAILABLE:
            return False
        
        try:
            win32serviceutil.StopService(service_name)
            self.logger.info(
                "Windows service stopped",
                service_name=service_name
            )
            return True
            
        except Exception as e:
            self.logger.error(
                "Failed to stop Windows service",
                error=str(e),
                exc_info=True
            )
            return False
    
    def get_service_status(self, service_name: str) -> Optional[Dict[str, Any]]:
        """获取服务状态"""
        if not WINDOWS_AVAILABLE:
            return None
        
        try:
            import win32service
            
            # 打开服务管理器
            scm = win32service.OpenSCManager(None, None, win32service.SC_MANAGER_ENUMERATE_SERVICE)
            
            # 打开服务
            service = win32service.OpenService(
                scm, 
                service_name, 
                win32service.SERVICE_QUERY_STATUS
            )
            
            # 获取状态
            status = win32service.QueryServiceStatus(service)
            
            # 关闭句柄
            service.Close()
            scm.Close()
            
            # 解析状态
            status_map = {
                win32service.SERVICE_CONTINUE_PENDING: "continue_pending",
                win32service.SERVICE_PAUSE_PENDING: "pause_pending",
                win32service.SERVICE_PAUSED: "paused",
                win32service.SERVICE_RUNNING: "running",
                win32service.SERVICE_START_PENDING: "start_pending",
                win32service.SERVICE_STOP_PENDING: "stop_pending",
                win32service.SERVICE_STOPPED: "stopped"
            }
            
            return {
                "service_name": service_name,
                "status": status_map.get(status[1], "unknown"),
                "win32_exit_code": status[1],
                "service_specific_exit_code": status[2],
                "check_point": status[3],
                "wait_hint": status[4]
            }
            
        except Exception as e:
            self.logger.error(
                "Failed to get service status",
                service_name=service_name,
                error=str(e),
                exc_info=True
            )
            return None


class WindowsServiceWrapper:
    """Windows服务包装器 - 提供跨平台兼容性"""
    
    def __init__(self, config: Optional[Config] = None):
        self.config = config or Config.from_environment()
        self.logger = get_logger("service_wrapper")
        self.is_windows = WINDOWS_AVAILABLE
        self.service_instance = None
    
    def run_as_service(self, service_class: type):
        """作为Windows服务运行"""
        if not self.is_windows:
            self.logger.warning("Not running on Windows, service mode not available")
            return False
        
        try:
            # 初始化服务
            self.service_instance = service_class()
            
            # 运行服务
            win32serviceutil.HandleCommandLine(service_class)
            
            return True
            
        except Exception as e:
            self.logger.error(
                "Failed to run as Windows service",
                error=str(e),
                exc_info=True
            )
            return False
    
    def run_as_console(self, service_class: type):
        """作为控制台应用运行"""
        self.logger.info("Running in console mode")
        
        try:
            # 创建服务实例
            service = service_class()
            
            # 模拟服务运行
            service.SvcDoRun()
            
            return True
            
        except Exception as e:
            self.logger.error(
                "Failed to run as console application",
                error=str(e),
                exc_info=True
            )
            return False
    
    def install(self, service_class: type) -> bool:
        """安装服务"""
        installer = WindowsServiceInstaller(self.config)
        return installer.install_service(service_class)
    
    def uninstall(self, service_name: str) -> bool:
        """卸载服务"""
        installer = WindowsServiceInstaller(self.config)
        return installer.uninstall_service(service_name)


# 服务管理函数
def run_windows_service(service_class: type, config: Optional[Config] = None):
    """运行Windows服务"""
    wrapper = WindowsServiceWrapper(config)
    
    # 检查是否在Windows上运行
    if not WINDOWS_AVAILABLE:
        print("Error: This service requires Windows platform.")
        print("Please run on a Windows system with pywin32 installed.")
        return 1
    
    # 检查命令行参数
    if len(sys.argv) > 1:
        command = sys.argv[1].lower()
        
        if command == "install":
            wrapper.install(service_class)
            return 0
        elif command == "remove":
            wrapper.uninstall(service_class._svc_name_)
            return 0
        elif command == "start":
            installer = WindowsServiceInstaller(config)
            installer.start_service(service_class._svc_name_)
            return 0
        elif command == "stop":
            installer = WindowsServiceInstaller(config)
            installer.stop_service(service_class._svc_name_)
            return 0
        elif command == "debug":
            wrapper.run_as_console(service_class)
            return 0
    
    # 默认作为服务运行
    wrapper.run_as_service(service_class)
    return 0


def create_windows_service_class(service_impl):
    """创建Windows服务类"""
    if not WINDOWS_AVAILABLE:
        # 非Windows平台的占位符
        class MockWindowsService:
            _svc_name_ = "OutlookCalendarSync"
            _svc_display_name_ = "Outlook Calendar Sync Service"
            _svc_description_ = "Windows service for Outlook calendar synchronization"
            
            def __init__(self, args=None):
                pass
            
            def SvcDoRun(self):
                pass
            
            def SvcStop(self):
                pass
        
        return MockWindowsService
    
    # 创建实际的服务类
    class RealWindowsService(WindowsService):
        def __init__(self, args=None):
            super().__init__(args)
            self.service_impl = service_impl
        
        def _execute_work_cycle(self):
            # 调用实际的服务实现
            if hasattr(self.service_impl, 'execute_work_cycle'):
                self.service_impl.execute_work_cycle()
            else:
                super()._execute_work_cycle()
    
    return RealWindowsService