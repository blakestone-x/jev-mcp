"""Render fictional transfer and playback CLI receipts as offline HTML."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from html import escape
from pathlib import Path
from string import Template
from typing import Any, cast

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
PAGE = HERE / "fictional-evidence.html"
LEG_NAMES = {"front-desk": "Front desk", "gallery": "Gallery desk"}


def read_replay(name: str) -> tuple[list[dict[str, Any]], dict[str, Any], str]:
    fixture = HERE / name
    result = subprocess.run(
        [sys.executable, "-B", "-S", "-m", "jev_mcp.transfer_continuity", fixture],
        cwd=ROOT, capture_output=True, check=True, timeout=10,
    )
    # The backend prints JSON. Canonicalize only the transport line separators
    # so an ordinary Windows subprocess generates the same LF HTML.
    receipt_text = result.stdout.decode("utf-8").replace("\r\n", "\n")
    receipt = json.loads(receipt_text)
    trace = json.loads(fixture.read_bytes())
    if (
        receipt["schema"] != "jev-transfer-continuity/v1"
        or receipt["mode"] != "shadow_only"
        or receipt["call"] != trace["focus_call"]
        or receipt["through_offset"] != trace["through_offset"]
    ):
        raise ValueError("unexpected transfer receipt")
    return trace["events"], receipt, receipt_text


def flatten(events: list[dict[str, Any]]) -> list[tuple[int, str]]:
    # Intentionally naive comparison only. The display of scoped evidence
    # below uses the CLI's references instead of deciding what to retain.
    return [(event["offset"], event["text"]) for event in events if event.get("final") is True]


def quote(events: list[dict[str, Any]], report: dict[str, Any], ref: dict[str, Any]) -> str:
    offset = cast(int, ref["offset"])
    row = events[offset - 1]
    if (
        row["offset"] != offset
        or row["call"] != report["call"]
        or row["leg"] != ref["leg"]
        or row["seq"] != ref["seq"]
        or row["kind"] != "segment"
        or row["final"] is not True
    ):
        raise ValueError("receipt references different fictional evidence")
    return (
        f'<li><span class="cite">{escape(LEG_NAMES[ref["leg"]])} · offset {offset}</span>'
        f'<blockquote>{escape(row["text"])}</blockquote></li>'
    )


def card(
    label: str, name: str, events: list[dict[str, Any]], report: dict[str, Any], raw: str, last_offset: int,
) -> str:
    if not report["transfers"] or not report["current_evidence"] or not report["prior_evidence"]:
        raise ValueError("expected both prior and current evidence around a cutover")
    current = "".join(quote(events, report, ref) for ref in report["current_evidence"])
    prior = "".join(quote(events, report, ref) for ref in report["prior_evidence"])
    transfers = "".join(
        f'<li><span>Cutover · offset {item["offset"]}</span>'
        f'<strong>{escape(LEG_NAMES[item["from_leg"]])} to {escape(LEG_NAMES[item["to_leg"]])}</strong></li>'
        for item in report["transfers"]
    )
    last_label = escape(LEG_NAMES[events[last_offset - 1]["leg"]])
    listed = any(ref["offset"] == last_offset for ref in report["current_evidence"])
    last_status = "is listed as current" if listed else "is not listed as current"
    ignored = report["ignored"]
    return f"""
    <article class="card" aria-labelledby="case-{label}">
      <p class="eyebrow">Trace {label}</p>
      <h3 id="case-{label}">{escape(name)}</h3>
      <div class="current">
        <h4>Current evidence</h4>
        <ul class="quotes">{current}</ul>
      </div>
      <ul class="transfers">{transfers}</ul>
      <div class="prior">
        <h4>Prior evidence · kept separate</h4>
        <ul class="quotes">{prior}</ul>
      </div>
      <p class="last">The last final line is labeled <strong>{last_label}</strong> and {last_status}.</p>
      <p class="last">Ignored: {ignored["late_sealed_segments"]} late from a sealed leg,
        {ignored["tentative_segments"]} tentative, {ignored["duplicate_finals"]} repeated final,
        {ignored["unrelated_events"]} unrelated events.</p>
      <details>
        <summary>Read the text-free CLI receipt for Trace {label}</summary>
        <pre id="receipt-{label}">{escape(raw, quote=False)}</pre>
      </details>
    </article>
    """.strip()


def unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate playback field")
    return fields


def playback_slots() -> dict[str, str]:
    result = subprocess.run(
        [sys.executable, "-B", "-S", HERE / "replay_playback.py", "--timeline"],
        cwd=ROOT, capture_output=True, check=True, timeout=15,
    )
    if len(result.stdout) > 16 * 1024:
        raise ValueError("unexpected playback timeline size")
    timeline = json.loads(result.stdout.decode("utf-8"), object_pairs_hook=unique_fields)

    # Pin the three stories described by the page, not a second playback solver.
    clean = {
        "schema": "jev-playback-audit/v1", "queued": 1, "completed": 1, "ambiguous": 0, "pending": 0,
        "stale_queues": 0, "repeat_queues": 0, "superseded_pending": 0, "needs_review": False,
    }
    cleared = dict(clean, completed=0, ambiguous=1, needs_review=True)
    stale = dict(clean, queued=2, completed=2, stale_queues=1, repeat_queues=1, superseded_pending=1, needs_review=True)
    expected = {
        "clean": {"events": ["queue", "mark"], "report": clean, "exit_code": 0},
        "cleared": {"events": ["queue", "clear", "mark"], "report": cleared, "exit_code": 1},
        "stale": {"events": ["queue", "correction", "mark", "queue", "mark"], "report": stale, "exit_code": 1},
    }
    # JSON comparison distinguishes false, 0 and 0.0 without depending on key order.
    if json.dumps(timeline, sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise ValueError("unexpected playback timeline")

    labels = {"queue": "Queued", "mark": "Mark returned", "clear": "Cleared", "correction": "Correction"}
    slots: dict[str, str] = {}
    for name, row in timeline.items():
        slots[f"{name}_events"] = "".join(
            f'<li class="event-{kind}">{labels[kind]}</li>' for kind in row["events"]
        )
        slots[f"{name}_receipt"] = escape(json.dumps(row["report"], indent=2), quote=False)
        slots[f"{name}_exit"] = str(row["exit_code"])
    return slots


def build() -> bytes:
    left, a, raw_a = read_replay("fictional.json")
    right, b, raw_b = read_replay("swapped-origin.json")
    flat_a, flat_b = flatten(left), flatten(right)
    active_a: list[str] = [left[ref["offset"] - 1]["text"] for ref in a["current_evidence"]]
    active_b: list[str] = [right[ref["offset"] - 1]["text"] for ref in b["current_evidence"]]
    if not flat_a or flat_a != flat_b or not active_a or not active_b or active_a == active_b:
        raise ValueError("the two fixtures no longer demonstrate the same flat but different scoped evidence")
    last_offset, last_text = flat_a[-1]
    flattened = "".join(f"<li>{escape(line)}</li>" for _, line in flat_a)
    template = Template((HERE / "_evidence-template.html").read_text(encoding="utf-8"))
    html = template.substitute(
        last_final=escape(last_text), flat_list=flattened, offset=last_offset,
        case_a=card("A", "Original leg labels", left, a, raw_a, last_offset),
        case_b=card("B", "Last two labels swapped", right, b, raw_b, last_offset),
        **playback_slots(),
    )
    return html.encode("utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--write", action="store_true", help="Regenerate the checked-in example.")
    modes.add_argument("--check", action="store_true", help="Verify exact checked-in bytes without writing.")
    args = parser.parse_args()
    try:
        html = build()
        if args.check:
            if PAGE.read_bytes() != html:
                print("STALE: run build_evidence.py --write to rebuild the museum example.", file=sys.stderr)
                return 2
        elif args.write:
            PAGE.write_bytes(html)
        else:
            sys.stdout.buffer.write(html)
    except (ValueError, KeyError, IndexError, TypeError, OSError, RecursionError, subprocess.SubprocessError):
        print("INVALID: could not build the museum example from the fictional CLI replays.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
