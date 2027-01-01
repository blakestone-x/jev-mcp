"""Round-trip a real jev_ask envelope through the offline field CLI."""

import json
import subprocess
import sys
from pathlib import Path

import httpx2
import pytest
from typesafe_sdk import RetryPolicy, TypeSafeClient

from jev_mcp import server
from jev_mcp.client import JevClient

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples/field-support"


def _cli(*args: str | Path) -> bytes:
    return subprocess.run(
        [sys.executable, "-B", "-S", "-m", "jev_mcp.field_support", EXAMPLE / "fictional.json", *args],
        cwd=ROOT, capture_output=True, check=True, timeout=15,
    ).stdout


def test_recorded_jev_ask_matches_careful_capture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    arguments, result = tmp_path / "arguments.json", tmp_path / "result.json"
    arguments.write_bytes(_cli("--request", "--allow-raw-text"))
    request = json.loads(arguments.read_bytes())
    picks = {"guided_tour": "yes", "audio_guide": "no", "school_group": "abstain", "lunch_room": "abstain"}
    calls = 0

    def respond(sent: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        body = json.loads(sent.content)
        assert body["state"] == request["state"]
        assert set(body["questions"]) == set(picks)
        # Sparse probabilities can omit the selected option.
        answers = {
            key: {"type": "choice", "choice": pick, "confidence": 0.9,
                  "probabilities": {"no" if pick == "yes" else "yes": 0.1}}
            for key, pick in picks.items()
        }
        return httpx2.Response(200, json={"model": "jev-test", "usage": {"input_tokens": None}, "answers": answers})

    sdk = TypeSafeClient(api_key="unit-test-key", retry=RetryPolicy(max_retries=0),
                         transport=httpx2.MockTransport(respond))
    try:
        gateway = JevClient(client=sdk, model="jev-test")
        monkeypatch.setattr(server, "get_client", lambda: gateway)
        reply = server.jev_ask(**request)
    finally:
        sdk.close()
    assert calls == 1 and reply["ok"] is True
    assert reply["usage"] == {"input_tokens": None, "output_tokens": None, "est_cost_usd": None}
    result.write_text(json.dumps(reply), encoding="utf-8")
    assert _cli("--recorded", arguments, result, "--fail-unsupported") == _cli(
        "--capture", EXAMPLE / "careful.json", "--fail-unsupported",
    )
