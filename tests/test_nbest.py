"""The decoder-adapter contract, offline replay, and actual stdio Choice boundary."""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import cast

import pytest
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from jev_mcp.nbest import Observation

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "examples" / "nbest"


def fixture(name: str = "close") -> dict[str, object]:
    return cast(dict[str, object], json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8")))


def test_request_is_closed_and_keeps_acoustic_scores_local() -> None:
    data = fixture()
    observation = Observation.parse(data["observation"])
    request = observation.choice_request()
    assert set(request["questions"]["context_fit"]["criteria"]) == {"h1", "h2", "abstain"}
    assert "acoustic_score" not in json.dumps(request)
    assert observation.decide(data["choice_response"]) == {
        "schema": "jev-nbest/v1", "decision": "selected", "reason": "context_override",
        "selected_id": "h2", "acoustic_top_id": "h1", "context_choice_id": "h2", "acoustic_gap": 350,
    }


@pytest.mark.parametrize(("name", "code", "reason"), [
    ("close", 0, "context_override"), ("guarded", 1, "acoustic_guard"), ("unclear", 1, "context_abstains"),
])
def test_replay_entry_point(name: str, code: int, reason: str) -> None:
    command = [sys.executable, "-m", "jev_mcp.nbest", str(FIXTURES / f"{name}.json")]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=10)
    assert result.returncode == code, result.stderr
    assert result.stderr == ""
    assert json.loads(result.stdout)["reason"] == reason
    assert "Point to" not in result.stdout and "Planetarium" not in result.stdout
    again = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=10)
    assert (again.returncode, again.stdout, again.stderr) == (result.returncode, result.stdout, result.stderr)


def test_browser_demo_data_matches_every_replay_cli_export() -> None:
    page = (FIXTURES / "inspector.html").read_text(encoding="utf-8")
    blocks = re.findall(r'<script id="sample-exports" type="application/json">(.*?)</script>', page, re.S)
    assert len(blocks) == 1
    names = re.findall(r'<button[^>]* data-receipt="([^"]+)"', page)
    assert len(names) == len(set(names))
    expected: dict[str, object] = {}
    for path in sorted(FIXTURES.glob("*.json")):
        command = [sys.executable, "-m", "jev_mcp.nbest", str(path)]
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=10)
        assert result.returncode in (0, 1) and result.stderr == "", result
        expected[path.stem] = json.loads(result.stdout)
    assert set(names) == set(expected)
    assert json.loads(blocks[0]) == expected


def test_untrusted_and_borderline_envelopes_fail_closed() -> None:
    observation = Observation.parse(fixture()["observation"])

    def answer(choice: object, confidence: object, probabilities: object) -> dict[str, object]:
        return {"ok": True, "answers": {"context_fit": {
            "type": "choice", "choice": choice, "confidence": confidence, "probabilities": probabilities,
        }}}

    strong = {"h1": 0.1, "h2": 0.8, "abstain": 0.1}
    cases: list[tuple[object, str]] = [
        (answer("h2", 0.8, strong), "context_override"),
        (answer("h1", 0.9, {"h1": 0.9, "h2": 0.05, "abstain": 0.05}), "context_agrees"),
        (answer("h2", 0.79, strong), "context_weak"),
        (answer("h2", 0.8, {"h1": 0.44, "h2": 0.56, "abstain": 0}), "context_weak"),
        (answer("h2", 0.8, {"h1": 0.2, "h2": 0.54, "abstain": 0.26}), "context_weak"),
        (answer("h2", 0.8, {"h1": 0.7, "h2": 0.8, "abstain": 0.1}), "invalid_choice"),
        (answer("other", 1, strong), "invalid_choice"),
        (answer("h2", True, strong), "invalid_choice"),
        (answer("h2", float("nan"), strong), "invalid_choice"),
        (answer("h2", 0.95, {"h2": 0.95}), "invalid_choice"),
        (answer("h2", 0.95, {**strong, "h99": 0}), "invalid_choice"),
        ({"ok": False, "error": "never forward this"}, "invalid_choice"),
    ]
    for response, reason in cases:
        decision = observation.decide(response)
        assert decision["reason"] == reason
        assert (decision["selected_id"] is not None) == (reason in ("context_agrees", "context_override"))
        assert "never forward" not in json.dumps(decision)


def test_malformed_observations_are_invalid_and_not_echoed(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    for raw in (
        b'{"observation":0,"observation":1,"choice_response":null}',
        b'{"observation":{"context":"PRIVATE_SENTINEL"},"choice_response":null}',
        b'\xffPRIVATE_SENTINEL',
    ):
        path.write_bytes(raw)
        result = subprocess.run([sys.executable, "-m", "jev_mcp.nbest", str(path)], cwd=ROOT,
                                capture_output=True, text=True, timeout=10)
        assert result.returncode == 2 and result.stdout == "" and result.stderr
        assert "PRIVATE_SENTINEL" not in result.stderr
    data = cast(dict[str, object], fixture()["observation"])
    original = cast(list[dict[str, object]], data["candidates"])
    for bad in (True, 0.88, -1, 10001, "9000"):
        with pytest.raises(ValueError):
            Observation.parse({**data, "candidates": [{**original[0], "acoustic_score": bad}, original[1]]})
    with pytest.raises(ValueError):
        Observation.parse({**data, "candidates": [original[0], original[0]]})


def test_request_through_real_mcp_stdio_with_in_memory_provider() -> None:
    observation = Observation.parse(fixture()["observation"])
    # This process runs the real server entry point. Only the SDK's HTTP
    # transport is replaced so no credentials, DNS, socket, or provider is used.
    script = """
import httpx2
from typesafe_sdk import RetryPolicy, TypeSafeClient
from jev_mcp import server
from jev_mcp.__main__ import main
from jev_mcp.client import JevClient
def replay(request):
    assert b'context_fit' in request.content and b'acoustic_score' not in request.content
    return httpx2.Response(200, json={
        'model': 'jev-test', 'usage': {'input_tokens': 42, 'output_tokens': 0},
        'answers': {'context_fit': {'type': 'choice', 'choice': 'h2', 'confidence': 0.9,
                    'probabilities': {'h1': 0.05, 'h2': 0.9, 'abstain': 0.05}}},
    })
with TypeSafeClient(api_key='mock-only', retry=RetryPolicy(max_retries=0), timeout=5,
                    transport=httpx2.MockTransport(replay)) as sdk:
    client = JevClient(client=sdk)
    server.get_client = lambda: client
    main()
"""
    async def exercise() -> None:
        params = StdioServerParameters(command=sys.executable, args=["-c", script], cwd=str(ROOT))
        async with stdio_client(params) as (read, write):
            session = ClientSession(read, write)
            async with session:
                await session.initialize()
                call = await session.call_tool("jev_ask", dict(observation.choice_request()))
                assert not call.is_error
                assert observation.decide(call.structured_content)["selected_id"] == "h2"

    asyncio.run(asyncio.wait_for(exercise(), timeout=15))
