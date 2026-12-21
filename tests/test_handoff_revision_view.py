"""Prove the static handoff page matches the actual v1 backend output."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "source-correction"


def report(after: Path = DEMO / "scripted-after.json") -> bytes:
    result = subprocess.run([sys.executable, "-BS", "-m", "jev_mcp.handoff_revision", DEMO / "fictional.json",
                             "--before-pairing", DEMO / "scripted-before.json", "--after-pairing", after],
                            cwd=ROOT, capture_output=True, timeout=10, check=True)
    assert not result.stderr
    return result.stdout


def render(raw: bytes, *extra: Path) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([sys.executable, "-BS", DEMO / "render.py", *extra], input=raw,
                          cwd=ROOT, capture_output=True, timeout=10)


def test_producer_renderer_and_checked_in_page_are_byte_equal(tmp_path: Path) -> None:
    raw = report()
    output = render(raw)
    assert (output.returncode, output.stderr) == (0, b"")
    assert output.stdout == (DEMO / "fictional-report.html").read_bytes()
    local = tmp_path / "PRIVATE filename.json"
    local.write_bytes(raw)
    assert render(b"", local).stdout == output.stdout
    assert all(value not in output.stdout for value in (b"32 cm", b"28 cm", b"draft label", b"PRIVATE",
                                                        b"<script", b"scripted-before.json"))
    assert b"Shadow review only" in output.stdout and b"not approval" in output.stdout


def test_source_and_advice_changes_keep_both_choices_visible(tmp_path: Path) -> None:
    packet = json.loads((DEMO / "scripted-after.json").read_bytes())
    packet["replies"]["wall-label"]["answers"]["handoff"]["choice"] = "inspect_source"
    after = tmp_path / "after.json"
    after.write_text(json.dumps(packet), encoding="utf-8")
    output = render(report(after))
    assert (output.returncode, output.stderr) == (0, b"")
    card = output.stdout.split(b">wall-label</h3>", 1)[1].split(b"</article>", 1)[0]
    assert b"Before suggestion</dt><dd>Stage proof" in card
    assert b"After suggestion</dt><dd>Inspect source" in card
    assert b"board-width" in card and b"Advice also changed." in card
    assert b"Human recheck required" in card


def test_malformed_or_inconsistent_input_is_refused_before_html() -> None:
    raw = report()
    bad = [b"\xff", b" " * 16_385, (DEMO / "scripted-before.json").read_bytes(),
           raw.replace(b'"mode":', br'"\u006dode":"shadow_only","mode":', 1)]
    for mode in ("reason", "flag", "count", "markup", "empty", "duplicate", "raw-extra"):
        value = json.loads(raw)
        row = value["handoffs"][1]
        if mode == "reason":
            row["review_reason"] = "advice_changed"
        elif mode == "flag":
            row["human_recheck_required"] = 1
        elif mode == "count":
            value["counts"]["source_changed"] = False
        elif mode == "markup":
            row["changed_sources"] = ["PRIVATE<markup>"]
        elif mode == "empty":
            value["handoffs"] = []
        elif mode == "duplicate":
            row["id"] = value["handoffs"][0]["id"]
        else:
            row["source_text"] = "PRIVATE"
        bad.append(json.dumps(value).encode("utf-8"))
    for item in bad:
        rejected = render(item)
        assert (rejected.returncode, rejected.stdout) == (2, b"")
        assert b"expected a bounded, consistent" in rejected.stderr and b"PRIVATE" not in rejected.stderr



def test_invalid_cli_arguments_do_not_echo_a_value() -> None:
    result = subprocess.run([sys.executable, "-BS", DEMO / "render.py", "--PRIVATE-value"],
                            cwd=ROOT, capture_output=True, timeout=10)
    assert (result.returncode, result.stdout) == (2, b"")
    assert b"PRIVATE" not in result.stderr and b"invalid arguments" in result.stderr
