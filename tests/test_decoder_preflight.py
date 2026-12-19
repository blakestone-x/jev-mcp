"""Exercise the optional exact-reference gate with real preflight and scorer CLIs."""

from __future__ import annotations

import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from typing import cast

import pytest

from jev_mcp import decoder_compare
from jev_mcp.pair_audio import BoundReceipt

ROOT = Path(__file__).resolve().parents[1]


def _module(name: str, *args: str | Path) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([sys.executable, "-B", "-S", "-m", f"jev_mcp.{name}", *args],
                          cwd=ROOT, capture_output=True, timeout=15)


@pytest.fixture
def inputs(tmp_path: Path) -> Path:
    d = tmp_path / "SECRET-PATH"
    subprocess.run([sys.executable, "-B", "-S", ROOT / "examples/pair-audio/make_demo.py", d, "--with-comparison"],
                   cwd=ROOT, capture_output=True, check=True, timeout=15)
    result = _module("pair_audio", "--nemo-dir", d / "nemo", "--moonshine-dir", d / "moonshine",
                     "--references", d / "references.jsonl")
    assert result.returncode == 0 and not result.stderr
    (d / "SECRET-receipt.json").write_bytes(result.stdout)
    return d


def _compare(d: Path, *args: str | Path) -> subprocess.CompletedProcess[bytes]:
    return _module("decoder_compare", "--nemo", d / "nemo-beams.jsonl", "--moonshine", d / "moonshine-beams.jsonl",
                   "--references", d / "references.jsonl", *args)


def _reject(d: Path, receipt: Path, expected: bytes) -> None:
    result = _compare(d, "--preflight", receipt)
    assert result.returncode == 2 and not result.stdout
    assert expected in result.stderr and b"SECRET" not in result.stderr and b"Traceback" not in result.stderr


def test_valid_gate_preserves_output_without_wav_access(inputs: Path) -> None:
    baseline = _compare(inputs)
    assert baseline.returncode == 0 and not baseline.stderr
    for arm in ("nemo", "moonshine"):
        (inputs / arm).rename(inputs / f"{arm}-offline")
    gated = _compare(inputs, "--preflight", inputs / "SECRET-receipt.json")
    assert (gated.returncode, gated.stdout, gated.stderr) == (0, baseline.stdout, b"")


@pytest.mark.parametrize("change", ["reorder", "line-endings", "same-size-word"])
def test_changed_reference_bytes_fail_even_with_same_ids_and_denominator(inputs: Path, change: str) -> None:
    reference = inputs / "references.jsonl"
    text = reference.read_bytes()
    if change == "reorder":
        revised = b"\n".join(reversed(text.splitlines())) + b"\n"
    elif change == "line-endings":
        revised = text.replace(b"\n", b"\r\n")
    else:
        # Same byte size, case IDs and word count; gold content actually changes.
        revised = text.replace(b"bell.", b"bowl.")
    assert revised != text
    reference.write_bytes(revised)
    assert _compare(inputs).returncode == 0
    _reject(inputs, inputs / "SECRET-receipt.json", b"reference bytes changed")


def test_gate_does_not_replace_the_exact_scoring_cohort_join(inputs: Path) -> None:
    path = inputs / "nemo-beams.jsonl"
    path.write_bytes(path.read_bytes().replace(b"example-01", b"SECRET-extra".lower()))
    result = _compare(inputs, "--preflight", inputs / "SECRET-receipt.json")
    assert result.returncode == 2 and not result.stdout
    assert b"cohort mismatch" in result.stderr and b"secret-extra" not in result.stderr


@pytest.mark.parametrize(("scope", "field", "value", "message"), [
    ("outer", "schema", "jev-pair-inputs/v2", b"unsupported receipt schema"),
    ("audio", "schema", "jev-pair-audio/v2", b"unsupported receipt schema"),
    ("outer", "references_sha256", "SECRET", b"invalid SHA-256"),
    ("audio", "cohort_sha256", "f" * 64 + "\nSECRET", b"invalid SHA-256"),
    ("outer", "reference_words", False, b"inconsistent case"),
    ("outer", "reference_words", 4.0, b"inconsistent case"),
    ("outer", "reference_words", 5, b"word denominator differs"),
    ("audio", "verified_bytes_per_arm", 23, b"inconsistent case"),
    ("audio", "verified_bytes_per_arm", 32 * 1024 * 1024 + 1, b"inconsistent case"),
    ("audio", "verified_cases", 3, b"word denominator differs"),
    ("audio", "verified_cases", True, b"inconsistent case"),
    ("audio", "unexpected", "SECRET", b"unique fields"),
    ("outer", "unexpected", "SECRET", b"unique fields"),
])
def test_receipt_shape_is_strict(inputs: Path, scope: str, field: str, value: object, message: bytes) -> None:
    path = inputs / "SECRET-receipt.json"
    obj = cast(dict[str, object], json.loads(path.read_bytes()))
    target = obj if scope == "outer" else cast(dict[str, object], obj["audio"])
    target[field] = value
    path.write_text(json.dumps(obj), encoding="ascii")
    _reject(inputs, path, message)


