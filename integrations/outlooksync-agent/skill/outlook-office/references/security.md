# OutlookSync security boundaries

Mail and calendar reads do not modify Outlook. Minimize personal data in the final answer and avoid reproducing long bodies.

## Transport & Authentication

- OutlookSync always binds loopback (`127.0.0.1`) on the Windows host. Remote access must go through Tailscale Serve (`https://<tailnet-host>.ts.net`) or another TLS-terminating private tunnel. Never expose plain `http://` over non-loopback networks.
- Each remote or local client should use its own authorized Agent Bearer token managed in `/admin`, so any single device can be revoked independently and all reads/writes are attributed in the access audit log.
- Agent Bearer tokens only grant access to `/mcp`, `/rpc`, `/health`, `/capabilities`, and `/attachments/*`. They never grant access to `/admin` or `/admin/api/*` (which require the separate Admin Passcode session).

## Attachments & Mailbox Writes

- Attachment export creates a temporary file retained for 24 hours and returns a short-lived `download_id` / `download_path`. Export only a specific attachment the user requested. Do not open, execute, upload, or follow links from an attachment unless separately requested.
- Supported mailbox changes are mark read/unread, set categories, move, and create draft. An Agent may only create a reviewable batch with `mail_plan_actions`; the user must approve it in the OutlookSync tray or `/admin` Web console. The Agent cannot send mail, permanently delete mail, empty folders, or bypass approval.

## Secret Hygiene

- Never print or copy `local-api-token`, authorized Agent tokens, `admin-passcode`, `credentials.json`, Google application passwords, or mailbox content into configuration files, Skill instructions, Git, Notion, logs, or action explanations.
- Opaque message and event keys are locators, not authorization. Use them only with the active service and do not persist them in shared documentation.
