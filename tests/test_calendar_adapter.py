from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from src.calendar_adapter import CalendarAdapter, _encode, _item_time

UTC = timezone.utc
START = datetime(2026, 9, 14, tzinfo=UTC)
END = START + timedelta(days=1)


def appointment(entry="one", start=START, end=END, recurring=False):
    return SimpleNamespace(
        Class=26, Parent=SimpleNamespace(StoreID="store", EntryID="calendar"),
        EntryID=entry, StartUTC=start, EndUTC=end, Subject="会议", Location="Room",
        AllDayEvent=False, IsRecurring=recurring, MeetingStatus=1,
        Body="Details", Organizer="Owner", ResponseStatus=3,
        LastModificationTime=START, Recipients=[],
    )


def adapter(items):
    result = CalendarAdapter()
    result.calendar = MagicMock(StoreID="store", EntryID="calendar")
    result.calendar.Items.Restrict.return_value = items
    result.namespace = MagicMock()
    return result


def query(reader, **kwargs):
    return reader.list_events(START.isoformat(), END.isoformat(), **kwargs)


def test_overlap_order_boundaries_and_no_body():
    reader = adapter([appointment("later", START + timedelta(hours=1)),
                      appointment("cross", START - timedelta(days=1)),
                      appointment("ends", START - timedelta(days=2), START),
                      appointment("starts", END, END + timedelta(hours=1))])
    result = query(reader)
    assert [e["subject"] for e in result["events"]] == ["会议", "会议"]
    assert result["events"][0]["start"] < result["events"][1]["start"]
    assert "body" not in result["events"][0]
    assert not result["incomplete"]
    reader.calendar.Items.Sort.assert_called_once_with("[Start]")
    assert reader.calendar.Items.IncludeRecurrences is True
    restriction = reader.calendar.Items.Restrict.call_args.args[0]
    assert "[Start] <" in restriction and "[End] >" in restriction


def test_empty_and_pagination_bound_to_query():
    assert query(adapter([]))["events"] == []
    reader = adapter([appointment("b"), appointment("a"), appointment("c")])
    first = query(reader, limit=1)
    second = query(reader, limit=2, cursor=first["next_cursor"])
    assert len(second["events"]) == 2 and second["next_cursor"] is None
    assert first["events"][0] not in second["events"]
    with pytest.raises(ValueError):
        reader.list_events(START.isoformat(), (END + timedelta(days=1)).isoformat(), cursor=first["next_cursor"])
    with pytest.raises(ValueError):
        query(reader, cursor="not-a-cursor")


@pytest.mark.parametrize("start,end", [("2026-09-14", END.isoformat()), (END.isoformat(), START.isoformat()), (START.isoformat(), (END + timedelta(days=366)).isoformat()), (12, END.isoformat())])
def test_invalid_range(start, end):
    with pytest.raises(ValueError):
        adapter([]).list_events(start, end)


@pytest.mark.parametrize("limit", [0, 201, True, "50"])
def test_invalid_limit(limit):
    with pytest.raises(ValueError):
        query(adapter([]), limit=limit)


def test_scan_limit_and_item_failure(monkeypatch):
    monkeypatch.setattr("src.calendar_adapter.MAX_SCAN", 2)
    result = query(adapter([object(), appointment(), appointment("unscanned")]))
    assert result["incomplete"] and len(result["warnings"]) == 2
    assert len(result["events"]) == 1


def test_rpc_item_failure_is_not_downgraded_to_warning():
    class BrokenAppointment:
        @property
        def Class(self):
            error = RuntimeError(-2147023174, "RPC server unavailable")
            error.hresult = -2147023174
            raise error

    with pytest.raises(RuntimeError, match="RPC server unavailable"):
        query(adapter([BrokenAppointment()]))


def test_query_failure_is_error():
    reader = adapter([])
    reader.calendar.Items.Restrict.side_effect = RuntimeError("offline")
    with pytest.raises(RuntimeError, match="offline"):
        query(reader)


def test_utc_fields_and_local_fallback():
    wrong_annotation = START.replace(tzinfo=timezone(timedelta(hours=8)))
    assert _item_time(SimpleNamespace(StartUTC=wrong_annotation), "Start") == START
    local = datetime(2026, 9, 14, 9)
    assert _item_time(SimpleNamespace(Start=local), "Start") == local.astimezone(UTC)


def test_all_day_and_details_optional_failure():
    item = appointment()
    item.AllDayEvent = True
    del item.Organizer
    reader = adapter([item])
    reader.namespace.GetItemFromID.return_value = item
    summary = query(reader)["events"][0]
    assert summary["all_day"] and summary["end"] == END.isoformat()
    detail = reader.get_event(summary["event_key"])
    assert detail["body"] == "Details" and detail["organizer"] is None
    assert detail["warnings"] == ["organizer_unreadable"]


def test_recurring_instance_not_master_and_deleted_or_moved():
    occurrence = appointment("series", START + timedelta(hours=2), END, True)
    occurrence.Parent = appointment("series", START - timedelta(days=30), START, True)
    reader = adapter([occurrence])
    key = query(reader)["events"][0]["event_key"]
    reader.namespace.GetItemFromID.return_value = appointment("series", START - timedelta(days=30), START, True)
    assert reader.get_event(key)["start"] == occurrence.StartUTC.isoformat()
    reader.calendar.Items.Restrict.return_value = []
    with pytest.raises(KeyError, match="changed"):
        reader.get_event(key)


def test_nonrecurring_moved_and_outside_calendar():
    item = appointment()
    reader = adapter([item])
    reader.namespace.GetItemFromID.return_value = item
    key = query(reader)["events"][0]["event_key"]
    item.StartUTC += timedelta(hours=1)
    with pytest.raises(KeyError):
        reader.get_event(key)
    item.Parent.EntryID = "other"
    with pytest.raises(ValueError, match="outside"):
        reader.get_event(key)
    item.Parent.EntryID = "calendar"
    item.Class = 43
    with pytest.raises(ValueError, match="appointment"):
        reader.get_event(key)


@pytest.mark.parametrize("key", ["invalid", _encode({"v": 1}), _encode({"v": 1, "store_id": "other", "entry_id": "one", "start": START.isoformat()})])
def test_invalid_or_foreign_keys(key):
    reader = adapter([])
    with pytest.raises(ValueError):
        reader.get_event(key)
    reader.namespace.GetItemFromID.assert_not_called()


def test_service_calendar_routing_and_unknown_method():
    from src.mail_service import MailService
    worker = MagicMock()
    storage = MagicMock()
    service = MailService(worker, storage, MagicMock())
    for method in ("calendar_list_events", "calendar_get_event"):
        service.dispatch(method, {"sample": "value"})
        worker.call.assert_called_with(method, {"sample": "value"})
    assert not storage.mock_calls
    with pytest.raises(KeyError):
        service.dispatch("calendar_delete", {})
