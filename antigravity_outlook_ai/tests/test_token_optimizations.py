from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import build_outputs  # noqa: E402
import collect_mail  # noqa: E402
from outlook_common import encode_message_key  # noqa: E402
from validate_result import validate_digest, validate_patch  # noqa: E402
from validate_tag_plan import validate_tag_plan  # noqa: E402


def make_sample_mail_input() -> dict:
    key0 = encode_message_key("ENTRY0", "STORE0")
    key1 = encode_message_key("ENTRY1", "STORE0")
    key2 = encode_message_key("ENTRY2", "STORE0")
    key3 = encode_message_key("ENTRY3", "STORE0")
    return {
        "schema_version": 2,
        "generated_at": "2026-12-14T10:00:00",
        "mode": "recent",
        "window": {
            "days": 3,
            "start": "2026-12-11T10:00:00",
            "end": "2026-12-14T10:00:00",
            "timezone": "local",
        },
        "coverage": {
            "folders": [{"folder": "收件箱", "scanned": 10, "matched": 4}],
            "scanned": 10,
            "matched": 4,
            "skipped": 0,
            "partial": False,
            "warnings": [],
        },
        "messages": [
            {
                "message_key": key0,
                "entry_id": "ENTRY0",
                "store_id": "STORE0",
                "source_folder": "收件箱",
                "context_role": "mailbox",
                "tag_writable": True,
                "subject": "回复: 项目A排期确认",
                "sender_name": "Alice",
                "sender_email": "alice@example.com",
                "to": "Me",
                "cc": "",
                "received_at": "2026-12-14T09:00:00",
                "sent_at": "2026-12-14T09:00:00",
                "unread": True,
                "importance": 1,
                "categories": [],
                "conversation_topic": "项目A排期确认",
                "internet_message_id": "<0@example.com>",
                "web_link": None,
                "body": "请今天确认排期。\r\n<https://apc01.safelinks.protection.outlook.com/?url=https%3A%2F%2Fexample.com&data=abc>",
                "body_truncated": False,
            },
            {
                "message_key": key1,
                "entry_id": "ENTRY1",
                "store_id": "STORE0",
                "source_folder": "已发送邮件",
                "context_role": "sent_context",
                "tag_writable": False,
                "subject": "Re: 项目A排期确认",
                "sender_name": "Me",
                "sender_email": "me@example.com",
                "to": "Alice",
                "cc": "",
                "received_at": "2026-12-13T18:00:00",
                "sent_at": "2026-12-13T18:00:00",
                "unread": False,
                "importance": 1,
                "categories": [],
                "conversation_topic": "项目A排期确认",
                "internet_message_id": "<1@example.com>",
                "web_link": None,
                "body": "我昨天已经回复过一次方案。",
                "body_truncated": False,
            },
            {
                "message_key": key2,
                "entry_id": "ENTRY2",
                "store_id": "STORE0",
                "source_folder": "收件箱",
                "context_role": "mailbox",
                "tag_writable": True,
                "subject": "历史重点通知",
                "sender_name": "Bob",
                "sender_email": "bob@example.com",
                "to": "Me",
                "cc": "",
                "received_at": "2026-12-12T10:00:00",
                "sent_at": "2026-12-12T10:00:00",
                "unread": True,
                "importance": 1,
                "categories": ["AI - Focus"],
                "conversation_topic": "历史重点通知",
                "internet_message_id": "<2@example.com>",
                "web_link": None,
                "body": "之前已打标，无关新话题。",
                "body_truncated": False,
            },
            {
                "message_key": key3,
                "entry_id": "ENTRY3",
                "store_id": "STORE0",
                "source_folder": "收件箱",
                "context_role": "mailbox",
                "tag_writable": True,
                "subject": "已读普通邮件",
                "sender_name": "Carol",
                "sender_email": "carol@example.com",
                "to": "Me",
                "cc": "",
                "received_at": "2026-12-12T08:00:00",
                "sent_at": "2026-12-12T08:00:00",
                "unread": False,
                "importance": 1,
                "categories": [],
                "conversation_topic": "已读普通邮件",
                "internet_message_id": "<3@example.com>",
                "web_link": None,
                "body": "已读无需处理。",
                "body_truncated": False,
            },
        ],
    }


