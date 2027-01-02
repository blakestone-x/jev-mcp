"""Replay field-level unanimity on fictional saved decoder beams."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from jev_mcp._field_consensus import evaluate_consensus
from jev_mcp._field_support import build_request

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples/field-support/consensus"
REVIEW = DATA / "review.json"
NEMO, MOON = ("--nemo", DATA / "nemo.jsonl"), ("--moonshine", DATA / "moonshine.jsonl")
FIRST = ("--recorded", DATA / "first-args.json", DATA / "first-result.json")
SECOND = ("--recorded", DATA / "second-args.json", DATA / "second-result.json")


def cli(*args: str | Path, status: int = 0) -> bytes:
    proc = subprocess.run([sys.executable, "-B", "-S", "-m", "jev_mcp.field_consensus", REVIEW, *args],
                          cwd=ROOT, capture_output=True, timeout=15)
    assert proc.returncode == status, proc.stderr
    assert bool(proc.stderr) == (status == 2)
    if status == 2:
        assert not proc.stdout
    public = proc.stderr + (b"" if "--request" in args else proc.stdout)
    for marker in (b"museum-01", b"Audio guides", b"PRIVATE", b"Traceback", b"probabilities"):
        assert marker not in public
    return proc.stdout


def test_decoder_parity_and_recording_order() -> None:
    raw = cli(*NEMO, *FIRST, *SECOND)
    assert cli(*MOON, *SECOND, *FIRST) == raw
    report = json.loads(raw)
    assert report["schema"] == "jev-field-consensus/v1" and report["candidates"] == 2
    assert report["totals"] == {"disputed": 2, "wrong_avoided": 1, "unsupported_avoided": 0, "correct_withheld": 1}
    assert sorted(report["rows"], key=lambda row: row["field"]) == [
        dict(field="audio_guide", disputed=True, top1="wrong", consensus="missed"),
        dict(field="guided_tour", disputed=False, top1="correct", consensus="correct"),
        dict(field="lunch_room", disputed=True, top1="correct", consensus="missed"),
    ]


def test_requests_use_distinct_text_in_first_seen_order(tmp_path: Path) -> None:
    path = tmp_path / "PRIVATE"
    row = json.loads(NEMO[1].read_bytes())
    row["beams"].insert(1, [row["pred_text"], -2.5])
    path.write_bytes(json.dumps(row).encode())
    for slot, args in (("h1", FIRST[1]), ("h2", SECOND[1])):
        request = cli("--nemo", path, "--request", slot, "--allow-raw-text")
        assert json.loads(request) == json.loads(args.read_bytes())
    cli("--nemo", path, "--request", "h3", "--allow-raw-text", status=2)
    assert cli("--nemo", path, *FIRST, *SECOND) == cli(*NEMO, *FIRST, *SECOND)
    row["beams"].pop()
    path.write_bytes(json.dumps(row).encode())
    cli("--nemo", path, "--request", "h1", "--allow-raw-text", status=2)


def test_bad_joins_and_modes_never_emit_partial_results(tmp_path: Path) -> None:
    path = tmp_path / "PRIVATE"
    path.write_bytes(NEMO[1].read_bytes().replace(b"museum-01", b"museum-02"))
    cli("--nemo", path, *FIRST, *SECOND, status=2)
    for args in (("--request", "h1"), FIRST, (*FIRST, *FIRST), (*FIRST, *SECOND, "--allow-raw-text"),
                 (*FIRST, "--recorded", SECOND[1], FIRST[2]), (*MOON, *FIRST, *SECOND)):
        cli(*NEMO, *args, status=2)


def test_two_unsupported_choices_can_disagree_even_when_a_majority_agrees() -> None:
    case = json.loads(REVIEW.read_bytes())["case"]
    case["fields"]["lunch_room"].update(support="unmentioned", expected=None)
    texts = ["First.", "Second.", "Third."]
    captures: dict[str, object] = {}
    for i, text in enumerate(texts, 1):
        picks = {"guided_tour": "yes" if i < 3 else "abstain", "audio_guide": "yes",
                 "lunch_room": "yes" if i < 3 else "no"}
        answers = {field: {"type": "choice", "choice": pick} for field, pick in picks.items()}
        captures[f"h{i}"] = {"schema": "jev-field-capture/v1", "arguments": build_request(dict(case, transcript=text)),
                             "reply": {"ok": True, "answers": answers}}
    report = evaluate_consensus(case, texts, captures)
    assert report["totals"] == {"disputed": 2, "wrong_avoided": 0, "unsupported_avoided": 1, "correct_withheld": 1}
    rows = report["rows"]
    assert isinstance(rows, list)
    assert dict(field="audio_guide", disputed=False, top1="wrong", consensus="wrong") in rows
    assert dict(field="lunch_room", disputed=True, top1="unsupported", consensus="withheld") in rows
