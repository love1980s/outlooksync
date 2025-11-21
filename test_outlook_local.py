import logging
from datetime import datetime, timedelta
from src.outlook_reader import OutlookReader, OutlookEvent

# Setup logging to console
logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger("TestOutlook")

def main():
    print("=== Testing Outlook Local Operations ===")
    
    reader = OutlookReader()
    if not reader.connect():
        print("Failed to connect to Outlook.")
        return

    # 1. Read existing events
    print("\n[1] Reading events from the last 30 days...")
    events = reader.get_events(days_past=30, days_future=7)
    print(f"Found {len(events)} events.")
    for i, event in enumerate(events[:5]): # Show top 5
        print(f"  {i+1}. [{event.start}] {event.subject} (Loc: {event.location})")

    # 2. Write a test event
    print("\n[2] Creating a test event...")
    now = datetime.now()
    test_start = now + timedelta(hours=1)
    test_end = test_start + timedelta(hours=1)
    
    test_event = OutlookEvent(
        subject="[TEST] Outlook Sync Verification",
        start=test_start,
        end=test_end,
        location="Virtual",
        body="This is a test event created by the sync script.",
        entry_id=None,
        last_modified=None
    )
    
    if reader.add_event(test_event):
        print("Test event created successfully.")
    else:
        print("Failed to create test event.")
        return

    # 3. Verify the new event
    print("\n[3] Verifying the new event...")
    # Wait a moment for Outlook to index/save if needed (usually instant)
    events_after = reader.get_events(days_past=1, days_future=1)
    found = False
    for event in events_after:
        if event.subject == test_event.subject:
            print(f"SUCCESS: Found created event: [{event.start}] {event.subject}")
            found = True
            break
    
    if not found:
        print("ERROR: Could not find the created event.")

if __name__ == "__main__":
    main()
