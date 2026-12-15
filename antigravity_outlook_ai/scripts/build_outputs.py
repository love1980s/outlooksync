from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from outlook_common import AUTO_CATEGORY_NAMES, load_json_object, write_json
from validate_result import validate_digest, validate_patch
from validate_tag_plan import validate_tag_plan


PATCH_LIST_FIELDS = (
    "upsert_entities",
    "upsert_relationships",
    "upsert_action_items",
    "close_action_items",
    "feedback_observations",
)


def resolve_message_keys(
    idxs: Any,
    messages: list[dict[str, Any]],
    *,
    label: str,
) -> list[str]:
    if not isinstance(idxs, list):
        raise ValueError(f"{label} must be an array of integer indices")
    keys: list[str] = []
    seen: set[int] = set()
    for pos, raw_idx in enumerate(idxs):
        if isinstance(raw_idx, bool) or not isinstance(raw_idx, int):
            raise ValueError(f"{label}[{pos}] must be an integer index")
        if raw_idx < 0 or raw_idx >= len(messages):
            raise ValueError(
                f"{label}[{pos}]={raw_idx} is out of range (0..{len(messages) - 1})"
            )
        if raw_idx in seen:
            continue
        seen.add(raw_idx)
        keys.append(str(messages[raw_idx]["message_key"]))
    return keys


def build_digest_items(
    raw_items: Any,
    messages: list[dict[str, Any]],
    *,
    section: str,
) -> list[dict[str, Any]]:
    if raw_items is None:
        return []
    if not isinstance(raw_items, list):
        raise ValueError(f"draft.{section} must be an array")
    result: list[dict[str, Any]] = []
    for index, item in enumerate(raw_items):
        if not isinstance(item, dict):
            raise ValueError(f"draft.{section}[{index}] must be an object")
        label = f"draft.{section}[{index}]"
        if "evidence_idxs" in item:
            keys = resolve_message_keys(
                item["evidence_idxs"], messages, label=f"{label}.evidence_idxs"
            )
        elif "evidence_message_keys" in item:
            raw_keys = item["evidence_message_keys"]
            if not isinstance(raw_keys, list) or not all(
                isinstance(k, str) for k in raw_keys
            ):
                raise ValueError(f"{label}.evidence_message_keys must be strings")
            keys = list(raw_keys)
        else:
            raise ValueError(f"{label} requires evidence_idxs")

        web_link = item.get("web_link")
        if web_link is None and isinstance(item.get("evidence_idxs"), list):
            for idx in item["evidence_idxs"]:
                if isinstance(idx, int) and 0 <= idx < len(messages):
                    candidate_link = messages[idx].get("web_link")
                    if candidate_link:
                        web_link = candidate_link
                        break

        result.append(
            {
                "title": str(item.get("title", "")).strip() or "未命名事项",
                "summary": str(item.get("summary", "")).strip(),
                "status": str(item.get("status", "in_progress")).strip() or "in_progress",
                "owner": str(item.get("owner", "需确认")).strip() or "需确认",
                "deadline": str(item.get("deadline", "无")).strip() or "无",
                "confidence": str(item.get("confidence", "medium")).strip() or "medium",
                "evidence_message_keys": keys,
                "web_link": web_link,
            }
        )
    return result


def build_state_patch(
    raw_patch: Any,
    messages: list[dict[str, Any]],
) -> dict[str, Any]:
    if raw_patch is None:
        raw_patch = {}
    if not isinstance(raw_patch, dict):
        raise ValueError("draft.state_patch must be an object")

    patch: dict[str, Any] = {"schema_version": 1}
    for field in PATCH_LIST_FIELDS:
        entries = raw_patch.get(field, [])
        if not isinstance(entries, list):
            raise ValueError(f"draft.state_patch.{field} must be an array")
        normalized_entries: list[Any] = []
        for index, entry in enumerate(entries):
            if not isinstance(entry, dict):
                normalized_entries.append(entry)
                continue
            updated = dict(entry)
            if "evidence_idxs" in updated:
                idxs = updated.pop("evidence_idxs")
                updated["evidence_message_keys"] = resolve_message_keys(
                    idxs,
                    messages,
                    label=f"draft.state_patch.{field}[{index}].evidence_idxs",
                )
            normalized_entries.append(updated)
        patch[field] = normalized_entries
    return patch


