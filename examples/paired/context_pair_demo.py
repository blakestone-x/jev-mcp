"""Compare fictional NeMo and Moonshine trials. No speech, decoder or provider runs."""

import json
import subprocess
import sys
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from examples.paired.context_trial_demo import HERE, PRIORS, run, scripted_ask
from jev_mcp.choice_capture import PrivateArguments
from jev_mcp.context_capture import iter_replies


def build(root: Path) -> None:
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
        for key, cue in PRIORS.items():
            print(json.dumps({"utterance_id": key, "prior_context": cue, "guard_mode": "rank_only"}), file=stream)

    for name in ("nemo", "moonshine"):
        export = root / f"{name}-beams.jsonl"
        export.write_bytes((HERE / f"{name}.jsonl").read_bytes())
        receipt = run("context_prepare", f"--{name}", export, "--plan", plan)
        (root / f"{name}-receipt.json").write_bytes(receipt)

    for name in ("nemo", "moonshine"):
        replies = root / f"{name}-replies.jsonl"
        with replies.open("xb") as output:
            for row in iter_replies(root / f"{name}-beams.jsonl", plan, replies, adapter=name,
                                    receipt=root / f"{name}-receipt.json", ask=scripted_ask, allow_raw_text=True):
                output.write(row)


def main() -> int:
    parser = PrivateArguments(description=__doc__, allow_abbrev=False)
    parser.add_argument("--matched", action="count", default=0,
                        help="show paired context effects and decoder head-to-head counts on the same clips")
    parser.add_argument("--html", action="count", default=0, help="print a self-contained synthetic report")
    args = parser.parse_args()
    if args.html > 1 or args.matched > 1:
        parser.error("repeated argument")
    try:
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve() / "paired"
            build(root)
            options = ["--matched"] if args.matched else []
            report = run("context_pair", "--root", root, "--preflight", root / "preflight.json", *options)
            if args.html:
                from jev_mcp._context_pair_html import render

                report = render(json.loads(report), demo=True).encode("utf-8")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        print("Could not replay the fictional paired trials.", file=sys.stderr)
        return 2
    sys.stdout.buffer.write(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
