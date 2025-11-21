import logging
import yaml
import os
import sys
from src.caldav_client import CalDAVClient
from datetime import datetime, timedelta

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger("TestGoogleSync")

def load_config():
    config_path = os.path.join(os.path.dirname(__file__), 'config', 'config.yaml')
    with open(config_path, 'r') as f:
        return yaml.safe_load(f)

def main():
    print("=== Testing Google Calendar Sync ===")
    
    try:
        config = load_config()
        target_config = config.get('target', {})
        
        if target_config.get('provider') != 'google':
            print("Error: Provider is not set to 'google' in config.yaml")
            return

        username = target_config.get('username')
        password = target_config.get('password')
        url = target_config.get('caldav_url')
        calendar_name = target_config.get('calendar_name')
        
        print(f"Connecting to Google Calendar as: {username}")
        print(f"URL: {url}")
        if calendar_name:
            print(f"Target calendar: {calendar_name}")
        
        client = CalDAVClient(url, username, password, calendar_name)
        
        if client.connect():
            print("SUCCESS: Connected to Google Calendar!")
            
            # Try to list events for next 7 days
            now = datetime.now()
            end = now + timedelta(days=7)
            events = client.get_events(now, end)
            print(f"Found {len(events)} events in the next 7 days.")
            
            for event in events:
                try:
                    comp = event.instance.components[0]
                    summary = comp.get('summary')
                    dtstart = comp.get('dtstart').dt
                    print(f"  - [{dtstart}] {summary}")
                except:
                    pass
        else:
            print("FAILURE: Could not connect to Google Calendar.")
            print("Please check your App Password and ensure 2FA is enabled.")

    except Exception as e:
        print(f"ERROR: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()
