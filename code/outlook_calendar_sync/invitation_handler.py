"""
会议邀请处理和同步策略系统
"""

import re
import json
import logging
import asyncio
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Any, Callable, Union
from dataclasses import dataclass, field
from enum import Enum
import uuid
import hashlib

# 配置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class InviteStatus(Enum):
    """邀请状态枚举"""
    PENDING = "pending"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    TENTATIVE = "tentative"
    NO_RESPONSE = "no_response"


class SyncDirection(Enum):
    """同步方向枚举"""
    OUTBOUND = "outbound"
    INBOUND = "inbound"
    BIDIRECTIONAL = "bidirectional"


class ConflictResolution(Enum):
    """冲突解决策略枚举"""
    MANUAL = "manual"
    SOURCE_PREFERENCE = "source_preference"
    LAST_MODIFIED_WINS = "last_modified_wins"
    MERGE_VALUES = "merge_values"


@dataclass
class Attendee:
    """会议参与者数据模型"""
    email: str
    name: str = ""
    status: InviteStatus = InviteStatus.NO_RESPONSE
    optional: bool = False
    response_time: Optional[datetime] = None
    last_modified: Optional[datetime] = field(default_factory=datetime.now)
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典格式"""
        return {
            'email': self.email,
            'name': self.name,
            'status': self.status.value,
            'optional': self.optional,
            'response_time': self.response_time.isoformat() if self.response_time else None,
            'last_modified': self.last_modified.isoformat() if self.last_modified else None
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Attendee':
        """从字典创建实例"""
        return cls(
            email=data['email'],
            name=data.get('name', ''),
            status=InviteStatus(data.get('status', 'no_response')),
            optional=data.get('optional', False),
            response_time=datetime.fromisoformat(data['response_time']) if data.get('response_time') else None,
            last_modified=datetime.fromisoformat(data['last_modified']) if data.get('last_modified') else datetime.now()
        )


@dataclass
class MeetingEvent:
    """会议事件数据模型"""
    id: str
    subject: str
    start_time: datetime
    end_time: datetime
    organizer: str
    description: str = ""
    location: str = ""
    attendees: List[Attendee] = field(default_factory=list)
    status: str = "confirmed"
    visibility: str = "private"
    is_recurring: bool = False
    recurrence_pattern: Optional[Dict[str, Any]] = None
    last_modified: datetime = field(default_factory=datetime.now)
    sync_timestamp: datetime = field(default_factory=datetime.now)
    source: str = ""
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典格式"""
        return {
            'id': self.id,
            'subject': self.subject,
            'description': self.description,
            'location': self.location,
            'start_time': self.start_time.isoformat(),
            'end_time': self.end_time.isoformat(),
            'organizer': self.organizer,
            'attendees': [attendee.to_dict() for attendee in self.attendees],
            'status': self.status,
            'visibility': self.visibility,
            'is_recurring': self.is_recurring,
            'recurrence_pattern': self.recurrence_pattern,
            'last_modified': self.last_modified.isoformat(),
            'sync_timestamp': self.sync_timestamp.isoformat(),
            'source': self.source
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'MeetingEvent':
        """从字典创建实例"""
        return cls(
            id=data['id'],
            subject=data['subject'],
            description=data.get('description', ''),
            location=data.get('location', ''),
            start_time=datetime.fromisoformat(data['start_time']),
            end_time=datetime.fromisoformat(data['end_time']),
            organizer=data['organizer'],
            attendees=[Attendee.from_dict(attendee) for attendee in data.get('attendees', [])],
            status=data.get('status', 'confirmed'),
            visibility=data.get('visibility', 'private'),
            is_recurring=data.get('is_recurring', False),
            recurrence_pattern=data.get('recurrence_pattern'),
            last_modified=datetime.fromisoformat(data.get('last_modified', datetime.now().isoformat())),
            sync_timestamp=datetime.fromisoformat(data.get('sync_timestamp', datetime.now().isoformat())),
            source=data.get('source', '')
        )
    
    def calculate_hash(self) -> str:
        """计算事件内容的哈希值用于检测变化"""
        content = f"{self.subject}{self.description}{self.location}{self.start_time.isoformat()}{self.end_time.isoformat()}{self.status}{self.visibility}"
        return hashlib.md5(content.encode()).hexdigest()


class EventListener:
    """事件监听器基类"""
    def __init__(self):
        self.callbacks: Dict[str, List[Callable]] = {}
    
    def add_listener(self, event_type: str, callback: Callable):
        """添加事件监听器"""
        if event_type not in self.callbacks:
            self.callbacks[event_type] = []
        self.callbacks[event_type].append(callback)
    
    def remove_listener(self, event_type: str, callback: Callable):
        """移除事件监听器"""
        if event_type in self.callbacks:
            try:
                self.callbacks[event_type].remove(callback)
            except ValueError:
                pass
    
    async def notify_listeners(self, event_type: str, data: Any):
        """通知所有监听器"""
        if event_type in self.callbacks:
            for callback in self.callbacks[event_type]:
                try:
                    if asyncio.iscoroutinefunction(callback):
                        await callback(data)
                    else:
                        callback(data)
                except Exception as e:
                    logger.error(f"事件监听器执行失败: {e}")


class InvitationHandler:
    """会议邀请处理器"""
    
    def __init__(self, sync_tracker=None):
        self.sync_tracker = sync_tracker
        self.listener = EventListener()
        self.pending_invitations: Dict[str, Dict[str, Any]] = {}
        self.response_cache: Dict[str, Dict[str, Any]] = {}
        
    def parse_email_invitation(self, email_content: str, email_subject: str, sender_email: str) -> Optional[MeetingEvent]:
        """解析邮件中的会议邀请"""
        try:
            # 提取基本信息
            event_id = self._extract_event_id(email_content) or str(uuid.uuid4())
            
            # 解析时间信息
            start_time, end_time = self._parse_time_info(email_content)
            if not start_time or not end_time:
                logger.warning("无法解析时间信息")
                return None
            
            # 提取主题
            subject = self._extract_subject(email_subject, email_content)
            
            # 提取地点
            location = self._extract_location(email_content)
            
            # 提取描述
            description = self._extract_description(email_content)
            
            # 提取参与者
            attendees = self._extract_attendees(email_content, sender_email)
            
            # 创建事件对象
            event = MeetingEvent(
                id=event_id,
                subject=subject,
                description=description,
                location=location,
                start_time=start_time,
                end_time=end_time,
                organizer=sender_email,
                attendees=attendees,
                source="email_invitation"
            )
            
            logger.info(f"成功解析会议邀请: {subject}")
            return event
            
        except Exception as e:
            logger.error(f"解析会议邀请失败: {e}")
            return None
    
    def _extract_event_id(self, content: str) -> Optional[str]:
        """提取事件ID"""
        patterns = [
            r'Event ID[:\s]+([a-fA-F0-9-]+)',
            r'UID[:\s]+([a-fA-F0-9-]+)',
            r'appointment-id[:\s]+([a-fA-F0-9-]+)',
            r'Calendar\.EntryID[:\s]+([a-fA-F0-9-]+)'
        ]
        
        for pattern in patterns:
            match = re.search(pattern, content, re.IGNORECASE)
            if match:
                return match.group(1)
        
        return None
    
    def _parse_time_info(self, content: str) -> tuple[Optional[datetime], Optional[datetime]]:
        """解析时间信息"""
        # 简化的日期时间解析
        time_patterns = [
            r'(\d{4}-\d{2}-\d{2})[T\s]+(\d{2}:\d{2}:\d{2})',
            r'(\d{2}/\d{2}/\d{4})[T\s]+(\d{2}:\d{2}:\d{2})',
            r'(\d{2}:\d{2})[T\s]+(\d{2}:\d{2})'
        ]
        
        # 这里应该实现更复杂的日期时间解析逻辑
        # 简化处理，返回当前时间
        now = datetime.now()
        end_time = now + timedelta(hours=1)
        return now, end_time
    
    def _extract_subject(self, email_subject: str, content: str) -> str:
        """提取主题"""
        # 尝试从主题中提取
        subject_patterns = [
            r'Invitation[:\s]+(.*)',
            r'会议[:\s]+(.*)',
            r'Meeting[:\s]+(.*)',
            r'邀请[:\s]+(.*)'
        ]
        
        for pattern in subject_patterns:
            match = re.search(pattern, email_subject, re.IGNORECASE)
            if match:
                return match.group(1).strip()
        
        # 从内容中提取
        content_patterns = [
            r'Subject[:\s]+(.*?)(?:\n|$)',
            r'标题[:\s]+(.*?)(?:\n|$)'
        ]
        
        for pattern in content_patterns:
            match = re.search(pattern, content, re.IGNORECASE)
            if match:
                return match.group(1).strip()
        
        return "会议邀请"
    
    def _extract_location(self, content: str) -> str:
        """提取地点信息"""
        patterns = [
            r'Location[:\s]+(.*?)(?:\n|$)',
            r'地点[:\s]+(.*?)(?:\n|$)',
            r'会议地点[:\s]+(.*?)(?:\n|$)'
        ]
        
        for pattern in patterns:
            match = re.search(pattern, content, re.IGNORECASE)
            if match:
                return match.group(1).strip()
        
        return ""
    
    def _extract_description(self, content: str) -> str:
        """提取描述信息"""
        patterns = [
            r'Description[:\s]+(.*?)(?:\n\n|\Z)',
            r'描述[:\s]+(.*?)(?:\n\n|\Z)',
            r'备注[:\s]+(.*?)(?:\n\n|\Z)'
        ]
        
        for pattern in patterns:
            match = re.search(pattern, content, re.IGNORECASE | re.DOTALL)
            if match:
                return match.group(1).strip()
        
        return ""
    
    def _extract_attendees(self, content: str, organizer_email: str) -> List[Attendee]:
        """提取参与者信息"""
        attendees = []
        
        # 解析参与者列表
        attendee_patterns = [
            r'Attendees?[:\s]+(.*?)(?:\n\n|\Z)',
            r'参与者[:\s]+(.*?)(?:\n\n|\Z)',
            r'邀请对象[:\s]+(.*?)(?:\n\n|\Z)'
        ]
        
        for pattern in attendee_patterns:
            match = re.search(pattern, content, re.IGNORECASE | re.DOTALL)
            if match:
                attendee_text = match.group(1).strip()
                # 简单的邮件地址提取
                email_pattern = r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b'
                emails = re.findall(email_pattern, attendee_text)
                
                for email in emails:
                    if email != organizer_email:
                        attendees.append(Attendee(email=email))
                break
        
        # 添加组织者
        if organizer_email not in [a.email for a in attendees]:
            attendees.insert(0, Attendee(email=organizer_email, name="组织者"))
        
        return attendees
    
    async def process_invitation_response(self, event_id: str, attendee_email: str, response: InviteStatus) -> bool:
        """处理邀请回复"""
        try:
            # 更新参与者状态
            event_data = self.sync_tracker.get_event(event_id) if self.sync_tracker else None
            if event_data:
                event = MeetingEvent.from_dict(event_data)
                
                # 查找并更新参与者
                for attendee in event.attendees:
                    if attendee.email == attendee_email:
                        attendee.status = response
                        attendee.response_time = datetime.now()
                        attendee.last_modified = datetime.now()
                        break
                
                # 更新事件同步信息
                event.sync_timestamp = datetime.now()
                
                # 保存更新
                if self.sync_tracker:
                    await self.sync_tracker.update_event(event)
                
                # 通知监听器
                await self.listener.notify_listeners('invitation_response', {
                    'event_id': event_id,
                    'attendee_email': attendee_email,
                    'response': response.value
                })
                
                logger.info(f"处理邀请回复: {event_id} - {attendee_email} - {response.value}")
                return True
            else:
                logger.warning(f"未找到事件: {event_id}")
                return False
                
        except Exception as e:
            logger.error(f"处理邀请回复失败: {e}")
            return False
    
    async def send_invitation(self, event: MeetingEvent, recipients: List[str]) -> Dict[str, Any]:
        """发送会议邀请"""
        try:
            # 生成邀请内容
            invitation_content = self._generate_invitation_content(event)
            
            # 这里应该集成实际的邮件发送逻辑
            # 简化处理，返回发送结果
            result = {
                'event_id': event.id,
                'recipients': recipients,
                'content': invitation_content,
                'sent_at': datetime.now().isoformat(),
                'status': 'sent'
            }
            
            # 缓存邀请记录
            self.pending_invitations[event.id] = result
            
            # 通知监听器
            await self.listener.notify_listeners('invitation_sent', result)
            
            logger.info(f"发送会议邀请: {event.subject} - {len(recipients)} 个接收者")
            return result
            
        except Exception as e:
            logger.error(f"发送会议邀请失败: {e}")
            return {'status': 'error', 'message': str(e)}
    
    def _generate_invitation_content(self, event: MeetingEvent) -> str:
        """生成邀请邮件内容"""
        content = f"""
会议主题: {event.subject}

时间: {event.start_time.strftime('%Y-%m-%d %H:%M')} - {event.end_time.strftime('%Y-%m-%d %H:%M')}

地点: {event.location}

描述: {event.description}

参与者: {', '.join([attendee.email for attendee in event.attendees])}

事件ID: {event.id}
        """.strip()
        
        return content
    
    def validate_invitation(self, invitation_data: Dict[str, Any]) -> List[str]:
        """验证邀请数据"""
        errors = []
        
        # 必需字段验证
        required_fields = ['subject', 'start_time', 'end_time', 'organizer']
        for field in required_fields:
            if field not in invitation_data or not invitation_data[field]:
                errors.append(f"缺少必需字段: {field}")
        
        # 时间验证
        try:
            start_time = datetime.fromisoformat(invitation_data['start_time'])
            end_time = datetime.fromisoformat(invitation_data['end_time'])
            if start_time >= end_time:
                errors.append("结束时间必须晚于开始时间")
        except (ValueError, KeyError):
            errors.append("时间格式无效")
        
        # 组织者邮箱验证
        organizer = invitation_data.get('organizer', '')
        email_pattern = r'^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}$'
        if not re.match(email_pattern, organizer):
            errors.append("组织者邮箱格式无效")
        
        return errors
    
    async def auto_respond_to_invitation(self, event_id: str, preference: str = "tentative") -> bool:
        """自动回复会议邀请"""
        try:
            event_data = self.sync_tracker.get_event(event_id) if self.sync_tracker else None
            if event_data:
                event = MeetingEvent.from_dict(event_data)
                
                # 根据偏好设置自动回复
                if preference == "accept":
                    response = InviteStatus.ACCEPTED
                elif preference == "decline":
                    response = InviteStatus.DECLINED
                else:
                    response = InviteStatus.TENTATIVE
                
                # 这里需要获取当前用户邮箱
                current_user_email = "current_user@example.com"
                
                success = await self.process_invitation_response(
                    event_id, current_user_email, response
                )
                
                if success:
                    logger.info(f"自动回复会议邀请: {event_id} - {response.value}")
                
                return success
            
            return False
            
        except Exception as e:
            logger.error(f"自动回复会议邀请失败: {e}")
            return False


class ConflictDetector:
    """冲突检测器"""
    
    def __init__(self):
        self.resolution_strategies = {
            ConflictResolution.MANUAL: self._manual_resolution,
            ConflictResolution.SOURCE_PREFERENCE: self._source_preference_resolution,
            ConflictResolution.LAST_MODIFIED_WINS: self._last_modified_wins_resolution,
            ConflictResolution.MERGE_VALUES: self._merge_values_resolution
        }
    
    def detect_conflicts(self, local_event: MeetingEvent, remote_event: MeetingEvent) -> List[str]:
        """检测两个事件之间的冲突"""
        conflicts = []
        
        # 主题冲突
        if local_event.subject != remote_event.subject:
            conflicts.append("subject_conflict")
        
        # 时间冲突
        if (local_event.start_time != remote_event.start_time or 
            local_event.end_time != remote_event.end_time):
            conflicts.append("time_conflict")
        
        # 地点冲突
        if local_event.location != remote_event.location:
            conflicts.append("location_conflict")
        
        # 参与者冲突
        local_attendees = set(a.email for a in local_event.attendees)
        remote_attendees = set(a.email for a in remote_event.attendees)
        if local_attendees != remote_attendees:
            conflicts.append("attendees_conflict")
        
        # 状态冲突
        if local_event.status != remote_event.status:
            conflicts.append("status_conflict")
        
        return conflicts
    
    def resolve_conflict(self, local_event: MeetingEvent, remote_event: MeetingEvent, 
                        strategy: ConflictResolution = ConflictResolution.LAST_MODIFIED_WINS) -> MeetingEvent:
        """解决冲突"""
        if strategy not in self.resolution_strategies:
            logger.warning(f"未知的冲突解决策略: {strategy}")
            strategy = ConflictResolution.LAST_MODIFIED_WINS
        
        resolver = self.resolution_strategies[strategy]
        return resolver(local_event, remote_event)
    
    def _manual_resolution(self, local_event: MeetingEvent, remote_event: MeetingEvent) -> MeetingEvent:
        """手动解决冲突 - 返回需要用户介入的事件"""
        # 标记为需要手动解决
        conflict_event = MeetingEvent(
            id=f"conflict_{local_event.id}",
            subject=f"CONFLICT: {local_event.subject}",
            description=f"本地修改: {local_event.last_modified}\n远程修改: {remote_event.last_modified}",
            start_time=local_event.start_time,
            end_time=local_event.end_time,
            organizer=local_event.organizer,
            attendees=local_event.attendees,
            status="conflict",
            source="conflict_resolution"
        )
        return conflict_event
    
    def _source_preference_resolution(self, local_event: MeetingEvent, remote_event: MeetingEvent) -> MeetingEvent:
        """源偏好解决冲突"""
        # 优先使用本地事件
        local_event.sync_timestamp = datetime.now()
        return local_event
    
    def _last_modified_wins_resolution(self, local_event: MeetingEvent, remote_event: MeetingEvent) -> MeetingEvent:
        """最后修改时间优先解决冲突"""
        if local_event.last_modified > remote_event.last_modified:
            local_event.sync_timestamp = datetime.now()
            return local_event
        else:
            remote_event.sync_timestamp = datetime.now()
            return remote_event
    
    def _merge_values_resolution(self, local_event: MeetingEvent, remote_event: MeetingEvent) -> MeetingEvent:
        """合并值解决冲突"""
        merged_event = MeetingEvent(
            id=local_event.id,
            subject=local_event.subject if local_event.last_modified > remote_event.last_modified else remote_event.subject,
            description=local_event.description or remote_event.description,
            location=local_event.location or remote_event.location,
            start_time=local_event.start_time if local_event.last_modified > remote_event.last_modified else remote_event.start_time,
            end_time=local_event.end_time if local_event.last_modified > remote_event.last_modified else remote_event.end_time,
            organizer=local_event.organizer or remote_event.organizer,
            attendees=local_event.attendees if local_event.last_modified > remote_event.last_modified else remote_event.attendees,
            status=local_event.status if local_event.last_modified > remote_event.last_modified else remote_event.status,
            visibility=local_event.visibility or remote_event.visibility,
            is_recurring=local_event.is_recurring or remote_event.is_recurring,
            recurrence_pattern=local_event.recurrence_pattern or remote_event.recurrence_pattern,
            last_modified=datetime.now(),
            sync_timestamp=datetime.now(),
            source="merged"
        )
        return merged_event


class IncrementalSync:
    """增量同步处理器"""
    
    def __init__(self, sync_tracker):
        self.sync_tracker = sync_tracker
        self.last_sync_time = datetime.now()
        self.delta_tokens: Dict[str, str] = {}
    
    async def perform_incremental_sync(self, source: str) -> Dict[str, Any]:
        """执行增量同步"""
        try:
            # 获取自上次同步以来的变更
            changes = await self._get_changes_since_last_sync(source)
            
            sync_result = {
                'source': source,
                'sync_time': datetime.now().isoformat(),
                'changes_detected': len(changes),
                'changes_applied': 0,
                'conflicts_detected': 0,
                'errors': []
            }
            
            for change in changes:
                try:
                    # 处理每个变更
                    success = await self._apply_change(change, source)
                    if success:
                        sync_result['changes_applied'] += 1
                    else:
                        sync_result['errors'].append(f"应用变更失败: {change.get('id', 'unknown')}")
                        
                except Exception as e:
                    sync_result['errors'].append(f"处理变更错误: {str(e)}")
            
            # 更新同步时间
            self.last_sync_time = datetime.now()
            
            logger.info(f"增量同步完成: {source} - {sync_result['changes_applied']}/{sync_result['changes_detected']} 项变更已应用")
            return sync_result
            
        except Exception as e:
            logger.error(f"增量同步失败: {e}")
            return {'status': 'error', 'message': str(e)}
    
    async def _get_changes_since_last_sync(self, source: str) -> List[Dict[str, Any]]:
        """获取自上次同步以来的变更"""
        # 这里应该实现具体的变更检测逻辑
        # 简化处理，返回空列表
        return []
    
    async def _apply_change(self, change: Dict[str, Any], source: str) -> bool:
        """应用单个变更"""
        try:
            event = MeetingEvent.from_dict(change)
            event.source = source
            
            # 检查是否为删除操作
            if change.get('deleted', False):
                return await self.sync_tracker.delete_event(event.id)
            else:
                # 插入或更新事件
                return await self.sync_tracker.upsert_event(event)
                
        except Exception as e:
            logger.error(f"应用变更失败: {e}")
            return False
    
    def generate_delta_token(self, source: str) -> str:
        """生成增量同步令牌"""
        token_data = f"{source}_{self.last_sync_time.isoformat()}"
        return hashlib.sha256(token_data.encode()).hexdigest()[:16]
    
    async def sync_with_delta_token(self, source: str, delta_token: str) -> Dict[str, Any]:
        """使用增量令牌进行同步"""
        # 验证令牌
        expected_token = self.generate_delta_token(source)
        if delta_token != expected_token:
            return {'status': 'error', 'message': '无效的增量令牌'}
        
        # 执行增量同步
        return await self.perform_incremental_sync(source)


# 使用示例和测试代码
if __name__ == "__main__":
    async def main():
        # 创建同步跟踪器（模拟）
        class MockSyncTracker:
            def get_event(self, event_id):
                return None
            
            async def update_event(self, event):
                pass
            
            async def upsert_event(self, event):
                return True
            
            async def delete_event(self, event_id):
                return True
        
        sync_tracker = MockSyncTracker()
        
        # 创建邀请处理器
        handler = InvitationHandler(sync_tracker)
        
        # 添加事件监听器
        async def on_invitation_sent(data):
            print(f"邀请已发送: {data['event_id']}")
        
        handler.listener.add_listener('invitation_sent', on_invitation_sent)
        
        # 创建示例会议事件
        event = MeetingEvent(
            id="test_event_001",
            subject="项目评审会议",
            description="讨论项目进度和下一步计划",
            location="会议室A",
            start_time=datetime.now() + timedelta(days=1, hours=9),
            end_time=datetime.now() + timedelta(days=1, hours=10),
            organizer="organizer@example.com",
            attendees=[
                Attendee(email="attendee1@example.com"),
                Attendee(email="attendee2@example.com")
            ]
        )
        
        # 发送邀请
        result = await handler.send_invitation(event, ["attendee1@example.com", "attendee2@example.com"])
        print(f"发送结果: {result}")
        
        # 处理回复
        success = await handler.process_invitation_response(
            "test_event_001", "attendee1@example.com", InviteStatus.ACCEPTED
        )
        print(f"处理回复结果: {success}")
        
        # 冲突检测示例
        detector = ConflictDetector()
        
        local_event = MeetingEvent(
            id="conflict_test",
            subject="本地会议",
            start_time=datetime.now(),
            end_time=datetime.now() + timedelta(hours=1),
            organizer="local@example.com"
        )
        
        remote_event = MeetingEvent(
            id="conflict_test",
            subject="远程会议",
            start_time=datetime.now() + timedelta(hours=1),
            end_time=datetime.now() + timedelta(hours=2),
            organizer="remote@example.com"
        )
        
        conflicts = detector.detect_conflicts(local_event, remote_event)
        print(f"检测到的冲突: {conflicts}")
        
        # 解决冲突
        resolved = detector.resolve_conflict(local_event, remote_event, ConflictResolution.LAST_MODIFIED_WINS)
        print(f"解决后的主题: {resolved.subject}")
    
    # 运行示例
    asyncio.run(main())