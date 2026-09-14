from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from typing import Any

from src.app_paths import AppPaths
from src.credential_store import CredentialStore
from src.version import APP_VERSION


SERVER_VERSION = APP_VERSION


def configure_stdio_utf8() -> None:
    """Use the UTF-8 encoding required by the MCP stdio transport."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="strict")


TOOLS = [
    {
        "name": "calendar_list_events",
        "description": "Read default Outlook calendar occurrences overlapping a timezone-aware time range (maximum 366 days). All-day end dates are exclusive. Check incomplete and warnings; live pagination is not a snapshot.",
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
        "inputSchema": {
            "type": "object",
            "properties": {
                "start": {"type": "string", "format": "date-time"},
                "end": {"type": "string", "format": "date-time"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 50},
                "cursor": {"type": "string"},
            },
            "required": ["start", "end"],
            "additionalProperties": False,
        },
    },
    {
        "name": "calendar_get_event",
        "description": "Read one default Outlook calendar occurrence including body and attendees. Use event_key from calendar_list_events; query again if the event moved or was deleted.",
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
        "inputSchema": {
            "type": "object",
            "properties": {"event_key": {"type": "string"}},
            "required": ["event_key"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mail_list_folders",
        "description": "List Outlook mail folders available to the local user.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "mail_search",
        "description": "Search Outlook messages. Defaults to Inbox and the last 30 days.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "folder_id": {"type": "string"},
                "store_id": {"type": "string"},
                "sender": {"type": "string"},
                "text": {"type": "string"},
                "days": {"type": "integer", "minimum": 1, "maximum": 3650},
                "unread": {"type": "boolean"},
                "has_attachments": {"type": "boolean"},
                "categories": {"type": "array", "items": {"type": "string"}},
                "limit": {"type": "integer", "minimum": 1, "maximum": 200},
                "cursor": {"type": "integer", "minimum": 0},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "mail_get_message",
        "description": "Read one Outlook message, including body, by opaque message key.",
        "inputSchema": {
            "type": "object",
            "properties": {"message_key": {"type": "string"}},
            "required": ["message_key"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mail_list_attachments",
        "description": "List attachment metadata for one Outlook message.",
        "inputSchema": {
            "type": "object",
            "properties": {"message_key": {"type": "string"}},
            "required": ["message_key"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mail_export_attachment",
        "description": "Export one attachment to a temporary local path retained for 24 hours.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "message_key": {"type": "string"},
                "attachment_id": {"type": "integer", "minimum": 1},
            },
            "required": ["message_key", "attachment_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mail_plan_actions",
        "description": (
            "Create a reviewable batch of safe Outlook actions. The batch does not "
            "execute until the user approves it in the OutlookSync tray application."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "caller": {"type": "string"},
                "actions": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 100,
                    "items": {
                        "type": "object",
                        "properties": {
                            "type": {
                                "type": "string",
                                "enum": [
                                    "mark_read",
                                    "set_categories",
                                    "move",
                                    "create_draft",
                                ],
                            },
                            "message_key": {"type": "string"},
                            "read": {"type": "boolean"},
                            "categories": {
                                "type": "array",
                                "items": {"type": "string"},
                            },
                            "folder_id": {"type": "string"},
                            "store_id": {"type": "string"},
                            "to": {"type": "string"},
                            "cc": {"type": "string"},
                            "subject": {"type": "string"},
                            "body": {"type": "string"},
                        },
                        "required": ["type"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["actions"],
            "additionalProperties": False,
        },
    },
    {
        "name": "mail_get_action_status",
        "description": "Get approval and execution status for an action batch.",
        "inputSchema": {
            "type": "object",
            "properties": {"batch_id": {"type": "string"}},
            "required": ["batch_id"],
            "additionalProperties": False,
        },
    },
]


class LocalApiClient:
    def __init__(self) -> None:
        paths = AppPaths.discover()
        runtime = json.loads(paths.runtime_file.read_text(encoding="utf-8"))
        self.url = f"http://127.0.0.1:{int(runtime['port'])}/rpc"
        self.token = CredentialStore().get("local-api-token")
        if not self.token:
            raise RuntimeError("OutlookSync local API token is unavailable")

    def call(self, method: str, params: dict[str, Any]) -> Any:
        request = urllib.request.Request(
            self.url,
            data=json.dumps({"method": method, "params": params}).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
            },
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
            raise RuntimeError(
                "OutlookSync desktop app is not running or cannot be reached"
            ) from exc
        if not payload.get("ok"):
            error = payload.get("error", {})
            raise RuntimeError(error.get("message", "local API call failed"))
        return payload["result"]


def respond(request_id: Any, result: Any = None, error: dict[str, Any] | None = None) -> None:
    message: dict[str, Any] = {"jsonrpc": "2.0", "id": request_id}
    if error is not None:
        message["error"] = error
    else:
        message["result"] = result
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
                requested = message.get("params", {}).get(
                    "protocolVersion", "2025-06-18"
                )
                respond(
                    request_id,
                    {
                        "protocolVersion": requested,
                        "capabilities": {"tools": {"listChanged": False}},
                        "serverInfo": {
                            "name": "outlooksync-mail",
                            "version": SERVER_VERSION,
                        },
                    },
                )
            elif method == "ping":
                respond(request_id, {})
            elif method == "tools/list":
                respond(request_id, {"tools": TOOLS})
            elif method == "tools/call":
                params = message.get("params", {})
                if client is None:
                    client = LocalApiClient()
                result = client.call(params["name"], params.get("arguments") or {})
                respond(
                    request_id,
                    {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(result, ensure_ascii=False, indent=2),
                            }
                        ],
                        "isError": False,
                    },
                )
            else:
                respond(
                    request_id,
                    error={"code": -32601, "message": f"method not found: {method}"},
                )
        except Exception as exc:
            respond(
                message.get("id") if isinstance(message, dict) else None,
                error={"code": -32000, "message": str(exc)},
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
