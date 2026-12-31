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
    arms: dict[str, list[dict[str, str]]] = {"neutral": [], "prior": []}
    with (directory / "plan.jsonl").open("x", encoding="utf-8") as plan:
        for line in (HERE / "moonshine.jsonl").read_bytes().splitlines():
            row = json.loads(line)
            key = row["utterance_id"]
            # Handwritten guard scores, not a conversion of Moonshine sequence scores.
            scores = [8000, 7800]
            print(json.dumps({"utterance_id": key, "prior_context": PRIORS[key], "acoustic_scores": scores}), file=plan)
            candidates = [
                {"id": f"h{i}", "text": text, "acoustic_score": score}
                for i, (text, score) in enumerate(zip(row["decoded_sequences"], scores, strict=True), 1)
            ]
            for arm, cases in arms.items():
                context = PRIORS[key] if arm == "prior" else "No prior context."
                observation = {"schema": "jev-nbest/v1", "context": context, "candidates": candidates}
                obs, request, reply = (directory / f"{arm}-{key}-{role}.json" for role in ("obs", "request", "reply"))
                obs.write_text(json.dumps(observation), encoding="utf-8")
                run("choice_prepare", "--observation", obs.resolve(), "--output", request.resolve(), "--allow-raw-text")
                answer = {"type": "choice", "choice": "abstain"}
                if arm == "prior" and key in ("wind-03", "bell-01"):
                    answer = {"type": "choice", "choice": "h2", "confidence": 0.90,
                              "probabilities": {"h1": 0.05, "h2": 0.90, "abstain": 0.05}}
                reply.write_text(json.dumps({"ok": True, "answers": {"context_fit": answer}}), encoding="utf-8")
                cases.append({"utterance_id": key, "observation": obs.name, "prepared_request": request.name,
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
                         "--prior", directory / "prior.json")
    except (OSError, KeyError, ValueError, subprocess.SubprocessError):
        sys.exit("Could not replay the fictional context trial.")
    sys.stdout.buffer.write(report)


if __name__ == "__main__":
    main()
