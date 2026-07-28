from __future__ import annotations

import hmac
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


class _Handler(BaseHTTPRequestHandler):
    server_version = "OutlookSyncLocal/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _authorized(self) -> bool:
        expected = f"Bearer {self.server.api_token}"
        provided = self.headers.get("Authorization", "")
        return hmac.compare_digest(expected, provided)

    def _send(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path != "/health":
            self._send(404, {"error": "not found"})
            return
        if not self._authorized():
            self._send(401, {"error": "unauthorized"})
            return
        self._send(200, {"status": "ok"})

    def do_POST(self) -> None:
        if self.path != "/rpc":
            self._send(404, {"error": "not found"})
            return
        if not self._authorized():
            self._send(401, {"error": "unauthorized"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 2 * 1024 * 1024:
                raise ValueError("invalid request size")
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            method = payload["method"]
            params = payload.get("params") or {}
            result = self.server.dispatch(method, params)
            self._send(200, {"ok": True, "result": result})
        except Exception as exc:
            self._send(
                400,
                {"ok": False, "error": {"type": type(exc).__name__, "message": str(exc)}},
            )


class LocalApiServer:
    def __init__(
        self,
        dispatch,
        api_token: str,
        runtime_file: str | Path,
    ) -> None:
        self.dispatch = dispatch
        self.api_token = api_token
        self.runtime_file = Path(runtime_file)
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int | None:
        return self._server.server_port if self._server else None

    def start(self) -> int:
        if self._server is not None:
            return self._server.server_port
        server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        server.dispatch = self.dispatch
        server.api_token = self.api_token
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
        return server.server_port

    def stop(self) -> None:
        if self._server is None:
            return
        self._server.shutdown()
        self._server.server_close()
        if self._thread:
            self._thread.join(timeout=5)
        self._server = None
        try:
            self.runtime_file.unlink(missing_ok=True)
        except OSError:
            pass
