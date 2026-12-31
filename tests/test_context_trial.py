"""Exercise the planned two-arm comparison through the offline CLI."""

from __future__ import annotations

import json
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples" / "paired"
DEMO = DATA / "context_trial_demo.py"


@pytest.fixture
def trial(tmp_path: Path) -> Path:
    runpy.run_path(str(DEMO))["fixtures"](tmp_path)
    return tmp_path


def cli(directory: Path, *, status: int = 0, beams: Path = DATA / "moonshine.jsonl") -> bytes:
    result = subprocess.run(
        [sys.executable, "-B", "-S", "-m", "jev_mcp.context_trial", "--moonshine", beams,
         "--plan", directory / "plan.jsonl", "--references", DATA / "references.jsonl",
         "--neutral", directory / "neutral.json", "--prior", directory / "prior.json"],
        cwd=ROOT, capture_output=True, timeout=10,
    )
    assert result.returncode == status, result.stderr
    assert bool(result.stderr) == (status == 2)
    if status == 2:
        assert not result.stdout
    for marker in (b"PRIVATE", b"wind-03", b"bell-01", b"Quiet.", b"weather station", b"Traceback"):
        assert marker not in result.stdout + result.stderr
    return result.stdout


def test_equal_wer_hides_one_helpful_and_one_harmful_override(trial: Path) -> None:
    demo = subprocess.run([sys.executable, "-B", "-S", DEMO], cwd=ROOT, capture_output=True, timeout=30)
    assert (demo.returncode, demo.stderr, demo.stdout) == (0, b"", cli(trial))
    wer = {"edits": 2, "reference_words": 6, "wer": 2 / 6}
    coverage = {"selected": 0, "explicit_abstain": 3, "acoustic_guard": 0, "context_weak": 0,
                "completed_application_failure": 0, "legacy_no_usable_reply": 0}
    assert json.loads(demo.stdout) == {
        "schema": "jev-context-trial/v1", "cases": 3, "top1": wer,
        "neutral": {"coverage": coverage, "overrides_helped": 0, "overrides_hurt": 0,
                    "overrides_tied": 0, "with_top1_fallback": wer},
        "prior": {"coverage": dict(coverage, selected=2, explicit_abstain=1), "overrides_helped": 1,
                  "overrides_hurt": 1, "overrides_tied": 0, "with_top1_fallback": wer},
        "paired": {"prior_better": 1, "neutral_better": 1, "tied": 1},
    }


def test_completed_failure_is_not_abstention_or_dropout(trial: Path) -> None:
    reply = trial / "prior-wind-03-reply.json"
    reply.write_bytes(b'{"ok":false,"error":"PRIVATE failure"}')
    report = json.loads(cli(trial))
    prior = report["prior"]
    assert prior["coverage"]["completed_application_failure"] == prior["coverage"]["explicit_abstain"] == 1
    assert prior["with_top1_fallback"] == {"edits": 3, "reference_words": 6, "wer": 0.5}
    assert report["paired"] == {"prior_better": 0, "neutral_better": 1, "tied": 2}
    reply.write_bytes(b'{"ok":false}')
    cli(trial, status=2)


def test_decoder_and_plan_bind_both_arms(trial: Path) -> None:
    changed = trial / "PRIVATE.jsonl"
    changed.write_bytes((DATA / "moonshine.jsonl").read_bytes().replace(b"Quiet.", b"PRIVATE."))
    cli(trial, beams=changed, status=2)
    plan = trial / "plan.jsonl"
    original = plan.read_bytes()
    rows = [json.loads(line) for line in original.splitlines()]
    rows[0]["prior_context"] = "PRIVATE context"
    plan.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    cli(trial, status=2)
    plan.write_bytes(original)
    # Scores are absent from prepared requests. Even identical drift across arms must fail.
    for arm in ("prior", "neutral"):
        path = trial / f"{arm}-wind-03-obs.json"
        obs = json.loads(path.read_bytes())
        obs["candidates"][0]["acoustic_score"] -= 1
        path.write_text(json.dumps(obs), encoding="utf-8")
        cli(trial, status=2)


def test_reordering_is_valid_but_swapped_ids_or_missing_cases_are_not(trial: Path) -> None:
    path = trial / "prior.json"
    manifest = json.loads(path.read_bytes())
    cases = manifest["cases"]
    original = cli(trial)
    cases.reverse()
    path.write_text(json.dumps(manifest), encoding="utf-8")
    assert cli(trial) == original
    a, b = cases[:2]
    a["utterance_id"], b["utterance_id"] = b["utterance_id"], a["utterance_id"]
    path.write_text(json.dumps(manifest), encoding="utf-8")
    cli(trial, status=2)
    manifest["cases"] = cases[2:]
    path.write_text(json.dumps(manifest), encoding="utf-8")
    cli(trial, status=2)
