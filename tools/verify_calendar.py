"""Read-only Outlook smoke test; prints counts/error types, never event content."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from itertools import islice
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    import pythoncom
    from src.calendar_adapter import CalendarAdapter

    pythoncom.CoInitialize()
    try:
        adapter = CalendarAdapter()
        adapter.connect()
        start = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
        report = {}
        for days in (1, 7):
            end = start + timedelta(days=days)
            result = adapter.list_events(start.isoformat(), end.isoformat())
            failures = {}
            for item in islice(adapter._items(start, end), 10000):
                try:
                    adapter._summary(item)
                except Exception as exc:
                    error = type(exc).__name__ + ": " + str(exc)
                    failures[error] = failures.get(error, 0) + 1
            details = [adapter.get_event(event["event_key"]) for event in result["events"]]
            report[str(days)] = {
                "events": len(result["events"]), "incomplete": result["incomplete"],
                "failures": failures, "details": len(details),
                "recurring": sum(e["is_recurring"] for e in details),
                "all_day": sum(e["all_day"] for e in details),
            }
        print(json.dumps(report, ensure_ascii=True))
    finally:
        pythoncom.CoUninitialize()


if __name__ == "__main__":
    main()
