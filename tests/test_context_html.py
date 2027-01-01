"""Check both offline HTML entry points without pinning styles or page layout."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from examples.paired import context_trial_demo as demo
from jev_mcp._context_html import render


def page(*args: str | Path, status: int = 0) -> str:
    result = subprocess.run(
        [sys.executable, "-B", "-S", *args, "--html"], cwd=demo.HERE.parents[1],
        env={**os.environ, "PYTHONIOENCODING": "ascii"}, capture_output=True, timeout=30,
    )
    assert result.returncode == status, result.stderr
    for marker in (b"PRIVATE", b"wind-03", b"weather station", b"Quiet.", b"Open blue box", b"Traceback"):
        assert marker not in result.stdout + result.stderr
    if status:
        assert not result.stdout and result.stderr
        return ""
    assert not result.stderr
    html = result.stdout.decode("utf-8")
    assert html.lower().startswith("<!doctype html>") and html.rstrip().endswith("</html>")
    assert not re.search(r"<script|\son\w+\s*=|\b(?:src|href)\s*=|@import|url\s*\(|https?://", html, re.I)
    return " ".join(re.sub(r"<[^>]*>", " ", html.split("<body", 1)[1]).split())


def test_synthetic_demo_reports_paired_changes_despite_equal_wer() -> None:
    text = page(demo.__file__)
    assert "Synthetic demo" in text and "Recorded replies" not in text
    for system in ("Top 1", "Neutral", "Prior"):
        assert f"{system} 2 33.3%" in text
    for outcome in ("Helped", "Tied", "Hurt"):
        assert f"1 {outcome}" in text
    for conflict in ("--permute", "--resume", "--html"):
        page(demo.__file__, conflict, status=2)


def test_recorded_failure_is_not_an_abstention(tmp_path: Path) -> None:
    demo.fixtures(tmp_path)
    args = ("-m", "jev_mcp.context_trial", "--moonshine", demo.HERE / "moonshine.jsonl",
            "--references", demo.HERE / "references.jsonl", "--plan", tmp_path / "plan.jsonl",
            "--neutral", tmp_path / "neutral.json", "--prior", tmp_path / "prior.json",
            "--receipt", tmp_path / "receipt.json")
    reply = tmp_path / "prior-wind-03-reply.json"
    reply.write_bytes(b'{"ok":false,"error":"PRIVATE failure"}')
    text = page(*args)
    assert "Recorded replies" in text and "Synthetic demo" not in text
    assert "Neutral 2 33.3%" in text and "Prior 3 50.0%" in text
    assert "Application failure 0 1" in text and "Explicit abstention 3 1" in text
    page(*args, "--html", status=2)
    reply.write_bytes(b'{"PRIVATE":')
    page(*args, status=2)


def test_equal_rates_do_not_round_to_zero_or_one_hundred_percent(tmp_path: Path) -> None:
    demo.write_replies(demo.prepare(tmp_path), tmp_path / "replies.jsonl")
    report = json.loads(demo.score(tmp_path))
    for edits, label in ((1, "0.03%"), (2999, "99.97%"), (3001, "100.03%")):
        for score in (report["top1"], report["neutral"]["with_top1_fallback"], report["prior"]["with_top1_fallback"]):
            score.update(edits=edits, reference_words=3000, wer=edits / 3000)
        assert render(report).count(label) == 3
