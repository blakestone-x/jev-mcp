"""Run the actual stdlib CLI over synthetic differential and rejection traces."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


def run(path):
    return subprocess.run([sys.executable, "-B", "-S", HERE / "compare.py", path],
                          capture_output=True, timeout=10)


class DifferentialTest(unittest.TestCase):
    def setUp(self):
        self.source = HERE / "fictional.json"
        self.document = json.loads(self.source.read_bytes())

    def change(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        file = Path(temporary.name) / "SECRET-path.json"
        file.write_text(json.dumps(self.document))
        return run(file)

    def test_existing_example_exposes_an_unsafe_slot_release_hidden_by_final_run_state(self):
        result = run(self.source)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        self.assertEqual(run(self.source).stdout, result.stdout)
        report = json.loads(result.stdout)
        self.assertEqual(report["event_count"], 10)
        self.assertEqual(report["unsupported_ready_events"], 1)
        self.assertEqual(report["unsupported_ready_frames"], 5)
        self.assertEqual(report["differing_run_ready_frames"], 0)
        self.assertEqual(report["final"]["baseline_ready_slots"], ["label", "overview"])
        self.assertEqual(report["final"]["gated_ready_slots"], ["overview"])
        self.assertFalse(report["final"]["baseline_run_ready"])
        self.assertFalse(report["final"]["gated_run_ready"])
        first, dup, timeout, *_ = report["differences"]
        self.assertEqual((first["event_index"], first["reply"]), (6, "reply-late-label-a"))
        self.assertEqual((first["event_attempt"], first["current_attempt"]), ("label-a", "label-b"))
        self.assertEqual(first["gated_event_disposition"], "stale")
        self.assertEqual(first["new_unsupported_ready_slots"], ["label"])
        self.assertEqual(dup["gated_event_disposition"], "duplicate")
        self.assertEqual(dup["new_unsupported_ready_slots"], [])
        self.assertEqual(timeout["gated_event_disposition"], "pending_timeout")
        self.assertEqual(timeout["new_unsupported_ready_slots"], [])

    def test_finished_runs_can_agree_after_earlier_false_full_readiness(self):
        self.document["slots"].remove("serial")
        events = self.document["events"]
        del events[-2:]
        events.append({**events[-1], "type": "reply", "reply": "reply-label-b", "verdict": "usable"})
        result = self.change()
        self.assertEqual(result.returncode, 0)
        report = json.loads(result.stdout)
        self.assertEqual(report["differing_run_ready_frames"], 3)
        self.assertTrue(report["differences"][0]["baseline_run_ready"])
        self.assertFalse(report["differences"][0]["gated_run_ready"])
        self.assertTrue(report["final"]["baseline_run_ready"])
        self.assertTrue(report["final"]["gated_run_ready"])

    def test_matching_case_and_timeout_without_reply_have_no_added_readiness(self):
        self.document["events"] = [e for e in self.document["events"] if e.get("reply") != "reply-late-label-a"]
        result = self.change()
        self.assertEqual(result.returncode, 0)
        report = json.loads(result.stdout)
        self.assertEqual(report["unsupported_ready_events"], 0)
        self.assertEqual(report["differences"], [])
        self.assertEqual(report["final"]["baseline_ready_slots"], report["final"]["gated_ready_slots"])

    def test_stale_negative_can_withhold_a_current_ready_attempt_in_baseline(self):
        events = self.document["events"]
        events.extend([
            {**events[7], "type": "reply", "reply": "reply-label-b", "verdict": "usable"},
            {**events[5], "reply": "reply-stale-negative", "verdict": "retake"},
        ])
        result = self.change()
        self.assertEqual(result.returncode, 0)
        report = json.loads(result.stdout)
        last = report["differences"][-1]
        self.assertEqual(last["event_index"], 12)
        self.assertEqual(last["gated_event_disposition"], "stale")
        self.assertEqual(last["unsupported_ready_slots"], [])
        self.assertEqual(last["withheld_ready_slots"], ["label"])

    def test_later_invalid_event_fail_closed_even_after_detecting_a_divergence(self):
        self.document["events"][-1]["asset"] = "bad-asset"
        result = self.change()
        self.assertEqual((result.returncode, result.stdout), (2, b""))
        self.assertIn(b"event 10: attempt binding mismatch", result.stderr)
        self.assertNotIn(b"SECRET", result.stderr)

    def test_existing_differential_receipt_renders_without_replaying(self):
        result = self.render(run(self.source).stdout)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        for text in (b"Inspect event 6", b'href="#event-6"', b'id="event-6"',
                     b"reply-late-label-a", b"label-a", b"label-b",
                     b"Snapshots disagreeing on whole-run readiness</dt><dd>0", b"not proof of origin"):
            self.assertIn(text, result.stdout)
        self.assertNotIn(b"<script", result.stdout)
        self.assertNotIn(b"asset-", result.stdout)

    def test_checked_in_page_matches_actual_cli_bytes(self):
        receipt = run(self.source)
        self.assertEqual((receipt.returncode, receipt.stderr), (0, b""))
        rendered = self.render(receipt.stdout)
        self.assertEqual((rendered.returncode, rendered.stderr), (0, b""))
        self.assertEqual(rendered.stdout, (HERE / "fictional-comparison.html").read_bytes())

    def test_renderer_reports_no_differences_without_a_broken_event_link(self):
        self.document["events"] = [e for e in self.document["events"] if e.get("reply") != "reply-late-label-a"]
        report = self.change()
        self.assertEqual(report.returncode, 0)
        result = self.render(report.stdout)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        self.assertIn(b"No slot readiness differences were recorded.", result.stdout)
        self.assertNotIn(b' href="#event-', result.stdout)

    def test_renderer_rejects_wrong_or_contradictory_receipt_without_partial_html(self):
        report = json.loads(run(self.source).stdout)
        wrong = (HERE / "fictional-result.json").read_bytes()
        duplicate = b'{"schema":0,' + json.dumps(report).encode()[1:]
        malformed = [wrong, duplicate, b'\xff', b' ' * (512 * 1024 + 1)]
        for field, value in (("unsupported_ready_events", 2), ("event_count", True),
                             ("differing_run_ready_frames", 1), ("source", "not-fictional")):
            malformed.append(json.dumps({**report, field: value}).encode())
        report["differences"][-1]["event_index"] = 9
        malformed.append(json.dumps(report).encode())
        for packet in malformed:
            with self.subTest(size=len(packet)):
                result = self.render(packet)
                self.assertEqual((result.returncode, result.stdout), (2, b""))
                self.assertIn(b"INVALID: expected a valid bounded fictional comparison receipt", result.stderr)

    @staticmethod
    def render(data):
        return subprocess.run([sys.executable, "-B", "-S", HERE / "render.py", "--differential"],
                              input=data, capture_output=True, timeout=10)
