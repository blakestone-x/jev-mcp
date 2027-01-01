"""Run the fictional lost-correction example and the private export command offline."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from examples.paired import lost_correction

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def inputs(tmp_path: Path) -> tuple[Path, Path]:
    root, candidate = tmp_path / "PRIVATE", tmp_path / "candidate"
    lost_correction.build(root, candidate)
    return root, candidate


def command(root: Path, candidate: Path) -> tuple[str | Path, ...]:
    return ("-m", "jev_mcp.context_delta", "--root", root, "--preflight", root / "preflight.json",
            "--candidate", candidate, "--allow-case-ids")


def cli(*args: str | Path, status: int = 0) -> None:
    result = subprocess.run([sys.executable, "-B", "-S", *args], cwd=ROOT, capture_output=True, timeout=30)
    assert result.returncode == status, result.stderr
    assert not result.stdout and bool(result.stderr) == (status == 2)
    for marker in (b"PRIVATE", b"wind-03", b"bell-01", b"Quiet.", b"Traceback"):
        assert marker not in result.stderr


def test_demo_and_cli_expose_switches_despite_equal_totals(inputs: tuple[Path, Path], tmp_path: Path) -> None:
    demo, pairs = tmp_path / "demo.jsonl", tmp_path / "pairs.jsonl"
    cli(lost_correction.__file__, "--output", demo)
    cli(*command(*inputs), "--output", pairs)
    assert pairs.read_bytes() == demo.read_bytes()
    if os.name == "posix":
        assert pairs.stat().st_mode & 0o077 == 0
    assert [json.loads(line) for line in pairs.read_bytes().splitlines()] == [
        {"id": "nemo:bell-01", "baseline": "inexact", "candidate": "exact"},
        {"id": "nemo:box-02", "baseline": "exact", "candidate": "exact"},
        {"id": "nemo:wind-03", "baseline": "exact", "candidate": "inexact"},
        {"id": "moonshine:bell-01", "baseline": "inexact", "candidate": "inexact"},
        {"id": "moonshine:box-02", "baseline": "inexact", "candidate": "inexact"},
        {"id": "moonshine:wind-03", "baseline": "inexact", "candidate": "inexact"},
    ]


def test_export_requires_consent_and_new_file(inputs: tuple[Path, Path], tmp_path: Path) -> None:
    args = command(*inputs)
    dest = tmp_path / "PRIVATE.jsonl"
    cli(*args, status=2)
    cli(*args[:-1], "--output", dest, status=2)
    cli(*args, "--allow-case-ids", "--output", dest, status=2)
    cli(*args, "--output", dest, "--output", dest, status=2)
    assert not dest.exists()
    dest.write_bytes(b"keep")
    cli(*args, "--output", dest, status=2)
    assert dest.read_bytes() == b"keep"


def test_drift_or_unusable_replies_prevent_any_export(inputs: tuple[Path, Path], tmp_path: Path) -> None:
    root, candidate = inputs
    dest = tmp_path / "pairs.jsonl"
    args = (*command(*inputs), "--output", dest)
    for name in ("plan.jsonl", "references.jsonl", "nemo-beams.jsonl"):
        path = root / name
        original = path.read_bytes()
        path.write_bytes(b" " + original)
        cli(*args, status=2)
        path.write_bytes(original)
    for directory, decoder, arm in ((root, "nemo", "neutral"), (candidate, "moonshine", "prior")):
        path = directory / f"{decoder}-replies.jsonl"
        original = path.read_bytes()
        rows = [json.loads(line) for line in original.splitlines()]
        row = next(r for r in rows if r["arm"] == arm)
        row["choice_response"] = {"ok": False, "error": "PRIVATE failure"}
        path.write_bytes(b"".join(json.dumps(r).encode() + b"\n" for r in rows))
        cli(*args, status=2)
        path.write_bytes(original)
    assert not dest.exists()


def test_prior_abstention_can_recover_an_exact_top_pick(inputs: tuple[Path, Path], tmp_path: Path) -> None:
    path = inputs[1] / "moonshine-replies.jsonl"
    rows = [json.loads(line) for line in path.read_bytes().splitlines()]
    bell = next(r for r in rows if r["utterance_id"] == "bell-01" and r["arm"] == "prior")
    bell["choice_response"] = next(r["choice_response"] for r in rows if r["utterance_id"] == "wind-03")
    path.write_bytes(b"".join(json.dumps(r).encode() + b"\n" for r in reversed(rows)))
    pairs = tmp_path / "pairs.jsonl"
    cli(*command(*inputs), "--output", pairs)
    outcomes = {row["id"]: row["candidate"] for row in map(json.loads, pairs.read_bytes().splitlines())}
    assert outcomes["moonshine:bell-01"] == "exact"


def test_worse_miss_exports_prior_word_edits_including_fallback(tmp_path: Path) -> None:
    root, candidate = tmp_path / "PRIVATE", tmp_path / "candidate"
    lost_correction.build(root, candidate, worse_miss=True)
    demo, pairs = tmp_path / "demo.jsonl", tmp_path / "pairs.jsonl"
    args = (*command(root, candidate), "--edit-counts", "--output", pairs)
    cli(*args, "--edit-counts", status=2)
    cli(lost_correction.__file__, "--worse-miss", "--worse-miss", "--output", demo, status=2)
    assert not pairs.exists() and not demo.exists()
    cli(*args)
    cli(lost_correction.__file__, "--worse-miss", "--output", demo)
    assert pairs.read_bytes() == demo.read_bytes()
    assert [json.loads(line) for line in pairs.read_bytes().splitlines()] == [
        {"id": "nemo:bell-01", "baseline": "1", "candidate": "2"},
        {"id": "nemo:box-02", "baseline": "0", "candidate": "0"},
        {"id": "nemo:wind-03", "baseline": "2", "candidate": "1"},
        {"id": "moonshine:bell-01", "baseline": "1", "candidate": "1"},
        {"id": "moonshine:box-02", "baseline": "1", "candidate": "1"},
        {"id": "moonshine:wind-03", "baseline": "1", "candidate": "1"},
    ]


@pytest.mark.parametrize("mode", [(), ("--edit-counts",)])
def test_rejects_reused_reply_files_not_identical_bytes(
    inputs: tuple[Path, Path], tmp_path: Path, mode: tuple[str, ...],
) -> None:
    root, candidate = inputs
    dest = tmp_path / "pairs.jsonl"
    options = (*mode, "--output", dest)
    cli(*command(root, root), *options, status=2)
    for name in ("nemo-replies.jsonl", "moonshine-replies.jsonl"):
        path = candidate / name
        path.unlink()
        path.hardlink_to(root / name)
        cli(*command(root, candidate), *options, status=2)
        path.unlink()
        path.write_bytes((root / name).read_bytes())
    assert not dest.exists()
    cli(*command(root, candidate), *options)
    rows = [json.loads(line) for line in dest.read_bytes().splitlines()]
    assert len(rows) == 6 and all(row["baseline"] == row["candidate"] for row in rows)
