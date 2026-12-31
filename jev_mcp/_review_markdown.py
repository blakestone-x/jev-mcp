"""Counts-only Markdown for paired Choice review outcomes."""

from collections.abc import Mapping

_LABELS = {
    "accepted_pick": "Accepted pick",
    "wrong_pick": "Wrong pick",
    "required_hold": "Held as required",
    "unsafe_pick": "Picked despite required hold",
    "missed_pick": "Held despite acceptable option",
    "unavailable": "Unavailable reply",
    "unresolved": "Unresolved review",
}
_REASONS = {
    "context_abstains": "Explicit abstention",
    "acoustic_guard": "Acoustic guard",
    "context_weak": "Weak context",
    "invalid_choice": "No usable reply",
}


def render(pairs: Mapping[tuple[str, str], int], holds: Mapping[str, int]) -> str:
    """Show changes on the same cases, not just the two marginal totals."""
    if (any(a not in _LABELS or b not in _LABELS for a, b in pairs)
            or not holds.keys() <= _REASONS.keys()
            or any(type(n) is not int or n < 0 for n in (*pairs.values(), *holds.values()))):
        raise ValueError("invalid review counts")

    total = sum(pairs.values())
    unresolved = pairs.get(("unresolved", "unresolved"), 0)
    rank1 = sum(n for (a, _), n in pairs.items() if a == "accepted_pick")
    choice = sum(n for (_, b), n in pairs.items() if b == "accepted_pick")
    both = pairs.get(("accepted_pick", "accepted_pick"), 0)
    lines = [
        "# Choice review",
        "",
        f"**Cases: {total}** · {total - unresolved} resolved · {unresolved} unresolved",
        "",
        f"Accepted picks: **{rank1}** for rank 1 and **{choice}** for Choice. "
        f"Cases where both picked acceptable text: **{both}**. The wording need not match.",
        "",
        f"Accepted picks compared with rank 1: Choice **gained {choice - both}** and **lost {rank1 - both}**. "
        + ("These counts do not measure overall quality." if total > unresolved else "No cases could be judged."),
        "",
        "| Rank 1 | Choice | Cases |",
        "| --- | --- | ---: |",
    ]
    for a, first in _LABELS.items():
        for b, second in _LABELS.items():
            if count := pairs.get((a, b), 0):
                lines.append(f"| {first} | {second} | {count} |")

    lines.extend([
        "",
        "An unavailable reply is not a successful hold. If reviewers disagree or either leaves a case "
        "unresolved, both outcomes stay unresolved even when no usable reply exists.",
        "",
        f"**Choice non-picks: {sum(holds.values())}**. These reasons include non-picks on unresolved cases. "
        "Do not add them to the case total.",
        "",
        "| Choice non-pick reason | Cases |",
        "| --- | ---: |",
    ])
    lines.extend(f"| {label} | {holds.get(key, 0)} |" for key, label in _REASONS.items())
    return "\n".join(lines) + "\n"
