"""
会议邀请处理和同步系统集成主模块
整合邀请处理、同步跟踪、冲突检测、增量同步等功能
"""

import asyncio
import logging
import json
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any, Callable, Union
from dataclasses import asdict

# 导入本地模块
from invitation_handler import (
    InvitationHandler, MeetingEvent, Attendee, InviteStatus,
    ConflictDetector, IncrementalSync, EventListener, SyncDirection
)
from sync_tracker import (
    SyncTracker, SyncStatus, SyncRecord, DatabaseManager
)

# 配置日志
logger = logging.getLogger(__name__)


class OutlookCalendarSync:
    """Outlook日历同步主控制器"""
    
    def __init__(self, config: Dict[str, Any]):
        """
        初始化同步系统
        
        Args:
            config: 配置字典，包含数据库路径、API密钥等信息
        """
        self.config = config
        self.db_path = config.get('database_path', 'outlook_sync.db')
        self.api_key = config.get('api_key', '')
        self.client_id = config.get('client_id', '')
        self.client_secret = config.get('client_secret', '')
        
        # 初始化核心组件
        self.sync_tracker = SyncTracker(self.db_path)
        self.invitation_handler = InvitationHandler(self.sync_tracker)
        self.conflict_detector = ConflictDetector()
        self.incremental_sync = IncrementalSync(self.sync_tracker)
        
        # 事件监听器
        self.event_listener = EventListener()
        
        # 同步配置
        self.sync_config = {
            'auto_accept_invitations': config.get('auto_accept_invitations', False),
            'default_response': config.get('default_response', 'tentative'),
            'conflict_resolution': config.get('conflict_resolution', 'last_modified_wins'),
            'sync_interval': config.get('sync_interval', 300),  # 5分钟
            'max_retries': config.get('max_retries', 3)
        }
        
        # 启动后台任务
        self._start_background_tasks()
        
        logger.info("Outlook日历同步系统初始化完成")
    
    def _start_background_tasks(self):
        """启动后台任务"""
        # 定期同步任务
        asyncio.create_task(self._periodic_sync_task())
        
        # 自动重试失败同步任务
        asyncio.create_task(self._retry_failed_syncs_task())
        
        # 数据一致性检查任务
        asyncio.create_task(self._consistency_check_task())
    
    async def _periodic_sync_task(self):
        """定期同步任务"""
        while True:
            try:
                await self.perform_bidirectional_sync()
                await asyncio.sleep(self.sync_config['sync_interval'])
            except Exception as e:
                logger.error(f"定期同步任务出错: {e}")
                await asyncio.sleep(60)  # 出错时等待1分钟
    
    async def _retry_failed_syncs_task(self):
        """重试失败同步任务"""
        while True:
            try:
                retry_count = await self.sync_tracker.retry_failed_syncs()
                if retry_count > 0:
                    logger.info(f"重试了 {retry_count} 个失败的同步")
                await asyncio.sleep(300)  # 5分钟检查一次
            except Exception as e:
                logger.error(f"重试任务出错: {e}")
                await asyncio.sleep(60)
    
    async def _consistency_check_task(self):
        """数据一致性检查任务"""
        while True:
            try:
                await self._check_all_events_consistency()
                await asyncio.sleep(3600)  # 每小时检查一次
            except Exception as e:
                logger.error(f"一致性检查任务出错: {e}")
                await asyncio.sleep(300)
    
    async def perform_bidirectional_sync(self) -> Dict[str, Any]:
        """执行双向同步"""
        try:
            logger.info("开始执行双向同步")
            
            sync_result = {
                'start_time': datetime.now().isoformat(),
                'outbound_sync': None,
                'inbound_sync': None,
                'conflicts_detected': 0,
                'conflicts_resolved': 0,
                'errors': []
            }
            
            # 外向同步（本地 -> 远程）
            try:
                sync_result['outbound_sync'] = await self._perform_outbound_sync()
            except Exception as e:
                error_msg = f"外向同步失败: {str(e)}"
                sync_result['errors'].append(error_msg)
                logger.error(error_msg)
            
            # 内向同步（远程 -> 本地）
            try:
                sync_result['inbound_sync'] = await self._perform_inbound_sync()
            except Exception as e:
                error_msg = f"内向同步失败: {str(e)}"
                sync_result['errors'].append(error_msg)
                logger.error(error_msg)
            
            # 冲突检测和解决
            conflicts_info = await self._detect_and_resolve_conflicts()
            sync_result['conflicts_detected'] = conflicts_info['detected']
            sync_result['conflicts_resolved'] = conflicts_info['resolved']
            
            sync_result['end_time'] = datetime.now().isoformat()
            sync_result['duration_seconds'] = (
                datetime.fromisoformat(sync_result['end_time']) - 
                datetime.fromisoformat(sync_result['start_time'])
            ).total_seconds()
            
            logger.info(f"双向同步完成: {sync_result['duration_seconds']:.2f}秒")
            return sync_result
            
        except Exception as e:
            logger.error(f"双向同步失败: {e}")
            return {'status': 'error', 'message': str(e)}
    
    async def _perform_outbound_sync(self) -> Dict[str, Any]:
        """执行外向同步（本地事件推送到远程）"""
        # 这里应该实现从本地日历获取事件并推送到Outlook的逻辑
        # 简化处理，返回模拟结果
        return {
            'events_processed': 0,
            'events_synced': 0,
            'errors': []
        }
    
    async def _perform_inbound_sync(self) -> Dict[str, Any]:
        """执行内向同步（从远程拉取到本地）"""
        # 使用增量同步
        return await self.incremental_sync.perform_incremental_sync("outlook")
    
    async def _detect_and_resolve_conflicts(self) -> Dict[str, Any]:
        """检测和解决冲突"""
        conflicts_info = {
            'detected': 0,
            'resolved': 0,
            'errors': []
        }
        
        try:
            # 获取需要检查的事件列表
            # 这里简化处理，假设我们已经知道需要检查的事件
            event_ids = await self._get_sync_candidate_events()
            
            for event_id in event_ids:
                try:
                    # 获取本地和远程版本
                    local_event_data = self.sync_tracker.get_event(event_id)
                    if not local_event_data:
                        continue
                    
                    # 这里应该从远程获取事件数据
                    # 简化处理，假设远程数据与本地相同
                    remote_event_data = local_event_data.copy()
                    
                    # 转换为MeetingEvent对象
                    local_event = MeetingEvent.from_dict(local_event_data)
                    remote_event = MeetingEvent.from_dict(remote_event_data)
                    
                    # 检测冲突
                    conflicts = self.conflict_detector.detect_conflicts(local_event, remote_event)
                    
                    if conflicts:
                        conflicts_info['detected'] += 1
                        logger.info(f"检测到冲突: {event_id} - {conflicts}")
                        
                        # 解决冲突
                        resolved_event = self.conflict_detector.resolve_conflict(
                            local_event, remote_event, 
                            self._get_conflict_resolution_strategy()
                        )
                        
                        # 更新事件
                        await self.sync_tracker.upsert_event(resolved_event.to_dict())
                        conflicts_info['resolved'] += 1
                        
                        logger.info(f"冲突已解决: {event_id}")
                
                except Exception as e:
                    error_msg = f"处理冲突失败: {event_id} - {str(e)}"
                    conflicts_info['errors'].append(error_msg)
                    logger.error(error_msg)
            
        except Exception as e:
            logger.error(f"冲突检测过程失败: {e}")
            conflicts_info['errors'].append(str(e))
        
        return conflicts_info
    
    def _get_conflict_resolution_strategy(self):
        """获取冲突解决策略"""
        strategy_map = {
            'manual': 'manual',
            'source_preference': 'source_preference',
            'last_modified_wins': 'last_modified_wins',
            'merge_values': 'merge_values'
        }
        
        strategy_name = self.sync_config.get('conflict_resolution', 'last_modified_wins')
        return strategy_map.get(strategy_name, 'last_modified_wins')
    
    async def _get_sync_candidate_events(self) -> List[str]:
        """获取需要同步的事件ID列表"""
        # 这里应该实现具体的逻辑
        # 简化处理，返回空列表
        return []
    
    async def _check_all_events_consistency(self):
        """检查所有事件的一致性"""
        try:
            # 获取所有事件ID
            event_ids = await self._get_all_event_ids()
            
            inconsistent_events = []
            for event_id in event_ids:
                consistency_result = self.sync_tracker.check_consistency(event_id)
                if not consistency_result.get('is_consistent', True):
                    inconsistent_events.append({
                        'event_id': event_id,
                        'issues': consistency_result
                    })
            
            if inconsistent_events:
                logger.warning(f"发现 {len(inconsistent_events)} 个不一致的事件")
                await self._handle_inconsistent_events(inconsistent_events)
            
        except Exception as e:
            logger.error(f"一致性检查失败: {e}")
    
    async def _get_all_event_ids(self) -> List[str]:
        """获取所有事件ID"""
        # 这里应该查询数据库获取所有事件ID
        # 简化处理，返回空列表
        return []
    
    async def _handle_inconsistent_events(self, inconsistent_events: List[Dict[str, Any]]):
        """处理不一致的事件"""
        for event_info in inconsistent_events:
            event_id = event_info['event_id']
            issues = event_info['issues']
            
            logger.info(f"处理不一致事件: {event_id}")
            
            try:
                # 尝试修复版本连续性问题
                await self._fix_version_continuity(event_id)
                
                # 重新检查
                recheck_result = self.sync_tracker.check_consistency(event_id)
                if not recheck_result.get('is_consistent', True):
                    logger.warning(f"事件 {event_id} 一致性问题无法自动修复")
                    
            except Exception as e:
                logger.error(f"修复事件一致性失败: {event_id} - {e}")
    
    async def _fix_version_continuity(self, event_id: str):
        """修复版本连续性问题"""
        try:
            versions = self.sync_tracker.get_version_history(event_id)
            if not versions:
                return
            
            # 检查版本号连续性
            version_numbers = [v.version for v in versions]
            expected_versions = set(range(1, max(version_numbers) + 1))
            actual_versions = set(version_numbers)
            missing_versions = expected_versions - actual_versions
            
            if missing_versions:
                # 创建缺失的版本记录
                for missing_version in sorted(missing_versions):
                    # 这里需要根据实际的变更日志重建版本
                    # 简化处理，使用当前状态作为缺失版本
                    current_state = self.sync_tracker.get_event(event_id)
                    if current_state:
                        from sync_tracker import EventVersion
                        import hashlib
                        
                        version = EventVersion(
                            event_id=event_id,
                            version=missing_version,
                            timestamp=datetime.now(),
                            source='recovery',
                            changes=current_state,
                            checksum=hashlib.md5(json.dumps(current_state, sort_keys=True).encode()).hexdigest()
                        )
                        
                        self.sync_tracker.db_manager.insert_event_version(version)
                        
                        logger.info(f"修复版本缺失: {event_id} v{missing_version}")
                        
        except Exception as e:
            logger.error(f"修复版本连续性失败: {e}")
    
    # 公共接口方法
    
    async def send_meeting_invitation(self, event: MeetingEvent, recipients: List[str]) -> Dict[str, Any]:
        """发送会议邀请"""
        try:
            # 验证邀请数据
            invitation_data = event.to_dict()
            errors = self.invitation_handler.validate_invitation(invitation_data)
            
            if errors:
                return {'status': 'validation_error', 'errors': errors}
            
            # 发送邀请
            result = await self.invitation_handler.send_invitation(event, recipients)
            
            # 记录同步操作
            await self.sync_tracker.start_sync(
                event_id=event.id,
                sync_type='invitation_sent',
                source='local',
                current_state=event.to_dict()
            )
            
            await self.sync_tracker.complete_sync(
                f"{event.id}_invitation_sent",
                SyncStatus.SUCCESS if result.get('status') == 'sent' else SyncStatus.FAILED
            )
            
            return result
            
        except Exception as e:
            logger.error(f"发送会议邀请失败: {e}")
            return {'status': 'error', 'message': str(e)}
    
    async def respond_to_invitation(self, event_id: str, attendee_email: str, response: str) -> bool:
        """回复会议邀请"""
        try:
            response_status = InviteStatus(response)
            
            result = await self.invitation_handler.process_invitation_response(
                event_id, attendee_email, response_status
            )
            
            if result:
                # 如果设置为自动回复
                if self.sync_config['auto_accept_invitations']:
                    await self.invitation_handler.auto_respond_to_invitation(
                        event_id, self.sync_config['default_response']
                    )
            
            return result
            
        except Exception as e:
            logger.error(f"回复会议邀请失败: {e}")
            return False
    
    async def sync_specific_event(self, event_id: str) -> Dict[str, Any]:
        """同步特定事件"""
        try:
            # 启动同步
            sync_id = await self.sync_tracker.start_sync(
                event_id=event_id,
                sync_type='manual_sync',
                source='manual'
            )
            
            # 获取事件数据
            event_data = self.sync_tracker.get_event(event_id)
            if not event_data:
                await self.sync_tracker.complete_sync(sync_id, SyncStatus.FAILED, "事件不存在")
                return {'status': 'error', 'message': '事件不存在'}
            
            # 执行同步
            # 这里应该实现具体的同步逻辑
            # 简化处理，模拟同步过程
            await asyncio.sleep(1)  # 模拟网络延迟
            
            # 完成同步
            await self.sync_tracker.complete_sync(sync_id, SyncStatus.SUCCESS)
            
            return {
                'status': 'success',
                'sync_id': sync_id,
                'event_id': event_id,
                'sync_time': datetime.now().isoformat()
            }
            
        except Exception as e:
            logger.error(f"同步事件失败: {e}")
            return {'status': 'error', 'message': str(e)}
    
    def get_sync_status(self) -> Dict[str, Any]:
        """获取同步状态"""
        try:
            stats = self.sync_tracker.get_sync_statistics()
            
            return {
                'is_active': True,
                'last_sync': datetime.now().isoformat(),
                'statistics': stats,
                'configuration': self.sync_config
            }
            
        except Exception as e:
            logger.error(f"获取同步状态失败: {e}")
            return {'status': 'error', 'message': str(e)}
    
    def get_event_sync_history(self, event_id: str) -> List[Dict[str, Any]]:
        """获取事件同步历史"""
        try:
            sync_records = self.sync_tracker.get_sync_history(event_id)
            return [record.to_dict() for record in sync_records]
        except Exception as e:
            logger.error(f"获取同步历史失败: {e}")
            return []
    
    def export_sync_data(self, file_path: str) -> bool:
        """导出所有同步数据"""
        try:
            # 获取所有事件ID
            event_ids = asyncio.run(self._get_all_event_ids())
            
            export_data = {
                'export_time': datetime.now().isoformat(),
                'version': '1.0',
                'events': {}
            }
            
            for event_id in event_ids:
                # 导出每个事件的数据
                success = asyncio.run(
                    self.sync_tracker.export_sync_data(event_id, f"{file_path}_{event_id}.json")
                )
                
                if success:
                    # 读取导出的数据并合并
                    with open(f"{file_path}_{event_id}.json", 'r', encoding='utf-8') as f:
                        event_data = json.load(f)
                        export_data['events'][event_id] = event_data
            
            # 写入合并的导出文件
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(export_data, f, ensure_ascii=False, indent=2)
            
            logger.info(f"导出同步数据成功: {file_path}")
            return True
            
        except Exception as e:
            logger.error(f"导出同步数据失败: {e}")
            return False
    
    def import_sync_data(self, file_path: str) -> Dict[str, Any]:
        """导入同步数据"""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                import_data = json.load(f)
            
            results = {
                'events_imported': 0,
                'events_failed': 0,
                'errors': []
            }
            
            for event_id, event_data in import_data.get('events', {}).items():
                try:
                    success = asyncio.run(
                        self.sync_tracker.import_sync_data(f"{file_path}_{event_id}.json")
                    )
                    
                    if success:
                        results['events_imported'] += 1
                    else:
                        results['events_failed'] += 1
                        results['errors'].append(f"导入事件失败: {event_id}")
                        
                except Exception as e:
                    results['events_failed'] += 1
                    results['errors'].append(f"导入事件错误: {event_id} - {str(e)}")
            
            logger.info(f"导入同步数据完成: {results['events_imported']} 成功, {results['events_failed']} 失败")
            return results
            
        except Exception as e:
            logger.error(f"导入同步数据失败: {e}")
            return {'status': 'error', 'message': str(e)}
    
    async def stop_sync(self):
        """停止同步系统"""
        try:
            logger.info("正在停止同步系统...")
            
            # 这里可以添加清理资源的逻辑
            # 例如取消后台任务、关闭数据库连接等
            
            logger.info("同步系统已停止")
            
        except Exception as e:
            logger.error(f"停止同步系统失败: {e}")


