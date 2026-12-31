"""Simulate one conditional pickup and at most one retry for the same kit and code."""

from typing import NamedTuple, cast

# Share the original simulator's exact ID, version and Boolean checks.
from pickup import _ID, _fields, _state  # pyright: ignore[reportPrivateUsage]

_OUTCOMES: tuple[str, ...] = ("completed", "incorrect", "conflict", "ineligible", "replaced", "exhausted")


class Snapshot(NamedTuple):
    reservation: str
    version: int
    eligible: bool


def _identifier(value: object) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError("invalid pickup identifier")
    return value


def _validate_history(lookup: Snapshot, *states: Snapshot) -> None:
    retired: set[str] = set()
    previous = lookup
    for state in states:
        if state.version < previous.version or (state.version == previous.version and state != previous):
            raise ValueError("inconsistent slot version")
        if state.reservation != previous.reservation:
            if state.reservation in retired:
                raise ValueError("retired reservation cannot return")
            retired.add(previous.reservation)
        previous = state


def _attempt(original: str, version: int, actual: Snapshot) -> str:
    # The atomic operation checks only the slot version. Score a successful
    # write against the original reservation, not the latest holder of the code.
    if version != actual.version:
        return "conflict"
    return "completed" if actual.eligible and actual.reservation == original else "incorrect"


def _outcomes(lookup: Snapshot, first: Snapshot, recheck: Snapshot, final: Snapshot) -> dict[str, str]:
    initial = _attempt(lookup.reservation, lookup.version, first)
    if initial != "conflict":
        return dict.fromkeys(("versioned", "by_code", "by_id"), initial)

    # Both retry policies see the same recheck. Only by_id binds the proposal
    # to the original reservation. Neither gets to inspect final before trying.
    retry = "ineligible"
    if recheck.eligible:
        retry = _attempt(lookup.reservation, recheck.version, final)
        if retry == "conflict":
            retry = "exhausted"
    return {
        "versioned": initial,
        "by_code": retry,
        "by_id": retry if recheck.reservation == lookup.reservation else "replaced",
    }


def simulate(shortlist: list[str], scenario: object) -> dict[str, object]:
    data = _fields(scenario, "schema", "kit", "code", "lookup", "worlds")
    if data["schema"] != "jev-pickup-retry/v1":
        raise ValueError("unsupported pickup retry schema")
    _identifier(data["code"])
    lookup = Snapshot(*_state(data["lookup"], "reservation"))
    if shortlist != [_identifier(data["kit"])] or not lookup.eligible:
        raise ValueError("lookup must match one eligible remaining kit")
    worlds = data["worlds"]
    if not isinstance(worlds, list) or not 1 <= len(cast(list[object], worlds)) <= 48:
        raise ValueError("expected 1 to 48 pickup worlds")

    seen: set[str] = set()
    policies = {key: dict.fromkeys(_OUTCOMES, 0) for key in ("versioned", "by_code", "by_id")}
    results: list[dict[str, object]] = []
    for raw in cast(list[object], worlds):
        row = _fields(raw, "id", "first", "recheck", "final")
        name = _identifier(row["id"])
        if name in seen:
            raise ValueError("duplicate pickup world")
        seen.add(name)
        first, recheck, final = (Snapshot(*_state(row[key], "reservation")) for key in ("first", "recheck", "final"))
        _validate_history(lookup, first, recheck, final)
        outcomes = _outcomes(lookup, first, recheck, final)
        for policy, outcome in outcomes.items():
            policies[policy][outcome] += 1
        results.append({"id": name, "outcomes": outcomes})

    return {"schema": "jev-pickup-retry-report/v1", "worlds": results, "policies": policies}
