"""Exercise the no-dependency replay through its real local CLI."""

import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fictional.json"
EXPECTED = HERE / "fictional-result.json"


def cli(path):
    return subprocess.run([sys.executable, "-S", HERE / "replay.py", path],
                          capture_output=True, encoding="utf-8", timeout=10)


class ReplayTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.file = Path(work.name) / "input.json"
        self.document = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def invoke(self, value=None):
        self.file.write_text(json.dumps(self.document if value is None else value),
                             encoding="utf-8")
        return cli(self.file)

    def result(self, value=None):
        result = self.invoke(value)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        return json.loads(result.stdout)

    def invalid(self, message):
        result = self.invoke()
        self.assertEqual(result.returncode, 2, result)
        self.assertEqual(result.stdout, "")
        self.assertIn(message, result.stderr)

    def test_real_entry_and_frozen_ui_input(self):
        result = cli(FIXTURE)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, EXPECTED.read_text(encoding="utf-8"))
        receipt = json.loads(result.stdout)
        self.assertFalse(receipt["ready"])
        self.assertEqual(receipt["counts"],
                         {"ready": 1, "pending": 1, "review": 1, "retake": 0, "missing": 0})
        self.assertEqual([(r["attempt"], r["reason"]) for r in receipt["slots"]],
                         [("overview-a", "usable"), ("label-b", "timeout"),
                          ("serial-a", "inaccessible_text")])
        self.assertEqual(receipt["trace"][5]["disposition"], "stale")
        self.assertEqual(receipt["trace"][5]["recorded_verdict"], "usable")

    def test_duplicate_does_not_change_current_or_counts(self):
        full = self.result()
        duplicate = self.document["events"].pop(6)
        short = self.result()
        for field in ("slots", "ready", "counts"):
            self.assertEqual(full[field], short[field])
        self.document["events"].append(duplicate)
        self.assertEqual(self.result()["trace"][-1]["disposition"], "duplicate")

    def test_conflicts_abort_even_when_stale(self):
        self.document["events"][6]["verdict"] = "retake"
        self.invalid("event 7: conflicting reuse of reply identifier")

    def test_conflicting_current_verdict_under_another_reply_id_aborts(self):
        conflict = dict(self.document["events"][1], reply="reply-overview-other",
                        verdict="retake")
        self.document["events"].append(conflict)
        self.invalid("event 11: conflicting verdict for current attempt")

    def test_all_required_slots_needing_fresh_evidence_stay_not_ready(self):
        self.document["events"] = self.document["events"][:2]
        result = self.result()
        self.assertFalse(result["ready"])
        self.assertEqual([r["status"] for r in result["slots"]],
                         ["ready", "missing", "missing"])
        self.assertIsNone(result["slots"][1]["asset"])

    def test_current_reply_after_timeout_and_new_human_review_capture(self):
        events = self.document["events"]
        current = dict(events[5], attempt="label-b", asset="asset-label-b", reply="reply-label-b")
        events.append(current)
        self.assertEqual(self.result()["slots"][1]["status"], "ready")
        next_capture = dict(events[8], attempt="serial-b", asset="asset-serial-b")
        events.append(next_capture)
        self.assertEqual(self.result()["slots"][2]["reason"], "awaiting_reply")
        events.append(dict(next_capture, type="reply", reply="reply-serial-b", verdict="usable"))
        self.assertTrue(self.result()["ready"])

    def test_rubric_asset_and_slot_binding(self):
        for name, value, error in (("asset", "wrong-asset", "attempt binding mismatch"),
                                   ("slot", "serial", "attempt binding mismatch"),
                                   ("rubric", "display-v2", "rubric mismatch")):
            with self.subTest(field=name):
                invalid = deepcopy(self.document)
                invalid["events"][5][name] = value
                result = self.invoke(invalid)
                self.assertEqual(result.returncode, 2, result)
                self.assertEqual(result.stdout, "")
                self.assertIn(error, result.stderr)

    def test_unknown_attempt_and_reused_attempt_fail(self):
        self.document["events"][5]["attempt"] = "unknown"
        self.invalid("unknown attempt")
        self.document["events"].pop(5)
        self.document["events"].insert(5, self.document["events"][0])
        self.invalid("attempt identifier reused")

    def test_invalid_source_unexpected_text_and_limits(self):
        self.document["source"] = "recorded"
        self.invalid("expected an explicitly fictional")
        self.document["source"] = "fictional"
        self.document["events"][0]["filename"] = "synthetic.jpg"
        self.invalid("invalid event fields")
        self.document["events"] *= 26
        self.invalid("invalid event count")

    def test_invalid_json_duplicate_member_and_oversized_input(self):
        for raw, error in ((b'{"source":"fictional","source":"other"}', "duplicate JSON member"),
                           (b'{"n":NaN}', "unsupported JSON constant"),
                           (b'{"source":"\xff"}', "unreadable or malformed"),
                           (b" " * (128 * 1024 + 1), "fixture exceeds byte limit")):
            with self.subTest(error=error):
                self.file.write_bytes(raw)
                result = cli(self.file)
                self.assertEqual(result.returncode, 2, result)
                self.assertEqual(result.stdout, "")
                self.assertIn(error, result.stderr)
