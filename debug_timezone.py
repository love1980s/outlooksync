import logging
import yaml
import os
from datetime import datetime
import pytz
from src.outlook_reader import OutlookReader

# Setup logging
logging.basicConfig(level=logging.DEBUG, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger("DebugTimezone")

def load_config():
    config_path = os.path.join(os.path.dirname(__file__), 'config', 'config.yaml')
    with open(config_path, 'r') as f:
        return yaml.safe_load(f)

def main():
    print("=== Debugging Timezone Issue ===\n")
    
    config = load_config()
    outlook = OutlookReader(config['outlook']['profile_name'])
    
    # Get events for November 21
    all_events = outlook.get_events(days_past=60, days_future=60)
    
    test_date = datetime(2025, 11, 21)
    target_events = []
    for event in all_events:
        event_date = event.start.date()
        if event_date == test_date.date():
            target_events.append(event)
    
    if len(target_events) == 0:
        print("No events found for testing")
        return
    
    # Pick first event to debug
    test_event = target_events[0]
    
    print(f"Testing event: {test_event.subject}")
    print(f"\nStart time details:")
    print(f"  Value: {test_event.start}")
    print(f"  Type: {type(test_event.start)}")
    print(f"  tzinfo: {test_event.start.tzinfo}")
    print(f"  ISO format: {test_event.start.isoformat()}")
    
    print(f"\nEnd time details:")
    print(f"  Value: {test_event.end}")
    print(f"  Type: {type(test_event.end)}")
    print(f"  tzinfo: {test_event.end.tzinfo}")
    print(f"  ISO format: {test_event.end.isoformat()}")
    
    # Test UTC conversion
    if test_event.start.tzinfo is not None:
        utc_start = test_event.start.astimezone(pytz.UTC)
        print(f"\nConverted to UTC:")
        print(f"  Start UTC: {utc_start}")
        print(f"  ISO format: {utc_start.isoformat()}")

if __name__ == "__main__":
    main()
