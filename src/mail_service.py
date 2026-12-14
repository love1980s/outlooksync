from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any

from .app_paths import AppPaths
from .mail_worker import MailWorkerClient
from .storage import Storage


ALLOWED_ACTIONS = {"mark_read", "set_categories", "move", "create_draft"}


class MailService:
    def __init__(
        self,
        worker: MailWorkerClient,
        storage: Storage,
        paths: AppPaths,
        attachment_retention_hours: int = 24,
    ) -> None:
        self.worker = worker
        self.storage = storage
        self.paths = paths
        self.attachment_retention_hours = attachment_retention_hours

    def dispatch(self, method: str, params: dict[str, Any]) -> Any:
        if method in {"calendar_list_events", "calendar_get_event"}:
            return self.worker.call(method, params)
        if method == "mail_list_folders":
            return self.worker.call("list_folders")
        if method == "mail_search":
            result = self.worker.call("search", params)
            self.storage.upsert_mail_metadata(result.get("messages", []))
            return result
        if method == "mail_get_message":
            result = self.worker.call("get_message", params)
            self.storage.upsert_mail_metadata([result])
            return result
        if method == "mail_list_attachments":
            return self.worker.call("list_attachments", params)
        if method == "mail_export_attachment":
            self.cleanup_attachments()
            payload = dict(params)
            payload["destination_root"] = str(self.paths.attachment_dir)
            result = self.worker.call("export_attachment", payload)
            download = self.storage.create_attachment_download(
                file_path=result["path"],
                filename=result["filename"],
                size=int(result["size"]),
                agent_id=None,
                retention_hours=self.attachment_retention_hours,
            )
            merged = dict(result)
            merged.update(download)
            return merged
        if method == "mail_plan_actions":
            return self.plan_actions(
                params.get("caller", "unknown"), params.get("actions", [])
            )
        if method == "mail_get_action_status":
            batch = self.storage.get_action_batch(params["batch_id"])
            if batch is None:
                raise KeyError("action batch not found")
            return batch
        raise KeyError(f"unknown method: {method}")

    def plan_actions(
        self, caller: str, actions: list[dict[str, Any]]
    ) -> dict[str, Any]:
        if not actions or len(actions) > 100:
            raise ValueError("actions must contain between 1 and 100 items")
        normalized = []
        for action in actions:
            action_type = action.get("type")
            if action_type not in ALLOWED_ACTIONS:
                raise ValueError(f"unsupported action type: {action_type}")
            if action_type != "create_draft" and not action.get("message_key"):
                raise ValueError(f"{action_type} requires message_key")
            if action_type == "move" and not action.get("folder_id"):
                raise ValueError("move requires folder_id")
            normalized.append(dict(action))
        return self.storage.create_action_batch(caller, normalized)

    def approve_and_execute(self, batch_id: str) -> dict[str, Any]:
        batch = self.storage.get_action_batch(batch_id)
        if batch is None:
            raise KeyError("action batch not found")
        if batch["status"] != "pending":
            raise ValueError("only pending batches can be approved")
        self.storage.set_batch_status(batch_id, "approved")
        try:
            items = self.worker.call(
                "execute_actions", {"actions": batch["actions"]}, timeout=180
            )
        except Exception as exc:
            result = {"items": [], "error": str(exc)}
            self.storage.set_batch_status(batch_id, "failed", result)
            return result

        failed = 0
        for item in items:
            if item["status"] != "completed":
                failed += 1
            self.storage.append_audit(
                batch_id=batch_id,
                action_type=item["type"],
                target_key=item.get("target"),
                status=item["status"],
                before=item.get("before"),
                after=item.get("after"),
                error=item.get("error"),
            )
        status = "completed" if failed == 0 else ("failed" if failed == len(items) else "partial")
        result = {"items": items, "completed": len(items) - failed, "failed": failed}
        self.storage.set_batch_status(batch_id, status, result)
        return result

    def reject(self, batch_id: str) -> None:
        batch = self.storage.get_action_batch(batch_id)
        if batch is None:
            raise KeyError("action batch not found")
        if batch["status"] != "pending":
            raise ValueError("only pending batches can be rejected")
        self.storage.set_batch_status(batch_id, "rejected")

    def undo_batch(self, batch_id: str) -> dict[str, Any]:
        batch = self.storage.get_action_batch(batch_id)
        if batch is None:
            raise KeyError("action batch not found")
        if batch["status"] not in {"completed", "partial"}:
            raise ValueError("only completed or partial batches can be undone")
        reverse_actions: list[dict[str, Any]] = []
        for audit in reversed(self.storage.list_audit(batch_id)):
            if audit["status"] != "completed":
                continue
            before = audit.get("before") or {}
            after = audit.get("after") or {}
            action_type = audit["action_type"]
            if action_type == "mark_read":
                reverse_actions.append(
                    {
                        "type": "mark_read",
                        "message_key": after["message_key"],
                        "read": not bool(before["unread"]),
                    }
                )
            elif action_type == "set_categories":
                reverse_actions.append(
                    {
                        "type": "set_categories",
                        "message_key": after["message_key"],
                        "categories": [
                            value.strip()
                            for value in before.get("categories", "").split(",")
                            if value.strip()
                        ],
                    }
                )
            elif action_type == "move":
                reverse_actions.append(
                    {
                        "type": "move",
                        "message_key": after["message_key"],
                        "folder_id": before["folder_id"],
                        "store_id": before["store_id"],
                    }
                )
            elif action_type == "create_draft":
                reverse_actions.append(
                    {
                        "type": "delete_draft",
                        "message_key": after["message_key"],
                    }
                )
        if not reverse_actions:
            raise ValueError("batch has no undoable completed actions")
        items = self.worker.call(
            "execute_actions", {"actions": reverse_actions}, timeout=180
        )
        failed = sum(item["status"] != "completed" for item in items)
        result = {
            "items": items,
            "completed": len(items) - failed,
            "failed": failed,
        }
        if failed == 0:
            self.storage.set_batch_status(batch_id, "undone", result)
        return result

    def cleanup_attachments(self) -> None:
        cutoff = time.time() - self.attachment_retention_hours * 3600
        self.paths.attachment_dir.mkdir(parents=True, exist_ok=True)
        for entry in self.paths.attachment_dir.iterdir():
            try:
                if entry.stat().st_mtime >= cutoff:
                    continue
                if entry.is_dir():
                    shutil.rmtree(entry)
                else:
                    entry.unlink()
            except OSError:
                continue
