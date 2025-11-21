"""
同步状态跟踪器
负责跟踪会议事件的同步状态、历史记录和一致性保证
"""

import json
import logging
import asyncio
import sqlite3
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any, Set, Tuple
from dataclasses import dataclass, asdict
from enum import Enum
import threading
from pathlib import Path

# 配置日志
logger = logging.getLogger(__name__)


class SyncStatus(Enum):
    """同步状态枚举"""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    SUCCESS = "success"
    FAILED = "failed"
    CONFLICT = "conflict"
    PARTIAL_SUCCESS = "partial_success"


class SyncSource(Enum):
    """同步源枚举"""
    LOCAL = "local"
    OUTLOOK = "outlook"
    GOOGLE = "google"
    APPLE = "apple"
    EXCHANGE = "exchange"
    MANUAL = "manual"


@dataclass
class SyncRecord:
    """同步记录数据模型"""
    event_id: str
    sync_id: str
    sync_type: str  # create, update, delete, response
    source: str
    timestamp: datetime
    status: SyncStatus
    previous_state: Optional[Dict[str, Any]] = None
    current_state: Optional[Dict[str, Any]] = None
    error_message: Optional[str] = None
    retry_count: int = 0
    max_retries: int = 3
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'event_id': self.event_id,
            'sync_id': self.sync_id,
            'sync_type': self.sync_type,
            'source': self.source,
            'timestamp': self.timestamp.isoformat(),
            'status': self.status.value,
            'previous_state': self.previous_state,
            'current_state': self.current_state,
            'error_message': self.error_message,
            'retry_count': self.retry_count,
            'max_retries': self.max_retries
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'SyncRecord':
        return cls(
            event_id=data['event_id'],
            sync_id=data['sync_id'],
            sync_type=data['sync_type'],
            source=data['source'],
            timestamp=datetime.fromisoformat(data['timestamp']),
            status=SyncStatus(data['status']),
            previous_state=data.get('previous_state'),
            current_state=data.get('current_state'),
            error_message=data.get('error_message'),
            retry_count=data.get('retry_count', 0),
            max_retries=data.get('max_retries', 3)
        )


@dataclass
class EventVersion:
    """事件版本控制数据模型"""
    event_id: str
    version: int
    timestamp: datetime
    source: str
    changes: Dict[str, Any]
    checksum: str
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'event_id': self.event_id,
            'version': self.version,
            'timestamp': self.timestamp.isoformat(),
            'source': self.source,
            'changes': self.changes,
            'checksum': self.checksum
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'EventVersion':
        return cls(
            event_id=data['event_id'],
            version=data['version'],
            timestamp=datetime.fromisoformat(data['timestamp']),
            source=data['source'],
            changes=data['changes'],
            checksum=data['checksum']
        )


