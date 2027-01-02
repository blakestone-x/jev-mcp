"""Replay the fictional booking correction against both saved snapshots."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from jev_mcp._field_revision import evaluate_revision
from jev_mcp._field_support import build_request

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "examples/field-support"
BEFORE, AFTER = HERE / "fictional.json", HERE / "revision.json"
FIRST, SECOND = HERE / "careful.json", HERE / "retained.json"


def load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_bytes())


def cli(*args: str | Path, status: int = 0) -> bytes:
    proc = subprocess.run([sys.executable, "-B", "-S", "-m", "jev_mcp.field_revision", BEFORE, AFTER, *args],
                          cwd=ROOT, capture_output=True, timeout=15)
    assert proc.returncode == status, proc.stderr
    assert bool(proc.stderr) == (status == 2)
    if status == 2:
        assert not proc.stdout
    for marker in (b"PRIVATE", b"clockwork whale", b"fictional-script", b"Traceback"):
        assert marker not in proc.stdout + proc.stderr
    return proc.stdout


def test_correct_update_does_not_excuse_a_lost_booking() -> None:
    for path, status in ((SECOND, 0), (HERE / "dropped.json", 1)):
        report = json.loads(cli("--captures", FIRST, path, status=status))
        assert report["schema"] == "jev-field-revision/v1" and report["passed"] is (status == 0)
        assert report["totals"] == {
            "updated": 1, "stale": 0, "missed": 0, "wrong": 0, "kept": 1 - status, "lost": status,
            "recovered": 0, "unresolved": 0, "withheld": 2, "new_fill": 0, "cleared": 0, "persisting_fill": 0,
        }
        assert dict(field="audio_guide", before="correct", after="correct", effect="updated") in report["rows"]
        if status:
            assert dict(field="guided_tour", before="correct", after="missed", effect="lost") in report["rows"]
    cli("--captures", SECOND, FIRST, status=2)


def test_recordings_are_joined_by_request_not_position(tmp_path: Path) -> None:
    def recording(path: Path) -> tuple[str, Path, Path]:
        capture = load(path)
        args, result = tmp_path / path.stem, tmp_path / (path.stem + "-PRIVATE")
        args.write_bytes(json.dumps(capture["arguments"]).encode())
        rich = load(HERE / "recorded-result.json")
        rich["answers"] = capture["reply"]["answers"]
        for answer in rich["answers"].values():
            answer.update(confidence=1.0, probabilities={answer["choice"]: 1.0})
        result.write_bytes(json.dumps(rich).encode())
        return "--recorded", args, result

    first, second = recording(FIRST), recording(SECOND)
    assert cli(*second, *first) == cli(*first, *second) == cli("--captures", FIRST, SECOND)
    cli(*first, status=2)
    cli(*first, "--recorded", second[1], first[2], status=2)


def test_effects_and_initial_mistakes_still_fail_after_recovery() -> None:
    before, after, first, second = map(load, (BEFORE, AFTER, FIRST, SECOND))
    for case, capture in ((before, first), (after, second)):
        case["fields"]["audio_guide"]["options"]["some"] = "Only some guides."
        capture["arguments"] = build_request(case)
    old, new = first["reply"]["answers"], second["reply"]["answers"]
    old["guided_tour"]["choice"] = "no"
    old["school_group"]["choice"] = "yes"
    for pick, effect in (("yes", "updated"), ("no", "stale"), ("abstain", "missed"), ("some", "wrong")):
        new["audio_guide"]["choice"] = pick
        report: dict[str, Any] = evaluate_revision(before, after, first, second)
        assert report["passed"] is False
        assert {k for k, n in report["totals"].items() if n} == {effect, "recovered", "cleared", "withheld"}
    new["guided_tour"]["choice"] = "abstain"
    new["lunch_room"]["choice"] = new["school_group"]["choice"] = "yes"
    report = evaluate_revision(before, after, first, second)
    assert {row["effect"] for row in report["rows"]} == {"wrong", "unresolved", "new_fill", "persisting_fill"}


def test_invalid_revision_rejected_even_with_matching_captures() -> None:
    before = load(BEFORE)
    for key, change in (("audio_guide", {"expected": "no"}), ("guided_tour", {"expected": "no"}),
                        ("school_group", {"support": "unmentioned"}), ("guided_tour", {"question": "PRIVATE?"}),
                        ("audio_guide", {"options": {"yes": "Changed", "no": "No"}}),
                        ("   ", {}), ("Correction.", {})):
        after, second = load(AFTER), load(SECOND)
        if key in after["fields"]:
            after["fields"][key].update(change)
        else:
            after["transcript"] = before["transcript"] + key
        second["arguments"] = build_request(after)
        with pytest.raises(ValueError):
            evaluate_revision(before, after, load(FIRST), second)

    after, first, second = load(AFTER), load(FIRST), load(SECOND)
    for case, capture in ((before, first), (after, second)):
        case["fields"] = {"audio_guide": case["fields"]["audio_guide"]}
        capture["arguments"] = build_request(case)
        capture["reply"]["answers"] = {"audio_guide": capture["reply"]["answers"]["audio_guide"]}
    with pytest.raises(ValueError):
        evaluate_revision(before, after, first, second)
