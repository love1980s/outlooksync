import win32com.client
import logging
from datetime import datetime, timedelta
import pytz
from dataclasses import dataclass
from typing import List, Optional

logger = logging.getLogger(__name__)

@dataclass
class OutlookEvent:
    subject: str
    start: datetime
    end: datetime
    location: str
    body: str
    entry_id: str
    last_modified: datetime
    meeting_status: int = 0  # 0=Normal, 7=Cancelled

class OutlookReader:
    def __init__(self, profile_name: str = ""):
        self.profile_name = profile_name
        self.namespace = None
        self.calendar = None

    def connect(self):
        try:
            outlook = win32com.client.Dispatch("Outlook.Application")
            self.namespace = outlook.GetNamespace("MAPI")
            if self.profile_name:
                self.namespace.Logon(self.profile_name)
            
            # Get default calendar
            self.calendar = self.namespace.GetDefaultFolder(9) # 9 = olFolderCalendar
            logger.debug("Connected to Outlook calendar: %s", self.calendar.Name)
            return True
        except Exception as e:
            logger.warning(f"Failed to connect to running Outlook instance: {e}")
            logger.debug("Attempting to launch Outlook...")
            try:
                # Try to launch Outlook
                import os
                os.startfile("outlook")
                # Wait for it to start
                import time
                time.sleep(10)
                
                # Try connecting again
                outlook = win32com.client.Dispatch("Outlook.Application")
                self.namespace = outlook.GetNamespace("MAPI")
                if self.profile_name:
                    self.namespace.Logon(self.profile_name)
                
                self.calendar = self.namespace.GetDefaultFolder(9)
                logger.debug("Connected to Outlook calendar: %s", self.calendar.Name)
                return True
            except Exception as e2:
                logger.error(f"Failed to launch and connect to Outlook: {e2}")
                return False

    def get_events(self, days_past: int = 30, days_future: int = 90) -> Optional[List[OutlookEvent]]:
        if not self.calendar:
            if not self.connect():
                return None

        events = []
        item_errors = 0
        try:
            items = self.calendar.Items
            items.Sort("[Start]")
            items.IncludeRecurrences = True

            # Calculate date range
            now = datetime.now()
            start_date = now - timedelta(days=days_past)
            end_date = now + timedelta(days=days_future)

            # Restrict items
            # Format: [Start] >= 'mm/dd/yyyy hh:mm AM/PM'
            start_str = start_date.strftime("%m/%d/%Y %H:%M %p")
            end_str = end_date.strftime("%m/%d/%Y %H:%M %p")
            
            restriction = f"[Start] >= '{start_str}' AND [End] <= '{end_str}'"
            restricted_items = items.Restrict(restriction)

            logger.debug("Fetching events from %s to %s", start_str, end_str)

            for item in restricted_items:
                try:
                    # Skip non-appointment items
                    if not hasattr(item, "Subject"):
                        continue

                    # CRITICAL BUG FIX: Outlook COM API returns datetime with INCORRECT timezone
                    # It returns timezone as UTC (+00:00) but the actual time value is LOCAL time
                    # Example: Meeting at 4pm local shows as 2025-11-20 16:00:00+00:00 (should be +08:00)
                    # 
                    # Solution: Strip the incorrect timezone and force Asia/Shanghai timezone
                    local_tz = pytz.timezone('Asia/Shanghai')
                    
                    start = item.Start
                    end = item.End
                    
                    # Remove incorrect timezone and apply correct one
                    start_naive = start.replace(tzinfo=None)
                    end_naive = end.replace(tzinfo=None)
                    
                    start_corrected = local_tz.localize(start_naive)
                    end_corrected = local_tz.localize(end_naive)
                    
                    # Get meeting status (7 = Cancelled)
                    meeting_status = 0
                    try:
                        meeting_status = item.MeetingStatus
                    except:
                        pass
                    
                    # CRITICAL FIX: For recurring events, EntryID is the same for all instances
                    # We need to create a unique identifier by combining EntryID + Start time
                    entry_id = item.EntryID
                    is_recurring = getattr(item, 'IsRecurring', False)
                    if is_recurring:
                        # Append start time to make it unique for each occurrence
                        start_str = start_corrected.strftime('%Y%m%d%H%M%S')
                        entry_id = f"{entry_id}_{start_str}"
                    
                    event = OutlookEvent(
                        subject=item.Subject,
                        start=start_corrected,
                        end=end_corrected,
                        location=item.Location,
                        body=item.Body,
                        entry_id=entry_id,
                        last_modified=item.LastModificationTime,
                        meeting_status=meeting_status
                    )
                    events.append(event)
                except Exception as e:
                    item_errors += 1
                    logger.warning(f"Skipping item due to error: {e}")
                    continue

            if item_errors:
                logger.error(
                    "Outlook event read was incomplete: %d item(s) failed. "
                    "Aborting this cycle to prevent data loss.",
                    item_errors,
                )
                return None

            logger.debug("Found %d events in Outlook", len(events))
            return events

        except Exception as e:
            logger.error(f"Error fetching events: {e}")
            return None

    def add_event(self, event: OutlookEvent) -> bool:
        """
        Add a new event to the Outlook calendar.
        """
        if not self.calendar:
            if not self.connect():
                return False

        try:
            item = self.calendar.Items.Add(1) # 1 = olAppointmentItem
            item.Subject = event.subject
            item.Start = event.start
            item.End = event.end
            if event.location:
                item.Location = event.location
            if event.body:
                item.Body = event.body
            
            item.Save()
            logger.debug("Successfully added event to Outlook: %s", event.subject)
            return True
        except Exception as e:
            logger.error(f"Failed to add event to Outlook: {e}")
            return False
