"""Moonshine uses the same blind review packet and rank binding as NeMo."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples" / "paired"
MOON = DATA / "moonshine.jsonl"
GLOSSARY = ROOT / "examples" / "glossary"


def cli(*args: str | Path, refs: Path = DATA / "references.jsonl") -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, "-B", "-S", "-m", "jev_mcp.choice_review", "--references", refs, *args],
        cwd=ROOT, capture_output=True, timeout=10,
    )


def test_one_source_and_explicit_raw_approval() -> None:
    moon = ("--moonshine", MOON)
    nemo = ("--nemo", GLOSSARY / "counterfactual-nemo.jsonl")
    for result in (
        cli(*moon), cli(*moon, *moon, "--allow-raw-text"), cli(*nemo, *moon, "--allow-raw-text"),
        cli(*nemo, *nemo, "--allow-raw-text", refs=GLOSSARY / "counterfactual-references.jsonl"),
    ):
        assert (result.returncode, result.stdout) == (2, b"")


def test_hidden_rank_change_invalidates_completed_reviews(tmp_path: Path) -> None:
    blank = cli("--moonshine", MOON, "--allow-raw-text")
    assert (blank.returncode, blank.stderr) == (0, b"")
    packet = json.loads(blank.stdout)
    assert set(packet) == {"schema", "basis", "reviewer", "cases"}
    assert packet["schema"] == "jev-choice-review/v1" and packet["reviewer"] == ""
    for row in packet["cases"]:
        assert set(row) == {"id", "reference", "options", "verdict", "acceptable"}
        assert row["options"] == sorted(row["options"])
        assert row["verdict"] == "unresolved" and row["acceptable"] == []
        row["verdict"] = "must_hold"
    left, right = tmp_path / "left", tmp_path / "right"
    for path in (left, right):
        path.write_text(json.dumps(dict(packet, reviewer=path.name)), encoding="utf-8")

    inputs = ("--left", left, "--right", right, "--inventory")
    result = cli("--moonshine", MOON, *inputs)
    assert result.returncode == 0 and len(json.loads(result.stdout)) == 3
    assert b"bell" not in result.stdout

    drift = tmp_path / "PRIVATE"
    drift.write_bytes(MOON.read_bytes().replace(b'"Open red box.","Open box."', b'"Open box.","Open red box."'))
    changed = cli("--moonshine", drift, *inputs)
    assert (changed.returncode, changed.stdout) == (2, b"")
    assert changed.stderr.splitlines() == [b"jev-choice-review: invalid or unreadable review packets"]
