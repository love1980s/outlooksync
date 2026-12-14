"""Back up and clear one explicitly named CalDAV calendar."""

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.app_paths import AppPaths
from src.caldav_client import CalDAVClient
from src.config_manager import ConfigManager


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--confirm-calendar", required=True)
    args = parser.parse_args()

    paths = AppPaths.discover()
    config = ConfigManager(paths).load()
    target = config["target"]
    configured_name = target.get("calendar_name")
    if not configured_name or args.confirm_calendar != configured_name:
        print("RESET_OK=false")
        print("ERROR=The confirmation name does not match the configured calendar")
        return 2

    client = CalDAVClient(
        target.get("caldav_url", ""),
        target.get("username", ""),
        target.get("password", ""),
        configured_name,
    )
    if not client.connect() or client.calendar.name != configured_name:
        print("RESET_OK=false")
        print("ERROR=Could not verify the exact target calendar")
        return 1

    events = list(client.calendar.events())
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_dir = paths.backup_dir / f"{configured_name}-{timestamp}"
    backup_dir.mkdir(parents=True, exist_ok=False)

    manifest = []
    for index, event in enumerate(events, start=1):
        raw = event.data
        data = raw.encode("utf-8") if isinstance(raw, str) else raw
        digest = hashlib.sha256(data).hexdigest()
        filename = f"{index:05d}-{digest[:12]}.ics"
        (backup_dir / filename).write_bytes(data)
        manifest.append({"file": filename, "sha256": digest})

    (backup_dir / "manifest.json").write_text(
        json.dumps(
            {
                "calendar": configured_name,
                "created_at": datetime.now().isoformat(),
                "event_count": len(events),
                "events": manifest,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    deleted = 0
    for event in events:
        event.delete()
        deleted += 1

    remaining = len(list(client.calendar.events()))
    print("RESET_OK=true")
    print(f"CALENDAR={configured_name}")
    print(f"BACKUP={backup_dir}")
    print(f"DELETED={deleted}")
    print(f"REMAINING={remaining}")
    return 0 if remaining == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
