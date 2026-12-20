"""Prepare a reviewer Choice or replay it against the pinned fictional Decision Delta report."""

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MAX_BYTES = 16 * 1024
OWNER = "scan_quality"  # Fictional operator assignment; not inferred from the report.
CRITERIA = {
    "scan_quality": "Review acceptance of image defects and the OCR review rule.",
    "evaluation_data": "Review the evaluation inputs, labels, or export alignment.",
    "abstain": "No advisory reviewer recommendation.",
}


def read(path):
    if not path.is_file():
        raise ValueError
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=reject_constant)


def unique(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError
        data[key] = value
    return data


def reject_constant(_):
    raise ValueError


def stable(data):
    # Exact JSON types rather than Python equality (False == 0).
    return json.dumps(data, sort_keys=True, allow_nan=False)


def recorded_choice(reply):
    if not isinstance(reply, dict) or type(reply.get("ok")) is not bool:
        raise ValueError
    if not reply["ok"]:
        if not isinstance(reply.get("error"), str) or not reply["error"].strip() or "answers" in reply:
            raise ValueError
        return None, "recorded_failure"
    answers = reply.get("answers")
    if not isinstance(answers, dict) or set(answers) != {"reviewer"}:
        raise ValueError
    answer = answers["reviewer"]
    if not isinstance(answer, dict) or set(answer) != {"type", "choice", "confidence", "probabilities"}:
        raise ValueError
    selected, probs = answer["choice"], answer["probabilities"]
    if (answer["type"] != "choice" or not isinstance(selected, str) or selected not in CRITERIA
            or not isinstance(probs, dict) or set(probs) != set(CRITERIA)):
        raise ValueError
    if any(type(n) not in (int, float) or not 0 <= n <= 1 for n in [*probs.values(), answer["confidence"]]):
        raise ValueError
    if any(prob > probs[selected] for prob in probs.values()):
        raise ValueError
    if selected == "abstain":
        return None, "recorded_abstention"
    return selected, "agrees" if selected == OWNER else "disagrees"


def choice_arguments(report):
    return {
        "state": {
            "fixture": "fictional-ocr-review",
            "gate": report["gate"],
            "matched": report["matched"],
            "changed": report["changed"],
            "observed": "One previously review-bound scan was accepted by the candidate.",
        },
        "questions": {
            "reviewer": {
                "type": "choice",
                "instructions": "Recommend a human queue to inspect first. Do not decide whether to release.",
                "criteria": CRITERIA,
            },
        },
    }


def release_review(decision, verification):
    """Compose only the exact two fictional Test Receipt cases this tutorial supports."""
    snapshot = stable(verification)
    full = snapshot == stable(read(HERE / "test-full.json"))
    if not full and snapshot != stable(read(HERE / "test-partial.json")):
        raise ValueError
    blockers = ["decision_delta"]
    if not full:
        blockers.append("test_receipt")
    return {
        "schema": "jev-fictional-release-review/v1",
        "release_status": "blocked",
        "blockers": blockers,
        "decision_review": decision,
        "test_verification": verification,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("report", type=Path, help="counts-only audit from the pinned fictional fixture")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--request", action="store_true", help="print SDK/MCP arguments; make no call")
    mode.add_argument("--reply", type=Path, help="local recorded application reply; omit for unavailable")
    parser.add_argument("--test-verification", type=Path, help="counts-only verify stdout from the fictional test run")
    args = parser.parse_args()
    if args.request and args.test_verification is not None:
        parser.error("--request cannot consume test verification")
    try:
        report = read(args.report)
        if stable(report) != stable(read(HERE / "fictional-delta.json")):
            raise ValueError
        if args.request:
            payload = choice_arguments(report)
        else:
            selected, relation = recorded_choice(read(args.reply)) if args.reply else (None, "unavailable")
            payload = {
                "schema": "jev-fictional-review-handoff/v1",
                "gate": report["gate"],
                "gate_exit": 1,
                "matched": report["matched"],
                "changed": report["changed"],
                "blocked_transitions": [row for row in report["transitions"] if row["blocked"]],
                "operator_queue": OWNER,
                "advisory_queue": selected,
                "advisory_status": relation,
            }
            if args.test_verification is not None:
                payload = release_review(payload, read(args.test_verification))
        print(json.dumps(payload, indent=2))
    except (ValueError, OSError, RecursionError, OverflowError):
        if args.test_verification is not None:
            message = "INVALID: expected pinned fictional decision and test evidence and an optional Choice reply"
        else:
            message = "INVALID: expected the pinned fictional audit and an optional bounded Choice reply"
        print(message, file=sys.stderr)
        return 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
