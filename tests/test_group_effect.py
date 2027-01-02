"""Leave-one-group-out sensitivity of the fictional paired context replay."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

import pytest

from examples.paired import context_pair_demo as demo
from jev_mcp._group_effect import summarize


def cli(*args: str | Path, status: int = 0) -> bytes:
    proc = subprocess.run([sys.executable, "-B", "-S", *args], cwd=Path(__file__).resolve().parents[1],
                          capture_output=True, timeout=30)
    assert proc.returncode == status, proc.stderr
    assert bool(proc.stderr) == (status == 2)
    if status:
        assert not proc.stdout
    for marker in (b"private-", b"bell-01", b"box-02", b"wind-03", b"weather station", b"Traceback"):
        assert marker not in proc.stdout + proc.stderr
    return proc.stdout


@pytest.fixture
def command(tmp_path: Path) -> tuple[str | Path, ...]:
    root = tmp_path / "private-bundle"
    demo.build(root)
    return "-m", "jev_mcp.context_pair", "--root", root, "--preflight", root / "preflight.json"


ROWS = [json.dumps({"utterance_id": key, "group": f"private-{i}"}).encode()
        for i, key in enumerate(("wind-03", "bell-01", "box-02"))]


def test_groups_extend_matched_report_without_exposing_ids(command: tuple[str | Path, ...], tmp_path: Path) -> None:
    path = tmp_path / "private-groups"
    path.write_bytes(b"\r\n".join(ROWS))
    default = json.loads(cli(*command, "--matched"))
    assert "group_effect" not in default
    args = (*command, "--matched", "--groups", path)
    report = json.loads(cli(*args))
    assert report.pop("group_effect") == {
        "groups": 3, "groups_sha256": sha256(path.read_bytes()).hexdigest(),
        "nemo": dict(edits_saved=2, min_remaining=1, max_remaining=2, better=3, same=0, worse=0),
        "moonshine": dict(edits_saved=0, min_remaining=-1, max_remaining=1, better=1, same=1, worse=1),
    }
    assert report == default
    html = cli(*args, "--html")
    text = " ".join(re.sub("<[^>]+>", " ", html.decode()).split())
    assert "3 declared groups" in text and "-1 to +1" in text
    assert not re.search(rb"[0-9a-f]{64}", html)


def test_demo_omits_both_helpful_clips_together() -> None:
    effect = json.loads(cli(demo.__file__, "--groups"))["group_effect"]
    assert effect["groups"] == 2
    assert effect["nemo"] == dict(edits_saved=2, min_remaining=0, max_remaining=2, better=1, same=1, worse=0)
    assert effect["moonshine"] == dict(edits_saved=0, min_remaining=0, max_remaining=0, better=0, same=2, worse=0)
    cli(demo.__file__, "--groups", "--groups", status=2)


def test_reject_incomplete_duplicate_or_degenerate_groups(command: tuple[str | Path, ...], tmp_path: Path) -> None:
    path, output = tmp_path / "private-groups", tmp_path / "result"
    args = (*command, "--groups", path, "--output", output)
    raw = b"\n".join(ROWS)
    path.write_bytes(raw)
    cli(*args, "--groups", path, status=2)
    for data in (b"\n".join(ROWS[:-1]), raw + b"\n" + ROWS[0], raw.replace(b"box-02", b"private-other"),
                 re.sub(rb"private-\d", b"private-one", raw), raw.replace(b"{", b'{"group":"private-x",', 1)):
        path.write_bytes(data)
        cli(*args, status=2)
    assert not output.exists()


def test_omitting_a_whole_group_reverses_the_gain() -> None:
    edits = {"a": (4, 1), "b": (1, 0), "c": (0, 2)}
    assert summarize(edits, {"a": "x", "b": "x", "c": "y"}) == {
        "edits_saved": 2, "min_remaining": -2, "max_remaining": 4, "better": 1, "same": 0, "worse": 1,
    }
