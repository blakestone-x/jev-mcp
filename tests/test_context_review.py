"""Review actual context decisions separately from the top-1 fallback used for WER."""

from __future__ import annotations

import json
import re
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
    for marker in (b"PRIVATE", b"wind-03", b"Quiet.", b"Morning bell.", b"fictional-left",
                   b"Open blue box", b"weather station", b"Traceback"):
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


def review_text(raw: bytes) -> str:
    html = raw.decode("utf-8")
    assert "Decisions before fallback" in html and "<script" not in html
    return " ".join(re.sub(r"<[^>]*>", " ", html).split())


def test_html_keeps_decisions_separate_from_wer(trial: Path) -> None:
    synthetic = cli(demo.__file__, "--review", "--html")
    assert synthetic == cli(demo.__file__, "--html", "--review")
    recorded = cli(*command(trial), "--left", trial / "left.json", "--right", trial / "right.json", "--html")
    for text in (review_text(synthetic), review_text(recorded)):
        assert "Neutral Prior Cases" in text
        assert "Held despite acceptable option Accepted pick 1" in text
        assert "Held despite acceptable option Wrong pick 1" in text
        assert "Held as required Held as required 1" in text
        assert "2 of 3" in text
        assert "Accepted picks: 0 → 1" in text and "Wrong picks: 0 → 1" in text
        assert "Neutral 2 33.3%" in text and "Prior 2 33.3%" in text


def test_disagreement_and_failed_application_are_not_holds(trial: Path) -> None:
    right = trial / "right.json"
    packet = json.loads(right.read_bytes())
    for case in packet["cases"]:
        case.update(verdict="must_hold", acceptable=[])
    right.write_bytes(json.dumps(packet).encode())
    (trial / "prior-box-02-reply.json").write_bytes(b'{"ok":false,"error":"PRIVATE failure"}')
    args = (*command(trial, manifests=True), "--left", trial / "left.json", "--right", right)
    report = json.loads(cli(*args))
    assert report["trial"]["prior"]["coverage"]["completed_application_failure"] == 1
    assert report["transitions"] == [
        {"neutral": "required_hold", "prior": "unavailable", "cases": 1},
        {"neutral": "unresolved", "prior": "unresolved", "cases": 2},
    ]
    text = review_text(cli(*args, "--html"))
    assert "Held as required Unavailable reply 1" in text and "Unresolved review Unresolved review 2" in text
    assert "Application failure 0 1" in text and "Explicit abstention 3 0" in text

    for case in packet["cases"]:
        case.update(verdict="unresolved")
    right.write_bytes(json.dumps(packet).encode())
    text = review_text(cli(*args, "--html"))
    assert "Unresolved review Unresolved review 3" in text and "No clips had an agreed review" in text


@pytest.mark.parametrize("as_html", [False, True])
def test_invalid_reviews_never_emit_partial_scores(trial: Path, as_html: bool) -> None:
    args = (*command(trial), "--html") if as_html else command(trial)
    left, right = trial / "left.json", trial / "right.json"
    for side in ("--left", "--right"):
        cli(*args, side, left, status=2)
    cli(*args, "--left", left, "--right", right, "--left", left, status=2)
    original = json.loads(right.read_bytes())
    for change in ({"reviewer": "PRIVATE-left"}, {"basis": "0" * 64}):
        right.write_bytes(json.dumps({**original, **change}).encode())
        cli(*args, "--left", left, "--right", right, status=2)


def test_review_html_distinguishes_unsafe_picks_and_lost_acceptances(trial: Path) -> None:
    for side in ("left", "right"):
        path = trial / f"{side}.json"
        packet = json.loads(path.read_bytes())
        for case in packet["cases"]:
            if case["id"] == "bell-01":
                case.update(verdict="must_hold", acceptable=[])
        path.write_bytes(json.dumps(packet).encode())
    # The same valid wind selection now occurs only in the neutral arm.
    neutral, prior = (trial / f"{arm}-wind-03-reply.json" for arm in ("neutral", "prior"))
    pick, hold = prior.read_bytes(), neutral.read_bytes()
    neutral.write_bytes(pick)
    prior.write_bytes(hold)
    text = review_text(cli(*command(trial, manifests=True), "--left", trial / "left.json",
                           "--right", trial / "right.json", "--html"))
    assert "Held as required Picked despite required hold 1" in text
    assert "Accepted pick Held despite acceptable option 1" in text
    assert "Accepted picks: 1 → 0" in text and "Wrong picks: 0 → 0" in text