@pytest.mark.parametrize("payload", [b"\xff SECRET", b" " * 4097, b'{"schema":"SECRET","schema":"duplicate"}'])
def test_bad_or_oversized_receipt_never_produces_a_report(inputs: Path, payload: bytes) -> None:
    path = inputs / "SECRET-receipt.json"
    path.write_bytes(payload)
    _reject(inputs, path, b"bounded local jev-pair-inputs/v1 receipt")


def test_shape_valid_audio_metadata_is_not_reverified(inputs: Path) -> None:
    # This is intentionally not an audio or authenticity check.
    path = inputs / "SECRET-receipt.json"
    obj = cast(dict[str, object], json.loads(path.read_bytes()))
    cast(dict[str, object], obj["audio"])["cohort_sha256"] = "a" * 64
    path.write_text(json.dumps(obj), encoding="ascii")
    assert _compare(inputs, "--preflight", path).stdout == _compare(inputs).stdout


def _full(d: Path) -> subprocess.CompletedProcess[bytes]:
    return _compare(d, "--preflight", d / "SECRET-receipt.json", "--nemo-dir", d / "nemo",
                    "--moonshine-dir", d / "moonshine")


def test_optional_rebind_preserves_report_bytes_and_allows_manifest_reformat(inputs: Path) -> None:
    legacy = _compare(inputs)
    result = _full(inputs)
    assert legacy.returncode == 0 and (result.returncode, result.stdout, result.stderr) == (0, legacy.stdout, b"")
    manifest = inputs / "nemo/audio.jsonl"
    manifest.write_bytes(b"\n".join(reversed(manifest.read_bytes().splitlines())) + b"\n")
    assert _full(inputs).stdout == result.stdout


def test_matched_replacement_can_bind_and_score_but_not_pass_original_preflight(inputs: Path) -> None:
    # Change one existing fictional PCM byte without adding media or a new fixture.
    leaf = inputs / "nemo/example-01.wav"
    original = leaf.read_bytes()
    updated = original[:-1] + bytes([original[-1] ^ 1])
    previous, replacement = sha256(original).hexdigest().encode(), sha256(updated).hexdigest().encode()
    for arm in ("nemo", "moonshine"):
        (inputs / arm / leaf.name).write_bytes(updated)
        manifest = inputs / arm / "audio.jsonl"
        manifest.write_bytes(manifest.read_bytes().replace(previous, replacement))
    nemo = inputs / "nemo-beams.jsonl"
    nemo.write_bytes(nemo.read_bytes().replace(previous, replacement))

    bind = _module("pair_audio", "--nemo-dir", inputs / "nemo", "--moonshine-dir", inputs / "moonshine",
                   "--nemo-export", nemo, "--moonshine-export", inputs / "moonshine-beams.jsonl")
    ref_only = _compare(inputs, "--preflight", inputs / "SECRET-receipt.json")
    assert bind.returncode == ref_only.returncode == 0 and bind.stdout and ref_only.stdout
    result = _full(inputs)
    assert result.returncode == 2 and not result.stdout
    assert b"paired WAV cohort differs" in result.stderr and b"SECRET" not in result.stderr


def test_rebind_requires_both_directories_and_original_receipt(inputs: Path) -> None:
    partial = _compare(inputs, "--nemo-dir", inputs / "nemo")
    no_receipt = _compare(inputs, "--nemo-dir", inputs / "nemo", "--moonshine-dir", inputs / "moonshine")
    assert partial.returncode == no_receipt.returncode == 2 and not partial.stdout and not no_receipt.stdout
    assert b"supply both" in partial.stderr and b"requires the original" in no_receipt.stderr


def test_changed_export_snapshot_stops_before_scoring(inputs: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    real_bind = decoder_compare.bind

    def later_read(nemo_dir: Path, moonshine_dir: Path, nemo_path: Path, moonshine_path: Path) -> BoundReceipt:
        nemo_path.write_bytes(nemo_path.read_bytes().removesuffix(b"\n"))
        return real_bind(nemo_dir, moonshine_dir, nemo_path, moonshine_path)

    def no_scoring(*_args: object) -> None:
        pytest.fail("must reject differing snapshot before scoring")

    monkeypatch.setattr(decoder_compare, "bind", later_read)
    monkeypatch.setattr(decoder_compare, "score", no_scoring)
    with pytest.raises(ValueError, match="raw export bytes changed"):
        decoder_compare.compare(inputs / "nemo-beams.jsonl", inputs / "moonshine-beams.jsonl",
                                inputs / "references.jsonl", preflight_path=inputs / "SECRET-receipt.json",
                                audio_dirs=(inputs / "nemo", inputs / "moonshine"))
