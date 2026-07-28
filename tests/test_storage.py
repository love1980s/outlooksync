import tempfile
import unittest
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


if __name__ == "__main__":
    unittest.main()
