#!/usr/bin/env python3
"""
Outlook日历同步示例脚本
演示如何使用OutlookConnector进行日历同步
"""

import os
import sys
import time
from datetime import datetime, timedelta
import json
from pathlib import Path

# 添加项目根目录到Python路径
sys.path.append(str(Path(__file__).parent))

from outlook_connector import OutlookConnector, SyncStatus


def basic_usage_example():
    """基本使用示例"""
    print("=== 基本使用示例 ===")
    
    # 创建连接器实例
    connector = OutlookConnector(
        data_dir="./sync_data",
        log_level="INFO"
    )
    
    try:
        # 连接到Outlook
        print("正在连接Outlook...")
        if not connector.connect():
            print("❌ 无法连接到Outlook")
            return False
        
        print("✅ Outlook连接成功")
        
        # 获取日历信息
        info = connector.get_calendar_info()
        print(f"📊 日历信息: {info['calendars_count']} 个日历, {info['events_count']} 个事件")
        
        # 获取最近30天的事件
        end_date = datetime.now()
        start_date = end_date - timedelta(days=30)
        
        events = connector.get_events(start_date=start_date, end_date=end_date)
        print(f"📅 获取到 {len(events)} 个事件")
        
        # 显示事件摘要
        for i, event in enumerate(events[:5]):  # 只显示前5个
            print(f"  {i+1}. {event.subject}")
            print(f"     时间: {event.start_time.strftime('%Y-%m-%d %H:%M')} - {event.end_time.strftime('%H:%M')}")
            if event.location:
                print(f"     地点: {event.location}")
            print()
        
        if len(events) > 5:
            print(f"... 还有 {len(events) - 5} 个事件")
        
        return True
        
    except Exception as e:
        print(f"❌ 运行错误: {e}")
        return False
    finally:
        connector.disconnect()


def export_caldav_example():
    """CalDAV导出示例"""
    print("\n=== CalDAV导出示例 ===")
    
    connector = OutlookConnector(data_dir="./sync_data")
    
    try:
        if not connector.connect():
            print("❌ 无法连接到Outlook")
            return
        
        print("✅ 开始导出CalDAV日历...")
        
        # 导出未来60天的事件
        start_date = datetime.now()
        end_date = start_date + timedelta(days=60)
        
        output_file = "outlook_calendar_export.ics"
        
        success = connector.export_caldav_calendar(
            output_path=output_file,
            start_date=start_date,
            end_date=end_date
        )
        
        if success:
            file_size = os.path.getsize(output_file)
            print(f"✅ 成功导出到 {output_file} (大小: {file_size} 字节)")
        else:
            print("❌ 导出失败")
            
    except Exception as e:
        print(f"❌ 导出错误: {e}")
    finally:
        connector.disconnect()


def monitoring_example():
    """日历监听示例"""
    print("\n=== 日历监听示例 ===")
    
    connector = OutlookConnector(
        data_dir="./sync_data",
        sync_interval_minutes=5  # 设置5分钟检查一次
    )
    
    try:
        if not connector.connect():
            print("❌ 无法连接到Outlook")
            return
        
        print("✅ 开始监听日历变化...")
        print("ℹ️  在另一个Outlook窗口中创建或修改事件来测试监听功能")
        
        # 定义变化回调函数
        def on_calendar_change(changes):
            print("\n🔔 检测到日历变化:")
            print(f"  新增事件: {len(changes['new'])} 个")
            print(f"  更新事件: {len(changes['updated'])} 个") 
            print(f"  删除事件: {len(changes['deleted'])} 个")
            
            # 显示新增事件的详细信息
            for event in changes['new'][:3]:  # 只显示前3个
                print(f"    📅 {event.subject} ({event.start_time.strftime('%Y-%m-%d %H:%M')})")
        
        # 开始监听
        connector.monitor_calendar_changes(on_calendar_change)
        
        # 保持运行以接收变化通知
        print("🔄 监听运行中，按 Ctrl+C 退出...")
        try:
            time.sleep(60)  # 监听60秒
        except KeyboardInterrupt:
            print("\n👋 停止监听")
            
    except Exception as e:
        print(f"❌ 监听错误: {e}")
    finally:
        connector.disconnect()


