"""Exercise the Moonshine adapter through its dependency-free CLI."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import cast

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "examples" / "moonshine"
COMPLETE = FIXTURES / "complete.jsonl"
REFERENCES = FIXTURES / "references.jsonl"


def run(path: Path = COMPLETE, references: Path | None = None) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-S", "-m", "jev_mcp.moonshine_beams", str(path)]
    if references is not None:
        command += ["--references", str(references)]
    return subprocess.run(command, cwd=ROOT, text=True, capture_output=True, timeout=10)


def first() -> dict[str, object]:
    return cast(dict[str, object], json.loads(COMPLETE.read_bytes().splitlines()[0]))


def test_packet_preserves_ties_and_empties_and_declares_provenance() -> None:
    result = run()
    assert result.returncode == 0 and not result.stderr
    assert run().stdout == result.stdout
    report = json.loads(result.stdout)
    assert report["schema"] == "jev-moonshine-beams/v1"
    assert report["source"] == {
        "declared_transformers_version": "4.57.6",
        "declared_model_id": "UsefulSensors/moonshine-base",
        "declared_length_penalty": 1.0,
        "export_sha256": hashlib.sha256(COMPLETE.read_bytes()).hexdigest(),
    }
    a, b = report["utterances"]
    assert a["source_line"] == 1
    assert [(s["id"], s["text"], s["sequence_score"]) for s in a["sequences"]] == [
        ("h1", "Amber feather.", -0.25), ("h2", "Umber feather.", -0.25), ("h3", "Umber feather.", -0.5),
    ]
    assert b["source_line"] == 2 and b["sequences"][0]["text"] == ""
    assert "acoustic_score" not in result.stdout and "references_sha256" not in result.stdout


def test_score_joins_reordered_ids_and_returns_counts_without_text() -> None:
    out = run(references=REFERENCES)
    assert out.returncode == 0 and not out.stderr
    report = json.loads(out.stdout)
    assert report["schema"] == "jev-moonshine-baseline/v1"
    assert report["acoustic_top1"] == {"edits": 2, "reference_words": 3, "wer": 2/3}
    assert report["closed_set_oracle"] == {"edits": 0, "reference_words": 3, "wer": 0}
    assert report["references_sha256"] == hashlib.sha256(REFERENCES.read_bytes()).hexdigest()
    assert [row["utterance_id"] for row in report["outcomes"]] == ["feather-01", "lamp-02"]
    assert all(secret not in out.stdout for secret in ("Umber", "Amber", "Lantern", "sequence_score"))


def test_unfinished_slots_remain_visible_but_stop_complete_beam_baseline() -> None:
    path = FIXTURES / "unfinished.jsonl"
    packet = run(path)
    assert packet.returncode == 0 and not packet.stderr
    beams = json.loads(packet.stdout)["utterances"][0]["sequences"]
    assert [b["completion"] for b in beams] == ["length_limit", "unknown"]
    score = run(path, REFERENCES)
    assert score.returncode == 2 and score.stdout == "" and "no complete-beam v1 baseline" in score.stderr


def test_malformed_export_rejects_whole_document_without_echoing_payload(tmp_path: Path) -> None:
    base = first()
    invalid: list[dict[str, object]] = [
        {"schema": "jev-nemo-beams/v1"}, {"transformers_version": "4.58.0"},
        {"model_id": "PRIVATE_SENTINEL"}, {"length_penalty": True},
        {"num_return_sequences": True}, {"num_return_sequences": 0}, {"num_return_sequences": 33},
        {"decoded_sequences": ["wrong-length"]}, {"sequences_scores": [-0.5, -0.1, -0.8]},
        {"sequences_scores": [True, -0.1, -0.8]}, {"sequences_scores": ["-1", -1, -2]},
        {"sequences_scores": [-0.1, -0.8, -1e9]}, {"sequences_scores": [-0.1, -0.8, float("-inf")]},
        {"completion": ["eos", "eos", "unfilled"]}, {"audio_filepath": "PRIVATE_SENTINEL"},
        {"reference": "PRIVATE_SENTINEL"}, {"utterance_id": "PRIVATE_SENTINEL"},
    ]
    rows = [json.dumps({**base, **overrides}).encode() for overrides in invalid]
    first_line = COMPLETE.read_bytes().splitlines()[0]
    rows.extend([first_line + b"\n" + first_line, first_line + b"\n\n",
                 first_line.replace(b"-0.5]", b"1e1000]"),
                 first_line.replace(b'"length_penalty":1.0', b'"length_penalty":1,"length_penalty":2')])
    path = tmp_path / "PRIVATE_SENTINEL.jsonl"
    for raw in rows:
        path.write_bytes(raw)
        result = run(path)
        assert result.returncode == 2 and result.stdout == "" and result.stderr, result
        assert "PRIVATE_SENTINEL" not in result.stderr


def test_canonical_and_historical_model_declarations_are_preserved(tmp_path: Path) -> None:
    row = first()
    path = tmp_path / "models.jsonl"
    for namespace in ("moonshine-ai", "UsefulSensors"):
        for size in ("base", "tiny"):
            model = f"{namespace}/moonshine-{size}"
            path.write_text(json.dumps({**row, "model_id": model}) + "\n", encoding="utf-8")
            result = run(path)
            assert result.returncode == 0, result.stderr
            assert json.loads(result.stdout)["source"]["declared_model_id"] == model
    canonical = {**row, "utterance_id": "different", "model_id": "moonshine-ai/moonshine-base"}
    path.write_text(json.dumps(row) + "\n" + json.dumps(canonical), encoding="utf-8")
    result = run(path)
    assert result.returncode == 2 and result.stdout == "" and "must agree" in result.stderr


def test_mixed_generation_settings_and_nonexact_reference_join_fail(tmp_path: Path) -> None:
    a = first()
    b = {**a, "utterance_id": "other-01", "length_penalty": 2.0}
    packet = tmp_path / "mixed.jsonl"
    packet.write_text(json.dumps(a) + "\n" + json.dumps(b) + "\n", encoding="utf-8")
    result = run(packet)
    assert result.returncode == 2 and result.stdout == "" and "must agree" in result.stderr
    path = tmp_path / "wrong-refs.jsonl"
    marker = '{"utterance_id":"different","reference":"HIDDEN_REFERENCE"}\n'
    path.write_text(marker, encoding="utf-8")
    result = run(references=path)
    assert result.returncode == 2 and result.stdout == ""
    assert "2 missing IDs, 1 extra IDs" in result.stderr and "HIDDEN_REFERENCE" not in result.stderr
