"""Resume a fictional, interrupted capture through the offline CLI."""

from __future__ import annotations

import json
import os
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples" / "paired"
DEMO = runpy.run_path(str(DATA / "context_trial_demo.py"))


@pytest.fixture
def replies(tmp_path: Path) -> Path:
    path = tmp_path / "PRIVATE.jsonl"
    DEMO["write_replies"](DEMO["prepare"](tmp_path), path)
    return path


def cli(
    path: Path, *extra: str | Path, score: bool = False, status: int = 0, export: Path = DATA / "moonshine.jsonl",
) -> bytes:
    module = "jev_mcp.context_trial" if score else "jev_mcp.context_resume"
    refs: list[str | Path] = ["--references", DATA / "references.jsonl"] if score else []
    result = subprocess.run(
        [sys.executable, "-B", "-S", "-m", module, "--moonshine", export,
         "--plan", path.parent / "plan.jsonl", "--receipt", path.parent / "receipt.json",
         "--replies", path, *refs, *extra], cwd=ROOT, capture_output=True, timeout=10,
    )
    assert result.returncode == status, result.stderr
    assert bool(result.stderr) == (status == 2)
    if status == 2:
        assert not result.stdout
    for marker in (b"PRIVATE", b"bell-01", b"Quiet.", b"weather station", b"Traceback"):
        assert marker not in result.stdout + result.stderr
    return result.stdout


def test_resume_only_missing_packets_then_score(replies: Path) -> None:
    packets = (replies.parent / "requests.jsonl").read_bytes().splitlines(keepends=True)
    rows = replies.read_bytes().splitlines(keepends=True)
    # One complete pair including a failure, one absent pair, one neutral only.
    failed = json.loads(rows[1])
    failed["choice_response"] = {"ok": False, "error": "PRIVATE failure"}
    replies.write_bytes(rows[4] + json.dumps(failed).encode() + b"\n" + rows[0])
    cli(replies, score=True, status=2)
    missing = replies.parent / "missing.jsonl"
    counts = cli(replies)
    assert json.loads(counts) == {
        "schema": "jev-context-resume/v1", "cases": 3, "complete_pairs": 1, "recorded": 3,
        "recorded_failures": 1, "missing": 3, "missing_neutral": 1, "missing_prior": 2,
    }
    assert cli(replies, "--missing", missing, "--allow-raw-text") == counts
    assert missing.read_bytes() == packets[2] + packets[3] + packets[5]
    if os.name == "posix":
        assert missing.stat().st_mode & 0o077 == 0

    rest = replies.parent / "rest.jsonl"
    DEMO["write_replies"](missing, rest)
    replies.write_bytes(replies.read_bytes() + rest.read_bytes())
    empty = replies.parent / "empty.jsonl"
    done = json.loads(cli(replies, "--missing", empty, "--allow-raw-text"))
    assert done["complete_pairs"] == 3 and done["missing"] == 0 and empty.read_bytes() == b""
    assert json.loads(cli(replies, score=True))["prior"]["coverage"]["completed_application_failure"] == 1


def test_empty_capture_needs_consent_and_a_new_destination(replies: Path) -> None:
    replies.write_bytes(b"")
    dest = replies.parent / "missing.jsonl"
    cli(replies, "--missing", dest, status=2)
    cli(replies, "--allow-raw-text", status=2)
    cli(replies, "--references", DATA / "references.jsonl", status=2)
    assert not dest.exists()
    flags = ("--missing", dest, "--allow-raw-text")
    assert json.loads(cli(replies, *flags))["missing"] == 6
    assert dest.read_bytes() == (replies.parent / "requests.jsonl").read_bytes()
    dest.write_bytes(b"keep")
    cli(replies, *flags, status=2)
    assert dest.read_bytes() == b"keep"


def test_invalid_partial_capture_never_exports(replies: Path) -> None:
    dest = replies.parent / "missing.jsonl"
    first, second, *_ = replies.read_bytes().splitlines(keepends=True)
    row = json.loads(second)
    for bad in (b"\n", first * 2, first + b"\n", first + b'{"PRIVATE":',
                first + json.dumps(dict(row, packet_sha256="0" * 64)).encode(),
                first + json.dumps(dict(row, choice_response={"ok": False})).encode()):
        replies.write_bytes(bad)
        cli(replies, "--missing", dest, "--allow-raw-text", status=2)
        assert not dest.exists()
    replies.write_bytes(b"")
    plan = replies.parent / "plan.jsonl"
    plan.write_bytes(plan.read_bytes().replace(b"8000", b"7999"))
    cli(replies, "--missing", dest, "--allow-raw-text", status=2)
    assert not dest.exists()


@pytest.mark.parametrize(("error_size", "width"), [(3000, 0), (1, 6500)], ids=["neutral-replay", "combined-jsonl"])
def test_reserve_space_for_missing_replies(tmp_path: Path, error_size: int, width: int) -> None:
    export, plan, packets = (tmp_path / name for name in ("export.jsonl", "plan.jsonl", "packets.jsonl"))
    source = json.loads((DATA / "moonshine.jsonl").read_bytes().splitlines()[0])
    with export.open("wb") as beams, plan.open("wb") as plans:
        for i in range(128):
            key = f"z{i:03}"
            beams.write(json.dumps(dict(source, utterance_id=key)).encode() + b"\n")
            row = {"utterance_id": key, "prior_context": "Snow.", "acoustic_scores": [8000, 7900]}
            plans.write(json.dumps(row).encode() + b"\n")
    receipt = DEMO["run"]("context_prepare", "--moonshine", export, "--plan", plan,
                          "--requests", packets, "--allow-raw-text")
    (tmp_path / "receipt.json").write_bytes(receipt)
    path, dest = tmp_path / "replies.jsonl", tmp_path / "missing.jsonl"
    DEMO["write_replies"](packets, path)
    # Large failures consume neutral replay space; whitespace consumes only the reply file budget.
    lines: list[bytes] = []
    for raw in path.read_bytes().splitlines()[:160:2]:
        reply = json.loads(raw)
        reply["choice_response"] = {"ok": False, "error": "x" * error_size}
        lines.append(json.dumps(reply).encode().ljust(width) + b"\n")
    path.write_bytes(b"".join(lines[:72]))
    assert json.loads(cli(path, export=export))["recorded"] == 72
    path.write_bytes(b"".join(lines))
    assert path.stat().st_size < 512 * 1024
    cli(path, "--missing", dest, "--allow-raw-text", export=export, status=2)
    assert not dest.exists()
