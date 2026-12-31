"""Run the offline scoring CLI against the documented fictional review pair."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples" / "glossary"
LEFT, RIGHT = DATA / "review-left.json", DATA / "review-right.json"
REPLAYS = ("--replays", DATA / "recorded-choice-replays.jsonl")
SCORE = ("--left", LEFT, "--right", RIGHT, *REPLAYS)


def cli(*args: str | Path, status: int = 0) -> str:
    result = subprocess.run(
        [sys.executable, "-B", "-S", "-m", "jev_mcp.choice_review",
         "--nemo", DATA / "counterfactual-nemo.jsonl", "--references", DATA / "counterfactual-references.jsonl", *args],
        cwd=ROOT, capture_output=True, timeout=10,
    )
    assert result.returncode == status, result.stderr
    assert bool(result.stderr) == bool(status)
    return result.stdout.decode("utf-8")


def pairs(markdown: str) -> list[tuple[str, str, int]]:
    rows = [line.strip("|").split("|") for line in markdown.splitlines() if line.startswith("|")]
    return [(row[0].strip(), row[1].strip(), int(row[2]))
            for row in rows if len(row) == 3 and row[2].strip().isdigit()]


def test_equal_accepted_totals_can_hide_different_cases() -> None:
    report = json.loads(cli(*SCORE))
    assert set(report) == {"schema", "utterances", "rank1", "choice", "choice_hold_reasons"}
    assert report["schema"] == "jev-choice-review-report/v1"
    assert report["rank1"]["accepted_pick"] == report["choice"]["accepted_pick"] == 3
    markdown = cli(*SCORE, "--markdown")
    assert markdown == (DATA / "review-outcomes.md").read_text(encoding="utf-8")
    assert markdown == cli("--left", RIGHT, "--right", LEFT, *REPLAYS, "--markdown")
    assert sorted(pairs(markdown)) == [
        ("Accepted pick", "Accepted pick", 1),
        ("Accepted pick", "Held despite acceptable option", 1),
        ("Accepted pick", "Wrong pick", 1),
        ("Picked despite required hold", "Held as required", 1),
        ("Unresolved review", "Unresolved review", 1),
        ("Wrong pick", "Accepted pick", 2),
        ("Wrong pick", "Unavailable reply", 1),
    ]
    for marker in ("case-0", "fictional-", "amber valve", "silver flag", "recorded-choice-replays"):
        assert marker not in markdown


def test_every_disagreement_is_unscored_even_for_invalid_reply(tmp_path: Path) -> None:
    other = json.loads(LEFT.read_bytes())
    other["reviewer"] = "another-reviewer"
    for row in other["cases"]:
        if row["verdict"] == "accept":
            row.update(verdict="must_hold", acceptable=[])
        else:
            row.update(verdict="accept", acceptable=row["options"][:1])
    right = tmp_path / "opposite.json"
    right.write_text(json.dumps(other), encoding="utf-8")
    markdown = cli("--left", LEFT, "--right", right, *REPLAYS, "--markdown")
    assert pairs(markdown) == [("Unresolved review", "Unresolved review", 8)]
    assert "gained 0" in markdown and "lost 0" in markdown


def test_markdown_requires_scoring_and_forbids_raw_export() -> None:
    for args in ((), ("--allow-raw-text",), SCORE[:4], (*SCORE, "--allow-raw-text")):
        assert cli("--markdown", *args, status=2) == ""
