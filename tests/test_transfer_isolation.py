"""Run the counts-only fictional isolation suite and inject counterexamples."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

DEMO = Path(__file__).resolve().parents[1] / "examples" / "transfer-continuity"


def invoke(*args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([sys.executable, "-B", "-S", *args], cwd=DEMO, capture_output=True, check=False, timeout=60)


class TransferIsolationTest(unittest.TestCase):
    def test_counts_only_from_real_cli(self) -> None:
        result = invoke("check_isolation.py")
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        expected = {
            "current_scope": 9, "unchanged_arguments": 4, "scripted_suggestion": 5,
            "scripted_abstention": 2, "no_choice_refused": 2,
        }
        self.assertEqual(json.loads(result.stdout), {
            key: {"checked": total, "failed": 0} for key, total in expected.items()
        })

    def test_contamination_and_wrong_advice_fail_without_echo(self) -> None:
        # Inject drift after real CLI preparation, and alter a recorded abstention.
        result = invoke("-c", """
import json
import check_isolation as suite

prepare = suite.prepare
run = suite.run

def contaminated(folder, events):
    source, trace, request = prepare(folder, events)
    if events[5]["text"] == suite.POISON:
        request["arguments"]["state"]["out_of_scope"] = "private-marker"
    return source, trace, request

def changed(*args):
    result = run(*args)
    if "--review" in args and not result.returncode:
        report = json.loads(result.stdout)
        if report["advisory"]["status"] == "abstained":
            report["advisory"] = {"status": "suggested", "resource": "private-marker"}
            result.stdout = json.dumps(report).encode()
    return result

suite.prepare = contaminated
suite.run = changed
raise SystemExit(suite.main())
""")
        self.assertEqual((result.returncode, result.stderr), (1, b""))
        self.assertNotIn(b"private-marker", result.stdout)
        counts = json.loads(result.stdout)
        self.assertEqual(counts["current_scope"]["failed"], 1)
        self.assertEqual(counts["unchanged_arguments"]["failed"], 1)
        self.assertEqual(counts["scripted_abstention"]["failed"], 2)
        self.assertEqual(counts["scripted_suggestion"]["failed"], 1)

    def test_incomplete_run_never_reports_a_partial_pass(self) -> None:
        result = invoke("-c", """
import check_isolation as suite

def broken(*args):
    raise OSError("private-marker")

suite.run = broken
raise SystemExit(suite.main())
""")
        self.assertEqual((result.returncode, result.stdout), (2, b""))
        self.assertNotIn(b"private-marker", result.stderr)


if __name__ == "__main__":
    unittest.main()
