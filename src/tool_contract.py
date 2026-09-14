"""Canonical public tool contract shared by MCP, HTTP, CLI, and docs."""
from __future__ import annotations

from copy import deepcopy

from .version import APP_VERSION

API_PROTOCOL_VERSION = 2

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
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "mail_search",
        "description": "Search Outlook messages. Defaults to Inbox and the last 30 days.",
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
        "inputSchema": {
            "type": "object",
            "properties": {
                "folder_id": {"type": "string"}, "store_id": {"type": "string"},
                "sender": {"type": "string"}, "text": {"type": "string"},
                "days": {"type": "integer", "minimum": 1, "maximum": 3650},
                "unread": {"type": "boolean"}, "has_attachments": {"type": "boolean"},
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
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
        "inputSchema": {"type": "object", "properties": {"message_key": {"type": "string"}}, "required": ["message_key"], "additionalProperties": False},
    },
    {
        "name": "mail_list_attachments",
        "description": "List attachment metadata for one Outlook message.",
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
        "inputSchema": {"type": "object", "properties": {"message_key": {"type": "string"}}, "required": ["message_key"], "additionalProperties": False},
    },
    {
        "name": "mail_export_attachment",
        "description": "Export one attachment to a temporary local path retained for 24 hours.",
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
        "inputSchema": {
            "type": "object",
            "properties": {"message_key": {"type": "string"}, "attachment_id": {"type": "integer", "minimum": 1}},
            "required": ["message_key", "attachment_id"], "additionalProperties": False,
        },
    },
    {
        "name": "mail_plan_actions",
        "description": "Create a reviewable batch of safe Outlook actions. The batch does not execute until the user approves it in the OutlookSync tray application.",
        "annotations": {"readOnlyHint": False, "destructiveHint": False},
        "inputSchema": {
            "type": "object",
            "properties": {
                "caller": {"type": "string"},
                "actions": {
                    "type": "array", "minItems": 1, "maxItems": 100,
                    "items": {
                        "type": "object",
                        "properties": {
                            "type": {"type": "string", "enum": ["mark_read", "set_categories", "move", "create_draft"]},
                            "message_key": {"type": "string"}, "read": {"type": "boolean"},
                            "categories": {"type": "array", "items": {"type": "string"}},
                            "folder_id": {"type": "string"}, "store_id": {"type": "string"},
                            "to": {"type": "string"}, "cc": {"type": "string"},
                            "subject": {"type": "string"}, "body": {"type": "string"},
                        },
                        "required": ["type"], "additionalProperties": False,
                    },
                },
            },
            "required": ["actions"], "additionalProperties": False,
        },
    },
    {
        "name": "mail_get_action_status",
        "description": "Get approval and execution status for an action batch.",
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
        "inputSchema": {"type": "object", "properties": {"batch_id": {"type": "string"}}, "required": ["batch_id"], "additionalProperties": False},
    },
]

TOOL_NAMES = frozenset(tool["name"] for tool in TOOLS)


def capabilities() -> dict:
    return {
        "schema_version": 1,
        "app_version": APP_VERSION,
        "api_protocol": API_PROTOCOL_VERSION,
        "tool_count": len(TOOLS),
        "tools": deepcopy(TOOLS),
    }
