"""Exercise the fictional context permutation control offline."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from examples.paired import context_trial_demo as demo


def cli(*extra: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, "-B", "-S", demo.__file__, "--permute", *extra], capture_output=True, timeout=60,
    )


def test_all_six_prior_assignments_in_order() -> None:
    result = cli()
    assert (result.returncode, result.stderr) == (0, b"")
    # Box costs one edit either way. The package cue leaves wind wrong or bell right;
    # weather and ringing both select rank two. Cue order: wind, bell, box.
    assert json.loads(result.stdout) == {
        "neutral_edits": 2,
        "reference_words": 6,
        "assignments": [
            {"matched_priors": 3, "edits": 2},
            {"matched_priors": 1, "edits": 1},
            {"matched_priors": 1, "edits": 2},
            {"matched_priors": 0, "edits": 1},
            {"matched_priors": 0, "edits": 3},
            {"matched_priors": 1, "edits": 3},
        ],
        "vs_neutral": {"better": 2, "same": 2, "worse": 2},
    }


def test_permute_and_resume_are_exclusive() -> None:
    result = cli("--resume")
    assert (result.returncode, result.stdout) == (2, b"")


def test_all_captures_finish_before_first_score(tmp_path: Path) -> None:
    with patch.object(demo, "score", side_effect=RuntimeError("first score")), pytest.raises(
        RuntimeError, match="first score"
    ):
        demo.permute(tmp_path)
    trials = list(tmp_path.glob("*/receipt.json"))
    assert len({json.loads(path.read_bytes())["plan_sha256"] for path in trials}) == 6
    for path in trials:
        assert len((path.parent / "replies.jsonl").read_bytes().splitlines()) == 6


def test_neutral_failures_cannot_pass_as_abstentions(tmp_path: Path) -> None:
    scripted = demo.scripted_ask

    def fail_neutral(request: dict[str, object]) -> bytes:
        if request["state"] == {"recent_context": "No prior context."}:
            return b'{"ok":false,"error":"scripted failure"}'
        return scripted(request)

    with patch.object(demo, "scripted_ask", fail_neutral), pytest.raises(ValueError):
        demo.permute(tmp_path)
