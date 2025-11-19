"""
冲突检测和解决算法模块
提供高级的冲突检测、智能解决策略和数据一致性保证
"""

import logging
import asyncio
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any, Set, Tuple, Union
from dataclasses import dataclass, field
from enum import Enum
import json
import hashlib
from abc import ABC, abstractmethod

# 导入本地模块
from invitation_handler import MeetingEvent, Attendee
from sync_tracker import SyncRecord, SyncStatus

logger = logging.getLogger(__name__)


class ConflictType(Enum):
    """冲突类型枚举"""
    CONTENT_CONFLICT = "content_conflict"  # 内容冲突
    TIME_CONFLICT = "time_conflict"        # 时间冲突
    PARTICIPANT_CONFLICT = "participant_conflict"  # 参与者冲突
    STATUS_CONFLICT = "status_conflict"    # 状态冲突
    RECURRENCE_CONFLICT = "recurrence_conflict"  # 重复冲突
    LOCATION_CONFLICT = "location_conflict"  # 地点冲突
    DELETION_CONFLICT = "deletion_conflict"  # 删除冲突


class ConflictSeverity(Enum):
    """冲突严重程度"""
    LOW = "low"        # 低严重程度
    MEDIUM = "medium"  # 中等严重程度
    HIGH = "high"      # 高严重程度
    CRITICAL = "critical"  # 关键严重程度


class MergeStrategy(Enum):
    """合并策略"""
    KEEP_LOCAL = "keep_local"
    KEEP_REMOTE = "keep_remote"
    KEEP_NEWEST = "keep_newest"
    MERGE_SMART = "merge_smart"
    MANUAL_REVIEW = "manual_review"


@dataclass
class ConflictInfo:
    """冲突信息数据模型"""
    conflict_id: str
    conflict_type: ConflictType
    severity: ConflictSeverity
    description: str
    affected_fields: List[str]
    local_value: Any
    remote_value: Any
    suggested_resolution: MergeStrategy
    confidence_score: float = 0.0  # 0.0-1.0
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'conflict_id': self.conflict_id,
            'conflict_type': self.conflict_type.value,
            'severity': self.severity.value,
            'description': self.description,
            'affected_fields': self.affected_fields,
            'local_value': self._serialize_value(self.local_value),
            'remote_value': self._serialize_value(self.remote_value),
            'suggested_resolution': self.suggested_resolution.value,
            'confidence_score': self.confidence_score,
            'metadata': self.metadata
        }
    
    def _serialize_value(self, value: Any) -> Any:
        """序列化值以支持JSON"""
        if isinstance(value, datetime):
            return value.isoformat()
        elif isinstance(value, list):
            return [self._serialize_value(item) for item in value]
        elif isinstance(value, dict):
            return {k: self._serialize_value(v) for k, v in value.items()}
        else:
            return value


@dataclass
class ConflictResolution:
    """冲突解决结果"""
    resolution_id: str
    conflict_id: str
    strategy: MergeStrategy
    resolved_value: Any
    timestamp: datetime
    resolved_by: str = "system"
    notes: str = ""
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'resolution_id': self.resolution_id,
            'conflict_id': self.conflict_id,
            'strategy': self.strategy.value,
            'resolved_value': self._serialize_value(self.resolved_value),
            'timestamp': self.timestamp.isoformat(),
            'resolved_by': self.resolved_by,
            'notes': self.notes
        }
    
    def _serialize_value(self, value: Any) -> Any:
        if isinstance(value, datetime):
            return value.isoformat()
        elif isinstance(value, list):
            return [self._serialize_value(item) for item in value]
        elif isinstance(value, dict):
            return {k: self._serialize_value(v) for k, v in value.items()}
        else:
            return value


class ConflictResolver(ABC):
    """冲突解决器抽象基类"""
    
    @abstractmethod
    async def resolve_conflict(self, conflict: ConflictInfo, context: Dict[str, Any]) -> ConflictResolution:
        """解决冲突"""
        pass