# 配置管理器
class SyncConfiguration:
    """同步配置管理器"""
    
    @staticmethod
    def load_config(config_file: str) -> Dict[str, Any]:
        """从文件加载配置"""
        try:
            with open(config_file, 'r', encoding='utf-8') as f:
                config = json.load(f)
            return config
        except Exception as e:
            logger.error(f"加载配置文件失败: {e}")
            return {}
    
    @staticmethod
    def save_config(config: Dict[str, Any], config_file: str) -> bool:
        """保存配置到文件"""
        try:
            with open(config_file, 'w', encoding='utf-8') as f:
                json.dump(config, f, ensure_ascii=False, indent=2)
            return True
        except Exception as e:
            logger.error(f"保存配置文件失败: {e}")
            return False
    
    @staticmethod
    def get_default_config() -> Dict[str, Any]:
        """获取默认配置"""
        return {
            'database_path': 'outlook_sync.db',
            'auto_accept_invitations': False,
            'default_response': 'tentative',
            'conflict_resolution': 'last_modified_wins',
            'sync_interval': 300,  # 5分钟
            'max_retries': 3,
            'api_key': '',
            'client_id': '',
            'client_secret': '',
            'webhook_url': '',
            'notification_settings': {
                'email_notifications': True,
                'push_notifications': True,
                'webhook_notifications': True
            }
        }


