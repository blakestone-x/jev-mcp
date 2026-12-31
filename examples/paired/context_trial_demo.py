"""Replay fictional Moonshine candidates and scripted Choices. No decoder or provider runs."""

import argparse
import json
import subprocess
import sys
from hashlib import sha256
from itertools import islice
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
PRIORS = {
    "wind-03": "The weather station is listing outdoor conditions.",
    "bell-01": "The previous cue described a ringing alarm.",
    "box-02": "The clerk is checking packages.",
}


def run(module: str, *args: str | Path) -> bytes:
    return subprocess.run(
        [sys.executable, "-B", "-S", "-m", f"jev_mcp.{module}", *args],
        cwd=HERE.parents[1], capture_output=True, check=True, timeout=30,
    ).stdout


def prepare(directory: Path) -> Path:
    """Prepare private packets without consulting references."""
    directory = directory.resolve()
    plan = directory / "plan.jsonl"
    with plan.open("x", encoding="utf-8") as stream:
        for key, prior in PRIORS.items():
            # Handwritten guard scores, not a conversion of Moonshine sequence scores.
            row = {"utterance_id": key, "prior_context": prior, "acoustic_scores": [8000, 7800]}
            print(json.dumps(row), file=stream)

    packets = directory / "requests.jsonl"
    receipt = run("context_prepare", "--moonshine", HERE / "moonshine.jsonl", "--plan", plan,
                  "--requests", packets, "--allow-raw-text")
    (directory / "receipt.json").write_bytes(receipt)

    return packets


def scripted_reply(key: str, arm: str) -> dict[str, object]:
    answer: dict[str, object] = {"type": "choice", "choice": "abstain"}
    if arm == "prior" and key in ("wind-03", "bell-01"):
        answer = {"type": "choice", "choice": "h2", "confidence": 0.90,
                  "probabilities": {"h1": 0.05, "h2": 0.90, "abstain": 0.05}}
    return {"ok": True, "answers": {"context_fit": answer}}


def write_replies(packets: Path, replies: Path, *, limit: int | None = None) -> None:
    # Read in binary mode: the packet digest includes the original trailing LF.
    with packets.open("rb") as source, replies.open("xb") as output:
        for line in islice(source, limit):
            packet = json.loads(line)
            key, arm = packet["utterance_id"], packet["arm"]
            row = {"utterance_id": key, "arm": arm, "packet_sha256": sha256(line).hexdigest(),
                   "choice_response": scripted_reply(key, arm)}
            output.write(json.dumps(row).encode("utf-8") + b"\n")


def fixtures(directory: Path) -> None:
    """Build equivalent completed-case manifests for the separate-file replay tests."""
    packets = prepare(directory)
    arms: dict[str, list[dict[str, str]]] = {"neutral": [], "prior": []}
    for line in packets.read_bytes().splitlines():
        packet = json.loads(line)
        key, arm = packet["utterance_id"], packet["arm"]
        obs, request, reply = (directory / f"{arm}-{key}-{role}.json" for role in ("obs", "request", "reply"))
        obs.write_text(json.dumps(packet["observation"]), encoding="utf-8")
        request.write_text(json.dumps(packet["prepared_request"]), encoding="utf-8")
        reply.write_text(json.dumps(scripted_reply(key, arm)), encoding="utf-8")
        arms[arm].append({"utterance_id": key, "observation": obs.name, "prepared_request": request.name,
                          "choice_response": reply.name})
    for arm, cases in arms.items():
        manifest = {"schema": "jev-choice-completed/v1", "cases": cases}
        (directory / f"{arm}.json").write_text(json.dumps(manifest), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--resume", action="store_true", help="stop after three replies, then finish the missing ones")
    args = parser.parse_args()
    try:
        with TemporaryDirectory() as temp:
            directory = Path(temp).resolve()
            replies = directory / "replies.jsonl"
            packets = prepare(directory)
            trial = ("--moonshine", HERE / "moonshine.jsonl", "--plan", directory / "plan.jsonl",
                     "--receipt", directory / "receipt.json")
            if args.resume:
                # Each case has two consecutive packets: one pair done, one half done, one untouched.
                partial, missing, rest = (directory / f"{name}.jsonl" for name in ("partial", "missing", "rest"))
                write_replies(packets, partial, limit=3)
                counts = run("context_resume", *trial, "--replies", partial, "--missing", missing, "--allow-raw-text")
                write_replies(missing, rest)
                replies.write_bytes(partial.read_bytes() + rest.read_bytes())
            else:
                write_replies(packets, replies)
            report = run("context_trial", *trial, "--references", HERE / "references.jsonl", "--replies", replies)
            if args.resume:
                print(json.dumps({"resume": json.loads(counts), "trial": json.loads(report)}, indent=2))
                return
    except (OSError, KeyError, ValueError, subprocess.SubprocessError):
        sys.exit("Could not replay the fictional context trial.")
    sys.stdout.buffer.write(report)


if __name__ == "__main__":
    main()
