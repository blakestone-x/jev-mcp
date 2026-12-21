"""Test the offline transfer CLI, then submit its synthetic args through mock stdio."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "transfer-continuity"
TRACE = DEMO / "fictional.json"
SWAPPED = DEMO / "swapped-origin.json"


def _cli(path: Path, *args: str | Path) -> subprocess.CompletedProcess[bytes]:
    cmd = [sys.executable, "-B", "-S", "-m", "jev_mcp.transfer_continuity", path, *args]
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=10, check=False)


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_bytes())


def _write(path: Path, data: object) -> Path:
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _report(proc: subprocess.CompletedProcess[bytes]) -> dict[str, Any]:
    assert (proc.returncode, proc.stderr) == (0, b"")
    return json.loads(proc.stdout)


def test_identical_flat_transcripts_have_different_scoped_choice_evidence(tmp_path: Path) -> None:
    flat = [[e["text"] for e in _load(path)["events"] if e.get("final")] for path in (TRACE, SWAPPED)]
    assert flat[0] == flat[1]
    assert flat[0][-1] == "Where can I get a gallery map?"
    for index, (trace, offset, expected) in enumerate((
        (TRACE, 9, "Where can I get a gallery map?"),
        (SWAPPED, 8, "What time does the paper workshop start?"),
    )):
        out = tmp_path / f"prep-{index}.json"
        proc = _cli(trace, "--request-output", out, "--allow-raw-text")
        report = _report(proc)
        assert proc.stdout == _cli(trace).stdout
        assert report["prior_evidence"] == [{"leg": "front-desk", "seq": 1, "offset": 3}]
        assert report["current_evidence"] == [{"leg": "gallery", "seq": 1, "offset": offset}]
        assert report["ignored"] == {
            "unrelated_events": 2, "tentative_segments": 1, "late_sealed_segments": 1, "duplicate_finals": 1,
        }
        assert all(text.encode() not in proc.stdout for text in flat[0])
        artifact = _load(out)
        assert report == artifact["evidence"]
        args = artifact["arguments"]
        assert args["state"] == {"finalized_current_leg": [{"seq": 1, "text": expected}]}
        assert list(args["questions"]["resource"]["criteria"]) == ["gallery_map", "workshop_info", "abstain"]
        if sys.platform != "win32":
            assert out.stat().st_mode & 0o777 == 0o600


def test_tentative_only_new_leg_cannot_resurrect_sealed_or_unrelated_text(tmp_path: Path) -> None:
    trace = _load(TRACE)
    trace["events"].pop()
    trace["through_offset"] -= 1
    out = tmp_path / "no-evidence.json"
    proc = _cli(_write(tmp_path / "shortened.json", trace), "--request-output", out, "--allow-raw-text")
    report = _report(proc)
    assert report["active_leg"] == "gallery"
    assert report["prior_evidence"] == [{"leg": "front-desk", "seq": 1, "offset": 3}]
    assert report["current_evidence"] == []
    assert report["request_status"] == "waiting_for_current_final"
    assert _load(out)["arguments"] is None


def test_pretransfer_checkpoint_has_evidence_but_no_jev_arguments(tmp_path: Path) -> None:
    trace = _load(TRACE)
    trace["events"] = trace["events"][:4]
    trace["through_offset"] = 4
    out = tmp_path / "before-transfer.json"
    proc = _cli(_write(tmp_path / "initial.json", trace), "--request-output", out, "--allow-raw-text")
    report = _report(proc)
    assert report["current_evidence"] == [{"leg": "front-desk", "seq": 1, "offset": 3}]
    assert report["request_status"] == "no_transfer"
    assert _load(out)["arguments"] is None


def test_second_cutover_keeps_history_and_resets_segment_sequence(tmp_path: Path) -> None:
    trace = _load(TRACE)
    trace["events"].extend([
        {"offset": 10, "kind": "transfer", "call": "amber", "from_leg": "gallery", "to_leg": "museum-shop"},
        {"offset": 11, "kind": "segment", "call": "amber", "leg": "gallery",
         "seq": 1, "final": True, "text": "Late correction does not rewrite sealed evidence."},
        {"offset": 12, "kind": "segment", "call": "amber", "leg": "museum-shop",
         "seq": 1, "final": True, "text": "Where is the workshop calendar?"},
    ])
    trace["through_offset"] = 12
    report = _report(_cli(_write(tmp_path / "second.json", trace)))
    assert [item["offset"] for item in report["transfers"]] == [5, 10]
    assert [item["offset"] for item in report["prior_evidence"]] == [3, 9]
    assert report["current_evidence"] == [{"leg": "museum-shop", "seq": 1, "offset": 12}]
    assert report["ignored"]["late_sealed_segments"] == 2


def test_ambiguous_or_incomplete_trace_never_creates_an_artifact(tmp_path: Path) -> None:
    for index, (event_index, updates) in enumerate((
        (4, {"from_leg": "wrong-leg"}),
        (4, {"to_leg": "front-desk"}),
        (3, {"text": "private-marker-conflicting-final"}),
        (8, {"seq": 2}),
        (8, {"seq": True}),
        (8, {"leg": "undeclared-consult"}),
        (7, {"offset": 9}),
        (6, {"final": "false"}),
        (8, {"new_extra_field": True}),
    )):
        trace = _load(TRACE)
        trace["events"][event_index].update(updates)
        out = tmp_path / f"result-{index}.json"
        path = _write(tmp_path / f"trace-{index}.json", trace)
        proc = _cli(path, "--request-output", out, "--allow-raw-text")
        assert (proc.returncode, proc.stdout) == (2, b"")
        assert b"private-marker" not in proc.stderr
        assert not out.exists()
    trace = _load(TRACE)
    trace["through_offset"] += 1
    wrong_cut = _cli(_write(tmp_path / "wrong-cut.json", trace))
    assert (wrong_cut.returncode, wrong_cut.stdout) == (2, b"")


def test_request_is_opt_in_and_exclusive(tmp_path: Path) -> None:
    out = tmp_path / "request.json"
    denied = _cli(TRACE, "--request-output", out)
    assert (denied.returncode, denied.stdout) == (2, b"")
    assert not out.exists()
    out.write_bytes(b"do not replace")
    duplicate = _cli(TRACE, "--request-output", out, "--allow-raw-text")
    assert (duplicate.returncode, duplicate.stdout) == (2, b"")
    assert out.read_bytes() == b"do not replace"


def test_museum_choice_uses_the_actual_offline_jev_ask_boundary(tmp_path: Path) -> None:
    request = tmp_path / "ask.json"
    _report(_cli(TRACE, "--request-output", request, "--allow-raw-text"))

    async def check() -> None:
        args: dict[str, Any] = _load(request)["arguments"]
        env = dict(os.environ)
        env.pop("TYPESAFE_API_KEY", None)
        launch = """
