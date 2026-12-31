"""Exercise the one-retry pickup comparison through the offline replay CLI."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "lending-clarification"


def cli(*args: Path) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([sys.executable, "-B", "-S", DEMO / "replay_pickup.py", "--retry", *args],
                          cwd=ROOT, capture_output=True, timeout=20)


def test_retry_compares_the_same_six_worlds() -> None:
    run = cli()
    assert (run.returncode, run.stderr) == (0, b"")
    report = json.loads(run.stdout)
    assert report["schema"] == "jev-pickup-retry-report/v1"
    assert report["worlds"] == [
        {"id": name, "outcomes": {"versioned": first, "by_code": code, "by_id": bound}}
        for name, first, code, bound in (
            ("unchanged", "completed", "completed", "completed"),
            ("withdrawn", "conflict", "ineligible", "ineligible"),
            ("renewed", "conflict", "completed", "completed"),
            ("rebooked", "conflict", "incorrect", "replaced"),
            ("changed-again", "conflict", "exhausted", "exhausted"),
            ("recovered", "conflict", "completed", "completed"),
        )
    ]
    assert report["policies"] == {
        "versioned": {"completed": 1, "incorrect": 0, "conflict": 5, "ineligible": 0, "replaced": 0, "exhausted": 0},
        "by_code": {"completed": 3, "incorrect": 1, "conflict": 0, "ineligible": 1, "replaced": 0, "exhausted": 1},
        "by_id": {"completed": 3, "incorrect": 0, "conflict": 0, "ineligible": 1, "replaced": 1, "exhausted": 1},
    }


def test_only_conflicts_reread_and_the_reread_can_change_identity(tmp_path: Path) -> None:
    data = json.loads((DEMO / "retry-worlds.json").read_bytes())
    original = data["lookup"]
    replaced = {"reservation": "other", "version": 9, "eligible": True}
    data["worlds"] = [
        {"id": "early", "first": original, "recheck": replaced, "final": replaced},
        {"id": "late", "first": dict(original, version=8), "recheck": replaced, "final": replaced},
    ]
    path = tmp_path / "custom.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    run = cli(path)
    assert (run.returncode, run.stderr) == (0, b"")
    assert json.loads(run.stdout)["worlds"] == [
        {"id": "early", "outcomes": {"versioned": "completed", "by_code": "completed", "by_id": "completed"}},
        {"id": "late", "outcomes": {"versioned": "conflict", "by_code": "incorrect", "by_id": "replaced"}},
    ]


def test_invalid_retry_histories_never_print_partial_results(tmp_path: Path) -> None:
    path = tmp_path / "PRIVATE.json"
    # An original reservation cannot return even under a newer version.
    for stage, changes in (
        ("lookup", {"version": True}),
        ("recheck", {"version": 6}),
        ("recheck", {"eligible": False}),
        ("recheck", {"reservation": "other"}),
        ("final", {"reservation": "loan-a", "version": 9}),
    ):
        data = json.loads((DEMO / "retry-worlds.json").read_bytes())
        rebooked = next(row for row in data["worlds"] if row["id"] == "rebooked")
        snapshot = data["lookup"] if stage == "lookup" else rebooked[stage]
        snapshot.update(changes)
        path.write_text(json.dumps(data), encoding="utf-8")
        result = cli(path)
        assert (result.returncode, result.stdout) == (2, b""), changes
        assert result.stderr and b"PRIVATE" not in result.stderr and b"Traceback" not in result.stderr