class ContentConflictResolver(ConflictResolver):
    """内容冲突解决器"""
    
    async def resolve_conflict(self, conflict: ConflictInfo, context: Dict[str, Any]) -> ConflictResolution:
        """解决内容冲突"""
        local_event = context.get('local_event')
        remote_event = context.get('remote_event')
        
        if not local_event or not remote_event:
            return ConflictResolution(
                resolution_id=f"manual_{conflict.conflict_id}",
                conflict_id=conflict.conflict_id,
                strategy=MergeStrategy.MANUAL_REVIEW,
                resolved_value=None,
                timestamp=datetime.now(),
                notes="缺少事件上下文"
            )
        
        # 基于修改时间决定保留哪个版本
        if local_event.last_modified > remote_event.last_modified:
            strategy = MergeStrategy.KEEP_LOCAL
            resolved_value = local_event.subject
        else:
            strategy = MergeStrategy.KEEP_REMOTE
            resolved_value = remote_event.subject
        
        return ConflictResolution(
            resolution_id=f"content_{conflict.conflict_id}",
            conflict_id=conflict.conflict_id,
            strategy=strategy,
            resolved_value=resolved_value,
            timestamp=datetime.now()
        )


class TimeConflictResolver(ConflictResolver):
    """时间冲突解决器"""
    
    async def resolve_conflict(self, conflict: ConflictInfo, context: Dict[str, Any]) -> ConflictResolution:
        """解决时间冲突"""
        local_event = context.get('local_event')
        remote_event = context.get('remote_event')
        
        if not local_event or not remote_event:
            return ConflictResolution(
                resolution_id=f"manual_{conflict.conflict_id}",
                conflict_id=conflict.conflict_id,
                strategy=MergeStrategy.MANUAL_REVIEW,
                resolved_value=None,
                timestamp=datetime.now()
            )
        
        # 检查时间重叠情况
        local_overlap = self._calculate_time_overlap(local_event, remote_event)
        remote_overlap = self._calculate_time_overlap(remote_event, local_event)
        
        # 选择重叠度更高的版本
        if local_overlap >= remote_overlap:
            strategy = MergeStrategy.KEEP_LOCAL
            resolved_value = {
                'start_time': local_event.start_time.isoformat(),
                'end_time': local_event.end_time.isoformat()
            }
        else:
            strategy = MergeStrategy.KEEP_REMOTE
            resolved_value = {
                'start_time': remote_event.start_time.isoformat(),
                'end_time': remote_event.end_time.isoformat()
            }
        
        return ConflictResolution(
            resolution_id=f"time_{conflict.conflict_id}",
            conflict_id=conflict.conflict_id,
            strategy=strategy,
            resolved_value=resolved_value,
            timestamp=datetime.now()
        )
    
    def _calculate_time_overlap(self, event1: MeetingEvent, event2: MeetingEvent) -> float:
        """计算两个事件的时间重叠度"""
        start_time = max(event1.start_time, event2.start_time)
        end_time = min(event1.end_time, event2.end_time)
        
        if end_time <= start_time:
            return 0.0
        
        overlap_duration = (end_time - start_time).total_seconds()
        total_duration = (event1.end_time - event1.start_time).total_seconds()
        
        return overlap_duration / total_duration if total_duration > 0 else 0.0


class ParticipantConflictResolver(ConflictResolver):
    """参与者冲突解决器"""
    
    async def resolve_conflict(self, conflict: ConflictInfo, context: Dict[str, Any]) -> ConflictResolution:
        """解决参与者冲突"""
        local_event = context.get('local_event')
        remote_event = context.get('remote_event')
        
        if not local_event or not remote_event:
            return ConflictResolution(
                resolution_id=f"manual_{conflict.conflict_id}",
                conflict_id=conflict.conflict_id,
                strategy=MergeStrategy.MANUAL_REVIEW,
                resolved_value=None,
                timestamp=datetime.now()
            )
        
        # 合并参与者列表
        all_attendees = {}
        
        # 添加本地参与者
        for attendee in local_event.attendees:
            all_attendees[attendee.email] = attendee
        
        # 添加远程参与者
        for attendee in remote_event.attendees:
            if attendee.email in all_attendees:
                # 冲突：保留状态更新较新的
                local_attendee = all_attendees[attendee.email]
                if attendee.last_modified > local_attendee.last_modified:
                    all_attendees[attendee.email] = attendee
            else:
                all_attendees[attendee.email] = attendee
        
        # 转换为列表格式
        resolved_attendees = list(all_attendees.values())
        
        return ConflictResolution(
            resolution_id=f"participants_{conflict.conflict_id}",
            conflict_id=conflict.conflict_id,
            strategy=MergeStrategy.MERGE_SMART,
            resolved_value=[a.to_dict() for a in resolved_attendees],
            timestamp=datetime.now()
        )


