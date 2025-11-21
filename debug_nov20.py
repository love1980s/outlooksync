import logging
import yaml
import os
from datetime import datetime
import pytz
from src.outlook_reader import OutlookReader

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger("DebugSpecificEvent")

def load_config():
    config_path = os.path.join(os.path.dirname(__file__), 'config', 'config.yaml')
    with open(config_path, 'r') as f:
        return yaml.safe_load(f)

def main():
    print("=== Debugging Specific Event (Nov 20, 4pm) ===\n")
    
    config = load_config()
    outlook = OutlookReader(config['outlook']['profile_name'])
    
    # Get events for November 20
    all_events = outlook.get_events(days_past=60, days_future=60)
    
    test_date = datetime(2025, 11, 20)
    target_events = []
    for event in all_events:
        event_date = event.start.date()
        if event_date == test_date.date():
            target_events.append(event)
    
    print(f"Found {len(target_events)} events on November 20, 2025:\n")
    
    for i, event in enumerate(target_events):
        print(f"[{i}] {event.subject}")
        print(f"    Original start: {event.start}")
        print(f"    Original start ISO: {event.start.isoformat()}")
        print(f"    Converted to local: {event.start.astimezone(pytz.timezone('Asia/Shanghai'))}")
        print()

if __name__ == "__main__":
    main()
