"""Interrupt and finish a fictional joint replay. No model, provider or audio."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from context_trial_demo import HERE, run
from joint_demo import CUES, scripted_reply


def record(path: Path, requests: list[bytes]) -> None:
    # Deliberately omit the trailing LF to exercise the join between parts.
    with path.open("xb") as out:
        for i, line in enumerate(requests):
            packet = json.loads(line)
            packet["response"] = scripted_reply(packet.pop("arguments"))
            if i:
                out.write(b"\n")
            out.write(json.dumps(packet).encode("utf-8"))


def replay(root: Path) -> dict[str, object]:
    context = root / "context.jsonl"
    with context.open("x", encoding="utf-8") as out:
        for key, cue in CUES.items():
            print(json.dumps({"utterance_id": key, "prior_context": cue}), file=out)
    inputs = ("--moonshine", HERE / "moonshine.jsonl", "--nemo", HERE / "nemo.jsonl", "--context", context)
    requests, pending = root / "requests.jsonl", root / "pending.jsonl"
    first, rest, combined = root / "first.jsonl", root / "rest.jsonl", root / "combined.jsonl"
    run("joint_choice", *inputs, "--requests", requests, "--allow-raw-text")
    packets = requests.read_bytes().splitlines()
    record(first, packets[:2])

    # A pending report is a successful checkpoint, but intentionally exits 1.
    result = subprocess.run(
        [sys.executable, "-B", "-S", "-m", "jev_mcp.joint_resume", *inputs,
         "--part", first, "--requests", pending, "--allow-raw-text"],
        cwd=HERE.parents[1], capture_output=True, timeout=30,
    )
    partial = json.loads(result.stdout)
    if result.returncode != 1 or partial != {"clips": 3, "completed": 2, "pending": 1}:
        raise ValueError("unexpected partial trial")
    missing = pending.read_bytes().splitlines()
    if missing != packets[2:]:
        raise ValueError("expected only the final request")
    record(rest, missing)
    complete = json.loads(run("joint_resume", *inputs, "--part", first, "--part", rest,
                              "--combined", combined, "--allow-raw-text"))
    if complete != {"clips": 3, "completed": 3, "pending": 0}:
        raise ValueError("incomplete trial")

    score = run("joint_choice", *inputs, "--replies", combined, "--references", HERE / "references.jsonl", "--matched")
    return {"partial": partial, "complete": complete, "score": json.loads(score)}


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit("Usage: python -B -S examples/paired/joint_resume_demo.py")
    try:
        with TemporaryDirectory() as temp:
            report = replay(Path(temp).resolve())
    except (OSError, ValueError, KeyError, StopIteration, subprocess.SubprocessError):
        sys.exit("Could not resume the fictional joint trial.")
    print(json.dumps(report, indent=2))
