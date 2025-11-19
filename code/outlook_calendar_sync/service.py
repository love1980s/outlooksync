"""
主服务实现
Outlook日历同步服务的核心实现
"""
import os
import sys
import time
import threading
import queue
from typing import Optional, Dict, Any, List
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor

from logger import get_logger
from config import Config
from signal_handler import GracefulServer, ShutdownContext
from process_manager import ProcessManager, ProcessConfig, RestartPolicy
from health_check import (
    HealthCheckManager, HealthChecker, HealthStatus, CheckType,
    SystemHealthChecker, ProcessHealthChecker
)


class OutlookIntegration:
    """Outlook集成模块"""
    
    def __init__(self, config: Config):
        self.config = config
        self.logger = get_logger("outlook_integration")
        self.is_available = self._check_outlook_availability()
        
        if not self.is_available:
            self.logger.warning("Outlook integration not available")
    
    def _check_outlook_availability(self) -> bool:
        """检查Outlook可用性"""
        try:
            if os.name != 'nt':  # 非Windows系统
                return False
            
            # 检查是否有Outlook COM对象
            import win32com.client
            try:
                outlook = win32com.client.GetActiveObject("Outlook.Application")
                return True
            except:
                try:
                    outlook = win32com.client.Dispatch("Outlook.Application")
                    return True
                except:
                    return False
        except ImportError:
            return False
        except Exception as e:
            self.logger.debug(f"Outlook availability check failed: {e}")
            return False
    
    def get_calendar_events(self, days_ahead: int = 7) -> List[Dict[str, Any]]:
        """获取日历事件"""
        if not self.is_available:
            self.logger.warning("Outlook not available, returning empty events")
            return []
        
        try:
            import win32com.client
            import pythoncom
            
            # 获取Outlook应用实例
            outlook = win32com.client.GetActiveObject("Outlook.Application")
            namespace = outlook.GetNamespace("MAPI")
            
            # 获取默认日历文件夹
            calendar_folder = namespace.GetDefaultFolder(9)  # 9 = olFolderCalendar
            
            # 计算时间范围
            start_date = datetime.now()
            end_date = start_date + timedelta(days=days_ahead)
            
            # 获取事件
            items = calendar_folder.Items
            items.Sort("[Start]")
            items.IncludeRecurrences = True
            
            # 过滤事件
            restriction = f"[Start] >= '{start_date.strftime('%m/%d/%Y %I:%M %p')}' AND [End] <= '{end_date.strftime('%m/%d/%Y %I:%M %p')}'"
            filtered_items = items.Restrict(restriction)
            
            events = []
            for item in filtered_items:
                try:
                    event = {
                        'uid': getattr(item, 'EntryID', ''),
                        'subject': getattr(item, 'Subject', ''),
                        'start': getattr(item, 'Start', None),
                        'end': getattr(item, 'End', None),
                        'location': getattr(item, 'Location', ''),
                        'body': getattr(item, 'Body', ''),
                        'all_day': getattr(item, 'AllDayEvent', False),
                        'busy_status': getattr(item, 'BusyStatus', 0),
                        'categories': getattr(item, 'Categories', ''),
                        'importance': getattr(item, 'Importance', 1)
                    }
                    events.append(event)
                except Exception as e:
                    self.logger.debug(f"Failed to process calendar item: {e}")
                    continue
            
            self.logger.info(f"Retrieved {len(events)} calendar events from Outlook")
            return events
            
        except Exception as e:
            self.logger.error(f"Failed to get Outlook calendar events: {e}", exc_info=True)
            return []
    
    def create_calendar_event(self, event_data: Dict[str, Any]) -> bool:
        """创建日历事件"""
        if not self.is_available:
            self.logger.warning("Outlook not available, cannot create event")
            return False
        
        try:
            import win32com.client
            
            outlook = win32com.client.GetActiveObject("Outlook.Application")
            appointment = outlook.CreateItem(1)  # 1 = olAppointmentItem
            
            # 设置事件属性
            if 'subject' in event_data:
                appointment.Subject = event_data['subject']
            if 'start' in event_data:
                appointment.Start = event_data['start']
            if 'end' in event_data:
                appointment.End = event_data['end']
            if 'location' in event_data:
                appointment.Location = event_data['location']
            if 'body' in event_data:
                appointment.Body = event_data['body']
            if 'all_day' in event_data:
                appointment.AllDayEvent = event_data['all_day']
            
            # 保存事件
            appointment.Save()
            
            self.logger.info("Successfully created Outlook calendar event")
            return True
            
        except Exception as e:
            self.logger.error(f"Failed to create Outlook calendar event: {e}", exc_info=True)
            return False
    
    def update_calendar_event(self, event_id: str, event_data: Dict[str, Any]) -> bool:
        """更新日历事件"""
        if not self.is_available:
            self.logger.warning("Outlook not available, cannot update event")
            return False
        
        try:
            import win32com.client
            
            outlook = win32com.client.GetActiveObject("Outlook.Application")
            namespace = outlook.GetNamespace("MAPI")
            calendar_folder = namespace.GetDefaultFolder(9)
            items = calendar_folder.Items
            
            # 查找事件
            for item in items:
                if getattr(item, 'EntryID', '') == event_id:
                    # 更新事件属性
                    if 'subject' in event_data:
                        item.Subject = event_data['subject']
                    if 'start' in event_data:
                        item.Start = event_data['start']
                    if 'end' in event_data:
                        item.End = event_data['end']
                    if 'location' in event_data:
                        item.Location = event_data['location']
                    if 'body' in event_data:
                        item.Body = event_data['body']
                    if 'all_day' in event_data:
                        item.AllDayEvent = event_data['all_day']
                    
                    # 保存更新
                    item.Save()
                    
                    self.logger.info("Successfully updated Outlook calendar event")
                    return True
            
            self.logger.warning(f"Calendar event not found for update: {event_id}")
            return False
            
        except Exception as e:
            self.logger.error(f"Failed to update Outlook calendar event: {e}", exc_info=True)
            return False
    
    def delete_calendar_event(self, event_id: str) -> bool:
        """删除日历事件"""
        if not self.is_available:
            self.logger.warning("Outlook not available, cannot delete event")
            return False
        
        try:
            import win32com.client
            
            outlook = win32com.client.GetActiveObject("Outlook.Application")
            namespace = outlook.GetNamespace("MAPI")
            calendar_folder = namespace.GetDefaultFolder(9)
            items = calendar_folder.Items
            
            # 查找并删除事件
            for item in items:
                if getattr(item, 'EntryID', '') == event_id:
                    item.Delete()
                    self.logger.info("Successfully deleted Outlook calendar event")
                    return True
            
            self.logger.warning(f"Calendar event not found for deletion: {event_id}")
            return False
            
        except Exception as e:
            self.logger.error(f"Failed to delete Outlook calendar event: {e}", exc_info=True)
            return False