class AdvancedConflictDetector:
    """高级冲突检测器"""
    
    def __init__(self):
        self.resolvers = {
            ConflictType.CONTENT_CONFLICT: ContentConflictResolver(),
            ConflictType.TIME_CONFLICT: TimeConflictResolver(),
            ConflictType.PARTICIPANT_CONFLICT: ParticipantConflictResolver(),
            ConflictType.STATUS_CONFLICT: ContentConflictResolver(),
            ConflictType.LOCATION_CONFLICT: ContentConflictResolver(),
            ConflictType.RECURRENCE_CONFLICT: ContentConflictResolver()
        }
    
    def detect_conflicts(self, local_event: MeetingEvent, remote_event: MeetingEvent, 
                        sync_context: Dict[str, Any] = None) -> List[ConflictInfo]:
        """检测两个事件之间的所有冲突"""
        conflicts = []
        
        if not local_event or not remote_event:
            return conflicts
        
        # 内容冲突检测
        content_conflicts = self._detect_content_conflicts(local_event, remote_event)
        conflicts.extend(content_conflicts)
        
        # 时间冲突检测
        time_conflicts = self._detect_time_conflicts(local_event, remote_event)
        conflicts.extend(time_conflicts)
        
        # 参与者冲突检测
        participant_conflicts = self._detect_participant_conflicts(local_event, remote_event)
        conflicts.extend(participant_conflicts)
        
        # 状态冲突检测
        status_conflicts = self._detect_status_conflicts(local_event, remote_event)
        conflicts.extend(status_conflicts)
        
        # 地点冲突检测
        location_conflicts = self._detect_location_conflicts(local_event, remote_event)
        conflicts.extend(location_conflicts)
        
        # 重复事件冲突检测
        recurrence_conflicts = self._detect_recurrence_conflicts(local_event, remote_event)
        conflicts.extend(recurrence_conflicts)
        
        return conflicts
    
    def _detect_content_conflicts(self, local_event: MeetingEvent, remote_event: MeetingEvent) -> List[ConflictInfo]:
        """检测内容冲突"""
        conflicts = []
        
        # 主题冲突
        if local_event.subject != remote_event.subject:
            conflicts.append(ConflictInfo(
                conflict_id=f"content_subject_{local_event.id}",
                conflict_type=ConflictType.CONTENT_CONFLICT,
                severity=self._calculate_content_severity(local_event, remote_event, 'subject'),
                description=f"主题冲突: 本地='{local_event.subject}', 远程='{remote_event.subject}'",
                affected_fields=['subject'],
                local_value=local_event.subject,
                remote_value=remote_event.subject,
                suggested_resolution=MergeStrategy.KEEP_NEWEST,
                confidence_score=self._calculate_content_confidence(local_event, remote_event, 'subject')
            ))
        
        # 描述冲突
        if local_event.description != remote_event.description:
            conflicts.append(ConflictInfo(
                conflict_id=f"content_description_{local_event.id}",
                conflict_type=ConflictType.CONTENT_CONFLICT,
                severity=ConflictSeverity.LOW,
                description=f"描述冲突: 本地='{local_event.description}', 远程='{remote_event.description}'",
                affected_fields=['description'],
                local_value=local_event.description,
                remote_value=remote_event.description,
                suggested_resolution=MergeStrategy.KEEP_NEWEST,
                confidence_score=0.7
            ))
        
        return conflicts
    
    def _detect_time_conflicts(self, local_event: MeetingEvent, remote_event: MeetingEvent) -> List[ConflictInfo]:
        """检测时间冲突"""
        conflicts = []
        
        # 检查开始时间
        if local_event.start_time != remote_event.start_time:
            overlap_degree = self._calculate_time_overlap(local_event, remote_event)
            severity = ConflictSeverity.HIGH if overlap_degree < 0.5 else ConflictSeverity.MEDIUM
            
            conflicts.append(ConflictInfo(
                conflict_id=f"time_start_{local_event.id}",
                conflict_type=ConflictType.TIME_CONFLICT,
                severity=severity,
                description=f"开始时间冲突: 本地={local_event.start_time}, 远程={remote_event.start_time}",
                affected_fields=['start_time'],
                local_value=local_event.start_time.isoformat(),
                remote_value=remote_event.start_time.isoformat(),
                suggested_resolution=MergeStrategy.KEEP_NEWEST,
                confidence_score=0.9,
                metadata={'overlap_degree': overlap_degree}
            ))
        
        # 检查结束时间
        if local_event.end_time != remote_event.end_time:
            overlap_degree = self._calculate_time_overlap(local_event, remote_event)
            severity = ConflictSeverity.HIGH if overlap_degree < 0.5 else ConflictSeverity.MEDIUM
            
            conflicts.append(ConflictInfo(
                conflict_id=f"time_end_{local_event.id}",
                conflict_type=ConflictType.TIME_CONFLICT,
                severity=severity,
                description=f"结束时间冲突: 本地={local_event.end_time}, 远程={remote_event.end_time}",
                affected_fields=['end_time'],
                local_value=local_event.end_time.isoformat(),
                remote_value=remote_event.end_time.isoformat(),
                suggested_resolution=MergeStrategy.KEEP_NEWEST,
                confidence_score=0.9,
                metadata={'overlap_degree': overlap_degree}
            ))
        
        return conflicts
    
    def _detect_participant_conflicts(self, local_event: MeetingEvent, remote_event: MeetingEvent) -> List[ConflictInfo]:
        """检测参与者冲突"""
        conflicts = []
        
        # 比较参与者列表
        local_emails = {a.email for a in local_event.attendees}
        remote_emails = {a.email for a in remote_event.attendees}
        
        # 添加的参与者
        added_participants = remote_emails - local_emails
        if added_participants:
            conflicts.append(ConflictInfo(
                conflict_id=f"participants_added_{local_event.id}",
                conflict_type=ConflictType.PARTICIPANT_CONFLICT,
                severity=ConflictSeverity.MEDIUM,
                description=f"远程添加了参与者: {', '.join(added_participants)}",
                affected_fields=['attendees'],
                local_value=list(local_emails),
                remote_value=list(remote_emails),
                suggested_resolution=MergeStrategy.MERGE_SMART,
                confidence_score=0.8,
                metadata={'added_participants': list(added_participants)}
            ))
        
        # 移除的参与者
        removed_participants = local_emails - remote_emails
        if removed_participants:
            conflicts.append(ConflictInfo(
                conflict_id=f"participants_removed_{local_event.id}",
                conflict_type=ConflictType.PARTICIPANT_CONFLICT,
                severity=ConflictSeverity.HIGH,
                description=f"远程移除了参与者: {', '.join(removed_participants)}",
                affected_fields=['attendees'],
                local_value=list(local_emails),
                remote_value=list(remote_emails),
                suggested_resolution=MergeStrategy.MANUAL_REVIEW,
                confidence_score=0.7,
                metadata={'removed_participants': list(removed_participants)}
            ))
        
        # 参与者状态冲突
        for local_attendee in local_event.attendees:
            for remote_attendee in remote_event.attendees:
                if local_attendee.email == remote_attendee.email:
                    if local_attendee.status != remote_attendee.status:
                        conflicts.append(ConflictInfo(
                            conflict_id=f"participants_status_{local_event.id}_{local_attendee.email}",
                            conflict_type=ConflictType.PARTICIPANT_CONFLICT,
                            severity=ConflictSeverity.LOW,
                            description=f"参与者状态冲突: {local_attendee.email} 本地={local_attendee.status.value}, 远程={remote_attendee.status.value}",
                            affected_fields=['attendees.status'],
                            local_value=local_attendee.status.value,
                            remote_value=remote_attendee.status.value,
                            suggested_resolution=MergeStrategy.KEEP_NEWEST,
                            confidence_score=0.6
                        ))
        
        return conflicts
    
    def _detect_status_conflicts(self, local_event: MeetingEvent, remote_event: MeetingEvent) -> List[ConflictInfo]:
        """检测状态冲突"""
        conflicts = []
        
        if local_event.status != remote_event.status:
            conflicts.append(ConflictInfo(
                conflict_id=f"status_{local_event.id}",
                conflict_type=ConflictType.STATUS_CONFLICT,
                severity=ConflictSeverity.MEDIUM,
                description=f"状态冲突: 本地={local_event.status}, 远程={remote_event.status}",
                affected_fields=['status'],
                local_value=local_event.status,
                remote_value=remote_event.status,
                suggested_resolution=MergeStrategy.KEEP_NEWEST,
                confidence_score=0.8
            ))
        
        return conflicts
    
    def _detect_location_conflicts(self, local_event: MeetingEvent, remote_event: MeetingEvent) -> List[ConflictInfo]:
        """检测地点冲突"""
        conflicts = []
        
        if local_event.location != remote_event.location:
            conflicts.append(ConflictInfo(
                conflict_id=f"location_{local_event.id}",
                conflict_type=ConflictType.LOCATION_CONFLICT,
                severity=ConflictSeverity.LOW,
                description=f"地点冲突: 本地='{local_event.location}', 远程='{remote_event.location}'",
                affected_fields=['location'],
                local_value=local_event.location,
                remote_value=remote_event.location,
                suggested_resolution=MergeStrategy.KEEP_NEWEST,
                confidence_score=0.7
            ))
        
        return conflicts
    
    def _detect_recurrence_conflicts(self, local_event: MeetingEvent, remote_event: MeetingEvent) -> List[ConflictInfo]:
        """检测重复事件冲突"""
        conflicts = []
        
        # 检查重复模式是否一致
        local_pattern = local_event.recurrence_pattern
        remote_pattern = remote_event.recurrence_pattern
        
        if local_pattern != remote_pattern:
            conflicts.append(ConflictInfo(
                conflict_id=f"recurrence_{local_event.id}",
                conflict_type=ConflictType.RECURRENCE_CONFLICT,
                severity=ConflictSeverity.HIGH,
                description="重复模式冲突",
                affected_fields=['recurrence_pattern'],
                local_value=local_pattern,
                remote_value=remote_pattern,
                suggested_resolution=MergeStrategy.MANUAL_REVIEW,
                confidence_score=0.9
            ))
        
        return conflicts
    
    def _calculate_content_severity(self, local_event: MeetingEvent, remote_event: MeetingEvent, field: str) -> ConflictSeverity:
        """计算内容冲突的严重程度"""
        local_value = getattr(local_event, field)
        remote_value = getattr(remote_event, field)
        
        # 简单的严重程度计算
        if field == 'subject':
            if not local_value or not remote_value:
                return ConflictSeverity.HIGH
            elif local_value != remote_value:
                return ConflictSeverity.MEDIUM
        
        return ConflictSeverity.LOW
    
    def _calculate_content_confidence(self, local_event: MeetingEvent, remote_event: MeetingEvent, field: str) -> float:
        """计算内容冲突的置信度"""
        local_value = getattr(local_event, field)
        remote_value = getattr(remote_event, field)
        
        # 基于修改时间的置信度计算
        time_diff = abs((local_event.last_modified - remote_event.last_modified).total_seconds())
        if time_diff > 3600:  # 超过1小时
            return 0.9
        elif time_diff > 300:  # 超过5分钟
            return 0.7
        else:
            return 0.6
    
    def _calculate_time_overlap(self, event1: MeetingEvent, event2: MeetingEvent) -> float:
        """计算时间重叠度"""
        start_time = max(event1.start_time, event2.start_time)
        end_time = min(event1.end_time, event2.end_time)
        
        if end_time <= start_time:
            return 0.0
        
        overlap_duration = (end_time - start_time).total_seconds()
        total_duration = (event1.end_time - event1.start_time).total_seconds()
        
        return overlap_duration / total_duration if total_duration > 0 else 0.0


