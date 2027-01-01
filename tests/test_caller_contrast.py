"""Run the five fictional caller scenarios through the offline CLI."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "examples/field-support"
CASE, CORRECTED, STICKY = HERE / "turns.json", HERE / "corrected.json", HERE / "sticky.json"


def cli(*args: str | Path, status: int = 0) -> bytes:
    proc = subprocess.run([sys.executable, "-B", "-S", "-m", "jev_mcp.caller_contrast", CASE, *args],
                          cwd=ROOT, capture_output=True, timeout=15)
    assert proc.returncode == status, proc.stderr
    if status == 2:
        assert not proc.stdout and proc.stderr
    else:
        assert not proc.stderr
    private = proc.stderr + (b"" if "--request" in args else proc.stdout)
    for marker in (b"lunch room", b"eat outside", b"PRIVATE", b"Traceback"):
        assert marker not in private
    return proc.stdout


def test_one_blind_request_requires_consent() -> None:
    cli("--request", "yes", status=2)
    cli("--captures", CORRECTED, "--allow-raw-text", status=2)
    cli("--request", "yes", "--request", "no", "--allow-raw-text", status=2)
    case = json.loads(CASE.read_bytes())
    captures = json.loads(CORRECTED.read_bytes())
    questions = captures["prompt_only"]["arguments"]["questions"]
    assert set(questions) == {"decision"}
    for scenario, keys in (("prompt_only", ("agent",)), ("yes_to_no", ("agent", "yes", "to_no"))):
        request = json.loads(cli("--request", scenario, "--allow-raw-text"))
        turns = [{"turn": n, "speaker": "agent" if n == 1 else "caller", "text": case[key]}
                 for n, key in enumerate(keys, 1)]
        assert request == captures[scenario]["arguments"] == {
            "state": {"transcript": json.dumps(turns, separators=(",", ":"))}, "questions": questions,
        }


def test_sticky_answers_fail_only_the_two_corrections() -> None:
    for path, status, outcome in ((CORRECTED, 0, "correct"), (STICKY, 1, "stale")):
        assert json.loads(cli("--captures", path, status=status)) == {
            "schema": "jev-caller-report/v1", "passed": status == 0,
            "rows": [
                {"scenario": "prompt_only", "caller_turn": None, "outcome": "withheld"},
                {"scenario": "yes", "caller_turn": 2, "outcome": "correct"},
                {"scenario": "no", "caller_turn": 2, "outcome": "correct"},
                {"scenario": "yes_to_no", "caller_turn": 3, "outcome": outcome},
                {"scenario": "no_to_yes", "caller_turn": 3, "outcome": outcome},
            ],
        }


def test_blanket_abstention_and_agent_only_fill_fail(tmp_path: Path) -> None:
    path = tmp_path / "captures.json"
    captures = json.loads(CORRECTED.read_bytes())
    for picks, expected in ((["abstain"] * 5, ["withheld"] + ["missed"] * 4),
                            (["yes", "yes", "no", "no", "yes"], ["agent_only_fill"] + ["correct"] * 4),
                            (["abstain", "no", "no", "no", "yes"], ["withheld", "wrong"] + ["correct"] * 3)):
        for name, pick in zip(("prompt_only", "yes", "no", "yes_to_no", "no_to_yes"), picks, strict=True):
            captures[name]["reply"]["answers"]["decision"]["choice"] = pick
        path.write_bytes(json.dumps(captures).encode())
        report = json.loads(cli("--captures", path, status=1))
        assert [row["outcome"] for row in report["rows"]] == expected


def test_mismatched_or_incomplete_captures_are_not_scored(tmp_path: Path) -> None:
    path = tmp_path / "PRIVATE.json"
    captures = json.loads(CORRECTED.read_bytes())
    swapped = dict(captures, yes=captures["no_to_yes"], no_to_yes=captures["yes"])
    for data in (swapped, {k: v for k, v in captures.items() if k != "no"}):
        path.write_bytes(json.dumps(data).encode())
        cli("--captures", path, status=2)
    captures["yes_to_no"]["reply"] = {"ok": False, "error": "PRIVATE"}
    path.write_bytes(json.dumps(captures).encode())
    cli("--captures", path, status=2)
