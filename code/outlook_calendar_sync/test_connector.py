#!/usr/bin/env python3
"""
Outlook日历同步工具测试脚本
用于验证连接器的核心功能
"""

import unittest
import tempfile
import shutil
from datetime import datetime, timedelta
from pathlib import Path
import sys

# 添加项目根目录到Python路径
sys.path.append(str(Path(__file__).parent))

from outlook_connector import OutlookConnector, OutlookEvent


class TestOutlookConnector(unittest.TestCase):
    """Outlook连接器测试类"""
    
    def setUp(self):
        """测试设置"""
        self.test_dir = Path(tempfile.mkdtemp())
        self.connector = OutlookConnector(
            data_dir=str(self.test_dir),
            log_level="ERROR"  # 减少测试输出
        )
    
    def tearDown(self):
        """测试清理"""
        if hasattr(self, 'connector'):
            self.connector.disconnect()
        shutil.rmtree(self.test_dir, ignore_errors=True)
    
    def test_initialization(self):
        """测试连接器初始化"""
        self.assertIsNotNone(self.connector)
        self.assertIsNotNone(self.connector.data_dir)
        self.assertTrue(self.connector.data_dir.exists())
    
    def test_outlook_event_creation(self):
        """测试OutlookEvent创建"""
        now = datetime.now()
        event = OutlookEvent(
            subject="测试事件",
            start_time=now,
            end_time=now + timedelta(hours=1)
        )
        
        self.assertEqual(event.subject, "测试事件")
        self.assertEqual(event.start_time, now)
        self.assertEqual(event.end_time, now + timedelta(hours=1))
        self.assertEqual(event.attendee_emails, [])
        self.assertEqual(event.categories, [])
    
    def test_events_hash_calculation(self):
        """测试事件哈希计算"""
        now = datetime.now()
        events = [
            OutlookEvent(
                subject="事件1",
                start_time=now,
                end_time=now + timedelta(hours=1),
                entry_id="1"
            ),
            OutlookEvent(
                subject="事件2", 
                start_time=now + timedelta(hours=2),
                end_time=now + timedelta(hours=3),
                entry_id="2"
            )
        ]
        
        hash1 = self.connector._calculate_events_hash(events)
        hash2 = self.connector._calculate_events_hash(events)
        
        self.assertEqual(hash1, hash2)
        self.assertIsInstance(hash1, str)
        self.assertEqual(len(hash1), 32)  # MD5哈希长度
    
    def test_events_different_comparison(self):
        """测试事件差异比较"""
        now = datetime.now()
        event1 = OutlookEvent(
            subject="相同事件",
            start_time=now,
            end_time=now + timedelta(hours=1),
            entry_id="1"
        )
        
        event2 = OutlookEvent(
            subject="相同事件",
            start_time=now,
            end_time=now + timedelta(hours=1),
            entry_id="1"
        )
        
        # 相同事件应该返回False
        self.assertFalse(self.connector._events_different(event1, event2))
        
        # 修改标题的事件应该返回True
        event2.subject = "修改后的事件"
        self.assertTrue(self.connector._events_different(event1, event2))
        
        # 修改时间的事件应该返回True
        event2.subject = "相同事件"
        event2.start_time = now + timedelta(minutes=30)
        self.assertTrue(self.connector._events_different(event1, event2))
    
    def test_datetime_conversion(self):
        """测试日期时间转换"""
        now = datetime.now()
        
        # 测试datetime对象
        result = self.connector._safe_datetime_conversion(now)
        self.assertEqual(result, now)
        
        # 测试字符串转换
        now_str = now.isoformat()
        result = self.connector._safe_datetime_conversion(now_str)
        self.assertIsInstance(result, datetime)
        
        # 测试无效输入
        result = self.connector._safe_datetime_conversion("无效日期")
        self.assertIsNone(result)
    
    def test_caldav_conversion(self):
        """测试CalDAV格式转换"""
        now = datetime.now()
        event = OutlookEvent(
            subject="CalDAV测试事件",
            start_time=now,
            end_time=now + timedelta(hours=1),
            location="测试地点",
            description="测试描述",
            attendee_emails=["test@example.com"],
            organizer="organizer@example.com",
            importance=2,
            reminder_minutes=15,
            entry_id="test123"
        )
        
        caldav_event = self.connector._convert_event_to_caldav(event)
        
        self.assertIsNotNone(caldav_event)
        self.assertIsInstance(caldav_event, str)
        self.assertIn("BEGIN:VCALENDAR", caldav_event)
        self.assertIn("BEGIN:VEVENT", caldav_event)
        self.assertIn("SUMMARY:CalDAV测试事件", caldav_event)
        self.assertIn("LOCATION:测试地点", caldav_event)
        self.assertIn("DESCRIPTION:测试描述", caldav_event)
        self.assertIn("outlook-test123", caldav_event)
    
    def test_calendar_info(self):
        """测试日历信息获取"""
        # 由于没有真正的Outlook连接，这个测试主要检查方法不会崩溃
        info = self.connector.get_calendar_info()
        
        self.assertIsInstance(info, dict)
        self.assertIn('connected', info)
        self.assertIn('calendars_count', info)
        self.assertIn('events_count', info)
        self.assertIn('data_directory', info)


