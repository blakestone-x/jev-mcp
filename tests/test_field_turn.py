"""Replay a fictional follow-up on the current transfer leg."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples/field-support/consensus"
TURN = DATA / "turn.json"
TIMED = DATA / "timed-turn.json"


def cli(path: Path, *extra: str | Path, status: int = 0) -> dict[str, Any]:
    cmd = [sys.executable, "-B", "-S", "-m", "jev_mcp.field_consensus", DATA / "review.json",
           "--nemo", DATA / "nemo.jsonl", "--recorded", DATA / "first-args.json", DATA / "first-result.json",
           "--recorded", DATA / "second-args.json", DATA / "second-result.json", "--turn", path, *extra]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=15)
    assert proc.returncode == status, proc.stderr
    for marker in (b"PRIVATE", b"Traceback", b"museum-01", b"Audio guides", b"audio_guide", b"amber", b"audio-now"):
        assert marker not in proc.stdout + proc.stderr
    if status:
        assert proc.stderr and not proc.stdout
        return {}
    assert not proc.stderr
    return json.loads(proc.stdout)


def test_only_current_final_after_cutoff_for_this_prompt_counts(tmp_path: Path) -> None:
    accepted = cli(TURN)
    assert accepted == {
        "schema": "jev-field-turn-report/v1", "status": "accepted", "eligible": 1, "ignored": 3,
        "bounds": {
            "schema": "jev-field-bounds/v1", "fields": 3,
            "top1": dict(questions=0, unknown=0, correct_min=2, correct_max=2),
            "disputed_only": dict(questions=2, unknown=1, correct_min=2, correct_max=3),
            "ask_all": dict(questions=3, unknown=2, correct_min=1, correct_max=3),
            "disputed_minus_all": {"min": 0, "max": 1},
        },
    }
    path = tmp_path / "PRIVATE"
    for patch in (dict(final=False), dict(seq=1)):  # Tentative or replayed pre-prompt final.
        data = json.loads(TURN.read_bytes())
        data["replies"][2]["prompt_id"] = data["prompt"]["id"]
        data["trace"]["events"][4].update(patch)
        path.write_bytes(json.dumps(data).encode())
        assert cli(path) == accepted


def test_missing_and_conflicting_replies_leave_the_same_unknowns(tmp_path: Path) -> None:
    data = json.loads(TURN.read_bytes())
    path = tmp_path / "PRIVATE"
    data["prompt"]["after_offset"] = 6
    path.write_bytes(json.dumps(data).encode())
    missing = cli(path)
    assert (missing["status"], missing["eligible"], missing["ignored"]) == ("missing", 0, 4)
    assert missing["bounds"]["disputed_only"] == dict(questions=2, unknown=2, correct_min=1, correct_max=3)
    data["prompt"]["after_offset"] = 2
    path.write_bytes(json.dumps(data).encode())
    assert cli(path) == dict(missing, status="conflict", eligible=2, ignored=2)


def test_invalid_scope_and_even_ignored_annotations_fail_privately(tmp_path: Path) -> None:
    for flags in (("--turn", TURN), ("--partial", DATA / "partial.json"), ("--plan",)):
        cli(TURN, *flags, status=2)
    path = tmp_path / "PRIVATE"
    for patch in (dict(call="other"), dict(leg="front"), dict(field="guided_tour"),
                  dict(after_offset=1), dict(after_offset=7)):
        data = json.loads(TURN.read_bytes())
        data["prompt"].update(patch)
        path.write_bytes(json.dumps(data).encode())
        cli(path, status=2)
    for patch in (dict(offset=2), dict(offset=4), dict(choice="PRIVATE"), dict(extra=True)):
        data = json.loads(TURN.read_bytes())
        data["replies"][0].update(patch)
        path.write_bytes(json.dumps(data).encode())
        cli(path, status=2)


def test_half_open_timing_applies_only_to_in_scope_replies(tmp_path: Path) -> None:
    missing = cli(TIMED)
    assert missing["schema"] == "jev-field-turn-report/v2"
    assert (missing["status"], missing["eligible"], missing["ignored"]) == ("missing", 0, 4)
    assert (missing["before_prompt"], missing["overlap"]) == (1, 0)
    assert missing["bounds"]["disputed_only"] == dict(questions=2, unknown=2, correct_min=1, correct_max=3)

    data = json.loads(TIMED.read_bytes())
    path = tmp_path / "PRIVATE"
    current, other = data["replies"][1:3]
    current["span_ms"] = [0, 1000]
    other["span_ms"] = [1499, 1600]
    path.write_bytes(json.dumps(data).encode())
    assert cli(path) == missing  # Wrong prompt takes precedence over overlap.
    other["prompt_id"] = data["prompt"]["id"]
    path.write_bytes(json.dumps(data).encode())
    assert cli(path) == dict(missing, overlap=1)

    current["span_ms"] = [1500, 86_400_000]
    path.write_bytes(json.dumps(data).encode())
    assert cli(path) == dict(cli(TURN), schema=missing["schema"], before_prompt=0, overlap=1)


def test_clock_is_strict_even_on_ignored_replies_and_cannot_be_downgraded(tmp_path: Path) -> None:
    path = tmp_path / "PRIVATE"

    def reject(data: object) -> None:
        path.write_bytes(json.dumps(data).encode())
        cli(path, status=2)

    timed = json.loads(TIMED.read_bytes())
    reject(dict(timed, clock="PRIVATE"))
    reject(dict(timed, prompt=dict(timed["prompt"], span_ms=[1000, 1000])))
    ignored = timed["replies"][-1]
    for span in ([False, 1], [0.0, 1], [-1, 1], [1, 0], [0, 86_400_001], [0, 1, 2]):
        ignored["span_ms"] = span
        reject(timed)
    del ignored["span_ms"]
    reject(timed)
    legacy = json.loads(TURN.read_bytes())
    legacy["replies"][1]["span_ms"] = [700, 950]
    reject(legacy)
