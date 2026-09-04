import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.models import SyncResult
from src.storage import Storage


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.storage = Storage(Path(self.temp.name) / "app.db")

    def tearDown(self):
        self.temp.cleanup()

    def test_calendar_mapping_and_result_round_trip(self):
        self.storage.put_mapping("outlook-1", "target-1", "hash-1")
        self.assertEqual(
            self.storage.get_mappings()["outlook-1"]["google_uid"], "target-1"
        )
        result = SyncResult(created=2, skipped=3).finish()
        self.storage.record_sync_result(result)
        latest = self.storage.latest_sync_result()
        self.assertEqual(latest["created"], 2)
        self.assertEqual(latest["status"], "success")

    def test_action_batch_stays_pending_until_explicit_status_change(self):
        batch = self.storage.create_action_batch(
            "test-agent",
            [{"type": "mark_read", "message_key": "opaque", "read": True}],
        )
        self.assertEqual(batch["status"], "pending")
        self.assertEqual(
            self.storage.get_action_batch(batch["batch_id"])["status"], "pending"
        )
        self.storage.set_batch_status(batch["batch_id"], "rejected")
        self.assertEqual(
            self.storage.get_action_batch(batch["batch_id"])["status"], "rejected"
        )

    def test_metadata_cache_does_not_store_body(self):
        self.storage.upsert_mail_metadata(
            [
                {
                    "message_key": "opaque",
                    "store_id": "store",
                    "folder_id": "inbox",
                    "subject": "Subject",
                    "sender_email": "sender@example.com",
                    "received_at": "2026-01-01T00:00:00",
                    "unread": True,
                    "has_attachments": False,
                    "categories": [],
                    "body": "must not be cached",
                }
            ]
        )
        with self.storage.connection() as connection:
            columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(mail_metadata)")
            }
        self.assertNotIn("body", columns)

    def test_sync_history_retention_preserves_other_tables(self):
        now = datetime.now(timezone.utc)
        old = SyncResult(run_id="old")
        old.started_at = (now - timedelta(days=90, minutes=1)).isoformat()
        old.finished_at = old.started_at
        old.status = "success"
        boundary = SyncResult(run_id="boundary")
        boundary.started_at = (now - timedelta(days=90) + timedelta(minutes=1)).isoformat()
        boundary.finished_at = boundary.started_at
        boundary.status = "success"

        self.storage.put_mapping("keep-mapping", "target", "hash")
        self.storage.upsert_mail_metadata(
            [{"message_key": "keep-mail", "store_id": "store"}]
        )
        batch = self.storage.create_action_batch("test", [])
        self.storage.append_audit(
            batch["batch_id"], "mark_read", "keep-mail", "completed"
        )
        with self.storage.connection() as connection:
            for result in (old, boundary):
                connection.execute(
                    """
                    INSERT INTO sync_runs
                    (run_id, started_at, finished_at, status, result_json)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        result.run_id,
                        result.started_at,
                        result.finished_at,
                        result.status,
                        json.dumps(result.to_dict()),
                    ),
                )

        latest = SyncResult(run_id="latest").finish()
        self.storage.record_sync_result(latest)

        with self.storage.connection() as connection:
            run_ids = {
                row["run_id"]
                for row in connection.execute("SELECT run_id FROM sync_runs")
            }
            counts = {
                table: connection.execute(
                    f"SELECT COUNT(*) FROM {table}"
                ).fetchone()[0]
                for table in (
                    "calendar_mapping",
                    "mail_metadata",
                    "action_batches",
                    "audit_log",
                )
            }
            indexes = {
                row["name"]
                for row in connection.execute("PRAGMA index_list(sync_runs)")
            }

        self.assertNotIn("old", run_ids)
        self.assertIn("boundary", run_ids)
        self.assertIn("latest", run_ids)
        self.assertEqual(set(counts.values()), {1})
        self.assertIn("idx_sync_runs_started_at", indexes)


if __name__ == "__main__":
    unittest.main()
