"""Replay all joint Choices before opening references, then compare full-cohort policies."""

from pathlib import Path
from typing import cast

from ._joint_choice import JointClip, request_id
from ._nbest_io import exact_object
from ._rank_baseline import read_jsonl, utterance_id
from .glossary_eval import read_reviewed_references
from .nbest import QUESTION_ID
from .nbest_eval import distance, words


def _picks(clips: tuple[JointClip, ...], replies: Path) -> dict[str, str]:
    remaining = {clip.key: clip for clip in clips}
    if len(remaining) != len(clips):
        raise ValueError("duplicate joint clip")
    picks: dict[str, str] = {}
    seen: set[str] = set()
    for _, raw in read_jsonl(replies)[0]:
        row = exact_object(raw, {"utterance_id", "request_id", "response"}, "joint reply")
        key = utterance_id(row["utterance_id"], seen)
        clip = remaining.pop(key, None)
        if clip is None or row["request_id"] != request_id(clip):
            raise ValueError("joint reply does not match a planned request")

        if not isinstance(row["response"], dict) or "error" in row["response"]:
            raise ValueError("expected a successful Choice response")
        response = cast(dict[str, object], row["response"])
        exact_object(response.get("answers"), {QUESTION_ID}, "joint answer set")
        decision = clip.observation.decide(response, reject_invalid_abstention=True)
        if decision["reason"] == "invalid_choice":
            raise ValueError("invalid recorded Choice")
        picks[key] = decision["selected_id"] or "h1"
    if remaining:
        raise ValueError("all clips need a reply, including unique agreements")
    return picks


def evaluate(
    clips: tuple[JointClip, ...], replies: Path, references: Path, *, matched: bool = False,
) -> dict[str, object]:
    """Use the same saved reply for both policies unless exactly one text was shared."""
    picks = _picks(clips, replies)
    refs, _ = read_reviewed_references(references)
    if refs.keys() != picks.keys():
        raise ValueError("references must cover exactly the joint clips")

    counts: dict[str, int] = {name: 0 for name in (
        "primary_edits", "always_edits", "gated_edits", "unique_shared", "shared_wrong",
        "gated_helped", "gated_hurt", "always_helped", "always_hurt",
    )}
    changes = dict.fromkeys((
        "fewer", "equal", "more", "edits_removed", "edits_added", "lost_exact", "gained_exact", "shared_equal",
    ), 0)
    for clip in clips:
        always = picks[clip.key]
        gated = clip.shared_id or always
        edits = {item.id: distance(refs[clip.key], words(item.text)) for item in clip.observation.candidates
                 if item.id in ("h1", always, gated)}
        primary = edits["h1"]
        counts["primary_edits"] += primary
        if clip.shared_id is not None:
            counts["unique_shared"] += 1
            counts["shared_wrong"] += int(edits[gated] != 0)
        for policy, pick in (("always", always), ("gated", gated)):
            counts[f"{policy}_edits"] += edits[pick]
            counts[f"{policy}_helped"] += int(edits[pick] < primary)
            counts[f"{policy}_hurt"] += int(edits[pick] > primary)
        if matched:
            before, after = edits[always], edits[gated]
            if after < before:
                changes["fewer"] += 1
                changes["edits_removed"] += before - after
                changes["gained_exact"] += int(after == 0)
            elif after > before:
                changes["more"] += 1
                changes["edits_added"] += after - before
                changes["lost_exact"] += int(before == 0)
            else:
                changes["equal"] += 1
                changes["shared_equal"] += int(clip.shared_id is not None)

    report: dict[str, object] = {
        "schema": "jev-joint-matched/v1" if matched else "jev-joint-choice/v1",
        "clips": len(clips), "reference_words": sum(map(len, refs.values())),
        "always_requests": len(clips), "gated_requests": len(clips) - counts["unique_shared"], **counts,
    }
    if matched:
        report["matched"] = changes
    return report
