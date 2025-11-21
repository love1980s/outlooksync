#!/usr/bin/env python3
"""
同步引擎模块 - 提供高性能的文件和日历数据同步服务
支持增量同步、冲突检测和解决、实时同步等功能
特别优化iOS CalDAV客户端兼容性
"""

import asyncio
import hashlib
import json
import logging
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple, Any
from dataclasses import dataclass, asdict
from enum import Enum

import aiofiles
import aiohttp
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn

from .cache_manager import CacheManager
from .utils.logger import get_logger
from .utils.exceptions import SyncError


class SyncType(Enum):
    """同步类型"""
    FULL = "full"
    INCREMENTAL = "incremental"
    REALTIME = "realtime"


class ConflictResolution(Enum):
    """冲突解决策略"""
    SERVER_WINS = "server_wins"
    CLIENT_WINS = "client_wins"
    NEWER_WINS = "newer_wins"
    MANUAL = "manual"


@dataclass
class SyncRecord:
    """同步记录"""
    id: str
    resource_path: str
    etag: str
    last_modified: datetime
    sync_token: str
    sync_type: SyncType
    status: str
    created_at: datetime = None
    updated_at: datetime = None
    
    def __post_init__(self):
        if self.created_at is None:
            self.created_at = datetime.now()
        self.updated_at = datetime.now()


@dataclass
class ChangeItem:
    """变更项目"""
    path: str
    operation: str  # 'create', 'update', 'delete'
    etag: Optional[str]
    last_modified: Optional[datetime]
    size: Optional[int]
    content_hash: Optional[str]
    metadata: Optional[Dict[str, Any]]


@dataclass
class SyncConflict:
    """同步冲突"""
    resource_path: str
    local_etag: str
    remote_etag: str
    local_modified: datetime
    remote_modified: datetime
    resolution: ConflictResolution
    resolved_at: Optional[datetime] = None
    resolution_note: Optional[str] = None


class ChangeDetector:
    """变更检测器"""
    
    def __init__(self, cache_manager: CacheManager):
        self.cache_manager = cache_manager
        self.logger = get_logger(__name__)
        
    async def detect_changes(self, sync_token: str) -> Tuple[List[ChangeItem], str]:
        """检测变更并返回新的同步令牌"""
        try:
            # 获取上次同步状态
            last_sync = await self.cache_manager.get(f"sync_state:{sync_token}")
            if not last_sync:
                # 全量同步
                changes = await self._full_sync_scan()
                new_sync_token = await self._generate_sync_token(changes)
            else:
                # 增量同步
                changes = await self._incremental_sync_scan(last_sync)
                new_sync_token = await self._generate_sync_token(changes)
            
            return changes, new_sync_token
            
        except Exception as e:
            self.logger.error(f"变更检测失败: {e}")
            raise SyncError(f"变更检测失败: {e}")
    
    async def _full_sync_scan(self) -> List[ChangeItem]:
        """全量扫描"""
        changes = []
        # 这里应该调用群晖NAS API或WebDAV来扫描所有资源
        # 简化实现，实际项目中需要根据具体API调整
        return changes
    
    async def _incremental_sync_scan(self, last_sync_state: Dict) -> List[ChangeItem]:
        """增量扫描"""
        changes = []
        # 根据上次的同步令牌和状态进行增量扫描
        return changes
    
    async def _generate_sync_token(self, changes: List[ChangeItem]) -> str:
        """生成同步令牌"""
        content = json.dumps([asdict(change) for change in changes], default=str)
        return hashlib.sha256(content.encode()).hexdigest()


