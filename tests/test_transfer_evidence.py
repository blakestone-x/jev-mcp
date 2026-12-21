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
