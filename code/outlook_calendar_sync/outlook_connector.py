"""
Outlook日历同步连接器
支持Windows Outlook Classic的日历数据读取和CalDAV格式转换
"""

import os
import sys
import logging
import json
import time
import hashlib
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any, Tuple
from pathlib import Path
from dataclasses import dataclass, asdict
import threading
from queue import Queue
import traceback

try:
    import win32com.client
    import pywintypes
    from pythoncom import com_error
except ImportError:
    print("警告: pywin32未安装，请运行: pip install pywin32")
    sys.exit(1)

from icalendar import Calendar, Event as ICalEvent, Alarm
from icalendar.parser import unfold
import dateutil.parser as parser
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.jobstores.base import ConflictingIdError


@dataclass
class OutlookEvent:
    """Outlook日历事件数据模型"""
    subject: str
    start_time: datetime
    end_time: datetime
    location: Optional[str] = None
    description: Optional[str] = None
    attendee_emails: Optional[List[str]] = None
    organizer: Optional[str] = None
    importance: Optional[int] = None
    reminder_minutes: Optional[int] = None
    recurrence: Optional[Dict] = None
    categories: Optional[List[str]] = None
    entry_id: Optional[str] = None
    last_modified: Optional[datetime] = None
    
    def __post_init__(self):
        """初始化后的数据清理"""
        if self.attendee_emails is None:
            self.attendee_emails = []
        if self.categories is None:
            self.categories = []
        if self.reminder_minutes is None:
            self.reminder_minutes = 0


@dataclass
class SyncStatus:
    """同步状态记录"""
    last_sync_time: datetime
    last_event_hash: str
    sync_errors: List[str]
    processed_events: int
    new_events: int
    updated_events: int
    deleted_events: int