class ConflictResolver:
    """冲突解决器"""
    
    def __init__(self, resolution_strategy: ConflictResolution = ConflictResolution.NEWER_WINS):
        self.resolution_strategy = resolution_strategy
        self.logger = get_logger(__name__)
        
    async def resolve_conflicts(self, conflicts: List[SyncConflict]) -> List[SyncConflict]:
        """解决冲突"""
        resolved_conflicts = []
        
        for conflict in conflicts:
            if self.resolution_strategy == ConflictResolution.SERVER_WINS:
                resolved = await self._server_wins_resolution(conflict)
            elif self.resolution_strategy == ConflictResolution.CLIENT_WINS:
                resolved = await self._client_wins_resolution(conflict)
            elif self.resolution_strategy == ConflictResolution.NEWER_WINS:
                resolved = await self._newer_wins_resolution(conflict)
            else:  # MANUAL
                resolved = await self._manual_resolution(conflict)
            
            resolved_conflicts.append(resolved)
        
        return resolved_conflicts
    
    async def _server_wins_resolution(self, conflict: SyncConflict) -> SyncConflict:
        """服务器优先策略"""
        conflict.resolution = ConflictResolution.SERVER_WINS
        conflict.resolved_at = datetime.now()
        conflict.resolution_note = "服务器版本优先"
        return conflict
    
    async def _client_wins_resolution(self, conflict: SyncConflict) -> SyncConflict:
        """客户端优先策略"""
        conflict.resolution = ConflictResolution.CLIENT_WINS
        conflict.resolved_at = datetime.now()
        conflict.resolution_note = "客户端版本优先"
        return conflict
    
    async def _newer_wins_resolution(self, conflict: SyncConflict) -> SyncConflict:
        """较新版本优先"""
        if conflict.remote_modified > conflict.local_modified:
            conflict.resolution = ConflictResolution.SERVER_WINS
            conflict.resolution_note = "服务器版本较新"
        else:
            conflict.resolution = ConflictResolution.CLIENT_WINS
            conflict.resolution_note = "客户端版本较新"
        
        conflict.resolved_at = datetime.now()
        return conflict
    
    async def _manual_resolution(self, conflict: SyncConflict) -> SyncConflict:
        """手动解决策略"""
        conflict.resolution = ConflictResolution.MANUAL
        conflict.resolution_note = "需要手动解决"
        # 在实际应用中，这里需要等待用户交互
        return conflict


