"""
Test script to sync only Nov 21 events to verify recurring event fix
"""
import sys
import os
import yaml
import logging
from datetime import datetime, timedelta

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'src'))

from src.outlook_reader import OutlookReader
from src.caldav_client import CalDAVClient

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

def main():
    # Load config
    with open('config/config.yaml', 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
    
    print("=== Testing Recurring Event Sync (Nov 21) ===\n")
    
    # Initialize Outlook reader
    outlook = OutlookReader()
    if not outlook.connect():
        print("Failed to connect to Outlook")
        return
    
    # Get events for Nov 21-28
    events = outlook.get_events(days_past=0, days_future=7)
    
    # Filter for Nov 21-28
    target_events = [e for e in events if e.start.date() >= datetime(2025, 11, 21).date() and e.start.date() <= datetime(2025, 11, 28).date()]
    
    print(f"Found {len(target_events)} events from Nov 21-28:\n")
    
    # Group by date
    from collections import defaultdict
    events_by_date = defaultdict(list)
    for event in target_events:
        events_by_date[event.start.date()].append(event)
    
    for date in sorted(events_by_date.keys()):
        print(f"\n=== {date} ===")
        for event in events_by_date[date]:
            print(f"  {event.subject}")
            if event.meeting_status == 7:
                print(f"    [CANCELLED]")
            if "_" in event.entry_id:
                print(f"    [RECURRING]")
    
    # Connect to CalDAV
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
    
    print("\n\n=== Syncing events to Google Calendar ===\n")
    
    success_count = 0
    fail_count = 0
    
    for event in target_events:
        print(f"Syncing: {event.subject} ({event.start.date()})")
        uid = caldav.add_event(event)
        if uid:
            print(f"  [OK] Created with UID: {uid[:50]}...")
            success_count += 1
        else:
            print(f"  [FAIL] Failed to create")
            fail_count += 1
    
    print(f"\n\nSummary: {success_count} succeeded, {fail_count} failed")

if __name__ == "__main__":
    main()