import json
import httpx2
from typesafe_sdk import RetryPolicy, TypeSafeClient
from jev_mcp import server
from jev_mcp.__main__ import main
from jev_mcp.client import JevClient

def transport(request):
    assert request.url.host == "jev-offline.invalid"
    body = json.loads(request.content)
    assert body["state"] == {"finalized_current_leg": [{"seq": 1, "text": "Where can I get a gallery map?"}]}
    assert list(body["questions"]["resource"]["criteria"]) == ["gallery_map", "workshop_info", "abstain"]
    return httpx2.Response(200, json={"model":"fictional",
        "answers":{"resource":{"type":"choice", "choice":"abstain", "confidence":1, "probabilities":{"abstain":1}}},
        "usage":{"input_tokens":1,"output_tokens":0}})

with httpx2.Client(transport=httpx2.MockTransport(transport), trust_env=False) as http, TypeSafeClient(
        api_key="fictional-only", base_url="https://jev-offline.invalid",
        retry=RetryPolicy(max_retries=0), http_client=http) as sdk:
    gateway = JevClient(client=sdk)
    server.get_client = lambda: gateway
    main()
"""
        cfg = StdioServerParameters(command=sys.executable, args=["-B", "-c", launch], cwd=str(ROOT), env=env)
        async with stdio_client(cfg) as (reader, writer):
            session = ClientSession(reader, writer)
            async with session:
                await session.initialize()
                reply = await session.call_tool("jev_ask", args)
                assert not reply.is_error and reply.structured_content
                assert reply.structured_content["answers"]["resource"]["choice"] == "abstain"
                pairing = _write(tmp_path / "saved.json", {
                    "schema": "jev-transfer-continuity-pairing/v1", "trace": _load(TRACE),
                    "request": _load(request), "reply": reply.structured_content,
                })
                review = _report(_cli(TRACE, "--review", pairing))
                assert review["advisory"] == {"status": "abstained", "resource": None}

    asyncio.run(check())
