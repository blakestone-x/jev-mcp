"""Playback evidence for one synthetic reviewed suggestion, without audio or a provider."""

from __future__ import annotations

from copy import deepcopy

import pytest

from jev_mcp._playback import audit_playback

ADVICE: dict[str, object] = {
    "schema": "jev-transfer-continuity-advisory/v1", "mode": "shadow_only",
    "basis": "locally_paired_recorded_choice", "evidence": {"through_offset": 1},
    "advisory": {"status": "suggested", "resource": "gallery_map"},
}


def trace(*steps: str) -> dict[str, object]:
    events: list[dict[str, object]] = []
    for offset, step in enumerate(steps, 1):
        kind, _, name = step.partition(" ")
        event: dict[str, object] = {"offset": offset, "kind": kind}
        if name:
            event["name"] = name
        events.append(event)
    return {"schema": "jev-playback-trace/v1", "advisory": deepcopy(ADVICE), "events": events}


def test_clear_only_affects_outstanding_marks_and_correction_snapshots_once() -> None:
    raw = trace("queue a", "queue b", "clear", "queue c", "mark c", "correction",
                "mark b", "mark a", "queue d", "correction")
    assert audit_playback(ADVICE, raw) == {
        "schema": "jev-playback-audit/v1", "queued": 4, "completed": 1, "ambiguous": 2,
        "pending": 1, "stale_queues": 1, "repeat_queues": 3, "superseded_pending": 2, "needs_review": True,
    }


def test_correction_timing_matters_even_with_one_clean_mark() -> None:
    for steps, stale, pending in (
        (("clear", "queue a", "mark a", "correction"), 0, 0),
        (("queue a", "correction", "mark a"), 0, 1),
        (("correction", "queue a", "mark a"), 1, 0),
    ):
        report = audit_playback(ADVICE, trace(*steps))
        assert report["completed"] == 1 and report["pending"] == 0
        assert (report["stale_queues"], report["superseded_pending"]) == (stale, pending)
        assert report["needs_review"] is bool(stale or pending)


def test_no_queue_missing_mark_clear_and_repeats_need_review() -> None:
    for steps in ((), ("queue a",), ("queue a", "clear", "mark a"), ("queue a", "mark a", "queue b", "mark b")):
        assert audit_playback(ADVICE, trace(*steps))["needs_review"] is True
    assert audit_playback(ADVICE, trace(*(["clear"] * 64)))["queued"] == 0


def test_requires_a_matching_suggestion_with_exact_json_types() -> None:
    abstain = dict(ADVICE, advisory={"status": "abstained", "resource": None})
    with pytest.raises(ValueError):
        audit_playback(abstain, dict(trace(), advisory=abstain))
    for offset in (True, 1.0, 2):
        changed = dict(ADVICE, evidence={"through_offset": offset})
        with pytest.raises(ValueError):
            audit_playback(ADVICE, dict(trace(), advisory=changed))


def test_rejects_malformed_or_unmatched_events() -> None:
    for raw in (
        dict(trace(), extra=True), dict(trace(), schema="unknown"), trace(*(["clear"] * 65)),
        trace("clear a"), trace("queue"), trace("queue A"), trace("queue " + "a" * 33), trace("unknown"),
        trace("mark a", "queue a"), trace("queue a", "mark b"), trace("queue a", "mark a", "mark a"),
        trace("queue a", "mark a", "queue a"), trace("correction a"),
        *(dict(trace(), events=[{"kind": "clear", "offset": value}]) for value in (True, 1.0, 0, 2)),
    ):
        with pytest.raises(ValueError):
            audit_playback(ADVICE, raw)
