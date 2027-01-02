"""Compare Gated directly with Always through the offline joint Choice CLI."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples/paired"
DEMO = DATA / "joint_demo.py"


def cli(*args: str | Path, status: int = 0) -> bytes:
    result = subprocess.run([sys.executable, "-B", "-S", *args], cwd=ROOT, capture_output=True, timeout=30)
    assert result.returncode == status, result.stderr
    assert bool(result.stderr) == (status == 2)
    if status == 2:
        assert not result.stdout
    for marker in (b"PRIVATE", b"bell-01", b"Small fox", b"Ringing bell.", b"blue box", b"Traceback"):
        assert marker not in result.stdout + result.stderr
    return result.stdout


def check_html(page: bytes, gained: int) -> None:
    text = " ".join(re.sub("<[^>]+>", " ", page.decode("utf-8")).split())
    assert "Lost exact 1" in text and f"Gained exact {gained}" in text
    assert b"<script" not in page and b"src=" not in page


def test_demo_equal_total_hides_a_lost_and_gained_exact_match() -> None:
    report = json.loads(cli(DEMO, "--matched"))
    stress = {"fewer": 1, "equal": 1, "more": 1, "edits_removed": 1, "edits_added": 1,
              "lost_exact": 1, "gained_exact": 1, "shared_equal": 0}
    assert report["stress"]["matched"] == stress
    assert report["original"]["matched"] == dict(stress, equal=2, more=0, edits_added=0, lost_exact=0, shared_equal=1)
    check_html(cli(DEMO, "--html"), gained=1)


def test_preservation_gate_compares_to_always_not_primary(tmp_path: Path) -> None:
    moon, nemo, context, requests, replies, refs = (tmp_path / name for name in
                                                   ("moon", "nemo", "PRIVATE", "requests", "replies", "refs"))
    moon.write_bytes(next(line for line in (DATA / "moonshine.jsonl").read_bytes().splitlines() if b"bell-01" in line))
    nemo.write_bytes(b'{"utterance_id":"bell-01","pred_text":"Small fox.","beams":[["Small fox.",-1],'
                     b'["Ringing bell.",-2]]}')
    context.write_bytes(b'{"utterance_id":"bell-01","prior_context":"PRIVATE"}')
    inputs = ("-m", "jev_mcp.joint_choice", "--moonshine", moon, "--nemo", nemo, "--context", context)
    prepare = (*inputs, "--requests", requests, "--allow-raw-text")
    score = (*inputs, "--replies", replies, "--references", refs)
    flags = ("--html", "--matched", "--require-preserved")
    for flag in flags:
        cli(*prepare, flag, status=2)
    assert not requests.exists()
    cli(*prepare)
    packet = json.loads(requests.read_bytes())
    offered = packet.pop("arguments")["questions"]["context_fit"]["criteria"]
    assert offered["h3"] == "Small fox."
    packet["response"] = {"ok": True, "answers": {"context_fit": {
        "type": "choice", "choice": "h3", "confidence": 1.0,
        "probabilities": {key: float(key == "h3") for key in offered},
    }}}
    replies.write_bytes(json.dumps(packet).encode())
    refs.write_bytes(b'{"utterance_id":"bell-01","reference":"Small fox."}')
    report = cli(*score, "--matched")
    assert report == cli(*score, "--require-preserved", status=1)
    assert report == cli(*score, "--matched", "--require-preserved", status=1)
    assert json.loads(report)["schema"] == "jev-joint-matched/v1"
    assert json.loads(report)["matched"]["edits_added"] == 2
    check_html(cli(*score, "--html", "--require-preserved", status=1), gained=0)
    for flag in flags:
        cli(*score, flag, flag, status=2)
    cli(*score, "--html", "--matched", status=2)

    # Always is now one edit off and Gated is two: worse, but no exact match was lost.
    refs.write_bytes(b'{"utterance_id":"bell-01","reference":"Small pup."}')
    changes = json.loads(cli(*score, "--require-preserved"))["matched"]
    assert (changes["more"], changes["edits_added"], changes["lost_exact"]) == (1, 1, 0)
