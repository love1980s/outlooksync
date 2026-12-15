from __future__ import annotations

import base64
import ctypes
import json
from pathlib import Path
from typing import Any, Iterable


MAIL_ITEM_CLASS = 43
FOLDER_SENT_MAIL = 5
FOLDER_INBOX = 6
LOCALE_USER_DEFAULT = 0x0400
LOCALE_SLIST = 0x0000000C

SYSTEM_CATEGORY_COLORS = {
    "AI - Action Required": 1,
    "AI - Waiting on Others": 4,
    "AI - Focus": 23,
    "AI - Wrong Classification": 9,
}
AUTO_CATEGORY_NAMES = frozenset(
    {
        "AI - Action Required",
        "AI - Waiting on Others",
        "AI - Focus",
    }
)
USER_FEEDBACK_CATEGORY = "AI - Wrong Classification"


def encode_message_key(entry_id: str, store_id: str) -> str:
    payload = json.dumps(
        {"entry_id": entry_id, "store_id": store_id},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def decode_message_key(message_key: str) -> tuple[str, str]:
    if not isinstance(message_key, str) or not message_key:
        raise ValueError("message_key must be a non-empty string")
    padding = "=" * (-len(message_key) % 4)
    try:
        raw = base64.urlsafe_b64decode((message_key + padding).encode("ascii"))
        value = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise ValueError("message_key is not a valid opaque Outlook key") from exc
    if not isinstance(value, dict) or set(value) != {"entry_id", "store_id"}:
        raise ValueError("message_key has an invalid payload")
    entry_id = value["entry_id"]
    store_id = value["store_id"]
    if not isinstance(entry_id, str) or not entry_id:
        raise ValueError("message_key entry_id is invalid")
    if not isinstance(store_id, str) or not store_id:
        raise ValueError("message_key store_id is invalid")
    return entry_id, store_id


def category_delimiter() -> str:
    try:
        buffer = ctypes.create_unicode_buffer(8)
        length = ctypes.windll.kernel32.GetLocaleInfoW(  # type: ignore[attr-defined]
            LOCALE_USER_DEFAULT,
            LOCALE_SLIST,
            buffer,
            len(buffer),
        )
        if length > 1 and buffer.value:
            return buffer.value
    except Exception:
        pass
    return ","


def parse_categories(value: Any, delimiter: str | None = None) -> list[str]:
    text = str(value or "").strip()
    if not text:
        return []
    separator = delimiter or category_delimiter()
    return [part.strip() for part in text.split(separator) if part.strip()]


def serialize_categories(values: Iterable[str], delimiter: str | None = None) -> str:
    separator = delimiter or category_delimiter()
    result: list[str] = []
    seen: set[str] = set()
    for raw in values:
        value = str(raw).strip()
        key = value.casefold()
        if value and key not in seen:
            result.append(value)
            seen.add(key)
    return separator.join(result)


def category_sets_equal(left: Iterable[str], right: Iterable[str]) -> bool:
    return {str(value).strip().casefold() for value in left if str(value).strip()} == {
        str(value).strip().casefold() for value in right if str(value).strip()
    }


def proposed_categories(current: Iterable[str], proposed: str) -> list[str]:
    if proposed not in AUTO_CATEGORY_NAMES:
        raise ValueError(f"Unsupported automatic category: {proposed}")
    automatic = {value.casefold() for value in AUTO_CATEGORY_NAMES}
    preserved = [value for value in current if value.casefold() not in automatic]
    return [*preserved, proposed]


def load_json_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain one JSON object")
    return value


def ensure_master_category(namespace: Any, name: str) -> None:
    if name not in SYSTEM_CATEGORY_COLORS:
        raise ValueError(f"Unsupported category: {name}")
    categories = namespace.Categories
    try:
        existing = categories.Item(name)
        if existing is not None:
            return
    except Exception:
        pass
    categories.Add(name, SYSTEM_CATEGORY_COLORS[name])


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
