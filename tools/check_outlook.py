"""Read-only health check for the classic Outlook COM integration."""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.outlook_reader import OutlookReader


def main() -> int:
    reader = OutlookReader()
    events = reader.get_events(days_past=7, days_future=30)

    if events is None:
        print("COM_OK=false")
        return 1

    calendar_name = reader.calendar.Name if reader.calendar else ""
    print("COM_OK=true")
    print(f"CALENDAR={calendar_name}")
    print(f"EVENT_COUNT={len(events)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
