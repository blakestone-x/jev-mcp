"""Join intact joint reply parts without references or changes to recorded rows."""

import json
from pathlib import Path

from ._joint_choice import JointClip, request_id
from ._joint_score import validated_picks
from ._rank_baseline import MAX_BYTES, MAX_ROWS
from .choice_capture import read_capture_input
from .nbest import ABSTAIN, QUESTION_ID


def _minimum_bytes(clip: JointClip) -> int:
    """Size only: the shortest valid explicit abstention, without a line ending."""
    row = {
        "utterance_id": clip.key,
        "request_id": request_id(clip),
        "response": {"ok": True, "answers": {QUESTION_ID: {"type": "choice", "choice": ABSTAIN}}},
    }
    return len(json.dumps(row, separators=(",", ":")).encode("ascii"))


def collect(clips: tuple[JointClip, ...], parts: list[Path]) -> tuple[bytes, tuple[JointClip, ...]]:
    """Validate one bounded snapshot and return missing clips in plan order."""
    if not 1 <= len(parts) <= MAX_ROWS:
        raise ValueError("expected one or more bounded reply parts")
    joined = bytearray()
    for path in parts:
        if joined and not joined.endswith(b"\n"):
            joined.extend(b"\n")
        room = MAX_BYTES - len(joined)
        if room <= 0:
            raise ValueError("no room for another reply part")
        part = read_capture_input(path, "joint reply part", limit=room)
        if not part or len(part) > room:
            raise ValueError("empty or oversized reply part")
        joined.extend(part)

    raw = bytes(joined)
    picks = validated_picks(clips, raw, require_complete=False)
    pending = tuple(clip for clip in clips if clip.key not in picks)
    if pending:
        separators = len(pending) - int(raw.endswith(b"\n"))
        if len(raw) + separators + sum(map(_minimum_bytes, pending)) > MAX_BYTES:
            raise ValueError("not enough space to complete the joint replies")
    return raw, pending
