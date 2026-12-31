"""Pull one completed context-trial reply at a time using a caller-provided transport."""

import json
from collections.abc import Callable, Iterator
from hashlib import sha256
from pathlib import Path
from typing import cast

from ._context_trial import ReplyBudget, capture_inputs, encode_packets
from .choice_capture import pack_replay, parse_document, require_raw_approval


def _compact(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _capture(packet: dict[str, object], budget: ReplyBudget, ask: Callable[[dict[str, object]], bytes]) -> bytes:
    original = encode_packets([packet])
    # Detach even the nested criteria. Never send the case ID, arm, scores or receipt.
    request: dict[str, object] = json.loads(original)["prepared_request"]
    prepared = _compact(request)
    response = ask(request)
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
    ask: Callable[[dict[str, object]], bytes], allow_raw_text: bool = False,
) -> Iterator[bytes]:
    """Yield one private JSONL row per missing packet. No writes, retries or prefetch.

    The caller supplies a synchronous callback and saves each row before advancing.
    Separate an unterminated, nonempty recording from the first new row with one LF.
    Restart with the updated recording after interruption.
    """
    require_raw_approval(allow_raw_text)
    try:
        missing, budget = capture_inputs(moonshine, plan, recorded, receipt)
    except (OSError, ValueError, RuntimeError):
        raise ValueError("invalid context capture inputs") from None
    for packet in missing:
        try:
            line = _capture(packet, budget, ask)
        except Exception:
            # Callback diagnostics can contain private arguments or provider details.
            line = None
        if line is None:
            raise ValueError("context capture failed or returned an invalid reply")
        yield line
