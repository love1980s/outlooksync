import win32com.client
import datetime
import os
import sys

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), 'src'))
from outlook_reader import OutlookReader

def log(msg):
    print(msg)
    with open("debug_results.txt", "a", encoding="utf-8") as f:
        f.write(msg + "\n")

def main():
    # Clear previous log
    with open("debug_results.txt", "w", encoding="utf-8") as f:
        f.write("Debug Results\n")

    outlook = OutlookReader()
    if not outlook.connect():
        log("Failed to connect to Outlook")
        return

    # Get events for a specific range
    start_date = datetime.datetime(2025, 11, 1)
    end_date = datetime.datetime(2025, 11, 30)
    
    log(f"Scanning events from {start_date} to {end_date}")
    
    # Use the reader's method or direct access if needed for raw attributes
    # Here we use direct access to inspect raw attributes
    calendar = outlook.calendar
    items = calendar.Items
    items.Sort("[Start]")
    items.IncludeRecurrences = True
    
    start_str = start_date.strftime("%m/%d/%Y %H:%M %p")
    end_str = end_date.strftime("%m/%d/%Y %H:%M %p")
    restriction = f"[Start] >= '{start_str}' AND [End] <= '{end_str}'"
    restricted_items = items.Restrict(restriction)
    
    for item in restricted_items:
        try:
            subject = item.Subject
            # Filter if needed
            # if "浏览器" not in subject: continue
            
            log(f"\nSubject: {subject}")
            log(f"  Start: {item.Start}")
            log(f"  EntryID: {item.EntryID}")
            log(f"  IsRecurring: {getattr(item, 'IsRecurring', 'N/A')}")
            try:
                log(f"  MeetingStatus: {item.MeetingStatus}")
            except:
                log("  MeetingStatus: N/A")
                
        except Exception as e:
            log(f"Error reading item: {e}")

if __name__ == "__main__":
    main()
