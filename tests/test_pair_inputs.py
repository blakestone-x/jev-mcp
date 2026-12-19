"""Preflight the existing paired demo without reading any decoder exports."""

from __future__ import annotations

import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _run(module: str, *args: str | Path) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([sys.executable, "-B", "-S", "-m", f"jev_mcp.{module}", *args],
                          cwd=ROOT, capture_output=True, timeout=15)


@pytest.fixture
def demo(tmp_path: Path) -> Path:
    path = tmp_path / "PRIVATE-demo"
    subprocess.run([sys.executable, "-B", "-S", ROOT / "examples/pair-audio/make_demo.py", path, "--with-comparison"],
                   cwd=ROOT, capture_output=True, check=True, timeout=15)
    return path


def _pair(demo: Path, *args: str | Path) -> subprocess.CompletedProcess[bytes]:
    return _run("pair_audio", "--nemo-dir", demo / "nemo", "--moonshine-dir", demo / "moonshine", *args)


def _comparison(demo: Path, references: Path) -> subprocess.CompletedProcess[bytes]:
    return _run("decoder_compare", "--nemo", demo / "nemo-beams.jsonl", "--moonshine", demo / "moonshine-beams.jsonl",
                "--references", references)


def test_input_receipt_matches_both_audio_only_and_later_comparison(demo: Path) -> None:
    references = demo / "references.jsonl"
    result = _pair(demo, "--references", references)
    assert (result.returncode, result.stderr) == (0, b"")
    assert result.stdout == _pair(demo, "--references", references).stdout
    report = json.loads(result.stdout)
    assert report == {
        "schema": "jev-pair-inputs/v1",
        "audio": json.loads(_pair(demo).stdout),
        "references_sha256": sha256(references.read_bytes()).hexdigest(),
        "reference_words": 4,
    }
    compare = _comparison(demo, references)
    assert compare.returncode == 0 and not compare.stderr
    assert json.loads(compare.stdout)["references_sha256"] == report["references_sha256"]
    assert all(protected not in result.stdout for protected in (b"PRIVATE", b"Fictional", b"Imaginary", b"example-01"))
    (demo / "nemo-beams.jsonl").unlink()
    (demo / "moonshine-beams.jsonl").unlink()
    assert _pair(demo, "--references", references).stdout == result.stdout

    # Same rows, different bytes: catching this is why the digest is included.
    payload = references.read_bytes()
    references.write_bytes(b"\n".join(reversed(payload.splitlines())) + b"\n")
    reordered = json.loads(_pair(demo, "--references", references).stdout)
    assert reordered["audio"] == report["audio"] and reordered["reference_words"] == report["reference_words"]
    assert reordered["references_sha256"] != report["references_sha256"]
    # Same IDs with changed gold also need a new receipt, even when pinned WAVs don't change.
    references.write_bytes(references.read_bytes().replace(b"Imaginary bell.", b"Imaginary far bell."))
    revised = json.loads(_pair(demo, "--references", references).stdout)
    assert revised["audio"] == report["audio"] and revised["reference_words"] == 5
    assert revised["references_sha256"] != reordered["references_sha256"]


@pytest.mark.parametrize(("payload", "error"), [
    (b'{"utterance_id":"other","reference":"PRIVATE"}\n{"utterance_id":"example-01","reference":"PRIVATE"}\n',
     b"1 missing, 1 extra"),
    (b'{"utterance_id":"example-01","reference":"PRIVATE"}\n', b"1 missing, 0 extra"),
    (b'{"utterance_id":"example-01","reference":"  "}\n', b"reference must have at least one word"),
    (b'{"utterance_id":"example-01","reference":"PRIVATE","reference":"duplicate"}\n', b"invalid JSON"),
    (b'{"utterance_id":"example-01","reference":"PRIVATE"}\n' * 2, b"duplicate utterance_id"),
])
def test_bad_reference_fails_before_outputs(demo: Path, payload: bytes, error: bytes) -> None:
    path = demo / "PRIVATE-gold.jsonl"
    path.write_bytes(payload)
    result = _pair(demo, "--references", path)
    assert result.returncode == 2 and not result.stdout
    assert error in result.stderr and b"PRIVATE" not in result.stderr
    if b"missing" not in error:
        compare = _comparison(demo, path)
        assert compare.returncode == 2 and not compare.stdout and error in compare.stderr


def test_preflight_and_export_binding_do_not_mix(demo: Path) -> None:
    result = _pair(demo, "--references", demo / "references.jsonl", "--nemo-export", demo / "nemo-beams.jsonl",
                   "--moonshine-export", demo / "moonshine-beams.jsonl")
    assert result.returncode == 2 and not result.stdout and b"without export paths" in result.stderr
