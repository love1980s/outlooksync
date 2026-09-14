from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import win32com.client

from outlook_common import (
    MAIL_ITEM_CLASS,
    category_delimiter,
    category_sets_equal,
    decode_message_key,
    load_json_object,
    parse_categories,
    serialize_categories,
    write_json,
)


def rollback_audit(
    audit: dict[str, Any], namespace: Any, *, apply: bool
) -> dict[str, Any]:
    if audit.get("operation") != "apply_tags" or audit.get("dry_run") is not False:
        raise ValueError("Only a completed apply_tags audit can be rolled back")
    source_items = audit.get("items")
    if not isinstance(source_items, list):
        raise ValueError("Audit items must be an array")
    delimiter = category_delimiter()
    results: list[dict[str, Any]] = []

    for source in source_items:
        if not isinstance(source, dict) or source.get("status") != "applied":
            continue
        result: dict[str, Any] = {
            "message_key": source.get("message_key"),
            "subject": source.get("subject"),
            "status": "error",
            "before_categories": [],
            "after_categories": [],
            "error": None,
        }
        try:
            expected_current = source.get("after_categories")
            restore = source.get("before_categories")
            if not isinstance(expected_current, list) or not isinstance(restore, list):
                raise ValueError("Audit category snapshots are invalid")
            entry_id, store_id = decode_message_key(str(source.get("message_key", "")))
            item = namespace.GetItemFromID(entry_id, store_id)
            if int(getattr(item, "Class", 0)) != MAIL_ITEM_CLASS:
                raise ValueError("target Outlook item is not a mail item")
            live = parse_categories(getattr(item, "Categories", ""), delimiter)
            result["before_categories"] = live
            result["after_categories"] = restore
            if not category_sets_equal(live, expected_current):
                result["status"] = "conflict"
                result["error"] = "Outlook categories changed after the original apply"
                results.append(result)
                continue
            if category_sets_equal(live, restore):
                result["status"] = "unchanged"
                results.append(result)
                continue
            if not apply:
                result["status"] = "planned"
                results.append(result)
                continue
            item.Categories = serialize_categories(restore, delimiter)
            item.Save()
            verified = parse_categories(getattr(item, "Categories", ""), delimiter)
            if not category_sets_equal(verified, restore):
                raise RuntimeError("Outlook category verification failed after rollback")
            result["after_categories"] = verified
            result["status"] = "rolled_back"
        except Exception as exc:
            result["error"] = str(exc)
        results.append(result)

    counts: dict[str, int] = {}
    for result in results:
        status = result["status"]
        counts[status] = counts.get(status, 0) + 1
    return {
        "schema_version": 1,
        "operation": "rollback_tags",
        "source_run_id": audit.get("run_id"),
        "executed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "dry_run": not apply,
        "summary": counts,
        "items": results,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument("--audit-dir", type=Path)
    parser.add_argument("--apply", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        source = load_json_object(args.audit)
        audit_path: Path | None = None
        if args.apply:
            if args.audit_dir is None:
                raise ValueError("--audit-dir is required with --apply")
            timestamp = datetime.now().strftime("%Y%m%dT%H%M%S")
            audit_path = args.audit_dir / (
                f"{source.get('run_id', 'unknown')}-rollback-{timestamp}.json"
            )
            if audit_path.exists():
                raise FileExistsError(f"Audit file already exists: {audit_path}")
        outlook = win32com.client.Dispatch("Outlook.Application")
        namespace = outlook.GetNamespace("MAPI")
        result = rollback_audit(source, namespace, apply=args.apply)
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
        print(f"Rollback failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
