"""Non-sensitive parameter summarization and read/write classification for audit logs."""
from __future__ import annotations

from typing import Any


WRITE_METHODS = frozenset({"mail_plan_actions"})


def classify_access_kind(method: str) -> str:
    return "write" if method in WRITE_METHODS else "read"


def _clip(value: Any, limit: int = 40) -> str:
    text = str(value or "").replace("\r", " ").replace("\n", " ").strip()
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def summarize_params(method: str, params: dict[str, Any] | None) -> str:
    payload = params if isinstance(params, dict) else {}
    if method == "mail_list_folders":
        return "list folders"
    if method == "mail_search":
        parts = []
        if payload.get("days") is not None:
            parts.append(f"days={payload['days']}")
        if payload.get("unread") is not None:
            parts.append(f"unread={bool(payload['unread'])}")
        if payload.get("has_attachments") is not None:
            parts.append(f"has_attachments={bool(payload['has_attachments'])}")
        if payload.get("sender"):
            parts.append(f"sender={_clip(payload['sender'], 32)}")
        if payload.get("text"):
            parts.append(f"text_len={len(str(payload['text']))}")
        if payload.get("categories"):
            parts.append(f"categories={len(payload['categories'])}")
        if payload.get("limit") is not None:
            parts.append(f"limit={payload['limit']}")
        if payload.get("cursor") is not None:
            parts.append(f"cursor={payload['cursor']}")
        return ", ".join(parts) if parts else "default (Inbox, 30d)"
    if method in {"mail_get_message", "mail_list_attachments"}:
        return "by message_key"
    if method == "mail_export_attachment":
        attachment_id = payload.get("attachment_id")
        return f"attachment_id={attachment_id}" if attachment_id is not None else "attachment"
    if method == "mail_plan_actions":
        actions = payload.get("actions")
        if isinstance(actions, list):
            types = sorted({str(item.get("type", "?")) for item in actions if isinstance(item, dict)})
            return f"count={len(actions)} types=[{', '.join(types)}]"
        return "count=0"
    if method == "mail_get_action_status":
        batch_id = _clip(payload.get("batch_id", ""), 24)
        return f"batch_id={batch_id}" if batch_id else "batch_id"
    if method == "calendar_list_events":
        start = _clip(payload.get("start", ""), 25)
        end = _clip(payload.get("end", ""), 25)
        parts = [f"{start}..{end}"]
        if payload.get("limit") is not None:
            parts.append(f"limit={payload['limit']}")
        if payload.get("cursor"):
            parts.append("cursor=yes")
        return ", ".join(parts)
    if method == "calendar_get_event":
        return "by event_key"
    if not payload:
        return "-"
    return "keys=[" + ", ".join(sorted(str(k) for k in payload.keys())) + "]"
