"""Check the packet-bound reply route against completed-case replay."""

from __future__ import annotations

import json
import runpy
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples" / "paired"
FILES = {"replies": "PRIVATE.jsonl", "receipt": "receipt.json", "neutral": "neutral.json", "prior": "prior.json"}
PAIRED = ("replies", "receipt")


@pytest.fixture
def replies(tmp_path: Path) -> Path:
    demo = runpy.run_path(str(DATA / "context_trial_demo.py"))
    demo["fixtures"](tmp_path)
    path = tmp_path / FILES["replies"]
    demo["write_replies"](tmp_path / "requests.jsonl", path)
    return path


def cli(path: Path, *names: str, status: int = 0) -> bytes:
    args = [arg for name in names for arg in ("--" + name, path.parent / FILES[name])]
    result = subprocess.run(
        [sys.executable, "-B", "-S", "-m", "jev_mcp.context_trial", "--moonshine", DATA / "moonshine.jsonl",
         "--plan", path.parent / "plan.jsonl", "--references", DATA / "references.jsonl", *args],
        cwd=ROOT, capture_output=True, timeout=10,
    )
    assert result.returncode == status, result.stderr
    assert bool(result.stderr) == (status == 2)
    if status == 2:
        assert not result.stdout
    for marker in (b"PRIVATE", b"wind-03", b"Quiet.", b"weather station", b"Traceback"):
        assert marker not in result.stdout + result.stderr
    return result.stdout


def test_unordered_replies_match_manifests_and_keep_completed_failures(replies: Path) -> None:
    rows = replies.read_bytes().splitlines(keepends=True)
    replies.write_bytes(b"".join(reversed(rows)))
    assert cli(replies, *PAIRED) == cli(replies, "neutral", "prior")
    failure = {"ok": False, "error": "PRIVATE failure"}
    (replies.parent / "prior-wind-03-reply.json").write_bytes(json.dumps(failure).encode())
    with replies.open("wb") as stream:
        for line in rows:
            row = json.loads(line)
            if (row["arm"], row["utterance_id"]) == ("prior", "wind-03"):
                row["choice_response"] = failure
            stream.write(json.dumps(row).encode() + b"\n")
    report = cli(replies, *PAIRED)
    assert report == cli(replies, "neutral", "prior")
    assert json.loads(report)["prior"]["coverage"]["completed_application_failure"] == 1


def test_replies_require_exactly_one_receipt_and_no_manifests(replies: Path) -> None:
    cli(replies, status=2)
    for name in FILES:
        cli(replies, name, status=2)
        cli(replies, *PAIRED, name, status=2)
    receipt = replies.parent / "receipt.json"
    saved = json.loads(receipt.read_bytes())
    saved["requests_sha256"] = "0" * 64
    receipt.write_bytes(json.dumps(saved).encode())
    cli(replies, *PAIRED, status=2)


def test_every_packet_needs_one_matching_completed_response(replies: Path) -> None:
    first, second, *rest = replies.read_bytes().splitlines(keepends=True)
    tail = second + b"".join(rest)
    packet = (replies.parent / "requests.jsonl").read_bytes().splitlines(keepends=True)[0]
    digest = sha256(packet).hexdigest().encode()
    other = json.loads(second)["packet_sha256"].encode()
    assert digest in first and packet.endswith(b"\n")
    for invalid in (
        tail, first + first + tail, first + first + b"".join(rest),
        first.replace(digest, other) + second.replace(other, digest) + b"".join(rest),
        first.replace(digest, sha256(packet[:-1]).hexdigest().encode()) + tail,
        first.replace(digest, digest.upper()) + tail,
        b'{"PRIVATE":true,' + first[1:] + tail,
        b'{"arm":"PRIVATE",' + first[1:] + tail,
        json.dumps(dict(json.loads(first), choice_response={"ok": False})).encode() + b"\n" + tail,
        b" " * 16384 + first + tail,
    ):
        replies.write_bytes(invalid)
        cli(replies, *PAIRED, status=2)
