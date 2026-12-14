"""
清理目标 CalDAV 日历中的测试数据
"""
import sys
import os
import logging
import argparse
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
from src.app_paths import AppPaths
from src.caldav_client import CalDAVClient
from src.config_manager import ConfigManager

logging.basicConfig(level=logging.INFO)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--confirm-calendar", required=True)
    args = parser.parse_args()
    config = ConfigManager(AppPaths.discover()).load()
    
    target_config = config.get('target', {})
    if args.confirm_calendar != target_config.get("calendar_name"):
        print("The confirmation name does not match the configured calendar.")
        return 2
    caldav = CalDAVClient(
        target_config.get('caldav_url'),
        target_config.get('username'),
        target_config.get('password'),
        target_config.get('calendar_name')
    )
    
    if not caldav.connect():
        print("Failed to connect to CalDAV")
        return 1
    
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
    
    print(f"\nCompleted! Deleted {deleted} events from {target_config.get('calendar_name')} calendar")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
