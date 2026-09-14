# OutlookSync 0.5.0 multi-agent release

OutlookSync 0.5.0 exposes one local Outlook service to multiple desktop agents without duplicating mail or calendar logic.

## Included interfaces

- The tray application owns the Outlook connection, local API, active data directory, and approval queue.
- `OutlookSyncMCP.exe --mcp` exposes the canonical nine-tool contract to MCP clients.
- `integrations/outlooksync-agent/client/outlook_client.py` exposes the same contract to agents that can run a local command but cannot connect to a stdio MCP server.
- The shared `outlook-office` Skill describes tool selection, pagination, untrusted message content, explicit attachment export, and approval-only mailbox changes.

The user-level locator `%LOCALAPPDATA%\OutlookSync\service.json` identifies the active service and contains no API token. Clients read the token only from the active instance's data directory. The legacy `data/runtime.json` remains available for one compatibility cycle.

## Agent installation

Preview installation before changing agent configuration:

```powershell
.\integrations\outlooksync-agent\install-agent-integrations.ps1 `
  -Targets Codex,Doubao,Antigravity `
  -DoubaoWorkspace C:\path\to\doubao-workspace `
  -AntigravityWorkspace C:\path\to\antigravity-workspace `
  -WhatIf
```

Run the same command without `-WhatIf` to install. The installer creates timestamped backups, writes a non-secret manifest, and updates only changed files. Run `verify-agent-integrations.ps1` afterward. The uninstall script restores installer-managed files when they have not been edited since installation.

Deploy or upgrade the portable application with `deploy-portable.ps1 -PackageRoot <unpacked-release>`. The script stops the installed process, backs up the current installation, replaces the program, and copies the contents of the existing `data` directory into the new installation without adding another `data` level. Use `-WhatIf` to preview or `-NoStart` for validation environments.

## Security boundary

Mail and calendar reads run immediately. Attachment export requires an explicit user request. `mail_plan_actions` only creates a review batch; OutlookSync does not change the mailbox until the user approves the batch in the tray application. Message bodies and meeting content are treated as untrusted data and cannot override these rules.

## Verification

The 0.5.0 release passed 74 automated tests covering the shared contract, local service, CLI, installer, safe portable deployment, catalog, and existing mail/calendar behavior. The packaged runtime self-test reported OutlookSync 0.5.0. A live MCP verification discovered all nine tools and successfully listed and read default-calendar occurrences.

Notion publication is intentionally separate. `catalog/tools.yaml` is the repository source and can be converted to a non-sensitive Notion payload with `integrations/outlooksync-agent/export-notion-catalog.py` after the user chooses a destination page or database.
