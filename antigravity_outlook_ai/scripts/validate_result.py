from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from validate_tag_plan import validate_tag_plan


DIGEST_KEYS = {
    "schema_version",
    "generated_at",
    "mode",
    "headline",
    "needs_action",
    "waiting_or_risks",
    "project_updates",
    "low_priority_summary",
    "coverage",
}
PATCH_KEYS = {
    "schema_version",
    "upsert_entities",
    "upsert_relationships",
    "upsert_action_items",
    "close_action_items",
    "feedback_observations",
}
ITEM_KEYS = {
    "title",
    "summary",
    "status",
    "owner",
    "deadline",
    "confidence",
    "evidence_message_keys",
    "web_link",
}


def load_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain one JSON object.")
    return value


def require_exact_keys(
    value: dict[str, Any],
    expected: set[str],
    label: str,
) -> None:
    missing = sorted(expected - set(value))
    unknown = sorted(set(value) - expected)
    if missing or unknown:
        raise ValueError(
            f"{label} keys invalid; missing={missing}, unknown={unknown}"
        )


def validate_digest(value: dict[str, Any]) -> None:
    require_exact_keys(value, DIGEST_KEYS, "digest")
    if value["schema_version"] != 1:
        raise ValueError("digest.schema_version must be 1")
    if value["mode"] not in {"recent", "morning", "evening"}:
        raise ValueError("digest.mode must be recent, morning, or evening")
    for field in (
        "needs_action",
        "waiting_or_risks",
        "project_updates",
        "low_priority_summary",
    ):
        if not isinstance(value[field], list):
            raise ValueError(f"digest.{field} must be an array")
    for field in ("needs_action", "waiting_or_risks", "project_updates"):
        for index, item in enumerate(value[field]):
            if not isinstance(item, dict):
                raise ValueError(f"digest.{field}[{index}] must be an object")
            require_exact_keys(item, ITEM_KEYS, f"digest.{field}[{index}]")
            if not isinstance(item["evidence_message_keys"], list):
                raise ValueError(
                    f"digest.{field}[{index}].evidence_message_keys must be an array"
                )
    coverage = value["coverage"]
    if not isinstance(coverage, dict):
        raise ValueError("digest.coverage must be an object")
    for key in ("matched", "read_in_depth", "partial", "warnings"):
        if key not in coverage:
            raise ValueError(f"digest.coverage.{key} is required")


def validate_patch(value: dict[str, Any]) -> None:
    require_exact_keys(value, PATCH_KEYS, "state_patch")
    if value["schema_version"] != 1:
        raise ValueError("state_patch.schema_version must be 1")
    for key in PATCH_KEYS - {"schema_version"}:
        if not isinstance(value[key], list):
            raise ValueError(f"state_patch.{key} must be an array")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--digest", type=Path, required=True)
    parser.add_argument("--patch", type=Path, required=True)
    parser.add_argument("--tag-plan", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    digest = load_object(args.digest)
    patch = load_object(args.patch)
    validate_digest(digest)
    validate_patch(patch)
    if args.tag_plan is not None:
        validate_tag_plan(load_object(args.tag_plan))
    print("Validation passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
