"""Build a standalone HTML lab from five real, provider-free CLI runs."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
TARGET = HERE / "fictional-lab.html"
TOKEN = "__CLI_RECEIPTS__"


def replay(*args: str) -> dict[str, Any]:
    result = subprocess.run(
        [sys.executable, "-B", "-S", "-m", "jev_mcp.lending_clarification", *args],
        cwd=ROOT,
        capture_output=True,
        check=True,
        timeout=10,
    )
    receipt: object = json.loads(result.stdout)
    if (
        not isinstance(receipt, dict)
        or receipt.get("schema") != "jev-lending-clarification/v1"
        or receipt.get("mode") != "shadow_only"
    ):
        raise ValueError("unexpected planner receipt")
    return receipt


def build() -> bytes:
    case = str(HERE / "fictional.json")
    choice = str(HERE / "scripted-choice.json")
    open_args = (case, "--choice", choice)
    initial = replay(*open_args)
    no_question = replay(str(HERE / "no-discriminator.json"))
    suggestion = initial["suggestion"]
    if (
        initial["status"] != "question_suggested"
        or initial["suggestion_basis"] != "recorded_choice"
        or not isinstance(suggestion, dict)
        or initial["recorded_answer"] is not None
        or no_question["status"] != "no_discriminating_question"
        or no_question["suggestion"] is not None
        or no_question["recorded_answer"] is not None
    ):
        raise ValueError("unexpected fictional scenario")

    snapshots = {"unanswered": initial, "no_question": no_question}
    for answer in ("yes", "no", "unknown"):
        receipt = replay(*open_args, "--asked", suggestion["id"], "--answer", answer)
        if (
            receipt["case_sha256"] != initial["case_sha256"]
            or receipt["suggestion"] != suggestion
            or receipt["suggestion_basis"] != initial["suggestion_basis"]
            or receipt["recorded_answer"] != answer
        ):
            raise ValueError("inconsistent answer receipt")
        snapshots[answer] = receipt

    template = (HERE / "_lab-template.html").read_text(encoding="utf-8")
    if template.count(TOKEN) != 1:
        raise ValueError("missing or repeated receipt placeholder")
    payload = json.dumps(snapshots, ensure_ascii=True, separators=(",", ":")).replace("<", "\\u003c")
    return template.replace(TOKEN, payload).encode("utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Check the committed HTML without writing.")
    mode.add_argument("--write", action="store_true", help="Regenerate the committed example HTML.")
    args = parser.parse_args()
    try:
        data = build()
        if args.check:
            if TARGET.read_bytes() != data:
                print("STALE: run build_lab.py --write to regenerate the fictional lab.", file=sys.stderr)
                return 2
        elif args.write:
            TARGET.write_bytes(data)
        else:
            sys.stdout.buffer.write(data)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        print("INVALID: could not generate the fictional lab from the current CLI and fixtures.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
