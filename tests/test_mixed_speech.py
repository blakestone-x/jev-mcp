"""Exercise the mixed speech and nonspeech comparison through its offline CLI."""

from __future__ import annotations

import json
import runpy
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples" / "nonspeech" / "mixed"
BASE, CAND = DATA / "baseline.jsonl", DATA / "candidate.jsonl"
IDS, REFS = DATA / "reviewed.json", DATA / "references.jsonl"


def cli(
    *args: str | Path,
    ids: Path = IDS, refs: Path = REFS, baseline: Path = BASE, candidate: Path = CAND, status: int = 0,
) -> bytes:
    run = subprocess.run(
        [sys.executable, "-B", "-S", "-m", "jev_mcp.mixed_speech", "--reviewed-nonspeech", ids,
         "--references", refs, "--baseline", baseline, "--candidate", candidate, *args],
        cwd=ROOT, capture_output=True, timeout=10,
    )
    assert run.returncode == status, run.stderr
    assert bool(run.stderr) == (status == 2)
    if status == 2:
        assert not run.stdout
    for marker in (b"PRIVATE", b"clip-", b"doors closing", b"mind the gap", b"all clear", b"Traceback"):
        assert marker not in run.stdout + run.stderr
    return run.stdout


def test_muting_removes_false_text_but_deletes_all_speech() -> None:
    assert json.loads(cli()) == {
        "schema": "jev-mixed-speech/v1",
        "nonspeech": {
            "clips": 2, "quiet_to_text": 0, "text_to_quiet": 1,
            "baseline": {"text_clips": 1, "inserted_words": 2},
            "candidate": {"text_clips": 0, "inserted_words": 0},
        },
        "speech": {
            "clips": 2, "text_to_blank": 2, "blank_to_text": 0,
            "baseline": {"blank_clips": 0, "edits": 0, "reference_words": 5, "wer": 0},
            "candidate": {"blank_clips": 2, "edits": 5, "reference_words": 5, "wer": 1},
        },
    }


def test_wer_weights_reference_words_not_clips(tmp_path: Path) -> None:
    path = tmp_path / "PRIVATE.jsonl"
    rows = BASE.read_bytes().splitlines()
    path.write_bytes(b"\n".join(reversed(rows)))
    assert cli(baseline=path) == cli()
    # Lose just the two-word reference, preserving the three-word one.
    path.write_bytes(path.read_bytes().replace(b"doors closing", b"   "))
    speech = json.loads(cli(baseline=CAND, candidate=path))["speech"]
    assert speech["candidate"] == {"blank_clips": 1, "edits": 2, "reference_words": 5, "wer": 0.4}
    assert (speech["blank_to_text"], speech["text_to_blank"]) == (1, 0)


def test_disjoint_reviews_and_exact_coverage_required(tmp_path: Path) -> None:
    path = tmp_path / "PRIVATE.jsonl"
    path.write_bytes(b'["clip-01","clip-02","clip-03"]')
    cli(ids=path, status=2)
    refs = REFS.read_bytes().splitlines()
    for payload in (b"", b"\n".join([*refs, refs[0]]), REFS.read_bytes().replace(b"mind the gap", b" ")):
        path.write_bytes(payload)
        cli(refs=path, status=2)
    rows = BASE.read_bytes().splitlines()
    for records in (rows[:-1], rows[1:], [*rows, rows[0]]):
        path.write_bytes(b"\n".join(records))
        cli(baseline=path, candidate=path, status=2)
    path.write_bytes(BASE.read_bytes().replace(b"{", b'{"status":"PRIVATE",', 1))
    cli(candidate=path, status=2)
    cli("--references", REFS, status=2)


def test_optional_wav_check_covers_both_groups(tmp_path: Path) -> None:
    # Reuse the four silent WAVs and bound exports solely to exercise byte verification.
    runpy.run_path(str(DATA.parent / "audio_demo.py"))["fixtures"](tmp_path)
    args = ("--reviewed-audio", tmp_path)
    base, cand = tmp_path / BASE.name, tmp_path / CAND.name
    assert json.loads(cli(*args, baseline=base, candidate=cand))["verified_wav_files"] == 4
    for name in ("clip-01.wav", "clip-04.wav"):
        wav = tmp_path / name
        original = wav.read_bytes()
        wav.write_bytes(original[:-1] + b"\x01")
        cli(*args, baseline=base, candidate=cand, status=2)
        wav.write_bytes(original)
