"""Verify exact local WAV bytes across two arms using the real offline CLI."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest

from jev_mcp import pair_audio

ROOT = Path(__file__).resolve().parents[1]
GENERATOR = ROOT / "examples" / "pair-audio" / "make_demo.py"


@pytest.fixture
def arms(tmp_path: Path) -> tuple[Path, Path]:
    base = tmp_path / "private-folder"
    subprocess.run([sys.executable, "-S", GENERATOR, base], cwd=ROOT, capture_output=True, check=True, timeout=10)
    return base / "nemo", base / "moonshine"


def run(nemo: Path, moon: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-S", "-m", "jev_mcp.pair_audio",
                           "--nemo-dir", nemo, "--moonshine-dir", moon], cwd=ROOT, capture_output=True,
                          text=True, timeout=10)


def rejected(nemo: Path, moon: Path, reason: str) -> None:
    result = run(nemo, moon)
    assert result.returncode == 2 and result.stdout == "" and reason in result.stderr
    assert all(secret not in result.stderr for secret in ("private-folder", "example-01", "example-02", "SECRET"))


def test_exact_manifest_bytes_and_stable_order_independent_cohort(arms: tuple[Path, Path]) -> None:
    nemo, moon = arms
    result = run(nemo, moon)
    assert result.returncode == 0 and result.stderr == ""
    assert run(nemo, moon).stdout == result.stdout
    receipt = json.loads(result.stdout)
    benchmark = hashlib.sha256(b"jev-pair-audio/v1\n")
    for wav in sorted(nemo.glob("*.wav")):
        block = wav.read_bytes()
        assert block == (moon / wav.name).read_bytes()
        benchmark.update(wav.stem.encode() + b"\0" + hashlib.sha256(block).digest() + len(block).to_bytes(8, "big"))
    assert receipt == {
        "schema": "jev-pair-audio/v1", "verified_cases": 2, "verified_bytes_per_arm": 488,
        "nemo_manifest_sha256": hashlib.sha256((nemo / "audio.jsonl").read_bytes()).hexdigest(),
        "moonshine_manifest_sha256": hashlib.sha256((moon / "audio.jsonl").read_bytes()).hexdigest(),
        "cohort_sha256": benchmark.hexdigest(),
    }
    assert receipt["nemo_manifest_sha256"] != receipt["moonshine_manifest_sha256"]
    assert all(p not in result.stdout for p in (".wav", "example-01", "private-folder"))
    sidecar = moon / "audio.jsonl"
    sidecar.write_bytes(sidecar.read_bytes().replace(b"\n", b"\r\n"))
    newer = json.loads(run(nemo, moon).stdout)
    assert newer.pop("moonshine_manifest_sha256") != receipt.pop("moonshine_manifest_sha256")
    assert newer == receipt


def test_equal_declarations_do_not_hide_changed_bytes(arms: tuple[Path, Path]) -> None:
    nemo, moon = arms
    wav = moon / "example-01.wav"
    before = wav.read_bytes()
    wav.write_bytes(before[:-1] + b"\x01")
    rejected(nemo, moon, "WAV bytes disagree")
    assert wav.read_bytes()[-1:] == b"\x01"
    assert (nemo / wav.name).read_bytes() == before


def test_mismatched_ids_or_declarations_refused_even_without_audio(arms: tuple[Path, Path]) -> None:
    nemo, moon = arms
    for base in (nemo, moon):
        for wav in base.glob("*.wav"):
            wav.unlink()
    path = moon / "audio.jsonl"
    original = path.read_bytes()
    path.write_bytes(original.replace(b"example-01", b"different"))
    rejected(nemo, moon, "1 missing in Moonshine, 1 extra in Moonshine")
    record = json.loads(original.splitlines()[0])
    record["wav_sha256"] = "f" * 64
    path.write_bytes(json.dumps(record).encode() + b"\n" + original.splitlines()[1])
    rejected(nemo, moon, "declared WAV digests differ")


def test_header_validity_separate_from_digest_and_missing_or_oversize(arms: tuple[Path, Path]) -> None:
    nemo, moon = arms
    original = (nemo / "example-01.wav").read_bytes()
    bad = original[:4] + b"\0\0\0\0" + original[8:]
    for arm in (nemo, moon):
        (arm / "example-01.wav").write_bytes(bad)
        path = arm / "audio.jsonl"
        path.write_bytes(path.read_bytes().replace(hashlib.sha256(original).hexdigest().encode(),
                                                    hashlib.sha256(bad).hexdigest().encode()))
    rejected(nemo, moon, "RIFF/WAVE header")
    (nemo / "example-01.wav").unlink()
    rejected(nemo, moon, "unreadable or missing local input")
    with (nemo / "example-01.wav").open("wb") as out:
        out.truncate(pair_audio.MAX_WAV_BYTES + 1)
    rejected(nemo, moon, "outside verification limits")


def test_manifest_is_closed_and_rejects_path_like_or_reserved_names(arms: tuple[Path, Path]) -> None:
    nemo, moon = arms
    manifest = nemo / "audio.jsonl"
    line = manifest.read_bytes().splitlines()[0]
    for bad in (
        b"", b"\n", b"x" * (pair_audio.MAX_BYTES + 1), b"x" * (pair_audio.MAX_LINE_BYTES + 1),
        (line + b"\n") * (pair_audio.MAX_ROWS + 1), line + b"\n" + line,
        line.replace(b"example-01", b"../SECRET"), line.replace(b"example-01", b"con"),
        line[:-1] + b', "path": "SECRET.wav"}', line[:-1] + b', "utterance_id": "SECRET"}',
    ):
        manifest.write_bytes(bad)
        rejected(nemo, moon, "NeMo manifest:")
    rejected(nemo, nemo, "distinct arm directories")


def test_symlink_leaves_are_not_followed(arms: tuple[Path, Path]) -> None:
    nemo, moon = arms
    path = nemo / "example-01.wav"
    path.unlink()
    try:
        path.symlink_to(moon / path.name)
    except (OSError, NotImplementedError):
        pytest.skip("environment does not allow creating symlinks")
    rejected(nemo, moon, "not a link or special file")
    manifest = nemo / "audio.jsonl"
    manifest.unlink()
    manifest.symlink_to(moon / manifest.name)
    rejected(nemo, moon, "NeMo manifest: expected a regular file")


def test_fifo_does_not_block_cli(arms: tuple[Path, Path]) -> None:
    make_fifo: object = getattr(os, "mkfifo", None)
    if not callable(make_fifo):
        pytest.skip("no FIFOs on this platform")
    create_fifo = cast(Callable[[Path], None], make_fifo)
    nemo, moon = arms
    wav = nemo / "example-01.wav"
    wav.unlink()
    create_fifo(wav)
    rejected(nemo, moon, "not a link or special file")


def test_total_arm_budget_applies_after_each_verified_case(
    monkeypatch: pytest.MonkeyPatch, arms: tuple[Path, Path],
) -> None:
    monkeypatch.setattr(pair_audio, "MAX_ARM_BYTES", 487)
    with pytest.raises(ValueError, match="NeMo case 2: file size is outside verification limits"):
        pair_audio.verify(*arms)


def test_portable_fallback_checks_same_hashes_without_directory_descriptors(
    monkeypatch: pytest.MonkeyPatch, arms: tuple[Path, Path],
) -> None:
    expected = pair_audio.verify(*arms)
    monkeypatch.setattr(os, "supports_dir_fd", set[object]())
    assert pair_audio.verify(*arms) == expected


def test_bad_cli_syntax_does_not_echo_unsolicited_paths() -> None:
    result = subprocess.run([sys.executable, "-S", "-m", "jev_mcp.pair_audio", "SECRET-private.wav"],
                            cwd=ROOT, capture_output=True, text=True, timeout=10)
    assert result.returncode == 2 and result.stdout == "" and "SECRET" not in result.stderr
