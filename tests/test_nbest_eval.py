"""Exercise the offline corpus scorer through its shipped CLI."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import cast

from jev_mcp.nbest_eval import distance, words

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "nbest-eval.json"


def run(path: Path = EXAMPLE) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-m", "jev_mcp.nbest_eval", str(path)],
                          cwd=ROOT, capture_output=True, text=True, timeout=10)


def test_demo_compares_rescues_with_harm_and_records_coverage() -> None:
    result = run()
    assert result.returncode == 0 and result.stderr == ""
    assert run().stdout == result.stdout
    report = json.loads(result.stdout)
    assert (report["utterances"], report["selected_utterances"], report["abstained_utterances"]) == (5, 2, 3)
    assert (report["improved_utterances"], report["worsened_utterances"], report["unchanged_utterances"]) == (1, 1, 0)
    assert report["acoustic_top1"] == {"edits": 5, "reference_words": 20, "wer": 0.25}
    assert report["closed_set_oracle"] == {"edits": 3, "reference_words": 20, "wer": 0.15}
    assert report["selected_only"] == report["acoustic_on_selected"] == {
        "edits": 1, "reference_words": 8, "wer": 0.125,
    }
    assert report["simulated_acoustic_fallback"] == report["acoustic_top1"]
    assert "Point to" not in result.stdout and "Planetarium" not in result.stdout


def test_all_abstentions_are_not_zero_error_and_corpus_is_word_weighted(tmp_path: Path) -> None:
    corpus = tmp_path / "different-lengths.json"
    cases = cast(list[dict[str, object]], json.loads(EXAMPLE.read_text(encoding="utf-8"))["cases"])
    corpus.write_text(json.dumps({"schema": "jev-nbest-eval/v1", "cases": [
        {**cases[0], "reference": "Now", "choice_response": {"ok": False}},
        {**cases[1], "reference": "Please point to Ursula Major."},
    ]}))
    result = run(corpus)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["selected_utterances"] == 0 and report["abstained_utterances"] == 2
    assert report["reason_counts"] == {"acoustic_guard": 1, "invalid_choice": 1}
    assert report["acoustic_top1"] == {"edits": 5, "reference_words": 6, "wer": 5 / 6}
    assert report["selected_only"] == report["acoustic_on_selected"] == {"edits": 0, "reference_words": 0, "wer": None}
    assert report["simulated_acoustic_fallback"] == report["acoustic_top1"]
    assert report["outcomes"][0]["selected_edits"] is None


def test_insertions_deletions_substitutions_and_explicit_tokenization() -> None:
    assert distance(words(" A  bear."), words("a bear.")) == 0
    assert distance(words("a bear."), words("A bear")) == 1
    assert distance(words("one two three"), words("two four three five")) == 3
    assert distance(words("one"), words("a b c d")) == 4


def test_invalid_corpus_leaves_no_partial_metrics_and_does_not_echo_reference(tmp_path: Path) -> None:
    corpus = tmp_path / "invalid.json"
    original = cast(dict[str, object], json.loads(EXAMPLE.read_text(encoding="utf-8")))
    cases = cast(list[dict[str, object]], original["cases"])
    variants = [b'{"schema":"jev-nbest-eval/v1","cases":[],"cases":[]}', b"x" * 262145]
    for rows in ([], [cases[0], cases[0]], [{**cases[0], "reference": " "}],
                 [{**cases[0], "reference": "PRIVATE_TEST_SENTINEL" * 26}],
                 [{**cases[0], "reference": 42}], [{**cases[0], "observation": {"private": "PRIVATE_TEST_SENTINEL"}}]):
        variants.append(json.dumps({**original, "cases": rows}).encode())
    for raw in variants:
        corpus.write_bytes(raw)
        result = run(corpus)
        assert result.returncode == 2 and result.stdout == "" and "jev-nbest-eval:" in result.stderr
        assert "PRIVATE_TEST_SENTINEL" not in result.stderr
