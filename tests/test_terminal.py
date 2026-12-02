"""Offline checks for the readable terminal output."""

import io
import unittest

from ui.terminal import AgentTerminal

TICKET = {
    "id": "TKT-1011",
    "subject": "Everline Supply Co invoice held up",
    "body": "The invoice is held. Reference INV-0342.\x1b[31m injected color\x1b[0m",
    "reported_by": "ops@everline.example",
    "created_at": "2026-09-04",
    "referenced_doc": None,
}

LOOKUP = {
    "attempt": 1,
    "tool_name": "get_invoice",
    "arguments": '{"invoice_id": "INV-0342"}',
    "observation": {
        "status": "ok",
        "invoice": {
            "id": "INV-0342",
            "so_id": "SO-0334",
            "customer_id": "C-136",
            "status": "BLOCKED",
            "blocked_reason": "CREDIT_CHECK_FAILED",
        },
    },
    "cache_hit": False,
}

EMPTY_JOBS = {
    "attempt": 2,
    "tool_name": "get_job_runs",
    "arguments": '{"job_name": "price_sync", "date_range": {"start_date": "2026-07-01", "end_date": "2026-07-31"}}',
    "observation": {
        "status": "not_found",
        "message": "No job runs found in this date range",
        "history": {"earliest_recorded_run": "2026-08-22", "last_success_on_or_before_end_date": None},
    },
    "cache_hit": False,
}

VERIFIED = {
    "root_cause_code": "CREDIT_LIMIT_STALE_SYNC",
    "root_cause_explanation": "Failed credit_sync runs left payments unapplied.",
    "evidence": [
        {"entity": "invoice", "id": "INV-0342", "field": "blocked_reason", "observed": "CREDIT_CHECK_FAILED"},
        {"entity": "job_run", "id": "JR-0923", "field": "status", "observed": "FAILED"},
    ],
    "proposed_fix": {"action": "RERUN_JOB", "target": "credit_sync"},
    "confidence": 0.95,
    "escalate": False,
    "verification": {"status": "passed", "errors": []},
    "tool_attempts": 4,
    "tool_budget": 8,
    "model_calls": 5,
    "elapsed_ms": 16250,
    "model_usage": {"input_tokens": 15484, "output_tokens": 592},
    "termination_reason": "final_model_response",
}

OUT_OF_SCOPE = dict(
    VERIFIED,
    root_cause_code="UNKNOWN",
    proposed_fix={"action": "ESCALATE", "target": "human support"},
    escalate=True,
    verification={"status": "insufficient", "errors": ["Unknown issue requires review"]},
)


def render(result, score=None, lookups=(LOOKUP,)):
    stream = io.StringIO()
    terminal = AgentTerminal(stream=stream)
    terminal.header(TICKET, "voyager", "qwen38-27b", 8)
    for record in lookups:
        terminal.tool_result(record, 8)
    terminal.result(result, score)
    return stream.getvalue()


class TerminalTests(unittest.TestCase):
    def test_redirected_output_is_plain_ascii(self):
        text = render(VERIFIED)
        self.assertNotIn("\x1b", text)
        text.encode("ascii")  # raises if Unicode glyphs leaked into a non-terminal

    def test_ticket_control_sequences_are_removed(self):
        text = render(VERIFIED)
        self.assertIn("injected color", text)
        self.assertNotIn("[31m", text)

    def test_lookup_shows_purpose_and_plain_english_facts(self):
        text = render(VERIFIED)
        self.assertIn("[1/8] Read invoice INV-0342", text)
        self.assertIn("asks: is the invoice blocked, and why?", text)
        self.assertIn("Invoice is BLOCKED: failed the credit check", text)

    def test_empty_job_window_shows_history_summary(self):
        text = render(VERIFIED, lookups=(LOOKUP, EMPTY_JOBS))
        self.assertIn("nothing found", text)
        self.assertIn("job history only starts on 2026-08-22", text)

    def test_proof_is_in_english_with_raw_field_kept(self):
        text = render(VERIFIED)
        self.assertIn("Blocked because: Failed the credit check", text)
        self.assertIn("blocked_reason = CREDIT_CHECK_FAILED", text)
        self.assertIn("Job run JR-0923", text)

    def test_poster_details_are_still_shown(self):
        score = {"expected_code": "CREDIT_LIMIT_STALE_SYNC", "expected_action": "RERUN_JOB",
                 "code_ok": True, "action_ok": True, "resolved": True}
        text = render(VERIFIED, score)
        for expected in ("Diagnosis code", "CREDIT_LIMIT_STALE_SYNC", "Lookups: 4/8",
                         "Model calls: 5", "Time: 16.25s", "Cause correct: Yes",
                         "Action correct: Yes", "FULLY RESOLVED: YES"):
            self.assertIn(expected, text)

    def test_verified_diagnosis_has_a_bottom_line(self):
        text = render(VERIFIED)
        self.assertIn("VERIFIED DIAGNOSIS", text)
        self.assertIn("The transaction is blocked because the customer's recent payments", text)
        self.assertIn("Review and rerun the background job -> credit_sync", text)
        self.assertIn("Needs a person? No", text)
        self.assertNotIn("HUMAN REVIEW", text)

    def test_plain_values(self):
        from ui.terminal import plain_value

        self.assertEqual(plain_value("on_hold", "1"), "Yes")
        self.assertEqual(plain_value("applied_to_limit", "0"), "No")
        self.assertEqual(plain_value("tax_id", "null"), "Missing")
        self.assertEqual(plain_value("credit_limit", "25000.0"), "25,000")
        self.assertEqual(plain_value("status", "PARTIAL"), "Partially shipped")

    def test_out_of_scope_is_reported_as_correct_escalation(self):
        score = {"expected_code": "UNKNOWN", "expected_action": "ESCALATE",
                 "code_ok": True, "action_ok": True, "resolved": False}
        text = render(OUT_OF_SCOPE, score)
        self.assertIn("HUMAN REVIEW REQUIRED", text)
        flat = " ".join(text.split())
        self.assertIn("not one of the six problems it can diagnose", flat)
        self.assertIn("CORRECTLY ESCALATED", text)
        self.assertNotIn("FULLY RESOLVED: NO", text)


if __name__ == "__main__":
    unittest.main()