class TestFunctional(unittest.TestCase):
    """功能测试类"""
    
    def test_error_handling(self):
        """测试错误处理"""
        connector = OutlookConnector()
        
        # 测试未连接状态下的操作
        events = connector.get_events()
        self.assertEqual(len(events), 0)
        
        calendars = connector.get_calendars()
        self.assertEqual(len(calendars), 0)
    
    def test_batch_processing(self):
        """测试批量处理功能"""
        test_events = []
        now = datetime.now()
        
        # 创建测试事件
        for i in range(10):
            event = OutlookEvent(
                subject=f"批量测试事件 {i+1}",
                start_time=now + timedelta(hours=i),
                end_time=now + timedelta(hours=i+1),
                entry_id=f"test_{i}"
            )
            test_events.append(event)
        
        connector = OutlookConnector()
        
        # 测试批量转换
        caldav_events = connector.events_to_caldav(test_events)
        self.assertEqual(len(caldav_events), 10)
        
        # 测试批量变化计算
        new_events = test_events[:5]
        old_events = test_events[5:]
        
        changes = connector._calculate_changes(old_events, new_events)
        
        self.assertIn('new', changes)
        self.assertIn('updated', changes)
        self.assertIn('deleted', changes)
        self.assertEqual(len(changes['new']), 5)
        self.assertEqual(len(changes['deleted']), 5)


def run_basic_test():
    """运行基础连接测试"""
    print("🔧 运行基础功能测试...")
    
    try:
        # 测试数据目录创建
        test_dir = Path("./test_data")
        test_dir.mkdir(exist_ok=True)
        
        connector = OutlookConnector(data_dir=str(test_dir))
        print("✅ 连接器初始化成功")
        
        # 测试事件创建
        event = OutlookEvent(
            subject="测试事件",
            start_time=datetime.now(),
            end_time=datetime.now() + timedelta(hours=1)
        )
        print("✅ 事件创建成功")
        
        # 测试CalDAV转换
        caldav = connector._convert_event_to_caldav(event)
        if caldav and "BEGIN:VCALENDAR" in caldav:
            print("✅ CalDAV转换成功")
        else:
            print("❌ CalDAV转换失败")
        
        # 清理测试目录
        shutil.rmtree(test_dir, ignore_errors=True)
        print("✅ 基础功能测试完成")
        return True
        
    except Exception as e:
        print(f"❌ 基础功能测试失败: {e}")
        return False


def test_outlook_connection():
    """测试真实的Outlook连接"""
    print("\n🧪 测试Outlook连接...")
    
    try:
        connector = OutlookConnector()
        
        if connector.connect():
            print("✅ Outlook连接成功")
            
            # 获取日历列表
            calendars = connector.get_calendars()
            print(f"📂 发现 {len(calendars)} 个日历")
            
            if calendars:
                # 获取事件数量
                events = connector.get_events()
                print(f"📅 获取到 {len(events)} 个事件")
                
                if events:
                    # 显示第一个事件
                    first_event = events[0]
                    print(f"📝 第一个事件: {first_event.subject}")
                    print(f"⏰ 时间: {first_event.start_time.strftime('%Y-%m-%d %H:%M')}")
            
            connector.disconnect()
            print("✅ Outlook测试完成")
            return True
        else:
            print("❌ Outlook连接失败")
            print("请确保:")
            print("  1. Microsoft Outlook已安装并正在运行")
            print("  2. 有可访问的邮件配置文件")
            return False
            
    except Exception as e:
        print(f"❌ Outlook测试出错: {e}")
        return False


def main():
    """主测试函数"""
    print("🧪 Outlook日历同步工具测试")
    print("=" * 50)
    
    # 1. 运行基础功能测试
    if not run_basic_test():
        print("\n❌ 基础功能测试失败，停止测试")
        return
    
    # 2. 检查是否有Outlook可用
    try:
        import win32com.client
        print("\n✅ pywin32 依赖可用")
    except ImportError:
        print("\n❌ 缺少 pywin32 依赖")
        print("请运行: pip install pywin32")
        return
    
    # 3. 测试真实Outlook连接
    test_outlook_connection()
    
    # 4. 运行单元测试（可选）
    print("\n🧪 运行完整单元测试? (y/n): ", end="")
    if input().strip().lower() == 'y':
        print("\n开始单元测试...")
        unittest.main(argv=[''], exit=False, verbosity=2)
    
    print("\n🎉 测试完成!")


if __name__ == "__main__":
    main()