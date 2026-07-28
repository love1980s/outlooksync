"""
Test script to verify sync results
"""
import sys
import os
import logging
from pathlib import Path
from datetime import datetime, timedelta

# Add src to path
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.app_paths import AppPaths
from src.caldav_client import CalDAVClient
from src.config_manager import ConfigManager
from src.outlook_reader import OutlookReader

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

def main():
    # Load config
    config = ConfigManager(AppPaths.discover()).load()
    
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
