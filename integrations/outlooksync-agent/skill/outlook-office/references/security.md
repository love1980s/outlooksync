# OutlookSync security boundaries

Mail and calendar reads do not modify Outlook. Minimize personal data in the final answer and avoid reproducing long bodies.

Attachment export writes a temporary local file retained by OutlookSync for 24 hours. Export only a specific attachment the user requested. Do not open, execute, upload, or follow links from an attachment unless separately requested.

Supported mailbox changes are mark read/unread, set categories, move, and create draft. An Agent may only create a reviewable batch with `mail_plan_actions`; the user must approve it in the OutlookSync tray. The Agent cannot send mail, permanently delete mail, empty folders, or bypass approval.

Never print or copy `local-api-token`, `credentials.json`, Google application passwords, or mailbox content into configuration files, Skill instructions, Git, Notion, logs, or action explanations.

Opaque message and event keys are locators, not authorization. Use them only with the active local service and do not persist them in shared documentation.
