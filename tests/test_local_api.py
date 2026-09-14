import json
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from src.local_api import LocalApiServer


class LocalApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.runtime = Path(self.temp.name) / "runtime.json"
        self.server = LocalApiServer(
            lambda method, params: {"method": method, "params": params},
            "test-token",
            self.runtime,
        )
        self.port = self.server.start()

    def tearDown(self):
        self.server.stop()
        self.temp.cleanup()

    def _request(self, token=None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return urllib.request.Request(
            f"http://127.0.0.1:{self.port}/rpc",
            data=json.dumps({"method": "mail_list_folders", "params": {}}).encode(),
            headers=headers,
            method="POST",
        )

    def test_rejects_missing_token(self):
        with self.assertRaises(urllib.error.HTTPError) as context:
            urllib.request.urlopen(self._request(), timeout=5)
        self.assertEqual(context.exception.code, 401)

    def test_accepts_valid_token(self):
        with urllib.request.urlopen(
            self._request("test-token"), timeout=5
        ) as response:
            payload = json.loads(response.read())
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["result"]["method"], "mail_list_folders")

    def test_runtime_manifest_never_contains_token(self):
        manifest = self.runtime.read_text(encoding="utf-8")
        self.assertNotIn("test-token", manifest)

    def test_calendar_rpc_and_bridge_preserve_server_errors(self):
        from mcp_bridge import LocalApiClient

        client = LocalApiClient.__new__(LocalApiClient)
        client.url = f"http://127.0.0.1:{self.port}/rpc"
        client.token = "test-token"
        result = client.call("calendar_list_events", {"start": "example"})
        self.assertEqual(result["method"], "calendar_list_events")
        self.assertEqual(result["params"], {"start": "example"})
        def fail(method, params):
            raise ValueError("event changed; query again")
        self.server._server.dispatch = fail
        with self.assertRaisesRegex(RuntimeError, "event changed"):
            client.call("calendar_get_event", {"event_key": "old"})


if __name__ == "__main__":
    unittest.main()