def build_tag_plan(
    raw_proposals: Any,
    mail_input: dict[str, Any],
    *,
    run_id: str,
    generated_at: str,
) -> dict[str, Any]:
    if raw_proposals is None:
        raw_proposals = []
    if not isinstance(raw_proposals, list):
        raise ValueError("draft.tag_proposals must be an array")

    messages = list(mail_input.get("messages", []))
    window = mail_input.get("window", {})
    start = str(window.get("start") or generated_at)
    end = str(window.get("end") or generated_at)

    items: list[dict[str, Any]] = []
    seen_indices: set[int] = set()
    for index, proposal in enumerate(raw_proposals):
        label = f"draft.tag_proposals[{index}]"
        if not isinstance(proposal, dict):
            raise ValueError(f"{label} must be an object")
        idx = proposal.get("idx")
        if isinstance(idx, bool) or not isinstance(idx, int):
            raise ValueError(f"{label}.idx must be an integer")
        if idx < 0 or idx >= len(messages):
            raise ValueError(
                f"{label}.idx={idx} is out of range (0..{len(messages) - 1})"
            )
        if idx in seen_indices:
            raise ValueError(f"{label}.idx={idx} is duplicated")
        seen_indices.add(idx)

        message = messages[idx]
        if message.get("tag_writable") is not True:
            raise ValueError(
                f"{label}.idx={idx} is not tag_writable (e.g. sent_context)"
            )
        proposed_category = str(proposal.get("proposed_ai_category", "")).strip()
        if proposed_category not in AUTO_CATEGORY_NAMES:
            raise ValueError(
                f"{label}.proposed_ai_category={proposed_category!r} is not allowed"
            )
        confidence = str(proposal.get("confidence", "")).strip()
        if confidence not in {"high", "medium", "low"}:
            raise ValueError(f"{label}.confidence={confidence!r} is invalid")
        reason = str(proposal.get("reason", "")).strip()
        if not reason:
            raise ValueError(f"{label}.reason must be a non-empty string")
        evidence = proposal.get("evidence", [])
        if not isinstance(evidence, list) or not all(
            isinstance(entry, str) and entry.strip() for entry in evidence
        ):
            raise ValueError(f"{label}.evidence must be an array of non-empty strings")

        items.append(
            {
                "message_key": str(message["message_key"]),
                "subject": str(message.get("subject") or "(无主题)"),
                "source_folder": str(message.get("source_folder") or ""),
                "current_categories": list(message.get("categories", [])),
                "proposed_ai_category": proposed_category,
                "reason": reason,
                "confidence": confidence,
                "evidence": [entry.strip() for entry in evidence],
            }
        )

    return {
        "schema_version": 1,
        "run_id": run_id,
        "generated_at": generated_at,
        "window": {"start": start, "end": end},
        "dry_run": True,
        "items": items,
    }


def build_digest_payload(
    draft: dict[str, Any],
    mail_input: dict[str, Any],
    *,
    generated_at: str,
) -> dict[str, Any]:
    messages = list(mail_input.get("messages", []))
    raw_cov = mail_input.get("coverage", {})
    window = mail_input.get("window", {})
    matched = int(raw_cov.get("matched", len(messages)))
    low_priority = draft.get("low_priority_summary", [])
    if not isinstance(low_priority, list):
        raise ValueError("draft.low_priority_summary must be an array")

    return {
        "schema_version": 1,
        "generated_at": generated_at,
        "mode": "recent",
        "headline": str(draft.get("headline", "")).strip() or "暂无新邮件摘要。",
        "needs_action": build_digest_items(
            draft.get("needs_action"), messages, section="needs_action"
        ),
        "waiting_or_risks": build_digest_items(
            draft.get("waiting_or_risks"), messages, section="waiting_or_risks"
        ),
        "project_updates": build_digest_items(
            draft.get("project_updates"), messages, section="project_updates"
        ),
        "low_priority_summary": [str(item) for item in low_priority],
        "coverage": {
            "window": window,
            "folders_scanned": len(raw_cov.get("folders", [])),
            "scanned": int(raw_cov.get("scanned", 0)),
            "matched": matched,
            "read_in_depth": matched,
            "skipped": int(raw_cov.get("skipped", 0)),
            "partial": bool(raw_cov.get("partial", False)),
            "warnings": list(raw_cov.get("warnings", [])),
        },
    }


def render_digest_markdown(digest: dict[str, Any]) -> str:
    cov = digest["coverage"]
    win = cov.get("window", {})
    lines = [
        "# Outlook 邮件摘要（过去 72 小时）",
        "",
        f"生成时间：{digest['generated_at']}  ",
        f"统计窗口：{win.get('start', '')} 至 {win.get('end', '')}",
        "",
        "## 1. 一句话结论",
        digest["headline"],
        "",
    ]

    sections = [
        ("2. 需要我处理", digest["needs_action"]),
        ("3. 等待他人 / 风险", digest["waiting_or_risks"]),
        ("4. 重点关注 / 项目动态", digest["project_updates"]),
    ]
    for heading, entries in sections:
        lines.append(f"## {heading}")
        if not entries:
            lines.append("- 暂无。")
        else:
            for idx, item in enumerate(entries, start=1):
                lines.append(
                    f"{idx}. **{item['title']}**（状态：`{item['status']}`｜置信度：`{item['confidence']}`）"
                )
                lines.append(f"   - 摘要：{item['summary']}")
                lines.append(
                    f"   - 负责人：{item['owner']}｜截止：{item['deadline']}"
                )
        lines.append("")

    lines.append("## 5. 可略读")
    if not digest["low_priority_summary"]:
        lines.append("- 暂无。")
    else:
        for entry in digest["low_priority_summary"]:
            lines.append(f"- {entry}")
    lines.append("")

    lines.extend(
        [
            "## 6. 覆盖范围与不确定性",
            (
                f"- 扫描文件夹：{cov.get('folders_scanned', 0)} 个，"
                f"扫描 {cov.get('scanned', 0)} 封，命中 {cov.get('matched', 0)} 封，"
                f"跳过 {cov.get('skipped', 0)} 封，partial={cov.get('partial', False)}"
            ),
        ]
    )
    for warning in cov.get("warnings", []):
        lines.append(f"- 警告：{warning}")
    lines.append("")
    return "\n".join(lines)


