#!/usr/bin/env python3
"""Portable JSON CLI for local or Tailscale-served OutlookSync APIs."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

EXIT_DISCOVERY = 3
EXIT_AUTH = 4
EXIT_SERVER = 5
EXIT_RESPONSE = 6

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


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


def _default_client_config_path() -> Path:
    return Path.home() / ".config" / "outlooksync" / "client.json"


def _validate_base_url(raw_url: str, allow_insecure_http: bool = False) -> str:
    url = str(raw_url or "").strip().rstrip("/")
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ClientError("Invalid OutlookSync URL.", EXIT_DISCOVERY)
    host = (parsed.hostname or "").lower()
    if host not in LOOPBACK_HOSTS and parsed.scheme != "https" and not allow_insecure_http:
        raise ClientError(
            "Remote OutlookSync URL must use https:// (pass --allow-insecure-http only for testing).",
            EXIT_DISCOVERY,
        )
    return url


def _safe_local_filename(name: str) -> str:
    cleaned = Path(name or "attachment.bin").name.strip()
    return cleaned or "attachment.bin"


class OutlookSyncClient:
    def __init__(
        self,
        data_dir: str | None = None,
        url: str | None = None,
        token: str | None = None,
        config_path: str | None = None,
        allow_insecure_http: bool = False,
    ):
        explicit_url = url or os.environ.get("OUTLOOKSYNC_URL")
        explicit_token = token or os.environ.get("OUTLOOKSYNC_TOKEN")
        explicit_config = config_path or os.environ.get("OUTLOOKSYNC_CLIENT_CONFIG")
        explicit_data_dir = data_dir or os.environ.get("OUTLOOKSYNC_DATA_DIR")
        default_config = _default_client_config_path()

        if explicit_url:
            if not explicit_token and explicit_config:
                cfg = _read_json(Path(explicit_config).expanduser().resolve(), "OutlookSync client config")
                explicit_token = str(cfg.get("token", ""))
            elif not explicit_token and default_config.exists():
                cfg = _read_json(default_config, "OutlookSync client config")
                explicit_token = str(cfg.get("token", ""))
            if not explicit_token:
                raise ClientError("OutlookSync API token is unavailable; pass --token or set OUTLOOKSYNC_TOKEN.", EXIT_DISCOVERY)
            self.base_url = _validate_base_url(explicit_url, allow_insecure_http)
            self.token = explicit_token
            return

        if explicit_config:
            cfg = _read_json(Path(explicit_config).expanduser().resolve(), "OutlookSync client config")
            self.base_url = _validate_base_url(str(cfg.get("url", "")), allow_insecure_http)
            self.token = str(explicit_token or cfg.get("token", ""))
            if not self.token:
                raise ClientError("OutlookSync API token is missing in client config.", EXIT_DISCOVERY)
            return

        if explicit_data_dir:
            self.data_dir = Path(explicit_data_dir).expanduser().resolve()
            runtime = _read_json(self.data_dir / "runtime.json", "OutlookSync runtime data")
        elif default_config.exists():
            cfg = _read_json(default_config, "OutlookSync client config")
            self.base_url = _validate_base_url(str(cfg.get("url", "")), allow_insecure_http)
            self.token = str(explicit_token or cfg.get("token", ""))
            if not self.token:
                raise ClientError("OutlookSync API token is missing in client config.", EXIT_DISCOVERY)
            return
        else:
            local = os.environ.get("LOCALAPPDATA")
            if not local:
                raise ClientError(
                    "LOCALAPPDATA is unavailable; run 'configure --url ... --token ...' or pass --url/--token.",
                    EXIT_DISCOVERY,
                )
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

    def download(
        self,
        download_path: str,
        save_to: Path,
        default_filename: str | None = None,
    ) -> dict[str, Any]:
        rel = download_path if download_path.startswith("/") else f"/attachments/{quote(download_path, safe='')}"
        request = urllib.request.Request(
            self.base_url + rel,
            headers={"Authorization": f"Bearer {self.token}"},
            method="GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                target = save_to.expanduser()
                if target.exists() and target.is_dir():
                    target = target / _safe_local_filename(default_filename or "attachment.bin")
                elif str(save_to).endswith(("/", "\\")):
                    target.mkdir(parents=True, exist_ok=True)
                    target = target / _safe_local_filename(default_filename or "attachment.bin")
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("wb") as handle:
                    shutil.copyfileobj(response, handle)
                size = target.stat().st_size
                return {"saved_to": str(target.resolve()), "size": size}
        except urllib.error.HTTPError as exc:
            if exc.code in {401, 403}:
                raise ClientError("OutlookSync authentication failed.", EXIT_AUTH) from exc
            raise ClientError(f"Attachment download failed with HTTP {exc.code}.", EXIT_SERVER) from exc
        except urllib.error.URLError as exc:
            raise ClientError("OutlookSync is not running or cannot be reached.", EXIT_SERVER) from exc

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
    parser = argparse.ArgumentParser(description="Call local or remote OutlookSync service and print JSON.")
    parser.add_argument("--data-dir", help="Recovery override for a specific OutlookSync data directory.")
    parser.add_argument("--url", help="Remote OutlookSync HTTPS base URL (e.g. https://host.ts.net).")
    parser.add_argument("--token", help="Bearer token for the target OutlookSync endpoint.")
    parser.add_argument("--config", help="Path to remote client JSON config.")
    parser.add_argument("--allow-insecure-http", action="store_true", help="Allow http:// for non-loopback hosts (testing only).")
    commands = parser.add_subparsers(dest="command", required=True)

    configure = commands.add_parser("configure")
    configure.add_argument("--url", dest="cfg_url", required=True)
    configure.add_argument("--token", dest="cfg_token", required=True)
    configure.add_argument("--config", dest="cfg_path")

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
    export.add_argument("--save-to", type=Path, help="Download the exported attachment to a local path.")

    download = commands.add_parser("download-attachment")
    download.add_argument("--download-id", required=True)
    download.add_argument("--save-to", type=Path, required=True)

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
        ignored = {
            "command", "data_dir", "url", "token", "config",
            "allow_insecure_http", "save_to",
        }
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


def _configure(arguments: argparse.Namespace) -> dict[str, Any]:
    validated_url = _validate_base_url(arguments.cfg_url, arguments.allow_insecure_http)
    token = str(arguments.cfg_token or "").strip()
    if not token:
        raise ClientError("Token must not be empty.", 2)
    target = (
        Path(arguments.cfg_path).expanduser().resolve()
        if arguments.cfg_path
        else _default_client_config_path()
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps({"url": validated_url, "token": token}, indent=2) + "\n",
        encoding="utf-8",
    )
    if os.name == "posix":
        os.chmod(target, 0o600)
    return {"configured": True, "url": validated_url, "config_path": str(target)}


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="strict")
    try:
        arguments = build_parser().parse_args(argv)
        if arguments.command == "configure":
            result = _configure(arguments)
            sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
            return 0
        client = OutlookSyncClient(
            data_dir=arguments.data_dir,
            url=arguments.url,
            token=arguments.token,
            config_path=arguments.config,
            allow_insecure_http=arguments.allow_insecure_http,
        )
        if arguments.command == "health":
            result = client.get("/health")
        elif arguments.command == "capabilities":
            result = client.get("/capabilities")
        elif arguments.command == "download-attachment":
            downloaded = client.download(
                f"/attachments/{quote(arguments.download_id, safe='')}",
                arguments.save_to,
            )
            result = {"download_id": arguments.download_id, **downloaded}
        else:
            method, params = _params(arguments)
            result = client.call(method, params)
            if (
                arguments.command == "export-attachment"
                and arguments.save_to is not None
                and isinstance(result, dict)
                and result.get("download_path")
            ):
                downloaded = client.download(
                    result["download_path"],
                    arguments.save_to,
                    default_filename=result.get("filename"),
                )
                result = dict(result)
                result["saved_to"] = downloaded["saved_to"]
        sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        return 0
    except ClientError as exc:
        sys.stderr.write(str(exc) + "\n")
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
