"""Check the independent review inventory and replay gate through the public CLI."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples" / "glossary"
LEFT, RIGHT = DATA / "review-left.json", DATA / "review-right.json"
REPLAYS = DATA / "recorded-choice-replays.jsonl"


def cli(*args: str | Path, left: Path = LEFT, right: Path = RIGHT, status: int = 0) -> bytes:
    result = subprocess.run(
        [sys.executable, "-B", "-S", "-m", "jev_mcp.choice_review",
         "--nemo", DATA / "counterfactual-nemo.jsonl", "--references", DATA / "counterfactual-references.jsonl",
         "--left", left, "--right", right, *args],
        cwd=ROOT, capture_output=True, timeout=10,
    )
    assert result.returncode == status, result.stderr
    assert bool(result.stderr) == (status == 2)
    for marker in (b"case-0", b"amber valve", b"fictional-", b"PRIVATE", b"Traceback"):
        assert marker not in result.stdout + result.stderr
    return result.stdout


def test_inventory_matches_every_slot_including_skips_and_errors() -> None:
    expected = json.loads(cli("--inventory"))
    group = expected[0][1]
    assert re.fullmatch("review-[0-9a-f]{64}", group)
    assert expected == [["jev-choice", group, f"slot-{i:06d}"] for i in range(1, 9)]
    suite = ET.fromstring(cli("--junit", "--replays", REPLAYS, status=1))
    assert suite.tag == "testsuite"
    assert [[suite.get("name"), row.get("classname"), row.get("name")] for row in suite.findall("testcase")] == expected
    # Slot 5 is an agreed hold, not a skipped test.
    assert [[(mark.tag, mark.get("message")) for mark in row] for row in suite] == [
        [], [], [], [("failure", "wrong_pick")], [], [("failure", "missed_pick")],
        [("skipped", "unresolved")], [("error", "unavailable")],
    ]


def test_inventory_binds_agreement_not_review_order(tmp_path: Path) -> None:
    original = cli("--inventory")
    path = tmp_path / "PRIVATE.json"
    packet = json.loads(LEFT.read_bytes())
    packet["cases"].reverse()
    path.write_text(json.dumps(packet), encoding="utf-8")
    assert cli("--inventory", left=RIGHT, right=path) == original
    # Resolve the disagreement on case 7 as a required hold.
    packet["cases"][1].update(verdict="must_hold", acceptable=[])
    path.write_text(json.dumps(packet), encoding="utf-8")
    changed = cli("--inventory", left=path)
    assert json.loads(changed)[0][1] != json.loads(original)[0][1]


def test_a_single_skip_or_unsafe_pick_blocks_an_otherwise_clean_suite(tmp_path: Path) -> None:
    left, right, replays = (tmp_path / name for name in ("left.json", "right.json", "replays.jsonl"))
    rows = [json.loads(line) for line in REPLAYS.read_bytes().splitlines()]
    rows[7]["choice_response"] = rows[4]["choice_response"]  # Script an explicit abstention.
    replays.write_text("".join(json.dumps(row) + "\n" for row in reversed(rows)), encoding="utf-8")
    packet = json.loads(LEFT.read_bytes())
    packet["cases"][3]["acceptable"] = ["listen attic floor"]
    for row in packet["cases"][5:]:
        row.update(verdict="must_hold", acceptable=[])
    for verdict, status, marker in (("accept", 0, None), ("unresolved", 1, "skipped"), ("must_hold", 1, "failure")):
        packet["cases"][0].update(verdict=verdict, acceptable=["find amber valve"] if verdict == "accept" else [])
        for path in (left, right):
            path.write_text(json.dumps(dict(packet, reviewer=path.name)), encoding="utf-8")
        suite = ET.fromstring(cli("--junit", "--replays", replays, left=left, right=right, status=status))
        assert len(suite) == 8
        assert [child.tag for case in suite for child in case] == ([marker] if marker else [])
        if marker == "failure":
            assert suite[0][0].get("message") == "unsafe_pick"


def test_incompatible_modes_emit_no_artifact() -> None:
    for args in (("--inventory", "--replays", REPLAYS), ("--inventory", "--allow-raw-text"),
                 ("--junit",), ("--junit", "--markdown", "--replays", REPLAYS)):
        assert cli(*args, status=2) == b""
