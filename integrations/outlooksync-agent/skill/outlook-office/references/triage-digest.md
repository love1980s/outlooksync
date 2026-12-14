# OutlookSync Mail Triage & Chinese Digest Guide

Use this low-token workflow when the user asks to summarize recent Outlook mail, identify action/waiting items, or propose/apply AI categories through OutlookSync MCP or `client/outlook_client.py`.

## Low-token triage flow

1. **Bounded search first**: Call `mail_search` with `days: 3` (or user-specified window), `unread: true`, `limit: 50` (Inbox default). If nothing matches, short-circuit immediately and tell the user there are no new unread candidate messages.
2. **Thread & sent check (only when needed)**: Check recent Sent Items via `mail_list_folders` -> `mail_search(folder_id=..., days=3)` only if you need to confirm whether the user already replied or is waiting on others. If a workspace `context/current_context.md` file exists locally, read it for confirmed project/person priorities.
3. **Selective full-body fetch**: Call `mail_get_message` only for ambiguous or high-value messages where the search snippet/metadata is insufficient. Never dump raw full bodies or base64 `message_key` values into your response.
4. **Rank & classify**:
   - **High priority**: direct requests, approvals, decisions, deadlines, incidents, blockers, finance/compliance exceptions, and confirmed key projects/senders.
   - **Low priority**: newsletters, promotions, automated digests, repeated notifications, out-of-office replies.
   - **Confirmed user rule — Read mail**: Treat `unread: false` as already processed by default. Do not place read emails in `需要我处理` and do not propose `AI - Action Required` for them unless explicitly asked.
   - **Confirmed user rule — Credit card statements**: Treat routine bank credit-card statements as low priority. Do not place them in `需要我处理` or propose AI categories unless the message itself shows an overdue balance, failed payment, suspected/unauthorized transaction, account restriction, or the user explicitly asks to track it.

## 6-section concise Chinese digest

When presenting a mail digest, use these 6 sections:

1. **一句话结论**
2. **需要我处理** (sender, timestamp, subject, owner, deadline or `需确认`)
3. **等待他人 / 风险**
4. **重点关注 / 项目动态**
5. **可略读**
6. **覆盖范围与不确定性** (report `scanned`, `next_cursor` truncation if any, or missing context)

## Safe AI category proposals

Propose only these three Outlook categories, and only for high-confidence candidates:

- `AI - Action Required`
- `AI - Waiting on Others`
- `AI - Focus`

Rules:
- Preserve all existing non-AI categories on the message when building `set_categories` actions (replace only `AI - Action Required`, `AI - Waiting on Others`, `AI - Focus`).
- `AI - Wrong Classification` is user-managed feedback: **never** propose it and **never** overwrite or remove it on a message.
- Only submit `mail_plan_actions` when the user asks to apply/plan tags (or explicitly confirms). Return the `batch_id` and remind the user to approve it in the OutlookSync tray or `/admin` Web console.
