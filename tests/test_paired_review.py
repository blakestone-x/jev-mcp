"""Exercise the real Jev exports with scripted replies at the external CLI boundary."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

DEMO = Path(__file__).resolve().parents[1] / "examples" / "glossary" / "paired_review.py"

# No Decision Delta checkout required. Check the handoff, not its comparison algorithm.
TOOL = """
import json
import sys
from pathlib import Path

_, paired, _, cases, *_ = sys.argv[1:]
assert sys.argv[1:] == ["--paired", paired, "--cases", cases, "--max-changed", "0", "--json"]
expected = [f"case-{n:02d}" for n in range(1, 9)]
assert json.loads(Path(cases).read_bytes()) == expected
rows = [json.loads(line) for line in Path(paired).read_bytes().splitlines()]
assert sorted(row["id"] for row in rows) == expected
assert all(set(row) == {"id", "baseline", "candidate"} for row in rows)
pairs = {row["id"]: (row["baseline"], row["candidate"]) for row in rows}
mode = Path(paired).stem
changes = {
    "action": {},
    "candidate": {"case-01": ("h2", "h3")},
    "reason": {"case-05": ("context_abstains", "invalid_choice"),
               "case-08": ("invalid_choice", "context_abstains")},
}[mode]
assert {key: pair for key, pair in pairs.items() if pair[0] != pair[1]} == changes
if mode == "action":
    assert pairs["case-01"] == ("override_acoustic", "override_acoustic")
transitions = [{"ids": [key], "from": a, "to": b} for key, (a, b) in changes.items()]
print(json.dumps({"gate": "pass" if mode == "action" else "fail", "matched": 8,
                  "changed": len(changes), "transitions": transitions, "inventory": {}}))
"""


def invoke(tmp_path: Path, reason_exit: int) -> subprocess.CompletedProcess[str]:
    tool = tmp_path / "scripted delta.py"
    exits = {"action": 0, "candidate": 1, "reason": reason_exit}
    tool.write_text(TOOL + f"raise SystemExit({exits}[mode])\n", encoding="utf-8")
    return subprocess.run(
        [sys.executable, "-B", "-S", DEMO, "--decision-delta", tool.name],
        cwd=tmp_path, capture_output=True, text=True, timeout=15,
    )


def test_completed_demo_can_include_blocked_gates(tmp_path: Path) -> None:
    result = invoke(tmp_path, reason_exit=1)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[1:7] == [
        "action: PASS | matched 8 | changed 0",
        "candidate: BLOCK | matched 8 | changed 1",
        "  case-01: h2 -> h3",
        "reason: BLOCK | matched 8 | changed 2",
        "  case-05: context_abstains -> invalid_choice",
        "  case-08: invalid_choice -> context_abstains",
    ]


def test_last_tool_error_or_contradictory_exit_withholds_all_results(tmp_path: Path) -> None:
    for code in (2, 0):
        result = invoke(tmp_path, reason_exit=code)
        assert (result.returncode, result.stdout) == (2, "")
        assert result.stderr and "Traceback" not in result.stderr
