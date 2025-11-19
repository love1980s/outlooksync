"""
事件同步管理器模块
负责Outlook日历与CalDAV服务器之间的事件同步
"""

import os
import json
import time
import threading
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any, Callable
from dataclasses import dataclass, asdict
from enum import Enum
import uuid
import logging

try:
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
    import icalendar
    from icalendar import Event as ICalEvent, Calendar as ICalCalendar
except ImportError:
    print("请安装必要的依赖: pip install google-api-python-client google-auth-httplib2 google-auth-oauthlib icalendar")


class SyncStatus(Enum):
    """同步状态枚举"""
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    ERROR = "error"
    SUCCESS = "success"


class EventChangeType(Enum):
    """事件变更类型"""
    CREATED = "created"
    UPDATED = "updated"
    DELETED = "deleted"
    UNCHANGED = "unchanged"


@dataclass
class CalendarEvent:
    """日历事件数据结构"""
    id: str
    title: str
    description: str = ""
    start_time: str = ""
    end_time: str = ""
    location: str = ""
    attendees: List[str] = None
    recurrence_rule: str = ""
    all_day: bool = False
    reminder_minutes: int = 0
    organizer: str = ""
    
    def __post_init__(self):
        if self.attendees is None:
            self.attendees = []
    
    def to_ical(self) -> ICalEvent:
        """转换为iCalendar格式"""
        event = ICalEvent()
        event.add('uid', self.id)
        event.add('summary', self.title)
        
        if self.description:
            event.add('description', self.description)
        
        if self.location:
            event.add('location', self.location)
        
        if self.start_time and self.end_time:
            start_dt = datetime.fromisoformat(self.start_time)
            end_dt = datetime.fromisoformat(self.end_time)
            
            if self.all_day:
                event.add('dtstart', start_dt.date())
                event.add('dtend', end_dt.date())
            else:
                event.add('dtstart', start_dt)
                event.add('dtend', end_dt)
        
        if self.recurrence_rule:
            event.add('rrule', self.recurrence_rule)
        
        if self.reminder_minutes > 0:
            event.add('trigger', timedelta(minutes=-self.reminder_minutes))
        
        return event
    
    @classmethod
    def from_ical(cls, ical_event: ICalEvent) -> 'CalendarEvent':
        """从iCalendar格式创建事件"""
        event_id = str(ical_event.get('uid', str(uuid.uuid4())))
        title = str(ical_event.get('summary', ''))
        description = str(ical_event.get('description', ''))
        location = str(ical_event.get('location', ''))
        
        # 处理时间
        start_time = ""
        end_time = ""
        all_day = False
        
        if 'dtstart' in ical_event:
            start = ical_event['dtstart']
            if isinstance(start, datetime):
                start_time = start.isoformat()
            elif isinstance(start, date):
                all_day = True
                start_time = start.isoformat()
        
        if 'dtend' in ical_event:
            end = ical_event['dtend']
            if isinstance(end, datetime):
                end_time = end.isoformat()
            elif isinstance(end, date):
                end_time = end.isoformat()
        
        # 处理重复规则
        recurrence_rule = ""
        if 'rrule' in ical_event:
            recurrence_rule = str(ical_event['rrule'])
        
        # 处理提醒
        reminder_minutes = 0
        if 'trigger' in ical_event:
            trigger = ical_event['trigger']
            if isinstance(trigger, timedelta):
                reminder_minutes = abs(int(trigger.total_seconds() / 60))
        
        # 处理参与者
        attendees = []
        if 'attendee' in ical_event:
            attendee = ical_event['attendee']
            if hasattr(attendee, '__iter__'):
                attendees = [str(a) for a in attendee]
            else:
                attendees = [str(attendee)]
        
        return cls(
            id=event_id,
            title=title,
            description=description,
            start_time=start_time,
            end_time=end_time,
            location=location,
            attendees=attendees,
            recurrence_rule=recurrence_rule,
            all_day=all_day,
            reminder_minutes=reminder_minutes
        )


@dataclass
class SyncLog:
    """同步日志记录"""
    timestamp: str
    operation: str
    event_id: str
    status: str
    message: str
    duration_ms: int = 0


