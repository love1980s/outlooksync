import http.cookiejar
import json
import socket
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from src.app_paths import AppPaths
from src.config_manager import ConfigManager
from src.credential_store import CredentialStore
from src.local_api import LocalApiServer
from src.mail_service import MailService
from src.storage import Storage
from src.tool_contract import TOOL_NAMES
from src.version import APP_VERSION


class FakeWorker:
    def __init__(self, attachment_file: Path | None = None):
        self.attachment_file = attachment_file
        self.executed = []

    def call(self, method, params=None, timeout=60):
        params = params or {}
        if method == "list_folders":
            return [{"name": "收件箱", "folder_id": "f1", "store_id": "s1"}]
        if method == "search":
            return {
                "messages": [
                    {
                        "message_key": "k-1",
                        "store_id": "s1",
                        "folder_id": "f1",
                        "subject": "项目周报 <script>alert(1)</script>",
                        "sender_name": "Alice",
                        "sender_email": "alice@example.com",
                        "received_at": "2026-12-14T08:00:00+00:00",
                        "unread": True,
                        "has_attachments": True,
                        "categories": [],
                    }
                ],
                "next_cursor": None,
                "scanned": 1,
            }
        if method == "export_attachment":
            dest_root = Path(params["destination_root"])
            dest_root.mkdir(parents=True, exist_ok=True)
            out = dest_root / "report.pdf"
            out.write_bytes(b"%PDF-1.4\nhello-attachment")
            return {"path": str(out), "filename": "report.pdf", "size": out.stat().st_size}
        if method == "execute_actions":
            self.executed.append(params["actions"])
            results = []
            for idx, action in enumerate(params["actions"]):
                results.append(
                    {
                        "index": idx,
                        "type": action["type"],
                        "target": action.get("message_key"),
                        "status": "completed",
                        "before": {"unread": True, "categories": ""},
                        "after": {"message_key": action.get("message_key", "m1")},
                    }
                )
            return results
        raise KeyError(method)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class RemoteMcpAndAdminTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.paths = AppPaths(root=self.root / "data", source_root=self.root)
        self.paths.ensure()
        self.credentials = CredentialStore(self.paths)
        self.config_manager = ConfigManager(self.paths, self.credentials)
        self.storage = Storage(self.paths.database_file)
        self.worker = FakeWorker()
        self.mail_service = MailService(self.worker, self.storage, self.paths)
        self.api_token = self.credentials.get_or_create_api_token()
        self.admin_passcode = self.credentials.get_or_create_admin_passcode()
        self.server = LocalApiServer(
            self.mail_service.dispatch,
            self.api_token,
            self.paths.runtime_file,
            service_file=self.root / "user" / "service.json",
            source_root=self.paths.source_root,
            data_root=self.paths.root,
            port=0,
            storage=self.storage,
            mail_service=self.mail_service,
            config_manager=self.config_manager,
            credential_store=self.credentials,
            attachment_dir=self.paths.attachment_dir,
        )
        self.port = self.server.start()

    def tearDown(self):
        self.server.stop()
        self.temp.cleanup()

    def _mcp_post(self, payload, token=None, headers=None):
        req_headers = {"Content-Type": "application/json"}
        if token:
            req_headers["Authorization"] = f"Bearer {token}"
        if headers:
            req_headers.update(headers)
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/mcp",
            data=json.dumps(payload).encode("utf-8"),
            headers=req_headers,
            method="POST",
        )
        return urllib.request.urlopen(req, timeout=5)

    def _admin_opener(self):
        jar = http.cookiejar.CookieJar()
        return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    def _login_admin(self, opener):
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/admin/api/login",
            data=json.dumps({"passcode": self.admin_passcode}).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "X-Requested-With": "OutlookSyncAdmin",
            },
            method="POST",
        )
        with opener.open(req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)

    def test_fixed_port_binding_and_conflict_fallback(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as occupied:
            occupied.bind(("127.0.0.1", 0))
            busy_port = occupied.getsockname()[1]
            second_temp = tempfile.TemporaryDirectory()
            try:
                srv = LocalApiServer(
                    lambda m, p: {},
                    "tok",
                    Path(second_temp.name) / "runtime.json",
                    port=busy_port,
                )
                actual = srv.start()
                self.assertNotEqual(actual, busy_port)
                self.assertGreater(actual, 0)
                srv.stop()
            finally:
                second_temp.cleanup()

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
            free_port = probe.getsockname()[1]
        second_temp = tempfile.TemporaryDirectory()
        try:
            srv = LocalApiServer(
                lambda m, p: {},
                "tok",
                Path(second_temp.name) / "runtime.json",
                port=free_port,
            )
            actual = srv.start()
            self.assertEqual(actual, free_port)
            srv.stop()
        finally:
            second_temp.cleanup()

    def test_streamable_http_mcp_lifecycle_and_errors(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._mcp_post({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(ctx.exception.code, 401)

        with self._mcp_post(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            token=self.api_token,
        ) as resp:
            self.assertEqual(resp.status, 200)
            self.assertTrue(resp.headers.get("MCP-Session-Id"))
            init_body = json.loads(resp.read())
            self.assertEqual(init_body["result"]["serverInfo"]["version"], APP_VERSION)

        with self._mcp_post(
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            token=self.api_token,
        ) as resp:
            self.assertEqual(resp.status, 202)

        with self._mcp_post({"jsonrpc": "2.0", "id": 2, "method": "ping"}, token=self.api_token) as resp:
            self.assertEqual(json.loads(resp.read())["result"], {})

        with self._mcp_post({"jsonrpc": "2.0", "id": 3, "method": "tools/list"}, token=self.api_token) as resp:
            tools = json.loads(resp.read())["result"]["tools"]
            self.assertEqual({t["name"] for t in tools}, TOOL_NAMES)

        with self._mcp_post(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "mail_list_folders", "arguments": {}},
            },
            token=self.api_token,
        ) as resp:
            call_res = json.loads(resp.read())["result"]
            self.assertFalse(call_res["isError"])
            self.assertEqual(json.loads(call_res["content"][0]["text"])[0]["name"], "收件箱")

        with self._mcp_post(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "unknown_tool", "arguments": {}},
            },
            token=self.api_token,
        ) as resp:
            err_res = json.loads(resp.read())["result"]
            self.assertTrue(err_res["isError"])

        with self._mcp_post({"jsonrpc": "2.0", "id": 6, "method": "bad/method"}, token=self.api_token) as resp:
            rpc_err = json.loads(resp.read())
            self.assertEqual(rpc_err["error"]["code"], -32601)

        with self.assertRaises(urllib.error.HTTPError) as get_ctx:
            urllib.request.urlopen(f"http://127.0.0.1:{self.port}/mcp", timeout=5)
        self.assertEqual(get_ctx.exception.code, 405)

        del_req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/mcp",
            headers={"Authorization": f"Bearer {self.api_token}"},
            method="DELETE",
        )
        with urllib.request.urlopen(del_req, timeout=5) as resp:
            self.assertEqual(resp.status, 204)

    def test_agent_bearer_tokens_are_rejected_by_admin_endpoints(self):
        _, remote_token = self.storage.create_authorized_agent("my-laptop-codex", "remote")
        for tok in (self.api_token, remote_token):
            for path, method in (
                ("/admin/api/overview", "GET"),
                ("/admin/api/agents", "GET"),
                ("/admin/api/approvals", "GET"),
                ("/admin/api/agents", "POST"),
                ("/admin/api/approvals/b1/approve", "POST"),
            ):
                req = urllib.request.Request(
                    f"http://127.0.0.1:{self.port}{path}",
                    data=b"{}" if method == "POST" else None,
                    headers={
                        "Authorization": f"Bearer {tok}",
                        "Content-Type": "application/json",
                        "X-Requested-With": "OutlookSyncAdmin",
                    },
                    method=method,
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(req, timeout=5)
                self.assertEqual(ctx.exception.code, 401)

    def test_multi_agent_auth_audit_revocation_and_remote_approval_flow(self):
        opener = self._admin_opener()
        self._login_admin(opener)

        # Configure remote base URL
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/admin/api/settings",
            data=json.dumps({"remote_base_url": "https://my-host.tailnet.ts.net"}).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Requested-With": "OutlookSyncAdmin"},
            method="POST",
        )
        with opener.open(req, timeout=5) as resp:
            self.assertEqual(json.loads(resp.read())["remote_base_url"], "https://my-host.tailnet.ts.net")

        # Create remote agent via admin API
        create_req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/admin/api/agents",
            data=json.dumps({"name": "my-laptop-codex", "location": "remote"}).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Requested-With": "OutlookSyncAdmin"},
            method="POST",
        )
        with opener.open(create_req, timeout=5) as resp:
            created = json.loads(resp.read())
        agent_id = created["agent"]["agent_id"]
        agent_token = created["token"]
        self.assertTrue(agent_token.startswith("osync_"))

        # Call mail_search + mail_plan_actions via /mcp as remote agent
        with self._mcp_post(
            {
                "jsonrpc": "2.0",
                "id": 10,
                "method": "tools/call",
                "params": {"name": "mail_search", "arguments": {"days": 3, "unread": True}},
            },
            token=agent_token,
            headers={"X-Forwarded-For": "100.64.0.2"},
        ) as resp:
            self.assertEqual(resp.status, 200)

        with self._mcp_post(
            {
                "jsonrpc": "2.0",
                "id": 11,
                "method": "tools/call",
                "params": {
                    "name": "mail_plan_actions",
                    "arguments": {
                        "caller": "spoofed-name",
                        "actions": [
                            {"type": "set_categories", "message_key": "k-1", "categories": ["AI - Focus"]}
                        ],
                    },
                },
            },
            token=agent_token,
            headers={"X-Forwarded-For": "100.64.0.2"},
        ) as resp:
            plan_payload = json.loads(json.loads(resp.read())["result"]["content"][0]["text"])
        batch_id = plan_payload["batch_id"]
        self.assertIn("my-laptop-codex", plan_payload["caller"])

        # Inspect logs and approvals via admin API
        with opener.open(f"http://127.0.0.1:{self.port}/admin/api/logs?agent_id={agent_id}", timeout=5) as resp:
            logs = json.loads(resp.read())["logs"]
        self.assertEqual(len(logs), 2)
        self.assertEqual({l["access_kind"] for l in logs}, {"read", "write"})
        self.assertTrue(all(l["client_ip"] == "100.64.0.2" for l in logs))
        self.assertNotIn(agent_token, json.dumps(logs))

        with opener.open(f"http://127.0.0.1:{self.port}/admin/api/approvals", timeout=5) as resp:
            batches = json.loads(resp.read())["batches"]
        self.assertEqual(batches[0]["actions"][0]["target_preview"]["subject"], "项目周报 <script>alert(1)</script>")

        # Approve and undo remotely
        approve_req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/admin/api/approvals/{batch_id}/approve",
            data=b"{}",
            headers={"Content-Type": "application/json", "X-Requested-With": "OutlookSyncAdmin"},
            method="POST",
        )
        with opener.open(approve_req, timeout=5) as resp:
            self.assertEqual(json.loads(resp.read())["completed"], 1)

        undo_req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/admin/api/approvals/{batch_id}/undo",
            data=b"{}",
            headers={"Content-Type": "application/json", "X-Requested-With": "OutlookSyncAdmin"},
            method="POST",
        )
        with opener.open(undo_req, timeout=5) as resp:
            self.assertEqual(json.loads(resp.read())["completed"], 1)

        # Revoke agent -> immediate 401
        revoke_req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/admin/api/agents/{agent_id}/revoke",
            data=b"{}",
            headers={"Content-Type": "application/json", "X-Requested-With": "OutlookSyncAdmin"},
            method="POST",
        )
        with opener.open(revoke_req, timeout=5) as resp:
            self.assertTrue(json.loads(resp.read())["ok"])

        with self.assertRaises(urllib.error.HTTPError) as revoked_ctx:
            self._mcp_post({"jsonrpc": "2.0", "id": 12, "method": "ping"}, token=agent_token)
        self.assertEqual(revoked_ctx.exception.code, 401)

    def test_bootstrap_url_and_attachment_download_security(self):
        bootstrap_url = self.server.create_admin_login_url()
        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(jar),
            NoRedirect(),
        )
        try:
            opener.open(bootstrap_url, timeout=5)
            self.fail("Expected 302 redirect")
        except urllib.error.HTTPError as exc:
            self.assertEqual(exc.code, 302)
        with opener.open(f"http://127.0.0.1:{self.port}/admin/api/overview", timeout=5) as resp:
            self.assertEqual(json.loads(resp.read())["port"], self.port)

        # Export attachment and download it
        with self._mcp_post(
            {
                "jsonrpc": "2.0",
                "id": 20,
                "method": "tools/call",
                "params": {"name": "mail_export_attachment", "arguments": {"message_key": "k-1", "attachment_id": 1}},
            },
            token=self.api_token,
        ) as resp:
            exported = json.loads(json.loads(resp.read())["result"]["content"][0]["text"])
        dl_path = exported["download_path"]

        dl_req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{dl_path}",
            headers={"Authorization": f"Bearer {self.api_token}"},
        )
        with urllib.request.urlopen(dl_req, timeout=5) as resp:
            self.assertEqual(resp.read(), b"%PDF-1.4\nhello-attachment")

        # Path traversal guard
        outside = self.root / "secret.txt"
        outside.write_text("top-secret", encoding="utf-8")
        bad = self.storage.create_attachment_download(str(outside), "secret.txt", 10)
        bad_req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{bad['download_path']}",
            headers={"Authorization": f"Bearer {self.api_token}"},
        )
        with self.assertRaises(urllib.error.HTTPError) as forbid_ctx:
            urllib.request.urlopen(bad_req, timeout=5)
        self.assertEqual(forbid_ctx.exception.code, 403)


if __name__ == "__main__":
    unittest.main()
