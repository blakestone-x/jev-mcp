"""Replay fictional Moonshine candidates and scripted Choices. No decoder or provider runs."""

import json
import subprocess
import sys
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


def fixtures(directory: Path) -> None:
    """Build both completed manifests in a fresh directory without consulting references."""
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

    arms: dict[str, list[dict[str, str]]] = {"neutral": [], "prior": []}
    for line in packets.read_bytes().splitlines():
        packet = json.loads(line)
        key, arm = packet["utterance_id"], packet["arm"]
        obs, request, reply = (directory / f"{arm}-{key}-{role}.json" for role in ("obs", "request", "reply"))
        obs.write_text(json.dumps(packet["observation"]), encoding="utf-8")
        request.write_text(json.dumps(packet["prepared_request"]), encoding="utf-8")
        answer = {"type": "choice", "choice": "abstain"}
        if arm == "prior" and key in ("wind-03", "bell-01"):
            answer = {"type": "choice", "choice": "h2", "confidence": 0.90,
                      "probabilities": {"h1": 0.05, "h2": 0.90, "abstain": 0.05}}
        reply.write_text(json.dumps({"ok": True, "answers": {"context_fit": answer}}), encoding="utf-8")
        arms[arm].append({"utterance_id": key, "observation": obs.name, "prepared_request": request.name,
                          "choice_response": reply.name})
    for arm, cases in arms.items():
        manifest = {"schema": "jev-choice-completed/v1", "cases": cases}
        (directory / f"{arm}.json").write_text(json.dumps(manifest), encoding="utf-8")


def main() -> None:
    try:
        with TemporaryDirectory() as temp:
            directory = Path(temp).resolve()
            fixtures(directory)
            report = run("context_trial", "--moonshine", HERE / "moonshine.jsonl", "--plan", directory / "plan.jsonl",
                         "--references", HERE / "references.jsonl", "--neutral", directory / "neutral.json",
                         "--prior", directory / "prior.json", "--receipt", directory / "receipt.json")
    except (OSError, KeyError, ValueError, subprocess.SubprocessError):
        sys.exit("Could not replay the fictional context trial.")
    sys.stdout.buffer.write(report)


if __name__ == "__main__":
    main()
