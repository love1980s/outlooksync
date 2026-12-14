from __future__ import annotations

import sys
import unittest
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import apply_tags  # noqa: E402
import rollback_tags  # noqa: E402
from outlook_common import (  # noqa: E402
    decode_message_key,
    encode_message_key,
    proposed_categories,
)


class FakeCategories:
    def __init__(self) -> None:
        self.values: dict[str, int] = {}

    def Item(self, name: str):
        if name not in self.values:
            raise KeyError(name)
        return object()

    def Add(self, name: str, color: int) -> None:
        self.values[name] = color


class FakeItem:
    Class = 43

    def __init__(self, categories: str) -> None:
        self.Categories = categories
        self.save_count = 0

    def Save(self) -> None:
        self.save_count += 1


class FakeNamespace:
    def __init__(self, item: FakeItem) -> None:
        self.item = item
        self.Categories = FakeCategories()

    def GetItemFromID(self, entry_id: str, store_id: str) -> FakeItem:
        if (entry_id, store_id) != ("ENTRY", "STORE"):
            raise KeyError((entry_id, store_id))
        return self.item


def make_plan(message_key: str) -> dict:
    return {
        "schema_version": 1,
        "run_id": "test-run",
        "generated_at": "2026-08-17T18:00:00+08:00",
        "window": {
            "start": "2026-08-14T18:00:00+08:00",
            "end": "2026-08-17T18:00:00+08:00",
        },
        "dry_run": True,
        "items": [
            {
                "message_key": message_key,
                "subject": "Test subject",
                "source_folder": "Inbox",
                "current_categories": ["User Tag"],
                "proposed_ai_category": "AI - Action Required",
                "reason": "Explicit reply requested",
                "confidence": "high",
                "evidence": ["Please reply by Friday"],
            }
        ],
    }


def make_mail_input(message_key: str, *, writable: bool = True) -> dict:
    return {
        "schema_version": 2,
        "messages": [
            {
                "message_key": message_key,
                "source_folder": "Inbox",
                "tag_writable": writable,
                "categories": ["User Tag"],
            }
        ],
    }


class TagWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.message_key = encode_message_key("ENTRY", "STORE")
        apply_tags.category_delimiter = lambda: ","
        rollback_tags.category_delimiter = lambda: ","

    def test_message_key_round_trip(self) -> None:
        self.assertEqual(decode_message_key(self.message_key), ("ENTRY", "STORE"))

    def test_replaces_only_managed_ai_category(self) -> None:
        result = proposed_categories(
            ["User Tag", "AI - Focus"], "AI - Action Required"
        )
        self.assertEqual(result, ["User Tag", "AI - Action Required"])

    def test_dry_run_does_not_save(self) -> None:
        item = FakeItem("User Tag")
        result = apply_tags.process_plan(
            make_plan(self.message_key),
            make_mail_input(self.message_key),
            FakeNamespace(item),
            apply=False,
            max_items=10,
        )
        self.assertEqual(result["summary"], {"planned": 1})
        self.assertEqual(item.Categories, "User Tag")
        self.assertEqual(item.save_count, 0)

    def test_apply_preserves_user_category_and_saves(self) -> None:
        item = FakeItem("User Tag")
        namespace = FakeNamespace(item)
        result = apply_tags.process_plan(
            make_plan(self.message_key),
            make_mail_input(self.message_key),
            namespace,
            apply=True,
            max_items=10,
        )
        self.assertEqual(result["summary"], {"applied": 1})
        self.assertEqual(item.Categories, "User Tag,AI - Action Required")
        self.assertEqual(item.save_count, 1)
        self.assertEqual(namespace.Categories.values["AI - Action Required"], 1)

    def test_live_category_conflict_blocks_write(self) -> None:
        item = FakeItem("User Tag,Manual Change")
        result = apply_tags.process_plan(
            make_plan(self.message_key),
            make_mail_input(self.message_key),
            FakeNamespace(item),
            apply=True,
            max_items=10,
        )
        self.assertEqual(result["summary"], {"conflict": 1})
        self.assertEqual(item.save_count, 0)

    def test_sent_context_is_not_writable(self) -> None:
        item = FakeItem("User Tag")
        result = apply_tags.process_plan(
            make_plan(self.message_key),
            make_mail_input(self.message_key, writable=False),
            FakeNamespace(item),
            apply=True,
            max_items=10,
        )
        self.assertEqual(result["summary"], {"error": 1})
        self.assertEqual(item.save_count, 0)

    def test_user_feedback_category_blocks_write(self) -> None:
        plan = make_plan(self.message_key)
        plan["items"][0]["current_categories"] = [
            "User Tag",
            "AI - Wrong Classification",
        ]
        mail_input = make_mail_input(self.message_key)
        mail_input["messages"][0]["categories"] = plan["items"][0][
            "current_categories"
        ]
        item = FakeItem("User Tag,AI - Wrong Classification")
        result = apply_tags.process_plan(
            plan,
            mail_input,
            FakeNamespace(item),
            apply=True,
            max_items=10,
        )
        self.assertEqual(result["summary"], {"user_override": 1})
        self.assertEqual(item.save_count, 0)

    def test_rollback_restores_original_categories(self) -> None:
        item = FakeItem("User Tag,AI - Action Required")
        audit = {
            "operation": "apply_tags",
            "dry_run": False,
            "run_id": "test-run",
            "items": [
                {
                    "status": "applied",
                    "message_key": self.message_key,
                    "subject": "Test subject",
                    "before_categories": ["User Tag"],
                    "after_categories": ["User Tag", "AI - Action Required"],
                }
            ],
        }
        result = rollback_tags.rollback_audit(
            audit, FakeNamespace(item), apply=True
        )
        self.assertEqual(result["summary"], {"rolled_back": 1})
        self.assertEqual(item.Categories, "User Tag")
        self.assertEqual(item.save_count, 1)


if __name__ == "__main__":
    unittest.main()
