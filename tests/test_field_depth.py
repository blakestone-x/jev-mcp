"""Replay fictional field recordings across distinct transcript depths."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples/field-support/consensus"
DEPTH = ("-m", "jev_mcp.field_depth")
DEMO = DATA.parent / "depth_demo.py"


def cli(*args: str | Path, status: int = 0) -> bytes:
    proc = subprocess.run([sys.executable, "-B", "-S", *args], cwd=ROOT, capture_output=True, timeout=20)
    assert proc.returncode == status, proc.stderr
    assert bool(proc.stderr) == (status == 2)
    if status == 2:
        assert not proc.stdout
    illustrative = args[0] == DEMO and "--html" in args and not status
    if not illustrative:
        assert b"audio guides" not in (proc.stdout + proc.stderr).lower()
    for marker in (b"museum-", b"guided_tour", b"fictional-script", b"PRIVATE", b"Traceback"):
        assert marker not in proc.stdout + proc.stderr
    return proc.stdout


def write(path: Path, *rows: object) -> None:
    path.write_bytes(b"\n".join(json.dumps(row).encode() for row in rows))


def recording(name: str) -> dict[str, Any]:
    return {
        "utterance_id": "museum-01",
        "arguments": json.loads((DATA / f"{name}-args.json").read_bytes()),
        "result": json.loads((DATA / f"{name}-result.json").read_bytes()),
    }


def test_demo_keeps_singleton_errors_and_counts_disputed_calls_once() -> None:
    first = dict(k=1, at_k=3, utterances_disputed=0, perfect_lost=0, disputed=0, wrong_avoided=0,
                 unsupported_avoided=0, correct_withheld=0, wrong_remaining=2, unsupported_remaining=0)
    second = dict(first, k=2, at_k=2, utterances_disputed=1, disputed=2, wrong_avoided=1,
                  correct_withheld=1, wrong_remaining=1)
    third = dict(second, k=3, at_k=1, utterances_disputed=2, perfect_lost=1, disputed=3, correct_withheld=2)
    assert json.loads(cli(DEMO)) == {
        "schema": "jev-field-depth/v1", "utterances": 3, "fields": 9, "singletons": 1,
        "rows": [first, second, third],
    }


def test_distinct_ranks_not_recording_order_drive_disputes(tmp_path: Path) -> None:
    reviews, saved, beams = tmp_path / "reviews", tmp_path / "saved", tmp_path / "beams"
    review = json.loads((DATA / "review.json").read_bytes())
    review["case"]["fields"]["lunch_room"].update(support="unmentioned", expected=None)
    write(reviews, review)
    write(saved, recording("second"), recording("first"))
    row = json.loads((DATA / "nemo.jsonl").read_bytes())
    row["beams"].insert(1, [row["pred_text"], -2.5])
    write(beams, row)
    args = (*DEPTH, reviews, "--recordings", saved)
    raw = cli(*args, "--nemo", beams)
    assert raw == cli(*args, "--moonshine", DATA / "moonshine.jsonl")
    first, second = json.loads(raw)["rows"]
    assert (first["wrong_remaining"], first["unsupported_remaining"]) == (1, 1)
    assert second == dict(k=2, at_k=1, utterances_disputed=1, perfect_lost=0, disputed=2, wrong_avoided=1,
                          unsupported_avoided=1, correct_withheld=0, wrong_remaining=0, unsupported_remaining=0)


def test_rejects_mismatched_reviews_missing_duplicate_or_stale_recordings(tmp_path: Path) -> None:
    reviews, saved = tmp_path / "reviews", tmp_path / "PRIVATE"
    args = (*DEPTH, reviews, "--nemo", DATA / "nemo.jsonl", "--recordings", saved)
    review = json.loads((DATA / "review.json").read_bytes())
    first, second = recording("first"), recording("second")
    write(saved, first, second)
    for rows in ((review, review), (dict(review, utterance_id="other"),)):
        write(reviews, *rows)
        cli(*args, status=2)
    write(reviews, review)
    cli(*args, "--recordings", saved, status=2)
    stale = recording("second")
    stale["arguments"]["state"]["transcript"] = "PRIVATE"
    for parts in ((first,), (first, first), (first, stale), (first, dict(second, utterance_id="other")),
                  (first, dict(second, result={"ok": False, "error": "PRIVATE"}))):
        write(saved, *parts)
        cli(*args, status=2)


def test_offline_depth_panels_and_new_files(tmp_path: Path) -> None:
    saved = tmp_path / "saved"
    write(saved, recording("first"), recording("second"))
    reviews = tmp_path / "reviews"
    write(reviews, json.loads((DATA / "review.json").read_bytes()))
    local = (*DEPTH, reviews, "--nemo", DATA / "nemo.jsonl", "--recordings", saved)
    for args in ((DEMO,), local):
        report = json.loads(cli(*args))
        page = cli(*args, "--html")
        text = page.decode("utf-8")
        assert all(token not in text.lower() for token in ("<script", "https:", "http:", " src=", "@import"))
        assert ("<aside>" in text) == (args == (DEMO,))
        assert text.count('type="radio"') == len(report["rows"])
        for row in report["rows"]:
            k = row["k"]
            assert f'id="depth-{k}"' in text and f'for="depth-{k}"' in text
            panel = text.split(f'id="result-{k}"')[1].split("</section>")[0]
            assert f'Perfect clips lost</dt><dd>{row["perfect_lost"]}</dd>' in panel

        target = tmp_path / f'{report["utterances"]}.html'
        assert not cli(*args, "--html", "--output", target)
        cli(*args, "--output", target, status=2)
        assert target.read_bytes() == page
        output = target.with_suffix(".json")
        cli(*args, "--output", output, "--output", target, status=2)
        cli(*args, "--html", "--html", "--output", output, status=2)
        assert not output.exists()
        assert not cli(*args, "--output", output)
        assert json.loads(output.read_bytes()) == report

    write(saved, recording("first"))
    failed = tmp_path / "PRIVATE.html"
    cli(*local, "--html", "--output", failed, status=2)
    assert not failed.exists()
