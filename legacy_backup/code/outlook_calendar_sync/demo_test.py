"""
会议邀请处理和同步系统综合测试
演示完整的会议邀请处理、双向同步、冲突检测和解决功能
"""

import asyncio
import json
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Any

# 导入系统模块
from invitation_handler import InvitationHandler, MeetingEvent, Attendee, InviteStatus
from sync_tracker import SyncTracker, SyncStatus
from conflict_resolution import IntelligentConflictResolver, ConflictType, MergeStrategy
from outlook_calendar_sync import OutlookCalendarSync, SyncConfiguration

# 配置日志
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


class SystemDemo:
    """系统演示类"""
    
    def __init__(self):
        self.config = self._create_demo_config()
        self.sync_system = None
        self.test_events = []
    
    def _create_demo_config(self) -> Dict[str, Any]:
        """创建演示配置"""
        return {
            'database_path': 'demo_sync.db',
            'auto_accept_invitations': False,
            'default_response': 'tentative',
            'conflict_resolution': 'last_modified_wins',
            'sync_interval': 60,  # 1分钟
            'max_retries': 3,
            'api_key': 'demo_api_key',
            'client_id': 'demo_client_id',
            'client_secret': 'demo_client_secret',
            'webhook_url': 'https://demo.example.com/webhook',
            'notification_settings': {
                'email_notifications': True,
                'push_notifications': True,
                'webhook_notifications': False
            }
        }
    
    async def initialize_system(self):
        """初始化系统"""
        logger.info("初始化会议邀请处理和同步系统...")
        
        self.sync_system = OutlookCalendarSync(self.config)
        
        # 添加演示事件监听器
        await self._setup_event_listeners()
        
        logger.info("系统初始化完成")
    
    async def _setup_event_listeners(self):
        """设置事件监听器"""
        
        async def on_invitation_sent(data):
            logger.info(f"📧 邀请已发送: {data['event_id']} -> {len(data['recipients'])} 个接收者")
        
        async def on_invitation_response(data):
            logger.info(f"📩 邀请回复: {data['event_id']} - {data['attendee_email']} - {data['response']}")
        
        async def on_sync_completed(data):
            logger.info(f"🔄 同步完成: {data['event_id']} - {data['status']}")
        
        async def on_conflict_detected(data):
            logger.warning(f"⚠️  检测到冲突: {data['event_id']} - {data['conflicts']}")
        
        # 注册监听器
        self.sync_system.invitation_handler.listener.add_listener('invitation_sent', on_invitation_sent)
        self.sync_system.invitation_handler.listener.add_listener('invitation_response', on_invitation_response)
        self.sync_system.event_listener.add_listener('sync_completed', on_sync_completed)
        self.sync_system.event_listener.add_listener('conflict_detected', on_conflict_detected)
    
    def create_test_events(self):
        """创建测试事件"""
        logger.info("创建测试事件...")
        
        # 事件1：即将举行的会议
        event1 = MeetingEvent(
            id="demo_event_001",
            subject="项目评审会议",
            description="讨论Q4项目进展和下一步计划安排",
            location="会议室A - 12楼",
            start_time=datetime.now() + timedelta(hours=2),
            end_time=datetime.now() + timedelta(hours=3),
            organizer="manager@company.com",
            attendees=[
                Attendee(email="developer1@company.com", name="张三"),
                Attendee(email="developer2@company.com", name="李四"),
                Attendee(email="designer@company.com", name="王五", optional=True)
            ],
            status="confirmed",
            last_modified=datetime.now() - timedelta(minutes=15)
        )
        
        # 事件2：重复会议
        event2 = MeetingEvent(
            id="demo_event_002",
            subject="每周技术分享",
            description="团队内部技术分享会",
            location="在线会议",
            start_time=datetime.now() + timedelta(days=1, hours=14),
            end_time=datetime.now() + timedelta(days=1, hours=15),
            organizer="tech_lead@company.com",
            attendees=[
                Attendee(email="dev1@company.com"),
                Attendee(email="dev2@company.com"),
                Attendee(email="dev3@company.com")
            ],
            status="confirmed",
            is_recurring=True,
            recurrence_pattern={"type": "weekly", "interval": 1, "days": ["Friday"]},
            last_modified=datetime.now() - timedelta(hours=1)
        )
        
        # 事件3：临时会议
        event3 = MeetingEvent(
            id="demo_event_003",
            subject="紧急Bug修复讨论",
            description="需要立即讨论的生产环境Bug",
            location="会议室B",
            start_time=datetime.now() + timedelta(minutes=30),
            end_time=datetime.now() + timedelta(hours=1),
            organizer="dev_lead@company.com",
            attendees=[
                Attendee(email="senior_dev@company.com"),
                Attendee(email="qa_engineer@company.com")
            ],
            status="tentative",
            last_modified=datetime.now()
        )
        
        self.test_events = [event1, event2, event3]
        logger.info(f"创建了 {len(self.test_events)} 个测试事件")
    
    async def demonstrate_invitation_handling(self):
        """演示邀请处理功能"""
        logger.info("\n" + "="*60)
        logger.info("📧 演示会议邀请处理功能")
        logger.info("="*60)
        
        for i, event in enumerate(self.test_events, 1):
            logger.info(f"\n处理事件 {i}: {event.subject}")
            
            # 准备接收者列表
            recipients = [attendee.email for attendee in event.attendees]
            
            # 发送邀请
            invitation_result = await self.sync_system.send_meeting_invitation(event, recipients)
            logger.info(f"邀请发送结果: {invitation_result.get('status', 'unknown')}")
            
            # 模拟接收者回复
            for j, attendee in enumerate(event.attendees):
                if j == 0:  # 第一个接收者接受
                    response = "accepted"
                elif j == 1:  # 第二个接收者暂时接受
                    response = "tentative"
                else:  # 其他接收者暂不回复
                    response = "no_response"
                
                logger.info(f"  处理 {attendee.email} 的回复: {response}")
                success = await self.sync_system.respond_to_invitation(
                    event.id, attendee.email, response
                )
                logger.info(f"  回复处理结果: {'成功' if success else '失败'}")
            
            # 短暂延迟以便观察
            await asyncio.sleep(0.5)
    
    async def demonstrate_conflict_detection(self):
        """演示冲突检测功能"""
        logger.info("\n" + "="*60)
        logger.info("⚠️  演示冲突检测和解决功能")
        logger.info("="*60)
        
        # 创建冲突场景
        local_event = MeetingEvent(
            id="conflict_demo",
            subject="产品规划会议",
            description="讨论新产品功能规划",
            location="总部会议室",
            start_time=datetime.now() + timedelta(hours=3),
            end_time=datetime.now() + timedelta(hours=4),
            organizer="product_manager@company.com",
            attendees=[
                Attendee(email="dev_lead@company.com"),
                Attendee(email="design_lead@company.com")
            ],
            status="confirmed",
            last_modified=datetime.now() - timedelta(minutes=30)
        )
        
        remote_event = MeetingEvent(
            id="conflict_demo",
            subject="产品规划与设计评审会议",
            description="讨论新产品功能规划和设计方案评审",
            location="总部会议室 - 大会议室",
            start_time=datetime.now() + timedelta(hours=2, minutes=30),
            end_time=datetime.now() + timedelta(hours=4),
            organizer="product_manager@company.com",
            attendees=[
                Attendee(email="dev_lead@company.com"),
                Attendee(email="design_lead@company.com"),
                Attendee(email="marketing_lead@company.com")
            ],
            status="tentative",
            last_modified=datetime.now()
        )
        
        # 使用冲突解决器
        resolver = IntelligentConflictResolver()
        resolver.set_user_preference(ConflictType.CONTENT_CONFLICT, MergeStrategy.KEEP_NEWEST)
        
        # 检测冲突
        logger.info("检测冲突...")
        conflicts = resolver.detector.detect_conflicts(local_event, remote_event)
        
        for conflict in conflicts:
            logger.info(f"  发现冲突: {conflict.conflict_type.value}")
            logger.info(f"    描述: {conflict.description}")
            logger.info(f"    严重程度: {conflict.severity.value}")
            logger.info(f"    建议解决策略: {conflict.suggested_resolution.value}")
        
        # 解决冲突
        logger.info("\n解决冲突...")
        resolved_event, resolutions = await resolver.resolve_conflicts(local_event, remote_event)
        
        logger.info(f"解决后的事件:")
        logger.info(f"  主题: {resolved_event.subject}")
        logger.info(f"  描述: {resolved_event.description}")
        logger.info(f"  地点: {resolved_event.location}")
        logger.info(f"  参与者数量: {len(resolved_event.attendees)}")
        logger.info(f"  状态: {resolved_event.status}")
        
        # 显示解决统计
        stats = resolver.get_resolution_statistics()
        logger.info(f"解决统计: {json.dumps(stats, indent=2, ensure_ascii=False)}")
    
    async def demonstrate_sync_tracking(self):
        """演示同步跟踪功能"""
        logger.info("\n" + "="*60)
        logger.info("🔄 演示同步跟踪功能")
        logger.info("="*60)
        
        # 添加测试事件到同步跟踪器
        for event in self.test_events:
            event_dict = event.to_dict()
            success = await self.sync_system.sync_tracker.upsert_event(event_dict)
            logger.info(f"事件 {event.id} 同步跟踪: {'成功' if success else '失败'}")
        
        # 获取同步状态
        sync_status = self.sync_system.get_sync_status()
        logger.info(f"同步状态: {json.dumps(sync_status, indent=2, ensure_ascii=False)}")
        
        # 获取事件同步历史
        for event in self.test_events[:1]:  # 只查看第一个事件的历史
            history = self.sync_system.get_event_sync_history(event.id)
            logger.info(f"事件 {event.id} 的同步历史:")
            for record in history:
                logger.info(f"  {record['timestamp']} - {record['sync_type']} - {record['status']}")
    
    async def demonstrate_incremental_sync(self):
        """演示增量同步功能"""
        logger.info("\n" + "="*60)
        logger.info("🔄 演示增量同步功能")
        logger.info("="*60)
        
        # 执行增量同步
        incremental_sync_result = await self.sync_system.incremental_sync.perform_incremental_sync("demo_source")
        logger.info(f"增量同步结果: {json.dumps(incremental_sync_result, indent=2, ensure_ascii=False)}")
        
        # 生成增量令牌
        delta_token = self.sync_system.incremental_sync.generate_delta_token("demo_source")
        logger.info(f"生成的增量令牌: {delta_token}")
        
        # 使用增量令牌同步
        token_sync_result = await self.sync_system.incremental_sync.sync_with_delta_token("demo_source", delta_token)
        logger.info(f"令牌同步结果: {json.dumps(token_sync_result, indent=2, ensure_ascii=False)}")
    
    async def demonstrate_data_consistency(self):
        """演示数据一致性保证"""
        logger.info("\n" + "="*60)
        logger.info("🛡️  演示数据一致性保证")
        logger.info("="*60)
        
        # 检查事件一致性
        for event in self.test_events:
            consistency_result = self.sync_system.sync_tracker.check_consistency(event.id)
            logger.info(f"事件 {event.id} 一致性检查:")
            logger.info(f"  是否一致: {consistency_result.get('is_consistent', 'unknown')}")
            
            if not consistency_result.get('is_consistent', True):
                logger.info(f"  问题详情: {consistency_result}")
            
            # 检查版本历史
            version_history = self.sync_system.sync_tracker.get_version_history(event.id)
            logger.info(f"  版本历史数量: {len(version_history)}")
    
    async def demonstrate_bidirectional_sync(self):
        """演示双向同步"""
        logger.info("\n" + "="*60)
        logger.info("🔄 演示双向同步")
        logger.info("="*60)
        
        # 执行双向同步
        sync_result = await self.sync_system.perform_bidirectional_sync()
        logger.info(f"双向同步结果: {json.dumps(sync_result, indent=2, ensure_ascii=False)}")
    
    async def demonstrate_export_import(self):
        """演示数据导出导入"""
        logger.info("\n" + "="*60)
        logger.info("📤📥 演示数据导出导入")
        logger.info("="*60)
        
        # 导出数据
        export_file = "demo_export.json"
        success = self.sync_system.export_sync_data(export_file)
        logger.info(f"数据导出: {'成功' if success else '失败'} -> {export_file}")
        
        if success:
            # 显示导出文件大小等信息
            try:
                with open(export_file, 'r', encoding='utf-8') as f:
                    export_data = json.load(f)
                    logger.info(f"导出文件包含 {len(export_data.get('events', {}))} 个事件")
            except Exception as e:
                logger.error(f"读取导出文件失败: {e}")
        
        # 导入数据（模拟）
        if success:
            import_result = self.sync_system.import_sync_data(export_file)
            logger.info(f"数据导入结果: {json.dumps(import_result, indent=2, ensure_ascii=False)}")
    
    async def cleanup_demo(self):
        """清理演示数据"""
        logger.info("\n" + "="*60)
        logger.info("🧹 清理演示数据")
        logger.info("="*60)
        
        # 停止同步系统
        if self.sync_system:
            await self.sync_system.stop_sync()
            logger.info("同步系统已停止")
    
    async def run_full_demo(self):
        """运行完整演示"""
        try:
            logger.info("🚀 开始会议邀请处理和同步系统演示")
            logger.info(f"演示时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            
            # 初始化系统
            await self.initialize_system()
            
            # 创建测试数据
            self.create_test_events()
            
            # 运行各个功能演示
            await self.demonstrate_invitation_handling()
            await self.demonstrate_conflict_detection()
            await self.demonstrate_sync_tracking()
            await self.demonstrate_incremental_sync()
            await self.demonstrate_data_consistency()
            await self.demonstrate_bidirectional_sync()
            await self.demonstrate_export_import()
            
            # 清理
            await self.cleanup_demo()
            
            logger.info("✅ 演示完成")
            
        except Exception as e:
            logger.error(f"演示过程中发生错误: {e}")
            raise


# 性能测试类
class PerformanceTest:
    """性能测试类"""
    
    def __init__(self):
        self.config = {
            'database_path': 'perf_test.db',
            'sync_interval': 300,
            'max_retries': 3
        }
        self.sync_system = None
    
    async def setup(self):
        """设置性能测试环境"""
        self.sync_system = OutlookCalendarSync(self.config)
        logger.info("性能测试环境设置完成")
    
    async def test_invitation_processing_speed(self, count: int = 100):
        """测试邀请处理速度"""
        logger.info(f"测试邀请处理速度 - {count} 个事件")
        
        start_time = datetime.now()
        
        tasks = []
        for i in range(count):
            event = MeetingEvent(
                id=f"perf_test_{i}",
                subject=f"性能测试会议 {i}",
                description=f"这是第 {i+1} 个测试会议",
                location=f"测试地点 {i}",
                start_time=datetime.now() + timedelta(hours=i),
                end_time=datetime.now() + timedelta(hours=i, minutes=30),
                organizer="test@example.com",
                attendees=[Attendee(f"user{i}@example.com")]
            )
            
            task = self.sync_system.send_meeting_invitation(event, [f"user{i}@example.com"])
            tasks.append(task)
        
        # 并发执行所有任务
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        end_time = datetime.now()
        duration = (end_time - start_time).total_seconds()
        
        successful = sum(1 for r in results if not isinstance(r, Exception))
        
        logger.info(f"邀请处理性能测试结果:")
        logger.info(f"  总数: {count}")
        logger.info(f"  成功: {successful}")
        logger.info(f"  失败: {count - successful}")
        logger.info(f"  总耗时: {duration:.2f} 秒")
        logger.info(f"  平均速度: {count/duration:.2f} 事件/秒")
        
        return {
            'total': count,
            'successful': successful,
            'duration': duration,
            'throughput': count/duration
        }
    
    async def test_conflict_detection_speed(self, count: int = 1000):
        """测试冲突检测速度"""
        logger.info(f"测试冲突检测速度 - {count} 对事件")
        
        resolver = IntelligentConflictResolver()
        
        start_time = datetime.now()
        
        tasks = []
        for i in range(count):
            local_event = MeetingEvent(
                id=f"conflict_test_{i}",
                subject=f"本地事件 {i}",
                start_time=datetime.now() + timedelta(hours=i),
                end_time=datetime.now() + timedelta(hours=i, minutes=30),
                organizer="local@example.com"
            )
            
            remote_event = MeetingEvent(
                id=f"conflict_test_{i}",
                subject=f"远程事件 {i}",
                start_time=datetime.now() + timedelta(hours=i, minutes=15),
                end_time=datetime.now() + timedelta(hours=i, minutes=45),
                organizer="remote@example.com",
                last_modified=datetime.now()
            )
            
            task = resolver.detector.detect_conflicts(local_event, remote_event)
            tasks.append(task)
        
        # 并发执行所有任务
        results = await asyncio.gather(*tasks)
        
        end_time = datetime.now()
        duration = (end_time - start_time).total_seconds()
        
        total_conflicts = sum(len(r) for r in results)
        
        logger.info(f"冲突检测性能测试结果:")
        logger.info(f"  总数: {count} 对事件")
        logger.info(f"  检测到冲突: {total_conflicts} 个")
        logger.info(f"  总耗时: {duration:.2f} 秒")
        logger.info(f"  平均速度: {count/duration:.2f} 对/秒")
        
        return {
            'total': count,
            'conflicts_detected': total_conflicts,
            'duration': duration,
            'throughput': count/duration
        }


# 主函数
async def main():
    """主函数"""
    print("""
    ╔══════════════════════════════════════════════════════════════════════════════╗
    ║                    会议邀请处理和同步系统演示                                    ║
    ║                                                                              ║
    ║  这个演示将展示以下功能：                                                     ║
    ║  📧 会议邀请解析和处理                                                         ║
    ║  ⚠️  冲突检测和智能解决                                                       ║
    ║  🔄 双向同步和增量同步                                                        ║
    ║  🛡️  数据一致性和版本控制                                                    ║
    ║  📊 同步状态跟踪和统计                                                        ║
    ║  📤📥 数据导出导入功能                                                        ║
    ╚══════════════════════════════════════════════════════════════════════════════╝
    """)
    
    try:
        # 运行功能演示
        demo = SystemDemo()
        await demo.run_full_demo()
        
        # 运行性能测试
        print("\n" + "="*60)
        print("🏁 运行性能测试")
        print("="*60)
        
        perf_test = PerformanceTest()
        await perf_test.setup()
        
        # 邀请处理性能测试
        invitation_perf = await perf_test.test_invitation_processing_speed(50)
        
        # 冲突检测性能测试
        conflict_perf = await perf_test.test_conflict_detection_speed(200)
        
        print("\n" + "="*60)
        print("📊 性能测试总结")
        print("="*60)
        print(f"邀请处理吞吐量: {invitation_perf['throughput']:.2f} 事件/秒")
        print(f"冲突检测吞吐量: {conflict_perf['throughput']:.2f} 对/秒")
        
    except Exception as e:
        logger.error(f"演示执行失败: {e}")
        raise


if __name__ == "__main__":
    # 运行演示
    asyncio.run(main())