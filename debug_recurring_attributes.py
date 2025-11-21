import win32com.client
import datetime
import pytz
from src.outlook_reader import OutlookReader

def inspect_recurring_events():
    print("=== Inspecting Outlook Recurring Events Attributes ===")
    
    # Use OutlookReader to connect, as it handles the dispatch correctly
    reader = OutlookReader()
    if not reader.connect():
        print("Failed to connect to Outlook")
        return
        
    calendar = reader.calendar
    items = calendar.Items
    items.Sort("[Start]")
    items.IncludeRecurrences = True
    
    # Define range: Nov 20, 2025
    start_date = datetime.datetime(2025, 11, 20, 0, 0, 0)
    end_date = datetime.datetime(2025, 11, 21, 0, 0, 0)
    
    # Open file for writing results
    with open('debug_results.txt', 'w', encoding='utf-8') as f:
        def log(msg):
            print(msg)
            f.write(msg + '\n')

        log(f"Scanning events for subject '浏览器' in range: {start_date.date()} to {end_date.date()}")
        
        count = 0
        for item in items:
            try:
                # Check subject match first
                if "浏览器" not in item.Subject and "取消" not in item.Subject:
                    continue

                # Outlook returns naive local time OR aware time depending on version
                # Safest to strip tzinfo for comparison with our naive range
                item_start = item.Start
                if hasattr(item_start, 'replace'):
                    item_start = item_start.replace(tzinfo=None)
                
                # Check if event is within our target range (wider)
                # Let's look at the whole month of November to be sure
                if item_start.year == 2025 and item_start.month == 11:
                    count += 1
                    log(f"\n--- Event {count}: {item.Subject} ---")
                    log(f"  Start: {item.Start}")
                    log(f"  EntryID: {item.EntryID}")
                    
                    # Safely get attributes
                    is_recurring = getattr(item, 'IsRecurring', 'N/A')
                    meeting_status = getattr(item, 'MeetingStatus', 'N/A')
                    recurrence_state = getattr(item, 'RecurrenceState', 'N/A')
                    
                    log(f"  IsRecurring: {is_recurring}")
                    log(f"  MeetingStatus: {meeting_status} (0=Non, 1=Mtg, 3=Rcvd, 5=Canceled, 7=Rcvd&Canceled)")
                    log(f"  RecurrenceState: {recurrence_state} (0=Master, 1=Occurrence, 2=Exception, 3=Replay)")
                    
                    # Try to access GlobalAppointmentID
                    try:
                        log(f"  GlobalAppointmentID: {item.GlobalAppointmentID}")
                    except:
                        log(f"  GlobalAppointmentID: <Error accessing>")
                    
                    # Check specific recurrence pattern if possible
                    if is_recurring:
                        try:
                            pattern = item.GetRecurrencePattern()
                            log(f"  RecurrenceType: {pattern.RecurrenceType}")
                            log(f"  PatternStartDate: {pattern.PatternStartDate}")
                            log(f"  PatternEndDate: {pattern.PatternEndDate}")
                            log(f"  NoEndDate: {pattern.NoEndDate}")
                        except Exception as e:
                            log(f"  Could not get pattern: {e}")

                # Optimization: Stop if we passed the date (assuming sorted)
                # if item_start > end_date:
                #    break
                    
            except Exception as e:
                log(f"Error processing item: {e}")
                continue

if __name__ == "__main__":
    inspect_recurring_events()