class DatabaseManager:
    """数据库管理器"""
    
    def __init__(self, db_path: str = "sync_tracker.db"):
        self.db_path = db_path
        self.lock = threading.Lock()
        self._init_database()
    
    def _init_database(self):
        """初始化数据库表"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            # 同步记录表
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS sync_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL,
                    sync_id TEXT NOT NULL,
                    sync_type TEXT NOT NULL,
                    source TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    status TEXT NOT NULL,
                    previous_state TEXT,
                    current_state TEXT,
                    error_message TEXT,
                    retry_count INTEGER DEFAULT 0,
                    max_retries INTEGER DEFAULT 3
                )
            ''')
            
            # 事件版本控制表
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS event_versions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    timestamp TEXT NOT NULL,
                    source TEXT NOT NULL,
                    changes TEXT NOT NULL,
                    checksum TEXT NOT NULL,
                    UNIQUE(event_id, version)
                )
            ''')
            
            # 事件状态表
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS event_states (
                    event_id TEXT PRIMARY KEY,
                    title TEXT,
                    start_time TEXT,
                    end_time TEXT,
                    organizer TEXT,
                    status TEXT,
                    last_modified TEXT,
                    sync_timestamp TEXT,
                    source TEXT,
                    checksum TEXT
                )
            ''')
            
            # 索引
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_sync_records_event_id ON sync_records(event_id)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_sync_records_timestamp ON sync_records(timestamp)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_event_versions_event_id ON event_versions(event_id)')
            
            conn.commit()
    
    def insert_sync_record(self, record: SyncRecord) -> bool:
        """插入同步记录"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    INSERT INTO sync_records 
                    (event_id, sync_id, sync_type, source, timestamp, status, 
                     previous_state, current_state, error_message, retry_count, max_retries)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    record.event_id, record.sync_id, record.sync_type, record.source,
                    record.timestamp.isoformat(), record.status.value,
                    json.dumps(record.previous_state) if record.previous_state else None,
                    json.dumps(record.current_state) if record.current_state else None,
                    record.error_message, record.retry_count, record.max_retries
                ))
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"插入同步记录失败: {e}")
            return False
    
    def get_sync_records(self, event_id: str, limit: int = 100) -> List[SyncRecord]:
        """获取同步记录"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT * FROM sync_records 
                    WHERE event_id = ? 
                    ORDER BY timestamp DESC 
                    LIMIT ?
                ''', (event_id, limit))
                
                rows = cursor.fetchall()
                records = []
                for row in rows:
                    record = SyncRecord(
                        event_id=row[1], sync_id=row[2], sync_type=row[3], source=row[4],
                        timestamp=datetime.fromisoformat(row[5]), status=SyncStatus(row[6]),
                        previous_state=json.loads(row[7]) if row[7] else None,
                        current_state=json.loads(row[8]) if row[8] else None,
                        error_message=row[9], retry_count=row[10], max_retries=row[11]
                    )
                    records.append(record)
                
                return records
        except Exception as e:
            logger.error(f"获取同步记录失败: {e}")
            return []
    
    def insert_event_version(self, version: EventVersion) -> bool:
        """插入事件版本"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    INSERT OR REPLACE INTO event_versions 
                    (event_id, version, timestamp, source, changes, checksum)
                    VALUES (?, ?, ?, ?, ?, ?)
                ''', (
                    version.event_id, version.version, version.timestamp.isoformat(),
                    version.source, json.dumps(version.changes), version.checksum
                ))
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"插入事件版本失败: {e}")
            return False
    
    def get_event_versions(self, event_id: str) -> List[EventVersion]:
        """获取事件版本历史"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT * FROM event_versions 
                    WHERE event_id = ? 
                    ORDER BY version DESC
                ''', (event_id,))
                
                rows = cursor.fetchall()
                versions = []
                for row in rows:
                    version = EventVersion(
                        event_id=row[1], version=row[2],
                        timestamp=datetime.fromisoformat(row[3]),
                        source=row[4], changes=json.loads(row[5]), checksum=row[6]
                    )
                    versions.append(version)
                
                return versions
        except Exception as e:
            logger.error(f"获取事件版本失败: {e}")
            return []
    
    def upsert_event_state(self, event_data: Dict[str, Any]) -> bool:
        """插入或更新事件状态"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    INSERT OR REPLACE INTO event_states 
                    (event_id, title, start_time, end_time, organizer, status, 
                     last_modified, sync_timestamp, source, checksum)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    event_data['id'], event_data['subject'], event_data['start_time'],
                    event_data['end_time'], event_data['organizer'], event_data['status'],
                    event_data['last_modified'], event_data['sync_timestamp'],
                    event_data['source'], event_data.get('checksum', '')
                ))
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"更新事件状态失败: {e}")
            return False
    
    def get_event_state(self, event_id: str) -> Optional[Dict[str, Any]]:
        """获取事件状态"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT * FROM event_states WHERE event_id = ?', (event_id,))
                row = cursor.fetchone()
                
                if row:
                    return {
                        'id': row[0], 'subject': row[1], 'start_time': row[2],
                        'end_time': row[3], 'organizer': row[4], 'status': row[5],
                        'last_modified': row[6], 'sync_timestamp': row[7],
                        'source': row[8], 'checksum': row[9]
                    }
                return None
        except Exception as e:
            logger.error(f"获取事件状态失败: {e}")
            return None
    
    def delete_event_state(self, event_id: str) -> bool:
        """删除事件状态"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('DELETE FROM event_states WHERE event_id = ?', (event_id,))
                conn.commit()
                return True
        except Exception as e:
            logger.error(f"删除事件状态失败: {e}")
            return False


class ConsistencyChecker:
    """一致性检查器"""
    
    def __init__(self, db_manager: DatabaseManager):
        self.db_manager = db_manager
        self.inconsistency_threshold = timedelta(hours=1)
    
    def check_event_consistency(self, event_id: str) -> Dict[str, Any]:
        """检查事件一致性"""
        try:
            # 获取当前状态
            current_state = self.db_manager.get_event_state(event_id)
            if not current_state:
                return {'status': 'no_data', 'message': '无事件数据'}
            
            # 获取版本历史
            versions = self.db_manager.get_event_versions(event_id)
            if not versions:
                return {'status': 'no_versions', 'message': '无版本历史'}
            
            # 检查版本连续性
            version_issues = self._check_version_continuity(versions)
            
            # 检查时间一致性
            time_issues = self._check_time_consistency(current_state, versions)
            
            # 检查校验和
            checksum_issues = self._check_checksum_consistency(current_state, versions)
            
            consistency_report = {
                'event_id': event_id,
                'check_time': datetime.now().isoformat(),
                'version_issues': version_issues,
                'time_issues': time_issues,
                'checksum_issues': checksum_issues,
                'is_consistent': len(version_issues) == 0 and len(time_issues) == 0 and len(checksum_issues) == 0
            }
            
            return consistency_report
            
        except Exception as e:
            logger.error(f"检查事件一致性失败: {e}")
            return {'status': 'error', 'message': str(e)}
    
    def _check_version_continuity(self, versions: List[EventVersion]) -> List[str]:
        """检查版本连续性"""
        issues = []
        
        if not versions:
            return issues
        
        # 按版本号排序
        sorted_versions = sorted(versions, key=lambda v: v.version)
        
        # 检查版本号连续性
        for i in range(1, len(sorted_versions)):
            if sorted_versions[i].version != sorted_versions[i-1].version + 1:
                issues.append(f"版本号不连续: {sorted_versions[i-1].version} -> {sorted_versions[i].version}")
        
        # 检查是否有缺失的版本
        expected_versions = set(range(1, max(v.version for v in versions) + 1))
        actual_versions = set(v.version for v in versions)
        missing_versions = expected_versions - actual_versions
        if missing_versions:
            issues.append(f"缺失版本: {sorted(missing_versions)}")
        
        return issues
    
    def _check_time_consistency(self, current_state: Dict[str, Any], versions: List[EventVersion]) -> List[str]:
        """检查时间一致性"""
        issues = []
        
        if not versions:
            return issues
        
        current_time = datetime.fromisoformat(current_state['last_modified'])
        
        # 检查最后修改时间是否在合理范围内
        time_diff = datetime.now() - current_time
        if time_diff > self.inconsistency_threshold:
            issues.append(f"事件长时间未同步: {time_diff.total_seconds()}秒")
        
        # 检查版本时间顺序
        for version in versions:
            version_time = version.timestamp
            if version_time > current_time:
                issues.append(f"版本时间晚于当前状态: {version_time} > {current_time}")
        
        return issues
    
    def _check_checksum_consistency(self, current_state: Dict[str, Any], versions: List[EventVersion]) -> List[str]:
        """检查校验和一致性"""
        issues = []
        
        # 这里需要根据实际的数据结构计算校验和
        # 简化处理，只检查是否存在
        current_checksum = current_state.get('checksum', '')
        if not current_checksum:
            issues.append("当前状态缺少校验和")
        
        return issues


class SyncTracker:
    """同步状态跟踪器主类"""
    
    def __init__(self, db_path: str = "sync_tracker.db"):
        self.db_manager = DatabaseManager(db_path)
        self.consistency_checker = ConsistencyChecker(self.db_manager)
        self.pending_syncs: Dict[str, SyncRecord] = {}
        self.active_syncs: Dict[str, SyncRecord] = {}
        self.sync_callbacks: Dict[str, List[callable]] = {}
        
        # 清理过期记录的任务
        asyncio.create_task(self._cleanup_expired_records())
    
    def register_sync_callback(self, sync_type: str, callback: callable):
        """注册同步回调"""
        if sync_type not in self.sync_callbacks:
            self.sync_callbacks[sync_type] = []
        self.sync_callbacks[sync_type].append(callback)
    
    async def start_sync(self, event_id: str, sync_type: str, source: str, 
                        previous_state: Optional[Dict[str, Any]] = None,
                        current_state: Optional[Dict[str, Any]] = None) -> str:
        """开始同步"""
        import uuid
        sync_id = str(uuid.uuid4())
        
        record = SyncRecord(
            event_id=event_id,
            sync_id=sync_id,
            sync_type=sync_type,
            source=source,
            timestamp=datetime.now(),
            status=SyncStatus.PENDING,
            previous_state=previous_state,
            current_state=current_state
        )
        
        # 保存记录
        self.db_manager.insert_sync_record(record)
        
        # 添加到待处理同步
        self.pending_syncs[sync_id] = record
        
        logger.info(f"开始同步: {event_id} - {sync_type} - {sync_id}")
        return sync_id
    
    async def complete_sync(self, sync_id: str, status: SyncStatus, 
                          error_message: Optional[str] = None):
        """完成同步"""
        if sync_id in self.pending_syncs:
            record = self.pending_syncs[sync_id]
            record.status = status
            record.error_message = error_message
            
            # 更新数据库
            self.db_manager.insert_sync_record(record)
            
            # 从待处理列表移除
            del self.pending_syncs[sync_id]
            
            # 触发回调
            await self._trigger_sync_callbacks(record)
            
            logger.info(f"同步完成: {sync_id} - {status.value}")
    
    async def _trigger_sync_callbacks(self, record: SyncRecord):
        """触发同步回调"""
        callbacks = self.sync_callbacks.get(record.sync_type, [])
        for callback in callbacks:
            try:
                if asyncio.iscoroutinefunction(callback):
                    await callback(record)
                else:
                    callback(record)
            except Exception as e:
                logger.error(f"同步回调执行失败: {e}")
    
    async def retry_failed_syncs(self) -> int:
        """重试失败的同步"""
        retry_count = 0
        
        # 获取所有失败的同步记录
        # 这里简化处理，实际应该查询数据库
        failed_syncs = [record for record in self.pending_syncs.values() 
                       if record.status == SyncStatus.FAILED and record.retry_count < record.max_retries]
        
        for record in failed_syncs:
            # 重置状态
            record.status = SyncStatus.PENDING
            record.retry_count += 1
            
            # 重新插入记录
            self.db_manager.insert_sync_record(record)
            
            retry_count += 1
            logger.info(f"重试同步: {record.sync_id} - 第{record.retry_count}次")
        
        return retry_count
    
    async def _cleanup_expired_records(self):
        """清理过期的同步记录"""
        while True:
            try:
                # 清理7天前的同步记录
                cutoff_time = datetime.now() - timedelta(days=7)
                
                # 这里应该实现具体的清理逻辑
                # 简化处理，只记录日志
                logger.info("执行过期记录清理")
                
                # 等待24小时再清理
                await asyncio.sleep(24 * 60 * 60)
                
            except Exception as e:
                logger.error(f"清理过期记录失败: {e}")
                await asyncio.sleep(60)  # 出错时等待1分钟再重试
    
    async def upsert_event(self, event_data: Dict[str, Any]) -> bool:
        """插入或更新事件"""
        try:
            # 插入事件状态
            success = self.db_manager.upsert_event_state(event_data)
            
            if success:
                # 创建版本记录
                versions = self.db_manager.get_event_versions(event_data['id'])
                next_version = max([v.version for v in versions], default=0) + 1
                
                version = EventVersion(
                    event_id=event_data['id'],
                    version=next_version,
                    timestamp=datetime.now(),
                    source=event_data.get('source', 'unknown'),
                    changes=event_data,
                    checksum=event_data.get('checksum', '')
                )
                
                self.db_manager.insert_event_version(version)
                
                # 记录同步操作
                await self.start_sync(
                    event_id=event_data['id'],
                    sync_type='update',
                    source='system',
                    current_state=event_data
                )
                
                await self.complete_sync(
                    f"{event_data['id']}_update",
                    SyncStatus.SUCCESS
                )
                
                logger.info(f"事件更新成功: {event_data['id']}")
            
            return success
            
        except Exception as e:
            logger.error(f"插入事件失败: {e}")
            await self.complete_sync(
                f"{event_data['id']}_insert",
                SyncStatus.FAILED,
                str(e)
            )
            return False
    
    async def delete_event(self, event_id: str) -> bool:
        """删除事件"""
        try:
            # 删除事件状态
            success = self.db_manager.delete_event_state(event_id)
            
            if success:
                # 记录删除操作
                await self.start_sync(
                    event_id=event_id,
                    sync_type='delete',
                    source='system'
                )
                
                await self.complete_sync(
                    f"{event_id}_delete",
                    SyncStatus.SUCCESS
                )
                
                logger.info(f"事件删除成功: {event_id}")
            
            return success
            
        except Exception as e:
            logger.error(f"删除事件失败: {e}")
            return False
    
    def get_event(self, event_id: str) -> Optional[Dict[str, Any]]:
        """获取事件数据"""
        return self.db_manager.get_event_state(event_id)
    
    def get_sync_history(self, event_id: str, limit: int = 50) -> List[SyncRecord]:
        """获取同步历史"""
        return self.db_manager.get_sync_records(event_id, limit)
    
    def get_version_history(self, event_id: str) -> List[EventVersion]:
        """获取版本历史"""
        return self.db_manager.get_event_versions(event_id)
    
    def check_consistency(self, event_id: str) -> Dict[str, Any]:
        """检查数据一致性"""
        return self.consistency_checker.check_event_consistency(event_id)
    
    def get_sync_statistics(self) -> Dict[str, Any]:
        """获取同步统计信息"""
        try:
            # 这里应该实现复杂的统计查询
            # 简化处理，返回基本信息
            return {
                'total_events': len(self.pending_syncs),
                'active_syncs': len(self.active_syncs),
                'pending_syncs': len(self.pending_syncs),
                'check_time': datetime.now().isoformat()
            }
        except Exception as e:
            logger.error(f"获取统计信息失败: {e}")
            return {'error': str(e)}
    
    async def export_sync_data(self, event_id: str, file_path: str) -> bool:
        """导出同步数据"""
        try:
            # 获取事件状态
            event_state = self.db_manager.get_event_state(event_id)
            if not event_state:
                return False
            
            # 获取同步记录
            sync_records = self.db_manager.get_sync_records(event_id)
            
            # 获取版本历史
            versions = self.db_manager.get_event_versions(event_id)
            
            # 准备导出数据
            export_data = {
                'event_id': event_id,
                'export_time': datetime.now().isoformat(),
                'event_state': event_state,
                'sync_records': [record.to_dict() for record in sync_records],
                'version_history': [version.to_dict() for version in versions]
            }
            
            # 写入文件
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(export_data, f, ensure_ascii=False, indent=2)
            
            logger.info(f"导出同步数据成功: {event_id} -> {file_path}")
            return True
            
        except Exception as e:
            logger.error(f"导出同步数据失败: {e}")
            return False
    
    async def import_sync_data(self, file_path: str) -> bool:
        """导入同步数据"""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                import_data = json.load(f)
            
            event_id = import_data['event_id']
            
            # 恢复事件状态
            if 'event_state' in import_data:
                self.db_manager.upsert_event_state(import_data['event_state'])
            
            # 恢复同步记录
            if 'sync_records' in import_data:
                for record_data in import_data['sync_records']:
                    record = SyncRecord.from_dict(record_data)
                    self.db_manager.insert_sync_record(record)
            
            # 恢复版本历史
            if 'version_history' in import_data:
                for version_data in import_data['version_history']:
                    version = EventVersion.from_dict(version_data)
                    self.db_manager.insert_event_version(version)
            
            logger.info(f"导入同步数据成功: {file_path}")
            return True
            
        except Exception as e:
            logger.error(f"导入同步数据失败: {e}")
            return False


# 使用示例和测试代码
if __name__ == "__main__":
    async def main():
        # 创建同步跟踪器
        tracker = SyncTracker("test_sync.db")
        
        # 注册同步回调
        async def on_sync_completed(record: SyncRecord):
            print(f"同步完成: {record.sync_id} - {record.status.value}")
        
        tracker.register_sync_callback('update', on_sync_completed)
        
        # 测试事件插入
        event_data = {
            'id': 'test_event_001',
            'subject': '测试会议',
            'start_time': '2024-01-01T10:00:00',
            'end_time': '2024-01-01T11:00:00',
            'organizer': 'test@example.com',
            'status': 'confirmed',
            'last_modified': datetime.now().isoformat(),
            'sync_timestamp': datetime.now().isoformat(),
            'source': 'test'
        }
        
        success = await tracker.upsert_event(event_data)
        print(f"事件插入结果: {success}")
        
        # 检查一致性
        consistency = tracker.check_consistency('test_event_001')
        print(f"一致性检查: {consistency}")
        
        # 获取统计信息
        stats = tracker.get_sync_statistics()
        print(f"统计信息: {stats}")
        
        # 导出数据
        export_success = await tracker.export_sync_data('test_event_001', 'test_export.json')
        print(f"导出结果: {export_success}")
    
    # 运行测试
    asyncio.run(main())