def batch_processing_example():
    """批量处理示例"""
    print("\n=== 批量处理示例 ===")
    
    connector = OutlookConnector(data_dir="./sync_data")
    
    try:
        if not connector.connect():
            print("❌ 无法连接到Outlook")
            return
        
        print("✅ 开始批量处理...")
        
        # 获取所有日历
        calendars = connector.get_calendars()
        print(f"📂 发现 {len(calendars)} 个日历")
        
        all_events = []
        
        # 遍历每个日历
        for calendar in calendars:
            print(f"处理日历: {calendar['name']}")
            
            events = connector.get_events(
                calendar_entry_id=calendar['entry_id'],
                start_date=datetime.now() - timedelta(days=7),
                end_date=datetime.now() + timedelta(days=7)
            )
            
            print(f"  获取到 {len(events)} 个事件")
            all_events.extend(events)
        
        print(f"📊 总共获取到 {len(all_events)} 个事件")
        
        # 转换为CalDAV格式
        caldav_events = connector.events_to_caldav(all_events)
        print(f"🔄 转换为 {len(caldav_events)} 个CalDAV事件")
        
        # 按重要性分组统计
        importance_stats = {}
        for event in all_events:
            importance = event.importance or 1
            importance_stats[importance] = importance_stats.get(importance, 0) + 1
        
        print("📈 事件重要性分布:")
        for importance, count in importance_stats.items():
            importance_name = {0: "低", 1: "普通", 2: "高"}.get(importance, f"未知({importance})")
            print(f"  {importance_name}: {count} 个")
        
        # 生成报告
        report = {
            'export_time': datetime.now().isoformat(),
            'calendars_count': len(calendars),
            'total_events': len(all_events),
            'importance_stats': importance_stats,
            'date_range': {
                'start': (datetime.now() - timedelta(days=7)).isoformat(),
                'end': (datetime.now() + timedelta(days=7)).isoformat()
            }
        }
        
        with open('calendar_report.json', 'w', encoding='utf-8') as f:
            json.dump(report, f, indent=2, default=str)
        
        print("📄 报告已保存到 calendar_report.json")
        
    except Exception as e:
        print(f"❌ 批量处理错误: {e}")
    finally:
        connector.disconnect()


def error_handling_example():
    """错误处理示例"""
    print("\n=== 错误处理示例 ===")
    
    # 测试各种错误情况
    error_scenarios = [
        ("Outlook未连接", lambda: OutlookConnector().get_events()),
        ("无效的数据目录", lambda: OutlookConnector(data_dir="invalid/path")),
        ("连接失败模拟", lambda: test_connection_failure()),
    ]
    
    for scenario_name, test_func in error_scenarios:
        print(f"\n测试场景: {scenario_name}")
        try:
            result = test_func()
            print(f"  结果: {result}")
        except Exception as e:
            print(f"  ✅ 正确捕获错误: {type(e).__name__}: {e}")


def test_connection_failure():
    """测试连接失败的错误处理"""
    connector = OutlookConnector()
    # 不调用connect()直接调用get_events()应该会报错
    return connector.get_events()


def main():
    """主函数"""
    print("🔧 Outlook日历同步工具示例")
    print("=" * 50)
    
    # 检查依赖
    try:
        import win32com.client
        print("✅ pywin32 依赖正常")
    except ImportError:
        print("❌ 缺少 pywin32 依赖，请运行: pip install pywin32")
        return
    
    examples = [
        ("基本使用", basic_usage_example),
        ("CalDAV导出", export_caldav_example), 
        ("日历监听", monitoring_example),
        ("批量处理", batch_processing_example),
        ("错误处理", error_handling_example),
    ]
    
    print("\n可用的示例:")
    for i, (name, _) in enumerate(examples, 1):
        print(f"  {i}. {name}")
    
    while True:
        try:
            choice = input(f"\n请选择要运行的示例 (1-{len(examples)}, q退出): ").strip().lower()
            
            if choice == 'q':
                print("👋 再见!")
                break
            
            choice_num = int(choice)
            if 1 <= choice_num <= len(examples):
                name, func = examples[choice_num - 1]
                print(f"\n🚀 运行示例: {name}")
                print("=" * 30)
                func()
            else:
                print("❌ 无效选择，请重新输入")
                
        except ValueError:
            print("❌ 请输入有效数字")
        except KeyboardInterrupt:
            print("\n👋 程序被用户中断")
            break
        except Exception as e:
            print(f"❌ 运行错误: {e}")


if __name__ == "__main__":
    main()