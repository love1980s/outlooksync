from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import secrets
import shutil
import threading
import time
from datetime import datetime, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlsplit
from uuid import uuid4

from .access_summary import classify_access_kind, summarize_params
from .admin_ui import ADMIN_DASHBOARD_HTML, ADMIN_LOGIN_HTML
from .tool_contract import API_PROTOCOL_VERSION, TOOL_NAMES, TOOLS, capabilities
from .version import APP_VERSION


logger = logging.getLogger(__name__)
ADMIN_COOKIE_NAME = "osync_admin_session"
SESSION_TTL_SECONDS = 7 * 24 * 3600
MAX_BODY_BYTES = 2 * 1024 * 1024


def _safe_ascii_filename(filename: str) -> str:
    cleaned = "".join(
        ch if 32 <= ord(ch) < 127 and ch not in {'"', "\\", ";"} else "_"
        for ch in (filename or "attachment.bin")
    ).strip()
    return cleaned or "attachment.bin"


class _Handler(BaseHTTPRequestHandler):
    server_version = "OutlookSyncLocal/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _client_ip(self) -> str:
        peer = self.client_address[0] if self.client_address else "127.0.0.1"
        if peer in {"127.0.0.1", "::1"}:
            forwarded = self.headers.get("X-Forwarded-For", "").split(",")[0].strip()
            if forwarded:
                return forwarded
        return peer

    def _bearer_token(self) -> str | None:
        header = self.headers.get("Authorization", "")
        parts = header.split(" ", 1)
        if len(parts) != 2 or parts[0].lower() != "bearer":
            return None
        token = parts[1].strip()
        return token or None

    def _authenticate_agent(self) -> dict[str, Any] | None:
        token = self._bearer_token()
        if not token:
            return None
        if hmac.compare_digest(self.server.api_token, token):
            return {
                "agent_id": "local-default",
                "name": "本机默认 Agent (local-api-token)",
                "location": "local",
            }
        storage = self.server.storage
        if storage is not None:
            return storage.authenticate_agent_token(token)
        return None

    def _sign_session(self, expires: int, nonce: str) -> str:
        message = f"{expires}.{nonce}".encode("utf-8")
        secret = self.server.session_secret.encode("utf-8")
        return hmac.new(secret, message, hashlib.sha256).hexdigest()

    def _issue_session_cookie(self) -> str:
        expires = int(time.time()) + SESSION_TTL_SECONDS
        nonce = secrets.token_urlsafe(16)
        sig = self._sign_session(expires, nonce)
        value = f"{expires}.{nonce}.{sig}"
        cookie = (
            f"{ADMIN_COOKIE_NAME}={value}; Path=/; HttpOnly; "
            f"SameSite=Strict; Max-Age={SESSION_TTL_SECONDS}"
        )
        if self.headers.get("X-Forwarded-Proto", "").lower() == "https":
            cookie += "; Secure"
        return cookie

    def _clear_session_cookie(self) -> str:
        return f"{ADMIN_COOKIE_NAME}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"

    def _is_admin_authenticated(self) -> bool:
        raw_cookie = self.headers.get("Cookie", "")
        if not raw_cookie:
            return False
        cookie = SimpleCookie()
        try:
            cookie.load(raw_cookie)
        except Exception:
            return False
        morsel = cookie.get(ADMIN_COOKIE_NAME)
        if not morsel:
            return False
        parts = morsel.value.split(".")
        if len(parts) != 3:
            return False
        expires_text, nonce, provided_sig = parts
        try:
            expires = int(expires_text)
        except ValueError:
            return False
        if expires <= int(time.time()):
            return False
        expected_sig = self._sign_session(expires, nonce)
        return hmac.compare_digest(expected_sig, provided_sig)

    def _read_json_body(self, allow_empty: bool = False) -> Any:
        raw_length = self.headers.get("Content-Length", "0")
        try:
            length = int(raw_length)
        except ValueError as exc:
            raise ValueError("invalid Content-Length") from exc
        if length == 0 and allow_empty:
            return {}
        if length <= 0 or length > MAX_BODY_BYTES:
            raise ValueError("invalid request size")
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _send(
        self,
        status: int,
        payload: Any,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _send_html(
        self,
        status: int,
        html: str,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        body = html.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _send_empty(
        self,
        status: int,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()

    def _dispatch_for_agent(
        self,
        agent: dict[str, Any],
        transport: str,
        method: str,
        params: dict[str, Any] | None,
    ) -> Any:
        effective_params = dict(params or {})
        if method == "mail_plan_actions":
            raw_caller = str(effective_params.get("caller") or "").strip()
            if agent["agent_id"] != "local-default":
                if raw_caller and raw_caller not in {agent["name"], "unknown"}:
                    effective_params["caller"] = f"{agent['name']} ({raw_caller})"
                else:
                    effective_params["caller"] = agent["name"]
            else:
                effective_params["caller"] = raw_caller or "本机默认 Agent"

        started = time.monotonic()
        status = "ok"
        error_text: str | None = None
        try:
            return self.server.dispatch(method, effective_params)
        except Exception as exc:
            status = "error"
            error_text = str(exc)
            raise
        finally:
            duration_ms = int((time.monotonic() - started) * 1000)
            storage = self.server.storage
            if storage is not None:
                client_ip = self._client_ip()
                try:
                    storage.record_access_log(
                        agent_id=agent["agent_id"],
                        agent_name=agent["name"],
                        transport=transport,
                        method=method,
                        access_kind=classify_access_kind(method),
                        summary=summarize_params(method, effective_params),
                        status=status,
                        duration_ms=duration_ms,
                        error=error_text,
                        client_ip=client_ip,
                    )
                    if agent["agent_id"] != "local-default":
                        storage.touch_agent_usage(agent["agent_id"], client_ip)
                except Exception:
                    logger.exception("Failed to persist agent access log")

    def _handle_mcp_message(
        self,
        message: dict[str, Any],
        agent: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, dict[str, str]]:
        if not isinstance(message, dict):
            return (
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32600, "message": "invalid request"},
                },
                {},
            )
        if "id" not in message or message["id"] is None:
            return None, {}
        request_id = message["id"]
        method = message.get("method")
        params = message.get("params") or {}
        if method == "initialize":
            requested = (
                params.get("protocolVersion", "2025-06-18")
                if isinstance(params, dict)
                else "2025-06-18"
            )
            session_id = self.headers.get("MCP-Session-Id") or str(uuid4())
            return (
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {
                        "protocolVersion": requested,
                        "capabilities": {"tools": {"listChanged": False}},
                        "serverInfo": {"name": "outlooksync", "version": APP_VERSION},
                    },
                },
                {"MCP-Session-Id": session_id},
            )
        if method == "ping":
            return {"jsonrpc": "2.0", "id": request_id, "result": {}}, {}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": request_id, "result": {"tools": TOOLS}}, {}
        if method == "tools/call":
            if not isinstance(params, dict):
                return (
                    {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "error": {"code": -32602, "message": "invalid params"},
                    },
                    {},
                )
            tool_name = params.get("name")
            arguments = params.get("arguments") or {}
            if tool_name not in TOOL_NAMES:
                return (
                    {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "result": {
                            "content": [{"type": "text", "text": f"unknown tool: {tool_name}"}],
                            "isError": True,
                        },
                    },
                    {},
                )
            try:
                result = self._dispatch_for_agent(agent, "mcp-http", tool_name, arguments)
                return (
                    {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "result": {
                            "content": [
                                {
                                    "type": "text",
                                    "text": json.dumps(result, ensure_ascii=False, indent=2),
                                }
                            ],
                            "isError": False,
                        },
                    },
                    {},
                )
            except Exception as exc:
                return (
                    {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "result": {
                            "content": [{"type": "text", "text": str(exc)}],
                            "isError": True,
                        },
                    },
                    {},
                )
        return (
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32601, "message": f"method not found: {method}"},
            },
            {},
        )

    def _require_admin_api(self, require_csrf: bool = False) -> bool:
        if not self._is_admin_authenticated():
            self._send(401, {"error": "admin authentication required"})
            return False
        if require_csrf and self.headers.get("X-Requested-With") != "OutlookSyncAdmin":
            self._send(403, {"error": "missing X-Requested-With header"})
            return False
        return True

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        path = parsed.path

        if path == "/mcp":
            self._send(405, {"error": "method not allowed"}, {"Allow": "POST, DELETE"})
            return

        if path == "/admin":
            query = parse_qs(parsed.query)
            code = (query.get("code") or [""])[0]
            if code and self.server.owner.consume_bootstrap_code(code):
                self._send_empty(
                    302,
                    {"Location": "/admin", "Set-Cookie": self._issue_session_cookie()},
                )
                return
            if self._is_admin_authenticated():
                self._send_html(200, ADMIN_DASHBOARD_HTML)
            else:
                self._send_html(200, ADMIN_LOGIN_HTML)
            return

        if path.startswith("/admin/api/"):
            if not self._require_admin_api(require_csrf=False):
                return
            self._handle_admin_get(path, parse_qs(parsed.query))
            return

        if path.startswith("/attachments/"):
            download_id = path[len("/attachments/") :].strip("/")
            self._handle_attachment_download(download_id)
            return

        if path not in {"/health", "/capabilities"}:
            self._send(404, {"error": "not found"})
            return
        agent = self._authenticate_agent()
        if agent is None:
            self._send(401, {"error": "unauthorized"})
            return
        if path == "/capabilities":
            self._send(200, self.server.capabilities)
        else:
            self._send(
                200,
                {
                    "status": "ok",
                    "app_version": APP_VERSION,
                    "api_protocol": API_PROTOCOL_VERSION,
                    "tool_count": self.server.capabilities["tool_count"],
                },
            )

    def do_POST(self) -> None:
        parsed = urlsplit(self.path)
        path = parsed.path

        if path == "/admin/api/login":
            if self.headers.get("X-Requested-With") != "OutlookSyncAdmin":
                self._send(403, {"error": "missing X-Requested-With header"})
                return
            ip = self._client_ip()
            if self.server.owner.is_login_rate_limited(ip):
                self._send(429, {"error": "尝试次数过多，请稍后再试"})
                return
            try:
                payload = self._read_json_body()
                passcode = str((payload or {}).get("passcode") or "")
            except Exception:
                self._send(400, {"error": "invalid request body"})
                return
            if not passcode or not hmac.compare_digest(
                self.server.admin_passcode, passcode
            ):
                self.server.owner.record_login_failure(ip)
                self._send(401, {"error": "管理口令错误"})
                return
            self.server.owner.clear_login_failures(ip)
            self._send(
                200,
                {"ok": True},
                {"Set-Cookie": self._issue_session_cookie()},
            )
            return

        if path == "/admin/api/logout":
            if self.headers.get("X-Requested-With") != "OutlookSyncAdmin":
                self._send(403, {"error": "missing X-Requested-With header"})
                return
            self._send(200, {"ok": True}, {"Set-Cookie": self._clear_session_cookie()})
            return

        if path.startswith("/admin/api/"):
            if not self._require_admin_api(require_csrf=True):
                return
            self._handle_admin_post(path)
            return

        if path == "/mcp":
            agent = self._authenticate_agent()
            if agent is None:
                self._send(401, {"error": "unauthorized"})
                return
            try:
                payload = self._read_json_body()
            except Exception as exc:
                self._send(
                    400,
                    {
                        "jsonrpc": "2.0",
                        "id": None,
                        "error": {"code": -32700, "message": str(exc)},
                    },
                )
                return
            if isinstance(payload, list):
                responses = []
                extra_headers: dict[str, str] = {}
                for item in payload:
                    reply, hdrs = self._handle_mcp_message(item, agent)
                    extra_headers.update(hdrs)
                    if reply is not None:
                        responses.append(reply)
                if not responses:
                    self._send_empty(202, extra_headers)
                else:
                    self._send(200, responses, extra_headers)
                return
            reply, extra_headers = self._handle_mcp_message(payload, agent)
            if reply is None:
                self._send_empty(202, extra_headers)
            else:
                self._send(200, reply, extra_headers)
            return

        if path != "/rpc":
            self._send(404, {"error": "not found"})
            return
        agent = self._authenticate_agent()
        if agent is None:
            self._send(401, {"error": "unauthorized"})
            return
        try:
            payload = self._read_json_body()
            method = payload["method"]
            params = payload.get("params") or {}
            result = self._dispatch_for_agent(agent, "rpc", method, params)
            self._send(200, {"ok": True, "result": result})
        except Exception as exc:
            self._send(
                400,
                {"ok": False, "error": {"type": type(exc).__name__, "message": str(exc)}},
            )

    def do_DELETE(self) -> None:
        parsed = urlsplit(self.path)
        if parsed.path != "/mcp":
            self._send(404, {"error": "not found"})
            return
        agent = self._authenticate_agent()
        if agent is None:
            self._send(401, {"error": "unauthorized"})
            return
        self._send_empty(204)

    def _handle_attachment_download(self, download_id: str) -> None:
        agent = self._authenticate_agent()
        if agent is None and self._is_admin_authenticated():
            agent = {
                "agent_id": "admin-ui",
                "name": "管理台下载",
                "location": "local",
            }
        if agent is None:
            self._send(401, {"error": "unauthorized"})
            return
        storage = self.server.storage
        if storage is None or not download_id:
            self._send(404, {"error": "attachment not found"})
            return
        record = storage.get_attachment_download(download_id)
        if record is None:
            self._send(404, {"error": "attachment not found or expired"})
            return
        base_dir = self.server.owner.attachment_dir.resolve()
        target = Path(record["file_path"]).resolve()
        if not target.is_relative_to(base_dir):
            self._send(403, {"error": "forbidden attachment path"})
            return
        if not target.is_file():
            self._send(404, {"error": "attachment file missing"})
            return

        started = time.monotonic()
        size = target.stat().st_size
        filename = record["filename"]
        ascii_name = _safe_ascii_filename(filename)
        encoded_name = quote(filename, safe="")
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header(
            "Content-Disposition",
            f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{encoded_name}",
        )
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        with target.open("rb") as handle:
            shutil.copyfileobj(handle, self.wfile)

        client_ip = self._client_ip()
        try:
            storage.record_access_log(
                agent_id=agent["agent_id"],
                agent_name=agent["name"],
                transport="attachment-download",
                method="mail_download_attachment",
                access_kind="read",
                summary=f"filename={filename} ({size} bytes)",
                status="ok",
                duration_ms=int((time.monotonic() - started) * 1000),
                client_ip=client_ip,
            )
            if agent["agent_id"] not in {"local-default", "admin-ui"}:
                storage.touch_agent_usage(agent["agent_id"], client_ip)
        except Exception:
            logger.exception("Failed to log attachment download")

    def _handle_admin_get(self, path: str, query: dict[str, list[str]]) -> None:
        storage = self.server.storage
        if path == "/admin/api/overview":
            remote_base_url = self.server.owner.get_remote_base_url()
            pending_count = len(storage.list_pending_batches()) if storage else 0
            agents = storage.list_authorized_agents() if storage else []
            active_count = sum(1 for item in agents if item["status"] == "active")
            self._send(
                200,
                {
                    "app_version": APP_VERSION,
                    "api_protocol": API_PROTOCOL_VERSION,
                    "port": self.server.server_port,
                    "remote_base_url": remote_base_url,
                    "pending_count": pending_count,
                    "active_agent_count": active_count,
                },
            )
            return

        if path == "/admin/api/agents":
            local_stats = (
                storage.get_local_default_stats()
                if storage
                else {"last_used_at": None, "read_count": 0, "write_count": 0}
            )
            builtin = {
                "agent_id": "local-default",
                "name": "本机默认 Agent (local-api-token)",
                "location": "local",
                "token_prefix": "local-api-token",
                "status": "active",
                "created_at": None,
                "last_used_at": local_stats["last_used_at"],
                "last_client_ip": "127.0.0.1",
                "revoked_at": None,
                "read_count": local_stats["read_count"],
                "write_count": local_stats["write_count"],
                "builtin": True,
            }
            others = storage.list_authorized_agents() if storage else []
            self._send(200, {"agents": [builtin, *others]})
            return

        if path == "/admin/api/logs":
            if storage is None:
                self._send(200, {"logs": []})
                return
            try:
                limit = int((query.get("limit") or ["150"])[0])
            except ValueError:
                limit = 150
            logs = storage.list_access_logs(
                limit=limit,
                agent_id=(query.get("agent_id") or [None])[0] or None,
                access_kind=(query.get("access_kind") or [None])[0] or None,
                status=(query.get("status") or [None])[0] or None,
            )
            self._send(200, {"logs": logs})
            return

        if path == "/admin/api/approvals":
            batches = storage.list_action_batches(limit=50) if storage else []
            self._send(200, {"batches": batches})
            return

        self._send(404, {"error": "not found"})

    def _handle_admin_post(self, path: str) -> None:
        storage = self.server.storage
        try:
            payload = self._read_json_body(allow_empty=True) or {}
        except Exception as exc:
            self._send(400, {"error": str(exc)})
            return

        if path == "/admin/api/settings":
            url = str(payload.get("remote_base_url") or "").strip().rstrip("/")
            if url and not url.startswith("https://"):
                self._send(400, {"error": "远端地址必须以 https:// 开头"})
                return
            self.server.owner.set_remote_base_url(url)
            self._send(200, {"ok": True, "remote_base_url": url})
            return

        if path == "/admin/api/agents":
            if storage is None:
                self._send(500, {"error": "storage unavailable"})
                return
            try:
                agent, token = storage.create_authorized_agent(
                    name=str(payload.get("name") or ""),
                    location=str(payload.get("location") or "remote"),
                )
            except ValueError as exc:
                self._send(400, {"error": str(exc)})
                return
            self._send(201, {"agent": agent, "token": token})
            return

        if path.startswith("/admin/api/agents/") and path.endswith("/revoke"):
            if storage is None:
                self._send(500, {"error": "storage unavailable"})
                return
            agent_id = path[len("/admin/api/agents/") : -len("/revoke")].strip("/")
            if not agent_id or not storage.revoke_authorized_agent(agent_id):
                self._send(404, {"error": "agent not found or already revoked"})
                return
            self._send(200, {"ok": True})
            return

        if path.startswith("/admin/api/approvals/"):
            mail_service = self.server.mail_service
            if mail_service is None:
                self._send(500, {"error": "mail service unavailable"})
                return
            rest = path[len("/admin/api/approvals/") :]
            parts = rest.split("/")
            if len(parts) != 2 or not parts[0]:
                self._send(404, {"error": "not found"})
                return
            batch_id, action = parts
            try:
                if action == "approve":
                    self._send(200, mail_service.approve_and_execute(batch_id))
                elif action == "reject":
                    mail_service.reject(batch_id)
                    self._send(200, {"ok": True})
                elif action == "undo":
                    self._send(200, mail_service.undo_batch(batch_id))
                else:
                    self._send(404, {"error": "not found"})
            except KeyError as exc:
                self._send(404, {"error": str(exc)})
            except ValueError as exc:
                self._send(400, {"error": str(exc)})
            return

        self._send(404, {"error": "not found"})


