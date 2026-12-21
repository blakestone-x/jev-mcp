"""Run the two fictional transfer reviews without a provider, key or model."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
CASES = (
    ("a", "fictional.json", "gallery_map"),
    ("b", "swapped-origin.json", "workshop_info"),
)


def run(*args: str | Path) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, "-B", "-S", "-m", "jev_mcp.transfer_continuity", *args],
        cwd=ROOT, capture_output=True, check=False, timeout=10,
    )


def walkthrough(dir_path: Path) -> dict[str, object]:
    result: dict[str, object] = {"basis": "scripted_reply_fixtures_no_provider"}
    for tag, name, label in CASES:
        trace = HERE / name
        prepared = dir_path / f"prepared-{tag}.json"
        receipt = run(trace, "--request-output", prepared, "--allow-raw-text")
        if receipt.returncode != 0:
            raise ValueError("fixture preparation failed")
        packet = {
            "schema": "jev-transfer-continuity-pairing/v1",
            "trace": json.loads(trace.read_bytes()),
            "request": json.loads(prepared.read_bytes()),
            "reply": {"ok": True, "answers": {"resource": {"type": "choice", "choice": label}}},
        }
        archived = dir_path / f"pairing-{tag}.json"
        with archived.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(packet, stream, indent=2)
            stream.write("\n")
        review = run(trace, "--review", archived)
        if review.returncode != 0:
            raise ValueError("matching fixture review failed")
        result[tag] = json.loads(review.stdout)
    crossed = run(HERE / CASES[1][1], "--review", dir_path / "pairing-a.json")
    if (crossed.returncode != 2 or crossed.stdout
            or b"saved pairing differs from the current transfer trace" not in crossed.stderr):
        raise ValueError("wrong-trace review was not refused as expected")
    result["a_on_b"] = {"status": "wrong_trace_refused", "exit": crossed.returncode}
    return result


def main() -> int:
    try:
        with TemporaryDirectory(prefix="jev-fictional-transfer-") as temporary:
            result = walkthrough(Path(temporary))
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, subprocess.SubprocessError):
        print("INVALID: could not reproduce the fictional transfer review", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
