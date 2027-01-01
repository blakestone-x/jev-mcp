"""Exercise the caller-owned MCP session boundary without a transport."""

from __future__ import annotations

import asyncio
import json
import traceback
from collections.abc import AsyncIterator
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, call

import pytest
from mcp import ClientSession

from examples.paired import context_trial_demo as demo
from jev_mcp.context_capture import iter_mcp_replies, iter_replies

SOURCE = demo.HERE / "moonshine.jsonl"
FAILURE = {"ok": False, "error": "PRIVATE failure"}


@pytest.fixture
def recorded(tmp_path: Path) -> Path:
    demo.prepare(tmp_path)
    path = tmp_path / "replies.jsonl"
    path.touch()
    return path


def capture(path: Path, tool: AsyncMock, *, approved: bool = True) -> AsyncIterator[bytes]:
    session = cast(ClientSession, SimpleNamespace(call_tool=tool))
    return iter_mcp_replies(SOURCE, path.parent / "plan.jsonl", path, receipt=path.parent / "receipt.json",
                            session=session, allow_raw_text=approved)


def test_approval_and_preflight_precede_tool_calls(recorded: Path) -> None:
    tool = AsyncMock()

    async def check() -> None:
        with pytest.raises(ValueError):
            await anext(capture(recorded, tool, approved=False))
        recorded.write_bytes(b'{"PRIVATE":')
        with pytest.raises(ValueError):
            await anext(capture(recorded, tool))

    asyncio.run(check())
    tool.assert_not_called()


def test_resume_matches_sync_capture_including_application_failure(recorded: Path) -> None:
    root = recorded.parent
    requests = [json.loads(line)["prepared_request"] for line in (root / "requests.jsonl").read_bytes().splitlines()]
    answers = [FAILURE, *(json.loads(demo.scripted_ask(request)) for request in requests[1:])]
    pending = iter(answers)
    expected = list(iter_replies(SOURCE, root / "plan.jsonl", recorded, receipt=root / "receipt.json",
                                 ask=lambda _: json.dumps(next(pending)).encode(), allow_raw_text=True))
    tool = AsyncMock(side_effect=[SimpleNamespace(is_error=False, structured_content=a) for a in answers])

    async def check() -> None:
        rows = capture(recorded, tool)
        first = await anext(rows)
        assert json.loads(first)["choice_response"] == FAILURE
        assert tool.await_count == 1 and not recorded.read_bytes()
        recorded.write_bytes(first)
        rest = [row async for row in capture(recorded, tool)]
        assert [first, *rest] == expected
        assert tool.await_args_list == [call("jev_ask", request) for request in requests]

    asyncio.run(check())


@pytest.mark.parametrize("result", [
    RuntimeError("PRIVATE transport"),
    SimpleNamespace(is_error=True, structured_content=FAILURE),
    SimpleNamespace(is_error=False, content=[json.dumps(FAILURE)], structured_content=None),
    SimpleNamespace(is_error=False, structured_content={"ok": False}),
    SimpleNamespace(is_error=False, result_type="incomplete", structured_content=FAILURE),
    asyncio.CancelledError(),
])
def test_errors_stop_capture_without_retry_or_synthetic_failure(recorded: Path, result: object) -> None:
    tool = AsyncMock(side_effect=[result])

    async def check() -> None:
        rows = capture(recorded, tool)
        if isinstance(result, asyncio.CancelledError):
            with pytest.raises(asyncio.CancelledError):
                await anext(rows)
        else:
            with pytest.raises(ValueError) as exc:
                await anext(rows)
            assert "PRIVATE" not in "".join(traceback.format_exception(exc.value))
        assert [row async for row in rows] == []

    asyncio.run(check())
    tool.assert_awaited_once()
    assert not recorded.read_bytes()
