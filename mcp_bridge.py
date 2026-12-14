from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from src.app_paths import AppPaths
from src.credential_store import CredentialStore
from src.tool_contract import TOOLS
from src.version import APP_VERSION

SERVER_VERSION = APP_VERSION
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def configure_stdio_utf8() -> None:
    """Use the UTF-8 encoding required by the MCP stdio transport."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="strict")


class LocalApiClient:
    def __init__(self) -> None:
        remote_url = os.environ.get("OUTLOOKSYNC_URL", "").strip().rstrip("/")
        remote_token = os.environ.get("OUTLOOKSYNC_TOKEN", "").strip()
        if remote_url and remote_token:
            parsed = urlsplit(remote_url)
            host = (parsed.hostname or "").lower()
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                raise RuntimeError("Invalid OUTLOOKSYNC_URL")
            if host not in LOOPBACK_HOSTS and parsed.scheme != "https":
                raise RuntimeError("Remote OUTLOOKSYNC_URL must use https://")
            self.url = f"{remote_url}/rpc"
            self.token = remote_token
            return

        own_paths = AppPaths.discover()
        runtime = None
        data_root = own_paths.root
        try:
            candidate = json.loads(own_paths.service_file.read_text(encoding="utf-8"))
            if int(candidate.get("api_protocol", 0)) >= 2:
                runtime = candidate
                data_root = Path(candidate["data_dir"]).resolve()
        except (OSError, ValueError, KeyError, TypeError):
            pass
        if runtime is None:
            runtime = json.loads(own_paths.runtime_file.read_text(encoding="utf-8"))
        host = str(runtime.get("host", "127.0.0.1"))
        if host not in {"127.0.0.1", "localhost"}:
            raise RuntimeError("OutlookSync local API must use loopback")
        self.url = f"http://127.0.0.1:{int(runtime['port'])}/rpc"
        token_paths = AppPaths(root=data_root, source_root=data_root.parent)
        self.token = CredentialStore(token_paths).get("local-api-token")
        if not self.token:
            raise RuntimeError("OutlookSync local API token is unavailable")

    def call(self, method: str, params: dict[str, Any]) -> Any:
        request = urllib.request.Request(
            self.url,
            data=json.dumps({"method": method, "params": params}).encode("utf-8"),
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                payload = json.loads(exc.read().decode("utf-8"))
                message = payload.get("error", {}).get("message", "local API call failed")
            except (ValueError, AttributeError):
                message = f"local API returned HTTP {exc.code}"
            raise RuntimeError(message) from exc
        except urllib.error.URLError as exc:
            raise RuntimeError("OutlookSync desktop app is not running or cannot be reached") from exc
        if not payload.get("ok"):
            raise RuntimeError(payload.get("error", {}).get("message", "local API call failed"))
        return payload["result"]


def respond(request_id: Any, result: Any = None, error: dict[str, Any] | None = None) -> None:
    message: dict[str, Any] = {"jsonrpc": "2.0", "id": request_id}
    message["error" if error is not None else "result"] = error if error is not None else result
    sys.stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main() -> int:
    configure_stdio_utf8()
    client: LocalApiClient | None = None
    for line in sys.stdin:
        message: dict[str, Any] = {}
        try:
            message = json.loads(line)
            request_id = message.get("id")
            method = message.get("method")
            if request_id is None:
                continue
            if method == "initialize":
                requested = message.get("params", {}).get("protocolVersion", "2025-06-18")
                respond(request_id, {"protocolVersion": requested, "capabilities": {"tools": {"listChanged": False}}, "serverInfo": {"name": "outlooksync", "version": SERVER_VERSION}})
            elif method == "ping":
                respond(request_id, {})
            elif method == "tools/list":
                respond(request_id, {"tools": TOOLS})
            elif method == "tools/call":
                params = message.get("params", {})
                if client is None:
                    client = LocalApiClient()
                result = client.call(params["name"], params.get("arguments") or {})
                respond(request_id, {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}], "isError": False})
            else:
                respond(request_id, error={"code": -32601, "message": f"method not found: {method}"})
        except Exception as exc:
            respond(message.get("id") if isinstance(message, dict) else None, error={"code": -32000, "message": str(exc)})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