class CalendarSyncEngine:
    """日历同步引擎"""
    
    def __init__(self, config: Config):
        self.config = config
        self.logger = get_logger("calendar_sync")
        self.outlook = OutlookIntegration(config)
        self.last_sync_time: Optional[datetime] = None
        self.sync_stats = {
            'total_events_synced': 0,
            'events_created': 0,
            'events_updated': 0,
            'events_deleted': 0,
            'sync_errors': 0
        }
    
    def sync_calendar(self) -> Dict[str, Any]:
        """执行日历同步"""
        try:
            self.logger.info("Starting calendar sync")
            sync_start = time.time()
            
            # 获取Outlook事件
            outlook_events = self.outlook.get_calendar_events(days_ahead=7)
            
            if not outlook_events:
                self.logger.info("No Outlook events found")
                return {'status': 'success', 'events_count': 0}
            
            # 这里可以实现与其他系统的同步逻辑
            # 例如：与Google Calendar、CalDAV服务器等进行双向同步
            
            # 模拟同步处理
            synced_count = self._process_calendar_events(outlook_events)
            
            # 更新统计
            self.sync_stats['total_events_synced'] += synced_count
            self.last_sync_time = datetime.utcnow()
            
            sync_duration = time.time() - sync_start
            
            self.logger.info(
                "Calendar sync completed",
                events_count=len(outlook_events),
                synced_count=synced_count,
                duration_seconds=sync_duration
            )
            
            return {
                'status': 'success',
                'events_count': len(outlook_events),
                'synced_count': synced_count,
                'duration_seconds': sync_duration,
                'last_sync_time': self.last_sync_time.isoformat()
            }
            
        except Exception as e:
            self.sync_stats['sync_errors'] += 1
            self.logger.error(f"Calendar sync failed: {e}", exc_info=True)
            return {
                'status': 'error',
                'error': str(e),
                'sync_errors': self.sync_stats['sync_errors']
            }
    
    def _process_calendar_events(self, events: List[Dict[str, Any]]) -> int:
        """处理日历事件"""
        synced_count = 0
        
        for event in events:
            try:
                # 这里实现具体的同步逻辑
                # 例如：与数据库、本地文件、远程API等进行同步
                
                # 模拟同步处理
                event_uid = event.get('uid', '')
                if event_uid:
                    # 验证和处理事件
                    self._validate_event(event)
                    synced_count += 1
                
            except Exception as e:
                self.logger.debug(f"Failed to process event {event.get('uid', 'unknown')}: {e}")
                continue
        
        return synced_count
    
    def _validate_event(self, event: Dict[str, Any]):
        """验证事件数据"""
        required_fields = ['uid', 'start', 'end']
        
        for field in required_fields:
            if field not in event or not event[field]:
                raise ValueError(f"Required field '{field}' is missing or empty")
        
        # 验证时间逻辑
        if isinstance(event['start'], str):
            start_time = datetime.fromisoformat(event['start'].replace('Z', '+00:00'))
        else:
            start_time = event['start']
        
        if isinstance(event['end'], str):
            end_time = datetime.fromisoformat(event['end'].replace('Z', '+00:00'))
        else:
            end_time = event['end']
        
        if start_time >= end_time:
            raise ValueError("Event start time must be before end time")
    
    def get_sync_status(self) -> Dict[str, Any]:
        """获取同步状态"""
        return {
            'last_sync_time': self.last_sync_time.isoformat() if self.last_sync_time else None,
            'sync_stats': self.sync_stats.copy(),
            'outlook_available': self.outlook.is_available,
            'sync_direction': self.config.service.sync_direction,
            'conflict_resolution': self.config.service.conflict_resolution
        }


