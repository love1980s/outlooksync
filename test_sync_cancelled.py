import logging
import yaml
import os
from datetime import datetime, timedelta
import pytz
from src.caldav_client import CalDAVClient
from src.outlook_reader import OutlookReader

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger("TestSyncCancelled")

def load_config():
    config_path = os.path.join(os.path.dirname(__file__), 'config', 'config.yaml')
    with open(config_path, 'r') as f:
        return yaml.safe_load(f)

def main():
    print("=== Testing Cancelled Event Sync (November 20, 2025) ===\n")
    
    config = load_config()
    
    # 1. Initialize Outlook Reader
    outlook = OutlookReader(config['outlook']['profile_name'])
    
    # 2. Initialize CalDAV Client
    target_config = config['target']
    caldav = CalDAVClient(
        target_config['caldav_url'],
        target_config['username'],
        target_config['password'],
        target_config.get('calendar_name')
    )
    
    if not caldav.connect():
        logger.error("Failed to connect to Google Calendar")
        return

    # 3. Get events for Nov 20
    # We need a wider range to ensure we catch it, then filter
    all_events = outlook.get_events(days_past=60, days_future=60)
    
    target_date = datetime(2025, 11, 20).date()
    day_events = []
    
    for event in all_events:
        if event.start.date() == target_date:
            day_events.append(event)
            
    print(f"Found {len(day_events)} events on {target_date}")
    
    # 4. Sync events
    for event in day_events:
        print(f"Syncing: {event.subject}")
        print(f"  -> Meeting Status: {event.meeting_status}")
        
        if event.meeting_status == 7:
            print("  -> This is a CANCELLED event. Expecting special handling.")
        
        # For this test, we'll just add them (duplicates might occur if not cleaned, but we just want to see the log)
        # In a real sync, we'd check for existing UIDs, but here we just want to test the add_event logic
        caldav.add_event(event)

if __name__ == "__main__":
    main()
