from __future__ import annotations

import hashlib
import json
import secrets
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
CREATE TABLE IF NOT EXISTS authorized_agents (
    agent_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT 'remote',
    token_hash TEXT NOT NULL UNIQUE,
    token_prefix TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL,
    last_used_at TEXT,
    last_client_ip TEXT,
    revoked_at TEXT
);
CREATE TABLE IF NOT EXISTS agent_access_log (
    log_id TEXT PRIMARY KEY,
    agent_id TEXT,
    agent_name TEXT NOT NULL,
    transport TEXT NOT NULL,
    method TEXT NOT NULL,
    access_kind TEXT NOT NULL,
    summary TEXT,
    status TEXT NOT NULL,
    error TEXT,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    client_ip TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_agent_access_log_created_at
ON agent_access_log(created_at DESC);
CREATE TABLE IF NOT EXISTS attachment_downloads (
    download_id TEXT PRIMARY KEY,
    file_path TEXT NOT NULL,
    filename TEXT NOT NULL,
    size INTEGER NOT NULL,
    agent_id TEXT,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
"""


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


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

    def list_action_batches(self, limit: int = 50) -> list[dict[str, Any]]:
        clamped = max(1, min(int(limit), 200))
        with self.connection() as connection:
            rows = connection.execute(
                """
                SELECT * FROM action_batches
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (clamped,),
            ).fetchall()
            batches = [self._batch_from_row(row) for row in rows]
            keys = {
                action["message_key"]
                for batch in batches
                for action in batch.get("actions", [])
                if action.get("message_key")
            }
            previews: dict[str, dict[str, Any]] = {}
            if keys:
                placeholders = ",".join("?" for _ in keys)
                meta_rows = connection.execute(
                    f"SELECT message_key, subject, sender FROM mail_metadata WHERE message_key IN ({placeholders})",
                    tuple(keys),
                ).fetchall()
                previews = {
                    row["message_key"]: {
                        "subject": row["subject"],
                        "sender": row["sender"],
                    }
                    for row in meta_rows
                }
        for batch in batches:
            for action in batch.get("actions", []):
                key = action.get("message_key")
                if key and key in previews:
                    action["target_preview"] = previews[key]
        return batches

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

    def create_authorized_agent(
        self, name: str, location: str = "remote"
    ) -> tuple[dict[str, Any], str]:
        cleaned_name = str(name or "").strip()
        if not cleaned_name or len(cleaned_name) > 80:
            raise ValueError("Agent 名称不能为空且长度不能超过 80 个字符")
        if location not in {"local", "remote"}:
            raise ValueError("location must be 'local' or 'remote'")
        agent_id = str(uuid4())
        token = f"osync_{secrets.token_urlsafe(36)}"
        token_hash = _hash_token(token)
        token_prefix = token[:14]
        created_at = utc_now_iso()
        with self._lock, self.connection() as connection:
            connection.execute(
                """
                INSERT INTO authorized_agents
                (agent_id, name, location, token_hash, token_prefix, status, created_at)
                VALUES (?, ?, ?, ?, ?, 'active', ?)
                """,
                (agent_id, cleaned_name, location, token_hash, token_prefix, created_at),
            )
        return (
            {
                "agent_id": agent_id,
                "name": cleaned_name,
                "location": location,
                "token_prefix": token_prefix,
                "status": "active",
                "created_at": created_at,
                "last_used_at": None,
                "last_client_ip": None,
                "revoked_at": None,
                "read_count": 0,
                "write_count": 0,
            },
            token,
        )

    def authenticate_agent_token(self, token: str) -> dict[str, Any] | None:
        if not token:
            return None
        digest = _hash_token(token)
        with self.connection() as connection:
            row = connection.execute(
                """
                SELECT agent_id, name, location, token_prefix, status
                FROM authorized_agents
                WHERE token_hash=? AND status='active'
                """,
                (digest,),
            ).fetchone()
        if not row:
            return None
        return {
            "agent_id": row["agent_id"],
            "name": row["name"],
            "location": row["location"],
            "token_prefix": row["token_prefix"],
            "status": row["status"],
        }

    def touch_agent_usage(self, agent_id: str, client_ip: str | None) -> None:
        with self._lock, self.connection() as connection:
            connection.execute(
                """
                UPDATE authorized_agents
                SET last_used_at=?, last_client_ip=?
                WHERE agent_id=?
                """,
                (utc_now_iso(), client_ip, agent_id),
            )

    def list_authorized_agents(self) -> list[dict[str, Any]]:
        with self.connection() as connection:
            rows = connection.execute(
                """
                SELECT a.agent_id, a.name, a.location, a.token_prefix, a.status,
                       a.created_at, a.last_used_at, a.last_client_ip, a.revoked_at,
                       COALESCE(SUM(CASE WHEN l.access_kind='read' THEN 1 ELSE 0 END), 0) AS read_count,
                       COALESCE(SUM(CASE WHEN l.access_kind='write' THEN 1 ELSE 0 END), 0) AS write_count
                FROM authorized_agents a
                LEFT JOIN agent_access_log l ON a.agent_id = l.agent_id
                GROUP BY a.agent_id
                ORDER BY a.status ASC, a.created_at DESC
                """
            ).fetchall()
        return [
            {
                "agent_id": row["agent_id"],
                "name": row["name"],
                "location": row["location"],
                "token_prefix": row["token_prefix"],
                "status": row["status"],
                "created_at": row["created_at"],
                "last_used_at": row["last_used_at"],
                "last_client_ip": row["last_client_ip"],
                "revoked_at": row["revoked_at"],
                "read_count": int(row["read_count"] or 0),
                "write_count": int(row["write_count"] or 0),
            }
            for row in rows
        ]

    def revoke_authorized_agent(self, agent_id: str) -> bool:
        with self._lock, self.connection() as connection:
            cursor = connection.execute(
                """
                UPDATE authorized_agents
                SET status='revoked', revoked_at=?
                WHERE agent_id=? AND status='active'
                """,
                (utc_now_iso(), agent_id),
            )
            return cursor.rowcount > 0

    def record_access_log(
        self,
        agent_id: str | None,
        agent_name: str,
        transport: str,
        method: str,
        access_kind: str,
        summary: str,
        status: str,
        duration_ms: int = 0,
        error: str | None = None,
        client_ip: str | None = None,
    ) -> None:
        cutoff = (
            datetime.now(timezone.utc) - timedelta(days=self.sync_history_days)
        ).isoformat()
        with self._lock, self.connection() as connection:
            connection.execute(
                """
                INSERT INTO agent_access_log
                (log_id, agent_id, agent_name, transport, method, access_kind,
                 summary, status, error, duration_ms, client_ip, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid4()),
                    agent_id,
                    agent_name,
                    transport,
                    method,
                    access_kind,
                    summary,
                    status,
                    error,
                    max(0, int(duration_ms)),
                    client_ip,
                    utc_now_iso(),
                ),
            )
            connection.execute(
                "DELETE FROM agent_access_log WHERE created_at < ?",
                (cutoff,),
            )
            connection.execute(
                """
                DELETE FROM agent_access_log
                WHERE log_id NOT IN (
                    SELECT log_id FROM agent_access_log
                    ORDER BY created_at DESC, rowid DESC
                    LIMIT 5000
                )
                """
            )

    def list_access_logs(
        self,
        limit: int = 100,
        agent_id: str | None = None,
        access_kind: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        clamped = max(1, min(int(limit), 500))
        clauses = []
        params: list[Any] = []
        if agent_id:
            clauses.append("agent_id = ?")
            params.append(agent_id)
        if access_kind:
            clauses.append("access_kind = ?")
            params.append(access_kind)
        if status:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(clamped)
        with self.connection() as connection:
            rows = connection.execute(
                f"""
                SELECT log_id, agent_id, agent_name, transport, method, access_kind,
                       summary, status, error, duration_ms, client_ip, created_at
                FROM agent_access_log
                {where}
                ORDER BY created_at DESC, rowid DESC
                LIMIT ?
                """,
                tuple(params),
            ).fetchall()
        return [
            {
                "log_id": row["log_id"],
                "agent_id": row["agent_id"],
                "agent_name": row["agent_name"],
                "transport": row["transport"],
                "method": row["method"],
                "access_kind": row["access_kind"],
                "summary": row["summary"],
                "status": row["status"],
                "error": row["error"],
                "duration_ms": int(row["duration_ms"] or 0),
                "client_ip": row["client_ip"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    def get_local_default_stats(self) -> dict[str, Any]:
        with self.connection() as connection:
            row = connection.execute(
                """
                SELECT MAX(created_at) AS last_used_at,
                       COALESCE(SUM(CASE WHEN access_kind='read' THEN 1 ELSE 0 END), 0) AS read_count,
                       COALESCE(SUM(CASE WHEN access_kind='write' THEN 1 ELSE 0 END), 0) AS write_count
                FROM agent_access_log
                WHERE agent_id='local-default'
                """
            ).fetchone()
        return {
            "last_used_at": row["last_used_at"] if row else None,
            "read_count": int(row["read_count"] or 0) if row else 0,
            "write_count": int(row["write_count"] or 0) if row else 0,
        }

    def create_attachment_download(
        self,
        file_path: str,
        filename: str,
        size: int,
        agent_id: str | None = None,
        retention_hours: int = 24,
    ) -> dict[str, Any]:
        download_id = secrets.token_urlsafe(24)
        now = datetime.now(timezone.utc)
        expires = now + timedelta(hours=max(1, int(retention_hours)))
        created_at = now.isoformat()
        expires_at = expires.isoformat()
        with self._lock, self.connection() as connection:
            connection.execute(
                "DELETE FROM attachment_downloads WHERE expires_at < ?",
                (created_at,),
            )
            connection.execute(
                """
                INSERT INTO attachment_downloads
                (download_id, file_path, filename, size, agent_id, created_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (download_id, file_path, filename, int(size), agent_id, created_at, expires_at),
            )
        return {
            "download_id": download_id,
            "download_path": f"/attachments/{download_id}",
            "expires_at": expires_at,
        }

    def get_attachment_download(self, download_id: str) -> dict[str, Any] | None:
        if not download_id:
            return None
        with self.connection() as connection:
            row = connection.execute(
                "SELECT * FROM attachment_downloads WHERE download_id=?",
                (download_id,),
            ).fetchone()
        if not row:
            return None
        if str(row["expires_at"]) < utc_now_iso():
            return None
        return {
            "download_id": row["download_id"],
            "file_path": row["file_path"],
            "filename": row["filename"],
            "size": int(row["size"]),
            "agent_id": row["agent_id"],
            "created_at": row["created_at"],
            "expires_at": row["expires_at"],
        }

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
