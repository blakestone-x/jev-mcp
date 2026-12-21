"""Exercise exact source dependency impact and the real offline Jev Choice wire."""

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
DEMO = ROOT / "examples" / "source-correction"
CASE = DEMO / "fictional.json"
BEFORE = DEMO / "scripted-before.json"
AFTER = DEMO / "scripted-after.json"


def cli(case: Path, *args: str | Path) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([sys.executable, "-BS", "-m", "jev_mcp.handoff_revision", case, *args],
                          cwd=ROOT, capture_output=True, timeout=10)


def load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_bytes())


def write(path: Path, value: object) -> Path:
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def replay(before: Path = BEFORE, after: Path = AFTER, *, case: Path = CASE) -> subprocess.CompletedProcess[bytes]:
    return cli(case, "--before-pairing", before, "--after-pairing", after)


def test_actual_review_keeps_stable_advice_from_concealing_source_correction() -> None:
    result = replay()
    assert (result.returncode, result.stderr) == (0, b"")
    report = json.loads(result.stdout)
    assert (report["schema"], report["mode"]) == ("jev-handoff-revision-review/v1", "shadow_only")
    assert report["counts"] == {"source_changed": 1, "advice_changed": 1, "no_recorded_change": 1}
    assert report["handoffs"] == [
        {"id": "storage-slip", "before_choice": "stage_proof", "after_choice": "stage_proof",
         "changed_sources": [], "review_reason": "no_recorded_change", "human_recheck_required": False},
        {"id": "wall-label", "before_choice": "stage_proof", "after_choice": "stage_proof",
         "changed_sources": ["board-width"], "review_reason": "source_changed", "human_recheck_required": True},
        {"id": "welcome-card", "before_choice": "abstain", "after_choice": "inspect_source",
         "changed_sources": [], "review_reason": "advice_changed", "human_recheck_required": True},
    ]
    assert all(value not in result.stdout for value in (b"32 cm", b"28 cm", b"review tray", b"notes are incomplete"))


def test_offered_requests_change_only_for_the_declared_dependent_handoff() -> None:
    before_args, after_args = (cli(CASE, "--request", side) for side in ("before", "after"))
    assert before_args.returncode == after_args.returncode == 0
    before, after = json.loads(before_args.stdout), json.loads(after_args.stdout)
    assert before == load(BEFORE)["requests"]
    assert after == load(AFTER)["requests"]
    assert before["storage-slip"] == after["storage-slip"]
    assert before["welcome-card"] == after["welcome-card"]
    assert before["wall-label"]["questions"] == after["wall-label"]["questions"]
    assert before["wall-label"]["state"]["sources"]["board-width"].endswith("32 cm.")
    assert after["wall-label"]["state"]["sources"]["board-width"].endswith("28 cm.")
    assert set(after["wall-label"]["state"]["sources"]) == {"board-width", "label-sheet"}
    assert set(after["storage-slip"]["state"]["sources"]) == {"storage-slip"}


def test_refuses_unavailable_dependency_or_incomparable_saved_responses(tmp_path: Path) -> None:
    for edit in ("unknown", "missing", "different"):
        corrected = load(CASE)
        if edit == "unknown":
            corrected["handoffs"][0]["reads"].append("private-source")
        elif edit == "missing":
            del corrected["sources"][0]["after"]
        else:
            corrected["sources"][0]["after"] = "PRIVATE revised source."
        ignored = replay(case=write(tmp_path / "changed.json", corrected))
        assert (ignored.returncode, ignored.stdout) == (2, b"")
        assert b"PRIVATE" not in ignored.stderr and b"private-source" not in ignored.stderr
    assert b"saved request arguments differ" in ignored.stderr
    for edit in ("missing", "unoffered", "unavailable", "contradictory", "type", "revision", "request"):
        packet = load(AFTER)
        if edit == "missing":
            del packet["replies"]["wall-label"]
        elif edit == "unoffered":
            packet["replies"]["wall-label"]["answers"]["handoff"]["choice"] = "PRIVATE"
        elif edit == "unavailable":
            packet["replies"]["wall-label"] = {"ok": False, "error": "PRIVATE"}
        elif edit == "contradictory":
            packet["replies"]["wall-label"]["error"] = "PRIVATE"
        elif edit == "type":
            packet["replies"]["wall-label"]["answers"]["handoff"]["type"] = "noul"
        elif edit == "revision":
            packet["revision"] = "before"
        else:
            packet["requests"]["wall-label"]["state"]["sources"]["welcome-notes"] = "PRIVATE"
        result = replay(after=write(tmp_path / "invalid.json", packet))
        assert (result.returncode, result.stdout) == (2, b"")
        assert b"PRIVATE" not in result.stderr


def test_actual_choice_transport_can_feed_both_saved_pairings(tmp_path: Path) -> None:
    async def check() -> None:
        env = dict(os.environ)
        env.pop("TYPESAFE_API_KEY", None)
        launch = """
import json
import httpx2
from typesafe_sdk import RetryPolicy, TypeSafeClient
from jev_mcp import server
from jev_mcp.__main__ import main
from jev_mcp.client import JevClient

def mock(request):
    assert request.url.host == "jev-offline.invalid"
    payload = json.loads(request.content)
    assert set(payload["questions"]) == {"handoff"}
    offered = payload["questions"]["handoff"]
    assert offered["type"] == "choice"
    assert set(offered["criteria"]) == {"stage_proof", "inspect_source", "abstain"}
    sources = set(payload["state"]["sources"])
    assert sources in ({"label-sheet", "board-width"}, {"storage-slip"}, {"welcome-notes"})
    global welcome
    if sources == {"welcome-notes"}:
        choice = "abstain" if welcome == 0 else "inspect_source"
        welcome += 1
    else:
        choice = "stage_proof"
    return httpx2.Response(200, json={"model":"fictional",
        "answers":{"handoff":{"type":"choice","choice":choice,"probabilities":{choice:0.9},"confidence":0.9}},
        "usage":{"input_tokens":2,"output_tokens":0}})

welcome = 0
with httpx2.Client(transport=httpx2.MockTransport(mock), trust_env=False) as http, TypeSafeClient(
        api_key="fictional-only", base_url="https://jev-offline.invalid",
        retry=RetryPolicy(max_retries=0), http_client=http) as sdk:
    gateway = JevClient(client=sdk)
    server.get_client = lambda: gateway
    main()
"""
        params = StdioServerParameters(command=sys.executable, args=["-B", "-c", launch], cwd=str(ROOT), env=env)
        captures: list[Path] = []
        async with stdio_client(params) as (reader, writer):
            session = ClientSession(reader, writer)
            async with session:
                await session.initialize()
                for side in ("before", "after"):
                    request = cli(CASE, "--request", side)
                    assert request.returncode == 0
                    arguments: dict[str, dict[str, Any]] = json.loads(request.stdout)
                    replies: dict[str, object] = {}
                    for key, args in arguments.items():
                        saved = await session.call_tool("jev_ask", args)
                        assert not saved.is_error and saved.structured_content
                        assert saved.structured_content["ok"] is True
                        replies[key] = saved.structured_content
                    captures.append(write(tmp_path / f"{side}.json", {
                        "schema": "jev-handoff-revision-pairing/v1",
                        "revision": side, "requests": arguments, "replies": replies,
                    }))
        assert len(captures) == 2
        replayed = replay(captures[0], captures[1])
        assert (replayed.returncode, replayed.stdout, replayed.stderr) == (0, replay().stdout, b"")

    asyncio.run(check())
