"""Verify stored NeMo rank and reference joins through the actual CLI."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import cast

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "examples" / "nemo" / "beams.jsonl"
REFERENCES = ROOT / "examples" / "nemo" / "references.jsonl"


def run(manifest: Path = MANIFEST, references: Path | None = None) -> subprocess.CompletedProcess[str]:
    args = [sys.executable, "-m", "jev_mcp.nemo_beams", str(manifest)]
    if references is not None:
        args += ["--references", str(references)]
    return subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=10)


def test_import_keeps_rank_scores_duplicates_and_excludes_copied_fields() -> None:
    output = run()
    assert output.returncode == 0 and output.stderr == ""
    assert run().stdout == output.stdout
    packet = json.loads(output.stdout)
    assert packet["source"] == {"reader_contract": "nemo-v2.7.3-write_transcription",
                                "beams_sha256": hashlib.sha256(MANIFEST.read_bytes()).hexdigest()}
    first, second = packet["utterances"]
    assert (first["utterance_id"], first["source_line"]) == ("bird-01", 1)
    assert first["beams"] == [
        {"id": "h1", "rank": 1, "text": "An amber bird.", "raw_score": -9},
        {"id": "h2", "rank": 2, "text": "An umber bird.", "raw_score": -5},
        {"id": "h3", "rank": 3, "text": "An umber bird.", "raw_score": -7},
    ]
    assert second["beams"][1]["text"] == ""  # A silence hypothesis is real data.
    assert all(marker not in output.stdout for marker in ("IGNORED_MANIFEST_GOLD", ".wav", "acoustic_score"))


def test_reference_join_uses_ids_not_line_order_and_never_outputs_text() -> None:
    output = run(references=REFERENCES)
    assert output.returncode == 0 and output.stderr == ""
    report = json.loads(output.stdout)
    assert report["references_sha256"] == hashlib.sha256(REFERENCES.read_bytes()).hexdigest()
    assert report["acoustic_top1"] == {"edits": 2, "reference_words": 5, "wer": 0.4}
    assert report["closed_set_oracle"] == {"edits": 1, "reference_words": 5, "wer": 0.2}
    assert [row["utterance_id"] for row in report["outcomes"]] == ["bird-01", "light-02"]
    assert all(marker not in output.stdout for marker in ("amber", "umber", "lantern", ".wav", "raw_score", "Jev"))


def test_offline_viewer_embeds_exact_producer_report() -> None:
    page = (MANIFEST.parent / "evidence.html").read_text(encoding="utf-8")
    sample = re.findall(r'<script id="sample-report" type="application/json">(.*?)</script>', page, re.S)
    assert len(sample) == 1
    actual = run(references=REFERENCES)
    assert actual.returncode == 0 and actual.stderr == ""
    assert json.loads(sample[0]) == json.loads(actual.stdout)


def test_rank_only_baseline_matches_existing_evaluator_on_same_texts(tmp_path: Path) -> None:
    # Hand-written test-only scores establish the same h1 ranking; raw NeMo
    # scores are deliberately never converted to Jev's policy scale.
    obs = {
        "schema": "jev-nbest/v1", "context": "A fictional gallery.",
        "candidates": [
            {"id": "h1", "text": "An amber bird.", "acoustic_score": 9000},
            {"id": "h2", "text": "An umber bird.", "acoustic_score": 8000},
        ],
    }
    corpus = {"schema": "jev-nbest-eval/v1", "cases": [
        {"id": "bird-01", "reference": "An umber bird.", "observation": obs, "choice_response": {"ok": False}},
    ]}
    path = tmp_path / "eval.json"
    path.write_text(json.dumps(corpus))
    eval_cli = subprocess.run([sys.executable, "-m", "jev_mcp.nbest_eval", str(path)], cwd=ROOT,
                              capture_output=True, text=True, timeout=10, check=True)
    manifest, refs = tmp_path / "one.jsonl", tmp_path / "ref.jsonl"
    manifest.write_bytes(MANIFEST.read_bytes().splitlines()[0] + b"\n")
    refs.write_bytes(REFERENCES.read_bytes().splitlines()[1] + b"\n")
    baseline = run(manifest, refs)
    assert baseline.returncode == 0, baseline.stderr
    for key in ("acoustic_top1", "closed_set_oracle"):
        assert json.loads(baseline.stdout)[key] == json.loads(eval_cli.stdout)[key]


def test_explicit_one_beam_contributes_to_top1_and_oracle_denominators(tmp_path: Path) -> None:
    path = tmp_path / "single-beam.jsonl"
    line = {"utterance_id": "solo-01", "pred_text": "", "beams": [["", -9.0]]}
    path.write_text(json.dumps(line) + "\n", encoding="utf-8")
    imported = run(path)
    assert imported.returncode == 0, imported.stderr
    assert json.loads(imported.stdout)["utterances"][0]["beams"] == [
        {"id": "h1", "rank": 1, "text": "", "raw_score": -9.0},
    ]
    refs = tmp_path / "refs.jsonl"
    refs.write_text('{"utterance_id":"solo-01","reference":"A bell."}\n', encoding="utf-8")
    scored = run(path, refs)
    assert scored.returncode == 0, scored.stderr
    result = json.loads(scored.stdout)
    assert result["acoustic_top1"] == result["closed_set_oracle"] == {"edits": 2, "reference_words": 2, "wer": 1}
    line.pop("beams")
    path.write_text(json.dumps(line), encoding="utf-8")
    assert run(path).returncode == 2


def test_malformed_input_fails_without_partial_output_or_path_echo(tmp_path: Path) -> None:
    path = tmp_path / "SECRET_AUDIO.wav"
    original = cast(dict[str, object], json.loads(MANIFEST.read_bytes().splitlines()[0]))
    invalid: list[dict[str, object]] = [
        {"pred_text": "PRIVATE_MISMATCH"},
        {"pred_text_alt": "PRIVATE_MISMATCH"},
        {"beams": [["An amber bird.", True], ["L", 1]]},
        {"beams": [["An amber bird.", float("nan")], ["L", 1]]},
        {"beams": [["An amber bird.", "0.7"], ["L", 1]]},
        {"beams": [["An amber bird.", 10**1000], ["L", 1]]},
        {"beams": [["An amber bird.", 2, 3], ["L", 1]]},
        {"beams": []},
        {"beams": None},
        {"beams": [["An amber bird.", 2]] * 33},
        {"utterance_id": None},
    ]
    variants = [json.dumps({**original, **overrides}).encode() for overrides in invalid]
    line = MANIFEST.read_bytes().splitlines()[0]
    variants += [line + b"\n" + line, b"\n" + line, b'{"beams":[],"beams":[]}',
                 line.replace(b"-9", b"1e1000"), b"x" * 262145]
    for body in variants:
        path.write_bytes(body)
        output = run(path)
        assert output.returncode == 2 and output.stdout == "" and output.stderr
        assert "SECRET_AUDIO" not in output.stderr and "PRIVATE_MISMATCH" not in output.stderr


def test_reference_join_rejects_missing_extra_duplicate_or_unreviewed_fields(tmp_path: Path) -> None:
    path = tmp_path / "refs.jsonl"
    refs = REFERENCES.read_bytes().splitlines()
    cases = [refs[0], b"\n".join([*refs, refs[0]]),
             b"\n".join([*refs, refs[0].replace(b"light-02", b"PRIVATE_MISSING")]),
             b'{"utterance_id":"light-02","reference":"SECRET","context":"SECRET"}']
    for bad in cases:
        path.write_bytes(bad)
        out = run(references=path)
        assert out.returncode == 2 and out.stdout == ""
        assert "SECRET" not in out.stderr and "PRIVATE_MISSING" not in out.stderr
