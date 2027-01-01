"""Replay two fictional joint Choices. Neither decoder nor a provider runs."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from context_trial_demo import HERE, run

CUES = {
    "bell-01": "The next sound is a bell.",
    "wind-03": "The broadcast is starting.",
    "box-02": "The clerk has only the blue box left.",
}


def scripted_reply(arguments: dict[str, Any]) -> dict[str, object]:
    """Select the blue box by its offered ID, never by assuming a fixed rank."""
    criteria = arguments["questions"]["context_fit"]["criteria"]
    pick = "abstain"
    if "blue box" in arguments["state"]["recent_context"]:
        pick = next(key for key, text in criteria.items() if text == "Open blue box.")
    return {"ok": True, "answers": {"context_fit": {
        "type": "choice", "choice": pick, "confidence": 1.0,
        "probabilities": {key: float(key == pick) for key in criteria},
    }}}


def prepare(root: Path, name: str, nemo: Path) -> tuple[str | Path, ...]:
    requests, replies = root / f"{name}-requests.jsonl", root / f"{name}-replies.jsonl"
    inputs = ("--moonshine", HERE / "moonshine.jsonl", "--nemo", nemo, "--context", root / "context.jsonl")
    run("joint_choice", *inputs, "--requests", requests, "--allow-raw-text")
    with replies.open("x", encoding="utf-8") as out:
        for line in requests.read_bytes().splitlines():
            packet = json.loads(line)
            packet["response"] = scripted_reply(packet.pop("arguments"))
            print(json.dumps(packet), file=out)
    return *inputs, "--replies", replies


def replay(root: Path) -> dict[str, object]:
    with (root / "context.jsonl").open("x", encoding="utf-8") as out:
        for key, cue in CUES.items():
            print(json.dumps({"utterance_id": key, "prior_context": cue}), file=out)

    original, stress = HERE / "nemo.jsonl", root / "stress.jsonl"
    with stress.open("x", encoding="utf-8") as out:
        for line in original.read_bytes().splitlines():
            row = json.loads(line)
            if row["utterance_id"] == "bell-01":
                row["beams"][1][0] = "Ringing bell."
            print(json.dumps(row), file=out)

    # Finish both sets of replies before consulting references.
    runs = {"original": prepare(root, "original", original), "stress": prepare(root, "stress", stress)}
    return {
        name: json.loads(run("joint_choice", *args, "--references", HERE / "references.jsonl"))
        for name, args in runs.items()
    }


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit("Usage: python -B -S examples/paired/joint_demo.py")
    try:
        with TemporaryDirectory() as temp:
            report = replay(Path(temp).resolve())
    except (OSError, ValueError, KeyError, IndexError, StopIteration, subprocess.SubprocessError):
        sys.exit("Could not replay the fictional joint Choices.")
    print(json.dumps(report, indent=2))
