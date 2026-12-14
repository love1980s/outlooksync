from __future__ import annotations

import base64
import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import win32com.client

from .com_resilience import is_recoverable_com_error


MAIL_ITEM_CLASS = 43
FOLDER_INBOX = 6
DRAFT_ITEM_TYPE = 0
INTERNET_MESSAGE_ID_DASL = (
    "http://schemas.microsoft.com/mapi/proptag/0x1035001E"
)


def encode_message_key(entry_id: str, store_id: str) -> str:
    payload = json.dumps(
        {"entry_id": entry_id, "store_id": store_id},
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def decode_message_key(message_key: str) -> tuple[str, str]:
    padding = "=" * (-len(message_key) % 4)
    payload = base64.urlsafe_b64decode(message_key + padding)
    value = json.loads(payload.decode("utf-8"))
    return value["entry_id"], value["store_id"]


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return cleaned[:180] or "attachment.bin"


def _internet_message_id(item: Any) -> str:
    try:
        value = item.PropertyAccessor.GetProperty(INTERNET_MESSAGE_ID_DASL)
    except Exception:
        return ""
    return str(value or "").strip()


def _sender_email(item: Any) -> str:
    value = str(getattr(item, "SenderEmailAddress", "") or "")
    if str(getattr(item, "SenderEmailType", "")).upper() != "EX":
        return value
    try:
        exchange_user = item.Sender.GetExchangeUser()
        smtp_address = str(
            getattr(exchange_user, "PrimarySmtpAddress", "") or ""
        )
        return smtp_address or value
    except Exception:
        return value


class OutlookMailAdapter:
    def __init__(self, profile_name: str = "") -> None:
        self.profile_name = profile_name
        self.application = None
        self.namespace = None

    def connect(self) -> None:
        if self.namespace is not None:
            return
        self.application = win32com.client.Dispatch("Outlook.Application")
        self.namespace = self.application.GetNamespace("MAPI")
        if self.profile_name:
            self.namespace.Logon(self.profile_name)
        else:
            self.namespace.Logon()

    def list_folders(self) -> list[dict[str, Any]]:
        self.connect()
        folders: list[dict[str, Any]] = []
        for store_root in self.namespace.Folders:
            self._walk_folder(store_root, store_root.Name, folders)
        return folders

    def _walk_folder(
        self, folder: Any, path: str, output: list[dict[str, Any]]
    ) -> None:
        output.append(
            {
                "folder_id": folder.EntryID,
                "store_id": folder.StoreID,
                "name": folder.Name,
                "path": path,
                "unread_count": int(getattr(folder, "UnReadItemCount", 0)),
                "item_count": int(getattr(folder.Items, "Count", 0)),
            }
        )
        for child in folder.Folders:
            self._walk_folder(child, f"{path}/{child.Name}", output)

    def search(
        self,
        folder_id: str | None = None,
        store_id: str | None = None,
        sender: str | None = None,
        text: str | None = None,
        days: int = 30,
        unread: bool | None = None,
        has_attachments: bool | None = None,
        categories: list[str] | None = None,
        limit: int = 50,
        cursor: int = 0,
    ) -> dict[str, Any]:
        self.connect()
        if folder_id:
            folder = self.namespace.GetFolderFromID(folder_id, store_id)
        else:
            folder = self.namespace.GetDefaultFolder(FOLDER_INBOX)

        items = folder.Items
        items.Sort("[ReceivedTime]", True)
        threshold = datetime.now() - timedelta(days=max(1, min(days, 3650)))
        matches: list[dict[str, Any]] = []
        scanned = 0
        wanted_end = cursor + max(1, min(limit, 200)) + 1

        for item in items:
            scanned += 1
            if scanned > 5000:
                break
            try:
                if int(getattr(item, "Class", 0)) != MAIL_ITEM_CLASS:
                    continue
                received = item.ReceivedTime
                received_naive = received.replace(tzinfo=None) if getattr(received, "tzinfo", None) else received
                if received_naive < threshold:
                    break
                if sender:
                    sender_value = " ".join(
                        [
                            str(getattr(item, "SenderName", "")),
                            str(getattr(item, "SenderEmailAddress", "")),
                        ]
                    ).lower()
                    if sender.lower() not in sender_value:
                        continue
                if text:
                    haystack = " ".join(
                        [
                            str(getattr(item, "Subject", "")),
                            str(getattr(item, "Body", "")),
                        ]
                    ).lower()
                    if text.lower() not in haystack:
                        continue
                item_unread = bool(getattr(item, "UnRead", False))
                if unread is not None and item_unread != unread:
                    continue
                item_has_attachments = int(item.Attachments.Count) > 0
                if (
                    has_attachments is not None
                    and item_has_attachments != has_attachments
                ):
                    continue
                item_categories = [
                    value.strip()
                    for value in str(getattr(item, "Categories", "")).split(",")
                    if value.strip()
                ]
                if categories and not set(categories).issubset(item_categories):
                    continue
                matches.append(self._metadata(item, folder))
                if len(matches) >= wanted_end:
                    break
            except Exception as exc:
                if is_recoverable_com_error(exc):
                    raise
                continue

        page = matches[cursor : cursor + limit]
        next_cursor = cursor + len(page) if len(matches) > cursor + limit else None
        return {"messages": page, "next_cursor": next_cursor, "scanned": scanned}

    def get_message(self, message_key: str) -> dict[str, Any]:
        item = self._get_item(message_key)
        folder = item.Parent
        result = self._metadata(item, folder)
        result.update(
            {
                "to": str(getattr(item, "To", "")),
                "cc": str(getattr(item, "CC", "")),
                "body": str(getattr(item, "Body", "")),
                "html_body": str(getattr(item, "HTMLBody", "")),
            }
        )
        return result

    def list_attachments(self, message_key: str) -> list[dict[str, Any]]:
        item = self._get_item(message_key)
        return [
            {
                "attachment_id": index,
                "filename": attachment.FileName,
                "size": int(getattr(attachment, "Size", 0)),
            }
            for index in range(1, item.Attachments.Count + 1)
            for attachment in [item.Attachments.Item(index)]
        ]

    def export_attachment(
        self, message_key: str, attachment_id: int, destination_root: str
    ) -> dict[str, Any]:
        item = self._get_item(message_key)
        if attachment_id < 1 or attachment_id > item.Attachments.Count:
            raise ValueError("attachment_id is out of range")
        attachment = item.Attachments.Item(attachment_id)
        directory = Path(destination_root) / str(uuid4())
        directory.mkdir(parents=True, exist_ok=False)
        destination = directory / _safe_filename(attachment.FileName)
        attachment.SaveAsFile(str(destination))
        return {
            "path": str(destination),
            "filename": attachment.FileName,
            "size": destination.stat().st_size,
        }

    def execute_actions(self, actions: list[dict[str, Any]]) -> list[dict[str, Any]]:
        results = []
        for index, action in enumerate(actions):
            action_type = action["type"]
            try:
                before, after = self._execute_action(action)
                results.append(
                    {
                        "index": index,
                        "type": action_type,
                        "target": action.get("message_key"),
                        "status": "completed",
                        "before": before,
                        "after": after,
                    }
                )
            except Exception as exc:
                results.append(
                    {
                        "index": index,
                        "type": action_type,
                        "target": action.get("message_key"),
                        "status": "failed",
                        "error": str(exc),
                    }
                )
        return results

    def _execute_action(
        self, action: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        action_type = action["type"]
        if action_type == "delete_draft":
            item = self._get_item(action["message_key"])
            before = {
                "message_key": action["message_key"],
                "folder_id": item.Parent.EntryID,
                "store_id": item.Parent.StoreID,
                "subject": str(getattr(item, "Subject", "")),
            }
            item.Delete()
            return before, {"deleted": True}
        if action_type == "create_draft":
            draft = self.application.CreateItem(DRAFT_ITEM_TYPE)
            draft.To = action.get("to", "")
            draft.CC = action.get("cc", "")
            draft.Subject = action.get("subject", "")
            draft.Body = action.get("body", "")
            draft.Save()
            key = encode_message_key(draft.EntryID, draft.Parent.StoreID)
            return None, {"message_key": key, "folder": draft.Parent.Name}

        item = self._get_item(action["message_key"])
        before = {
            "unread": bool(getattr(item, "UnRead", False)),
            "categories": str(getattr(item, "Categories", "")),
            "folder_id": item.Parent.EntryID,
            "store_id": item.Parent.StoreID,
        }
        if action_type == "mark_read":
            item.UnRead = not bool(action.get("read", True))
            item.Save()
        elif action_type == "set_categories":
            categories = action.get("categories", [])
            item.Categories = ", ".join(dict.fromkeys(categories))
            item.Save()
        elif action_type == "move":
            destination = self.namespace.GetFolderFromID(
                action["folder_id"], action.get("store_id")
            )
            item = item.Move(destination)
        else:
            raise ValueError(f"unsupported action type: {action_type}")
        after = {
            "message_key": encode_message_key(item.EntryID, item.Parent.StoreID),
            "unread": bool(getattr(item, "UnRead", False)),
            "categories": str(getattr(item, "Categories", "")),
            "folder_id": item.Parent.EntryID,
            "store_id": item.Parent.StoreID,
        }
        return before, after

    def _get_item(self, message_key: str) -> Any:
        self.connect()
        entry_id, store_id = decode_message_key(message_key)
        return self.namespace.GetItemFromID(entry_id, store_id)

    @staticmethod
    def _metadata(item: Any, folder: Any) -> dict[str, Any]:
        return {
            "message_key": encode_message_key(item.EntryID, folder.StoreID),
            "subject": str(getattr(item, "Subject", "")),
            "sender_name": str(getattr(item, "SenderName", "")),
            "sender_email": _sender_email(item),
            "received_at": _iso(getattr(item, "ReceivedTime", None)),
            "sent_at": _iso(getattr(item, "SentOn", None)),
            "unread": bool(getattr(item, "UnRead", False)),
            "has_attachments": int(item.Attachments.Count) > 0,
            "attachment_count": int(item.Attachments.Count),
            "categories": [
                value.strip()
                for value in str(getattr(item, "Categories", "")).split(",")
                if value.strip()
            ],
            "folder_id": folder.EntryID,
            "folder_name": folder.Name,
            "store_id": folder.StoreID,
            "internet_message_id": _internet_message_id(item),
        }
