"""Export fictional per-clip regressions hidden by equal aggregate scores."""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from examples.paired import context_pair_demo as demo
from examples.paired.context_trial_demo import HERE, run
from jev_mcp.choice_capture import PrivateArguments


def _worse_beams() -> bytes:
    # Both rank-one picks miss by one word. Each replacement misses by two.
    rows = [json.loads(line) for line in (HERE / "nemo.jsonl").read_bytes().splitlines()]
    replacements = {"wind-03": "Breeze now.", "bell-01": "Low chime."}
    for row in rows:
        if row["utterance_id"] in replacements:
            row["beams"][1][0] = replacements[row["utterance_id"]]
    return b"".join(json.dumps(row).encode("utf-8") + b"\n" for row in rows)


def build(root: Path, candidate: Path, *, worse_miss: bool = False) -> None:
    """Build the baseline bundle and a replies-only candidate on the same frozen packets."""
    demo.build(root, nemo_export=_worse_beams() if worse_miss else None)
    candidate.mkdir()
    for name in ("nemo", "moonshine"):
        source = root / f"{name}-replies.jsonl"
        rows = [json.loads(line) for line in source.read_bytes().splitlines()]
        # Reuse the demo's scripted h2 and abstention responses, not its decisions.
        answers = {(r["utterance_id"], r["arm"]): r["choice_response"] for r in rows}
        for directory, override in ((root, "wind-03"), (candidate, "bell-01")):
            with (directory / source.name).open("wb" if directory == root else "xb") as output:
                for row in rows:
                    key = row["utterance_id"]
                    # Moonshine always picks h2 on bell in BOTH arms. NeMo changes only its prior picks.
                    pick = key == "bell-01" if name == "moonshine" else row["arm"] == "prior" and key == override
                    row["choice_response"] = answers[key, "prior" if pick else "neutral"]
                    output.write(json.dumps(row, separators=(",", ":")).encode("utf-8") + b"\n")


def main() -> int:
    parser = PrivateArguments(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True, action="append", type=Path, metavar="NEW_PATH",
                        help="save Decision Delta pairs containing fictional case IDs")
    parser.add_argument("--worse-miss", action="count", default=0,
                        help="export edit counts for a regression hidden by unchanged exact/inexact labels")
    args = parser.parse_args()
    if len(args.output) != 1 or args.worse_miss > 1:
        parser.error("repeated argument")
    try:
        with TemporaryDirectory() as temp:
            directory = Path(temp).resolve()
            root, candidate = directory / "baseline", directory / "candidate"
            build(root, candidate, worse_miss=bool(args.worse_miss))
            # Replay B through the ordinary paired CLI too, before exporting any labels.
            replay = shutil.copytree(root, directory / "replay")
            for replies in candidate.iterdir():
                shutil.copyfile(replies, replay / replies.name)
            options = ("--require-complete",) if args.worse_miss else ("--matched", "--require-complete")
            baseline, after = demo.score(root, *options), demo.score(replay, *options)
            if baseline != after:
                raise ValueError("aggregate reports differ")
            delta = ["--root", root, "--preflight", root / "preflight.json",
                     "--candidate", candidate, "--allow-case-ids"]
            if args.worse_miss:
                if json.loads(baseline)["nemo"]["prior"]["with_top1_fallback"]["edits"] != 3:
                    raise ValueError("unexpected NeMo edit total")
                binary = directory / "binary.jsonl"
                run("context_delta", *delta, "--output", binary)
                pairs = [json.loads(line) for line in binary.read_bytes().splitlines()]
                if len(pairs) != 6 or any(row["baseline"] != row["candidate"] for row in pairs):
                    raise ValueError("expected six unchanged binary labels")
                delta.append("--edit-counts")
            run("context_delta", *delta, "--output", args.output[0].absolute())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        print("Could not replay the fictional trials or create the new output.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
