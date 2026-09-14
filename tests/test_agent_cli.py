import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from src.local_api import LocalApiServer
from src.tool_contract import TOOL_NAMES


CLI = Path("integrations/outlooksync-agent/client/outlook_client.py").resolve()


class AgentCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.data = Path(self.temp.name) / "data"
        self.data.mkdir()
        self.calls = []

        def dispatch(method, params):
            self.calls.append((method, params))
            if method == "mail_search":
                return {"messages": [{"subject": "中文主题"}], "next_cursor": None}
            if method == "mail_plan_actions":
                return {"batch_id": "batch-1", "status": "pending", "actions": params["actions"]}
            return {"method": method, "params": params}

        self.server = LocalApiServer(dispatch, "secret-test-token", self.data / "runtime.json")
        self.server.start()
        (self.data / "credentials.json").write_text(
            json.dumps({"local-api-token": "secret-test-token"}), encoding="utf-8"
        )

    def tearDown(self):
        self.server.stop()
        self.temp.cleanup()

    def run_cli(self, *arguments, token=None):
        if token is not None:
            (self.data / "credentials.json").write_text(
                json.dumps({"local-api-token": token}), encoding="utf-8"
            )
        environment = os.environ.copy()
        environment["OUTLOOKSYNC_DATA_DIR"] = str(self.data)
        return subprocess.run(
            [sys.executable, str(CLI), *arguments],
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=environment,
            timeout=10,
        )

    def test_health_and_capabilities(self):
        health = self.run_cli("health")
        self.assertEqual(health.returncode, 0, health.stderr)
        self.assertEqual(json.loads(health.stdout)["tool_count"], 9)
        contract = self.run_cli("capabilities")
        names = {tool["name"] for tool in json.loads(contract.stdout)["tools"]}
        self.assertEqual(names, TOOL_NAMES)
        self.assertNotIn("secret-test-token", health.stdout + contract.stdout)

    def test_named_commands_map_to_rpc_and_preserve_unicode(self):
        result = self.run_cli("search-mail", "--days", "1", "--unread", "--limit", "20")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["messages"][0]["subject"], "中文主题")
        self.assertEqual(self.calls[-1], ("mail_search", {"days": 1, "unread": True, "limit": 20}))

    def test_all_nine_tools_have_named_cli_commands(self):
        cases = [
            (("list-folders",), "mail_list_folders"),
            (("search-mail",), "mail_search"),
            (("get-message", "--message-key", "m"), "mail_get_message"),
            (("list-attachments", "--message-key", "m"), "mail_list_attachments"),
            (("export-attachment", "--message-key", "m", "--attachment-id", "1"), "mail_export_attachment"),
            (("plan-actions", "--actions-json", '[{"type":"mark_read","message_key":"m","read":true}]'), "mail_plan_actions"),
            (("action-status", "--batch-id", "b"), "mail_get_action_status"),
            (("list-events", "--start", "2026-09-14T00:00:00+08:00", "--end", "2026-09-15T00:00:00+08:00"), "calendar_list_events"),
            (("get-event", "--event-key", "e"), "calendar_get_event"),
        ]
        for arguments, expected in cases:
            result = self.run_cli(*arguments)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(self.calls[-1][0], expected)
        self.assertEqual({expected for _, expected in cases}, TOOL_NAMES)

    def test_plan_actions_only_creates_pending_batch(self):
        result = self.run_cli(
            "plan-actions", "--caller", "doubao",
            "--actions-json", '[{"type":"mark_read","message_key":"m","read":true}]',
        )
        payload = json.loads(result.stdout)
        self.assertEqual(payload["status"], "pending")
        self.assertEqual(self.calls[-1][0], "mail_plan_actions")

    def test_auth_and_argument_failures_use_distinct_exit_codes(self):
        auth = self.run_cli("health", token="wrong-token")
        self.assertEqual(auth.returncode, 4)
        self.assertEqual(auth.stdout, "")
        self.assertNotIn("wrong-token", auth.stderr)
        invalid = self.run_cli("call", "mail_search", "--params-json", "[]", token="secret-test-token")
        self.assertEqual(invalid.returncode, 2)


if __name__ == "__main__":
    unittest.main()
