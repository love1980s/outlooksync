# Antigravity Scheduled Runner

Use Codex as the scheduler and publisher. Use Antigravity CLI only as the bounded analysis worker.

## Runtime pipeline

1. Use OutlookSync to collect message metadata and the selected bodies.
2. Create a unique run directory under `data/email_digest/runs/<run-id>/`.
3. Write trusted inputs:
   - `mail_input.json`: normalized messages, thread identifiers, timestamps, and official Graph `webLink` values when available.
   - `current_context.md`: the latest people, project, topic, and action-item context.
   - `run_request.md`: mode, exact time window, language, and output limits.
4. Invoke Antigravity non-interactively from the repository root:

   ```powershell
   agy -p "Use /outlook-email-digest. Read only the three input files named in run_request.md. Produce the required files in the current run directory." --cwd "<repository-root>"
   ```

5. Require these outputs:
   - `digest.md`: human-facing briefing for Codex to publish.
   - `digest.json`: structured version of the same briefing.
   - `state_patch.json`: proposed relationship and status changes.
6. Validate all outputs before publishing or applying state.
7. Publish `digest.md` to the scheduled Codex task.
8. Apply only validated state changes through trusted host code.

Do not parse terminal prose as the result. Treat the required files as the interface.

## State strategy

Start with Markdown as the model-facing state:

```text
current_context.md
├── Active projects
├── Important people and roles
├── Open action items
├── Waiting and blocked items
├── Important topics
└── Explicit user feedback
```

Keep the state concise and current. Include stable IDs beside entries so proposed updates can target an existing record.

Introduce SQLite when history, deduplication, or reporting outgrows Markdown. Keep SQLite as the source of truth, but export `current_context.md` before every model run. Do not require the Antigravity agent to query SQLite directly.

Use tables equivalent to:

- `entities(id, type, name, aliases, status, base_priority, last_seen_at)`
- `relationships(id, source_id, target_id, relation, confidence, valid_from, valid_to)`
- `action_items(id, project_id, owner_id, title, status, due_at, evidence_message_key)`
- `importance_feedback(id, target_type, target_id, signal, weight, expires_at, note)`
- `digest_runs(id, mode, window_start, window_end, status, created_at)`

## Proposed state patch

Require `state_patch.json` to contain only proposals:

```json
{
  "schema_version": 1,
  "upsert_entities": [],
  "upsert_relationships": [],
  "upsert_action_items": [],
  "close_action_items": [],
  "feedback_observations": []
}
```

Reject unknown keys, missing evidence, invalid dates, and destructive operations. Never allow the model to emit SQL.

## Importance model

Combine persistent context with evidence from the current window:

- explicit user feedback and active-project priority;
- sender role and relationship to an active project;
- direct requests, approvals, decisions, deadlines, incidents, money, or blockers;
- open action-item continuity and unanswered-thread age;
- recency and time decay;
- negative signals for newsletters, automated digests, promotions, and out-of-office replies.

Do not assign importance from sender or unread status alone. Preserve the reason and evidence for every high-priority classification.

## Permissions

Run Antigravity in the repository workspace so required files are readable. Configure the narrowest permissions that permit reading run inputs and writing run outputs.

For unattended runs:

- deny URL navigation, MCP calls, and arbitrary shell commands;
- deny writes outside the current run directory;
- do not use `--dangerously-skip-permissions`;
- do not expose Outlook credentials, access tokens, attachments, or unrelated files;
- cap input size and execution time.

If the installed CLI cannot enforce write scoping without an interactive approval, use a dedicated staging workspace containing only the run inputs and the Antigravity skill.

## Availability checks

Before scheduling:

1. Confirm `agy --version` succeeds.
2. Complete interactive authentication once.
3. Confirm the intended Flash model with `/model`.
4. Run a synthetic one-shot test with `-p`.
5. Verify that an unattended run completes without approval prompts.
