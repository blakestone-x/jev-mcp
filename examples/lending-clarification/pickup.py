"""Compare three simulated pickup policies for one shortlisted kit. No lending operations."""

import re
from typing import cast

_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
_OUTCOMES: tuple[str, ...] = ("completed", "incorrect", "held", "rejected")


def _fields(value: object, *names: str) -> dict[str, object]:
    if not isinstance(value, dict) or value.keys() != set(names):
        raise ValueError("invalid pickup fields")
    return cast(dict[str, object], value)


def _state(raw: object, key: str) -> tuple[str, int, bool]:
    row = _fields(raw, key, "version", "eligible")
    name, version, eligible = row[key], row["version"], row["eligible"]
    if not isinstance(name, str) or not _ID.fullmatch(name):
        raise ValueError("invalid pickup identifier")
    if type(version) is not int or not 1 <= version < 2**63 or type(eligible) is not bool:
        raise ValueError("expected a positive version and Boolean eligibility")
    return name, version, eligible


def simulate(shortlist: list[str], scenario: object) -> dict[str, object]:
    """Replay independent alternatives from one lookup, never a sequence of retries."""
    data = _fields(scenario, "schema", "lookup", "worlds")
    if data["schema"] != "jev-pickup-worlds/v1":
        raise ValueError("unsupported pickup schema")
    kit, observed, allowed = _state(data["lookup"], "kit")
    if shortlist != [kit] or not allowed:
        raise ValueError("lookup must match one eligible remaining kit")
    worlds = data["worlds"]
    if not isinstance(worlds, list) or not 1 <= len(cast(list[object], worlds)) <= 48:
        raise ValueError("expected 1 to 48 pickup worlds")

    seen: set[str] = set()
    policies = {name: dict.fromkeys(_OUTCOMES, 0) for name in ("unchecked", "hold", "versioned")}
    results: list[dict[str, object]] = []
    eligible_worlds = 0
    for raw in cast(list[object], worlds):
        name, version, eligible = _state(raw, "id")
        if name in seen:
            raise ValueError("duplicate pickup world")
        seen.add(name)
        if version < observed or (version == observed and eligible != allowed):
            raise ValueError("pickup contradicts the lookup version")

        # The conditional operation compares versions atomically. Neither attempt
        # consults the hidden eligibility; only the scoring step below sees it.
        version_matches = version == observed
        pickup_score = "completed" if eligible else "incorrect"
        outcomes = {
            "unchecked": pickup_score,
            "hold": "held",
            "versioned": pickup_score if version_matches else "rejected",
        }
        for policy, outcome in outcomes.items():
            policies[policy][outcome] += 1
        results.append({"id": name, "eligible": eligible, "outcomes": outcomes})
        eligible_worlds += int(eligible)

    return {
        "schema": "jev-pickup-replay/v1",
        "eligible_worlds": eligible_worlds,
        "worlds": results,
        "policies": policies,
    }
