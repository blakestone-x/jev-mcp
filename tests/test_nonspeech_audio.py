"""Check the reviewed-audio boundary through the CLI using only synthetic silence."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import wave
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAIR = "--decision-delta-pair"


@pytest.fixture
def cohort(tmp_path: Path) -> Path:
    audio = tmp_path / "PRIVATE-audio"
    audio.mkdir()
    (tmp_path / "ids.json").write_bytes(b'["clip-b","clip-a"]')
    for ident, frames in (("clip-a", 80), ("clip-b", 120)):
        path = audio / f"{ident}.wav"
        with wave.open(str(path), "wb") as stream:
            stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            stream.writeframes(b"\0\0" * frames)
        row = {"utterance_id": ident, "wav_sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        with (audio / "audio.jsonl").open("a", encoding="utf-8") as manifest:
            print(json.dumps(row), file=manifest)
        for arm in ("baseline", "candidate"):
            text = "PRIVATE sound" if arm == "candidate" and ident == "clip-b" else ""
            export: dict[str, object] = {**row, "audio_filepath": path.name, "pred_text": text, "beams": [[text, -1]]}
            with (tmp_path / arm).open("a", encoding="utf-8") as output:
                print(json.dumps(export), file=output)
    return tmp_path


def cli(root: Path, *extra: str | Path, status: int = 0) -> bytes:
    result = subprocess.run(
        [sys.executable, "-B", "-S", "-m", "jev_mcp.nonspeech", "--reviewed-nonspeech", root / "ids.json",
         "--reviewed-audio", root / "PRIVATE-audio", "--baseline", root / "baseline",
         "--candidate", root / "candidate", *extra],
        cwd=ROOT, capture_output=True, timeout=10,
    )
    assert result.returncode == status, result.stderr
    assert b"PRIVATE" not in result.stdout + result.stderr
    if status == 2:
        assert not result.stdout and result.stderr
        for marker in (b"clip-", b"Traceback", b"0" * 64):
            assert marker not in result.stderr
    else:
        assert not result.stderr
    return result.stdout


def test_verified_counts_and_pairs(cohort: Path) -> None:
    assert json.loads(cli(cohort)) == {
        "schema": "jev-nonspeech-audio/v1", "clips": 2, "verified_wav_files": 2,
        "baseline": {"text_clips": 0, "inserted_words": 0}, "candidate": {"text_clips": 1, "inserted_words": 2},
        "quiet_to_text": 1, "text_to_quiet": 0,
    }
    assert [json.loads(line) for line in cli(cohort, PAIR).splitlines()] == [
        {"id": "clip-a", "baseline": "quiet", "candidate": "quiet"},
        {"id": "clip-b", "baseline": "quiet", "candidate": "text"},
    ]
    cli(cohort, "--reviewed-audio", cohort / "PRIVATE-audio", status=2)


def test_same_id_and_size_do_not_hide_changed_audio(cohort: Path) -> None:
    wav = cohort / "PRIVATE-audio" / "clip-b.wav"
    wav.write_bytes(wav.read_bytes()[:-1] + b"\x01")
    cli(cohort, PAIR, status=2)


def test_matching_exports_do_not_override_reviewed_manifest(cohort: Path) -> None:
    for arm in ("baseline", "candidate"):
        path = cohort / arm
        first, last = path.read_bytes().splitlines()
        path.write_bytes(first + b"\n" + json.dumps(dict(json.loads(last), wav_sha256="0" * 64)).encode())
    cli(cohort, status=2)


def test_review_manifest_cannot_extend_the_reviewed_ids(cohort: Path) -> None:
    audio = cohort / "PRIVATE-audio"
    (audio / "other.wav").write_bytes((audio / "clip-b.wav").read_bytes())
    manifest = audio / "audio.jsonl"
    extra = manifest.read_bytes().splitlines()[-1].replace(b"clip-b", b"other")
    manifest.write_bytes(manifest.read_bytes() + extra + b"\n")
    cli(cohort, status=2)


def test_exact_ids_and_literal_uncut_file_required(cohort: Path) -> None:
    path = cohort / "candidate"
    first, last = path.read_bytes().splitlines()
    for change in ({"audio_filepath": "./clip-b.wav"}, {"offset": 0}, {"utterance_id": "other"}):
        path.write_bytes(first + b"\n" + json.dumps({**json.loads(last), **change}).encode())
        cli(cohort, PAIR, status=2)
