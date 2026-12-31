"""Replay one fictional clarification, then simulate pickup from its shortlist."""

import json
import subprocess
import sys
from pathlib import Path

from pickup import simulate

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
QUESTION = "ask-usb-c"


def shortlist() -> list[str]:
    from jev_mcp.choice_capture import parse_document

    run = subprocess.run(
        [
            sys.executable, "-E", "-B", "-S", "-m", "jev_mcp.lending_clarification",
            HERE / "fictional.json", "--choice", HERE / "scripted-choice.json",
            "--asked", QUESTION, "--answer", "yes",
        ],
        cwd=ROOT, capture_output=True, check=True, timeout=10,
    )
    receipt = parse_document(run.stdout, "clarification receipt")
    suggestion = receipt.get("suggestion")
    options = receipt.get("remaining_options")
    if (
        receipt.get("schema") != "jev-lending-clarification/v1"
        or receipt.get("mode") != "shadow_only"
        or receipt.get("status") != "one_remaining"
        or receipt.get("suggestion_basis") != "recorded_choice"
        or not isinstance(suggestion, dict)
        or suggestion.get("id") != QUESTION
        or receipt.get("recorded_answer") != "yes"
        or not isinstance(options, list)
        or len(options) != 1
        or not isinstance(options[0], str)
    ):
        raise ValueError("unexpected clarification")
    return [options[0]]


def main() -> int:
    if len(sys.argv) > 2 or (len(sys.argv) == 2 and sys.argv[1].startswith("-")):
        print("usage: replay_pickup.py [scenario.json]", file=sys.stderr)
        return 2
    path = Path(sys.argv[1]) if len(sys.argv) == 2 else HERE / "pickup-worlds.json"
    # Use the same bounded, duplicate-rejecting reader as the clarification CLI.
    sys.path.insert(0, str(ROOT))
    from jev_mcp.lending_clarification import read

    try:
        scenario = read(path, "pickup worlds")
        report = simulate(shortlist(), scenario)
        print(json.dumps(report, indent=2, allow_nan=False))
    except (OSError, ValueError, RecursionError, subprocess.SubprocessError):
        print("replay_pickup: invalid scenario or clarification replay", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
