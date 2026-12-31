"""Exercise both modes of the offline two-reviewer CLI on the fictional beam cohort."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples" / "glossary"
REPLAYS = DATA / "recorded-choice-replays.jsonl"


def cli(*args: str | Path) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, "-B", "-S", "-m", "jev_mcp.choice_review",
         "--nemo", DATA / "counterfactual-nemo.jsonl", "--references", DATA / "counterfactual-references.jsonl", *args],
        cwd=ROOT, capture_output=True, timeout=10,
    )


def test_blank_packet_omits_scores_rank_and_replay_decisions() -> None:
    result = cli("--allow-raw-text")
    assert (result.returncode, result.stderr) == (0, b"")
    packet = json.loads(result.stdout)
    assert set(packet) == {"schema", "basis", "reviewer", "cases"} and packet["reviewer"] == ""
    cases = {row["id"]: row for row in packet["cases"]}
    assert len(cases) == 8
    for row in cases.values():
        assert set(row) == {"id", "reference", "options", "verdict", "acceptable"}
        assert row["verdict"] == "unresolved" and row["acceptable"] == []
    assert cases["case-01"]["reference"] == "find amber valve"
    assert cases["case-01"]["options"] == ["find amber valve", "find marble flag", "find quiet valve"]


def reviews(tmp_path: Path, *, resolve_last: bool = True) -> tuple[str, Path, str, Path]:
    blank = cli("--allow-raw-text")
    assert blank.returncode == 0, blank.stderr
    left, right = tmp_path / "PRIVATE-left", tmp_path / "PRIVATE-right"
    for path in (left, right):
        packet = json.loads(blank.stdout)
        packet["reviewer"] = path.name
        for row in packet["cases"]:
            key = row["id"]
            if key == "case-08" and not resolve_last:
                continue
            if key in ("case-02", "case-05", "case-08") or (key == "case-03" and path == right):
                row["verdict"] = "must_hold"
            elif key == "case-06":
                row["verdict"] = "unresolved"
            else:
                row["verdict"] = "accept"
                row["acceptable"] = [row["reference"]]
                if key == "case-01":
                    row["acceptable"].append("find marble flag")
                    if path == right:
                        row["acceptable"].reverse()
        path.write_text(json.dumps(packet), encoding="utf-8")
    return "--left", left, "--right", right


def test_score_separates_unavailable_from_required_hold(tmp_path: Path) -> None:
    result = cli(*reviews(tmp_path), "--replays", REPLAYS)
    assert (result.returncode, result.stderr) == (0, b"")
    # 03 disagrees; 06 is unresolved. 05 abstains, but 08 has no usable reply.
    assert json.loads(result.stdout) == {
        "schema": "jev-choice-review-report/v1", "utterances": 8,
        "rank1": {"accepted_pick": 1, "wrong_pick": 2, "required_hold": 0, "unsafe_pick": 3,
                  "missed_pick": 0, "unresolved": 2, "unavailable": 0},
        "choice": {"accepted_pick": 1, "wrong_pick": 1, "required_hold": 1, "unsafe_pick": 1,
                   "missed_pick": 1, "unresolved": 2, "unavailable": 1},
        "choice_hold_reasons": {"context_abstains": 1, "context_weak": 1, "acoustic_guard": 1, "invalid_choice": 1},
    }


def test_unresolved_invalid_reply_is_counted_but_not_scored(tmp_path: Path) -> None:
    result = cli(*reviews(tmp_path, resolve_last=False), "--replays", REPLAYS)
    assert (result.returncode, result.stderr) == (0, b"")
    report = json.loads(result.stdout)
    assert report["choice_hold_reasons"]["invalid_choice"] == 1
    assert report["choice"]["unavailable"] == 0 and report["choice"]["unresolved"] == 3
    assert report["choice"]["required_hold"] == 1  # Only the case-05 abstention.


def test_raw_text_opt_in_is_required_only_for_export(tmp_path: Path) -> None:
    scoring = (*reviews(tmp_path), "--replays", REPLAYS)
    for result in (cli(), cli(*scoring, "--allow-raw-text")):
        assert (result.returncode, result.stdout) == (2, b"")
        assert result.stderr and b"PRIVATE" not in result.stderr and b"amber valve" not in result.stderr


def test_partial_scoring_or_replay_drift_never_prints_a_packet(tmp_path: Path) -> None:
    args = reviews(tmp_path)
    drift = tmp_path / "PRIVATE-replays"
    drift.write_bytes(REPLAYS.read_bytes().replace(b"find quiet valve", b"PRIVATE transcript"))
    for result in (cli(*args), cli("--replays", drift), cli(*args, "--replays", drift)):
        assert (result.returncode, result.stdout) == (2, b"")
        assert result.stderr
        for marker in (b"PRIVATE", b"case-01", b"amber valve", b"Traceback"):
            assert marker not in result.stderr


def test_published_review_pair_matches_walkthrough() -> None:
    result = cli("--left", DATA / "review-left.json", "--right", DATA / "review-right.json", "--replays", REPLAYS)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["utterances"] == 8
    assert report["rank1"] == {
        "accepted_pick": 3, "wrong_pick": 3, "required_hold": 0, "unsafe_pick": 1,
        "missed_pick": 0, "unresolved": 1, "unavailable": 0,
    }
    assert report["choice"] == {
        "accepted_pick": 3, "wrong_pick": 1, "required_hold": 1, "unsafe_pick": 0,
        "missed_pick": 1, "unresolved": 1, "unavailable": 1,
    }
