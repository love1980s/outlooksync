import logging
import time
import hashlib
from datetime import datetime, timedelta
from urllib.parse import quote
from .app_paths import AppPaths
from .outlook_reader import OutlookReader
from .caldav_client import CalDAVClient
from .event_mapper import EventMapper
from .models import SyncResult
from .storage import Storage

logger = logging.getLogger(__name__)

class SyncEngine:
    def __init__(
        self,
        config,
        paths: AppPaths | None = None,
        storage: Storage | None = None,
    ):
        self.config = config
        self.paths = paths or AppPaths.discover()
        self.paths.ensure()
        sync_config = config.get("sync", {}) or {}
        self.storage = storage or Storage(
            self.paths.database_file,
            sync_history_days=sync_config.get("history_retention_days", 90),
        )
        self.outlook = OutlookReader(config['outlook']['profile_name'])
        
        target_config = config.get('target', {})
        provider = target_config.get('provider', 'generic')
        
        username = target_config.get('username', '')
        password = target_config.get('password', '')
        url = target_config.get('caldav_url', '')
        calendar_name = target_config.get('calendar_name', None)  # Get calendar name from config

        # Auto-configure Google URL if missing
        if provider == 'google' and not url and username:
            calendar_id = quote(username, safe="")
            url = (
                "https://apidata.googleusercontent.com/caldav/v2/"
                f"{calendar_id}/events"
            )
            logger.debug("Auto-configured Google CalDAV URL: %s", url)

        timeout = int(target_config.get("timeout_seconds", 60))
        self.caldav = CalDAVClient(
            url, username, password, calendar_name, timeout=timeout
        )

        legacy_state = next(
            (path for path in self.paths.legacy_state_candidates() if path.exists()),
            None,
        )
        self.mapper = EventMapper(
            str(legacy_state) if legacy_state else None,
            storage=self.storage,
            backup_dir=self.paths.backup_dir,
        )

    def _calculate_event_hash(self, event) -> str:
        """Calculate a hash of the event content to detect changes."""
        # We include fields that we sync
        data = f"{event.subject}|{event.start}|{event.end}|{event.location}|{event.body}"
        return hashlib.md5(data.encode('utf-8')).hexdigest()

    def run_sync(self):
        result = SyncResult()
        started = time.monotonic()
        logger.info("Starting sync cycle")
        
        days_past = self.config['outlook']['sync_days_past']
        days_future = self.config['outlook']['sync_days_future']
        
        if not self.caldav.connect():
            message = getattr(self.caldav, "last_error", "") or "CalDAV 连接失败，请在设置中测试连接。"
            logger.error(message)
            result.add_error(message)
            return self._finish(
                result, "failed", elapsed_seconds=time.monotonic() - started
            )

        # 1. Get Outlook events
        outlook_events = self.outlook.get_events(days_past, days_future)
        if outlook_events is None:
            message = (
                "Failed to get Outlook events. Aborting sync to prevent data loss."
            )
            logger.error(message)
            result.add_error(message)
            return self._finish(
                result, "failed", elapsed_seconds=time.monotonic() - started
            )

        if not outlook_events and self.mapper.mapping:
            message = (
                "Outlook returned zero events while existing mappings are present. "
                "Aborting sync to prevent accidental mass deletion."
            )
            logger.error(message)
            result.add_error(message)
            return self._finish(
                result, "failed", elapsed_seconds=time.monotonic() - started
            )
            
        current_outlook_ids = set()

        # 1b. Get Google events (for heuristic matching and deletion)
        now = datetime.now()
        start_date = now - timedelta(days=days_past)
        end_date = now + timedelta(days=days_future)
        try:
            google_events_in_window = self.caldav.get_events(start_date, end_date)
        except Exception as e:
            message = f"Failed to fetch target events: {e}"
            logger.error(message)
            result.add_error(message)
            return self._finish(
                result, "failed", elapsed_seconds=time.monotonic() - started
            )

        logger.info(
            "Loaded %d Outlook event(s) and %d target event(s)",
            len(outlook_events),
            len(google_events_in_window),
        )

        # Build heuristic index using REGEX (avoid vobject parsing)
        # We extract UID, SUMMARY, DTSTART directly from raw iCalendar data
        google_event_index = []
        for ge in google_events_in_window:
            try:
                import re
                from dateutil import parser as date_parser
                
                # Extract UID
                uid_match = re.search(r'UID:(.*?)[\r\n]', ge.data)
                if not uid_match:
                    continue
                g_uid = uid_match.group(1).strip()
                
                # Extract SUMMARY
                summary_match = re.search(r'SUMMARY:(.*?)[\r\n]', ge.data, re.DOTALL)
                g_subject = summary_match.group(1).strip() if summary_match else ""
                
                # Extract DTSTART (might have TZID parameter)
                # Examples:
                # DTSTART;TZID="GMT 标准时间":20251121T090000
                # DTSTART:20251121T090000Z
                dtstart_match = re.search(r'DTSTART[^:]*:(.*?)[\r\n]', ge.data)
                if not dtstart_match:
                    continue
                    
                dtstart_str = dtstart_match.group(1).strip()
                
                # Try to parse the datetime
                # Remove timezone info for naive comparison
                # Format: 20251121T090000 or 20251121T090000Z
                try:
                    if 'T' in dtstart_str:
                        # Parse iCalendar datetime format
                        dtstart_str_clean = dtstart_str.replace('Z', '')
                        g_start = datetime.strptime(dtstart_str_clean, '%Y%m%dT%H%M%S')
                    else:
                        # Date only
                        g_start = datetime.strptime(dtstart_str, '%Y%m%d')
                except:
                    logger.warning(f"Could not parse dtstart: {dtstart_str}")
                    continue

                google_event_index.append({
                    'event': ge,
                    'subject': g_subject,
                    'start': g_start,
                    'uid': g_uid
                })
            except Exception as e:
                logger.warning(f"Skipping Google event for heuristic due to parse error: {e}")
                continue

        # 2. Process Sync (Create/Update)
        for o_event in outlook_events:
            # Use EntryID as the stable ID for Outlook events
            o_id = o_event.entry_id
            current_outlook_ids.add(o_id)
            
            o_hash = self._calculate_event_hash(o_event)
            mapping = self.mapper.get_mapping(o_id)

            if mapping:
                # Event is already mapped, check if it needs update
                google_uid = mapping['google_uid']
                stored_hash = mapping.get('subject_hash')

                if o_hash != stored_hash:
                    logger.debug("Updating event: %s", o_event.subject)
                    new_uid = self.caldav.update_event(google_uid, o_event)
                    if new_uid:
                        # Update succeeded, but UID might have changed (delete+create)
                        self.mapper.add_mapping(o_id, new_uid, o_hash)
                        result.updated += 1
                    else:
                        result.add_error(f"Failed to update event: {o_event.subject}")
                else:
                    result.skipped += 1
            else:
                # New event (or not yet mapped)
                # Heuristic Check: Do we have an orphaned event in Google?
                adopted = False
                for i, g_item in enumerate(google_event_index):
                    g_subject = g_item['subject']
                    g_start = g_item['start']
                    
                    # Compare Subject
                    if g_subject != o_event.subject:
                        continue
                        
                    # Compare Start Time (Fuzzy match for timezones)
                    # Normalize both to naive or aware
                    o_start = o_event.start
                    
                    # Simple check: if diff < 60 seconds
                    try:
                        # Handle timezone mismatch
                        if isinstance(g_start, datetime) and isinstance(o_start, datetime):
                            if g_start.tzinfo and not o_start.tzinfo:
                                o_start = o_start.replace(tzinfo=g_start.tzinfo) # Force match
                            elif not g_start.tzinfo and o_start.tzinfo:
                                g_start = g_start.replace(tzinfo=o_start.tzinfo)
                            
                            diff = abs((g_start - o_start).total_seconds())
                            if diff < 60:
                                # MATCH FOUND!
                                logger.debug("Adopting orphaned event: %s", o_event.subject)
                                g_uid = g_item['uid']
                                self.mapper.add_mapping(o_id, g_uid, o_hash)
                                
                                # Remove from index so we don't adopt it again
                                google_event_index.pop(i)
                                adopted = True
                                result.skipped += 1
                                break
                    except Exception as e:
                        logger.warning(f"Date comparison failed: {e}")
                        continue
                
                if not adopted:
                    logger.debug("Creating new event: %s", o_event.subject)
                    new_uid = self.caldav.add_event(o_event)
                    if new_uid:
                        self.mapper.add_mapping(o_id, new_uid, o_hash)
                        result.created += 1
                    else:
                        result.add_error(f"Failed to create event: {o_event.subject}")

        # 3. Process Deletions
        # Check for events in our mapping that are NO LONGER in Outlook
        
        # Reverse lookup map: Google UID -> Outlook ID
        google_uid_to_outlook_id = {v['google_uid']: k for k, v in self.mapper.mapping.items()}
        
        # We reuse the google_events_in_window fetched earlier
        # But wait, we modified google_event_index, not the original list?
        # Actually we need the original list for deletions check.
        
        for g_event in google_events_in_window:
            try:
                # Read from raw iCalendar data to avoid requiring vobject.
                import re
                match = re.search(r'UID:(.*?)[\r\n]', g_event.data)
                if match:
                    g_uid = match.group(1).strip()
                else:
                    continue

                if g_uid in google_uid_to_outlook_id:
                    o_id = google_uid_to_outlook_id[g_uid]
                    
                    if o_id not in current_outlook_ids:
                        logger.debug(
                            "Deleting target event no longer found in Outlook: %s",
                            g_uid,
                        )
                        if self.caldav.delete_event(g_uid):
                            self.mapper.remove_mapping(o_id)
                            result.deleted += 1
                        else:
                            result.add_error(
                                f"Failed to delete target event: {g_uid}"
                            )
            except Exception as e:
                logger.warning(f"Error checking event for deletion: {e}")
                result.add_error(f"Error checking target event for deletion: {e}")

        return self._finish(
            result, elapsed_seconds=time.monotonic() - started
        )

    def _finish(
        self,
        result: SyncResult,
        status: str | None = None,
        elapsed_seconds: float | None = None,
    ) -> SyncResult:
        result.finish(status)
        self.storage.record_sync_result(result)
        elapsed = elapsed_seconds if elapsed_seconds is not None else 0.0
        logger.info(
            "Sync finished: status=%s created=%d updated=%d deleted=%d "
            "skipped=%d failed=%d elapsed=%.2fs",
            result.status,
            result.created,
            result.updated,
            result.deleted,
            result.skipped,
            result.failed,
            elapsed,
        )
        return result

    def run_loop(self):
        interval = self.config['sync']['interval_minutes']
        while True:
            try:
                self.run_sync()
            except Exception as e:
                logger.error(f"Error in sync loop: {e}")
            
            logger.info(f"Sleeping for {interval} minutes...")
            time.sleep(interval * 60)
