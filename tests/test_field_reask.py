"""Compare asking disputed questions with asking every question on saved choices."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples/field-support/consensus"
REVIEW = DATA / "review.json"
FOLLOW = ("--followup", DATA / "followup.json")
PARTIAL = ("--partial", DATA / "partial.json")
SAVED = ("--recorded", DATA / "second-args.json", DATA / "second-result.json",
         "--recorded", DATA / "first-args.json", DATA / "first-result.json")


def cli(*args: str | Path, review: Path = REVIEW, decoder: str = "nemo", status: int = 0) -> bytes:
    cmd = [sys.executable, "-B", "-S", "-m", "jev_mcp.field_consensus", review,
           f"--{decoder}", DATA / f"{decoder}.jsonl", *args]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=15)
    assert proc.returncode == status, proc.stderr
    assert bool(proc.stderr) == (status == 2)
    if status == 2:
        assert not proc.stdout
    for marker in (b"PRIVATE", b"Traceback", b"museum-01", b"Audio guides", b"guided_tour", b"probabilities"):
        assert marker not in proc.stdout + proc.stderr
    return proc.stdout


def test_plan_uses_disagreement_not_review_labels(tmp_path: Path) -> None:
    plan = cli(*SAVED, "--plan")
    assert json.loads(plan) == {"schema": "jev-field-plan/v1", "fields": ["audio_guide", "lunch_room"]}
    changed = json.loads(REVIEW.read_bytes())
    fields = changed["case"]["fields"]
    fields["audio_guide"]["expected"] = "yes"
    fields["guided_tour"]["expected"] = "no"
    fields["lunch_room"].update(support="unmentioned", expected=None)
    path = tmp_path / "PRIVATE"
    path.write_bytes(json.dumps(changed).encode())
    assert cli(*SAVED, "--plan", review=path) == plan
    cli(*SAVED, *FOLLOW, review=path, status=2)
    cli(*SAVED, *PARTIAL, review=path, status=2)


def test_abstention_replaces_correct_answer_and_unasked_answer_is_retained() -> None:
    report = cli(*SAVED, *FOLLOW)
    assert cli(*SAVED, *FOLLOW, decoder="moonshine") == report
    assert json.loads(report) == {
        "schema": "jev-field-reask/v1", "fields": 3,
        "top1": dict(questions=0, correct=2, wrong=1, missed=0, recovered=0, lost=0),
        "disputed_only": dict(questions=2, correct=2, wrong=0, missed=1, recovered=1, lost=1),
        "ask_all": dict(questions=3, correct=1, wrong=1, missed=1, recovered=1, lost=2),
    }


def test_invalid_modes_or_incomplete_followup_never_emit_results(tmp_path: Path) -> None:
    for flags in (("--plan", "--plan"), ("--plan", *FOLLOW), (*FOLLOW, *FOLLOW),
                  ("--plan", *PARTIAL), (*PARTIAL, *FOLLOW), (*PARTIAL, *PARTIAL)):
        cli(*SAVED, *flags, status=2)
    for mode in (("--plan",), FOLLOW, PARTIAL):
        cli("--request", "h1", "--allow-raw-text", *mode, status=2)
    path = tmp_path / "PRIVATE"
    valid = json.loads(FOLLOW[1].read_bytes())
    answers = valid["answers"]
    for patch in (dict(schema="PRIVATE"), dict(utterance_id="PRIVATE"), dict(extra=True),
                  dict(answers=dict(answers, guided_tour="PRIVATE")), dict(answers=dict(answers, extra="yes")),
                  dict(answers={key: value for key, value in answers.items() if key != "guided_tour"})):
        path.write_bytes(json.dumps(dict(valid, **patch)).encode())
        cli(*SAVED, "--followup", path, status=2)


def test_shared_unknowns_cancel_in_paired_difference() -> None:
    assert json.loads(cli(*SAVED, *PARTIAL)) == {
        "schema": "jev-field-bounds/v1", "fields": 3,
        "top1": dict(questions=0, unknown=0, correct_min=2, correct_max=2),
        "disputed_only": dict(questions=2, unknown=2, correct_min=1, correct_max=3),
        "ask_all": dict(questions=3, unknown=2, correct_min=0, correct_max=2),
        "disputed_minus_all": {"min": 1, "max": 1},
    }


def test_only_asked_nulls_add_uncertainty_not_abstentions(tmp_path: Path) -> None:
    path = tmp_path / "PRIVATE"
    data = json.loads(PARTIAL[1].read_bytes())
    data["answers"].update(guided_tour=None, audio_guide="no", lunch_room="abstain")
    path.write_bytes(json.dumps(data).encode())
    report = json.loads(cli(*SAVED, "--partial", path, decoder="moonshine"))
    assert report["disputed_only"] == dict(questions=2, unknown=0, correct_min=2, correct_max=2)
    assert report["ask_all"] == dict(questions=3, unknown=1, correct_min=1, correct_max=2)
    assert report["disputed_minus_all"] == {"min": 0, "max": 1}

    review = json.loads(REVIEW.read_bytes())
    review["case"]["fields"]["guided_tour"]["expected"] = "no"
    changed = tmp_path / "changed"
    changed.write_bytes(json.dumps(review).encode())
    assert json.loads(cli(*SAVED, "--partial", path, review=changed))["disputed_minus_all"] == {"min": -1, "max": 0}


def test_partial_requires_exact_schema_and_field_coverage(tmp_path: Path) -> None:
    path = tmp_path / "PRIVATE"
    data = json.loads(PARTIAL[1].read_bytes())
    for patch in (dict(utterance_id="PRIVATE"), dict(answers={"guided_tour": "no"}),
                  dict(answers=dict(data["answers"], lunch_room="PRIVATE"))):
        path.write_bytes(json.dumps(dict(data, **patch)).encode())
        cli(*SAVED, "--partial", path, status=2)
    cli(*SAVED, "--partial", FOLLOW[1], status=2)
    path.write_bytes(json.dumps(dict(data, schema="jev-field-followup/v1")).encode())
    cli(*SAVED, "--followup", path, status=2)