class IntelligentConflictResolver:
    """智能冲突解决器"""
    
    def __init__(self):
        self.detector = AdvancedConflictDetector()
        self.resolution_history: Dict[str, ConflictResolution] = {}
        self.user_preferences: Dict[str, MergeStrategy] = {}
    
    def set_user_preference(self, conflict_type: ConflictType, strategy: MergeStrategy):
        """设置用户偏好"""
        self.user_preferences[conflict_type.value] = strategy
    
    async def resolve_conflicts(self, local_event: MeetingEvent, remote_event: MeetingEvent,
                              context: Dict[str, Any] = None) -> Tuple[MeetingEvent, List[ConflictResolution]]:
        """解决所有冲突并返回解决后的事件"""
        if context is None:
            context = {}
        
        # 检测冲突
        conflicts = self.detector.detect_conflicts(local_event, remote_event, context)
        
        if not conflicts:
            # 无冲突，合并数据
            return self._merge_events(local_event, remote_event), []
        
        resolutions = []
        resolved_event = local_event
        
        for conflict in conflicts:
            try:
                resolution = await self._resolve_single_conflict(conflict, context)
                resolutions.append(resolution)
                
                # 应用解决策略
                resolved_event = self._apply_resolution(resolved_event, conflict, resolution)
                
            except Exception as e:
                logger.error(f"解决冲突失败: {conflict.conflict_id} - {e}")
                # 如果解决失败，使用手动审查策略
                manual_resolution = ConflictResolution(
                    resolution_id=f"manual_{conflict.conflict_id}",
                    conflict_id=conflict.conflict_id,
                    strategy=MergeStrategy.MANUAL_REVIEW,
                    resolved_value=None,
                    timestamp=datetime.now(),
                    notes=f"自动解决失败: {str(e)}"
                )
                resolutions.append(manual_resolution)
        
        # 更新解决历史
        for resolution in resolutions:
            self.resolution_history[resolution.conflict_id] = resolution
        
        return resolved_event, resolutions
    
    async def _resolve_single_conflict(self, conflict: ConflictInfo, context: Dict[str, Any]) -> ConflictResolution:
        """解决单个冲突"""
        # 检查是否有用户偏好
        user_strategy = self.user_preferences.get(conflict.conflict_type.value)
        if user_strategy:
            return ConflictResolution(
                resolution_id=f"user_preference_{conflict.conflict_id}",
                conflict_id=conflict.conflict_id,
                strategy=user_strategy,
                resolved_value=conflict.remote_value if user_strategy == MergeStrategy.KEEP_REMOTE else conflict.local_value,
                timestamp=datetime.now(),
                notes="基于用户偏好"
            )
        
        # 使用对应的解决器
        resolver = self.detector.resolvers.get(conflict.conflict_type)
        if resolver:
            return await resolver.resolve_conflict(conflict, context)
        else:
            # 默认策略
            return ConflictResolution(
                resolution_id=f"default_{conflict.conflict_id}",
                conflict_id=conflict.conflict_id,
                strategy=conflict.suggested_resolution,
                resolved_value=conflict.remote_value if conflict.suggested_resolution == MergeStrategy.KEEP_REMOTE else conflict.local_value,
                timestamp=datetime.now(),
                notes="默认解决策略"
            )
    
    def _apply_resolution(self, event: MeetingEvent, conflict: ConflictInfo, resolution: ConflictResolution) -> MeetingEvent:
        """应用冲突解决策略到事件"""
        # 创建事件副本
        resolved_event = MeetingEvent(
            id=event.id,
            subject=event.subject,
            description=event.description,
            location=event.location,
            start_time=event.start_time,
            end_time=event.end_time,
            organizer=event.organizer,
            attendees=event.attendees.copy(),
            status=event.status,
            visibility=event.visibility,
            is_recurring=event.is_recurring,
            recurrence_pattern=event.recurrence_pattern,
            last_modified=datetime.now(),
            sync_timestamp=datetime.now(),
            source="conflict_resolution"
        )
        
        # 根据冲突类型应用解决
        if conflict.conflict_type == ConflictType.CONTENT_CONFLICT:
            if 'subject' in conflict.affected_fields:
                resolved_event.subject = resolution.resolved_value
            elif 'description' in conflict.affected_fields:
                resolved_event.description = resolution.resolved_value
        
        elif conflict.conflict_type == ConflictType.TIME_CONFLICT:
            if isinstance(resolution.resolved_value, dict):
                resolved_event.start_time = datetime.fromisoformat(resolution.resolved_value['start_time'])
                resolved_event.end_time = datetime.fromisoformat(resolution.resolved_value['end_time'])
        
        elif conflict.conflict_type == ConflictType.PARTICIPANT_CONFLICT:
            if isinstance(resolution.resolved_value, list):
                resolved_event.attendees = [Attendee.from_dict(a) for a in resolution.resolved_value]
        
        elif conflict.conflict_type == ConflictType.STATUS_CONFLICT:
            resolved_event.status = resolution.resolved_value
        
        elif conflict.conflict_type == ConflictType.LOCATION_CONFLICT:
            resolved_event.location = resolution.resolved_value
        
        return resolved_event
    
    def _merge_events(self, local_event: MeetingEvent, remote_event: MeetingEvent) -> MeetingEvent:
        """合并两个无冲突的事件"""
        # 优先使用较新的事件
        if local_event.last_modified >= remote_event.last_modified:
            base_event = local_event
            update_event = remote_event
        else:
            base_event = remote_event
            update_event = local_event
        
        # 智能合并字段
        merged_event = MeetingEvent(
            id=base_event.id,
            subject=base_event.subject or update_event.subject,
            description=base_event.description or update_event.description,
            location=base_event.location or update_event.location,
            start_time=base_event.start_time if base_event.last_modified >= update_event.last_modified else update_event.start_time,
            end_time=base_event.end_time if base_event.last_modified >= update_event.last_modified else update_event.end_time,
            organizer=base_event.organizer or update_event.organizer,
            attendees=base_event.attendees if base_event.last_modified >= update_event.last_modified else update_event.attendees,
            status=base_event.status or update_event.status,
            visibility=base_event.visibility or update_event.visibility,
            is_recurring=base_event.is_recurring or update_event.is_recurring,
            recurrence_pattern=base_event.recurrence_pattern or update_event.recurrence_pattern,
            last_modified=datetime.now(),
            sync_timestamp=datetime.now(),
            source="merged"
        )
        
        return merged_event
    
    def get_resolution_statistics(self) -> Dict[str, Any]:
        """获取解决统计信息"""
        strategy_counts = {}
        conflict_type_counts = {}
        
        for resolution in self.resolution_history.values():
            # 统计策略使用情况
            strategy = resolution.strategy.value
            strategy_counts[strategy] = strategy_counts.get(strategy, 0) + 1
            
            # 统计冲突类型
            # 这里需要从resolution中获取冲突类型，暂时简化
            conflict_type_counts["unknown"] = conflict_type_counts.get("unknown", 0) + 1
        
        return {
            'total_resolutions': len(self.resolution_history),
            'strategy_distribution': strategy_counts,
            'conflict_type_distribution': conflict_type_counts,
            'user_preferences': {k: v.value for k, v in self.user_preferences.items()}
        }


