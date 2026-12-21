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


def test_slice_preflight_refuses_posthoc_relabel_and_preserves_old_modes(tmp_path: Path) -> None:
    demo = tmp_path / "fictional run"
    subprocess.run([sys.executable, "-BS", GENERATOR, demo, "--with-comparison"],
                   cwd=ROOT, capture_output=True, check=True, timeout=10)
    manifest = GENERATOR.with_name("slices.jsonl")
    alternate = tmp_path / "PRIVATE-manifest.jsonl"
    legacy = tmp_path / "legacy.json"
    anchored = tmp_path / "anchored.json"
    unexpected = tmp_path / "unexpected.json"
    dirs = ("--nemo-dir", str(demo / "nemo"), "--moonshine-dir", str(demo / "moonshine"))
    refs = ("--references", str(demo / "references.jsonl"))
    audio = ("-m", "jev_mcp.pair_audio", *dirs)
    compare = ("-m", "jev_mcp.decoder_compare", "--nemo", str(demo / "nemo-beams.jsonl"),
               "--moonshine", str(demo / "moonshine-beams.jsonl"), *refs)

    def cli(*argv: str | Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, "-BS", *argv], cwd=ROOT, capture_output=True, text=True, timeout=10)

    assert cli(*audio, *refs, "--output", legacy).returncode == 0
    assert cli(*audio, *refs, "--slice-manifest", manifest, "--output", anchored).returncode == 0
    v1, v2 = json.loads(legacy.read_bytes()), json.loads(anchored.read_bytes())
    assert v2.pop("slice_manifest_sha256") == hashlib.sha256(manifest.read_bytes()).hexdigest()
    assert (v1.pop("schema"), v2.pop("schema")) == ("jev-pair-inputs/v1", "jev-pair-inputs/v2")
    assert v1 == v2
    unsliced = cli(*compare)
    assert cli(*compare, "--preflight", legacy).stdout == unsliced.stdout
    bare = cli(*compare, "--slice-manifest", manifest)
    assert bare.returncode == 0
    for verify_dirs in ((), dirs):
        same = cli(*compare, "--slice-manifest", manifest, "--preflight", anchored, *verify_dirs)
        assert (same.returncode, same.stdout, same.stderr) == (0, bare.stdout, "")

    original = manifest.read_bytes()
    alternate.write_bytes(original.replace(b"window-a", b"/swap/").replace(b"window-b", b"window-a")
                          .replace(b"/swap/", b"window-b"))
    unanchored = cli(*compare, "--slice-manifest", alternate, "--preflight", legacy)
    assert unanchored.returncode == 0
    before, after = json.loads(bare.stdout), json.loads(unanchored.stdout)
    assert before["overall"] == after["overall"]
    assert before["slices"][0]["top1_pairs"] == after["slices"][1]["top1_pairs"]
    assert before["slices"][0]["top1_pairs"] != after["slices"][0]["top1_pairs"]

    rejected = cli(*compare, "--slice-manifest", alternate, "--preflight", anchored, "--output", unexpected)
    assert (rejected.returncode, rejected.stdout) == (2, "")
    assert "slice manifest bytes changed" in rejected.stderr and "PRIVATE" not in rejected.stderr
    assert not unexpected.exists()
    alternate.write_bytes(b"\n".join(reversed(original.splitlines())) + b"\n")
    assert "slice manifest bytes changed" in cli(
        *compare, "--slice-manifest", alternate, "--preflight", anchored,
    ).stderr

    missing = cli(*compare, "--preflight", anchored)
    assert (missing.returncode, missing.stdout) == (2, "")
    assert "anchored slices require --slice-manifest" in missing.stderr

    alternate.write_bytes(original.replace(b"example-02", b"private-unmatched"))
    bad_input = cli(*audio, *refs, "--slice-manifest", alternate, "--output", unexpected)
    assert (bad_input.returncode, bad_input.stdout) == (2, "")
    assert "1 missing, 1 extra" in bad_input.stderr and "private-unmatched" not in bad_input.stderr
    assert not unexpected.exists()
    assert cli(*audio, "--slice-manifest", manifest).returncode == 2

    receipt = json.loads(anchored.read_bytes())
    receipt["slice_manifest_sha256"] = None
    anchored.write_text(json.dumps(receipt), encoding="utf-8")
    invalid = cli(*compare, "--slice-manifest", manifest, "--preflight", anchored)
    assert (invalid.returncode, invalid.stdout) == (2, "")
    assert "invalid slice manifest SHA-256" in invalid.stderr
