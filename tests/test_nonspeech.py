"""Compare reviewed nonspeech exports through the standalone, offline CLI."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "nonspeech"
IDS, BASE, CAND = DEMO / "reviewed.json", DEMO / "baseline.jsonl", DEMO / "candidate.jsonl"
PAIR = "--decision-delta-pair"


def cli(*args: str | Path, ids: Path = IDS, baseline: Path = BASE, candidate: Path = CAND, status: int = 0) -> bytes:
    result = subprocess.run(
        [sys.executable, "-B", "-S", "-m", "jev_mcp.nonspeech", "--reviewed-nonspeech", ids,
         "--baseline", baseline, "--candidate", candidate, *args],
        cwd=ROOT, capture_output=True, timeout=10,
    )
    assert result.returncode == status, result.stderr
    if status == 2:
        assert result.stderr and not result.stdout
    else:
        assert not result.stderr
    for marker in (b"PRIVATE", b"stand by", b"all clear", b"studio tone", b"Traceback"):
        assert marker not in result.stdout + result.stderr
    assert b"clip-" not in result.stderr
    return result.stdout


def test_equal_totals_hide_opposite_transitions() -> None:
    assert json.loads(cli()) == {
        "schema": "jev-nonspeech/v1", "clips": 4,
        "baseline": {"text_clips": 2, "inserted_words": 4},
        "candidate": {"text_clips": 2, "inserted_words": 4},
        "quiet_to_text": 1, "text_to_quiet": 1,
    }
    assert [json.loads(line) for line in cli(PAIR).splitlines()] == [
        {"id": "clip-01", "baseline": "quiet", "candidate": "quiet"},
        {"id": "clip-02", "baseline": "quiet", "candidate": "text"},
        {"id": "clip-03", "baseline": "text", "candidate": "quiet"},
        {"id": "clip-04", "baseline": "text", "candidate": "text"},
    ]


def test_only_top_pick_counts_even_with_a_higher_scoring_alternate(tmp_path: Path) -> None:
    ids = tmp_path / "ids.json"
    ids.write_bytes(b'["clip-01"]')
    before, after = tmp_path / "before", tmp_path / "after"
    for path, text in ((before, "   "), (after, "  PRIVATE   ! ")):
        row = {"utterance_id": "clip-01", "pred_text": text, "beams": [[text, -2], ["studio tone", -1]]}
        path.write_text(json.dumps(row), encoding="utf-8")
    report = json.loads(cli(ids=ids, baseline=before, candidate=after))
    assert report["baseline"] == {"text_clips": 0, "inserted_words": 0}
    assert report["candidate"] == {"text_clips": 1, "inserted_words": 2}
    assert (report["quiet_to_text"], report["text_to_quiet"]) == (1, 0)


def test_reviewed_inventory_is_independent_unique_and_bounded(tmp_path: Path) -> None:
    path = tmp_path / "PRIVATE"
    rows = BASE.read_bytes().splitlines()
    path.write_bytes(b"\n".join(rows[:-1]))
    cli(PAIR, baseline=path, candidate=path, status=2)
    path.write_bytes(b"\n".join([*rows, rows[0]]))
    cli(candidate=path, status=2)
    ids = IDS.read_bytes()
    for payload in (b"[]", ids.replace(b'"clip-01"', b'"clip-01","clip-01"'), ids.ljust(16385)):
        path.write_bytes(payload)
        cli(ids=path, status=2)


def test_invalid_last_record_cannot_leak_partial_pairs(tmp_path: Path) -> None:
    path = tmp_path / "PRIVATE.jsonl"
    rows = CAND.read_bytes().splitlines()
    last = json.loads(rows[-1])
    for invalid in (
        json.dumps(dict(last, status="PRIVATE")).encode(),
        json.dumps(dict(last, pred_text="PRIVATE")).encode(),
        json.dumps(dict(last, utterance_id="other")).encode(),
        b'{"pred_text":"PRIVATE",' + rows[-1][1:],
    ):
        path.write_bytes(b"\n".join([*rows[:-1], invalid]))
        cli(PAIR, candidate=path, status=2)


def test_repeated_flags_are_not_silently_accepted() -> None:
    for args in (("--reviewed-nonspeech", IDS), ("--baseline", BASE), ("--candidate", CAND), (PAIR, PAIR)):
        cli(*args, status=2)
