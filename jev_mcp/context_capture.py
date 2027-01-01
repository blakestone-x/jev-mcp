"""Pull one completed context-trial reply at a time using a caller-provided transport."""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator, Callable, Iterator
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING, cast

from ._context_trial import ReplyBudget, capture_inputs, encode_packets
from .choice_capture import pack_replay, parse_document, require_raw_approval
from .glossary_eval import Adapter

if TYPE_CHECKING:
    from mcp import ClientSession


def _compact(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _pending(
    export: Path, plan: Path, recorded: Path, receipt: Path, allow_raw_text: bool, adapter: Adapter,
) -> Iterator[tuple[bytes, dict[str, object], ReplyBudget]]:
    require_raw_approval(allow_raw_text)
    try:
        missing, budget = capture_inputs(export, plan, recorded, receipt, adapter=adapter)
    except (OSError, ValueError, RuntimeError):
        raise ValueError("invalid context capture inputs") from None
    for packet in missing:
        # Detach even the nested criteria. Never send the case ID, arm, scores or receipt.
        original = encode_packets([packet])
        request = json.loads(original)["prepared_request"]
        yield original, request, budget


def _pack(original: bytes, request: dict[str, object], budget: ReplyBudget, response: bytes) -> bytes:
    packet = json.loads(original)
    prepared = _compact(packet["prepared_request"])
    if _compact(request) != prepared or type(response) is not bytes:
        raise ValueError("modified request or invalid response type")

    answer = parse_document(response, "Choice response")
    compact = _compact(answer)
    key, arm = cast(str, packet["utterance_id"]), cast(str, packet["arm"])
    pack_replay(key, _compact(packet["observation"]), compact, allow_raw_text=True, prepared_request_json=prepared)
    line = _compact({
        "utterance_id": key, "arm": arm, "packet_sha256": sha256(original).hexdigest(), "choice_response": answer,
    })
    parse_document(line, "reply")  # Bound the outer row's size and nesting too.
    budget.charge(arm, compact)
    return line + b"\n"


def iter_replies(
    moonshine: Path, plan: Path, recorded: Path, *, receipt: Path,
    ask: Callable[[dict[str, object]], bytes], allow_raw_text: bool = False, adapter: Adapter = "moonshine",
) -> Iterator[bytes]:
    """Yield one private JSONL row per missing packet. No writes, retries or prefetch.

    For NeMo, pass the export as the first argument and set adapter="nemo".
    The caller supplies a synchronous callback and saves each row before advancing.
    Separate an unterminated, nonempty recording from the first new row with one LF.
    Restart with the updated recording after interruption.
    """
    for original, request, budget in _pending(moonshine, plan, recorded, receipt, allow_raw_text, adapter):
        try:
            line = _pack(original, request, budget, ask(request))
        except Exception:
            # Callback diagnostics can contain private arguments or provider details.
            line = None
        if line is None:
            raise ValueError("context capture failed or returned an invalid reply")
        yield line


async def iter_mcp_replies(
    moonshine: Path, plan: Path, recorded: Path, *, receipt: Path,
    session: ClientSession, allow_raw_text: bool = False, adapter: Adapter = "moonshine",
) -> AsyncGenerator[bytes, None]:
    """Pull one jev_ask reply at a time through a caller-owned, initialized MCP session.

    For NeMo, pass the export as the first argument and set adapter="nemo".
    Save each line as for iter_replies. A completed application failure counts as
    recorded; transport and tool errors stop capture without producing a row.
    """
    for original, request, budget in _pending(moonshine, plan, recorded, receipt, allow_raw_text, adapter):
        try:
            result = await session.call_tool("jev_ask", request)
            # Other MCP result variants and text-only content are not Choice answers.
            complete = getattr(result, "result_type", "complete") == "complete"
            if not complete or getattr(result, "is_error", None) is not False:
                raise ValueError("incomplete tool result")
            line = _pack(original, request, budget, _compact(getattr(result, "structured_content", None)))
        except Exception:
            line = None
        if line is None:
            raise ValueError("context capture failed or returned an invalid reply")
        yield line
