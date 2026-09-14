#!/usr/bin/env python3
"""Portable JSON CLI for the authenticated OutlookSync loopback API."""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

EXIT_DISCOVERY = 3
EXIT_AUTH = 4
EXIT_SERVER = 5
EXIT_RESPONSE = 6


class ClientError(Exception):
    def __init__(self, message: str, exit_code: int):
        super().__init__(message)
        self.exit_code = exit_code


def _read_json(path: Path, label: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError("expected object")
        return value
    except (OSError, ValueError) as exc:
        raise ClientError(f"Unable to read {label}.", EXIT_DISCOVERY) from exc


class OutlookSyncClient:
    def __init__(self, data_dir: str | None = None):
        override = data_dir or os.environ.get("OUTLOOKSYNC_DATA_DIR")
        if override:
            self.data_dir = Path(override).expanduser().resolve()
            runtime = _read_json(self.data_dir / "runtime.json", "OutlookSync runtime data")
        else:
            local = os.environ.get("LOCALAPPDATA")
            if not local:
                raise ClientError("LOCALAPPDATA is unavailable; pass --data-dir.", EXIT_DISCOVERY)
            service = _read_json(Path(local) / "OutlookSync" / "service.json", "active OutlookSync service")
            if int(service.get("api_protocol", 0)) < 2:
                raise ClientError("Active OutlookSync is too old; version 0.5.0 or newer is required.", EXIT_DISCOVERY)
            self.data_dir = Path(str(service["data_dir"])).resolve()
            runtime = service
        host = str(runtime.get("host", "127.0.0.1"))
        if host not in {"127.0.0.1", "localhost"}:
            raise ClientError("OutlookSync service is not using loopback.", EXIT_DISCOVERY)
        try:
            port = int(runtime["port"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ClientError("OutlookSync service port is invalid.", EXIT_DISCOVERY) from exc
        credentials = _read_json(self.data_dir / "credentials.json", "OutlookSync credentials")
        self.token = str(credentials.get("local-api-token", ""))
        if not self.token:
            raise ClientError("OutlookSync API token is unavailable.", EXIT_DISCOVERY)
        self.base_url = f"http://127.0.0.1:{port}"

    def _request(self, path: str, payload: dict[str, Any] | None = None) -> Any:
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(
            self.base_url + path,
            data=body,
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
            method="POST" if body is not None else "GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code in {401, 403}:
                raise ClientError("OutlookSync authentication failed.", EXIT_AUTH) from exc
            try:
                error = json.loads(exc.read().decode("utf-8")).get("error", {})
                message = error.get("message", f"OutlookSync returned HTTP {exc.code}.")
            except (ValueError, AttributeError):
                message = f"OutlookSync returned HTTP {exc.code}."
            raise ClientError(message, EXIT_SERVER) from exc
        except urllib.error.URLError as exc:
            raise ClientError("OutlookSync is not running or cannot be reached.", EXIT_SERVER) from exc
        except ValueError as exc:
            raise ClientError("OutlookSync returned invalid JSON.", EXIT_RESPONSE) from exc
        return result

    def get(self, path: str) -> Any:
        return self._request(path)

    def call(self, method: str, params: dict[str, Any]) -> Any:
        result = self._request("/rpc", {"method": method, "params": params})
        if not isinstance(result, dict) or not result.get("ok"):
            message = result.get("error", {}).get("message", "OutlookSync RPC failed") if isinstance(result, dict) else "OutlookSync returned an invalid RPC response"
            raise ClientError(message, EXIT_RESPONSE)
        return result["result"]


def _json_object(value: str, label: str) -> dict[str, Any]:
    try:
        result = json.loads(value)
    except ValueError as exc:
        raise ClientError(f"{label} must be valid JSON.", 2) from exc
    if not isinstance(result, dict):
        raise ClientError(f"{label} must be a JSON object.", 2)
    return result


def _add_key(parser, flag, destination):
    parser.add_argument(flag, dest=destination, required=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Call the active OutlookSync service and print JSON.")
    parser.add_argument("--data-dir", help="Recovery override for a specific OutlookSync data directory.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("health")
    commands.add_parser("capabilities")
    commands.add_parser("list-folders")

    search = commands.add_parser("search-mail")
    for flag in ("folder-id", "store-id", "sender", "text"):
        search.add_argument("--" + flag, dest=flag.replace("-", "_"))
    search.add_argument("--days", type=int)
    search.add_argument("--unread", action=argparse.BooleanOptionalAction, default=None)
    search.add_argument("--has-attachments", action=argparse.BooleanOptionalAction, default=None)
    search.add_argument("--category", action="append", dest="categories")
    search.add_argument("--limit", type=int)
    search.add_argument("--cursor", type=int)

    get_message = commands.add_parser("get-message")
    _add_key(get_message, "--message-key", "message_key")
    attachments = commands.add_parser("list-attachments")
    _add_key(attachments, "--message-key", "message_key")
    export = commands.add_parser("export-attachment")
    _add_key(export, "--message-key", "message_key")
    export.add_argument("--attachment-id", type=int, required=True)

    plan = commands.add_parser("plan-actions")
    source = plan.add_mutually_exclusive_group(required=True)
    source.add_argument("--actions-json")
    source.add_argument("--actions-file", type=Path)
    plan.add_argument("--caller", default="agent-cli")
    status = commands.add_parser("action-status")
    _add_key(status, "--batch-id", "batch_id")

    events = commands.add_parser("list-events")
    events.add_argument("--start", required=True)
    events.add_argument("--end", required=True)
    events.add_argument("--limit", type=int)
    events.add_argument("--cursor")
    event = commands.add_parser("get-event")
    _add_key(event, "--event-key", "event_key")

    call = commands.add_parser("call")
    call.add_argument("method")
    call.add_argument("--params-json", default="{}")
    return parser


def _params(arguments: argparse.Namespace) -> tuple[str, dict[str, Any]] | None:
    command = arguments.command
    mapping = {
        "list-folders": "mail_list_folders", "search-mail": "mail_search",
        "get-message": "mail_get_message", "list-attachments": "mail_list_attachments",
        "export-attachment": "mail_export_attachment", "action-status": "mail_get_action_status",
        "list-events": "calendar_list_events", "get-event": "calendar_get_event",
    }
    if command in mapping:
        ignored = {"command", "data_dir"}
        params = {key: value for key, value in vars(arguments).items() if key not in ignored and value is not None}
        return mapping[command], params
    if command == "plan-actions":
        try:
            raw = arguments.actions_file.read_text(encoding="utf-8") if arguments.actions_file else arguments.actions_json
            actions = json.loads(raw)
        except (OSError, ValueError) as exc:
            raise ClientError("Actions must be a readable JSON array.", 2) from exc
        if not isinstance(actions, list):
            raise ClientError("Actions must be a JSON array.", 2)
        return "mail_plan_actions", {"caller": arguments.caller, "actions": actions}
    if command == "call":
        return arguments.method, _json_object(arguments.params_json, "--params-json")
    return None


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="strict")
    try:
        arguments = build_parser().parse_args(argv)
        client = OutlookSyncClient(arguments.data_dir)
        if arguments.command == "health":
            result = client.get("/health")
        elif arguments.command == "capabilities":
            result = client.get("/capabilities")
        else:
            method, params = _params(arguments)
            result = client.call(method, params)
        sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        return 0
    except ClientError as exc:
        sys.stderr.write(str(exc) + "\n")
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
