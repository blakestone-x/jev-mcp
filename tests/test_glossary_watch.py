"""Check optional phrase presence against actual public saved-rank fixtures."""

from __future__ import annotations

import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "glossary"
WATCH = EXAMPLE / "counterfactual-watched.json"


def run(watch: Path | None = None) -> subprocess.CompletedProcess[bytes]:
    args: list[str | Path] = [
        sys.executable, "-B", "-S", "-m", "jev_mcp.glossary_compare",
        "--nemo", EXAMPLE / "counterfactual-nemo.jsonl",
        "--references", EXAMPLE / "counterfactual-references.jsonl",
        "--matched-glossary", EXAMPLE / "counterfactual-matched.json",
        "--mismatched-glossary", EXAMPLE / "counterfactual-mismatched.json",
    ]
    if watch is not None:
        args.extend(("--watched-phrases", watch))
    return subprocess.run(args, cwd=ROOT, capture_output=True, timeout=10)


def test_case_05_is_a_wer_tie_not_a_phrase_tie() -> None:
    result = run(WATCH)
    assert result.returncode == 0 and not result.stderr
    assert run(WATCH).stdout == result.stdout
    assert not any(text in result.stdout for text in (b"amber valve", b"cedar flag", b"marble flag", b"silver flag"))
    report = json.loads(result.stdout)
    assert report["schema"] == "jev-glossary-watch/v1"
    assert report["comparison"] == json.loads(run().stdout)
    assert report["watched_phrases_sha256"] == sha256(WATCH.read_bytes()).hexdigest()
    assert report["watched_phrase_count"] == 4
    assert report["totals"] == {
        "reference_present_cells": 5, "reference_absent_cells": 27, "arms": {
            "acoustic_top1": {"reference_matches": 1, "spurious_matches": 0},
            "matched": {"reference_matches": 2, "spurious_matches": 2},
            "mismatched": {"reference_matches": 2, "spurious_matches": 3},
        },
    }
    old = next(row for row in report["comparison"]["outcomes"] if row["utterance_id"] == "case-05")
    new = next(row for row in report["outcomes"] if row["utterance_id"] == "case-05")
    assert [old["acoustic_top1_edits"], old["matched"]["glossary_edits"], old["mismatched"]["glossary_edits"]] == [1]*3
    assert new["reference_present_cells"] == 0 and new["reference_absent_cells"] == 4
    assert [new["arms"][name]["spurious_matches"] for name in ("acoustic_top1", "matched", "mismatched")] == [0, 1, 1]


@pytest.mark.parametrize(("payload", "error"), [
    (b'{"schema":"jev-exact-glossary/v1","phrases":[]}', b"1 to 64"),
    (b'{"schema":"jev-exact-glossary/v1","phrases":["   "]}', b"whole words"),
    (b'{"schema":"jev-exact-glossary/v1","phrases":["PRIVATe","private"]}', b"duplicate after normalization"),
    (b'{"schema":"jev-exact-glossary/v1","phrases":["cafe\\u0301","caf\\u00e9"]}', b"duplicate after normalization"),
    (b'{"schema":"jev-exact-glossary/v1","phrases":["secret"],"phrases":["private"]}', b"duplicate-field"),
])
def test_reject_bad_watches_without_partial_report(tmp_path: Path, payload: bytes, error: bytes) -> None:
    watched = tmp_path / "private.json"
    watched.write_bytes(payload)
    result = run(watched)
    assert result.returncode == 2 and not result.stdout
    assert error in result.stderr and b"private" not in result.stderr.lower()


def test_zero_present_cells_are_not_given_a_fabricated_rate(tmp_path: Path) -> None:
    watched = tmp_path / "never-present.json"
    watched.write_bytes(b'{"schema":"jev-exact-glossary/v1","phrases":["marble flag"]}')
    result = run(watched)
    assert result.returncode == 0
    tally = json.loads(result.stdout)["totals"]
    assert tally["reference_present_cells"] == 0 and tally["reference_absent_cells"] == 8
    assert tally["arms"]["mismatched"] == {"reference_matches": 0, "spurious_matches": 3}
