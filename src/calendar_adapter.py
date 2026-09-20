"""Read-only default-calendar access. All COM objects stay in the worker."""
from __future__ import annotations

import base64
import json
from datetime import datetime, timedelta, timezone
from itertools import islice

import win32com.client

from .com_resilience import is_recoverable_com_error

UTC = timezone.utc
MAX_SCAN = 10_000


def _time(value: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError("time must be an ISO 8601 string with timezone")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("invalid ISO 8601 time") from exc
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError("time must include a timezone")
    return result.astimezone(UTC)


def _encode(value: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(value, sort_keys=True).encode()).decode().rstrip("=")


def _decode(value: str) -> dict:
    try:
        if not isinstance(value, str) or len(value) > 16384:
            raise ValueError()
        result = json.loads(base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True))
        if not isinstance(result, dict) or result.get("v") != 1:
            raise ValueError()
        return result
    except Exception as exc:
        raise ValueError("invalid calendar key or cursor") from exc


def _item_time(item, name: str) -> datetime:
    try:
        value = getattr(item, name + "UTC")
        # COM DATE contains wall-clock fields; UTC properties explicitly define
        # those fields as UTC, irrespective of pywin32's attached tzinfo.
        return value.replace(tzinfo=UTC)
    except Exception:
        return getattr(item, name).replace(tzinfo=None).astimezone(UTC)


class CalendarAdapter:
    def __init__(self, profile_name: str = ""):
        self.profile_name = profile_name
        self.namespace = None
        self.calendar = None

    def connect(self):
        if self.calendar is not None:
            return
        application = win32com.client.Dispatch("Outlook.Application")
        namespace = application.GetNamespace("MAPI")
        if self.profile_name:
            namespace.Logon(self.profile_name)
        calendar = namespace.GetDefaultFolder(9)
        self.namespace, self.calendar = namespace, calendar

    def _items(self, start, end):
        items = self.calendar.Items
        items.Sort("[Start]")
        items.IncludeRecurrences = True
        # Jet filters use local time and minute precision. Widen the filter,
        # then enforce exact UTC overlap in Python.
        lower = (start - timedelta(minutes=1)).astimezone().strftime("%m/%d/%Y %I:%M %p")
        upper = (end + timedelta(minutes=1)).astimezone().strftime("%m/%d/%Y %I:%M %p")
        return items.Restrict(f"[Start] < '{upper}' AND [End] > '{lower}'")

    def _check_item(self, item):
        if int(item.Class) != 26:
            raise ValueError("not an Outlook appointment")
        parent = item.Parent
        # Expanded occurrences can be parented by their series master.
        if int(getattr(parent, "Class", 2)) == 26:
            parent = parent.Parent
        if (str(parent.StoreID), str(parent.EntryID)) != (str(self.calendar.StoreID), str(self.calendar.EntryID)):
            raise ValueError("event is outside the default calendar")

    def _summary(self, item):
        self._check_item(item)
        start, end = _item_time(item, "Start"), _item_time(item, "End")
        entry = str(item.EntryID)
        if not entry or end < start:
            raise ValueError("invalid appointment identity or time")
        return {
            "event_key": _encode({"v": 1, "store_id": str(self.calendar.StoreID), "entry_id": entry, "start": start.isoformat()}),
            "subject": str(item.Subject), "start": start.isoformat(), "end": end.isoformat(),
            "location": str(item.Location), "all_day": bool(item.AllDayEvent),
            "is_recurring": bool(item.IsRecurring), "meeting_status": int(item.MeetingStatus),
        }

    def list_events(self, start: str, end: str, limit: int = 50, cursor: str | None = None):
        start_dt, end_dt = _time(start), _time(end)
        if not timedelta(0) < end_dt - start_dt <= timedelta(days=366):
            raise ValueError("query range must be positive and at most 366 days")
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        self.connect()
        binding = {"v": 1, "start": start_dt.isoformat(), "end": end_dt.isoformat(), "store": str(self.calendar.StoreID), "folder": str(self.calendar.EntryID)}
        offset = 0
        if cursor is not None:
            decoded = _decode(cursor)
            offset = decoded.pop("offset", None)
            if decoded != binding or type(offset) is not int or not 0 <= offset <= MAX_SCAN:
                raise ValueError("cursor does not match this calendar query")
        events, warnings = [], []
        scanned = 0
        for item in islice(self._items(start_dt, end_dt), MAX_SCAN):
            scanned += 1
            try:
                event = self._summary(item)
                if _time(event["start"]) < end_dt and _time(event["end"]) > start_dt:
                    events.append(event)
            except Exception as exc:
                if is_recoverable_com_error(exc):
                    raise
                warnings.append("appointment_unreadable")
        if scanned == MAX_SCAN:
            warnings.append("scan_limit_reached; narrow the query range")
        events.sort(key=lambda event: (event["start"], event["event_key"]))
        next_offset = offset + limit
        return {"events": events[offset:next_offset],
                "next_cursor": _encode({**binding, "offset": next_offset}) if next_offset < len(events) else None,
                "incomplete": bool(warnings), "warnings": sorted(set(warnings))}

    def get_event(self, event_key: str):
        key = _decode(event_key)
        if set(key) != {"v", "store_id", "entry_id", "start"} or not all(isinstance(key[k], str) and key[k] for k in ("store_id", "entry_id", "start")):
            raise ValueError("invalid event key")
        start = _time(key["start"])
        self.connect()
        if key["store_id"] != str(self.calendar.StoreID):
            raise ValueError("event is outside the default calendar")
        try:
            item = self.namespace.GetItemFromID(key["entry_id"], key["store_id"])
        except Exception as exc:
            raise KeyError("event unavailable or changed; query the calendar again") from exc
        self._check_item(item)
        if item.IsRecurring:
            match = None
            scanned = 0
            for candidate in islice(self._items(start - timedelta(minutes=1), start + timedelta(minutes=1)), MAX_SCAN):
                scanned += 1
                if str(candidate.EntryID) == key["entry_id"] and _item_time(candidate, "Start") == start:
                    match = candidate
                    break
            if match is None:
                if scanned == MAX_SCAN:
                    raise RuntimeError("instance lookup scan limit reached")
                raise KeyError("event unavailable or changed; query the calendar again")
            item = match
        result = self._summary(item)
        if _time(result["start"]) != start:
            raise KeyError("event unavailable or changed; query the calendar again")
        warnings = []
        def optional(name, read):
            try:
                result[name] = read()
            except Exception:
                result[name] = None
                warnings.append(name + "_unreadable")
        optional("body", lambda: str(item.Body))
        optional("organizer", lambda: str(item.Organizer))
        optional("response_status", lambda: int(item.ResponseStatus))
        optional("last_modified", lambda: item.LastModificationTime.replace(tzinfo=None).astimezone(UTC).isoformat())
        optional("attendees", lambda: [{"name": str(r.Name), "address": str(r.Address), "type": int(r.Type), "response_status": int(r.MeetingResponseStatus)} for r in item.Recipients])
        result["warnings"] = warnings
        return result
