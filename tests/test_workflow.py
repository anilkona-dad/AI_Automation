"""Verification tests for the Pehla Kadam pure-Python triage workflow."""

import csv
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from triage_workflow import (  # noqa: E402
    ALLOWED_INTENTS,
    DEFAULT_DRAFT_IDS,
    classify_python,
    draft_reply_python,
)


class TestTriageWorkflow(unittest.TestCase):
    def test_output_sheet_200_rows(self) -> None:
        with (REPO_ROOT / "data" / "support_messages_200.csv").open(encoding="utf-8") as f:
            inp = list(csv.DictReader(f))
        with (REPO_ROOT / "outputs" / "output_sheet.csv").open(encoding="utf-8") as f:
            out = list(csv.DictReader(f))

        self.assertEqual(len(inp), 200)
        self.assertEqual(len(out), 200)
        self.assertEqual([r["message_id"] for r in inp], [r["message_id"] for r in out])

        drafted = [r for r in out if r["draft_reply"]]
        self.assertEqual(len(drafted), 10)
        self.assertEqual(tuple(r["message_id"] for r in drafted), tuple(sorted(DEFAULT_DRAFT_IDS)))
        self.assertEqual(set(r["intent"] for r in drafted), set(ALLOWED_INTENTS))

        for r in out:
            self.assertIn(r["intent"], ALLOWED_INTENTS)
            if r["draft_reply"]:
                self.assertLess(len(r["draft_reply"].split()), 60)
                self.assertTrue(r["draft_reply"].isascii())
                if r["intent"] == "stop_messages":
                    self.assertNotIn("\n", r["draft_reply"])

    def test_disambiguation_edge_cases(self) -> None:
        self.assertEqual(
            classify_python("Please help. after certificate will companies call me"),
            "job_guarantee_question",
        )
        self.assertEqual(
            classify_python("Hi, UPI se pay kiya, amount deducted, access nahi mila !!"),
            "payment_failed",
        )
        self.assertEqual(
            classify_python("Hello sir, module 3 locked even after payment? thanks"),
            "course_access",
        )

    def test_fuzzy_fallback_handles_typos(self) -> None:
        self.assertEqual(classify_python("cirtificate pdf nvr came aftr final test"), "certificate_not_received")
        self.assertEqual(classify_python("by mistake bought ystrday need rfnd"), "refund_request")

    def test_all_intents_draft_hinglish_and_english(self) -> None:
        for intent in ALLOWED_INTENTS:
            for msg in ("bhai help kya hai", "Please help me with this"):
                reply = draft_reply_python(msg, intent)
                self.assertTrue(reply)
                self.assertLess(len(reply.split()), 60)
                self.assertTrue(reply.isascii())
                if intent == "stop_messages":
                    self.assertNotIn("\n", reply)


if __name__ == "__main__":
    unittest.main()
