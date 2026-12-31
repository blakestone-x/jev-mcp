"""Project reconciled Choice reviews into a fixed inventory and opaque JUnit slots."""

import json
import re
import xml.etree.ElementTree as ET
from collections import Counter
from hashlib import sha256

from ._rank_baseline import MAX_ROWS, OPAQUE_ID

_Reviews = dict[str, tuple[str, ...] | None]
_SUITE = "jev-choice"
_MARKERS = {
    "accepted_pick": "",
    "required_hold": "",
    "wrong_pick": "failure",
    "unsafe_pick": "failure",
    "missed_pick": "failure",
    "unavailable": "error",
    "unresolved": "skipped",
}


def _slots(basis: str, reviews: _Reviews) -> dict[str, tuple[str, str, str]]:
    if not re.fullmatch("[0-9a-f]{64}", basis) or not 1 <= len(reviews) <= MAX_ROWS:
        raise ValueError("invalid review basis or size")
    if any(not OPAQUE_ID.fullmatch(key) for key in reviews):
        raise ValueError("invalid review identifier")

    # Preserve the distinction between unresolved (null) and must hold ([]).
    # Replay outcomes never participate in the independently generated inventory.
    agreed = [(key, sorted(vote) if vote is not None else None) for key, vote in sorted(reviews.items())]
    frozen = json.dumps([basis, agreed], ensure_ascii=True, separators=(",", ":")).encode("ascii")
    group = "review-" + sha256(frozen).hexdigest()
    return {key: (_SUITE, group, f"slot-{index:06d}") for index, (key, _) in enumerate(agreed, 1)}


def inventory(basis: str, reviews: _Reviews) -> str:
    """List expected Test Receipt triples without consulting recorded replies."""
    return json.dumps(list(_slots(basis, reviews).values())) + "\n"


def render(basis: str, reviews: _Reviews, outcomes: dict[str, str]) -> tuple[str, int]:
    """Emit one testcase per reviewed slot. A skip also blocks the run."""
    if reviews.keys() != outcomes.keys() or any(value not in _MARKERS for value in outcomes.values()):
        raise ValueError("expected exactly one known outcome per reviewed case")
    slots = _slots(basis, reviews)
    suite = ET.Element("testsuite", name=_SUITE, tests=str(len(slots)))
    counts: Counter[str] = Counter()
    for key, (_, group, name) in slots.items():
        case = ET.SubElement(suite, "testcase", classname=group, name=name)
        outcome = outcomes[key]
        marker = _MARKERS[outcome]
        if marker:
            ET.SubElement(case, marker, message=outcome)
            counts[marker] += 1
    suite.set("failures", str(counts["failure"]))
    suite.set("errors", str(counts["error"]))
    suite.set("skipped", str(counts["skipped"]))
    ET.indent(suite)
    return ET.tostring(suite, encoding="unicode") + "\n", int(bool(counts))