class TokenOptimizationTests(unittest.TestCase):
    def test_clean_compact_body_strips_noise_and_handles_quotes(self) -> None:
        raw = (
            "Hi\u200b\u034f\ufeff, 请查看 "
            "<https://apc01.safelinks.protection.outlook.com/?url=https%3A%2F%2Ffoo.bar&data=123> "
            "或联系 <mailto:test@example.com> "
            "以及长链接 https://example.com/" + ("a" * 90)
        )
        cleaned, truncated = collect_mail.clean_compact_body(raw, limit=1500)
        self.assertFalse(truncated)
        self.assertNotIn("\u200b", cleaned)
        self.assertNotIn("safelinks", cleaned)
        self.assertNotIn("mailto:", cleaned)
        self.assertIn("[link]", cleaned)
        self.assertIn("[url]", cleaned)

        long_head = "请按以下要求推进本周交付物，确保所有模块在周五前完成集成测试与安全检查，" * 8
        long_thread = (
            f"{long_head}\n________________________________\n"
            "发件人: Older Sender\n发送时间: 2026-12-10\n老邮件历史内容"
        )
        trimmed, _ = collect_mail.clean_compact_body(long_thread, limit=1500)
        self.assertIn("[quoted history omitted]", trimmed)
        self.assertNotIn("老邮件历史内容", trimmed)

        short_head_thread = (
            "同意\n________________________________\n"
            "发件人: Requester\n发送时间: 2026-12-10\n主题: 请批复 5000 元预算"
        )
        preserved, _ = collect_mail.clean_compact_body(short_head_thread, limit=1500)
        self.assertIn("请批复 5000 元预算", preserved)

    def test_build_compact_payload_incremental_and_noop_gate(self) -> None:
        mail_input = make_sample_mail_input()
        compact = collect_mail.build_compact_payload(
            mail_input,
            incremental=True,
            force=False,
            processed_keys=set(),
            compact_body_chars=1500,
        )
        self.assertEqual(compact["status"], "HAS_NEW_MAIL")
        self.assertEqual(compact["counts"]["new_candidates"], 1)
        self.assertEqual(compact["counts"]["thread_context"], 1)
        self.assertEqual(compact["counts"]["existing_ai_tagged"], 1)
        self.assertEqual(compact["counts"]["omitted_other"], 1)

        idxs = [m["idx"] for m in compact["messages"]]
        self.assertEqual(idxs, [0, 1])
        self.assertEqual(compact["messages"][0]["role"], "new_candidate")
        self.assertEqual(compact["messages"][1]["role"], "thread_context")
        for m in compact["messages"]:
            self.assertNotIn("message_key", m)
            self.assertNotIn("entry_id", m)
            self.assertNotIn("store_id", m)

        # When candidate 0 is already processed, gate returns NO_NEW_MAIL
        key0 = mail_input["messages"][0]["message_key"]
        noop = collect_mail.build_compact_payload(
            mail_input,
            incremental=True,
            force=False,
            processed_keys={key0},
            compact_body_chars=1500,
        )
        self.assertEqual(noop["status"], "NO_NEW_MAIL")
        self.assertEqual(noop["counts"]["new_candidates"], 0)
        self.assertEqual(noop["messages"], [])

        # Force mode overrides processed_keys
        forced = collect_mail.build_compact_payload(
            mail_input,
            incremental=True,
            force=True,
            processed_keys={key0},
            compact_body_chars=1500,
        )
        self.assertEqual(forced["status"], "HAS_NEW_MAIL")
        self.assertEqual(forced["counts"]["new_candidates"], 1)

    def test_build_outputs_expands_indices_and_validates(self) -> None:
        mail_input = make_sample_mail_input()
        draft = {
            "headline": "有 1 封新邮件需要确认排期。",
            "needs_action": [
                {
                    "title": "项目A排期确认",
                    "summary": "Alice 请今天确认排期。",
                    "status": "action_required",
                    "owner": "Me",
                    "deadline": "今天",
                    "confidence": "high",
                    "evidence_idxs": [0, 1],
                }
            ],
            "waiting_or_risks": [],
            "project_updates": [],
            "low_priority_summary": ["已读普通邮件 1 封。"],
            "tag_proposals": [
                {
                    "idx": 0,
                    "proposed_ai_category": "AI - Action Required",
                    "reason": "未读且明确要求今天确认排期。",
                    "confidence": "high",
                    "evidence": ["unread: true", "请今天确认排期"],
                }
            ],
            "state_patch": {
                "upsert_entities": [
                    {
                        "id": "proj-a",
                        "type": "project",
                        "name": "项目A",
                        "status": "inferred",
                        "evidence_idxs": [0],
                    }
                ],
                "upsert_relationships": [],
                "upsert_action_items": [],
                "close_action_items": [],
                "feedback_observations": [],
            },
        }
        digest = build_outputs.build_digest_payload(
            draft, mail_input, generated_at="2026-12-14T10:05:00+08:00"
        )
        patch = build_outputs.build_state_patch(
            draft["state_patch"], mail_input["messages"]
        )
        plan = build_outputs.build_tag_plan(
            draft["tag_proposals"],
            mail_input,
            run_id="recent-20261214-100500",
            generated_at="2026-12-14T10:05:00+08:00",
        )
        validate_digest(digest)
        validate_patch(patch)
        validate_tag_plan(plan)

        self.assertEqual(
            digest["needs_action"][0]["evidence_message_keys"],
            [
                mail_input["messages"][0]["message_key"],
                mail_input["messages"][1]["message_key"],
            ],
        )
        self.assertEqual(
            plan["items"][0]["message_key"],
            mail_input["messages"][0]["message_key"],
        )
        self.assertEqual(plan["items"][0]["source_folder"], "收件箱")
        self.assertEqual(
            patch["upsert_entities"][0]["evidence_message_keys"],
            [mail_input["messages"][0]["message_key"]],
        )
        self.assertNotIn("evidence_idxs", patch["upsert_entities"][0])

        md = build_outputs.render_digest_markdown(digest)
        self.assertIn("## 1. 一句话结论", md)
        self.assertIn("## 6. 覆盖范围与不确定性", md)

    def test_build_outputs_rejects_unwritable_and_duplicate_idx(self) -> None:
        mail_input = make_sample_mail_input()
        with self.assertRaises(ValueError):
            build_outputs.build_tag_plan(
                [
                    {
                        "idx": 1,  # sent_context, tag_writable=False
                        "proposed_ai_category": "AI - Focus",
                        "reason": "test",
                        "confidence": "high",
                        "evidence": ["ev"],
                    }
                ],
                mail_input,
                run_id="test-unwritable",
                generated_at="2026-12-14T10:05:00+08:00",
            )

        with self.assertRaises(ValueError):
            build_outputs.build_tag_plan(
                [
                    {
                        "idx": 0,
                        "proposed_ai_category": "AI - Focus",
                        "reason": "a",
                        "confidence": "high",
                        "evidence": ["ev"],
                    },
                    {
                        "idx": 0,
                        "proposed_ai_category": "AI - Action Required",
                        "reason": "b",
                        "confidence": "high",
                        "evidence": ["ev"],
                    },
                ],
                mail_input,
                run_id="test-dup",
                generated_at="2026-12-14T10:05:00+08:00",
            )

    def test_processed_state_update_and_pruning(self) -> None:
        mail_input = make_sample_mail_input()
        now = datetime(2026, 12, 14, 10, 0, 0, tzinfo=timezone(timedelta(hours=8)))
        old_ts = (now - timedelta(days=20)).isoformat(timespec="seconds")
        fresh_ts = (now - timedelta(days=2)).isoformat(timespec="seconds")
        with tempfile.TemporaryDirectory() as tmpdir:
            state_path = Path(tmpdir) / "processed_state.json"
            state_path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "processed_keys": {
                            "stale_key": old_ts,
                            "recent_key": fresh_ts,
                        },
                    }
                ),
                encoding="utf-8",
            )
            state = build_outputs.update_processed_state(
                state_path, mail_input, now=now, retention_days=14
            )
            keys = state["processed_keys"]
            self.assertNotIn("stale_key", keys)
            self.assertIn("recent_key", keys)
            for m in mail_input["messages"]:
                self.assertIn(m["message_key"], keys)
            loaded = collect_mail.load_processed_keys(state_path)
            self.assertIn("recent_key", loaded)
            self.assertNotIn("stale_key", loaded)


if __name__ == "__main__":
    unittest.main()
