from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import win32com.client

from outlook_common import (
    MAIL_ITEM_CLASS,
    USER_FEEDBACK_CATEGORY,
    category_delimiter,
    category_sets_equal,
    decode_message_key,
    ensure_master_category,
    load_json_object,
    parse_categories,
    proposed_categories,
    serialize_categories,
    write_json,
)
from validate_tag_plan import validate_tag_plan


def mail_input_index(mail_input: dict[str, Any]) -> dict[str, dict[str, Any]]:
    if mail_input.get("schema_version") != 2:
        raise ValueError("mail_input.schema_version must be 2")
    messages = mail_input.get("messages")
    if not isinstance(messages, list):
        raise ValueError("mail_input.messages must be an array")
    result: dict[str, dict[str, Any]] = {}
    for index, message in enumerate(messages):
        if not isinstance(message, dict):
            raise ValueError(f"mail_input.messages[{index}] must be an object")
        key = message.get("message_key")
        if not isinstance(key, str) or not key:
            raise ValueError(f"mail_input.messages[{index}].message_key is invalid")
        if key in result:
            raise ValueError(f"mail_input contains duplicate message_key: {key}")
        result[key] = message
    return result


def process_plan(
    plan: dict[str, Any],
    mail_input: dict[str, Any],
    namespace: Any,
    *,
    apply: bool,
    max_items: int,
) -> dict[str, Any]:
    validate_tag_plan(plan)
    index = mail_input_index(mail_input)
    items = plan["items"]
    if len(items) > max_items:
        raise ValueError(
            f"Plan contains {len(items)} items; maximum allowed is {max_items}"
        )
    delimiter = category_delimiter()
    results: list[dict[str, Any]] = []

    for planned in items:
        message_key = planned["message_key"]
        result: dict[str, Any] = {
            "message_key": message_key,
            "subject": planned["subject"],
            "source_folder": planned["source_folder"],
            "proposed_ai_category": planned["proposed_ai_category"],
            "status": "error",
            "before_categories": [],
            "after_categories": [],
            "error": None,
        }
        try:
            collected = index.get(message_key)
            if collected is None:
                raise ValueError("message is not present in the current mail_input")
            if collected.get("tag_writable") is not True:
                raise ValueError("message is outside the configured tag write scope")
            if collected.get("source_folder") != planned["source_folder"]:
                raise ValueError("source_folder does not match current mail_input")
            if not category_sets_equal(
                collected.get("categories", []), planned["current_categories"]
            ):
                raise ValueError("planned categories do not match current mail_input")
            if planned["confidence"] != "high":
                result["status"] = "skipped_low_confidence"
                results.append(result)
                continue

            entry_id, store_id = decode_message_key(message_key)
            item = namespace.GetItemFromID(entry_id, store_id)
            if int(getattr(item, "Class", 0)) != MAIL_ITEM_CLASS:
                raise ValueError("target Outlook item is not a mail item")
            live_categories = parse_categories(
                getattr(item, "Categories", ""), delimiter
            )
            result["before_categories"] = live_categories
            if not category_sets_equal(
                live_categories, planned["current_categories"]
            ):
                result["status"] = "conflict"
                result["error"] = "Outlook categories changed after plan generation"
                results.append(result)
                continue
            if USER_FEEDBACK_CATEGORY.casefold() in {
                value.casefold() for value in live_categories
            }:
                result["status"] = "user_override"
                result["error"] = "User feedback category prevents automatic changes"
                result["after_categories"] = live_categories
                results.append(result)
                continue

            after = proposed_categories(
                live_categories, planned["proposed_ai_category"]
            )
            result["after_categories"] = after
            if category_sets_equal(live_categories, after):
                result["status"] = "unchanged"
                results.append(result)
                continue
            if not apply:
                result["status"] = "planned"
                results.append(result)
                continue

            ensure_master_category(namespace, planned["proposed_ai_category"])
            item.Categories = serialize_categories(after, delimiter)
            item.Save()
            verified = parse_categories(getattr(item, "Categories", ""), delimiter)
            if not category_sets_equal(verified, after):
                raise RuntimeError("Outlook category verification failed after Save")
            result["after_categories"] = verified
            result["status"] = "applied"
        except Exception as exc:
            result["error"] = str(exc)
        results.append(result)

    counts: dict[str, int] = {}
    for result in results:
        status = result["status"]
        counts[status] = counts.get(status, 0) + 1
    return {
        "schema_version": 1,
        "operation": "apply_tags",
        "run_id": plan["run_id"],
        "executed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "dry_run": not apply,
        "summary": counts,
        "items": results,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--mail-input", type=Path, required=True)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument("--audit-dir", type=Path)
    parser.add_argument("--max-items", type=int, default=10)
    parser.add_argument("--apply", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        plan = load_json_object(args.plan)
        mail_input = load_json_object(args.mail_input)
        audit_path: Path | None = None
        if args.apply:
            if args.audit_dir is None:
                raise ValueError("--audit-dir is required with --apply")
            validate_tag_plan(plan)
            audit_path = args.audit_dir / f"{plan['run_id']}-apply.json"
            if audit_path.exists():
                raise FileExistsError(f"Audit file already exists: {audit_path}")
        outlook = win32com.client.Dispatch("Outlook.Application")
        namespace = outlook.GetNamespace("MAPI")
        result = process_plan(
            plan,
            mail_input,
            namespace,
            apply=args.apply,
            max_items=max(1, args.max_items),
        )
        write_json(args.result, result)
        if args.apply:
            assert audit_path is not None
            write_json(audit_path, result)
            print(f"Audit: {audit_path}")
        print(f"Result: {args.result}")
        print(f"Summary: {result['summary']}")
        bad = sum(
            count
            for status, count in result["summary"].items()
            if status in {"error", "conflict"}
        )
        return 2 if bad else 0
    except Exception as exc:
        print(f"Tag operation failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
