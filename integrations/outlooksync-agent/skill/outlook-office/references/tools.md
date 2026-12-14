# OutlookSync tool and CLI mapping

Prefer native MCP tools (`outlooksync`) over local stdio or remote Tailscale Streamable HTTP (`/mcp`). For CLI fallback, run `client/outlook_client.py` with Python 3.10+.

## Connection modes (CLI)

1. Explicit flags / env: `--url https://<host>.ts.net --token <token>` or `OUTLOOKSYNC_URL` + `OUTLOOKSYNC_TOKEN`.
2. Saved remote config: run once `python client/outlook_client.py configure --url https://<host>.ts.net --token <token>` (saved to `~/.config/outlooksync/client.json`).
3. Local Windows auto-discovery: reads `%LOCALAPPDATA%\OutlookSync\service.json` automatically when no remote config is set.

Non-loopback URLs require `https://`.

## Canonical 9 tools

| Intent | MCP tool | CLI command |
|---|---|---|
| List folders | `mail_list_folders` | `list-folders` |
| Search mail | `mail_search` | `search-mail` |
| Read message | `mail_get_message` | `get-message` |
| List attachments | `mail_list_attachments` | `list-attachments` |
| Export attachment | `mail_export_attachment` | `export-attachment` |
| Plan mailbox actions | `mail_plan_actions` | `plan-actions` |
| Check action batch | `mail_get_action_status` | `action-status` |
| List calendar events | `calendar_list_events` | `list-events` |
| Read event | `calendar_get_event` | `get-event` |

Additional CLI helpers:
- `health` / `capabilities`: check connectivity, version, and canonical JSON Schemas.
- `export-attachment --message-key KEY --attachment-id 1 --save-to ./downloads`: exports on host and downloads the file to the remote client.
- `download-attachment --download-id ID --save-to ./downloads/file.pdf`: downloads an already-exported attachment via `GET /attachments/{id}`.

Pagination & reliability notes:
- Search results may include `next_cursor`; repeat the same query with that cursor.
- Calendar `start`/`end` must be timezone-aware ISO 8601 values (max 366 days). `incomplete=true` means the scan hit limits or unreadable items; narrow the range before claiming no other events exist.
- Exit codes: `2` invalid arguments, `3` discovery/HTTPS error, `4` auth error, `5` transport/server error, `6` invalid response.
