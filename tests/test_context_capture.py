"""Pull recorded replies through a synthetic callback; no model or transport."""

from __future__ import annotations

import json
import runpy
import traceback
from collections.abc import Callable, Iterator
from hashlib import sha256
from itertools import islice
from pathlib import Path
from typing import cast

import pytest

from jev_mcp.context_capture import iter_replies

DATA = Path(__file__).resolve().parents[1] / "examples" / "paired"
DEMO = runpy.run_path(str(DATA / "context_trial_demo.py"))
MOONSHINE = DATA / "moonshine.jsonl"
FAILURE = b'{"ok": false, "error": "PRIVATE failure"}'


@pytest.fixture
def recorded(tmp_path: Path) -> Path:
    DEMO["prepare"](tmp_path)
    path = tmp_path / "replies.jsonl"
    path.touch()
    return path


def capture(path: Path, ask: Callable[[dict[str, object]], bytes]) -> Iterator[bytes]:
    return iter_replies(MOONSHINE, path.parent / "plan.jsonl", path, receipt=path.parent / "receipt.json",
                        ask=ask, allow_raw_text=True)


def test_pull_resume_and_score_without_repeating_completed_failures(recorded: Path) -> None:
    root = recorded.parent
    packets = (root / "requests.jsonl").read_bytes().splitlines(keepends=True)
    seen: list[dict[str, object]] = []

    def ask(request: dict[str, object]) -> bytes:
        seen.append(request)
        return FAILURE if len(seen) == 1 else DEMO["scripted_ask"](request)

    before = {p: p.read_bytes() for p in root.iterdir()}
    first = list(islice(capture(recorded, ask), 2))
    assert len(seen) == len(first) == 2
    assert {p: p.read_bytes() for p in root.iterdir()} == before
    recorded.write_bytes(b"".join(reversed(first)))
    rest = list(capture(recorded, ask))
    assert len(rest) == 4 and recorded.read_bytes() == first[1] + first[0]
    for request, line, packet in zip(seen, first + rest, packets, strict=True):
        assert request == json.loads(packet)["prepared_request"]
        assert set(request) == {"state", "questions"}
        assert json.loads(line)["packet_sha256"] == sha256(packet).hexdigest()
        assert line.endswith(b"\n") and line.count(b"\n") == 1 and b'": ' not in line
    recorded.write_bytes(recorded.read_bytes() + b"".join(rest))
    assert list(capture(recorded, ask)) == [] and len(seen) == 6
    report = DEMO["run"]("context_trial", "--moonshine", MOONSHINE, "--plan", root / "plan.jsonl",
                         "--receipt", root / "receipt.json", "--replies", recorded,
                         "--references", DATA / "references.jsonl")
    assert json.loads(report)["neutral"]["coverage"]["completed_application_failure"] == 1


def test_consent_and_full_preflight_before_callback(recorded: Path) -> None:
    def forbidden(_: dict[str, object]) -> bytes:
        pytest.fail("unexpected callback")

    receipt = recorded.parent / "receipt.json"
    with pytest.raises(ValueError):
        next(iter_replies(MOONSHINE, recorded.parent / "plan.jsonl", recorded, receipt=receipt, ask=forbidden))
    recorded.write_bytes(next(capture(recorded, lambda _: FAILURE)) + b'{"PRIVATE":')
    with pytest.raises(ValueError):
        next(capture(recorded, forbidden))
    recorded.write_bytes(b"")
    receipt.write_bytes(b"{}")
    with pytest.raises(ValueError):
        next(capture(recorded, forbidden))


@pytest.mark.parametrize("mode", ["raise", "mutate", "wrong_type", "duplicate", "malformed", "incomplete"])
def test_bad_callback_stops_without_retry_or_leaks(recorded: Path, mode: str) -> None:
    calls = 0

    def ask(request: dict[str, object]) -> bytes:
        nonlocal calls
        calls += 1
        if mode == "raise":
            raise RuntimeError("PRIVATE callback")
        if mode == "mutate":
            cast(dict[str, object], request["state"])["recent_context"] = "PRIVATE"
            return FAILURE
        if mode == "wrong_type":
            return cast(bytes, FAILURE.decode())
        if mode == "duplicate":
            return b'{"ok":true,"ok":false,"error":"PRIVATE"}'
        return b'{"ok":false}' if mode == "incomplete" else b'{"PRIVATE":'

    rows = capture(recorded, ask)
    with pytest.raises(ValueError) as exc:
        next(rows)
    assert "PRIVATE" not in "".join(traceback.format_exception(exc.value))
    assert list(rows) == [] and calls == 1 and not recorded.read_bytes()
