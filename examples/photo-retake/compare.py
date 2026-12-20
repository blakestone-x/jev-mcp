"""Compare bound photo-retake replay with a deliberately permissive slot-only model."""

import argparse
import json
import sys
from pathlib import Path

from replay import ReplayError, read_fixture, replay


def compare(document):
    current = {}
    baseline_ready = set()
    prior_unsupported = set()
    differences = []
    unsupported_events = 0
    unsupported_frames = 0
    differing_run_frames = 0

    def observe(index, event, disposition, gated_ready):
        nonlocal prior_unsupported, unsupported_events, unsupported_frames, differing_run_frames
        slot = event["slot"]
        kind = event["type"]
        if kind == "capture":
            current[slot] = event["attempt"]
            baseline_ready.discard(slot)
        elif kind == "reply" and disposition != "duplicate":
            # Intentional contrast: trust a completed verdict by slot only.
            # Neither a duplicate nor a timeout is new verdict evidence.
            if event["verdict"] == "usable":
                baseline_ready.add(slot)
            else:
                baseline_ready.discard(slot)

        unsupported = baseline_ready - gated_ready
        withheld = gated_ready - baseline_ready
        new = unsupported - prior_unsupported
        prior_unsupported = unsupported
        unsupported_events += bool(new)
        unsupported_frames += bool(unsupported)
        required = len(document["slots"])
        baseline_run = len(baseline_ready) == required
        bound_run = len(gated_ready) == required
        differing_run_frames += baseline_run != bound_run
        if unsupported or withheld:
            differences.append({
                "event_index": index,
                "event": kind,
                "slot": slot,
                "event_attempt": event["attempt"],
                "current_attempt": current[slot],
                "reply": event.get("reply"),
                "gated_event_disposition": disposition,
                "new_unsupported_ready_slots": sorted(new),
                "unsupported_ready_slots": sorted(unsupported),
                "withheld_ready_slots": sorted(withheld),
                "baseline_run_ready": baseline_run,
                "gated_run_ready": bound_run,
            })

    receipt = replay(document, observe=observe)
    return {
        "schema": "jev-photo-retake-differential/v1",
        "source": "fictional",
        "baseline": "latest-unique-reply-by-slot",
        "event_count": len(receipt["trace"]),
        "unsupported_ready_events": unsupported_events,
        "unsupported_ready_frames": unsupported_frames,
        "differing_run_ready_frames": differing_run_frames,
        "final": {
            "baseline_ready_slots": sorted(baseline_ready),
            "gated_ready_slots": sorted(row["slot"] for row in receipt["slots"] if row["status"] == "ready"),
            "baseline_run_ready": len(baseline_ready) == len(receipt["slots"]),
            "gated_run_ready": receipt["ready"],
        },
        "differences": differences,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("fixture", type=Path, help="one bounded fictional event trace")
    args = parser.parse_args()
    try:
        report = compare(read_fixture(args.fixture))
    except ReplayError as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError, RecursionError):
        print("INVALID: could not read fictional fixture", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
