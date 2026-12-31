"""Run three offline Jev comparisons against a zero-change Decision Delta budget."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
BASELINE = HERE / "recorded-choice-replays.jsonl"
PYTHON = [sys.executable, "-B", "-S"]


def make_variant(path: Path) -> None:
    rows = [json.loads(line) for line in BASELINE.read_bytes().splitlines()]
    cases = {row["utterance_id"]: row for row in rows}
    # Change the selected override, preserving the probability distribution's shape.
    answer = cases["case-01"]["choice_response"]["answers"]["context_fit"]
    probs = answer["probabilities"]
    answer["choice"] = "h3"
    probs["h2"], probs["h3"] = probs["h3"], probs["h2"]
    # Both decisions still hold, but the reason for holding moves between cases.
    a, b = cases["case-05"], cases["case-08"]
    a["choice_response"], b["choice_response"] = b["choice_response"], a["choice_response"]
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def review(mode: str, delta: Path, variant: Path, inventory: Path) -> str:
    paired = variant.with_name(f"{mode}.jsonl")
    jev = subprocess.run(
        [*PYTHON, "-m", "jev_mcp.choice_ab", "--nemo", HERE / "counterfactual-nemo.jsonl",
         "--references", HERE / "counterfactual-references.jsonl", "--glossary", HERE / "glossary.json",
         "--a-replays", BASELINE, "--b-replays", variant, "--decision-delta-pair", mode],
        cwd=HERE.parents[1], stdout=subprocess.PIPE,
    )
    if jev.returncode:
        raise ValueError(f"Jev {mode} export failed")
    paired.write_bytes(jev.stdout)
    result = subprocess.run(
        [*PYTHON, delta, "--paired", paired, "--cases", inventory, "--max-changed", "0", "--json"],
        stdout=subprocess.PIPE,
    )
    if result.returncode not in (0, 1):
        raise ValueError(f"Decision Delta {mode} failed to run")
    report = json.loads(result.stdout)
    if report["gate"] != ("pass", "fail")[result.returncode]:
        raise ValueError("Decision Delta gate and exit status disagree")

    verdict = {"pass": "PASS", "fail": "BLOCK"}[report["gate"]]
    lines = [f"{mode}: {verdict} | matched {report['matched']} | changed {report['changed']}"]
    for change in report["transitions"]:
        lines.append(f"  {', '.join(change['ids'])}: {change['from']} -> {change['to']}")
    for side, checks in report["inventory"].items():
        for issue, ids in checks.items():
            if ids:
                lines.append(f"  {side} {issue}: {', '.join(ids)}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--decision-delta", type=Path, required=True, help="reviewed decision_delta.py to run")
    args = parser.parse_args()
    try:
        delta = args.decision_delta.resolve(strict=True)
        if not delta.is_file():
            raise ValueError("expected a Decision Delta script")
        with TemporaryDirectory() as temp:
            variant = Path(temp) / "variant.jsonl"
            make_variant(variant)
            # Independent inventory: a case missing from both arms must not disappear.
            inventory = Path(temp) / "cases.json"
            inventory.write_text(json.dumps([f"case-{n:02d}" for n in range(1, 9)]), encoding="utf-8")
            reports = [review(mode, delta, variant, inventory) for mode in ("action", "candidate", "reason")]
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.error(f"could not complete the demo: {exc}")

    print("Three gates, one fictional replay pair. Each requires all eight cases and zero changes.")
    print(*reports, sep="\n")
    print("Exit 0 means the demo completed, not that all gates passed. Setup or tool errors exit 2.")


if __name__ == "__main__":
    main()
