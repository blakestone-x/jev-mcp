"""Replay fictional Moonshine or NeMo candidates and scripted Choices. No decoder or provider runs."""

import json
import subprocess
import sys
from hashlib import sha256
from itertools import islice, permutations
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

Adapter = Literal["moonshine", "nemo"]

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


def freeze(
    directory: Path, *options: str | Path, order: tuple[str, ...] = tuple(PRIORS), rank_only: bool = False,
    adapter: Adapter = "moonshine",
) -> None:
    """Freeze the fictional plan without consulting references."""
    directory = directory.resolve()
    plan = directory / "plan.jsonl"
    # Neither mode converts decoder scores into acoustic confidence.
    guard = {"guard_mode": "rank_only"} if rank_only or adapter == "nemo" else {"acoustic_scores": [8000, 7800]}
    with plan.open("x", encoding="utf-8") as stream:
        for key, source in zip(PRIORS, order, strict=True):
            row = {"utterance_id": key, "prior_context": PRIORS[source], **guard}
            print(json.dumps(row), file=stream)

    receipt = run("context_prepare", f"--{adapter}", HERE / f"{adapter}.jsonl", "--plan", plan, *options)
    (directory / "receipt.json").write_bytes(receipt)


def prepare(directory: Path) -> Path:
    """Export raw packets only for the separate replay tests."""
    packets = directory.resolve() / "requests.jsonl"
    freeze(directory, "--requests", packets, "--allow-raw-text")
    return packets


def scripted_ask(request: dict[str, object]) -> bytes:
    """Pick h2 for weather or ringing cues; abstain otherwise. Not a model."""
    state = request["state"]
    if not isinstance(state, dict):
        raise ValueError("missing context")
    context = state["recent_context"]
    answer: dict[str, object] = {"type": "choice", "choice": "abstain"}
    if "weather" in context or "ringing" in context:
        answer = {"type": "choice", "choice": "h2", "confidence": 0.90,
                  "probabilities": {"h1": 0.05, "h2": 0.90, "abstain": 0.05}}
    return json.dumps({"ok": True, "answers": {"context_fit": answer}}).encode("utf-8")


def write_replies(packets: Path, replies: Path, *, limit: int | None = None) -> None:
    # Read in binary mode: the packet digest includes the original trailing LF.
    with packets.open("rb") as source, replies.open("xb") as output:
        for line in islice(source, limit):
            packet = json.loads(line)
            key, arm = packet["utterance_id"], packet["arm"]
            row = {"utterance_id": key, "arm": arm, "packet_sha256": sha256(line).hexdigest(),
                   "choice_response": json.loads(scripted_ask(packet["prepared_request"]))}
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
        reply.write_bytes(scripted_ask(packet["prepared_request"]))
        arms[arm].append({"utterance_id": key, "observation": obs.name, "prepared_request": request.name,
                          "choice_response": reply.name})
    for arm, cases in arms.items():
        manifest = {"schema": "jev-choice-completed/v1", "cases": cases}
        (directory / f"{arm}.json").write_text(json.dumps(manifest), encoding="utf-8")


def capture(directory: Path, *, resume: bool = False, adapter: Adapter = "moonshine") -> bytes | None:
    from jev_mcp.context_capture import iter_replies

    export, plan, receipt = HERE / f"{adapter}.jsonl", directory / "plan.jsonl", directory / "receipt.json"
    replies = directory / "replies.jsonl"
    replies.touch(exist_ok=False)

    def record(limit: int | None = None) -> None:
        rows = iter_replies(export, plan, replies, receipt=receipt, ask=scripted_ask,
                            allow_raw_text=True, adapter=adapter)
        with replies.open("ab") as stream:
            for line in islice(rows, limit):
                stream.write(line)
                stream.flush()

    counts = None
    if resume:
        # Stop with one pair done, one half done, and one untouched.
        record(3)
        counts = run("context_resume", f"--{adapter}", export, "--plan", plan, "--receipt", receipt,
                     "--replies", replies)
    record()
    return counts


def score(directory: Path, *options: str | Path, adapter: Adapter = "moonshine") -> bytes:
    return run("context_trial", f"--{adapter}", HERE / f"{adapter}.jsonl", "--plan", directory / "plan.jsonl",
               "--receipt", directory / "receipt.json", "--references", HERE / "references.jsonl",
               "--replies", directory / "replies.jsonl", *options)


