"""Exercise NeMo context capture without manufacturing decisions for singletons."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, patch

import pytest
from mcp import ClientSession

from examples.paired import context_trial_demo as demo
from jev_mcp import _context_trial
from jev_mcp.context_capture import iter_mcp_replies, iter_replies

NEMO = demo.HERE / "nemo.jsonl"
REFS = demo.HERE / "references.jsonl"


def cli(command: str, export: Path, plan: Path, *args: str | Path, status: int = 0) -> bytes:
    result = subprocess.run(
        [sys.executable, "-B", "-S", "-m", f"jev_mcp.context_{command}", "--nemo", export, "--plan", plan, *args],
        cwd=demo.HERE.parents[1], capture_output=True, timeout=10,
    )
    assert result.returncode == status, result.stderr
    if status:
        assert result.stderr and not result.stdout
    for marker in (b"PRIVATE", b"box-02", b"Evening bell", b"MANIFEST_COPY", b"Traceback"):
        assert marker not in result.stdout + result.stderr
    return result.stdout


def test_singleton_counts_in_wer_not_in_replies(tmp_path: Path) -> None:
    export, plan, receipt, replies = (tmp_path / name for name in ("nemo", "plan", "receipt", "replies"))
    export.write_bytes(NEMO.read_bytes().replace(b"Open blue box.", b"Open PRIVATE box."))
    with plan.open("wb") as stream:
        for key, context in demo.PRIORS.items():
            scores = [8000] if key == "box-02" else [8000, 7800]
            row = {"utterance_id": key, "prior_context": context, "acoustic_scores": scores}
            stream.write(json.dumps(row).encode() + b"\n")
    receipt.write_bytes(cli("prepare", export, plan))
    saved, packets = _context_trial.prepare(export, plan, adapter="nemo")
    assert saved == json.loads(receipt.read_bytes())
    assert len(packets) == 4 and all(p["utterance_id"] != "box-02" for p in packets)
    replies.touch()
    rows = list(iter_replies(export, plan, replies, receipt=receipt, ask=demo.scripted_ask,
                             adapter="nemo", allow_raw_text=True))
    inputs = ("--receipt", receipt, "--replies", replies)
    replies.write_bytes(b"".join(rows[:2]))
    progress = json.loads(cli("resume", export, plan, *inputs))
    assert progress["complete_pairs"] == 1 and progress["missing"] == 2

    async def finish() -> list[bytes]:
        answers = [json.loads(r)["choice_response"] for r in rows[2:]]
        tool = AsyncMock(side_effect=[SimpleNamespace(is_error=False, structured_content=a) for a in answers])
        session = cast(ClientSession, SimpleNamespace(call_tool=tool))
        return [r async for r in iter_mcp_replies(export, plan, replies, receipt=receipt, session=session,
                                                  adapter="nemo", allow_raw_text=True)]

    assert asyncio.run(finish()) == rows[2:]
    replies.write_bytes(b"".join(rows))
    trial = json.loads(cli("trial", export, plan, *inputs, "--references", REFS))
    for report in (saved, progress, trial):
        assert report["adapter"] == "nemo" and report["cases"] == 3 and report["singletons"] == 1
    assert trial["top1"] == trial["neutral"]["with_top1_fallback"] == {"edits": 3, "reference_words": 6, "wer": 0.5}
    assert trial["prior"]["with_top1_fallback"]["edits"] == 1
    assert trial["paired"] == {"prior_better": 2, "neutral_better": 0, "tied": 1}
    assert trial["neutral"]["coverage"]["explicit_abstain"] == 2
    assert trial["prior"]["coverage"]["selected"] == 2 and trial["prior"]["coverage"]["explicit_abstain"] == 0
    with pytest.raises(ValueError, match="multiple candidates"):
        _context_trial.compare_replies(export, plan, REFS, replies, receipt=receipt, adapter="nemo",
                                       reviews=(plan, plan))
    original = plan.read_bytes()
    plan.write_bytes(original.replace(b"[8000]", b"[8000, 7800]"))
    cli("prepare", export, plan, status=2)
    plan.write_bytes(original)
    export.write_bytes(NEMO.read_bytes())
    cli("trial", export, plan, *inputs, "--references", REFS, status=2)


def test_rank_only_manifest_uses_only_eligible_cases(tmp_path: Path) -> None:
    packets, plan = tmp_path / "packets", tmp_path / "plan.jsonl"
    demo.freeze(tmp_path, "--requests", packets, "--allow-raw-text", adapter="nemo")
    with patch.object(demo, "prepare", return_value=packets):
        demo.fixtures(tmp_path)
    arms = ("--neutral", tmp_path / "neutral.json", "--prior", tmp_path / "prior.json")
    cli("trial", NEMO, plan, *arms, "--references", REFS, status=2)
    args = (*arms, "--receipt", tmp_path / "receipt.json")
    trial = json.loads(cli("trial", NEMO, plan, *args, "--references", REFS))
    assert trial["guard_mode"] == "rank_only" and trial["prior"]["with_top1_fallback"]["edits"] == 0
    incomplete = tmp_path / "refs"
    incomplete.write_bytes(b"\n".join(line for line in REFS.read_bytes().splitlines() if b"box-02" not in line))
    cli("trial", NEMO, plan, *args, "--references", incomplete, status=2)


def test_invalid_cohorts_fail_before_packet_export(tmp_path: Path) -> None:
    plan, export, packets = tmp_path / "plan.jsonl", tmp_path / "export", tmp_path / "packets"
    demo.freeze(tmp_path, adapter="nemo")
    raw = NEMO.read_bytes()
    rows = [json.loads(line) for line in raw.splitlines()]
    for row in rows:
        row["beams"] = row["beams"][:1]
    singles = b"".join(json.dumps(row).encode() + b"\n" for row in rows)
    rows[0]["beams"] *= 9
    nine = b"".join(json.dumps(row).encode() + b"\n" for row in rows)
    for invalid in (singles, nine, raw.replace(b"Open blue box.", b" "), raw.replace(b"Morning bell.", b"")):
        export.write_bytes(invalid)
        cli("prepare", export, plan, "--requests", packets, "--allow-raw-text", status=2)
        assert not packets.exists()
    cli("prepare", NEMO, plan, "--moonshine", demo.HERE / "moonshine.jsonl", status=2)
    plan.write_bytes(b"\n".join(line for line in plan.read_bytes().splitlines() if b"box-02" not in line))
    cli("prepare", NEMO, plan, status=2)
