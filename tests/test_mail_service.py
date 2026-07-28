import tempfile
import unittest
from pathlib import Path

from src.app_paths import AppPaths
from src.mail_service import MailService
from src.storage import Storage


class FakeWorker:
    def __init__(self):
        self.calls = []

    def call(self, method, params=None, timeout=60):
        self.calls.append((method, params or {}))
        if method == "search":
            return {
                "messages": [
                    {
                        "message_key": "message-1",
                        "store_id": "store",
                        "folder_id": "inbox",
                        "subject": "Hello",
                        "sender_email": "sender@example.com",
                        "unread": True,
                        "has_attachments": False,
                        "categories": [],
                    }
                ],
                "next_cursor": None,
            }
        if method == "execute_actions":
            return [
                {
                    "index": 0,
                    "type": params["actions"][0]["type"],
                    "target": params["actions"][0].get("message_key"),
                    "status": "completed",
                    "before": {
                        "unread": True,
                        "categories": "",
                        "folder_id": "inbox",
                        "store_id": "store",
                    },
                    "after": {
                        "message_key": "message-1",
                        "unread": False,
                        "categories": "",
                        "folder_id": "inbox",
                        "store_id": "store",
                    },
                }
            ]
        return []


class MailServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.paths = AppPaths(root=root, source_root=root)
        self.paths.ensure()
        self.storage = Storage(self.paths.database_file)
        self.worker = FakeWorker()
        self.service = MailService(self.worker, self.storage, self.paths)

    def tearDown(self):
        self.temp.cleanup()

    def test_plan_does_not_execute_without_approval(self):
        batch = self.service.plan_actions(
            "codex",
            [{"type": "mark_read", "message_key": "message-1", "read": True}],
        )
        self.assertEqual(batch["status"], "pending")
        self.assertFalse(
            any(method == "execute_actions" for method, _ in self.worker.calls)
        )

    def test_approval_executes_and_audits(self):
        batch = self.service.plan_actions(
            "codex",
            [{"type": "mark_read", "message_key": "message-1", "read": True}],
        )
        result = self.service.approve_and_execute(batch["batch_id"])
        self.assertEqual(result["completed"], 1)
        self.assertEqual(
            self.storage.get_action_batch(batch["batch_id"])["status"], "completed"
        )
        self.assertEqual(len(self.storage.list_audit(batch["batch_id"])), 1)

    def test_forbidden_actions_are_rejected(self):
        for action_type in ("send", "delete", "empty_folder"):
            with self.assertRaises(ValueError):
                self.service.plan_actions(
                    "agent",
                    [{"type": action_type, "message_key": "message-1"}],
                )

    def test_search_caches_only_metadata(self):
        result = self.service.dispatch("mail_search", {})
        self.assertEqual(result["messages"][0]["subject"], "Hello")


if __name__ == "__main__":
    unittest.main()
