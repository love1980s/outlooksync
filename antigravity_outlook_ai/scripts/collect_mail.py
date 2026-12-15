from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

import win32com.client

from outlook_common import (
    FOLDER_INBOX,
    FOLDER_SENT_MAIL,
    MAIL_ITEM_CLASS,
    category_delimiter,
    encode_message_key,
    load_json_object,
    parse_categories,
    write_json,
)


INTERNET_MESSAGE_ID_DASL = (
    "http://schemas.microsoft.com/mapi/proptag/0x1035001E"
)


@dataclass(frozen=True)
class FolderTarget:
    folder: Any
    path: str
    context_role: str
    tag_writable: bool
    time_property: str


def local_datetime(value: Any) -> datetime:
    return datetime(
        value.year,
        value.month,
        value.day,
        value.hour,
        value.minute,
        value.second,
    )


def analysis_window(
    days: int, now: datetime, *, hours: int = 0
) -> tuple[datetime, datetime]:
    delta = timedelta(hours=hours) if hours > 0 else timedelta(days=days)
    return (now - delta).replace(microsecond=0), now.replace(microsecond=0)


def internet_message_id(item: Any) -> str:
    try:
        value = item.PropertyAccessor.GetProperty(INTERNET_MESSAGE_ID_DASL)
    except Exception:
        return ""
    return str(value or "").strip()


def sender_email(item: Any) -> str:
    value = str(getattr(item, "SenderEmailAddress", "") or "")
    if str(getattr(item, "SenderEmailType", "")).upper() != "EX":
        return value
    try:
        exchange_user = item.Sender.GetExchangeUser()
        smtp = str(getattr(exchange_user, "PrimarySmtpAddress", "") or "")
        return smtp or value
    except Exception:
        return value


TOPIC_PREFIX_RE = re.compile(
    r"^(?:re|fw|fwd|回复|答复|转发)\s*[:：]\s*",
    re.IGNORECASE,
)
INVISIBLE_CHARS_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\u034f\u2007\ufeff]+")
SAFELINK_RE = re.compile(
    r"<?https?://[^\s>]*safelinks\.protection\.outlook\.com[^\s>]*>?",
    re.IGNORECASE,
)
MAILTO_RE = re.compile(r"<mailto:[^>]+>", re.IGNORECASE)
LONG_URL_RE = re.compile(r"<?https?://[^\s>]{80,}>?", re.IGNORECASE)
QUOTE_DIVIDER_RE = re.compile(
    r"(?:^_{10,}\s*$|^(?:发件人|From)\s*[:：]\s*.+\n(?:发送时间|Sent)\s*[:：])",
    re.MULTILINE,
)


def normalize_topic(subject_or_topic: str) -> str:
    text = str(subject_or_topic or "").strip()
    while True:
        updated = TOPIC_PREFIX_RE.sub("", text, count=1).strip()
        if updated == text:
            break
        text = updated
    return text.casefold()


def has_ai_category(categories: Iterable[str]) -> bool:
    return any(
        str(category or "").strip().casefold().startswith("ai - ")
        for category in categories
    )


def clean_body(value: Any, limit: int) -> tuple[str, bool]:
    body = str(value or "").replace("\x00", "").strip()
    if len(body) <= limit:
        return body, False
    return body[:limit], True


