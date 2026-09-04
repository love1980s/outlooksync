# Antigravity Scheduled Runner

Use Codex as the scheduler and publisher. Use Antigravity CLI only as the bounded analysis worker.

## Runtime pipeline

1. Use OutlookSync to collect message metadata and the selected bodies.
2. Create a unique run directory under `data/email_digest/runs/<run-id>/`.
3. Write trusted inputs:
   - `mail_input.json`: normalized messages, thread identifiers, timestamps, and official Graph `webLink` values when available.
   - `current_context.md`: the latest people, project, topic, and action-item context.
   - `run_request.md`: mode, exact time window, language, and output limits.
4. Copy the Antigravity skill and these three inputs into a dedicated staging workspace that contains no credentials or unrelated files.
5. Have trusted host code read the four staging files and place their contents in a clearly delimited prompt. This avoids granting the unattended model any file-read permission and makes the captured stdout the model result rather than a CLI envelope.
6. Invoke Antigravity non-interactively with the staging workspace as the process working directory:

   ```powershell
   $agy = "$env:LOCALAPPDATA\agy\bin\agy.exe"
   Push-Location "<staging-workspace>"
   try {
       $skill = Get-Content -Raw -LiteralPath ".agents\skills\outlook-email-digest.md"
       $request = Get-Content -Raw -LiteralPath "run_request.md"
       $mail = Get-Content -Raw -LiteralPath "mail_input.json"
       $context = Get-Content -Raw -LiteralPath "current_context.md"
       $prompt = @"
Execute the following skill using only the inline inputs. Do not call tools or read files.

<skill>
$skill
</skill>
<run_request>
$request
</run_request>
<mail_input_json>
$mail
</mail_input_json>
<current_context>
$context
</current_context>
"@

       $stdout = & $agy `
         --model gemini-3.6-flash-low `
         --effort low `
         --mode plan `
         --sandbox `
         --print-timeout 2m `
         --print $prompt `
         2> "agy.stderr.log"
   } finally {
       Pop-Location
   }
   ```

   The installed CLI may not support a `--cwd` flag even when newer documentation shows one. Set the process working directory explicitly.

   Do not add `--output-format json`: version 1.1.8 wraps the model response in a CLI status envelope. Capture stdout and stderr separately instead. Treat non-empty stderr as diagnostic input and fail closed on permission denials, timeouts, or `no output produced`.

7. Require stdout to contain exactly one JSON object with:
   - `digest_markdown`: human-facing briefing for Codex to publish.
   - `digest`: structured version of the same briefing.
   - `state_patch`: proposed relationship and status changes.
   - `coverage`: scan and read counts plus partial-coverage warnings.
8. Reject output containing terminal prose outside the JSON object. Require exactly the documented top-level keys, reject unknown keys, and validate nested field types and evidence references.
9. Validate the JSON, then let trusted host code write `digest.md`, `digest.json`, and `state_patch.json`.
10. Publish `digest_markdown` to the scheduled Codex task.
11. Apply only validated state changes through trusted host code.

Use `gemini-3.6-flash-low` for the fast path. Retry once with `gemini-3.6-flash-medium` only when schema validation fails or the low-effort result explicitly reports insufficient confidence.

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

Require the `state_patch` object to contain only proposals:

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

Run Antigravity in a dedicated staging workspace. The trusted wrapper reads the required inputs and passes them inline; the model itself needs no workspace file-read permission. Capture the model response from stdout.

For unattended runs:

- deny URL navigation, MCP calls, and arbitrary shell commands;
- run in `plan` mode and deny all model-initiated file writes;
- do not grant `read_file`; inline the bounded inputs through trusted host code;
- do not use `--dangerously-skip-permissions`;
- do not expose Outlook credentials, access tokens, attachments, or unrelated files;
- cap input size and execution time.

Always use a dedicated staging workspace containing only the run inputs and the Antigravity skill. Let the trusted wrapper write captured output files after validation.

## Availability checks

Before scheduling:

1. Confirm `agy --version` succeeds.
2. Complete interactive authentication once.
3. Confirm the intended Flash model with `agy models`.
4. Run a synthetic one-shot test with `--print`.
5. Verify that an unattended run completes without approval prompts.
