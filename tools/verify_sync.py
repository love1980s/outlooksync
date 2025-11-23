"""
Test script to verify sync results
"""
import sys
import os
import yaml
import logging
from datetime import datetime, timedelta

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), 'src'))

from outlook_reader import OutlookReader
from caldav_client import CalDAVClient

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

def main():
    # Load config
    config_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'config', 'config.yaml')
    with open(config_path, 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
    
    print("=== Verifying Sync Results ===\n")
    
    # Initialize Outlook reader
    outlook = OutlookReader()
    if not outlook.connect():
        print("Failed to connect to Outlook")
        return
    
    # Get events for next 7 days
    events = outlook.get_events(days_past=0, days_future=7)
    
    if events is None:
        print("Could not fetch Outlook events.")
        return

    print(f"Found {len(events)} events in Outlook (next 7 days):\n")
    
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
    
    # Check if events exist in CalDAV (simple check by subject and time)
    # Note: This is a basic verification, not a full sync check
    
    print("\n=== Checking Google Calendar ===\n")
    
    # Fetch Google events for same range
    now = datetime.now()
    g_events = caldav.get_events(now, now + timedelta(days=7))
    
    print(f"Found {len(g_events)} events in Google Calendar.\n")
    
    # Simple matching logic could be added here if needed
    
if __name__ == "__main__":
    main()
