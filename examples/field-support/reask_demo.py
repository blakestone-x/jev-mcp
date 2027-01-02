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
    if len(sys.argv) != 1:
        print("Usage: python -B -S examples/field-support/reask_demo.py", file=sys.stderr)
        return 2
    try:
        plan = replay("--plan")
        report = replay("--followup", DATA / "followup.json")
        questions = json.loads((DATA / "review.json").read_bytes())["case"]["fields"]
        lines = ["Museum booking (scripted demo; no live calls)", "Ask only about disagreements:"]
        for field in plan["fields"]:
            lines.append(f"  {field}: {questions[field]['question']}")
        columns = ("questions", "correct", "wrong", "missed", "recovered", "lost")
        lines.append("\nPolicy       " + "".join(f"{name:>11}" for name in columns))
        for policy in ("top1", "disputed_only", "ask_all"):
            lines.append(f"{policy:<13}" + "".join(f"{report[policy][name]:11d}" for name in columns))
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        print("Could not replay the fictional follow-up.", file=sys.stderr)
        return 2
    print("\n".join(lines))
    print("Recovered and lost are relative to top1. A follow-up abstention counts as missed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
