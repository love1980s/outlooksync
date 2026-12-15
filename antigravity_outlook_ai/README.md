# Outlook AI — Codex 手动摘要与标签

本项目通过本机 Outlook COM 读取近期邮件，由 Codex 生成中文摘要、标签建议和动态状态建议。默认运行不会修改邮箱；只有用户明确确认后，确定性脚本才会写入 Outlook Category。

## 当前流程

在 Codex 中使用：

```text
处理最近 3 天邮件，生成摘要和标签建议，不修改邮箱。
```

主要产物：

- `latest_digest.md`：阅读版摘要。
- `latest_digest.json`：结构化摘要。
- `tag_plan.json`：待用户确认的标签计划。
- `state_patch.json`：待用户确认的动态状态建议。
- `work/mail_input.json`：本次邮件输入。
- `work/mail_compact.json`：低 Token 精简邮件输入（去除长 ID 与噪声，用整数 `idx` 索引）。
- `work/analysis_draft.json`：模型输出精简草稿（引用整数 `idx`）。
- `work/processed_state.json`：增量去重状态记录（14 天滚动保留）。
- `work/tag_apply_result.json`：标签 dry-run 或应用结果。
- `history/tag-audits/`：实际写入与撤销审计。

完整需求与安全边界见 `REQUIREMENTS.md`。

## 低 Token 增量模式（推荐定时任务）

1. 增量采集与空跑短路（无新未读未打标邮件时直接输出 `STATUS: NO_NEW_MAIL` 退出）：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\prepare_run.ps1 -Days 3 -Incremental
```

2. 模型仅读取 `context/current_context.md` 与 `work/mail_compact.json`，用整数 `idx` 输出 `work/analysis_draft.json`。
3. 确定性脚本一步完成展开、Schema 校验、dry-run、打标与状态更新：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\finalize_run.ps1 -Apply -MaxItems 10
```

（若仅手动生成摘要且不改 Outlook，运行 `.\scripts\finalize_run.ps1 -KeepMarkdown -MaxItems 10`。）

## 手动命令

准备最近 3 天的只读输入：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\prepare_run.ps1 -Days 3
```

校验 Codex 生成的全部产物：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\validate_run.ps1 -RequireTagPlan
```

预演标签操作，不修改 Outlook：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\apply_tags.ps1 -MaxItems 10
```

只有明确确认后才实际应用：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\apply_tags.ps1 -Apply -MaxItems 10
```

撤销操作也必须先 dry-run，再显式使用 `-Apply`。具体流程由 Skill 控制。

## 当前 Category

- `AI - Action Required`：Red
- `AI - Waiting on Others`：Yellow
- `AI - Focus`：Dark Blue
- `AI - Wrong Classification`：Purple，仅供用户手工纠错

低优先级邮件只进入摘要，不自动写 Category。

## 当前边界

- 不使用 Antigravity、Gemini 或 Microsoft Graph。
- 不移动、删除、发送、回复或转发邮件。
- 不改变已读状态、旗标或 Outlook 重要性。
- 不打开附件或访问邮件链接。
- 已发送邮件只用于判断线程状态，不写 AI Category。
- `state_patch.json` 不会自动改写长期背景。