class OutlookCalendarSyncService(GracefulServer):
    """Outlook日历同步服务主类"""
    
    def __init__(self, config: Optional[Config] = None):
        config = config or Config.from_environment()
        super().__init__(shutdown_timeout=config.service.shutdown_timeout)
        
        self.config = config
        self.logger = get_logger("main_service")
        
        # 初始化组件
        self.calendar_sync = CalendarSyncEngine(config)
        self.process_manager: Optional[ProcessManager] = None
        self.health_manager: Optional[HealthCheckManager] = None
        self.work_queue = queue.Queue(maxsize=config.service.queue_size_limit)
        self.executor = ThreadPoolExecutor(max_workers=config.service.max_concurrent_tasks)
        
        # 状态跟踪
        self.is_initialized = False
        self.service_start_time = datetime.utcnow()
        self.work_cycle_count = 0
        self.error_count = 0
        self.last_error_time: Optional[datetime] = None
        
        # 初始化健康检查
        self._setup_health_checks()
        
        self.logger.info("Outlook Calendar Sync Service initialized")
    
    def _setup_health_checks(self):
        """设置健康检查"""
        try:
            from health_check import create_default_health_manager
            
            self.health_manager = create_default_health_manager()
            
            # 添加自定义检查
            self.health_manager.add_checker(
                self._create_service_health_checker(),
                type(CheckType.HEALTH)
            )
            
        except Exception as e:
            self.logger.error(f"Failed to setup health checks: {e}")
    
    def _create_service_health_checker(self):
        """创建服务健康检查器"""
        class ServiceHealthChecker:
            def __init__(self, service):
                self.service = service
            
            def check(self) -> Dict[str, Any]:
                try:
                    # 检查服务状态
                    if not self.service.is_initialized:
                        return {
                            "status": HealthStatus.UNHEALTHY,
                            "message": "Service not initialized",
                            "details": {"initialized": False}
                        }
                    
                    # 检查错误率
                    error_rate = self._calculate_error_rate()
                    
                    # 检查工作队列
                    queue_size = self.service.work_queue.qsize()
                    queue_full = queue_size >= self.config.service.queue_size_limit
                    
                    # 检查进程管理器
                    process_healthy = True
                    if self.service.process_manager:
                        running_processes = len(self.service.process_manager.get_running_processes())
                        process_healthy = running_processes > 0
                    
                    details = {
                        "uptime_seconds": (datetime.utcnow() - self.service.service_start_time).total_seconds(),
                        "work_cycles": self.service.work_cycle_count,
                        "error_count": self.service.error_count,
                        "error_rate": error_rate,
                        "queue_size": queue_size,
                        "queue_full": queue_full,
                        "process_manager_healthy": process_healthy,
                        "calendar_sync_available": self.service.calendar_sync.outlook.is_available
                    }
                    
                    # 判断健康状态
                    if error_rate > 0.1 or queue_full or not process_healthy:
                        status = HealthStatus.DEGRADED
                        message = f"Service degraded: error_rate={error_rate:.2%}, queue_full={queue_full}"
                    else:
                        status = HealthStatus.HEALTHY
                        message = "Service healthy"
                    
                    return {
                        "status": status,
                        "message": message,
                        "details": details
                    }
                    
                except Exception as e:
                    return {
                        "status": HealthStatus.UNHEALTHY,
                        "message": f"Health check failed: {str(e)}",
                        "error": str(e)
                    }
            
            def _calculate_error_rate(self) -> float:
                """计算错误率"""
                total_operations = self.service.work_cycle_count + self.service.error_count
                if total_operations == 0:
                    return 0.0
                return self.service.error_count / total_operations
        
        return ServiceHealthChecker(self)
    
    def start(self):
        """启动服务"""
        try:
            self.logger.info("Starting Outlook Calendar Sync Service")
            
            # 初始化服务
            self._initialize_service()
            
            # 启动父类服务
            super().start()
            
        except Exception as e:
            self.logger.error(f"Failed to start service: {e}", exc_info=True)
            raise
    
    def _initialize_service(self):
        """初始化服务"""
        try:
            # 验证配置
            config_errors = self.config.validate()
            if config_errors:
                for error in config_errors:
                    self.logger.error(f"Configuration error: {error}")
                raise RuntimeError("Invalid service configuration")
            
            # 创建必要的目录
            self._create_directories()
            
            # 初始化进程管理器
            if self.config.service.data_sync_enabled:
                self._init_process_manager()
            
            # 验证Outlook集成
            if self.config.service.outlook_enabled:
                if not self.calendar_sync.outlook.is_available:
                    self.logger.warning("Outlook integration not available")
                else:
                    self.logger.info("Outlook integration initialized successfully")
            
            self.is_initialized = True
            self.logger.info("Service initialization completed")
            
        except Exception as e:
            self.logger.error(f"Service initialization failed: {e}", exc_info=True)
            raise
    
    def _create_directories(self):
        """创建必要的目录"""
        directories = [
            self.config.service.log_path,
            self.config.service.input_path,
            self.config.service.output_path
        ]
        
        for directory in directories:
            if directory:
                try:
                    os.makedirs(directory, exist_ok=True)
                    self.logger.debug(f"Directory created/verified: {directory}")
                except Exception as e:
                    self.logger.error(f"Failed to create directory {directory}: {e}")
    
    def _init_process_manager(self):
        """初始化进程管理器"""
        try:
            self.process_manager = ProcessManager(
                max_workers=self.config.service.max_concurrent_tasks
            )
            
            # 添加工作进程配置
            worker_config = ProcessConfig(
                name="calendar-sync-worker",
                command=[sys.executable, "-m", "calendar_sync_worker"],
                cwd=os.path.dirname(os.path.abspath(__file__)),
                env={
                    "SERVICE_CONFIG": "worker",
                    "LOG_LEVEL": self.config.logging.level
                },
                auto_start=True,
                restart_policy=RestartPolicy.ON_FAILURE,
                max_restarts=10,
                health_check=self._create_worker_health_check()
            )
            
            self.process_manager.add_process(worker_config)
            self.logger.info("Process manager initialized")
            
        except Exception as e:
            self.logger.error(f"Failed to initialize process manager: {e}")
    
    def _create_worker_health_check(self):
        """创建工作进程健康检查"""
        def health_check(process_info):
            try:
                # 检查工作进程是否响应
                if process_info.process and process_info.process.poll() is None:
                    return True
                return False
            except:
                return False
        
        return health_check
    
    def _main_loop_iteration(self):
        """主循环迭代"""
        try:
            self.work_cycle_count += 1
            
            # 执行工作周期
            self._execute_work_cycle()
            
            # 处理队列中的任务
            self._process_work_queue()
            
            # 定期同步日历
            self._periodic_calendar_sync()
            
        except Exception as e:
            self.error_count += 1
            self.last_error_time = datetime.utcnow()
            self.logger.error(
                f"Work cycle error: {e}",
                exc_info=True
            )
    
    def _execute_work_cycle(self):
        """执行工作周期"""
        cycle_start = time.time()
        
        try:
            # 获取当前时间
            current_time = datetime.utcnow()
            
            # 记录工作周期开始
            if self.work_cycle_count % 100 == 0:  # 每100个周期记录一次详细日志
                self.logger.info(
                    f"Work cycle {self.work_cycle_count} started",
                    uptime_seconds=(current_time - self.service_start_time).total_seconds()
                )
            
            # 模拟工作负载
            work_duration = min(1.0, self.config.service.work_interval_ms / 1000.0)
            time.sleep(work_duration)
            
            cycle_duration = time.time() - cycle_start
            
            self.logger.debug(
                "Work cycle completed",
                cycle=self.work_cycle_count,
                duration_ms=cycle_duration * 1000
            )
            
        except Exception as e:
            self.logger.error(f"Work cycle execution failed: {e}")
    
    def _process_work_queue(self):
        """处理工作队列"""
        processed_count = 0
        max_process_per_cycle = min(10, self.config.service.max_files_per_cycle)
        
        try:
            # 处理队列中的任务
            for _ in range(max_process_per_cycle):
                try:
                    task = self.work_queue.get_nowait()
                    self._process_task(task)
                    processed_count += 1
                except queue.Empty:
                    break
                except Exception as e:
                    self.logger.error(f"Task processing error: {e}")
            
            if processed_count > 0:
                self.logger.debug(
                    "Work queue processed",
                    processed_count=processed_count
                )
                
        except Exception as e:
            self.logger.error(f"Work queue processing error: {e}")
    
    def _process_task(self, task: Dict[str, Any]):
        """处理单个任务"""
        try:
            task_type = task.get('type', 'unknown')
            
            if task_type == 'calendar_sync':
                self.calendar_sync.sync_calendar()
            elif task_type == 'health_check':
                # 执行健康检查
                if self.health_manager:
                    results = self.health_manager.run_all_checks()
                    self.logger.debug(f"Health check completed: {len(results)} checks")
            else:
                self.logger.warning(f"Unknown task type: {task_type}")
                
        except Exception as e:
            self.logger.error(f"Task processing failed: {e}")
    
    def _periodic_calendar_sync(self):
        """定期日历同步"""
        try:
            if not self.config.service.data_sync_enabled:
                return
            
            # 检查是否需要同步
            if (not self.calendar_sync.last_sync_time or 
                (datetime.utcnow() - self.calendar_sync.last_sync_time).total_seconds() >= 
                self.config.service.sync_interval_minutes * 60):
                
                # 添加同步任务到队列
                self._add_work_task({
                    'type': 'calendar_sync',
                    'timestamp': datetime.utcnow().isoformat()
                })
                
        except Exception as e:
            self.logger.error(f"Periodic calendar sync error: {e}")
    
    def _add_work_task(self, task: Dict[str, Any]):
        """添加工作任务"""
        try:
            if not self.work_queue.full():
                self.work_queue.put_nowait(task)
            else:
                self.logger.warning("Work queue is full, dropping task")
        except Exception as e:
            self.logger.error(f"Failed to add work task: {e}")
    
    def _stop_services(self, context):
        """停止服务"""
        self.logger.info("Stopping services")
        
        # 停止进程管理器
        if self.process_manager:
            self.process_manager.shutdown()
        
        # 关闭线程池
        self.executor.shutdown(wait=True)
    
    def _cleanup_resources(self, context):
        """清理资源"""
        self.logger.info("Cleaning up resources")
        
        # 清理临时文件
        self._cleanup_temp_files()
    
    def _finalize(self, context):
        """最终化"""
        self.logger.info("Finalizing service shutdown")
        
        # 记录最终统计
        self._log_final_stats()
    
    def _cleanup_temp_files(self):
        """清理临时文件"""
        try:
            # 清理临时文件逻辑
            pass
        except Exception as e:
            self.logger.debug(f"Temp file cleanup error: {e}")
    
    def _log_final_stats(self):
        """记录最终统计"""
        try:
            uptime = (datetime.utcnow() - self.service_start_time).total_seconds()
            
            self.logger.info(
                "Service shutdown statistics",
                uptime_seconds=uptime,
                work_cycles=self.work_cycle_count,
                error_count=self.error_count,
                error_rate=self.error_count / max(1, self.work_cycle_count + self.error_count),
                calendar_sync_stats=self.calendar_sync.get_sync_status()
            )
        except Exception as e:
            self.logger.debug(f"Final stats logging error: {e}")
    
    def get_service_status(self) -> Dict[str, Any]:
        """获取服务状态"""
        try:
            uptime = (datetime.utcnow() - self.service_start_time).total_seconds()
            
            status = {
                'service_name': self.config.service.service_name,
                'status': 'running' if self.is_initialized else 'initializing',
                'uptime_seconds': uptime,
                'work_cycle_count': self.work_cycle_count,
                'error_count': self.error_count,
                'error_rate': self.error_count / max(1, self.work_cycle_count + self.error_count),
                'is_initialized': self.is_initialized,
                'start_time': self.service_start_time.isoformat(),
                'calendar_sync': self.calendar_sync.get_sync_status(),
                'config': {
                    'outlook_enabled': self.config.service.outlook_enabled,
                    'data_sync_enabled': self.config.service.data_sync_enabled,
                    'work_interval_ms': self.config.service.work_interval_ms,
                    'max_concurrent_tasks': self.config.service.max_concurrent_tasks
                }
            }
            
            # 添加进程管理器状态
            if self.process_manager:
                status['process_manager'] = {
                    'running_processes': len(self.process_manager.get_running_processes()),
                    'total_processes': len(self.process_manager.list_processes())
                }
            
            # 添加健康检查状态
            if self.health_manager:
                status['health'] = self.health_manager.get_status_summary()
            
            return status
            
        except Exception as e:
            self.logger.error(f"Failed to get service status: {e}")
            return {
                'service_name': self.config.service.service_name,
                'status': 'error',
                'error': str(e)
            }
    
    def add_calendar_sync_task(self):
        """添加日历同步任务"""
        self._add_work_task({
            'type': 'calendar_sync',
            'timestamp': datetime.utcnow().isoformat()
        })
    
    def get_recent_errors(self, limit: int = 10) -> List[Dict[str, Any]]:
        """获取最近的错误（模拟实现）"""
        # 这里可以实现从日志或数据库中获取最近的错误
        # 目前返回空列表
        return []


# 工厂函数
def create_outlook_calendar_service(config: Optional[Config] = None) -> OutlookCalendarSyncService:
    """创建Outlook日历同步服务实例"""
    return OutlookCalendarSyncService(config)