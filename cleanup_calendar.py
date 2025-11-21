import logging
import yaml
import os
from datetime import datetime
from src.caldav_client import CalDAVClient
import re

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("CleanupCalendar")

def load_config():
    config_path = os.path.join(os.path.dirname(__file__), 'config', 'config.yaml')
    with open(config_path, 'r') as f:
        return yaml.safe_load(f)

def delete_events_in_calendar(caldav_client, calendar_name, start_date, end_date):
    """Delete all events in a specific calendar within the date range."""
    
    # Get events in the date range
    events = caldav_client.calendar.date_search(start=start_date, end=end_date)
    
    logger.info(f"Found {len(events)} events in '{calendar_name}' calendar ({start_date.date()} to {end_date.date()})")
    
    deleted_count = 0
    for event in events:
        try:
            # Extract UID and summary using regex to avoid vobject parsing issues
            uid_match = re.search(r'UID:(.*?)[\r\n]', event.data)
            summary_match = re.search(r'SUMMARY:(.*?)[\r\n]', event.data, re.DOTALL)
            
            uid = uid_match.group(1).strip() if uid_match else "unknown"
            summary = summary_match.group(1).strip() if summary_match else "unknown"
            
            # Delete the event
            event.delete()
            deleted_count += 1
            logger.info(f"  Deleted: {summary} (UID: {uid})")
            
        except Exception as e:
            logger.warning(f"  Failed to delete event: {e}")
            continue
    
    return deleted_count

def main():
    print("=" * 60)
    print("Google Calendar Cleanup Script")
    print("=" * 60)
    print("This will delete ALL events from the following calendars:")
    print("  - Lenovo")
    print("Date range: October 22, 2025 - December 31, 2025")
    print("=" * 60)
    
    # Confirmation
    response = input("\nAre you sure you want to proceed? (yes/no): ")
    if response.lower() != 'yes':
        print("Cleanup cancelled.")
        return
    
    print("\nStarting cleanup...\n")
    
    try:
        config = load_config()
        target_config = config.get('target', {})
        
        username = target_config.get('username')
        password = target_config.get('password')
        url = target_config.get('caldav_url')
        
        # Date range: October 22, 2025 - December 31, 2025
        start_date = datetime(2025, 10, 22)
        end_date = datetime(2025, 12, 31, 23, 59, 59)
        
        calendars_to_clean = ["Lenovo"]  # Clean for retest
        total_deleted = 0
        
        for calendar_name in calendars_to_clean:
            logger.info(f"\nCleaning calendar: {calendar_name}")
            logger.info("-" * 60)
            
            # Create CalDAV client for this specific calendar
            client = CalDAVClient(url, username, password, calendar_name)
            
            if not client.connect():
                logger.error(f"Failed to connect to calendar: {calendar_name}")
                continue
            
            # Delete events
            deleted = delete_events_in_calendar(client, calendar_name, start_date, end_date)
            total_deleted += deleted
            
            logger.info(f"Deleted {deleted} event(s) from '{calendar_name}'")
        
        print("\n" + "=" * 60)
        print(f"Cleanup Complete!")
        print(f"Total events deleted: {total_deleted}")
        print("=" * 60)
        
    except Exception as e:
        logger.error(f"Cleanup failed: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()