def review(directory: Path) -> bytes:
    """Script both fictional ballots without consulting either arm's decisions."""
    packet = json.loads(run("choice_review", "--moonshine", HERE / "moonshine.jsonl",
                            "--references", HERE / "references.jsonl", "--allow-raw-text"))
    votes = {"wind-03": ["Wind."], "bell-01": ["Morning bell."], "box-02": []}
    for case in packet["cases"]:
        accepted = votes[case["id"]]
        case.update(verdict="accept" if accepted else "must_hold", acceptable=accepted)

    left, right = directory / "left.json", directory / "right.json"
    for path in (left, right):
        packet["reviewer"] = f"fictional-{path.stem}"
        path.write_text(json.dumps(packet), encoding="utf-8")
    return score(directory, "--left", left, "--right", right)


def permute(root: Path) -> dict[str, object]:
    # Finish all six captures before the first reference-backed comparison.
    trials = []
    for index, order in enumerate(permutations(PRIORS)):
        directory = root / str(index)
        directory.mkdir()
        freeze(directory, order=order)
        capture(directory)
        trials.append((directory, sum(key == source for key, source in zip(PRIORS, order, strict=True))))

    assignments = []
    comparisons = {"better": 0, "same": 0, "worse": 0}
    results = [(json.loads(score(directory)), matches) for directory, matches in trials]
    baseline = results[0][0]["top1"]
    # Fallback edits alone cannot distinguish a failed reply from a scripted abstention.
    neutral = {"selected": 0, "explicit_abstain": 3, "acoustic_guard": 0, "context_weak": 0,
               "completed_application_failure": 0, "legacy_no_usable_reply": 0}
    expected_prior = dict(neutral, selected=2, explicit_abstain=1)
    for report, matches in results:
        if report["neutral"]["coverage"] != neutral or report["prior"]["coverage"] != expected_prior:
            raise ValueError("unexpected scripted reply coverage")
        prior = report["prior"]["with_top1_fallback"]
        if (report["top1"] != baseline or report["neutral"]["with_top1_fallback"] != baseline
                or prior["reference_words"] != baseline["reference_words"]):
            raise ValueError("inconsistent trial baselines")
        edits = prior["edits"]
        assignments.append({"matched_priors": matches, "edits": edits})
        delta = edits - baseline["edits"]
        comparisons["better" if delta < 0 else "worse" if delta > 0 else "same"] += 1
    return {"neutral_edits": baseline["edits"], "reference_words": baseline["reference_words"],
            "assignments": assignments, "vs_neutral": comparisons}


def main() -> None:
    # Running this script from a checkout with -S does not install the package.
    sys.path.insert(0, str(HERE.parents[1]))
    from jev_mcp.choice_capture import PrivateArguments

    parser = PrivateArguments(description=__doc__, allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--resume", action="count", default=0, help="stop after three replies, then resume")
    modes.add_argument("--permute", action="count", default=0, help="try all six assignments of the three prior cues")
    modes.add_argument("--review", action="count", default=0, help="score pre-fallback decisions with fictional votes")
    modes.add_argument("--nemo", action="count", default=0, help="use rank-only NeMo beams including one singleton")
    parser.add_argument("--html", action="count", default=0, help="print a self-contained UTF-8 fictional trial page")
    parser.add_argument("--rank-only", action="count", default=0,
                        help="try uncalibrated beams without the acoustic gap veto; context checks still apply")
    args = parser.parse_args()
    if any(count > 1 for count in vars(args).values()):
        parser.error("repeated argument")
    if (args.html or args.rank_only) and (args.resume or args.permute):
        parser.error("--html and --rank-only are incompatible with --resume or --permute")
    try:
        with TemporaryDirectory() as temp:
            directory = Path(temp).resolve()
            if args.permute:
                print(json.dumps(permute(directory), indent=2))
                return
            adapter: Adapter = "nemo" if args.nemo else "moonshine"
            freeze(directory, rank_only=bool(args.rank_only), adapter=adapter)
            counts = capture(directory, resume=bool(args.resume), adapter=adapter)
            report = review(directory) if args.review else score(directory, adapter=adapter)
            if counts is not None:
                print(json.dumps({"resume": json.loads(counts), "trial": json.loads(report)}, indent=2))
                return
            if args.html:
                from jev_mcp._context_html import render

                report = render(json.loads(report), demo=True).encode("utf-8")
    except (OSError, KeyError, ValueError, RuntimeError, subprocess.SubprocessError):
        sys.exit("Could not replay the fictional context trial.")
    sys.stdout.buffer.write(report)


if __name__ == "__main__":
    main()
