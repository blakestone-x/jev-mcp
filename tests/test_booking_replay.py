"""Verify the offline booking page against its public fixtures and audit CLIs."""

from __future__ import annotations

import json
import re
import runpy
import subprocess
import sys
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "examples/field-support"
DEMO = HERE / "replay.py"


def cli(*args: str | Path, status: int = 0) -> bytes:
    proc = subprocess.run([sys.executable, "-B", "-S", *args], cwd=ROOT, capture_output=True, timeout=15)
    assert proc.returncode == status, proc.stderr
    assert bool(proc.stderr) == (status == 2)
    if status == 2:
        assert not proc.stdout and b"PRIVATE" not in proc.stderr and b"Traceback" not in proc.stderr
    return proc.stdout


def test_page_is_standalone_and_starts_on_a_correction() -> None:
    page = cli(DEMO).decode("utf-8")
    assert not re.search(r"<script|<form|<link|\bsrc=|https?://|@import", page, re.I)
    radios = re.findall(r'<input\b[^>]*type="radio"[^>]*>', page)
    assert len(radios) == 5
    for name in ("prompt_only", "yes", "no", "yes_to_no", "no_to_yes"):
        radio, = [tag for tag in radios if f'id="{name}"' in tag]
        assert ("checked" in radio) == (name == "yes_to_no")
        assert f'for="{name}"' in page
    visible = " ".join(unescape(re.sub(r"<[^>]+>", " ", page)).split())
    assert json.loads((HERE / "fictional.json").read_bytes())["transcript"] in visible
    turns = json.loads((HERE / "turns.json").read_bytes())
    for key in ("agent", "yes", "no", "to_no", "to_yes"):
        assert turns[key] in visible


def test_output_is_new_only_and_no_private_input_is_accepted(tmp_path: Path) -> None:
    dest = tmp_path / "PRIVATE.html"
    cli(DEMO, "--output", dest, "--output", dest, status=2)
    cli(DEMO, "--capture", "PRIVATE.json", "--output", dest, status=2)
    assert not dest.exists()
    assert not cli(DEMO, "--output", dest)
    assert dest.read_bytes() == cli(DEMO)
    dest.write_bytes(b"keep")
    cli(DEMO, "--output", dest, status=2)
    assert dest.read_bytes() == b"keep"


def test_displayed_choices_and_outcomes_match_the_two_audits() -> None:
    data = runpy.run_path(str(HERE / "replay_data.py"))["build"]()
    for name in ("eager", "careful", "sticky", "corrected"):
        path = HERE / f"{name}.json"
        saved = json.loads(path.read_bytes())
        if name in ("eager", "careful"):
            report = cli("-m", "jev_mcp.field_support", HERE / "fictional.json", "--capture", path)
            rows, key = data["fields"], "field"
        else:
            report = cli("-m", "jev_mcp.caller_contrast", HERE / "turns.json", "--captures", path,
                         status=int(name == "sticky"))
            rows, key = data["scenarios"], "scenario"
        scores = json.loads(report)["rows"]
        assert [row[key] for row in rows] == [score[key] for score in scores]
        for row, score in zip(rows, scores, strict=True):
            capture, field = (saved, row[key]) if key == "field" else (saved[row[key]], "decision")
            choice = capture["reply"]["answers"][field]["choice"]
            assert row[name] == {"choice": choice, "outcome": score["outcome"]}
