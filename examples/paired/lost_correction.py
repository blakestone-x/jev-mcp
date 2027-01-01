"""Export a fictional lost correction hidden by two byte-identical matched reports."""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from examples.paired import context_pair_demo as demo
from examples.paired.context_trial_demo import run
from jev_mcp.choice_capture import PrivateArguments


def build(root: Path, candidate: Path) -> None:
    """Build the baseline bundle and a replies-only candidate on the same frozen packets."""
    demo.build(root)
    candidate.mkdir()
    for name in ("nemo", "moonshine"):
        source = root / f"{name}-replies.jsonl"
        rows = [json.loads(line) for line in source.read_bytes().splitlines()]
        # Reuse the demo's scripted h2 and abstention responses, not its decisions.
        answers = {(r["utterance_id"], r["arm"]): r["choice_response"] for r in rows}
        for directory, correction in ((root, "wind-03"), (candidate, "bell-01")):
            with (directory / source.name).open("wb" if directory == root else "xb") as output:
                for row in rows:
                    key = row["utterance_id"]
                    # Moonshine always picks h2 on bell in BOTH arms. NeMo changes only its prior picks.
                    pick = key == "bell-01" if name == "moonshine" else row["arm"] == "prior" and key == correction
                    row["choice_response"] = answers[key, "prior" if pick else "neutral"]
                    output.write(json.dumps(row, separators=(",", ":")).encode("utf-8") + b"\n")


def main() -> int:
    parser = PrivateArguments(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True, action="append", type=Path, metavar="NEW_PATH",
                        help="save Decision Delta pairs containing fictional case IDs")
    args = parser.parse_args()
    if len(args.output) != 1:
        parser.error("repeated output")
    try:
        with TemporaryDirectory() as temp:
            directory = Path(temp).resolve()
            root, candidate = directory / "baseline", directory / "candidate"
            build(root, candidate)
            # Replay B through the ordinary paired CLI too, before exporting any labels.
            replay = shutil.copytree(root, directory / "replay")
            for replies in candidate.iterdir():
                shutil.copyfile(replies, replay / replies.name)
            options = ("--matched", "--require-complete")
            if demo.score(root, *options) != demo.score(replay, *options):
                raise ValueError("matched reports differ")
            run("context_delta", "--root", root, "--preflight", root / "preflight.json",
                "--candidate", candidate, "--allow-case-ids", "--output", args.output[0].absolute())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        print("Could not replay the fictional trials or create the new output.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