# 使用示例
if __name__ == "__main__":
    async def main():
        # 创建配置
        config = SyncConfiguration.get_default_config()
        config['database_path'] = 'test_outlook_sync.db'
        
        # 初始化同步系统
        sync_system = OutlookCalendarSync(config)
        
        # 添加事件监听器
        async def on_sync_completed(data):
            print(f"同步完成: {data}")
        
        sync_system.event_listener.add_listener('sync_completed', on_sync_completed)
        
        # 测试发送会议邀请
        event = MeetingEvent(
            id="test_invitation_001",
            subject="测试会议邀请",
            description="这是一个测试会议邀请",
            location="测试会议室",
            start_time=datetime.now() + timedelta(hours=1),
            end_time=datetime.now() + timedelta(hours=2),
            organizer="organizer@example.com",
            attendees=[
                Attendee(email="attendee1@example.com"),
                Attendee(email="attendee2@example.com")
            ]
        )
        
        invitation_result = await sync_system.send_meeting_invitation(
            event, ["attendee1@example.com", "attendee2@example.com"]
        )
        print(f"邀请发送结果: {invitation_result}")
        
        # 执行双向同步
        sync_result = await sync_system.perform_bidirectional_sync()
        print(f"同步结果: {sync_result}")
        
        # 获取同步状态
        status = sync_system.get_sync_status()
        print(f"同步状态: {status}")
        
        # 测试回复邀请
        response_result = await sync_system.respond_to_invitation(
            "test_invitation_001", 
            "attendee1@example.com", 
            "accepted"
        )
        print(f"回复邀请结果: {response_result}")
        
        # 获取事件同步历史
        history = sync_system.get_event_sync_history("test_invitation_001")
        print(f"同步历史: {history}")
        
        # 停止同步系统
        await sync_system.stop_sync()
    
    # 运行示例
    asyncio.run(main())