"""Read-only audit of the next sync cycle. Never writes or deletes events."""

import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.app_paths import AppPaths
from src.caldav_client import CalDAVClient
from src.config_manager import ConfigManager
from src.event_mapper import EventMapper
from src.outlook_reader import OutlookReader
from src.storage import Storage
from src.sync_engine import SyncEngine


def event_uid(event) -> str | None:
    match = re.search(r"UID:(.*?)[\r\n]", event.data)
    return match.group(1).strip() if match else None


def main() -> int:
    paths = AppPaths.discover()
    config = ConfigManager(paths).load()
    outlook_config = config["outlook"]
    target = config["target"]

    outlook = OutlookReader(outlook_config.get("profile_name", ""))
    outlook_events = outlook.get_events(
        outlook_config["sync_days_past"], outlook_config["sync_days_future"]
    )
    if outlook_events is None:
        print("AUDIT_OK=false")
        print("ERROR=Outlook read failed")
        return 1

    caldav = CalDAVClient(
        target.get("caldav_url", ""),
        target.get("username", ""),
        target.get("password", ""),
        target.get("calendar_name"),
    )
    if not caldav.connect():
        print("AUDIT_OK=false")
        print("ERROR=CalDAV connection failed")
        return 1

    now = datetime.now()
    remote_events = caldav.get_events(
        now - timedelta(days=outlook_config["sync_days_past"]),
        now + timedelta(days=outlook_config["sync_days_future"]),
    )
    remote_uids = {uid for item in remote_events if (uid := event_uid(item))}

    legacy_state = next(
        (path for path in paths.legacy_state_candidates() if path.exists()), None
    )
    mapper = EventMapper(
        str(legacy_state) if legacy_state else None,
        storage=Storage(paths.database_file),
        backup_dir=paths.backup_dir,
    )
    outlook_ids = {event.entry_id for event in outlook_events}
    engine = object.__new__(SyncEngine)

    creates = 0
    updates = 0
    unchanged = 0
    for event in outlook_events:
        mapping = mapper.get_mapping(event.entry_id)
        if not mapping:
            creates += 1
        elif engine._calculate_event_hash(event) != mapping.get("subject_hash"):
            updates += 1
        else:
            unchanged += 1

    deletes = sum(
        1
        for outlook_id, mapping in mapper.mapping.items()
        if outlook_id not in outlook_ids and mapping.get("google_uid") in remote_uids
    )

    print("AUDIT_OK=true")
    print(f"OUTLOOK_EVENTS={len(outlook_events)}")
    print(f"REMOTE_EVENTS={len(remote_events)}")
    print(f"MAPPINGS={len(mapper.mapping)}")
    print(f"WOULD_CREATE={creates}")
    print(f"WOULD_UPDATE={updates}")
    print(f"WOULD_DELETE={deletes}")
    print(f"UNCHANGED={unchanged}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
