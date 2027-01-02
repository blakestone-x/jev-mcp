"""Compare scripted follow-up policies for one fictional museum booking."""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

DATA = Path(__file__).resolve().with_name("consensus")


def replay(*options: str | Path) -> dict[str, Any]:
    command = [
        sys.executable, "-B", "-S", "-m", "jev_mcp.field_consensus", DATA / "review.json",
        "--nemo", DATA / "nemo.jsonl",
        "--recorded", DATA / "first-args.json", DATA / "first-result.json",
        "--recorded", DATA / "second-args.json", DATA / "second-result.json",
        *options,
    ]
    return json.loads(subprocess.check_output(command, cwd=DATA.parents[2], timeout=30))


def main() -> int:
    if sys.argv[1:] not in ([], ["--partial"]):
        print("Usage: python -B -S examples/field-support/reask_demo.py [--partial]", file=sys.stderr)
        return 2
    try:
        plan = replay("--plan")
        questions = json.loads((DATA / "review.json").read_bytes())["case"]["fields"]
        lines = ["Museum booking (scripted demo; no live calls)", "Ask only about disagreements:"]
        for field in plan["fields"]:
            lines.append(f"  {field}: {questions[field]['question']}")
        partial = bool(sys.argv[1:])
        if partial:
            report = replay("--partial", DATA / "partial.json")
            columns = ("questions", "unknown", "correct_min", "correct_max")
            delta = report["disputed_minus_all"]
            low, high = delta["min"], delta["max"]
            gap = f"fixed at {low:+d}" if low == high else f"{low:+d} to {high:+d}"
            note = (f"Correct fields (disputed_only minus ask_all): {gap}.\n"
                    "Unknown answers shared by both policies cancel in the difference.")
        else:
            report = replay("--followup", DATA / "followup.json")
            columns = ("questions", "correct", "wrong", "missed", "recovered", "lost")
            note = "Recovered and lost are relative to top1. A follow-up abstention counts as missed."
        width = 14 if partial else 11
        lines.append("\nPolicy       " + "".join(f"{name:>{width}}" for name in columns))
        for policy in ("top1", "disputed_only", "ask_all"):
            lines.append(f"{policy:<13}" + "".join(f"{report[policy][name]:{width}d}" for name in columns))
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        print("Could not replay the fictional follow-up.", file=sys.stderr)
        return 2
    print("\n".join(lines))
    print(note)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