class LocalApiServer:
    def __init__(
        self,
        dispatch,
        api_token: str,
        runtime_file: str | Path,
        service_file: str | Path | None = None,
        source_root: str | Path | None = None,
        data_root: str | Path | None = None,
        port: int = 0,
        storage=None,
        mail_service=None,
        config_manager=None,
        credential_store=None,
        attachment_dir: str | Path | None = None,
        admin_passcode: str | None = None,
        session_secret: str | None = None,
    ) -> None:
        self.dispatch = dispatch
        self.api_token = api_token
        self.runtime_file = Path(runtime_file)
        self.service_file = Path(service_file) if service_file else None
        self.source_root = (
            Path(source_root).resolve()
            if source_root
            else self.runtime_file.parent.parent.resolve()
        )
        self.data_root = (
            Path(data_root).resolve()
            if data_root
            else self.runtime_file.parent.resolve()
        )
        self.requested_port = int(port or 0)
        self.storage = storage
        self.mail_service = mail_service
        self.config_manager = config_manager
        self.credential_store = credential_store
        self.attachment_dir = (
            Path(attachment_dir).resolve()
            if attachment_dir
            else (self.data_root / "attachments").resolve()
        )
        if admin_passcode:
            self.admin_passcode = admin_passcode
        elif credential_store is not None:
            self.admin_passcode = credential_store.get_or_create_admin_passcode()
        else:
            self.admin_passcode = secrets.token_urlsafe(18)

        if session_secret:
            self.session_secret = session_secret
        elif credential_store is not None:
            self.session_secret = credential_store.get_or_create_session_secret()
        else:
            self.session_secret = secrets.token_urlsafe(32)

        self._remote_base_url = ""
        if self.config_manager is not None:
            try:
                cfg = self.config_manager.load(include_secrets=False)
                self._remote_base_url = str(
                    (cfg.get("api") or {}).get("remote_base_url") or ""
                ).strip()
            except Exception:
                pass

        self._bootstrap_codes: dict[str, float] = {}
        self._login_failures: dict[str, list[float]] = {}
        self._state_lock = threading.Lock()
        self.capabilities = capabilities()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int | None:
        return self._server.server_port if self._server else None

    def get_remote_base_url(self) -> str:
        if self.config_manager is not None:
            try:
                cfg = self.config_manager.load(include_secrets=False)
                return str((cfg.get("api") or {}).get("remote_base_url") or "").strip()
            except Exception:
                pass
        return self._remote_base_url

    def set_remote_base_url(self, url: str) -> None:
        self._remote_base_url = url
        if self.config_manager is not None:
            self.config_manager.update({"api": {"remote_base_url": url}})

    def create_admin_login_url(self) -> str:
        if self.port is None:
            raise RuntimeError("Local API server is not started")
        code = secrets.token_urlsafe(24)
        expires = time.time() + 60
        with self._state_lock:
            now = time.time()
            self._bootstrap_codes = {
                k: v for k, v in self._bootstrap_codes.items() if v > now
            }
            self._bootstrap_codes[code] = expires
        return f"http://127.0.0.1:{self.port}/admin?code={code}"

    def consume_bootstrap_code(self, code: str) -> bool:
        with self._state_lock:
            now = time.time()
            self._bootstrap_codes = {
                k: v for k, v in self._bootstrap_codes.items() if v > now
            }
            expires = self._bootstrap_codes.pop(code, None)
            return expires is not None and expires > now

    def is_login_rate_limited(self, ip: str) -> bool:
        with self._state_lock:
            cutoff = time.time() - 60
            attempts = [ts for ts in self._login_failures.get(ip, []) if ts > cutoff]
            self._login_failures[ip] = attempts
            return len(attempts) >= 5

    def record_login_failure(self, ip: str) -> None:
        with self._state_lock:
            cutoff = time.time() - 60
            attempts = [ts for ts in self._login_failures.get(ip, []) if ts > cutoff]
            attempts.append(time.time())
            self._login_failures[ip] = attempts

    def clear_login_failures(self, ip: str) -> None:
        with self._state_lock:
            self._login_failures.pop(ip, None)

    def start(self) -> int:
        if self._server is not None:
            return self._server.server_port
        try:
            server = ThreadingHTTPServer(("127.0.0.1", self.requested_port), _Handler)
        except OSError as exc:
            if self.requested_port <= 0:
                raise
            logger.warning(
                "Configured API port %s is unavailable (%s); falling back to ephemeral port",
                self.requested_port,
                exc,
            )
            server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)

        server.dispatch = self.dispatch
        server.api_token = self.api_token
        server.capabilities = self.capabilities
        server.storage = self.storage
        server.mail_service = self.mail_service
        server.admin_passcode = self.admin_passcode
        server.session_secret = self.session_secret
        server.owner = self

        self._server = server
        self._thread = threading.Thread(
            target=server.serve_forever,
            name="OutlookSyncLocalApi",
            daemon=True,
        )
        self._thread.start()
        self.runtime_file.parent.mkdir(parents=True, exist_ok=True)
        self.runtime_file.write_text(
            json.dumps(
                {
                    "host": "127.0.0.1",
                    "port": server.server_port,
                    "protocol": 1,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        if self.service_file:
            self.service_file.parent.mkdir(parents=True, exist_ok=True)
            self.service_file.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "app_version": APP_VERSION,
                        "api_protocol": API_PROTOCOL_VERSION,
                        "host": "127.0.0.1",
                        "port": server.server_port,
                        "pid": os.getpid(),
                        "started_at": datetime.now(timezone.utc).isoformat(),
                        "source_dir": str(self.source_root),
                        "data_dir": str(self.data_root),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
        return server.server_port

    def stop(self) -> None:
        if self._server is None:
            return
        stopped_port = self._server.server_port
        self._server.shutdown()
        self._server.server_close()
        if self._thread:
            self._thread.join(timeout=5)
        self._server = None
        try:
            self.runtime_file.unlink(missing_ok=True)
        except OSError:
            pass
        if self.service_file:
            try:
                current = json.loads(self.service_file.read_text(encoding="utf-8"))
                if int(current.get("port", -1)) == stopped_port:
                    self.service_file.unlink(missing_ok=True)
            except (OSError, ValueError, TypeError):
                pass
