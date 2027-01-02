"""Check the fictional transfer scenarios against the counts-only replay CLI."""

from __future__ import annotations

import json
import re
import runpy
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples/field-support/turn_demo.py"
DATA = DEMO.parent / "consensus"


def cli(*args: str | Path, status: int = 0) -> bytes:
    proc = subprocess.run([sys.executable, "-B", "-S", *args], cwd=ROOT, capture_output=True, timeout=15)
    assert proc.returncode == status, proc.stderr
    assert bool(proc.stderr) == (status == 2)
    if status == 2:
        assert not proc.stdout and b"PRIVATE" not in proc.stderr and b"Traceback" not in proc.stderr
    return proc.stdout


def test_only_prompt_links_change_and_each_report_matches_replay(tmp_path: Path) -> None:
    with patch.object(sys, "path", sys.path.copy()):
        cases = runpy.run_path(str(DEMO))["scenarios"]()
    path = tmp_path / "turn.json"
    for case, linked in zip(cases, ((4,), (5,), (4, 5), ()), strict=True):
        expected = json.loads((DATA / "turn.json").read_bytes())
        reasons = {3: "cutoff", 6: "previous_leg"}
        for offset in (4, 5):
            expected["replies"][offset - 3]["prompt_id"] = "audio-now" if offset in linked else "audio-old"
            reasons[offset] = "eligible" if offset in linked else "other_prompt"
        assert case["turn"] == expected
        assert case["reasons"] == reasons
        path.write_bytes(json.dumps(expected).encode())
        report = cli("-m", "jev_mcp.field_consensus", DATA / "review.json", "--nemo", DATA / "nemo.jsonl",
                     "--recorded", DATA / "first-args.json", DATA / "first-result.json",
                     "--recorded", DATA / "second-args.json", DATA / "second-result.json", "--turn", path)
        assert case["report"] == json.loads(report)


def test_offline_html_and_new_file_only(tmp_path: Path) -> None:
    raw = cli(DEMO)
    page = raw.decode("utf-8")
    assert page.lower().startswith("<!doctype html>")
    assert not re.search(r"<script|<form|<link|\bsrc=|https?://|@import", page, re.I)
    controls = re.findall(r'aria-controls="([^"]+)"', page)
    assert page.count('type="radio"') == len(set(controls)) == 4
    assert all(f'id="{panel}"' in page for panel in controls)
    dest = tmp_path / "PRIVATE.html"
    cli(DEMO, "--output", dest, "--output", dest, status=2)
    cli(DEMO, "--turn", "PRIVATE.json", "--output", dest, status=2)
    assert not dest.exists()
    assert not cli(DEMO, "--output", dest)
    assert dest.read_bytes() == raw
    dest.write_bytes(b"keep")
    cli(DEMO, "--output", dest, status=2)
    assert dest.read_bytes() == b"keep"


def test_markdown_adds_a_timed_contrast_to_the_four_html_scenarios(tmp_path: Path) -> None:
    with patch.object(sys, "path", sys.path.copy()):
        scenarios = runpy.run_path(str(DEMO))["scenarios"]
        rows = scenarios(timed=True)
        assert rows[:-1] == scenarios()
    review = json.loads((DATA / "review.json").read_bytes())
    assert review["case"]["fields"]["audio_guide"]["expected"] == "no"
    first, timed = rows[0]["turn"], rows[-1]["turn"]
    assert timed["trace"] == first["trace"]
    links = {r["offset"]: r["prompt_id"] for r in first["replies"]}
    assert {r["offset"]: r["prompt_id"] for r in timed["replies"]} == links
    assert rows[-1]["turn"] == json.loads((DATA / "timed-turn.json").read_bytes())
    assert rows[-1]["report"]["status"] == "missing"
    assert rows[-1]["reasons"][4] == "before_prompt"

    raw = cli(DEMO, "--markdown")
    assert raw == DEMO.with_name("which-reply.md").read_bytes().replace(b"\r\n", b"\n")
    sections = re.findall(r"<details\b[^>]*>(.*?)</details>", raw.decode("utf-8"), re.S)
    assert len(sections) == 5
    for section, row in zip(sections, rows, strict=True):
        assert "<summary>" in section and row["report"]["status"] in section.lower()
    assert re.search(r"\b950\s*ms\b.*\b1000\s*ms\b", sections[-1], re.S)

    dest = tmp_path / "PRIVATE.md"
    cli(DEMO, "--markdown", "--markdown", "--output", dest, status=2)
    assert not cli(DEMO, "--markdown", "--output", dest)
    assert dest.read_bytes() == raw
    dest.write_bytes(b"keep")
    cli(DEMO, "--markdown", "--output", dest, status=2)
    assert dest.read_bytes() == b"keep"
