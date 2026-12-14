import json
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

from src.local_api import LocalApiServer
from src.version import APP_VERSION


class LocalApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.runtime = Path(self.temp.name) / "runtime.json"
        self.service_file = Path(self.temp.name) / "user" / "service.json"
        self.server = LocalApiServer(
            lambda method, params: {"method": method, "params": params},
            "test-token",
            self.runtime,
            service_file=self.service_file,
            source_root=Path(self.temp.name) / "program",
            data_root=Path(self.temp.name) / "data",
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

    def _get(self, path, token=None):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        return urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", headers=headers)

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
        service = json.loads(self.service_file.read_text(encoding="utf-8"))
        self.assertNotIn("test-token", json.dumps(service))
        self.assertEqual(service["app_version"], APP_VERSION)
        self.assertEqual(service["api_protocol"], 2)
        self.assertEqual(service["port"], self.port)

    def test_health_and_capabilities_share_contract(self):
        with urllib.request.urlopen(self._get("/health", "test-token"), timeout=5) as response:
            health = json.loads(response.read())
        with urllib.request.urlopen(self._get("/capabilities", "test-token"), timeout=5) as response:
            contract = json.loads(response.read())
        self.assertEqual(health["app_version"], APP_VERSION)
        self.assertEqual(health["api_protocol"], 2)
        self.assertEqual(health["tool_count"], 9)
        self.assertEqual(contract["tool_count"], 9)
        self.assertEqual(health["tool_count"], len(contract["tools"]))

    def test_stop_removes_only_its_service_locator(self):
        self.server.stop()
        self.assertFalse(self.runtime.exists())
        self.assertFalse(self.service_file.exists())
        self.server._server = None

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

    def test_bridge_prefers_user_service_locator_and_active_data_token(self):
        from mcp_bridge import LocalApiClient
        from src.app_paths import AppPaths

        with patch.dict("os.environ", {"LOCALAPPDATA": str(Path(self.temp.name) / "local")}):
            own = AppPaths(Path(self.temp.name) / "other-data", Path(self.temp.name) / "other")
            own.user_state_dir.mkdir(parents=True, exist_ok=True)
            own.service_file.write_text(
                json.dumps(
                    {
                        "api_protocol": 2,
                        "host": "127.0.0.1",
                        "port": self.port,
                        "data_dir": str(Path(self.temp.name) / "active-data"),
                    }
                ),
                encoding="utf-8",
            )
            with (
                patch("mcp_bridge.AppPaths.discover", return_value=own),
                patch("mcp_bridge.CredentialStore.get", return_value="test-token") as get_token,
            ):
                client = LocalApiClient()
        self.assertEqual(client.url, f"http://127.0.0.1:{self.port}/rpc")
        self.assertEqual(get_token.call_count, 1)
        self.assertEqual(
            get_token.call_args_list[0].args,
            ("local-api-token",),
        )


if __name__ == "__main__":
    unittest.main()
