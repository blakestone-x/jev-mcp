"""Replay synthetic joint-decoder Choices through the offline entry points."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples/paired"
REFS = ("--references", DATA / "references.jsonl")


def cli(*args: str | Path, status: int = 0) -> bytes:
    result = subprocess.run([sys.executable, "-B", "-S", *args], capture_output=True, timeout=30, cwd=ROOT)
    assert result.returncode == status, result.stderr
    assert bool(result.stderr) == (status == 2)
    if status == 2:
        assert not result.stdout
    for raw in (b"PRIVATE", b"bell-01", b"Quiet.", b"Morning bell.", b"Traceback"):
        assert raw not in result.stdout + result.stderr
    return result.stdout


def test_demo_shared_text_can_help_or_hurt() -> None:
    original = {
        "schema": "jev-joint-choice/v1", "clips": 3, "reference_words": 6, "primary_edits": 2,
        "always_edits": 1, "gated_edits": 0, "always_requests": 3, "gated_requests": 1,
        "unique_shared": 2, "shared_wrong": 0, "gated_helped": 2, "gated_hurt": 0,
        "always_helped": 1, "always_hurt": 0,
    }
    assert json.loads(cli(DATA / "joint_demo.py")) == {
        "original": original, "stress": dict(original, gated_edits=1, shared_wrong=1, gated_hurt=1),
    }


def test_export_consent_exact_join_and_no_overwrite(tmp_path: Path) -> None:
    context, out = tmp_path / "PRIVATE", tmp_path / "requests"
    args = ("-m", "jev_mcp.joint_choice", "--moonshine", DATA / "moonshine.jsonl",
            "--nemo", DATA / "nemo.jsonl", "--context", context, "--requests", out)
    rows = [json.dumps({"utterance_id": key, "prior_context": "PRIVATE"}).encode()
            for key in ("box-02", "wind-03", "bell-01")]
    for invalid in (rows[:-1], [*rows, rows[0]]):
        context.write_bytes(b"\n".join(invalid))
        cli(*args, "--allow-raw-text", status=2)
    context.write_bytes(b"\n".join(rows))
    cli(*args, status=2)
    cli(*args, "--allow-raw-text", *REFS, status=2)
    assert not out.exists()
    cli(*args, "--allow-raw-text")
    if os.name == "posix":
        assert out.stat().st_mode & 0o077 == 0
    out.write_bytes(b"keep")
    cli(*args, "--allow-raw-text", status=2)
    assert out.read_bytes() == b"keep"


def test_agreement_changes_request_identity_even_with_identical_union(tmp_path: Path) -> None:
    context, nemo, replies = (tmp_path / name for name in ("context", "nemo", "replies"))
    args = ("-m", "jev_mcp.joint_choice", "--moonshine", DATA / "moonshine.jsonl", "--nemo", nemo, "--context", context)
    score = (*args, "--replies", replies, *REFS)
    sources = [json.loads(line) for line in (DATA / "nemo.jsonl").read_bytes().splitlines()]
    context.write_bytes(b"".join(json.dumps({"utterance_id": r["utterance_id"], "prior_context": "PRIVATE"}).encode()
                                 + b"\n" for r in sources))
    for matches in (1, 2):
        if matches == 2:
            next(r for r in sources if r["utterance_id"] == "bell-01")["beams"].append(["Ringing bell.", -4])
        nemo.write_bytes(b"\n".join(json.dumps(r).encode() for r in sources))
        path = tmp_path / f"packets-{matches}"
        cli(*args, "--requests", path, "--allow-raw-text")
        packets = [json.loads(line) for line in path.read_bytes().splitlines()]
        bell = next(p for p in packets if p["utterance_id"] == "bell-01")
        assert set(bell) == {"utterance_id", "request_id", "arguments"}
        criteria = bell["arguments"]["questions"]["context_fit"]["criteria"]
        assert [criteria[k] for k in ("h1", "h2", "h3")] == ["Morning bell.", "Ringing bell.", "Evening bell."]
        assert set(criteria) == {"h1", "h2", "h3", "abstain"}
        if matches == 2:
            cli(*score, status=2)  # Same visible candidates, but yesterday's shortcut no longer applies.
        for packet in packets:
            offered = packet.pop("arguments")["questions"]["context_fit"]["criteria"]
            packet["response"] = {"ok": True, "answers": {"context_fit": {
                "type": "choice", "choice": "h2", "confidence": 1.0,
                "probabilities": {k: float(k == "h2") for k in offered},
            }}}
        replies.write_bytes(b"\n".join(json.dumps(p).encode() for p in reversed(packets)))
        report = json.loads(cli(*score))
        assert (report["gated_requests"], report["gated_hurt"]) == (matches, matches - 1)
    bell["response"]["answers"]["context_fit"]["probabilities"] = {"h2": 1.0}
    replies.write_bytes(b"\n".join(json.dumps(p).encode() for p in packets))
    cli(*score, status=2)
    bell["response"] = {"ok": False, "error": "PRIVATE"}
    replies.write_bytes(b"\n".join(json.dumps(p).encode() for p in packets))
    cli(*score, status=2)
