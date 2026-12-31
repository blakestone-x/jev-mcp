"""Check fictional report coverage with Test Receipt and replay comparability with Jev."""

import argparse
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
BASE = HERE / "recorded-choice-replays.jsonl"
COHORT = ["--nemo", HERE / "counterfactual-nemo.jsonl", "--references", HERE / "counterfactual-references.jsonl"]
REVIEW = [
    "-m", "jev_mcp.choice_review", *COHORT, "--left", HERE / "review-left.json", "--right", HERE / "review-right.json",
]


def run(*args, exit_code=0):
    result = subprocess.run(
        [sys.executable, "-E", "-B", "-S", *args], cwd=HERE.parents[1], capture_output=True, timeout=15
    )
    if result.returncode != exit_code or (exit_code != 2 and result.stderr):
        raise ValueError("unexpected tool status")
    return result


def omit_failure(xml):
    # Model a dropped record, not a broken XML file. The frozen inventory stays untouched.
    suite = ET.fromstring(xml)
    failed = suite.find("testcase[failure]")
    if failed is None:
        raise ValueError("expected a failed test")
    suite.remove(failed)
    suite.set("tests", str(len(suite)))
    suite.set("failures", str(len(suite.findall("testcase[failure]"))))
    return ET.tostring(suite)


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate verification field")
    return dict(pairs)


def verify(tool, inventory, name, xml, runner, missing, *, prior=None):
    report = inventory.with_name(name + ".xml")
    report.write_bytes(xml)
    receipt = prior or report.with_suffix(".json")
    args = [receipt, report, "--expected", inventory, "--revision", "a" * 40, "--runner-exit", str(runner)]
    if prior is None:
        created = run(tool, "create", *args, exit_code=1)
        if not created.stdout.startswith(b"BLOCK ") or not receipt.is_file():
            raise ValueError("no blocked receipt")
    verified = run(tool, "verify", *args, "--json", exit_code=1)
    # Exit 1 alone can also mean verification mismatch. Require the complete typed result.
    data = json.loads(verified.stdout, object_pairs_hook=unique)
    expected = {
        "schema": "test-receipt-verification/v1",
        "outcome": "verified_block",
        "runner_exit": runner,
        "counts": {"passed": 4, "failures": 2 - missing, "errors": 1, "skipped": 1},
        "missing": missing,
        "unexpected": 0,
    }
    if json.dumps(data, sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise ValueError("unexpected receipt verification")
    counts = data["counts"]
    failure = "failure" if counts["failures"] == 1 else "failures"
    return (
        f"{name}: {8 - data['missing']}/8 present | {counts['passed']} passed | {counts['failures']} {failure} "
        f"| {counts['errors']} error | {counts['skipped']} skipped | {data['missing']} missing | {data['outcome']}"
    )


def demo(tool, work):
    inventory = work / "expected.json"
    inventory.write_bytes(run(*REVIEW, "--inventory").stdout)
    if len(json.loads(inventory.read_bytes())) != 8:
        raise ValueError("expected eight reviewed cases")

    control = run(*REVIEW, "--junit", "--replays", BASE, exit_code=1)
    full = verify(tool, inventory, "Control", control.stdout, control.returncode, 0)
    partial = verify(tool, inventory, "Omitted failure", omit_failure(control.stdout), control.returncode, 1)

    # Keep the recorded reply and candidate order; change only its fictional context.
    rows = [json.loads(line) for line in BASE.read_bytes().splitlines()]
    rows[0]["observation"]["context"] = "The fictional checklist calls for the marble flag."
    variant = work / "changed.jsonl"
    variant.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    changed = run(*REVIEW, "--junit", "--replays", variant, exit_code=1)
    if changed.stdout != control.stdout:
        raise ValueError("expected identical JUnit reports")
    drift = verify(tool, inventory, "Changed context", changed.stdout, changed.returncode, 0,
                   prior=work / "Control.json")

    compare = ["-m", "jev_mcp.choice_ab", *COHORT, "--glossary", HERE / "glossary.json",
               "--a-replays", BASE, "--b-replays"]
    same = json.loads(run(*compare, BASE).stdout)
    if same["schema"] != "jev-choice-ab/v1" or same["utterances"] != 8:
        raise ValueError("unexpected control comparison")
    rejected = run(*compare, variant, exit_code=2)
    if rejected.stdout or b"must have identical observations" not in rejected.stderr:
        raise ValueError("expected a context mismatch")
    return full, partial, drift


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--test-receipt", required=True, type=Path, action="append",
                        help="trusted test_receipt.py to execute")
    args = parser.parse_args()
    try:
        tool, = args.test_receipt
        tool = tool.resolve(strict=True)
        if not tool.is_file():
            raise ValueError("expected a script")
        with TemporaryDirectory() as temp:
            lines = demo(tool, Path(temp).resolve())
    except (OSError, ValueError, LookupError, TypeError, RecursionError, ET.ParseError, subprocess.SubprocessError):
        parser.error("could not reproduce the demo; check the fixtures and trusted Test Receipt script")

    print(*lines, sep="\n")
    print("Choice A/B: control comparable | changed context rejected")
    print("Exit 0 means the demo reproduced all three blocks, not that the tests passed.")


if __name__ == "__main__":
    main()
