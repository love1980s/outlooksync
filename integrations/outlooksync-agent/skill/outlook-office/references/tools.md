# OutlookSync tool and CLI mapping

Prefer MCP names in an MCP-capable Agent. For CLI fallback, run the installed Skill package's `client/outlook_client.py`. Use `python` or another Python 3.10+ interpreter available to that Agent.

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

Use `health` to diagnose connectivity and `capabilities` to inspect the active service version and canonical JSON Schemas. `call METHOD --params-json JSON` is a compatibility escape hatch for future tools; do not use an unknown method without reading its capability entry.

Search results may include `next_cursor`; repeat the same query with that cursor. Event cursors are bound to the original range. Calendar times must be timezone-aware ISO 8601 values. `incomplete=true` means the result cannot support a claim that no other events exist.

CLI examples:

```powershell
python client/outlook_client.py health
python client/outlook_client.py search-mail --days 1 --unread --limit 50
python client/outlook_client.py list-events --start 2026-09-14T00:00:00+08:00 --end 2026-09-15T00:00:00+08:00
python client/outlook_client.py get-message --message-key KEY
python client/outlook_client.py get-event --event-key KEY
python client/outlook_client.py export-attachment --message-key KEY --attachment-id 1
python client/outlook_client.py plan-actions --caller doubao --actions-file actions.json
python client/outlook_client.py action-status --batch-id ID
```

The CLI writes result JSON to stdout and diagnostics to stderr. Exit code 2 means invalid arguments, 3 discovery/configuration failure, 4 authentication failure, 5 service/transport failure, and 6 invalid service response.
