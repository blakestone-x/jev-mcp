"""Verify that the fictional HTML renders the original transfer CLI receipts."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = Path("examples/transfer-continuity")
GENERATOR = EXAMPLE / "build_evidence.py"
PAGE = EXAMPLE / "fictional-evidence.html"
FIXTURES = ("fictional.json", "swapped-origin.json")


def _run(cwd: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([sys.executable, "-B", "-S", *args], cwd=cwd, capture_output=True, check=False, timeout=30)


def _copy_example(tmp_path: Path) -> None:
    shutil.copytree(ROOT / "jev_mcp", tmp_path / "jev_mcp", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / EXAMPLE, tmp_path / EXAMPLE)


def test_generated_example_reproducible_and_contains_exact_cli_receipts() -> None:
    page = (ROOT / PAGE).read_bytes()
    check = _run(ROOT, str(GENERATOR), "--check")
    assert (check.returncode, check.stdout, check.stderr) == (0, b"", b"")
    generated = _run(ROOT, str(GENERATOR))
    assert (generated.returncode, generated.stdout, generated.stderr) == (0, page, b"")
    text = page.decode("utf-8")
    for label, fixture in zip(("A", "B"), FIXTURES, strict=True):
        cli = _run(ROOT, "-m", "jev_mcp.transfer_continuity", str(EXAMPLE / fixture))
        assert (cli.returncode, cli.stderr) == (0, b"")
        receipt = re.search(fr'<pre id="receipt-{label}">(.*?)</pre>', text, re.DOTALL)
        assert receipt and unescape(receipt[1]).encode("utf-8") == cli.stdout.replace(b"\r\n", b"\n")
    assert "<script" not in text and "<form" not in text
    visible_quotes = re.findall(r"<blockquote>(.*?)</blockquote>", text)
    assert visible_quotes == [
        "Where can I get a gallery map?",
        "Where can I get a gallery map?",
        "I have a question about my museum visit.",
        "What time does the paper workshop start?",
        "I have a question about my museum visit.",
    ]


def test_crlf_cli_transport_yields_the_same_html() -> None:
    # Exercise real child CLI output under the other transport newline convention.
    launcher = r"""
import runpy
import subprocess
import sys

original_run = subprocess.run

def crlf_run(*args, **kwargs):
    result = original_run(*args, **kwargs)
    result.stdout = result.stdout.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    return result

subprocess.run = crlf_run
sys.argv = [sys.argv[1]]
runpy.run_path(sys.argv[0], run_name="__main__")
"""
    generated = _run(ROOT, "-c", launcher, str(GENERATOR))
    assert (generated.returncode, generated.stdout, generated.stderr) == (0, (ROOT / PAGE).read_bytes(), b"")


def test_drift_or_invalid_trace_refuses_to_replace_generated_example(tmp_path: Path) -> None:
    _copy_example(tmp_path)
    page = tmp_path / PAGE
    edited = page.read_bytes() + b"\n"
    page.write_bytes(edited)
    checked = _run(tmp_path, str(GENERATOR), "--check")
    assert (checked.returncode, checked.stdout) == (2, b"")
    assert checked.stderr.startswith(b"STALE:")
    assert page.read_bytes() == edited

    fixture = tmp_path / EXAMPLE / FIXTURES[1]
    trace = json.loads(fixture.read_bytes())
    trace["events"][-1]["text"] = "A different but valid final line."
    fixture.write_text(json.dumps(trace), encoding="utf-8")
    drift = _run(tmp_path, str(GENERATOR), "--write")
    assert (drift.returncode, drift.stdout) == (2, b"")
    assert drift.stderr.startswith(b"INVALID:")
    assert page.read_bytes() == edited
    trace["through_offset"] += 1
    fixture.write_text(json.dumps(trace), encoding="utf-8")
    invalid = _run(tmp_path, str(GENERATOR), "--write")
    assert (invalid.returncode, invalid.stdout) == (2, b"")
    assert invalid.stderr.startswith(b"INVALID:")
    assert page.read_bytes() == edited


def test_fixture_markup_stays_literal_in_html(tmp_path: Path) -> None:
    _copy_example(tmp_path)
    for name in FIXTURES:
        fixture = tmp_path / EXAMPLE / name
        trace = json.loads(fixture.read_bytes())
        trace["events"][-1]["text"] = "<b>Literal & evidence</b>"
        fixture.write_text(json.dumps(trace), encoding="utf-8")
    rendered = _run(tmp_path, str(GENERATOR))
    assert (rendered.returncode, rendered.stderr) == (0, b"")
    assert b"<b>Literal" not in rendered.stdout
    assert rendered.stdout.count(b"&lt;b&gt;Literal &amp; evidence&lt;/b&gt;") == 3


def test_playback_timeline_matches_reports_and_visible_event_order() -> None:
    replay = str(EXAMPLE / "replay_playback.py")
    default = _run(ROOT, replay)
    timeline = _run(ROOT, replay, "--timeline")
    page = _run(ROOT, str(GENERATOR))
    for result in (default, timeline, page):
        assert (result.returncode, result.stderr) == (0, b"")
        assert not re.search(rb"pairing_sha256|[0-9a-f]{64}|map-again", result.stdout)
    reports = json.loads(default.stdout)
    rows = json.loads(timeline.stdout)
    text = page.stdout.decode("utf-8")
    labels = {"queue": "Queued", "mark": "Mark returned", "clear": "Cleared", "correction": "Correction"}
    expected = {
        "clean": ["queue", "mark"],
        "cleared": ["queue", "clear", "mark"],
        "stale": ["queue", "correction", "mark", "queue", "mark"],
    }
    assert rows.keys() == reports.keys() == expected.keys()
    for name, events in expected.items():
        code = 0 if name == "clean" else 1
        assert rows[name] == {"events": events, "report": reports[name], "exit_code": code}
        card = re.search(fr'<article [^>]*aria-labelledby="{name}-title"[^>]*>(.*?)</article>', text, re.DOTALL)
        assert card and f"Exit {code}" in card[1]
        steps = re.findall(r'<li class="event-([a-z]+)">(.*?)</li>', card[1])
        assert steps == [(kind, labels[kind]) for kind in events]
        receipt = re.search(fr'<pre id="playback-{name}">(.*?)</pre>', card[1], re.DOTALL)
        assert receipt and json.loads(unescape(receipt[1])) == reports[name]


def test_failed_playback_replay_cannot_replace_page(tmp_path: Path) -> None:
    _copy_example(tmp_path)
    original = (tmp_path / PAGE).read_bytes()
    (tmp_path / EXAMPLE / "replay_playback.py").write_bytes(b"raise SystemExit(2)\n")
    result = _run(tmp_path, str(GENERATOR), "--write")
    assert (result.returncode, result.stdout) == (2, b"")
    assert result.stderr.startswith(b"INVALID:")
    assert (tmp_path / PAGE).read_bytes() == original
