"""
清理 Lenovo 日历中的测试数据
"""
import sys
import os
import yaml
import logging
from datetime import datetime

# Add src to path (assuming this script is in tools/ folder, so src is in ../src)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), 'src'))
from caldav_client import CalDAVClient

logging.basicConfig(level=logging.INFO)

def main():
    config_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'config', 'config.yaml')
    with open(config_path, 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
    
    target_config = config.get('target', {})
    caldav = CalDAVClient(
        target_config.get('caldav_url'),
        target_config.get('username'),
        target_config.get('password'),
        target_config.get('calendar_name')
    )
    
    if not caldav.connect():
        print("Failed to connect to CalDAV")
        return
    
    # 删除 11月14日 到 12月31日 的所有事件
    start_date = datetime(2025, 11, 14)
    end_date = datetime(2025, 12, 31, 23, 59, 59)
    
    print(f"Fetching events from {start_date.date()} to {end_date.date()}...")
    events = caldav.get_events(start_date, end_date)
    
    print(f"Found {len(events)} events to delete")
    
    deleted = 0
    for event in events:
        try:
            event.delete()
            deleted += 1
            if deleted % 10 == 0:
                print(f"Deleted {deleted}/{len(events)} events...")
        except Exception as e:
            print(f"Failed to delete event: {e}")
    
    print(f"\nCompleted! Deleted {deleted} events from Lenovo calendar")

if __name__ == "__main__":
    main()
