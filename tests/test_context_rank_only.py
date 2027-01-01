"""Rank-only removes the acoustic veto, not the context checks or receipt binding."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from examples.paired import context_trial_demo as demo

SOURCE = ("--moonshine", demo.HERE / "moonshine.jsonl")


def cli(*args: str | Path, status: int = 0) -> bytes:
    result = subprocess.run(
        [sys.executable, "-B", "-S", *args], cwd=demo.HERE.parents[1], capture_output=True, timeout=30,
    )
    assert result.returncode == status, result.stderr
    assert bool(result.stderr) == (status == 2)
    if status:
        assert not result.stdout
    return result.stdout


def test_demo_marks_trial_review_and_html() -> None:
    args = (demo.__file__, "--rank-only")
    trial = json.loads(cli(*args))
    review = json.loads(cli(*args, "--review"))
    assert review["trial"] == trial
    assert review["guard_mode"] == trial["guard_mode"] == "rank_only"
    for options in ((), ("--review",)):
        html = cli(*args, *options, "--html").decode()
        assert "Rank-only" in html and "Acoustic guard (off)" in html
        assert "candidate lists and acoustic scores" not in html
    for conflict in ("--resume", "--permute", "--rank-only"):
        cli(*args, conflict, status=2)


def test_explicit_mode_is_not_inferred_from_identical_zero_packets(tmp_path: Path) -> None:
    packets, replies = tmp_path / "requests.jsonl", tmp_path / "replies.jsonl"
    demo.freeze(tmp_path, "--requests", packets, "--allow-raw-text", rank_only=True)
    plan, receipt = tmp_path / "plan.jsonl", tmp_path / "receipt.json"
    saved = json.loads(receipt.read_bytes())
    assert saved["guard_mode"] == "rank_only"
    for line in packets.read_bytes().splitlines():
        candidates = json.loads(line)["observation"]["candidates"]
        assert [item["acoustic_score"] for item in candidates] == [0, 0]
    demo.write_replies(packets, replies, limit=1)
    inputs = (*SOURCE, "--plan", plan)
    resume = ("-m", "jev_mcp.context_resume", *inputs, "--receipt", receipt, "--replies", replies)
    progress = json.loads(cli(*resume))
    assert progress["guard_mode"] == "rank_only" and progress["missing"] == 5

    original = plan.read_bytes()
    marker = b'"guard_mode": "rank_only"'
    zeros = b'"acoustic_scores": [0, 0]'
    prepare = ("-m", "jev_mcp.context_prepare", *inputs)
    for replacement in (zeros, marker + b", " + zeros, b'"guard_mode": "unknown"'):
        plan.write_bytes(original.replace(marker, replacement, 1))
        cli(*prepare, status=2)
    plan.write_bytes(original.replace(marker, zeros))
    legacy = cli(*prepare)
    assert "guard_mode" not in json.loads(legacy)
    assert json.loads(legacy)["requests_sha256"] == saved["requests_sha256"]
    cli(*resume, status=2)
    plan.write_bytes(original)
    receipt.write_bytes(legacy)
    cli(*resume, status=2)


def test_rank_only_manifest_requires_receipt_and_still_checks_confidence(tmp_path: Path) -> None:
    demo.fixtures(tmp_path)
    plan = tmp_path / "plan.jsonl"
    receipt = tmp_path / "receipt.json"
    inputs = (*SOURCE, "--plan", plan)
    args = ("-m", "jev_mcp.context_trial", *inputs, "--references", demo.HERE / "references.jsonl",
            "--neutral", tmp_path / "neutral.json", "--prior", tmp_path / "prior.json")
    original = plan.read_bytes()
    for rank_only in (False, True):
        field = b'"guard_mode": "rank_only"' if rank_only else b'"acoustic_scores": [8000, 6000]'
        plan.write_bytes(original.replace(b'"acoustic_scores": [8000, 7800]', field))
        receipt.write_bytes(cli("-m", "jev_mcp.context_prepare", *inputs))
        for path in tmp_path.glob("*-obs.json"):
            obs = json.loads(path.read_bytes())
            for item, value in zip(obs["candidates"], [0, 0] if rank_only else [8000, 6000], strict=True):
                item["acoustic_score"] = value
            path.write_bytes(json.dumps(obs).encode())
        prior = json.loads(cli(*args, "--receipt", receipt))["prior"]
        assert prior["coverage"]["acoustic_guard"] == (0 if rank_only else 2)
        assert prior["coverage"]["selected"] == (2 if rank_only else 0)
    cli(*args, status=2)
    reply = tmp_path / "prior-wind-03-reply.json"
    response = json.loads(reply.read_bytes())
    response["answers"]["context_fit"]["confidence"] = 0.1
    reply.write_bytes(json.dumps(response).encode())
    prior = json.loads(cli(*args, "--receipt", receipt))["prior"]
    assert prior["coverage"]["context_weak"] == 1 and prior["with_top1_fallback"]["edits"] == 3