class OutlookConnector:
    """Outlook连接器主类"""
    
    def __init__(self, 
                 outlook_profile: str = None,
                 data_dir: str = None,
                 log_level: str = "INFO"):
        """
        初始化Outlook连接器
        
        Args:
            outlook_profile: Outlook配置文件名（可选）
            data_dir: 数据存储目录
            log_level: 日志级别
        """
        self.outlook_profile = outlook_profile
        self.data_dir = Path(data_dir) if data_dir else Path(__file__).parent / "data"
        self.data_dir.mkdir(exist_ok=True)
        
        self.logger = self._setup_logger(log_level)
        self._outlook_app = None
        self._namespace = None
        self._calendars_cache = {}
        self._last_events_hash = None
        self._scheduler = None
        self._sync_status_file = self.data_dir / "sync_status.json"
        
        # 事件回调队列
        self._event_queue = Queue()
        self._change_callbacks = []
        
        # 同步配置
        self.sync_interval_minutes = 15
        self.enable_auto_sync = True
        
        self.logger.info("Outlook连接器初始化完成")
    
    def _setup_logger(self, log_level: str) -> logging.Logger:
        """设置日志记录"""
        logger = logging.getLogger("OutlookConnector")
        logger.setLevel(getattr(logging, log_level.upper()))
        
        if not logger.handlers:
            # 文件处理器
            log_file = self.data_dir / "outlook_sync.log"
            file_handler = logging.FileHandler(log_file, encoding='utf-8')
            file_formatter = logging.Formatter(
                '%(asctime)s - %(name)s - %(levelname)s - %(funcName)s:%(lineno)d - %(message)s'
            )
            file_handler.setFormatter(file_formatter)
            
            # 控制台处理器
            console_handler = logging.StreamHandler()
            console_formatter = logging.Formatter(
                '%(asctime)s - %(levelname)s - %(message)s'
            )
            console_handler.setFormatter(console_formatter)
            
            logger.addHandler(file_handler)
            logger.addHandler(console_handler)
        
        return logger
    
    def _connect_outlook(self) -> bool:
        """连接到Outlook"""
        try:
            self.logger.info("正在连接到Outlook...")
            
            # 连接到Outlook应用程序
            self._outlook_app = win32com.client.Dispatch("Outlook.Application")
            self._namespace = self._outlook_app.GetNamespace("MAPI")
            
            if self.outlook_profile:
                try:
                    self._namespace.Logon(self.outlook_profile, "", False, True)
                except com_error as e:
                    self.logger.warning(f"无法连接到指定配置文件 {self.outlook_profile}: {e}")
                    self.logger.info("尝试使用默认配置文件...")
                    self._namespace.Logon()
            else:
                # 使用默认配置文件
                try:
                    self._namespace.Logon()
                except com_error:
                    # 如果自动登录失败，提示用户选择配置文件
                    profiles = self._namespace.Folders
                    if profiles.Count > 0:
                        profile = profiles(1)  # 使用第一个配置文件
                        self.logger.info(f"使用配置文件: {profile.Name}")
                        self._namespace.Folders.Add(profile.Name)
            
            self.logger.info("Outlook连接成功")
            return True
            
        except com_error as e:
            self.logger.error(f"Outlook连接失败: {e}")
            self.logger.error("请确保Outlook已安装并运行")
            return False
        except Exception as e:
            self.logger.error(f"连接Outlook时发生意外错误: {e}")
            return False
    
    def connect(self) -> bool:
        """建立Outlook连接"""
        return self._connect_outlook()
    
    def disconnect(self):
        """断开Outlook连接"""
        try:
            if self._namespace:
                self._namespace.Logoff()
                self._namespace = None
            
            if self._outlook_app:
                self._outlook_app.Quit()
                self._outlook_app = None
            
            self.logger.info("Outlook连接已断开")
        except Exception as e:
            self.logger.error(f"断开连接时发生错误: {e}")
    
    def get_calendars(self) -> List[Dict[str, Any]]:
        """获取所有日历文件夹"""
        if not self._namespace:
            self.logger.error("未连接到Outlook")
            return []
        
        calendars = []
        
        try:
            # 获取主日历
            for folder in self._namespace.Folders:
                if hasattr(folder, 'Name') and folder.Name:
                    try:
                        # 检查是否是日历文件夹
                        folder_items = folder.Items
                        if folder_items.Count > 0:
                            first_item = folder_items.Item(1)
                            if hasattr(first_item, 'Start'):
                                calendars.append({
                                    'name': folder.Name,
                                    'path': folder.FolderPath,
                                    'entry_id': folder.EntryID,
                                    'type': 'calendar',
                                    'is_default': '主日历' in folder.Name or 'Calendar' in folder.Name
                                })
                                self._calendars_cache[folder.EntryID] = folder
                    except:
                        continue
            
            self.logger.info(f"发现 {len(calendars)} 个日历")
            return calendars
            
        except Exception as e:
            self.logger.error(f"获取日历时发生错误: {e}")
            return []
    
    def get_events(self, 
                   calendar_entry_id: str = None,
                   start_date: datetime = None,
                   end_date: datetime = None) -> List[OutlookEvent]:
        """
        获取日历事件
        
        Args:
            calendar_entry_id: 日历条目ID
            start_date: 开始日期
            end_date: 结束日期
            
        Returns:
            Outlook事件列表
        """
        if not self._namespace:
            self.logger.error("未连接到Outlook")
            return []
        
        # 默认为最近30天的事件
        if start_date is None:
            start_date = datetime.now() - timedelta(days=30)
        if end_date is None:
            end_date = datetime.now() + timedelta(days=30)
        
        events = []
        
        try:
            # 获取日历文件夹
            if calendar_entry_id and calendar_entry_id in self._calendars_cache:
                calendar_folder = self._calendars_cache[calendar_entry_id]
            else:
                # 使用默认日历
                calendar_folder = self._namespace.Folders("日历")
                if not calendar_folder:
                    # 尝试英文名
                    calendar_folder = self._namespace.Folders("Calendar")
            
            if not calendar_folder:
                self.logger.error("未找到日历文件夹")
                return events
            
            # 获取日历项
            calendar_items = calendar_folder.Items
            calendar_items.Sort("[Start]")
            calendar_items.IncludeRecurrences = True
            
            # 过滤日期范围
            start_filter = start_date.strftime("%m/%d/%Y")
            end_filter = end_date.strftime("%m/%d/%Y")
            date_filter = f"[Start] >= '{start_filter}' AND [Start] <= '{end_filter}'"
            
            filtered_items = calendar_items.Restrict(date_filter)
            
            self.logger.info(f"从日历中获取事件，日期范围: {start_date.date()} 到 {end_date.date()}")
            
            for i in range(1, filtered_items.Count + 1):
                try:
                    item = filtered_items.Item(i)
                    outlook_event = self._parse_outlook_event(item)
                    if outlook_event:
                        events.append(outlook_event)
                except Exception as e:
                    self.logger.warning(f"解析事件时发生错误: {e}")
                    continue
            
            self.logger.info(f"成功解析 {len(events)} 个事件")
            return events
            
        except Exception as e:
            self.logger.error(f"获取事件时发生错误: {e}")
            return []
    
    def _parse_outlook_event(self, item) -> Optional[OutlookEvent]:
        """解析Outlook事件为统一格式"""
        try:
            # 检查是否是约会项目
            if not hasattr(item, 'Start') or not hasattr(item, 'Subject'):
                return None
            
            # 处理开始和结束时间
            start_time = self._safe_datetime_conversion(item.Start)
            end_time = self._safe_datetime_conversion(item.End)
            
            if start_time is None or end_time is None:
                return None
            
            # 处理出席者信息
            attendee_emails = []
            try:
                if hasattr(item, 'Recipients'):
                    for recipient in item.Recipients:
                        if hasattr(recipient, 'Address'):
                            attendee_emails.append(recipient.Address)
            except:
                pass
            
            # 处理组织者
            organizer = None
            try:
                if hasattr(item, 'Organizer'):
                    organizer = item.Organizer
            except:
                pass
            
            # 处理分类
            categories = []
            try:
                if hasattr(item, 'Categories') and item.Categories:
                    categories = [cat.strip() for cat in item.Categories.split(',')]
            except:
                pass
            
            # 处理重复规则
            recurrence = None
            try:
                if hasattr(item, 'RecurrenceState'):
                    recurrence = self._parse_recurrence(item)
            except:
                pass
            
            outlook_event = OutlookEvent(
                subject=item.Subject or "无标题",
                start_time=start_time,
                end_time=end_time,
                location=getattr(item, 'Location', None),
                description=getattr(item, 'Body', None),
                attendee_emails=attendee_emails,
                organizer=organizer,
                importance=getattr(item, 'Importance', 1),
                reminder_minutes=getattr(item, 'ReminderMinutesBeforeStart', 0),
                recurrence=recurrence,
                categories=categories,
                entry_id=getattr(item, 'EntryID', None),
                last_modified=self._safe_datetime_conversion(getattr(item, 'LastModificationTime', datetime.now()))
            )
            
            return outlook_event
            
        except Exception as e:
            self.logger.warning(f"解析单个Outlook事件时发生错误: {e}")
            return None
    
    def _safe_datetime_conversion(self, dt) -> Optional[datetime]:
        """安全的时间转换"""
        try:
            if dt is None:
                return None
            if isinstance(dt, datetime):
                return dt
            if isinstance(dt, str):
                return parser.parse(dt)
            return None
        except:
            return None
    
    def _parse_recurrence(self, item) -> Optional[Dict]:
        """解析重复规则"""
        try:
            if not hasattr(item, 'GetRecurrencePattern'):
                return None
            
            pattern = item.GetRecurrencePattern()
            if not pattern:
                return None
            
            recurrence = {
                'type': None,
                'interval': 1,
                'end': None
            }
            
            # 解析重复类型
            if hasattr(pattern, 'RecurrenceType'):
                recur_type = pattern.RecurrenceType
                if recur_type == 0:  # 每天
                    recurrence['type'] = 'daily'
                elif recur_type == 1:  # 每周
                    recurrence['type'] = 'weekly'
                elif recur_type == 2:  # 每月
                    recurrence['type'] = 'monthly'
                elif recur_type == 3:  # 每年
                    recurrence['type'] = 'yearly'
            
            # 解析间隔
            if hasattr(pattern, 'Interval'):
                recurrence['interval'] = pattern.Interval
            
            # 解析结束时间
            if hasattr(pattern, 'NoEndDate') and pattern.NoEndDate:
                recurrence['end'] = 'never'
            elif hasattr(pattern, 'PatternEndDate'):
                recurrence['end'] = pattern.PatternEndDate.strftime('%Y%m%d')
            elif hasattr(pattern, 'Occurrences'):
                recurrence['end'] = f"after_{pattern.Occurrences}_occurrences"
            
            return recurrence
            
        except Exception as e:
            self.logger.warning(f"解析重复规则时发生错误: {e}")
            return None
    
    def events_to_caldav(self, events: List[OutlookEvent]) -> List[str]:
        """将Outlook事件转换为CalDAV格式"""
        caldav_events = []
        
        for event in events:
            try:
                caldav_event = self._convert_event_to_caldav(event)
                if caldav_event:
                    caldav_events.append(caldav_event)
            except Exception as e:
                self.logger.warning(f"转换事件到CalDAV格式时发生错误: {e}")
                continue
        
        self.logger.info(f"成功转换 {len(caldav_events)} 个事件为CalDAV格式")
        return caldav_events
    
    def _convert_event_to_caldav(self, event: OutlookEvent) -> Optional[str]:
        """将单个Outlook事件转换为CalDAV格式"""
        try:
            calendar = Calendar()
            calendar.add('prodid', '-//Outlook Calendar Sync//CN//')
            calendar.add('version', '2.0')
            calendar.add('calscale', 'GREGORIAN')
            calendar.add('method', 'PUBLISH')
            
            # 创建事件
            ical_event = ICalEvent()
            
            # 生成唯一ID
            if event.entry_id:
                event_id = f"outlook-{event.entry_id}"
            else:
                event_id = f"outlook-{hashlib.md5(event.subject.encode()).hexdigest()}"
            
            ical_event.add('uid', event_id)
            ical_event.add('dtstart', event.start_time)
            ical_event.add('dtend', event.end_time)
            ical_event.add('summary', event.subject)
            
            # 添加描述
            if event.description:
                ical_event.add('description', event.description)
            
            # 添加位置
            if event.location:
                ical_event.add('location', event.location)
            
            # 添加分类
            if event.categories:
                for category in event.categories:
                    ical_event.add('categories', category)
            
            # 添加优先级
            if event.importance and event.importance != 1:
                ical_event.add('priority', event.importance)
            
            # 添加最后修改时间
            if event.last_modified:
                ical_event.add('last-modified', event.last_modified)
            
            # 添加组织者
            if event.organizer:
                ical_event.add('organizer', f"mailto:{event.organizer}")
            
            # 添加出席者
            for email in event.attendee_emails:
                ical_event.add('attendee', f"mailto:{email}")
            
            # 添加提醒
            if event.reminder_minutes and event.reminder_minutes > 0:
                alarm = Alarm()
                alarm.add('trigger', timedelta(minutes=-event.reminder_minutes))
                alarm.add('action', 'DISPLAY')
                alarm.add('description', f"提醒: {event.subject}")
                ical_event.add_component(alarm)
            
            # 添加重复规则
            if event.recurrence:
                self._add_recurrence_to_ical(ical_event, event.recurrence)
            
            calendar.add_component(ical_event)
            
            return calendar.to_ical().decode('utf-8')
            
        except Exception as e:
            self.logger.error(f"转换单个事件到CalDAV格式时发生错误: {e}")
            return None
    
    def _add_recurrence_to_ical(self, ical_event: ICalEvent, recurrence: Dict):
        """向CalDAV事件添加重复规则"""
        try:
            recur_rule = f"FREQ={recurrence.get('type', 'DAILY').upper()}"
            
            if recurrence.get('interval'):
                recur_rule += f";INTERVAL={recurrence['interval']}"
            
            if recurrence.get('end'):
                end = recurrence['end']
                if end == 'never':
                    recur_rule += ";COUNT=1"  # 无限重复
                elif isinstance(end, str) and end.endswith('_occurrences'):
                    count = end.replace('_occurrences', '').replace('after_', '')
                    recur_rule += f";COUNT={count}"
                elif isinstance(end, str) and end.isdigit():
                    recur_rule += f";UNTIL={end}"
                else:
                    recur_rule += f";UNTIL={end}"
            
            ical_event.add('rrule', recur_rule)
            
        except Exception as e:
            self.logger.warning(f"添加重复规则时发生错误: {e}")
    
    def monitor_calendar_changes(self, callback_func):
        """开始监听日历变化"""
        self._change_callbacks.append(callback_func)
        
        if not self.enable_auto_sync:
            return
        
        if not self._scheduler:
            self._scheduler = BackgroundScheduler()
            self._scheduler.start()
        
        try:
            self._scheduler.add_job(
                self._periodic_sync,
                'interval',
                minutes=self.sync_interval_minutes,
                id='outlook_calendar_sync',
                replace_existing=True
            )
            self.logger.info(f"开始日历变化监听，同步间隔: {self.sync_interval_minutes}分钟")
        except ConflictingIdError:
            self.logger.info("同步任务已在运行")
    
    def _periodic_sync(self):
        """定期同步检查"""
        try:
            self.logger.debug("执行定期日历同步检查")
            
            # 获取当前事件
            current_events = self.get_events()
            
            # 计算当前事件哈希
            current_hash = self._calculate_events_hash(current_events)
            
            # 检查是否有变化
            if self._last_events_hash and self._last_events_hash != current_hash:
                self.logger.info("检测到日历变化")
                self._handle_calendar_changes(current_events)
            
            # 更新哈希
            self._last_events_hash = current_hash
            
            # 更新同步状态
            self._update_sync_status(current_events)
            
        except Exception as e:
            self.logger.error(f"定期同步检查时发生错误: {e}")
    
    def _calculate_events_hash(self, events: List[OutlookEvent]) -> str:
        """计算事件列表哈希值"""
        try:
            events_data = []
            for event in events:
                event_data = {
                    'subject': event.subject,
                    'start_time': event.start_time.isoformat(),
                    'end_time': event.end_time.isoformat(),
                    'entry_id': event.entry_id
                }
                events_data.append(event_data)
            
            events_str = json.dumps(events_data, sort_keys=True, default=str)
            return hashlib.md5(events_str.encode()).hexdigest()
            
        except Exception as e:
            self.logger.error(f"计算事件哈希时发生错误: {e}")
            return ""
    
    def _handle_calendar_changes(self, current_events: List[OutlookEvent]):
        """处理日历变化"""
        try:
            # 读取上次的同步状态
            last_status = self._load_sync_status()
            
            # 加载之前的事件
            previous_events = []
            if last_status:
                previous_events = self._events_from_status(last_status)
            
            # 比较变化
            changes = self._calculate_changes(previous_events, current_events)
            
            # 通知回调函数
            for callback in self._change_callbacks:
                try:
                    callback(changes)
                except Exception as e:
                    self.logger.error(f"调用变化回调函数时发生错误: {e}")
            
            self.logger.info(f"日历变化: 新增{len(changes['new'])}个, "
                           f"更新{len(changes['updated'])}个, "
                           f"删除{len(changes['deleted'])}个事件")
            
        except Exception as e:
            self.logger.error(f"处理日历变化时发生错误: {e}")
    
    def _calculate_changes(self, old_events: List[OutlookEvent], 
                          new_events: List[OutlookEvent]) -> Dict[str, List[OutlookEvent]]:
        """计算事件变化"""
        changes = {
            'new': [],
            'updated': [],
            'deleted': []
        }
        
        # 创建事件映射
        old_map = {e.entry_id: e for e in old_events if e.entry_id}
        new_map = {e.entry_id: e for e in new_events if e.entry_id}
        
        # 检查新增和更新
        for entry_id, new_event in new_map.items():
            if entry_id not in old_map:
                changes['new'].append(new_event)
            elif self._events_different(old_map[entry_id], new_event):
                changes['updated'].append(new_event)
        
        # 检查删除
        for entry_id, old_event in old_map.items():
            if entry_id not in new_map:
                changes['deleted'].append(old_event)
        
        return changes
    
    def _events_different(self, event1: OutlookEvent, event2: OutlookEvent) -> bool:
        """比较两个事件是否不同"""
        try:
            # 比较基本字段
            if (event1.subject != event2.subject or
                event1.start_time != event2.start_time or
                event1.end_time != event2.end_time or
                event1.location != event2.location or
                event1.description != event2.description):
                return True
            
            # 比较最后修改时间
            if event1.last_modified and event2.last_modified:
                return event1.last_modified != event2.last_modified
            
            return False
            
        except Exception as e:
            self.logger.warning(f"比较事件时发生错误: {e}")
            return True
    
    def _events_from_status(self, status: Dict) -> List[OutlookEvent]:
        """从同步状态恢复事件列表"""
        # 这里简化处理，实际应用中可能需要持久化存储事件
        return []
    
    def _update_sync_status(self, events: List[OutlookEvent]):
        """更新同步状态"""
        try:
            status = SyncStatus(
                last_sync_time=datetime.now(),
                last_event_hash=self._calculate_events_hash(events),
                sync_errors=[],
                processed_events=len(events),
                new_events=0,
                updated_events=0,
                deleted_events=0
            )
            
            with open(self._sync_status_file, 'w', encoding='utf-8') as f:
                json.dump(asdict(status), f, default=str, indent=2)
                
        except Exception as e:
            self.logger.error(f"更新同步状态时发生错误: {e}")
    
    def _load_sync_status(self) -> Optional[Dict]:
        """加载同步状态"""
        try:
            if self._sync_status_file.exists():
                with open(self._sync_status_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
        except Exception as e:
            self.logger.warning(f"加载同步状态时发生错误: {e}")
        return None
    
    def export_caldav_calendar(self, output_path: str, 
                              start_date: datetime = None,
                              end_date: datetime = None) -> bool:
        """
        导出完整日历为CalDAV格式文件
        
        Args:
            output_path: 输出文件路径
            start_date: 开始日期
            end_date: 结束日期
            
        Returns:
            是否成功导出
        """
        try:
            # 获取所有事件
            events = self.get_events(start_date=start_date, end_date=end_date)
            
            # 创建CalDAV日历
            calendar = Calendar()
            calendar.add('prodid', '-//Outlook Calendar Export//CN//')
            calendar.add('version', '2.0')
            calendar.add('calscale', 'GREGORIAN')
            calendar.add('method', 'PUBLISH')
            calendar.add('x-wr-calname', 'Outlook日历导出')
            calendar.add('x-wr-caldesc', '从Outlook导出的日历数据')
            
            # 添加所有事件
            for event in events:
                try:
                    ical_event_str = self._convert_event_to_caldav(event)
                    if ical_event_str:
                        # 解析并添加到日历
                        event_calendar = Calendar.from_ical(ical_event_str)
                        for component in event_calendar.subcomponents():
                            if component.name == 'VEVENT':
                                calendar.add_component(component)
                except Exception as e:
                    self.logger.warning(f"添加事件到导出日历时发生错误: {e}")
                    continue
            
            # 写入文件
            with open(output_path, 'wb') as f:
                f.write(calendar.to_ical())
            
            self.logger.info(f"成功导出 {len(events)} 个事件到 {output_path}")
            return True
            
        except Exception as e:
            self.logger.error(f"导出CalDAV日历时发生错误: {e}")
            return False
    
    def get_calendar_info(self) -> Dict[str, Any]:
        """获取日历信息摘要"""
        try:
            calendars = self.get_calendars()
            events_count = 0
            
            if calendars:
                # 获取默认日历的事件数量
                events = self.get_events()
                events_count = len(events)
            
            return {
                'connected': self._outlook_app is not None,
                'calendars_count': len(calendars),
                'events_count': events_count,
                'data_directory': str(self.data_dir),
                'sync_interval_minutes': self.sync_interval_minutes,
                'auto_sync_enabled': self.enable_auto_sync,
                'last_sync_status': self._load_sync_status()
            }
            
        except Exception as e:
            self.logger.error(f"获取日历信息时发生错误: {e}")
            return {'connected': False, 'error': str(e)}


def main():
    """主函数 - 示例用法"""
    # 创建连接器实例
    connector = OutlookConnector(
        outlook_profile=None,  # 使用默认配置
        data_dir="./sync_data",
        log_level="INFO"
    )
    
    try:
        # 连接Outlook
        if not connector.connect():
            print("无法连接到Outlook，请确保Outlook已安装并运行")
            return
        
        # 获取日历信息
        info = connector.get_calendar_info()
        print(f"日历信息: {json.dumps(info, indent=2, default=str)}")
        
        # 获取事件
        events = connector.get_events()
        print(f"获取到 {len(events)} 个事件")
        
        # 转换为CalDAV格式
        if events:
            caldav_events = connector.events_to_caldav(events)
            print(f"转换为 {len(caldav_events)} 个CalDAV事件")
            
            # 导出为文件
            connector.export_caldav_calendar("outlook_calendar_export.ics")
        
        # 设置变化监听
        def on_calendar_change(changes):
            print(f"检测到日历变化: 新增{len(changes['new'])}个, "
                  f"更新{len(changes['updated'])}个, "
                  f"删除{len(changes['deleted'])}个事件")
        
        connector.monitor_calendar_changes(on_calendar_change)
        
        # 保持运行以接收变化通知
        print("按Ctrl+C退出...")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            print("用户中断")
            
    except Exception as e:
        print(f"程序运行错误: {e}")
        traceback.print_exc()
    finally:
        connector.disconnect()
        print("连接器已断开")


if __name__ == "__main__":
    main()