class EventSyncManager:
    """事件同步管理器"""
    
    def __init__(self, storage_adapter, caldav_server):
        """
        初始化事件同步管理器
        
        Args:
            storage_adapter: 数据存储适配器
            caldav_server: CalDAV服务器实例
        """
        self.storage_adapter = storage_adapter
        self.caldav_server = caldav_server
        self.sync_status = SyncStatus.IDLE
        self.sync_thread: Optional[threading.Thread] = None
        self.auto_sync_enabled = False
        self.sync_interval = 300  # 5分钟
        self.last_sync_time = None
        self.event_cache = {}
        self.sync_logs: List[SyncLog] = []
        self.sync_callbacks = []
        
        # 统计信息
        self.stats = {
            'total_syncs': 0,
            'successful_syncs': 0,
            'failed_syncs': 0,
            'events_processed': 0,
            'conflicts_resolved': 0
        }
        
        # 配置日志
        self.logger = self._setup_logger()
    
    def _setup_logger(self) -> logging.Logger:
        """设置日志记录器"""
        logger = logging.getLogger('EventSyncManager')
        logger.setLevel(logging.INFO)
        
        if not logger.handlers:
            handler = logging.StreamHandler()
            formatter = logging.Formatter(
                '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
            )
            handler.setFormatter(formatter)
            logger.addHandler(handler)
        
        return logger
    
    def start_auto_sync(self, interval: int = None):
        """
        启动自动同步
        
        Args:
            interval: 同步间隔（秒）
        """
        if self.sync_status == SyncStatus.RUNNING:
            return
        
        if interval:
            self.sync_interval = max(60, interval)  # 最少1分钟
        
        self.auto_sync_enabled = True
        self.logger.info(f"启动自动同步，间隔: {self.sync_interval}秒")
        
        # 启动后台同步线程
        self.sync_thread = threading.Thread(target=self._auto_sync_loop, daemon=True)
        self.sync_thread.start()
    
    def stop_auto_sync(self):
        """停止自动同步"""
        self.auto_sync_enabled = False
        self.logger.info("停止自动同步")
    
    def sync_events(self, username: str, force_full_sync: bool = False) -> Dict[str, Any]:
        """
        手动同步事件
        
        Args:
            username: 用户名
            force_full_sync: 是否强制全量同步
            
        Returns:
            同步结果
        """
        if self.sync_status == SyncStatus.RUNNING:
            return {'status': 'error', 'message': '同步已在进行中'}
        
        try:
            self.sync_status = SyncStatus.RUNNING
            start_time = time.time()
            
            result = self._perform_sync(username, force_full_sync)
            
            duration = int((time.time() - start_time) * 1000)
            self.last_sync_time = datetime.now().isoformat()
            
            # 更新统计
            self.stats['total_syncs'] += 1
            if result['status'] == 'success':
                self.stats['successful_syncs'] += 1
                self.sync_status = SyncStatus.SUCCESS
            else:
                self.stats['failed_syncs'] += 1
                self.sync_status = SyncStatus.ERROR
            
            result['duration_ms'] = duration
            result['last_sync_time'] = self.last_sync_time
            result['stats'] = self.stats.copy()
            
            # 记录日志
            self._log_sync('manual_sync', username, result['status'], result.get('message', ''), duration)
            
            self.logger.info(f"同步完成: {result['status']}, 耗时: {duration}ms")
            
            return result
            
        except Exception as e:
            self.sync_status = SyncStatus.ERROR
            error_msg = f"同步失败: {str(e)}"
            self.logger.error(error_msg)
            
            self._log_sync('manual_sync', username, 'error', error_msg, 0)
            
            return {'status': 'error', 'message': error_msg}
    
    def _perform_sync(self, username: str, force_full_sync: bool = False) -> Dict[str, Any]:
        """执行实际同步操作"""
        try:
            # 1. 获取Outlook事件
            outlook_events = self._get_outlook_events(username)
            if not outlook_events:
                outlook_events = []
            
            # 2. 获取CalDAV事件
            caldav_events = self._get_caldav_events(username)
            if not caldav_events:
                caldav_events = []
            
            # 3. 同步事件
            changes = self._sync_event_lists(outlook_events, caldav_events, force_full_sync)
            
            # 4. 应用变更到CalDAV服务器
            sync_result = self._apply_changes_to_caldav(username, changes)
            
            # 5. 更新事件缓存
            self._update_event_cache(username, outlook_events)
            
            return {
                'status': 'success',
                'changes': changes,
                'sync_result': sync_result,
                'outlook_events_count': len(outlook_events),
                'caldav_events_count': len(caldav_events)
            }
            
        except Exception as e:
            return {
                'status': 'error',
                'message': str(e)
            }
    
    def _get_outlook_events(self, username: str) -> List[CalendarEvent]:
        """获取Outlook事件"""
        try:
            # 从存储适配器获取事件
            stored_events = self.storage_adapter.get_events(username)
            
            events = []
            for event_data in stored_events:
                try:
                    event = CalendarEvent.from_dict(event_data)
                    events.append(event)
                except Exception as e:
                    self.logger.warning(f"解析事件数据失败: {e}")
                    continue
            
            return events
            
        except Exception as e:
            self.logger.error(f"获取Outlook事件失败: {e}")
            return []
    
    def _get_caldav_events(self, username: str) -> List[CalendarEvent]:
        """获取CalDAV服务器事件"""
        try:
            # 通过CalDAV服务器获取事件
            calendars = self.caldav_server.get_calendars(username)
            events = []
            
            for calendar in calendars:
                calendar_path = calendar['path']
                # 这里需要实现从CalDAV获取事件的逻辑
                # 简化处理，返回空列表
                pass
            
            return events
            
        except Exception as e:
            self.logger.error(f"获取CalDAV事件失败: {e}")
            return []
    
    def _sync_event_lists(self, outlook_events: List[CalendarEvent], 
                         caldav_events: List[CalendarEvent], 
                         force_full_sync: bool = False) -> Dict[str, Any]:
        """同步两个事件列表"""
        changes = {
            'create': [],
            'update': [],
            'delete': []
        }
        
        # 创建事件ID映射
        outlook_dict = {event.id: event for event in outlook_events}
        caldav_dict = {event.id: event for event in caldav_events}
        
        # 检查新建和更新事件
        for event_id, outlook_event in outlook_dict.items():
            if event_id not in caldav_dict:
                changes['create'].append(outlook_event)
            else:
                caldav_event = caldav_dict[event_id]
                if not self._events_equal(outlook_event, caldav_event) or force_full_sync:
                    changes['update'].append({
                        'old': caldav_event,
                        'new': outlook_event
                    })
        
        # 检查删除事件
        if not force_full_sync:
            for event_id in caldav_dict:
                if event_id not in outlook_dict:
                    changes['delete'].append(event_id)
        
        return changes
    
    def _events_equal(self, event1: CalendarEvent, event2: CalendarEvent) -> bool:
        """比较两个事件是否相等"""
        # 简化比较逻辑，实际应该更复杂
        return (
            event1.title == event2.title and
            event1.start_time == event2.start_time and
            event1.end_time == event2.end_time and
            event1.description == event2.description
        )
    
    def _apply_changes_to_caldav(self, username: str, changes: Dict[str, Any]) -> Dict[str, Any]:
        """将变更应用到CalDAV服务器"""
        result = {
            'created': 0,
            'updated': 0,
            'deleted': 0,
            'errors': []
        }
        
        # 创建新事件
        for event in changes['create']:
            try:
                success = self._create_caldav_event(username, event)
                if success:
                    result['created'] += 1
                else:
                    result['errors'].append(f"创建事件失败: {event.title}")
            except Exception as e:
                result['errors'].append(f"创建事件异常: {str(e)}")
        
        # 更新事件
        for change in changes['update']:
            try:
                success = self._update_caldav_event(username, change['old'], change['new'])
                if success:
                    result['updated'] += 1
                else:
                    result['errors'].append(f"更新事件失败: {change['new'].title}")
            except Exception as e:
                result['errors'].append(f"更新事件异常: {str(e)}")
        
        # 删除事件
        for event_id in changes['delete']:
            try:
                success = self._delete_caldav_event(username, event_id)
                if success:
                    result['deleted'] += 1
                else:
                    result['errors'].append(f"删除事件失败: {event_id}")
            except Exception as e:
                result['errors'].append(f"删除事件异常: {str(e)}")
        
        return result
    
    def _create_caldav_event(self, username: str, event: CalendarEvent) -> bool:
        """在CalDAV服务器创建事件"""
        try:
            # 创建iCalendar事件
            ical_event = event.to_ical()
            calendar = ICalCalendar()
            calendar.add_component(ical_event)
            
            # 通过HTTP请求发送到CalDAV服务器
            url = f"{self.caldav_server.base_url}/{username}/calendars/calendar/{event.id}.ics"
            
            # 这里需要实现实际的HTTP请求逻辑
            # 简化处理
            return True
            
        except Exception as e:
            self.logger.error(f"创建CalDAV事件失败: {e}")
            return False
    
    def _update_caldav_event(self, username: str, old_event: CalendarEvent, 
                           new_event: CalendarEvent) -> bool:
        """在CalDAV服务器更新事件"""
        try:
            # 删除旧事件，创建新事件
            self._delete_caldav_event(username, old_event.id)
            return self._create_caldav_event(username, new_event)
            
        except Exception as e:
            self.logger.error(f"更新CalDAV事件失败: {e}")
            return False
    
    def _delete_caldav_event(self, username: str, event_id: str) -> bool:
        """从CalDAV服务器删除事件"""
        try:
            # 这里需要实现实际的HTTP DELETE请求
            # 简化处理
            return True
            
        except Exception as e:
            self.logger.error(f"删除CalDAV事件失败: {e}")
            return False
    
    def _update_event_cache(self, username: str, events: List[CalendarEvent]):
        """更新事件缓存"""
        self.event_cache[username] = {event.id: asdict(event) for event in events}
    
    def _auto_sync_loop(self):
        """自动同步循环"""
        while self.auto_sync_enabled:
            try:
                if self.sync_status != SyncStatus.RUNNING:
                    # 获取所有需要同步的用户
                    users = self.storage_adapter.get_sync_users()
                    
                    for username in users:
                        if self.auto_sync_enabled:
                            self.sync_events(username)
                            time.sleep(5)  # 用户间暂停
                
                # 等待下一次同步
                for _ in range(self.sync_interval):
                    if not self.auto_sync_enabled:
                        break
                    time.sleep(1)
                    
            except Exception as e:
                self.logger.error(f"自动同步循环异常: {e}")
                time.sleep(30)  # 异常后等待30秒
    
    def _log_sync(self, operation: str, username: str, status: str, message: str, duration_ms: int):
        """记录同步日志"""
        log_entry = SyncLog(
            timestamp=datetime.now().isoformat(),
            operation=operation,
            event_id=username,
            status=status,
            message=message,
            duration_ms=duration_ms
        )
        
        self.sync_logs.append(log_entry)
        
        # 保持最近1000条日志
        if len(self.sync_logs) > 1000:
            self.sync_logs = self.sync_logs[-1000:]
    
    def get_sync_status(self) -> Dict[str, Any]:
        """获取同步状态"""
        return {
            'status': self.sync_status.value,
            'auto_sync_enabled': self.auto_sync_enabled,
            'sync_interval': self.sync_interval,
            'last_sync_time': self.last_sync_time,
            'is_running': self.sync_thread and self.sync_thread.is_alive(),
            'stats': self.stats.copy(),
            'recent_logs': [asdict(log) for log in self.sync_logs[-10:]]
        }
    
    def get_event_cache_info(self, username: str) -> Dict[str, Any]:
        """获取用户的事件缓存信息"""
        if username not in self.event_cache:
            return {'cached': False, 'count': 0}
        
        events = self.event_cache[username]
        return {
            'cached': True,
            'count': len(events),
            'last_updated': datetime.now().isoformat()
        }
    
    def clear_event_cache(self, username: str = None):
        """清除事件缓存"""
        if username:
            self.event_cache.pop(username, None)
        else:
            self.event_cache.clear()
    
    def add_sync_callback(self, callback: Callable[[str, Dict[str, Any]], None]):
        """添加同步回调函数"""
        self.sync_callbacks.append(callback)
    
    def _notify_sync_callbacks(self, event_type: str, data: Dict[str, Any]):
        """通知同步回调函数"""
        for callback in self.sync_callbacks:
            try:
                callback(event_type, data)
            except Exception as e:
                self.logger.warning(f"同步回调执行失败: {e}")
    
    def export_sync_logs(self, limit: int = 100) -> str:
        """导出同步日志为JSON"""
        logs_data = [asdict(log) for log in self.sync_logs[-limit:]]
        return json.dumps(logs_data, indent=2, ensure_ascii=False)


# 扩展CalendarEvent类，添加from_dict和to_dict方法
if not hasattr(CalendarEvent, 'from_dict'):
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'CalendarEvent':
        """从字典创建事件对象"""
        return cls(**data)
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return asdict(self)
    
    CalendarEvent.from_dict = from_dict
    CalendarEvent.to_dict = to_dict