"""Exercise paired audio↔export binding without a provider or decoder."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import cast

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "jev-pair-audio-bind/v1"


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    demo = tmp_path / "private-folder"
    subprocess.run([sys.executable, "-S", ROOT / "examples/pair-audio/make_demo.py", demo, "--with-exports"],
                   cwd=ROOT, capture_output=True, check=True, timeout=10)
    return demo


def _flags(folder: Path) -> list[str]:
    return ["--nemo-export", str(folder / "nemo-beams.jsonl"),
            "--moonshine-export", str(folder / "moonshine-beams.jsonl")]


def run(folder: Path, extra: list[str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-S", "-m", "jev_mcp.pair_audio",
                           "--nemo-dir", str(folder / "nemo"), "--moonshine-dir", str(folder / "moonshine"),
                           *(_flags(folder) if extra is None else extra)],
                          cwd=ROOT, capture_output=True, text=True, timeout=10)


def reject(folder: Path, message: str, extra: list[str] | None = None) -> None:
    out = run(folder, extra)
    assert out.returncode == 2 and out.stdout == "" and message in out.stderr
    assert not any(value in out.stderr for value in ("private-folder", "example-01", "SECRET", "Fictional"))


def _read(path: Path) -> list[dict[str, object]]:
    return [cast(dict[str, object], json.loads(line)) for line in path.read_bytes().splitlines()]


def _write(path: Path, rows: list[dict[str, object]]) -> None:
    path.write_bytes("".join(json.dumps(row) + "\n" for row in rows).encode("ascii"))


def test_binding_matches_both_raw_role_hashes_and_unchanged_audio_receipt(folder: Path) -> None:
    audio = run(folder, [])
    before = run(folder)
    assert audio.returncode == before.returncode == 0 and audio.stderr == before.stderr == ""
    result = json.loads(before.stdout)
    assert result["schema"] == SCHEMA and result["audio"] == json.loads(audio.stdout)
    nemo = hashlib.sha256((folder / "nemo-beams.jsonl").read_bytes()).digest()
    moonshine = hashlib.sha256((folder / "moonshine-beams.jsonl").read_bytes()).digest()
    assert result["exports"] == {"nemo": {"sha256": nemo.hex(), "wav_digest_declarations": "matched"},
                                 "moonshine": {"sha256": moonshine.hex()}}
    expected = hashlib.sha256(
        b"jev-pair-audio-bind/v1\n" + bytes.fromhex(result["audio"]["cohort_sha256"])
        + b"nemo\0" + nemo + b"moonshine\0" + moonshine
    ).hexdigest()
    assert result["binding_sha256"] == expected
    assert not any(value in before.stdout for value in ("Fictional", "Imaginary", "private-folder", "example-01"))


def test_manifest_and_export_byte_changes_are_distinct(folder: Path) -> None:
    before = json.loads(run(folder).stdout)
    audio_manifest = folder / "nemo" / "audio.jsonl"
    audio_manifest.write_bytes(audio_manifest.read_bytes().replace(b"\n", b"\r\n"))
    restyled_manifest = json.loads(run(folder).stdout)
    assert restyled_manifest["audio"]["nemo_manifest_sha256"] != before["audio"]["nemo_manifest_sha256"]
    assert restyled_manifest["binding_sha256"] == before["binding_sha256"]
    export = folder / "moonshine-beams.jsonl"
    export.write_bytes(export.read_bytes().rstrip(b"\n"))
    updated = json.loads(run(folder).stdout)
    assert updated["audio"] == restyled_manifest["audio"]
    assert updated["exports"]["nemo"] == before["exports"]["nemo"]
    assert updated["exports"]["moonshine"] != before["exports"]["moonshine"]
    assert updated["binding_sha256"] != before["binding_sha256"]


def test_id_drift_role_swap_and_one_export_fail_closed(folder: Path) -> None:
    flags = _flags(folder)
    reject(folder, "supply both", flags[:2])
    reject(folder, "supply both", flags[2:])
    reject(folder, "NeMo export:", [flags[0], flags[3], flags[2], flags[1]])
    path = folder / "moonshine-beams.jsonl"
    rows = _read(path)
    rows[0]["utterance_id"] = "same-count-wrong-id"
    _write(path, rows)
    reject(folder, "Moonshine export: export IDs differ from verified audio: 1 missing, 1 extra")


def test_declared_nemo_digests_are_all_or_none_and_must_match_by_id(folder: Path) -> None:
    path = folder / "nemo-beams.jsonl"
    rows = _read(path)
    rows[0]["wav_sha256"], rows[1]["wav_sha256"] = rows[1]["wav_sha256"], rows[0]["wav_sha256"]
    _write(path, rows)
    reject(folder, "declared wav_sha256 differs")
    rows[0].pop("wav_sha256")
    _write(path, rows)
    reject(folder, "present for every NeMo export row or none")
    rows[1].pop("wav_sha256")
    _write(path, rows)
    result = run(folder)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["exports"]["nemo"]["wav_digest_declarations"] == "not-present"


def test_frozen_audio_change_changes_binding_without_rewriting_exports(folder: Path) -> None:
    path = folder / "nemo-beams.jsonl"
    rows = _read(path)
    for row in rows:
        row.pop("wav_sha256")
    _write(path, rows)
    before = json.loads(run(folder).stdout)
    for name in ("nemo", "moonshine"):
        arm = folder / name
        wav = arm / "example-01.wav"
        changed = wav.read_bytes()[:-1] + b"\x02"
        wav.write_bytes(changed)
        manifest = arm / "audio.jsonl"
        audio_rows = _read(manifest)
        for row in audio_rows:
            if row["utterance_id"] == "example-01":
                row["wav_sha256"] = hashlib.sha256(changed).hexdigest()
        _write(manifest, audio_rows)
    after = json.loads(run(folder).stdout)
    assert after["exports"] == before["exports"]
    assert after["audio"]["cohort_sha256"] != before["audio"]["cohort_sha256"]
    assert after["binding_sha256"] != before["binding_sha256"]


def test_non_eos_greedy_export_and_oversize_never_bind(folder: Path) -> None:
    path = folder / "moonshine-beams.jsonl"
    rows = _read(path)
    rows[-1]["completion"] = ["unknown"]
    _write(path, rows)
    reject(folder, "no complete-beam v1 baseline")
    path = folder / "nemo-beams.jsonl"
    rows = _read(path)
    rows[0].pop("beams")
    _write(path, rows)
    reject(folder, "NeMo export: manifest line 1: missing beams")
    path.write_bytes(b"x" * 262_145)
    reject(folder, "NeMo export: file size is outside verification limits")


def test_export_leaf_symlink_is_not_followed(folder: Path) -> None:
    original = folder / "nemo-beams.jsonl"
    link = folder / "link.jsonl"
    try:
        link.symlink_to(original)
    except (OSError, NotImplementedError):
        pytest.skip("environment does not allow creating symlinks")
    reject(folder, "NeMo export: expected a regular file", ["--nemo-export", str(link), *_flags(folder)[2:]])
