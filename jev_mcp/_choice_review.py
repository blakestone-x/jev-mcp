"""Freeze saved candidates for independent review, then keep only exact agreement."""

from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path
from typing import cast

from ._nbest_io import exact_object, reject_duplicate_fields

_SCHEMA = "jev-choice-review/v1"
MAX_REVIEW_BYTES = 4 * 1024 * 1024
_Vote = tuple[str, ...] | None


def make_packet(ranked: list[tuple[str, list[str]]], refs: dict[str, tuple[str, ...]]) -> dict[str, object]:
    """Bind original ranks and word boundaries without displaying the rank order."""
    if not ranked or len(ranked) != len(refs) or {key for key, _ in ranked} != refs.keys():
        raise ValueError("review requires the exact reference cohort with unique IDs")
    if any(not 2 <= len(texts) <= 8 for _, texts in ranked):
        raise ValueError("review requires 2 to 8 saved candidates per case")
    if any(not text.strip() for _, texts in ranked for text in texts):
        raise ValueError("review requires nonblank Choice candidates")
    if not all(refs.values()):
        raise ValueError("review requires nonempty references")

    frozen = [(key, texts, refs[key]) for key, texts in sorted(ranked)]
    canonical = json.dumps(frozen, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    return {
        "schema": _SCHEMA,
        "basis": sha256(canonical).hexdigest(),
        "reviewer": "",
        "cases": [
            {"id": key, "reference": " ".join(words), "options": sorted(set(texts)),
             "verdict": "unresolved", "acceptable": []}
            for key, texts, words in frozen
        ],
    }


def _vote(row: dict[str, object], expected: dict[str, object]) -> _Vote:
    if row["reference"] != expected["reference"] or row["options"] != expected["options"]:
        raise ValueError("review reference or options changed")
    verdict, accepted = row["verdict"], row["acceptable"]
    if verdict == "accept" and isinstance(accepted, list) and accepted:
        choices = cast(list[str], accepted)
        options = cast(list[str], expected["options"])
        if any(text not in options for text in choices) or len(set(choices)) != len(choices):
            raise ValueError("acceptable texts must be distinct displayed options")
        return tuple(sorted(choices))
    if verdict in ("must_hold", "unresolved") and accepted == []:
        return () if verdict == "must_hold" else None
    raise ValueError("invalid verdict or acceptable list")


def _read(path: Path, packet: dict[str, object]) -> tuple[str, dict[str, _Vote]]:
    try:
        if not path.is_file():
            raise ValueError
        with path.open("rb") as stream:
            data = stream.read(MAX_REVIEW_BYTES + 1)
        if len(data) > MAX_REVIEW_BYTES:
            raise ValueError
        raw: object = json.loads(data.decode("utf-8"), object_pairs_hook=reject_duplicate_fields)
    except (OSError, ValueError, RecursionError):
        raise ValueError("expected a readable UTF-8 review JSON file up to 4 MiB without duplicate keys") from None

    review = exact_object(raw, set(packet), "review")
    if review["schema"] != _SCHEMA or review["basis"] != packet["basis"]:
        raise ValueError("review schema or snapshot mismatch")
    name = review["reviewer"]
    if not isinstance(name, str) or not name.strip() or not name.isprintable():
        raise ValueError("expected a nonblank printable reviewer ID")

    cases = cast(list[dict[str, object]], packet["cases"])
    remaining = {cast(str, case["id"]): case for case in cases}
    rows = review["cases"]
    if not isinstance(rows, list):
        raise ValueError("expected the complete review cohort")
    votes: dict[str, _Vote] = {}
    for item in cast(list[object], rows):
        row = exact_object(item, {"id", "reference", "options", "verdict", "acceptable"}, "review case")
        key = row["id"]
        if not isinstance(key, str) or key not in remaining:
            raise ValueError("unknown or duplicate review case")
        votes[key] = _vote(row, remaining.pop(key))
    if remaining:
        raise ValueError("expected the complete review cohort")
    return name.strip().casefold(), votes


def reconcile(packet: dict[str, object], left: Path, right: Path) -> dict[str, _Vote]:
    """Accepted texts, () for agreed hold, or None for unresolved or conflicting votes."""
    first, a = _read(left, packet)
    second, b = _read(right, packet)
    if first == second:
        raise ValueError("expected two distinct reviewer IDs")
    return {key: vote if vote == b[key] else None for key, vote in a.items()}
