"""One fictional beam batch, without a model, tokenizer or tensor library."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from jev_mcp.moonshine_export import export_utterance


def export(**changes: object) -> dict[str, object]:
    args: dict[str, Any] = {
        "utterance_id": "clip-01", "model_id": "moonshine-ai/moonshine-base", "transformers_version": "4.57.6",
        "length_penalty": 1.0, "num_beams": 2, "max_new_tokens": 3,
        "sequences": [[1, 7, 2, 2], [1, 8, 9, 2]], "sequences_scores": [-0.1, -0.1],
        "beam_indices": [[0, 0, -1], [0, 1, 1]], "decode": str,
    }
    args.update(changes)
    return export_utterance(**args)


def test_decode_only_active_text_and_keep_tied_duplicate_slots() -> None:
    seen: list[list[int]] = []

    def decode(ids: list[int]) -> str:
        seen.append(ids)
        return "Same."

    row = export(decode=decode)
    assert seen == [[7], [8, 9]]
    assert row == {
        "schema": "jev-moonshine-export/v1", "utterance_id": "clip-01",
        "model_id": "moonshine-ai/moonshine-base", "transformers_version": "4.57.6",
        "length_penalty": 1.0, "num_return_sequences": 2, "sequences_scores": [-0.1, -0.1],
        "decoded_sequences": ["Same.", "Same."], "completion": ["eos", "unknown"],
    }
    assert export(max_new_tokens=4)["completion"] == ["eos", "eos"]


def test_padding_is_not_eos_and_last_text_at_cap_is_not_dropped() -> None:
    tokens = [[1, 7, 2, 2], [1, 8, 9, 10]]
    # The first 2 is now padding too; neither slot has an active EOS.
    row = export(sequences=tokens, beam_indices=[[0, -1, -1], [0, 1, 1]])
    assert row["decoded_sequences"] == ["[7]", "[8, 9, 10]"]
    assert row["completion"] == ["unknown", "length_limit"]
    assert export(sequences=tokens, max_new_tokens=4)["completion"] == ["eos", "unknown"]


@pytest.mark.parametrize(("field", "bad"), [
    ("transformers_version", "4.57.5"), ("model_id", "unknown"), ("length_penalty", True),
    ("max_new_tokens", 2), ("sequences_scores", [-0.1, float("nan")]),
    ("sequences_scores", [-0.1]), ("sequences_scores", [-0.2, -0.1]), ("sequences_scores", [-0.1, -1e9]),
    ("sequences", [[1, 7, 2, 2]]), ("sequences", [[1, 7, 2, 2], [8, 9, 2]]),
    ("sequences", [[1, 7, 2, 3], [1, 8, 9, 2]]), ("sequences", [[1, 7, 2, 2], [1, 8, 2, 9]]),
    ("sequences", [[1, 7, 2, 2], [1, 1, 9, 2]]), ("sequences", [[True, 7, 2, 2], [1, 8, 9, 2]]),
    ("beam_indices", [[0, 0, -1], [1, 1, 1]]), ("beam_indices", [[0, 0, -1], [0, 1, -1]]),
    ("beam_indices", [[0, 0], [0, 1, 1]]), ("beam_indices", [[0, 0, -1], [0, -1, 1]]),
    ("beam_indices", [[0, 0, -1], [0, 2, 1]]), ("beam_indices", [[0, 0, -1], [0, True, 1]]),
])
def test_invalid_batch_is_rejected_before_decode(field: str, bad: object) -> None:
    def forbidden(_: list[int]) -> str:
        pytest.fail("invalid batch reached decoder")

    with pytest.raises(ValueError):
        export(decode=forbidden, **{field: bad})


def test_invalid_decoder_output_is_not_exported() -> None:
    def broken(_: list[int]) -> str:
        raise RuntimeError("PRIVATE text")

    def multiline(_: list[int]) -> str:
        return "not\nprintable"

    with pytest.raises(ValueError) as error:
        export(decode=broken)
    assert "PRIVATE" not in str(error.value)
    with pytest.raises(ValueError):
        export(decode=multiline)


def test_demo_round_trips_complete_beams_and_blocks_truncation() -> None:
    demo = Path(__file__).resolve().parents[1] / "examples" / "paired" / "moonshine_export_demo.py"
    result = subprocess.run([sys.executable, "-B", "-S", demo], capture_output=True, timeout=30)
    assert result.returncode == 0 and not result.stderr
    assert json.loads(result.stdout) == {
        "utterances": 3, "reference_words": 6, "top1_edits": 2, "oracle_edits": 1,
        "prepared_cases": 3, "blocked_exports": 1,
    }


@pytest.mark.parametrize("size", [1, 9])
def test_unsupported_beam_count_even_when_arrays_match(size: int) -> None:
    with pytest.raises(ValueError):
        export(num_beams=size, sequences=[[1, 8, 2]] * size, sequences_scores=[-0.1] * size,
               beam_indices=[[0, 0]] * size)


def test_empty_lineage_is_not_an_immediate_eos() -> None:
    tokens = [[1, 2, 2, 2], [1, 8, 9, 2]]
    assert export(sequences=tokens, beam_indices=[[0, -1, -1], [0, 1, 1]])["completion"] == ["eos", "unknown"]
    with pytest.raises(ValueError):
        export(sequences=tokens, beam_indices=[[-1, -1, -1], [0, 1, 1]])
