"""Replay three synthetic playback histories for the same scripted museum advisory."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from replay_advice import HERE, run, walkthrough


def replay(directory: Path) -> dict[str, object]:
    return _replay(directory, timeline=False)


def _replay(directory: Path, *, timeline: bool) -> dict[str, object]:
    advisory = walkthrough(directory)["a"]
    trace = HERE / "fictional.json"
    pairing = directory / "pairing-a.json"
    pairing_sha256 = hashlib.sha256(pairing.read_bytes()).hexdigest()
    queue = {"offset": 1, "kind": "queue", "name": "map"}
    clean = [queue, {"offset": 2, "kind": "mark", "name": "map"}]
    cleared = [queue, {"offset": 2, "kind": "clear"}, {"offset": 3, "kind": "mark", "name": "map"}]
    stale = [
        queue, {"offset": 2, "kind": "correction"}, {"offset": 3, "kind": "mark", "name": "map"},
        {"offset": 4, "kind": "queue", "name": "map-again"}, {"offset": 5, "kind": "mark", "name": "map-again"},
    ]
    results: dict[str, object] = {}
    for label, events, status in (("clean", clean, 0), ("cleared", cleared, 1), ("stale", stale, 1)):
        path = directory / f"{label}.json"
        packet = {
            "schema": "jev-playback-trace/v1", "pairing_sha256": pairing_sha256,
            "advisory": advisory, "events": events,
        }
        path.write_text(json.dumps(packet), encoding="utf-8")
        result = run(trace, "--review", pairing, "--playback", path, "--fail-review")
        if result.returncode != status:
            raise ValueError("unexpected gate status")
        report = json.loads(result.stdout)
        if report["needs_review"] is not bool(status):
            raise ValueError("inconsistent playback report")
        if timeline:
            results[label] = {
                "events": [event["kind"] for event in events],
                "report": report,
                "exit_code": result.returncode,
            }
        else:
            results[label] = report
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--timeline", action="count", default=0,
                        help="include ordered event kinds and CLI exit codes with each report")
    args = parser.parse_args()
    if args.timeline > 1:
        parser.error("repeated --timeline")
    try:
        with TemporaryDirectory(prefix="jev-fictional-playback-") as temporary:
            results = _replay(Path(temporary).resolve(), timeline=bool(args.timeline))
        print(json.dumps(results, indent=2))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        print("INVALID: could not reproduce the fictional playback audit", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
