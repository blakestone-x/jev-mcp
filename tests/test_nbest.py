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

from jev_mcp.nbest import ChoiceRequest, Observation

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


def test_prepared_request_through_real_mcp_stdio_and_offline_replay(tmp_path: Path) -> None:
    fixtures = ROOT / "examples" / "choice-capture"
    source = fixtures / "observation.json"
    observation = Observation.parse(json.loads(source.read_bytes()))
    output = tmp_path / "prepared.json"

    def cli(module: str, *args: str | Path) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run([sys.executable, "-B", "-S", "-m", f"jev_mcp.{module}", *args],
                              cwd=ROOT, capture_output=True, timeout=10)

    prepared = cli("choice_prepare", "--observation", source, "--output", output, "--allow-raw-text")
    assert (prepared.returncode, prepared.stdout, prepared.stderr) == (0, b"", b"")
    request = cast(ChoiceRequest, json.loads(output.read_bytes()))
    assert request == observation.choice_request()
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
    async def exercise() -> dict[str, object]:
        params = StdioServerParameters(command=sys.executable, args=["-c", script], cwd=str(ROOT))
        async with stdio_client(params) as (read, write):
            session = ClientSession(read, write)
            async with session:
                await session.initialize()
                call = await session.call_tool("jev_ask", dict(request))
                assert not call.is_error and call.structured_content is not None
                assert observation.decide(call.structured_content)["selected_id"] == "h2"
                return call.structured_content

    answer = asyncio.run(asyncio.wait_for(exercise(), timeout=15))
    response, archive = tmp_path / "response.json", tmp_path / "replay.jsonl"
    response.write_text(json.dumps(answer), encoding="utf-8")
    captured = cli("choice_capture", "--utterance-id", "cue-01", "--observation", source,
                   "--choice-response", response, "--prepared-request", output,
                   "--output", archive, "--allow-raw-text")
    assert (captured.returncode, captured.stdout, captured.stderr) == (0, b"", b"")
    replay = cli("choice_compare", "--nemo", fixtures / "nemo.jsonl", "--references", fixtures / "references.jsonl",
                 "--glossary", fixtures / "glossary.json", "--choice-replays", archive)
    assert replay.returncode == 0 and not replay.stderr
    case = json.loads(replay.stdout)["outcomes"][0]
    assert case["reference_words"] == 4
    assert case["choice"] == {"reason": "context_override", "selected_rank": 2, "choice_edits": 0}
    assert b"Planetarium" not in replay.stdout and b"Ursula" not in replay.stdout


@pytest.mark.parametrize(("details", "invalid"), [
    ({}, False),
    ({"confidence": 0, "probabilities": {}}, False),
    ({"probabilities": {"h2": 0.2, "abstain": 0.5}}, False),
    ({"confidence": True}, True),
    ({"confidence": None}, True),
    ({"probabilities": []}, True),
    ({"probabilities": {"PRIVATE_KEY": 0}}, True),
    ({"probabilities": {"h1": -0.01}}, True),
    ({"probabilities": {"abstain": 1.01}}, True),
    ({"probabilities": {"h2": False}}, True),
])
def test_explicit_abstention_evidence_agrees_between_replay_and_capture(
    tmp_path: Path, details: dict[str, object], invalid: bool,
) -> None:
    data = fixture("unclear")
    data["choice_response"] = {"ok": True, "answers": {"context_fit": {
        "type": "choice", "choice": "abstain", **details,
    }}}
    replay = tmp_path / "replay.json"
    replay.write_text(json.dumps(data), encoding="ascii")

    def run(module: str, *args: str | Path) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run([sys.executable, "-B", "-S", "-m", f"jev_mcp.{module}", *args],
                              cwd=ROOT, capture_output=True, timeout=10)

    result = run("nbest", replay)
    assert result.returncode == 1 and not result.stderr
    reason = "invalid_choice" if invalid else "context_abstains"
    receipt = json.loads(result.stdout)
    assert (receipt["decision"], receipt["selected_id"], receipt["reason"]) == ("abstained", None, reason)
    assert receipt["context_choice_id"] == (None if invalid else "abstain")
    assert receipt["acoustic_gap"] is None

    evaluation = tmp_path / "corpus.json"
    evaluation.write_text(json.dumps({"schema": "jev-nbest-eval/v1", "cases": [
        {**data, "id": "case-01", "reference": "Point to Ursa Major."},
    ]}), encoding="ascii")
    counted = run("nbest_eval", evaluation)
    assert counted.returncode == 0 and not counted.stderr
    assert json.loads(counted.stdout)["reason_counts"] == {reason: 1}

    observation, response, archive = (tmp_path / name for name in ("observation.json", "response.json", "replay.jsonl"))
    observation.write_text(json.dumps(data["observation"]), encoding="ascii")
    response.write_text(json.dumps(data["choice_response"]), encoding="ascii")
    capture = run("choice_capture", "--utterance-id", "case-01", "--observation", observation,
                  "--choice-response", response, "--output", archive, "--allow-raw-text")
    assert not capture.stdout
    if invalid:
        assert capture.returncode == 2 and b"recorded abstention" in capture.stderr
        assert b"PRIVATE_KEY" not in result.stdout + counted.stdout + capture.stderr and not archive.exists()
    else:
        assert capture.returncode == 0 and not capture.stderr and archive.is_file()
