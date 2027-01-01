"""Review actual context decisions separately from the top-1 fallback used for WER."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from examples.paired import context_trial_demo as demo

INPUTS = ("--moonshine", demo.HERE / "moonshine.jsonl", "--references", demo.HERE / "references.jsonl")


@pytest.fixture
def trial(tmp_path: Path) -> Path:
    demo.fixtures(tmp_path)
    demo.write_replies(tmp_path / "requests.jsonl", tmp_path / "replies.jsonl")
    packet = json.loads(demo.run("choice_review", *INPUTS, "--allow-raw-text"))
    for case in packet["cases"]:
        if case["id"] == "box-02":
            case.update(verdict="must_hold", acceptable=[])
        else:
            case.update(verdict="accept", acceptable=["Wind." if case["id"] == "wind-03" else "Morning bell."])
    for side in ("left", "right"):
        packet["reviewer"] = f"PRIVATE-{side}"
        (tmp_path / f"{side}.json").write_bytes(json.dumps(packet).encode())
    return tmp_path


def cli(*args: str | Path, status: int = 0) -> bytes:
    result = subprocess.run(
        [sys.executable, "-B", "-S", *args], cwd=demo.HERE.parents[1], capture_output=True, timeout=30,
    )
    assert result.returncode == status, result.stderr
    assert bool(result.stderr) == (status == 2)
    if status == 2:
        assert not result.stdout
    for marker in (b"PRIVATE", b"wind-03", b"Quiet.", b"Morning bell.", b"weather station", b"Traceback"):
        assert marker not in result.stdout + result.stderr
    return result.stdout


def command(root: Path, *, manifests: bool = False) -> tuple[str | Path, ...]:
    source = ("--neutral", root / "neutral.json", "--prior", root / "prior.json") if manifests else (
        "--replies", root / "replies.jsonl", "--receipt", root / "receipt.json",
    )
    return ("-m", "jev_mcp.context_trial", *INPUTS, "--plan", root / "plan.jsonl", *source)


def test_review_demo_matches_both_recording_formats(trial: Path) -> None:
    expected = {
        "schema": "jev-context-review/v1",
        "trial": json.loads(cli(*command(trial))),
        "transitions": [
            {"neutral": "missed_pick", "prior": "accepted_pick", "cases": 1},
            {"neutral": "missed_pick", "prior": "wrong_pick", "cases": 1},
            {"neutral": "required_hold", "prior": "required_hold", "cases": 1},
        ],
    }
    assert json.loads(cli(demo.__file__, "--review")) == expected
    for manifests in (True, False):
        args = command(trial, manifests=manifests)
        assert json.loads(cli(*args, "--left", trial / "left.json", "--right", trial / "right.json")) == expected


def test_disagreement_and_failed_application_are_not_holds(trial: Path) -> None:
    right = trial / "right.json"
    packet = json.loads(right.read_bytes())
    for case in packet["cases"]:
        case.update(verdict="must_hold", acceptable=[])
    right.write_bytes(json.dumps(packet).encode())
    (trial / "prior-box-02-reply.json").write_bytes(b'{"ok":false,"error":"PRIVATE failure"}')
    report = json.loads(cli(*command(trial, manifests=True), "--left", trial / "left.json", "--right", right))
    assert report["trial"]["prior"]["coverage"]["completed_application_failure"] == 1
    assert report["transitions"] == [
        {"neutral": "required_hold", "prior": "unavailable", "cases": 1},
        {"neutral": "unresolved", "prior": "unresolved", "cases": 2},
    ]


def test_invalid_reviews_never_emit_partial_scores(trial: Path) -> None:
    args = command(trial)
    left, right = trial / "left.json", trial / "right.json"
    for side in ("--left", "--right"):
        cli(*args, side, left, status=2)
    cli(*args, "--left", left, "--right", right, "--html", status=2)
    cli(demo.__file__, "--review", "--html", status=2)
    original = json.loads(right.read_bytes())
    for change in ({"reviewer": "PRIVATE-left"}, {"basis": "0" * 64}):
        right.write_bytes(json.dumps({**original, **change}).encode())
        cli(*args, "--left", left, "--right", right, status=2)
