from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from .models import SyncResult, utc_now_iso


SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS calendar_mapping (
    outlook_id TEXT PRIMARY KEY,
    target_uid TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sync_runs (
    run_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,
    result_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sync_runs_started_at
ON sync_runs(started_at DESC);
CREATE TABLE IF NOT EXISTS mail_metadata (
    message_key TEXT PRIMARY KEY,
    entry_id TEXT NOT NULL,
    store_id TEXT NOT NULL,
    folder_id TEXT,
    subject TEXT,
    sender TEXT,
    received_at TEXT,
    unread INTEGER NOT NULL DEFAULT 0,
    has_attachments INTEGER NOT NULL DEFAULT 0,
    categories TEXT,
    indexed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS action_batches (
    batch_id TEXT PRIMARY KEY,
    caller TEXT NOT NULL,
    status TEXT NOT NULL,
    actions_json TEXT NOT NULL,
    result_json TEXT,
    created_at TEXT NOT NULL,
    approved_at TEXT,
    finished_at TEXT
);
CREATE TABLE IF NOT EXISTS audit_log (
    audit_id TEXT PRIMARY KEY,
    batch_id TEXT,
    action_type TEXT NOT NULL,
    target_key TEXT,
    before_json TEXT,
    after_json TEXT,
    status TEXT NOT NULL,
    error TEXT,
    created_at TEXT NOT NULL
);
"""


class Storage:
    def __init__(
        self,
        database_path: str | Path,
        sync_history_days: int = 90,
    ) -> None:
        self.database_path = Path(database_path)
        try:
            retention_days = int(sync_history_days)
        except (TypeError, ValueError):
            retention_days = 90
        self.sync_history_days = retention_days if retention_days > 0 else 90
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=15)
        connection.row_factory = sqlite3.Row
        return connection

    @contextmanager
    def connection(self):
        connection = self._connect()
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self.connection() as connection:
            connection.executescript(SCHEMA)

    def get_mappings(self) -> dict[str, dict[str, str]]:
        with self.connection() as connection:
            rows = connection.execute(
                "SELECT outlook_id, target_uid, content_hash FROM calendar_mapping"
            ).fetchall()
        return {
            row["outlook_id"]: {
                "google_uid": row["target_uid"],
                "subject_hash": row["content_hash"],
            }
            for row in rows
        }

    def put_mapping(self, outlook_id: str, target_uid: str, content_hash: str) -> None:
        with self._lock, self.connection() as connection:
            connection.execute(
                """
                INSERT INTO calendar_mapping(outlook_id, target_uid, content_hash, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(outlook_id) DO UPDATE SET
                    target_uid=excluded.target_uid,
                    content_hash=excluded.content_hash,
                    updated_at=excluded.updated_at
                """,
                (outlook_id, target_uid, content_hash, utc_now_iso()),
            )

    def remove_mapping(self, outlook_id: str) -> None:
        with self._lock, self.connection() as connection:
            connection.execute(
                "DELETE FROM calendar_mapping WHERE outlook_id=?", (outlook_id,)
            )

    def record_sync_result(self, result: SyncResult) -> None:
        payload = json.dumps(result.to_dict(), ensure_ascii=False)
        with self._lock, self.connection() as connection:
            connection.execute(
                """
                INSERT OR REPLACE INTO sync_runs
                (run_id, started_at, finished_at, status, result_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    result.run_id,
                    result.started_at,
                    result.finished_at,
                    result.status,
                    payload,
                ),
            )
            cutoff = datetime.now(timezone.utc) - timedelta(
                days=self.sync_history_days
            )
            connection.execute(
                "DELETE FROM sync_runs WHERE started_at < ?",
                (cutoff.isoformat(),),
            )

    def latest_sync_result(self) -> dict[str, Any] | None:
        with self.connection() as connection:
            row = connection.execute(
                "SELECT result_json FROM sync_runs ORDER BY started_at DESC LIMIT 1"
            ).fetchone()
        return json.loads(row["result_json"]) if row else None

    def upsert_mail_metadata(self, messages: list[dict[str, Any]]) -> None:
        with self._lock, self.connection() as connection:
            for message in messages:
                message_key = message.get("message_key")
                if not message_key:
                    continue
                connection.execute(
                    """
                    INSERT INTO mail_metadata
                    (message_key, entry_id, store_id, folder_id, subject, sender,
                     received_at, unread, has_attachments, categories, indexed_at)
                    VALUES (?, '', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(message_key) DO UPDATE SET
                        store_id=excluded.store_id,
                        folder_id=excluded.folder_id,
                        subject=excluded.subject,
                        sender=excluded.sender,
                        received_at=excluded.received_at,
                        unread=excluded.unread,
                        has_attachments=excluded.has_attachments,
                        categories=excluded.categories,
                        indexed_at=excluded.indexed_at
                    """,
                    (
                        message_key,
                        message.get("store_id", ""),
                        message.get("folder_id"),
                        message.get("subject"),
                        message.get("sender_email") or message.get("sender_name"),
                        message.get("received_at"),
                        int(bool(message.get("unread"))),
                        int(bool(message.get("has_attachments"))),
                        json.dumps(message.get("categories", []), ensure_ascii=False),
                        utc_now_iso(),
                    ),
                )

    def create_action_batch(
        self, caller: str, actions: list[dict[str, Any]]
    ) -> dict[str, Any]:
        batch_id = str(uuid4())
        created_at = utc_now_iso()
        with self._lock, self.connection() as connection:
            connection.execute(
                """
                INSERT INTO action_batches
                (batch_id, caller, status, actions_json, created_at)
                VALUES (?, ?, 'pending', ?, ?)
                """,
                (batch_id, caller, json.dumps(actions, ensure_ascii=False), created_at),
            )
        return {
            "batch_id": batch_id,
            "caller": caller,
            "status": "pending",
            "actions": actions,
            "created_at": created_at,
        }

    def list_pending_batches(self) -> list[dict[str, Any]]:
        with self.connection() as connection:
            rows = connection.execute(
                """
                SELECT * FROM action_batches WHERE status='pending'
                ORDER BY created_at ASC
                """
            ).fetchall()
        return [self._batch_from_row(row) for row in rows]

    def get_action_batch(self, batch_id: str) -> dict[str, Any] | None:
        with self.connection() as connection:
            row = connection.execute(
                "SELECT * FROM action_batches WHERE batch_id=?", (batch_id,)
            ).fetchone()
        return self._batch_from_row(row) if row else None

    def set_batch_status(
        self,
        batch_id: str,
        status: str,
        result: dict[str, Any] | None = None,
    ) -> None:
        approved_at = utc_now_iso() if status == "approved" else None
        finished_at = utc_now_iso() if status in {"completed", "partial", "failed", "rejected"} else None
        with self._lock, self.connection() as connection:
            connection.execute(
                """
                UPDATE action_batches
                SET status=?,
                    result_json=COALESCE(?, result_json),
                    approved_at=COALESCE(?, approved_at),
                    finished_at=COALESCE(?, finished_at)
                WHERE batch_id=?
                """,
                (
                    status,
                    json.dumps(result, ensure_ascii=False) if result is not None else None,
                    approved_at,
                    finished_at,
                    batch_id,
                ),
            )

    def append_audit(
        self,
        batch_id: str,
        action_type: str,
        target_key: str | None,
        status: str,
        before: dict[str, Any] | None = None,
        after: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        with self._lock, self.connection() as connection:
            connection.execute(
                """
                INSERT INTO audit_log
                (audit_id, batch_id, action_type, target_key, before_json,
                 after_json, status, error, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid4()),
                    batch_id,
                    action_type,
                    target_key,
                    json.dumps(before, ensure_ascii=False) if before else None,
                    json.dumps(after, ensure_ascii=False) if after else None,
                    status,
                    error,
                    utc_now_iso(),
                ),
            )

    def list_audit(self, batch_id: str) -> list[dict[str, Any]]:
        with self.connection() as connection:
            rows = connection.execute(
                """
                SELECT * FROM audit_log WHERE batch_id=?
                ORDER BY rowid ASC
                """,
                (batch_id,),
            ).fetchall()
        return [
            {
                "action_type": row["action_type"],
                "target_key": row["target_key"],
                "before": json.loads(row["before_json"]) if row["before_json"] else None,
                "after": json.loads(row["after_json"]) if row["after_json"] else None,
                "status": row["status"],
                "error": row["error"],
            }
            for row in rows
        ]

    def latest_undoable_batch(self) -> dict[str, Any] | None:
        with self.connection() as connection:
            row = connection.execute(
                """
                SELECT * FROM action_batches
                WHERE status IN ('completed', 'partial')
                ORDER BY finished_at DESC LIMIT 1
                """
            ).fetchone()
        return self._batch_from_row(row) if row else None

    @staticmethod
    def _batch_from_row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "batch_id": row["batch_id"],
            "caller": row["caller"],
            "status": row["status"],
            "actions": json.loads(row["actions_json"]),
            "result": json.loads(row["result_json"]) if row["result_json"] else None,
            "created_at": row["created_at"],
            "approved_at": row["approved_at"],
            "finished_at": row["finished_at"],
        }