def clean_compact_body(value: Any, limit: int = 1500) -> tuple[str, bool]:
    text = str(value or "").replace("\x00", "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = INVISIBLE_CHARS_RE.sub("", text)
    text = SAFELINK_RE.sub("[link]", text)
    text = MAILTO_RE.sub("", text)
    text = LONG_URL_RE.sub("[url]", text)

    match = QUOTE_DIVIDER_RE.search(text)
    if match:
        head = text[: match.start()].strip()
        if len(re.sub(r"\s+", "", head)) >= 200:
            text = f"{head}\n...[quoted history omitted]"

    lines = [line.rstrip() for line in text.split("\n")]
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    if len(text) <= limit:
        return text, False
    return text[:limit], True


def load_processed_keys(state_path: Path | None) -> set[str]:
    if state_path is None or not state_path.is_file():
        return set()
    try:
        data = json.loads(state_path.read_text(encoding="utf-8-sig"))
    except Exception:
        return set()
    if not isinstance(data, dict):
        return set()
    raw_keys = data.get("processed_keys")
    if isinstance(raw_keys, dict):
        return {str(key) for key in raw_keys if key}
    if isinstance(raw_keys, list):
        return {str(key) for key in raw_keys if key}
    return set()


def _compact_message_entry(
    idx: int,
    message: dict[str, Any],
    *,
    role: str,
    body_limit: int,
) -> dict[str, Any]:
    body, body_truncated = clean_compact_body(message.get("body", ""), body_limit)
    return {
        "idx": idx,
        "role": role,
        "source_folder": message.get("source_folder", ""),
        "context_role": message.get("context_role", "mailbox"),
        "tag_writable": bool(message.get("tag_writable", False)),
        "subject": message.get("subject", ""),
        "sender_name": message.get("sender_name", ""),
        "sender_email": message.get("sender_email", ""),
        "to": message.get("to", ""),
        "cc": message.get("cc", ""),
        "received_at": message.get("received_at"),
        "sent_at": message.get("sent_at"),
        "unread": bool(message.get("unread", False)),
        "importance": int(message.get("importance", 1)),
        "categories": list(message.get("categories", [])),
        "conversation_topic": message.get("conversation_topic", ""),
        "body": body,
        "body_truncated": body_truncated,
    }


def build_compact_payload(
    mail_input: dict[str, Any],
    *,
    incremental: bool,
    force: bool,
    processed_keys: set[str],
    compact_body_chars: int = 1500,
) -> dict[str, Any]:
    messages = list(mail_input.get("messages", []))
    candidate_indices: set[int] = set()
    active_topics: set[str] = set()

    for idx, message in enumerate(messages):
        is_candidate = (
            message.get("tag_writable") is True
            and message.get("unread") is True
            and not has_ai_category(message.get("categories", []))
            and (force or message.get("message_key") not in processed_keys)
        )
        if is_candidate:
            candidate_indices.add(idx)
            topic = normalize_topic(
                str(message.get("conversation_topic") or message.get("subject") or "")
            )
            if topic:
                active_topics.add(topic)

    compact_messages: list[dict[str, Any]] = []
    existing_ai_tagged: list[dict[str, Any]] = []
    omitted_other = 0
    thread_context_count = 0

    if incremental:
        status = "HAS_NEW_MAIL" if candidate_indices else "NO_NEW_MAIL"
        for idx, message in enumerate(messages):
            if idx in candidate_indices:
                compact_messages.append(
                    _compact_message_entry(
                        idx,
                        message,
                        role="new_candidate",
                        body_limit=compact_body_chars,
                    )
                )
                continue

            topic = normalize_topic(
                str(message.get("conversation_topic") or message.get("subject") or "")
            )
            if topic and topic in active_topics:
                thread_context_count += 1
                ctx_limit = (
                    600
                    if message.get("context_role") == "sent_context"
                    else 300
                )
                compact_messages.append(
                    _compact_message_entry(
                        idx,
                        message,
                        role="thread_context",
                        body_limit=ctx_limit,
                    )
                )
                continue

            if has_ai_category(message.get("categories", [])):
                existing_ai_tagged.append(
                    {
                        "idx": idx,
                        "categories": list(message.get("categories", [])),
                        "subject": message.get("subject", ""),
                    }
                )
            else:
                omitted_other += 1
    else:
        status = "FULL_RUN"
        for idx, message in enumerate(messages):
            is_low_signal = (
                (
                    not bool(message.get("unread", False))
                    and message.get("context_role") == "mailbox"
                )
                or has_ai_category(message.get("categories", []))
            )
            limit = min(compact_body_chars, 400) if is_low_signal else compact_body_chars
            compact_messages.append(
                _compact_message_entry(
                    idx,
                    message,
                    role=str(message.get("context_role", "mailbox")),
                    body_limit=limit,
                )
            )

    coverage = mail_input.get("coverage", {})
    return {
        "schema_version": 1,
        "status": status,
        "incremental": incremental,
        "generated_at": mail_input.get("generated_at"),
        "window": mail_input.get("window", {}),
        "coverage_summary": {
            "folders_scanned": len(coverage.get("folders", [])),
            "scanned": coverage.get("scanned", 0),
            "matched": coverage.get("matched", len(messages)),
            "skipped": coverage.get("skipped", 0),
            "partial": coverage.get("partial", False),
            "warnings": coverage.get("warnings", []),
        },
        "counts": {
            "total_matched": len(messages),
            "new_candidates": len(candidate_indices),
            "thread_context": thread_context_count,
            "existing_ai_tagged": len(existing_ai_tagged),
            "omitted_other": omitted_other,
        },
        "messages": compact_messages,
        "existing_ai_tagged": existing_ai_tagged,
    }


def iter_subfolders(folder: Any, path: str) -> Iterable[tuple[Any, str]]:
    yield folder, path
    for index in range(1, int(folder.Folders.Count) + 1):
        child = folder.Folders.Item(index)
        yield from iter_subfolders(child, f"{path}/{child.Name}")


def resolve_child_path(root: Any, path_parts: list[str]) -> Any:
    folder = root
    for part in path_parts:
        if not isinstance(part, str) or not part.strip():
            raise ValueError(f"Invalid folder path component: {part!r}")
        folder = folder.Folders.Item(part)
    return folder


def normalized_path(path_parts: list[str]) -> str:
    return "/".join(path_parts)


def load_scope(path: Path) -> dict[str, Any]:
    value = load_json_object(path)
    if value.get("schema_version") != 1:
        raise ValueError("mail_scope.schema_version must be 1")
    for section in ("read_scope", "tag_write_scope"):
        if not isinstance(value.get(section), dict):
            raise ValueError(f"mail_scope.{section} must be an object")
    return value


def build_folder_targets(
    namespace: Any, scope: dict[str, Any]
) -> tuple[list[FolderTarget], list[str]]:
    warnings: list[str] = []
    read_scope = scope["read_scope"]
    write_scope = scope["tag_write_scope"]
    inbox = namespace.GetDefaultFolder(FOLDER_INBOX)
    mailbox_root = inbox.Parent
    writable_custom = {
        tuple(path) for path in write_scope.get("custom_folder_paths", [])
    }
    targets: list[FolderTarget] = []
    seen_folders: set[tuple[str, str]] = set()

    def add_tree(
        folder: Any,
        base_path: str,
        *,
        role: str,
        writable: bool,
        time_property: str,
    ) -> None:
        for current, path in iter_subfolders(folder, base_path):
            key = (str(current.StoreID), str(current.EntryID))
            if key in seen_folders:
                continue
            seen_folders.add(key)
            targets.append(
                FolderTarget(
                    folder=current,
                    path=path,
                    context_role=role,
                    tag_writable=writable,
                    time_property=time_property,
                )
            )

    if bool(read_scope.get("include_default_inbox_tree", False)):
        add_tree(
            inbox,
            str(inbox.Name),
            role="mailbox",
            writable=bool(write_scope.get("include_default_inbox_tree", False)),
            time_property="ReceivedTime",
        )

    for raw_path in read_scope.get("custom_folder_paths", []):
        path_parts = list(raw_path)
        label = normalized_path(path_parts)
        try:
            folder = resolve_child_path(mailbox_root, path_parts)
        except Exception as exc:
            warnings.append(f"Configured folder not found: {label} ({exc})")
            continue
        add_tree(
            folder,
            label,
            role="mailbox",
            writable=tuple(path_parts) in writable_custom,
            time_property="ReceivedTime",
        )

    if bool(read_scope.get("include_sent_items_context", False)):
        try:
            sent = namespace.GetDefaultFolder(FOLDER_SENT_MAIL)
            add_tree(
                sent,
                str(sent.Name),
                role="sent_context",
                writable=False,
                time_property="SentOn",
            )
        except Exception as exc:
            warnings.append(f"Sent Items unavailable: {exc}")

    return targets, warnings


def collect_folder(
    target: FolderTarget,
    *,
    start: datetime,
    end: datetime,
    max_scan: int,
    max_body_chars: int,
    delimiter: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    items = target.folder.Items
    items.Sort(f"[{target.time_property}]", True)
    messages: list[dict[str, Any]] = []
    scanned = 0
    skipped = 0
    warnings: list[str] = []
    item = items.GetFirst()

    while item is not None and scanned < max_scan:
        scanned += 1
        try:
            if int(getattr(item, "Class", 0)) != MAIL_ITEM_CLASS:
                item = items.GetNext()
                continue
            timestamp_value = getattr(item, target.time_property, None)
            if timestamp_value is None:
                item = items.GetNext()
                continue
            event_time = local_datetime(timestamp_value)
            if event_time < start:
                break
            if event_time > end:
                item = items.GetNext()
                continue

            body, body_truncated = clean_body(
                getattr(item, "Body", ""), max_body_chars
            )
            received_value = getattr(item, "ReceivedTime", None)
            sent_value = getattr(item, "SentOn", None)
            messages.append(
                {
                    "message_key": encode_message_key(
                        str(item.EntryID), str(target.folder.StoreID)
                    ),
                    "entry_id": str(item.EntryID),
                    "store_id": str(target.folder.StoreID),
                    "source_folder": target.path,
                    "context_role": target.context_role,
                    "tag_writable": target.tag_writable,
                    "subject": str(
                        getattr(item, "Subject", "") or "(无主题)"
                    ),
                    "sender_name": str(
                        getattr(item, "SenderName", "") or "未知发件人"
                    ),
                    "sender_email": sender_email(item),
                    "to": str(getattr(item, "To", "") or ""),
                    "cc": str(getattr(item, "CC", "") or ""),
                    "received_at": (
                        local_datetime(received_value).isoformat(timespec="seconds")
                        if received_value
                        else None
                    ),
                    "sent_at": (
                        local_datetime(sent_value).isoformat(timespec="seconds")
                        if sent_value
                        else None
                    ),
                    "unread": bool(getattr(item, "UnRead", False)),
                    "importance": int(getattr(item, "Importance", 1)),
                    "categories": parse_categories(
                        getattr(item, "Categories", ""), delimiter
                    ),
                    "conversation_topic": str(
                        getattr(item, "ConversationTopic", "") or ""
                    ),
                    "internet_message_id": internet_message_id(item),
                    "web_link": None,
                    "body": body,
                    "body_truncated": body_truncated,
                }
            )
        except Exception as exc:
            skipped += 1
            if len(warnings) < 5:
                warnings.append(f"Skipped item in {target.path}: {exc}")
        item = items.GetNext()

    if scanned >= max_scan and item is not None:
        warnings.append(
            f"Reached max_scan_per_folder={max_scan} in {target.path}"
        )
    return messages, {
        "folder": target.path,
        "context_role": target.context_role,
        "tag_writable": target.tag_writable,
        "scanned": scanned,
        "matched": len(messages),
        "skipped": skipped,
        "warnings": warnings,
    }


def collect_messages(
    *,
    days: int,
    hours: int = 0,
    scope_path: Path,
    max_scan_per_folder: int,
    max_messages: int,
    max_body_chars: int,
    now: datetime | None = None,
) -> dict[str, Any]:
    current = now or datetime.now()
    start, end = analysis_window(days, current, hours=hours)
    scope = load_scope(scope_path)
    outlook = win32com.client.Dispatch("Outlook.Application")
    namespace = outlook.GetNamespace("MAPI")
    targets, warnings = build_folder_targets(namespace, scope)
    delimiter = category_delimiter()
    unique_messages: dict[tuple[str, str], dict[str, Any]] = {}
    folder_coverage: list[dict[str, Any]] = []
    total_scanned = 0
    total_skipped = 0

    for target in targets:
        messages, coverage = collect_folder(
            target,
            start=start,
            end=end,
            max_scan=max_scan_per_folder,
            max_body_chars=max_body_chars,
            delimiter=delimiter,
        )
        folder_coverage.append(coverage)
        total_scanned += int(coverage["scanned"])
        total_skipped += int(coverage["skipped"])
        warnings.extend(coverage["warnings"])
        for message in messages:
            key = (message["store_id"], message["entry_id"])
            existing = unique_messages.get(key)
            if existing is None or (
                message["tag_writable"] and not existing["tag_writable"]
            ):
                unique_messages[key] = message

    messages = sorted(
        unique_messages.values(),
        key=lambda value: value.get("received_at")
        or value.get("sent_at")
        or "",
        reverse=True,
    )
    if len(messages) > max_messages:
        warnings.append(
            f"Reached max_messages={max_messages}; coverage is partial"
        )
        messages = messages[:max_messages]

    return {
        "schema_version": 2,
        "generated_at": current.isoformat(timespec="seconds"),
        "mode": "recent",
        "window": {
            "days": days,
            "start": start.isoformat(timespec="seconds"),
            "end": end.isoformat(timespec="seconds"),
            "timezone": "local",
        },
        "source": {
            "application": "Outlook",
            "scope_config": str(scope_path),
            "read_only": True,
            "category_delimiter": delimiter,
        },
        "coverage": {
            "folders": folder_coverage,
            "scanned": total_scanned,
            "matched": len(messages),
            "skipped": total_skipped,
            "partial": bool(warnings),
            "warnings": warnings,
        },
        "messages": messages,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Export recent Outlook mail from configured folders without "
            "changing mailbox state."
        )
    )
    parser.add_argument("--days", type=int, default=3)
    parser.add_argument("--hours", type=int, default=0)
    parser.add_argument("--scope", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--compact-output", type=Path)
    parser.add_argument("--compact-body-chars", type=int, default=1500)
    parser.add_argument("--state-file", type=Path)
    parser.add_argument("--incremental", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--max-scan-per-folder", type=int, default=1000)
    parser.add_argument("--max-messages", type=int, default=500)
    parser.add_argument("--max-body-chars", type=int, default=6000)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        result = collect_messages(
            days=max(1, args.days),
            hours=max(0, args.hours),
            scope_path=args.scope,
            max_scan_per_folder=max(1, args.max_scan_per_folder),
            max_messages=max(1, args.max_messages),
            max_body_chars=max(500, args.max_body_chars),
        )
    except Exception as exc:
        print(f"Outlook collection failed: {exc}", file=sys.stderr)
        return 1

    write_json(args.output, result)
    print(
        f"Wrote {result['coverage']['matched']} unique messages from "
        f"{len(result['coverage']['folders'])} folders to {args.output}"
    )
    if args.compact_output is not None:
        processed_keys = load_processed_keys(args.state_file)
        compact = build_compact_payload(
            result,
            incremental=args.incremental,
            force=args.force,
            processed_keys=processed_keys,
            compact_body_chars=max(300, args.compact_body_chars),
        )
        write_json(args.compact_output, compact)
        counts = compact["counts"]
        print(
            f"Wrote compact payload ({len(compact['messages'])} messages) to "
            f"{args.compact_output}"
        )
        print(
            f"STATUS: {compact['status']} "
            f"(matched={counts['total_matched']}, "
            f"new_candidates={counts['new_candidates']})"
        )
    if result["coverage"]["warnings"]:
        print(f"Warnings: {len(result['coverage']['warnings'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
