from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Any

from outlook_common import (
    AUTO_CATEGORY_NAMES,
    decode_message_key,
    load_json_object,
)


PLAN_KEYS = {
    "schema_version",
    "run_id",
    "generated_at",
    "window",
    "dry_run",
    "items",
}
WINDOW_KEYS = {"start", "end"}
ITEM_KEYS = {
    "message_key",
    "subject",
    "source_folder",
    "current_categories",
    "proposed_ai_category",
    "reason",
    "confidence",
    "evidence",
}
RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,100}$")


def require_exact_keys(
    value: dict[str, Any], expected: set[str], label: str
) -> None:
    missing = sorted(expected - set(value))
    unknown = sorted(set(value) - expected)
    if missing or unknown:
        raise ValueError(
            f"{label} keys invalid; missing={missing}, unknown={unknown}"
        )


def require_string(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value


def validate_tag_plan(value: dict[str, Any]) -> None:
    require_exact_keys(value, PLAN_KEYS, "tag_plan")
    if value["schema_version"] != 1:
        raise ValueError("tag_plan.schema_version must be 1")
    run_id = require_string(value["run_id"], "tag_plan.run_id")
    if not RUN_ID_PATTERN.fullmatch(run_id):
        raise ValueError("tag_plan.run_id contains unsupported characters")
    require_string(value["generated_at"], "tag_plan.generated_at")
    if value["dry_run"] is not True:
        raise ValueError("tag_plan.dry_run must be true")
    window = value["window"]
    if not isinstance(window, dict):
        raise ValueError("tag_plan.window must be an object")
    require_exact_keys(window, WINDOW_KEYS, "tag_plan.window")
    require_string(window["start"], "tag_plan.window.start")
    require_string(window["end"], "tag_plan.window.end")
    items = value["items"]
    if not isinstance(items, list):
        raise ValueError("tag_plan.items must be an array")

    message_keys: set[str] = set()
    for index, item in enumerate(items):
        label = f"tag_plan.items[{index}]"
        if not isinstance(item, dict):
            raise ValueError(f"{label} must be an object")
        require_exact_keys(item, ITEM_KEYS, label)
        message_key = require_string(item["message_key"], f"{label}.message_key")
        decode_message_key(message_key)
        if message_key in message_keys:
            raise ValueError(f"{label}.message_key is duplicated")
        message_keys.add(message_key)
        require_string(item["subject"], f"{label}.subject")
        require_string(item["source_folder"], f"{label}.source_folder")
        require_string(item["reason"], f"{label}.reason")
        if item["proposed_ai_category"] not in AUTO_CATEGORY_NAMES:
            raise ValueError(f"{label}.proposed_ai_category is not allowed")
        if item["confidence"] not in {"high", "medium", "low"}:
            raise ValueError(f"{label}.confidence is invalid")
        for field in ("current_categories", "evidence"):
            if not isinstance(item[field], list) or not all(
                isinstance(entry, str) for entry in item[field]
            ):
                raise ValueError(f"{label}.{field} must be an array of strings")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    validate_tag_plan(load_json_object(args.plan))
    print("Tag plan validation passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
