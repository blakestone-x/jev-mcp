"""Compare fictional NeMo and Moonshine trials. No speech, decoder or provider runs."""

import json
import subprocess
import sys
from importlib import import_module
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from examples.paired.context_trial_demo import HERE, PRIORS, run, scripted_ask
from jev_mcp._local_output import write_new_private
from jev_mcp.choice_capture import PrivateArguments
from jev_mcp.context_capture import iter_replies


def build(root: Path, *, weather: bool = True, ringing: bool = True, nemo_export: bytes | None = None) -> None:
    """Create a new synthetic cohort, preflight it, then prepare both arms before capture."""
    audio = import_module("examples.pair-audio.make_demo")
    root = root.resolve()
    audio.write_paired_wavs(root, {key: audio.synthetic_wave(b"\0\0" * n) for n, key in enumerate(PRIORS, 80)})
    refs = root / "references.jsonl"
    refs.write_bytes((HERE / refs.name).read_bytes())
    run("pair_audio", "--nemo-dir", root / "nemo", "--moonshine-dir", root / "moonshine",
        "--references", refs, "--output", root / "preflight.json")

    plan = root / "plan.jsonl"
    with plan.open("x", encoding="utf-8") as stream:
        enabled = {"wind-03": weather, "bell-01": ringing}
        for key, cue in PRIORS.items():
            if not enabled.get(key, True):
                cue = "No earlier clue was supplied."
            print(json.dumps({"utterance_id": key, "prior_context": cue, "guard_mode": "rank_only"}), file=stream)

    for name in ("nemo", "moonshine"):
        export = root / f"{name}-beams.jsonl"
        data = nemo_export if name == "nemo" and nemo_export is not None else (HERE / f"{name}.jsonl").read_bytes()
        export.write_bytes(data)
        receipt = run("context_prepare", f"--{name}", export, "--plan", plan)
        (root / f"{name}-receipt.json").write_bytes(receipt)

    for name in ("nemo", "moonshine"):
        replies = root / f"{name}-replies.jsonl"
        with replies.open("xb") as output:
            for row in iter_replies(root / f"{name}-beams.jsonl", plan, replies, adapter=name,
                                    receipt=root / f"{name}-receipt.json", ask=scripted_ask, allow_raw_text=True):
                output.write(row)


def score(root: Path, *options: str | Path) -> bytes:
    return run("context_pair", "--root", root, "--preflight", root / "preflight.json", *options)


def explore(directory: Path) -> dict[tuple[bool, bool], dict[str, object]]:
    """Capture every cue combination before scoring any of them."""
    trials: dict[tuple[bool, bool], Path] = {}
    for weather, ringing in product((False, True), repeat=2):
        root = directory / f"trial-{len(trials)}"
        build(root, weather=weather, ringing=ringing)
        trials[weather, ringing] = root
    return {cues: json.loads(score(root, "--matched", "--require-complete")) for cues, root in trials.items()}


def main() -> int:
    parser = PrivateArguments(description=__doc__, allow_abbrev=False)
    parser.add_argument("--groups", action="count", default=0,
                        help="show what remains when each of two fictional groups is omitted")
    parser.add_argument("--matched", action="count", default=0,
                        help="show paired context effects and decoder head-to-head counts on the same clips")
    parser.add_argument("--html", action="count", default=0, help="print a self-contained synthetic report")
    parser.add_argument("--explore", action="count", default=0,
                        help="print an interactive offline HTML comparison of four cue combinations")
    parser.add_argument("--output", type=Path, action="append", default=[], metavar="NEW_PATH",
                        help="save --explore HTML to a new file instead of stdout")
    args = parser.parse_args()
    if max(args.html, args.matched, args.groups, args.explore, len(args.output)) > 1:
        parser.error("repeated argument")
    if args.explore and (args.html or args.matched or args.groups):
        parser.error("--explore conflicts with --html, --matched and --groups")
    if args.output and not args.explore:
        parser.error("--output requires --explore")
    try:
        with TemporaryDirectory() as temp:
            directory = Path(temp).resolve()
            if args.explore:
                from examples.paired.cue_explorer import render as render_explorer

                report = render_explorer(explore(directory)).encode("utf-8")
            else:
                root = directory / "paired"
                build(root)
                options: list[str | Path] = ["--matched"] if args.matched else []
                if args.groups:
                    groups = root / "groups.jsonl"
                    with groups.open("x", encoding="utf-8", newline="\n") as stream:
                        for key in PRIORS:
                            group = "group-b" if key == "box-02" else "group-a"
                            print(json.dumps({"utterance_id": key, "group": group}), file=stream)
                    options.extend(("--groups", groups))
                report = score(root, *options)
                if args.html:
                    from jev_mcp._context_pair_html import render

                    report = render(json.loads(report), demo=True).encode("utf-8")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        print("Could not replay the fictional paired trials.", file=sys.stderr)
        return 2
    if args.output:
        try:
            write_new_private(args.output[0], report)
        except ValueError as exc:
            print(f"Could not save explorer: {exc}", file=sys.stderr)
            return 2
    else:
        sys.stdout.buffer.write(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
