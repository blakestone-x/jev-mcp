"""Check reviewed speech coverage independently of transcript accuracy."""

from __future__ import annotations

import json
import subprocess
import sys
from itertools import product
from pathlib import Path

from jev_mcp._speech_windows import summarize_windows

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples/nonspeech/mixed"
WINDOWS = DATA / "windows.jsonl"


def cli(*args: str | Path, status: int = 0) -> bytes:
    result = subprocess.run(
        [sys.executable, "-B", "-S", "-m", "jev_mcp.mixed_speech", "--reviewed-nonspeech", DATA / "reviewed.json",
         "--references", DATA / "references.jsonl", "--baseline", DATA / "baseline.jsonl",
         "--candidate", DATA / "candidate.jsonl", *args], cwd=ROOT, capture_output=True, timeout=10,
    )
    assert result.returncode == status, result.stderr
    assert bool(result.stderr) == (status == 2)
    if status == 2:
        assert not result.stdout
    for marker in (b"PRIVATE", b"clip-", b"doors closing", b"mind the gap", b"Traceback"):
        assert marker not in result.stdout + result.stderr
    return result.stdout


def test_blank_transcripts_with_different_speech_coverage(tmp_path: Path) -> None:
    expected = json.loads(cli())
    expected["schema"] = "jev-mixed-speech-windows/v1"
    expected["speech_windows"] = {
        "reviewed_ms": 1400, "newly_missed_ms": 100, "restored_ms": 0,
        "baseline": {"missed_ms": 0, "full_clips": 2, "partial_clips": 0, "missed_clips": 0,
                     "blank_full_clips": 0, "blank_partial_clips": 0, "blank_missed_clips": 0},
        "candidate": {"missed_ms": 100, "full_clips": 1, "partial_clips": 1, "missed_clips": 0,
                      "blank_full_clips": 1, "blank_partial_clips": 1, "blank_missed_clips": 0},
    }
    assert json.loads(cli("--speech-windows", WINDOWS)) == expected
    path = tmp_path / "PRIVATE.jsonl"
    path.write_bytes(b"\n".join(reversed(WINDOWS.read_bytes().splitlines())))
    assert json.loads(cli("--speech-windows", path)) == expected


def test_exact_speech_join_and_strict_intervals(tmp_path: Path) -> None:
    path = tmp_path / "PRIVATE.jsonl"
    first, second = WINDOWS.read_bytes().splitlines()
    cli("--speech-windows", WINDOWS, "--speech-windows", WINDOWS, status=2)
    for raw in (first, first + b"\n" + first, first + b"\n" + second.replace(b"clip-04", b"clip-01"),
                first + b'\n{"duration_ms":1,' + second[1:]):
        path.write_bytes(raw)
        cli("--speech-windows", path, status=2)
    invalid: tuple[dict[str, object], ...] = (
        {"PRIVATE": 1}, {"duration_ms": 86_400_001}, {"duration_ms": 1000.0}, {"speech_ms": []},
        {"baseline_ms": [[False, 2]]}, {"candidate_ms": [[1, 1001]]}, {"speech_ms": [[1, 1]]},
        {"candidate_ms": [[2, 4], [1, 2]]}, {"baseline_ms": [[0, 3], [2, 4]]},
    )
    for change in invalid:
        path.write_bytes(json.dumps(dict(json.loads(first), **change)).encode() + b"\n" + second)
        cli("--speech-windows", path, status=2)


def test_every_three_millisecond_coverage_pattern(tmp_path: Path) -> None:
    path = tmp_path / "windows.jsonl"
    masks = [{i for i in range(3) if mask & (1 << i)} for mask in range(8)]
    for speech, before, after in product(masks[1:], masks, masks):
        row: dict[str, object] = {"utterance_id": "sample", "duration_ms": 3}
        for key, times in (("speech_ms", speech), ("baseline_ms", before), ("candidate_ms", after)):
            row[key] = [[i, i + 1] for i in sorted(times)]
        path.write_bytes(json.dumps(row).encode())
        report = summarize_windows(path, {"sample"}, {"sample"}, set())
        assert report["reviewed_ms"] == len(speech)
        assert report["newly_missed_ms"] == len((speech & before) - after)
        assert report["restored_ms"] == len((speech & after) - before)
        for key, kept in (("baseline", before), ("candidate", after)):
            counts = {"full_clips": int(speech <= kept), "missed_clips": int(speech.isdisjoint(kept)),
                      "partial_clips": int(bool(speech & kept) and bool(speech - kept))}
            blanks = {"blank_" + k: v if key == "baseline" else 0 for k, v in counts.items()}
            assert report[key] == {**counts, **blanks, "missed_ms": len(speech - kept)}