class SyncEngine:
    """同步引擎主类"""
    
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.cache_manager = CacheManager(config)
        self.change_detector = ChangeDetector(self.cache_manager)
        self.conflict_resolver = ConflictResolver(
            ConflictResolution(config.get('conflict_resolution', 'newer_wins'))
        )
        self.logger = get_logger(__name__)
        
        # 同步队列
        self.sync_queue = asyncio.Queue()
        self.conflict_queue = asyncio.Queue()
        
        # 统计信息
        self.stats = {
            'total_syncs': 0,
            'successful_syncs': 0,
            'conflicts_detected': 0,
            'conflicts_resolved': 0,
            'last_sync_time': None
        }
        
        # iOS CalDAV 特定配置
        self.ios_compatibility = {
            'calendar_auto_schedule': True,
            'principal_url': config.get('principal_url'),
            'calendar_home_set': config.get('calendar_home_set'),
            'timezone_support': True,
            'supported_calendars': config.get('supported_calendars', []),
            '邀请处理': {
                'inbox_enabled': True,
                'outbox_enabled': True,
                'schedule_agent': 'server',
                'calendar_user_address_set': True
            }
        }
    
    async def initialize(self):
        """初始化同步引擎"""
        self.logger.info("初始化同步引擎...")
        await self.cache_manager.initialize()
        
        # 启动后台任务
        asyncio.create_task(self._sync_worker())
        asyncio.create_task(self._conflict_worker())
        asyncio.create_task(self._cleanup_worker())
        
        self.logger.info("同步引擎初始化完成")
    
    async def start_sync(self, sync_type: SyncType = SyncType.INCREMENTAL):
        """启动同步任务"""
        try:
            self.logger.info(f"启动同步任务: {sync_type.value}")
            
            # 检测变更
            changes, new_sync_token = await self.change_detector.detect_changes("")
            
            if not changes:
                self.logger.info("未检测到变更")
                return
            
            # 检测冲突
            conflicts = await self._detect_conflicts(changes)
            
            if conflicts:
                self.logger.warning(f"检测到 {len(conflicts)} 个冲突")
                for conflict in conflicts:
                    await self.conflict_queue.put(conflict)
                
                self.stats['conflicts_detected'] += len(conflicts)
                
                # 解决冲突
                resolved_conflicts = await self.conflict_resolver.resolve_conflicts(conflicts)
                changes = await self._apply_conflict_resolutions(changes, resolved_conflicts)
            
            # 同步变更
            for change in changes:
                await self.sync_queue.put(change)
            
            self.stats['total_syncs'] += 1
            self.stats['last_sync_time'] = datetime.now()
            
            # 更新同步令牌
            await self.cache_manager.set("current_sync_token", new_sync_token)
            
            self.logger.info(f"同步任务完成，处理了 {len(changes)} 个变更")
            
        except Exception as e:
            self.logger.error(f"同步任务失败: {e}")
            raise SyncError(f"同步任务失败: {e}")
    
    async def _detect_conflicts(self, changes: List[ChangeItem]) -> List[SyncConflict]:
        """检测冲突"""
        conflicts = []
        
        for change in changes:
            if change.operation in ['create', 'update']:
                # 检查本地和远程版本
                local_record = await self.cache_manager.get(f"local_record:{change.path}")
                remote_record = await self.cache_manager.get(f"remote_record:{change.path}")
                
                if local_record and remote_record and local_record['etag'] != remote_record['etag']:
                    conflict = SyncConflict(
                        resource_path=change.path,
                        local_etag=local_record['etag'],
                        remote_etag=remote_record['etag'],
                        local_modified=datetime.fromisoformat(local_record['last_modified']),
                        remote_modified=datetime.fromisoformat(remote_record['last_modified']),
                        resolution=ConflictResolution.NEWER_WINS
                    )
                    conflicts.append(conflict)
        
        return conflicts
    
    async def _apply_conflict_resolutions(
        self, 
        changes: List[ChangeItem], 
        resolved_conflicts: List[SyncConflict]
    ) -> List[ChangeItem]:
        """应用冲突解决结果"""
        resolved_changes = []
        
        for change in changes:
            # 检查是否有相关的冲突
            relevant_conflict = next(
                (c for c in resolved_conflicts if c.resource_path == change.path), 
                None
            )
            
            if relevant_conflict and relevant_conflict.resolution in [
                ConflictResolution.SERVER_WINS, 
                ConflictResolution.CLIENT_WINS
            ]:
                # 根据冲突解决策略决定是否应用变更
                if (relevant_conflict.resolution == ConflictResolution.SERVER_WINS and 
                    change.operation == 'update'):
                    # 服务器优先，跳过客户端更新
                    continue
                elif (relevant_conflict.resolution == ConflictResolution.CLIENT_WINS and 
                      change.operation == 'update'):
                    # 客户端优先，强制应用更新
                    change.operation = 'force_update'
            
            resolved_changes.append(change)
        
        return resolved_changes
    
    async def _sync_worker(self):
        """同步工作器"""
        while True:
            try:
                change = await self.sync_queue.get()
                await self._process_change(change)
                self.sync_queue.task_done()
                
            except Exception as e:
                self.logger.error(f"同步工作器错误: {e}")
                await asyncio.sleep(5)
    
    async def _process_change(self, change: ChangeItem):
        """处理单个变更"""
        try:
            if change.operation == 'create':
                await self._create_resource(change)
            elif change.operation == 'update':
                await self._update_resource(change)
            elif change.operation == 'delete':
                await self._delete_resource(change)
            elif change.operation == 'force_update':
                await self._force_update_resource(change)
            
            self.stats['successful_syncs'] += 1
            
        except Exception as e:
            self.logger.error(f"处理变更失败 {change.path}: {e}")
            raise
    
    async def _create_resource(self, change: ChangeItem):
        """创建资源"""
        self.logger.debug(f"创建资源: {change.path}")
        # 实现资源创建逻辑
        pass
    
    async def _update_resource(self, change: ChangeItem):
        """更新资源"""
        self.logger.debug(f"更新资源: {change.path}")
        # 实现资源更新逻辑
        pass
    
    async def _delete_resource(self, change: ChangeItem):
        """删除资源"""
        self.logger.debug(f"删除资源: {change.path}")
        # 实现资源删除逻辑
        pass
    
    async def _force_update_resource(self, change: ChangeItem):
        """强制更新资源"""
        self.logger.debug(f"强制更新资源: {change.path}")
        # 实现强制更新逻辑
        pass
    
    async def _conflict_worker(self):
        """冲突工作器"""
        while True:
            try:
                conflict = await self.conflict_queue.get()
                await self._process_conflict(conflict)
                self.conflict_queue.task_done()
                
            except Exception as e:
                self.logger.error(f"冲突工作器错误: {e}")
                await asyncio.sleep(5)
    
    async def _process_conflict(self, conflict: SyncConflict):
        """处理冲突"""
        self.logger.warning(f"处理冲突: {conflict.resource_path}")
        
        # 记录冲突信息
        await self.cache_manager.set(
            f"conflict:{conflict.resource_path}", 
            asdict(conflict)
        )
        
        self.stats['conflicts_resolved'] += 1
    
    async def _cleanup_worker(self):
        """清理工作器"""
        while True:
            try:
                await asyncio.sleep(3600)  # 每小时执行一次清理
                await self._cleanup_old_records()
                
            except Exception as e:
                self.logger.error(f"清理工作器错误: {e}")
                await asyncio.sleep(300)
    
    async def _cleanup_old_records(self):
        """清理旧的同步记录"""
        cutoff_date = datetime.now() - timedelta(days=30)
        
        # 清理过期的同步令牌
        async for key in self.cache_manager.iter_keys("sync_token:*"):
            record = await self.cache_manager.get(key)
            if record and record.get('created_at', datetime.min) < cutoff_date:
                await self.cache_manager.delete(key)
        
        self.logger.info("完成旧记录清理")
    
    async def setup_ios_caldav_compatibility(self):
        """设置iOS CalDAV兼容性"""
        self.logger.info("设置iOS CalDAV兼容性...")
        
        # 配置日历集合
        calendar_config = {
            'calendar-auto-schedule': 'YES',
            'schedule-inbox-URL': f"{self.config.get('base_url')}/calendars/inbox/",
            'schedule-outbox-URL': f"{self.config.get('base_url')}/calendars/outbox/",
            'calendar-user-address-set': 'YES',
            'timezone': 'UTC',
            'supported-calendar-component-set': 'VEVENT,VTODO'
        }
        
        # 设置支持的日历组件
        for calendar in self.ios_compatibility['supported_calendars']:
            await self.cache_manager.set(
                f"calendar_config:{calendar}", 
                calendar_config
            )
        
        # 配置Principal URL
        if self.ios_compatibility['principal_url']:
            await self.cache_manager.set(
                "principal_url", 
                self.ios_compatibility['principal_url']
            )
        
        # 配置日历主集合
        if self.ios_compatibility['calendar_home_set']:
            await self.cache_manager.set(
                "calendar_home_set", 
                self.ios_compatibility['calendar_home_set']
            )
        
        self.logger.info("iOS CalDAV兼容性配置完成")
    
    async def get_sync_status(self) -> Dict[str, Any]:
        """获取同步状态"""
        return {
            'stats': self.stats,
            'queue_size': self.sync_queue.qsize(),
            'conflict_queue_size': self.conflict_queue.qsize(),
            'ios_compatibility': self.ios_compatibility,
            'last_sync': self.stats['last_sync_time'].isoformat() if self.stats['last_sync_time'] else None
        }
    
    async def health_check(self) -> bool:
        """健康检查"""
        try:
            # 检查缓存管理器
            cache_healthy = await self.cache_manager.health_check()
            
            # 检查队列状态
            queue_healthy = (self.sync_queue.qsize() < 1000 and 
                           self.conflict_queue.qsize() < 100)
            
            return cache_healthy and queue_healthy
            
        except Exception as e:
            self.logger.error(f"同步引擎健康检查失败: {e}")
            return False
    
    async def shutdown(self):
        """关闭同步引擎"""
        self.logger.info("关闭同步引擎...")
        
        # 等待队列处理完成
        await self.sync_queue.join()
        await self.conflict_queue.join()
        
        # 关闭缓存管理器
        await self.cache_manager.shutdown()
        
        self.logger.info("同步引擎已关闭")


class RealTimeSyncManager:
    """实时同步管理器"""
    
    def __init__(self, sync_engine: SyncEngine):
        self.sync_engine = sync_engine
        self.logger = get_logger(__name__)
        self.watchers = {}
    
    async def start_watch(self, resource_path: str):
        """开始监控资源变更"""
        # 这里应该实现文件系统监控或API监控
        pass
    
    async def stop_watch(self, resource_path: str):
        """停止监控"""
        if resource_path in self.watchers:
            await self.watchers[resource_path].cancel()
            del self.watchers[resource_path]
    
    async def handle_resource_change(self, resource_path: str):
        """处理资源变更"""
        # 创建变更项并加入同步队列
        change = ChangeItem(
            path=resource_path,
            operation='update',
            etag=None,
            last_modified=datetime.now(),
            size=None,
            content_hash=None,
            metadata={'source': 'realtime'}
        )
        
        await self.sync_engine.sync_queue.put(change)