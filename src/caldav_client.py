import caldav
from caldav.elements import dav, cdav
import logging
import time
from datetime import datetime
from typing import List, Optional
from .outlook_reader import OutlookEvent

logger = logging.getLogger(__name__)

class CalDAVClient:
    def __init__(
        self,
        url: str,
        username: str,
        password: str,
        calendar_name: str = None,
        timeout: int = 60,
        connect_attempts: int = 3,
    ):
        self.url = url
        self.username = username
        self.password = password
        self.calendar_name = calendar_name
        self.timeout = timeout
        self.connect_attempts = max(1, connect_attempts)
        self.client = None
        self.calendar = None
        self.last_error = ""

    def connect(self):
        self.last_error = ""
        if not self.url or not self.username or not self.password:
            self.last_error = "CalDAV 配置不完整：请在设置中填写服务器地址、账号和应用专用密码。每份便携程序使用自己的 data 配置目录。"
            logger.error(self.last_error)
            return False
        calendars = None
        last_error = None
        for attempt in range(1, self.connect_attempts + 1):
            try:
                self.client = caldav.DAVClient(
                    url=self.url,
                    username=self.username,
                    password=self.password,
                    timeout=self.timeout,
                )
                principal = self.client.principal()
                calendars = principal.calendars()
                break
            except Exception as e:
                last_error = e
                if attempt < self.connect_attempts:
                    delay = 2 ** attempt
                    logger.warning(
                        "CalDAV connection attempt %d/%d failed: %s. "
                        "Retrying in %d seconds...",
                        attempt,
                        self.connect_attempts,
                        e,
                        delay,
                    )
                    time.sleep(delay)

        if calendars is None:
            self.last_error = "CalDAV 连接失败，请在设置中测试连接并检查账号、应用专用密码和网络；详细原因见日志。"
            logger.error(
                "Failed to connect to CalDAV server after %d attempt(s): %s",
                self.connect_attempts,
                last_error,
            )
            return False

        try:
            
            if not calendars:
                self.last_error = "CalDAV 连接成功，但未找到可访问的日历。"
                logger.error("No calendars found on CalDAV server.")
                return False
            
            # Log all available calendars for debugging
            logger.debug("Found %d calendar(s):", len(calendars))
            for idx, cal in enumerate(calendars):
                logger.debug("  [%d] %s", idx, cal.name)
            
            # Select calendar based on configuration
            if self.calendar_name:
                # Try to find calendar by name
                for cal in calendars:
                    if cal.name == self.calendar_name:
                        self.calendar = cal
                        logger.info(f"Connected to calendar: '{self.calendar.name}'")
                        return True
                
                # Calendar not found
                self.last_error = "未找到配置的目标日历，请在设置中刷新并重新选择日历。"
                logger.error(f"Calendar '{self.calendar_name}' not found!")
                logger.debug("Available calendars: %s", [cal.name for cal in calendars])
                return False
            else:
                # Use first calendar if no name specified
                self.calendar = calendars[0]
                logger.info(f"Connected to default calendar: '{self.calendar.name}'")
                return True
                
        except Exception as e:
            self.last_error = "读取 CalDAV 日历信息失败，请在设置中测试连接；详细原因见日志。"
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
                logger.debug("Added CANCELLED event to CalDAV: %s", outlook_event.subject)
                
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
                logger.debug("Added event to CalDAV: %s", outlook_event.subject)
            
            # Prefer raw iCalendar data. caldav 2+ no longer installs vobject
            # by default, so accessing ``instance`` emits a critical error.
            try:
                import re
                match = re.search(r'^UID:(.*)$', new_event.data, re.MULTILINE)
                if match:
                    return match.group(1).strip()
                logger.error("Could not find UID in the created event.")
                return None
            except Exception as e:
                logger.error(f"Could not read UID from the created event: {e}")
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
                logger.debug(
                    "Updated event (delete+create): %s, new UID: %s",
                    outlook_event.subject,
                    new_uid,
                )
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
                logger.debug("Deleted event %s from CalDAV", event_uid)
                return True
            else:
                logger.warning(f"Event {event_uid} not found for deletion")
                return False
        except Exception as e:
            logger.error(f"Error deleting event {event_uid}: {e}")
            return False
