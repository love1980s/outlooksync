import caldav
from caldav.elements import dav, cdav
import logging
from datetime import datetime
from typing import List, Optional
from .outlook_reader import OutlookEvent

logger = logging.getLogger(__name__)

class CalDAVClient:
    def __init__(self, url: str, username: str, password: str, calendar_name: str = None):
        self.url = url
        self.username = username
        self.password = password
        self.calendar_name = calendar_name
        self.client = None
        self.calendar = None

    def connect(self):
        try:
            self.client = caldav.DAVClient(
                url=self.url,
                username=self.username,
                password=self.password
            )
            principal = self.client.principal()
            calendars = principal.calendars()
            
            if not calendars:
                logger.error("No calendars found on CalDAV server.")
                return False
            
            # Log all available calendars for debugging
            logger.info(f"Found {len(calendars)} calendar(s):")
            for idx, cal in enumerate(calendars):
                logger.info(f"  [{idx}] {cal.name}")
            
            # Select calendar based on configuration
            if self.calendar_name:
                # Try to find calendar by name
                for cal in calendars:
                    if cal.name == self.calendar_name:
                        self.calendar = cal
                        logger.info(f"Connected to calendar: '{self.calendar.name}'")
                        return True
                
                # Calendar not found
                logger.error(f"Calendar '{self.calendar_name}' not found!")
                logger.error(f"Available calendars: {[cal.name for cal in calendars]}")
                return False
            else:
                # Use first calendar if no name specified
                self.calendar = calendars[0]
                logger.info(f"Connected to default calendar: '{self.calendar.name}'")
                return True
                
        except Exception as e:
            logger.error(f"Failed to connect to CalDAV server: {e}")
            return False

    def get_events(self, start: datetime, end: datetime):
        if not self.calendar:
            if not self.connect():
                return []
        
        try:
            return self.calendar.date_search(start=start, end=end)
        except Exception as e:
            logger.error(f"Error fetching CalDAV events: {e}")
            return []

    def add_event(self, outlook_event: OutlookEvent) -> Optional[str]:
        if not self.calendar:
            return None
        
        try:
            # Check if event is cancelled (MeetingStatus = 7)
            if outlook_event.meeting_status == 7:
                # For cancelled events, we need to manually create iCalendar data with STATUS:CANCELLED
                # because save_event() doesn't support status parameter
                from icalendar import Calendar, Event as iCalEvent
                import uuid
                
                cal = Calendar()
                event = iCalEvent()
                event.add('summary', outlook_event.subject)
                event.add('dtstart', outlook_event.start)
                event.add('dtend', outlook_event.end)
                if outlook_event.location:
                    event.add('location', outlook_event.location)
                if outlook_event.body:
                    event.add('description', outlook_event.body)
                event.add('status', 'CANCELLED')  # Set as cancelled
                event.add('uid', str(uuid.uuid4()))
                
                cal.add_component(event)
                
                # Save to CalDAV
                new_event = self.calendar.save(cal.to_ical().decode('utf-8'))
                logger.info(f"Added CANCELLED event to CalDAV: {outlook_event.subject}")
                
                # Extract UID
                try:
                    import re
                    match = re.search(r'UID:(.*?)[\r\n]', cal.to_ical().decode('utf-8'))
                    if match:
                        return match.group(1).strip()
                except:
                    pass
                    
                return None
            else:
                # Normal event - use save_event
                new_event = self.calendar.save_event(
                    dtstart=outlook_event.start,
                    dtend=outlook_event.end,
                    summary=outlook_event.subject,
                    description=outlook_event.body,
                    location=outlook_event.location
                )
                logger.info(f"Added event to CalDAV: {outlook_event.subject}")
            
            # Try to get UID
            try:
                uid = new_event.instance.components[0].get('uid').value
                return uid
            except Exception as e:
                # Fallback: Try to extract UID from raw data using regex
                # This is useful if vobject fails to parse the event (e.g. due to timezone issues)
                logger.warning(f"Failed to parse event with vobject: {e}. Trying regex fallback.")
                try:
                    import re
                    # Try multiple regex patterns
                    # Pattern 1: Standard UID:value
                    match = re.search(r'UID:(.*?)[\r\n]', new_event.data)
                    if match:
                        uid = match.group(1).strip()
                        logger.info(f"Recovered UID via regex: {uid}")
                        return uid
                    
                    # Pattern 2: UID property might be wrapped or formatted differently
                    # Let's try to find UID property in the whole string
                    match = re.search(r'^UID:(.*)$', new_event.data, re.MULTILINE)
                    if match:
                        uid = match.group(1).strip()
                        logger.info(f"Recovered UID via regex (multiline): {uid}")
                        return uid

                    logger.error("Regex fallback failed to find UID.")
                    # Log the first 500 chars of data to help debug
                    logger.debug(f"Raw event data (first 500 chars): {new_event.data[:500]}")
                    
                except Exception as re_e:
                    logger.error(f"Regex fallback failed with error: {re_e}")
                
                return None

        except Exception as e:
            logger.error(f"Error adding event to CalDAV: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return None

    def update_event(self, event_uid: str, outlook_event: OutlookEvent) -> Optional[str]:
        """
        Update an event by deleting the old one and creating a new one.
        Returns the new UID if successful, None otherwise.
        This approach avoids vobject parsing issues with timezone.
        """
        if not self.calendar:
            return None
        
        try:
            # Step 1: Delete the old event (this uses UID search which might still parse, but delete is simpler)
            # Actually, let's try to delete without fetching first
            deleted = self.delete_event(event_uid)
            if not deleted:
                logger.warning(f"Could not delete event {event_uid} for update, will try to create anyway")
            
            # Step 2: Create new event
            new_uid = self.add_event(outlook_event)
            
            if new_uid:
                logger.info(f"Updated event (delete+create): {outlook_event.subject}, new UID: {new_uid}")
                return new_uid
            else:
                logger.error(f"Failed to create new event after deleting {event_uid}")
                return None

        except Exception as e:
            logger.error(f"Error updating event {event_uid}: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return None

    def delete_event(self, event_uid: str):
        if not self.calendar:
            return False
        
        try:
            event = self.calendar.event_by_uid(event_uid)
            if event:
                event.delete()
                logger.info(f"Deleted event {event_uid} from CalDAV")
                return True
            else:
                logger.warning(f"Event {event_uid} not found for deletion")
                return False
        except Exception as e:
            logger.error(f"Error deleting event {event_uid}: {e}")
            return False
