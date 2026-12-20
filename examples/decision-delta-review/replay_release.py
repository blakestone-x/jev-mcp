"""Run the two fictional release reviews through the pinned local peer CLIs."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from review import HERE, read, stable

DELTA_REV = "cfaa1201118de58674b90f8be4c566959856c15b"
TEST_REV = "bbe7b81e8474c84e4c3a690e0fe2be5f31f5daf8"
DELTA_FILES = ("decision_delta.py", "examples/baseline.jsonl", "examples/candidate.jsonl",
               "examples/policy.json", "examples/cases.json")
TEST_FILES = ("test_receipt.py", "examples/full.xml", "examples/partial.xml", "examples/expected.json")
FIXTURE_REV = "a" * 40
PYTHON = (sys.executable, "-I", "-B", "-S")


class ReplayError(ValueError):
    pass


def command(stage, argv, cwd, expected=0, *, env=None):
    try:
        result = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, timeout=15, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ReplayError(f"{stage}: could not run the local command") from exc
    if result.returncode != expected or not result.stdout.strip() or result.stderr:
        raise ReplayError(f"{stage}: unexpected exit, empty output, or verification diagnostic")
    return result.stdout


def copy_peer(source, target, name, revision, files):
    # Read local objects only, even in partial clones; ignore inherited Git selection.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0")
    git = ("git", "--no-optional-locks", "--no-replace-objects")
    head = command(f"{name} checkout (Git required)", (*git, "rev-parse", "--verify", "HEAD"), source, env=env)
    if head.strip() != revision.encode("ascii"):
        raise ReplayError(f"{name}: wrong checkout revision (expected {revision})")
    for name_in_repo in files:
        entry = source / name_in_repo
        blob = command(f"{name} pinned files", (*git, "show", f"{revision}:{name_in_repo}"), source, env=env)
        if entry.is_symlink() or not entry.is_file() or entry.stat().st_size > 2 * len(blob):
            raise ReplayError(f"{name}: required file missing or changed: {name_in_repo}")
        # Some Git checkouts convert line endings. Replay the original bytes either way.
        if entry.read_bytes() not in (blob, blob.replace(b"\n", b"\r\n")):
            raise ReplayError(f"{name}: required file changed: {name_in_repo}")
        destination = target / name_in_repo
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(blob)


def replay(base, delta_source, test_source):
    delta_repo, test_repo = base / "delta", base / "tests"
    copy_peer(delta_source, delta_repo, "Decision Delta", DELTA_REV, DELTA_FILES)
    copy_peer(test_source, test_repo, "Test Receipt", TEST_REV, TEST_FILES)
    delta = base / "verified-delta.json"
    delta.write_bytes(command(
        "Decision Delta verification",
        (*PYTHON, "decision_delta.py", *DELTA_FILES[1:3], "--policy", DELTA_FILES[3], "--cases", DELTA_FILES[4],
         "--counts-only", "--audit", "--json", "--verify", HERE / "fictional-delta.json"),
        delta_repo, expected=1,
    ))

    reports = {}
    for scenario, expected in (("full", 0), ("partial", 1)):
        receipt = base / f"{scenario}-receipt.json"
        data = (f"examples/{scenario}.xml", "--expected", "examples/expected.json",
                "--revision", FIXTURE_REV, "--runner-exit", "0")
        command(f"Test Receipt {scenario} create",
                (*PYTHON, "test_receipt.py", "create", receipt, *data), test_repo, expected)
        verification = base / f"{scenario}-verified.json"
        verification.write_bytes(command(
            f"Test Receipt {scenario} verify",
            (*PYTHON, "test_receipt.py", "verify", receipt, *data, "--json"), test_repo, expected,
        ))
        if stable(read(verification)) != stable(read(HERE / f"test-{scenario}.json")):
            raise ReplayError(f"Test Receipt {scenario} verify: result differs from the pinned fixture")
        # review.py uses its own script directory; discard inherited Python settings.
        output = command(
            f"Jev {scenario} review",
            (sys.executable, "-E", "-B", "-S", HERE / "review.py", delta,
             "--reply", HERE / "agree.json", "--test-verification", verification), base, expected=1,
        )
        reports[scenario] = json.loads(output)
    return reports


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--decision-delta", type=Path, required=True, help="trusted pinned local checkout")
    parser.add_argument("--test-receipt", type=Path, required=True, help="trusted pinned local checkout")
    args = parser.parse_args()
    try:
        with TemporaryDirectory(prefix="jev-offline-release-") as temp:
            reports = replay(Path(temp), args.decision_delta.resolve(), args.test_receipt.resolve())
    except ReplayError as exc:
        print(f"REPLAY FAILED: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError, RecursionError):
        print("REPLAY FAILED: could not read local fixture evidence", file=sys.stderr)
        return 2
    print(json.dumps(reports, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
