"""Exercise the offline batch through the capture and comparator entry points."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from collections.abc import Sequence
from hashlib import sha256
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
OBSERVATION = {
    "schema": "jev-nbest/v1", "context": "FICTIONAL PRIVATE PLANET",
    "candidates": [
        {"id": "h1", "text": "Blue kite", "acoustic_score": 9000},
        {"id": "h2", "text": "Blue light", "acoustic_score": 8800},
    ],
}
CHOSEN = {"ok": True, "answers": {"context_fit": {
    "type": "choice", "choice": "h2", "confidence": 0.9,
    "probabilities": {"h1": 0.05, "h2": 0.9, "abstain": 0.05},
}}}
ABSTAINED = {"ok": True, "answers": {"context_fit": {"type": "choice", "choice": "abstain"}}}
FAILED = {"ok": False, "status": 503, "error": "FICTIONAL PRIVATE FAILURE"}


def _json(value: object) -> bytes:
    return json.dumps(value, separators=(",", ":")).encode("ascii")


def _line(case: str, response: object = FAILED) -> bytes:
    return _json({"utterance_id": case, "observation": OBSERVATION, "choice_response": response}) + b"\n"


def _run(module: str, *args: str | Path) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([sys.executable, "-B", "-S", "-m", f"jev_mcp.{module}", *args],
                          cwd=ROOT, capture_output=True, timeout=10)


def _manifest(path: Path, names: Sequence[object]) -> Path:
    path.write_bytes(_json({"schema": "jev-choice-assembly/v1", "captures": names}))
    return path


def _assemble(index: Path, out: Path, *extra: str, approve: bool = True) -> subprocess.CompletedProcess[bytes]:
    return _run("choice_assemble", "--manifest", index, "--output", out,
                *(("--allow-raw-text",) if approve else ()), *extra)


def _bad(result: subprocess.CompletedProcess[bytes], diagnostic: bytes) -> None:
    assert result.returncode == 2 and not result.stdout
    assert diagnostic in result.stderr and b"PRIVATE" not in result.stderr and b"Traceback" not in result.stderr


def test_real_capture_to_assembly_to_compare(tmp_path: Path) -> None:
    obs = tmp_path / "obs.json"
    obs.write_bytes(_json(OBSERVATION))
    cases = {"a": (CHOSEN, "context_override"), "b": (ABSTAINED, "context_abstains"),
             "c": (FAILED, "invalid_choice")}
    names = ["c.jsonl", "a.jsonl", "b.jsonl"]
    for case, (response, _) in cases.items():
        app = tmp_path / "response.json"
        app.write_bytes(_json(response))
        result = _run("choice_capture", "--utterance-id", case, "--observation", obs, "--choice-response", app,
                      "--output", tmp_path / f"{case}.jsonl", "--allow-raw-text")
        assert (result.returncode, result.stdout, result.stderr) == (0, b"", b"")
    (tmp_path / "ignored.jsonl").write_bytes(b"PRIVATE UNLISTED INVALID FILE")
    index = _manifest(tmp_path / "manifest.json", names)
    out = tmp_path / "out.jsonl"
    result = _assemble(index, out)
    assert (result.returncode, result.stdout, result.stderr) == (0, b"", b"")
    combined = out.read_bytes()
    assert combined == b"".join((tmp_path / name).read_bytes() for name in names)
    assert [json.loads(line)["utterance_id"] for line in combined.splitlines()] == ["c", "a", "b"]
    if os.name == "posix":
        assert stat.S_IMODE(out.stat().st_mode) & ~0o600 == 0
    _bad(_assemble(index, out), b"output already exists")
    assert out.read_bytes() == combined

    export, refs, glossary = (tmp_path / name for name in ("nemo.jsonl", "refs.jsonl", "terms.json"))
    export.write_bytes(b"".join(_json({"utterance_id": case, "pred_text": "Blue kite",
                                       "beams": [["Blue kite", -1], ["Blue light", -2]]}) + b"\n" for case in cases))
    refs.write_bytes(b"".join(_json({"utterance_id": case, "reference": "Blue light"}) + b"\n" for case in cases))
    glossary.write_bytes(_json({"schema": "jev-exact-glossary/v1", "phrases": ["Blue light"]}))
    compare = _run("choice_compare", "--nemo", export, "--references", refs, "--glossary", glossary,
                   "--choice-replays", out)
    assert compare.returncode == 0 and not compare.stderr and b"PRIVATE" not in compare.stdout
    data = json.loads(compare.stdout)
    assert data["choice_replay_sha256"] == sha256(combined).hexdigest()
    assert data["utterances"] == 3 and data["choice"]["selected_utterances"] == 1
    assert data["choice"]["selected_only"] == {"edits": 0, "reference_words": 2, "wer": 0.0}
    assert {row["utterance_id"]: row["choice"]["reason"] for row in data["outcomes"]} == {
        key: reason for key, (_, reason) in cases.items()
    }


@pytest.mark.parametrize("unsafe", [
    "../../PRIVATE.jsonl", "/PRIVATE.jsonl", "C:\\PRIVATE.jsonl", "nested/PRIVATE.jsonl",
    "folder\\PRIVATE.jsonl", "a.jsonl:PRIVATE", "*.jsonl", "PRIVATE.jsonl", "com1.jsonl",
    "con.jsonl", "a.jsonl.", True, None, {"path": "PRIVATE.jsonl"},
])
def test_names_do_not_select_other_paths(tmp_path: Path, unsafe: object) -> None:
    index = _manifest(tmp_path / "manifest.json", ["valid.jsonl", unsafe])
    out = tmp_path / "out.jsonl"
    _bad(_assemble(index, out), b"manifest entry 2")
    assert not out.exists()


@pytest.mark.parametrize(("raw", "message"), [
    (_line("same"), b"duplicate utterance_id"),
    (_line("different")[:-1], b"LF-terminated"),
    (_line("different")[:-1] + b"\r\n", b"LF-terminated"),
    (_line("different") + _line("another"), b"LF-terminated"),
    (_line("different").replace(b'"ok":false', b'"ok":true,"ok":false'), b"unique keys"),
    (_line("different", {"ok": False}), b"completed failure"),
    (_line("different", {"ok": True, "answers": {"context_fit": {"type": "choice", "choice": "h2"}}}),
     b"recorded successful Choice"),
    (_line("different").replace(b'"status":503', b'"status":1e900'), b"non-finite"),
    (_line("different").replace(b'"status":503', b'"status":"\\ud800"'), b"invalid UTF-8"),
    (b" " * 16_385 + b"\n", b"readable regular file"),
    (b"PRIVATE\xff\n", b"UTF-8"),
])
def test_late_bad_capture_cannot_leave_partial_file(tmp_path: Path, raw: bytes, message: bytes) -> None:
    (tmp_path / "valid.jsonl").write_bytes(_line("same"))
    (tmp_path / "last.jsonl").write_bytes(raw)
    index = _manifest(tmp_path / "manifest.json", ["valid.jsonl", "last.jsonl"])
    out = tmp_path / "out.jsonl"
    _bad(_assemble(index, out), b"capture 2")
    _bad(_assemble(index, out), message)
    assert not out.exists()


def test_manifest_errors_consent_and_unreadable_files(tmp_path: Path) -> None:
    manifest = tmp_path / "PRIVATE-index.json"
    output = tmp_path / "PRIVATE-out.jsonl"
    _bad(_assemble(manifest, output, approve=False), b"--allow-raw-text")
    _bad(_assemble(manifest, output, "PRIVATE raw argument"), b"invalid arguments")
    for payload in (
        b"", b'{"schema":"jev-choice-assembly/v1","captures":["one.jsonl"],"captures":[]}',
        b'{"schema":"jev-choice-assembly/v1","captures":[],"extra":true}',
        b'{"schema":"jev-choice-assembly/v0","captures":["one.jsonl"]}',
        b'{"schema":"jev-choice-assembly/v1","captures":true}',
    ):
        manifest.write_bytes(payload)
        _bad(_assemble(manifest, output), b"manifest")
        assert not output.exists()
    _manifest(manifest, ["same.jsonl", "same.jsonl"])
    _bad(_assemble(manifest, output), b"duplicate capture filename")
    _manifest(manifest, ["missing.jsonl"])
    _bad(_assemble(manifest, output), b"capture 1")
    assert not output.exists()


def test_input_and_output_link_refusal(tmp_path: Path) -> None:
    existing, target = tmp_path / "existing.jsonl", tmp_path / "missing.jsonl"
    existing.write_bytes(_line("one"))
    alias = tmp_path / "alias.jsonl"
    out = tmp_path / "out.jsonl"
    try:
        alias.symlink_to(existing)
        out.symlink_to(target)
    except OSError:
        pytest.skip("platform cannot create local symlinks")
    index = _manifest(tmp_path / "index.json", ["alias.jsonl"])
    _bad(_assemble(index, tmp_path / "new.jsonl"), b"capture 1")
    _manifest(index, ["existing.jsonl"])
    result = _assemble(index, out)
    assert result.returncode == 2 and not result.stdout
    assert alias.is_symlink() and out.is_symlink() and not target.exists()


def test_bounds_inclusive_and_overflow(tmp_path: Path) -> None:
    files: list[str] = []
    output = tmp_path / "out.jsonl"
    index = tmp_path / "manifest.json"
    for counter in range(129):
        filename = f"case-{counter}.jsonl"
        files.append(filename)
        (tmp_path / filename).write_bytes(_line(f"case-{counter}"))
    _manifest(index, files[:128])
    assert _assemble(index, output).returncode == 0 and output.read_bytes().count(b"\n") == 128
    _manifest(index, files)
    output.unlink()
    _bad(_assemble(index, output), b"1 to 128 captures")
    assert not output.exists()

    for counter, filename in enumerate(files[:16]):
        row = _line(f"case-{counter}", {"ok": False, "error": "X"})
        (tmp_path / filename).write_bytes(row.replace(b'"X"', b'"' + b"X" * (16_385 - len(row)) + b'"'))
    _manifest(index, files[:16])
    assert _assemble(index, output).returncode == 0 and output.stat().st_size == 262_144
    _manifest(index, files[:17])
    output.unlink()
    _bad(_assemble(index, output), b"assembly exceeds 256 KiB")
    assert not output.exists()
