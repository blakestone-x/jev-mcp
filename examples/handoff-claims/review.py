"""Audit fictional handoffs offline. Optional Choice replay labels the draft, not the evidence."""

import argparse
import json
import sys
from pathlib import Path

from claims import audit

MAX_BYTES = 64 * 1024


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def read(path):
    if not path.is_file():
        raise ValueError("expected a regular file")
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("file exceeds 64 KiB")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def fields(data, *names):
    if not isinstance(data, dict) or data.keys() != set(names):
        raise ValueError(f"expected exactly: {', '.join(names)}")


def request(draft, rows):
    criteria = {f"{row['scope']}_{row['percent']}": f"{row['percent']}% of {row['scope']} traffic" for row in rows}
    criteria["abstain"] = "No single unambiguous match."
    question = {
        "type": "choice",
        "instructions": (
            "Identify the scope and percentage claimed, not whether it happened. "
            "Abstain if the draft names zero or multiple claims, is unclear or has no exact match."
        ),
        "criteria": criteria,
    }
    return {"state": draft, "questions": {"draft_claim": question}}


def metadata(reply):
    fields(reply, "ok", "answers", "model", "usage", "latency_ms")
    if not isinstance(reply["model"], str) or not reply["model"].strip():
        raise ValueError("invalid model")
    usage = reply["usage"]
    fields(usage, "input_tokens", "output_tokens", "est_cost_usd")
    for count in (usage["input_tokens"], usage["output_tokens"]):
        if count is not None and (type(count) is not int or count < 0):
            raise ValueError("invalid token count")
    cost = usage["est_cost_usd"]
    if cost is not None and (type(cost) not in (int, float) or not 0 <= cost < float("inf")):
        raise ValueError("invalid cost")
    if type(reply["latency_ms"]) not in (int, float) or not 0 <= reply["latency_ms"] < float("inf"):
        raise ValueError("invalid latency")


def replay(recording, expected):
    fields(recording, "request", "reply")
    if recording["request"] != expected:
        raise ValueError("recorded request does not match this draft and its options")
    criteria = expected["questions"]["draft_claim"]["criteria"]
    reply = recording["reply"]
    if not isinstance(reply, dict) or reply.get("ok") is not True:
        raise ValueError("expected a successful application reply")
    if reply.keys() != {"ok", "answers"}:
        metadata(reply)
    fields(reply["answers"], "draft_claim")
    answer = reply["answers"]["draft_claim"]
    fields(answer, "type", "choice", "confidence", "probabilities")
    choice = answer["choice"]
    if answer["type"] != "choice" or not isinstance(choice, str) or choice not in criteria:
        raise ValueError("expected an offered Choice")
    # Require a complete distribution in this replay fixture, even though the SDK permits sparse answers.
    probs = answer["probabilities"]
    fields(probs, *criteria)
    if any(type(n) not in (int, float) or not 0 <= n <= 1 for n in [answer["confidence"], *probs.values()]):
        raise ValueError("expected numbers between 0 and 1")
    if abs(sum(probs.values()) - 1) > 1e-6 or probs[choice] != max(probs.values()):
        raise ValueError("inconsistent Choice distribution")
    return choice


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("case", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--request", action="store_true", help="print jev_ask arguments without sending them")
    mode.add_argument("--reply", type=Path, help="label the draft with a saved Choice reply")
    parser.add_argument(
        "--html",
        action="store_true",
        help="print an evidence report without draft text (up to 256 events, 128 characters per ID; no --request)",
    )
    args = parser.parse_args()
    if args.html and args.request:
        parser.error("--html cannot be combined with --request")
    try:
        case = read(args.case)
        fields(case, "events", "draft")
        draft = case["draft"]
        if not isinstance(draft, str) or not draft.strip():
            raise ValueError("expected nonblank draft text")
        draft.encode("utf-8")
        events = case["events"]
        if args.html:
            trace = []
            rows = audit(events, trace=trace)
            # A long active approval ID can recur throughout the trace.
            if len(events) > 256 or any(len(event["id"]) > 128 for event in events):
                raise ValueError("HTML supports up to 256 events and IDs up to 128 characters")
        else:
            rows = audit(events)
        if not rows:
            raise ValueError("expected at least one event")
        if args.request:
            result = request(draft, rows)
        else:
            advisory = "not_supplied"
            if args.reply is not None:
                advisory = replay(read(args.reply), request(draft, rows))
            if args.html:
                from report import render

                sys.stdout.buffer.write(render(rows, trace, advisory).encode("utf-8"))
                return
            result = {"rows": rows, "advisory": advisory}
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, OSError, RecursionError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