# 使用示例
if __name__ == "__main__":
    async def main():
        # 创建智能冲突解决器
        resolver = IntelligentConflictResolver()
        
        # 设置用户偏好
        resolver.set_user_preference(ConflictType.CONTENT_CONFLICT, MergeStrategy.KEEP_NEWEST)
        
        # 创建测试事件
        local_event = MeetingEvent(
            id="test_conflict_001",
            subject="本地会议标题",
            description="本地描述",
            location="本地地点",
            start_time=datetime.now() + timedelta(hours=1),
            end_time=datetime.now() + timedelta(hours=2),
            organizer="local@example.com",
            attendees=[Attendee(email="user1@example.com")],
            last_modified=datetime.now() - timedelta(minutes=30)
        )
        
        remote_event = MeetingEvent(
            id="test_conflict_001",
            subject="远程会议标题",
            description="远程描述",
            location="远程地点",
            start_time=datetime.now() + timedelta(hours=2),
            end_time=datetime.now() + timedelta(hours=3),
            organizer="remote@example.com",
            attendees=[Attendee(email="user1@example.com"), Attendee(email="user2@example.com")],
            last_modified=datetime.now()
        )
        
        # 检测冲突
        conflicts = resolver.detector.detect_conflicts(local_event, remote_event)
        print(f"检测到 {len(conflicts)} 个冲突")
        for conflict in conflicts:
            print(f"- {conflict.conflict_type.value}: {conflict.description}")
        
        # 解决冲突
        resolved_event, resolutions = await resolver.resolve_conflicts(local_event, remote_event)
        print(f"\n解决后的事件主题: {resolved_event.subject}")
        print(f"解决策略: {[r.strategy.value for r in resolutions]}")
        
        # 获取统计信息
        stats = resolver.get_resolution_statistics()
        print(f"\n解决统计: {stats}")
    
    # 运行示例
    asyncio.run(main())