def update_processed_state(
    state_path: Path,
    mail_input: dict[str, Any],
    *,
    now: datetime | None = None,
    retention_days: int = 14,
) -> dict[str, Any]:
    current = (now or datetime.now().astimezone()).replace(microsecond=0)
    cutoff = current - timedelta(days=retention_days)
    existing_keys: dict[str, str] = {}
    if state_path.is_file():
        try:
            loaded = load_json_object(state_path)
            raw = loaded.get("processed_keys", {})
            if isinstance(raw, dict):
                for key, ts_text in raw.items():
                    if not isinstance(key, str) or not key:
                        continue
                    try:
                        parsed = datetime.fromisoformat(str(ts_text))
                        if parsed.tzinfo is None:
                            parsed = parsed.replace(tzinfo=current.tzinfo)
                        if parsed >= cutoff:
                            existing_keys[key] = str(ts_text)
                    except Exception:
                        existing_keys[key] = current.isoformat(timespec="seconds")
        except Exception:
            existing_keys = {}

    now_iso = current.isoformat(timespec="seconds")
    for message in mail_input.get("messages", []):
        key = message.get("message_key")
        if isinstance(key, str) and key:
            existing_keys[key] = now_iso

    state_payload = {
        "schema_version": 1,
        "updated_at": now_iso,
        "processed_keys": existing_keys,
    }
    write_json(state_path, state_payload)
    return state_payload


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Deterministically build latest_digest.json, tag_plan.json, "
            "state_patch.json, and optional latest_digest.md from a compact draft."
        )
    )
    parser.add_argument("--draft", type=Path)
    parser.add_argument("--mail-input", type=Path, required=True)
    parser.add_argument("--digest-json", type=Path)
    parser.add_argument("--tag-plan", type=Path)
    parser.add_argument("--state-patch", type=Path)
    parser.add_argument("--digest-md", type=Path)
    parser.add_argument("--no-markdown", action="store_true")
    parser.add_argument("--state-file", type=Path)
    parser.add_argument("--update-state", action="store_true")
    parser.add_argument("--only-update-state", action="store_true")
    parser.add_argument("--run-id", type=str)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        mail_input = load_json_object(args.mail_input)
        if args.only_update_state:
            if args.state_file is None:
                raise ValueError("--state-file is required with --only-update-state")
            state = update_processed_state(args.state_file, mail_input)
            print(
                f"Updated processed state ({len(state['processed_keys'])} keys) -> {args.state_file}"
            )
            return 0

        for flag, val in (
            ("--draft", args.draft),
            ("--digest-json", args.digest_json),
            ("--tag-plan", args.tag_plan),
            ("--state-patch", args.state_patch),
        ):
            if val is None:
                raise ValueError(f"{flag} is required")

        assert args.draft is not None
        assert args.digest_json is not None
        assert args.tag_plan is not None
        assert args.state_patch is not None

        draft = load_json_object(args.draft)
        now = datetime.now().astimezone().replace(microsecond=0)
        generated_at = now.isoformat(timespec="seconds")
        run_id = args.run_id or f"recent-{now:%Y%m%d-%H%M%S}"

        digest = build_digest_payload(draft, mail_input, generated_at=generated_at)
        patch = build_state_patch(draft.get("state_patch"), mail_input.get("messages", []))
        tag_plan = build_tag_plan(
            draft.get("tag_proposals"),
            mail_input,
            run_id=run_id,
            generated_at=generated_at,
        )

        validate_digest(digest)
        validate_patch(patch)
        validate_tag_plan(tag_plan)

        write_json(args.digest_json, digest)
        write_json(args.state_patch, patch)
        write_json(args.tag_plan, tag_plan)

        if args.digest_md is not None and not args.no_markdown:
            args.digest_md.parent.mkdir(parents=True, exist_ok=True)
            args.digest_md.write_text(
                render_digest_markdown(digest), encoding="utf-8"
            )

        if args.update_state and args.state_file is not None:
            update_processed_state(args.state_file, mail_input, now=now)

        print(
            f"Built and validated outputs (run_id={run_id}, "
            f"tag_items={len(tag_plan['items'])})."
        )
        return 0
    except Exception as exc:
        print(f"build_outputs failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
