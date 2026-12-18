"""End-to-end glossary policy and closed-set WER on invented speech candidates."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import cast

import pytest

ROOT = Path(__file__).resolve().parents[1]
Row = tuple[str, str, list[str]]
GLOSSARY = ["Ursa Major", "Orion", "North", "North Star", "क", "café", "art"]
HYPOTHESES: list[Row] = [
    ("correction", "Ursa Major.", ["Ursula Major.", "Ursa Major."]),
    ("harm", "Ursula Major.", ["Ursula Major.", "Ursa Major."]),
    ("tied", "Morning light.", ["Evening light.", "Orion light."]),
    ("already", "Ursa Major.", ["Ursa Major.", "Orion."]),
    ("alternates", "Ursa Major.", ["Ursula Major.", "Ursa Major.", "Orion and North Star."]),
    ("overlap", "North Star.", ["Morning light.", "North Star."]),
    ("boundaries", "Golden sky.", ["Orange sky.", "Ursa Majorish.", "का.", "o'art."]),
    ("repeat", "Orion Orion.", ["Evening light.", "Orion Orion."]),
    ("canonical", "Café.", ["Evening.", "CAFE\u0301."]),
    ("duplicate-candidates", "Ursa Major.", ["Ursula Major.", "Ursa Major.", "Ursa Major."]),
]


def _dump(rows: list[dict[str, object]]) -> bytes:
    return ("".join(json.dumps(row) + "\n" for row in rows)).encode("ascii")


def make(tmp: Path, arm: str, cases: list[Row] = HYPOTHESES) -> tuple[Path, Path, Path]:
    export, refs, glossary = (tmp / name for name in ("export.jsonl", "refs.jsonl", "terms.json"))
    data: list[dict[str, object]] = []
    for index, _, hypotheses in cases:
        if arm == "nemo":
            data.append({
                "utterance_id": index, "pred_text": hypotheses[0],
                "beams": [[text, -score] for score, text in enumerate(hypotheses, 1)],
                "text": "MANIFEST_NOT_GOLD",
            })
        else:
            data.append({
                "schema": "jev-moonshine-export/v1", "utterance_id": index,
                "transformers_version": "4.57.6", "model_id": "moonshine-ai/moonshine-base",
                "length_penalty": 1.0, "num_return_sequences": len(hypotheses), "decoded_sequences": hypotheses,
                "sequences_scores": [-rank for rank in range(len(hypotheses))], "completion": ["eos"] * len(hypotheses),
            })
    export.write_bytes(_dump(data))
    refs.write_bytes(_dump([{"utterance_id": index, "reference": ref} for index, ref, _ in reversed(cases)]))
    glossary.write_text(json.dumps({"schema": "jev-exact-glossary/v1", "phrases": GLOSSARY}), encoding="ascii")
    return export, refs, glossary


def run(arm: str, files: tuple[Path, Path, Path]) -> subprocess.CompletedProcess[str]:
    export, refs, glossary = files
    return subprocess.run([sys.executable, "-S", "-m", "jev_mcp.glossary_eval", f"--{arm}", export,
                           "--references", refs, "--glossary", glossary],
                          cwd=ROOT, capture_output=True, text=True, timeout=10)


@pytest.mark.parametrize("arm", ["nemo", "moonshine"])
def test_three_offline_arms_preserve_ranks_and_show_correction_and_harm(tmp_path: Path, arm: str) -> None:
    files = make(tmp_path, arm)
    result = run(arm, files)
    assert result.returncode == 0 and not result.stderr
    assert run(arm, files).stdout == result.stdout
    report = json.loads(result.stdout)
    assert report["schema"] == "jev-glossary-eval/v1" and report["source"]["adapter"] == arm
    for digest, path in zip((report["source"]["export_sha256"], report["references_sha256"],
                             report["glossary_sha256"]), files, strict=True):
        assert digest == hashlib.sha256(path.read_bytes()).hexdigest()
    assert report["utterances"] == 10 and report["promotions"] == {"total": 5, "improved": 2, "worsened": 1, "tied": 2}
    by_id = {item["utterance_id"]: item for item in report["outcomes"]}
    assert (by_id["correction"]["acoustic_top1_edits"], by_id["correction"]["glossary_edits"]) == (1, 0)
    assert (by_id["harm"]["acoustic_top1_edits"], by_id["harm"]["glossary_edits"]) == (0, 1)
    assert by_id["tied"]["closed_set_oracle_edits"] == 1
    assert by_id["boundaries"]["closed_set_oracle_edits"] > 0
    for ident, rank, reason in (
        ("correction", 2, "promoted_single_phrase"), ("harm", 2, "promoted_single_phrase"),
        ("tied", 2, "promoted_single_phrase"), ("already", 1, "rank1_has_phrase"),
        ("alternates", 1, "multiple_matching_alternates"), ("overlap", 1, "multiple_phrases_in_alternate"),
        ("boundaries", 1, "no_glossary_match"), ("repeat", 2, "promoted_single_phrase"),
        ("canonical", 2, "promoted_single_phrase"), ("duplicate-candidates", 1, "multiple_matching_alternates"),
    ):
        assert (by_id[ident]["selected_rank"], by_id[ident]["reason"]) == (rank, reason)
    # Exact words and edit counts are not averaged per case.
    for arm_name, row_field in (("acoustic_top1", "acoustic_top1_edits"),
                                ("closed_set_oracle", "closed_set_oracle_edits"), ("glossary", "glossary_edits")):
        edits = sum(row[row_field] for row in report["outcomes"])
        words = sum(row["reference_words"] for row in report["outcomes"])
        assert report[arm_name] == {"edits": edits, "reference_words": words, "wer": edits/words}
    assert not any(marker in result.stdout for marker in ("Ursa Major", "Morning light", "MANIFEST_NOT_GOLD", ".jsonl"))


def test_multiword_phrases_do_not_cross_punctuation_or_sentence_boundaries(tmp_path: Path) -> None:
    cases = [
        (key, "Ursa Major.", ["Ursula Major.", text])
        for key, text in (("space", "Ursa  Major."), ("comma", "Ursa, Major."),
                          ("hyphen", "Ursa-Major."), ("sentence", "Ursa. Major."), ("joined", "UrsaMajor."))
    ]
    result = run("nemo", make(tmp_path, "nemo", cases))
    assert result.returncode == 0, result.stderr
    selected = {row["utterance_id"]: (row["selected_rank"], row["reason"])
                for row in json.loads(result.stdout)["outcomes"]}
    assert selected == {key: (2, "promoted_single_phrase") if key == "space" else (1, "no_glossary_match")
                        for key, _, _ in cases}


def test_ref_change_cannot_change_choice(tmp_path: Path) -> None:
    cases = [("one", "Ursa Major.", ["Ursula Major.", "Ursa Major."])]
    files = make(tmp_path, "nemo", cases)
    before = json.loads(run("nemo", files).stdout)
    files[1].write_bytes(_dump([{"utterance_id": "one", "reference": "Ursula Major."}]))
    after = json.loads(run("nemo", files).stdout)
    assert before["outcomes"][0]["selected_rank"] == after["outcomes"][0]["selected_rank"] == 2
    assert before["promotions"]["improved"] == after["promotions"]["worsened"] == 1
    assert before["source"] == after["source"] and before["references_sha256"] != after["references_sha256"]


def test_malformed_glossary_and_cohort_drift_emit_no_results_or_input_data(tmp_path: Path) -> None:
    files = make(tmp_path, "nemo")
    export, refs, terms = files
    prior = terms.read_bytes()
    for raw in (b"{}", b'{"schema":"jev-exact-glossary/v1","phrases":[],"phrases":["SECRET"]}',
                b"x" * 16385, _dump([{"schema": "jev-exact-glossary/v1", "phrases": ["café", "CAFE\u0301"]}]),
                _dump([{"schema": "jev-exact-glossary/v1", "phrases": ["SECRET!"]}])):
        terms.write_bytes(raw)
        result = run("nemo", files)
        assert result.returncode == 2 and not result.stdout and "Glossary:" in result.stderr
        assert "SECRET" not in result.stderr
    terms.write_bytes(prior)
    original_refs = refs.read_bytes()
    refs.write_bytes(original_refs.replace(b'"already"', b'"hidden-wrong-id"'))
    mismatch = run("nemo", files)
    assert mismatch.returncode == 2 and mismatch.stdout == ""
    assert "1 missing IDs, 1 extra IDs" in mismatch.stderr and "hidden-wrong-id" not in mismatch.stderr
    refs.write_bytes(original_refs)
    original_export = export.read_bytes()
    export.write_bytes(original_export.replace(b'"beams":', b'"wrong":', 1))
    malformed = run("nemo", files)
    assert malformed.returncode == 2 and not malformed.stdout and "missing beams" in malformed.stderr
    export.write_bytes(b'{"deep":' + b'[' * 1100 + b'0' + b']' * 1100 + b'}')
    deep = run("nemo", files)
    assert deep.returncode == 2 and not deep.stdout and "Candidate export:" in deep.stderr
    assert "Traceback" not in deep.stderr


def test_incomplete_moonshine_never_produces_partial_result(tmp_path: Path) -> None:
    files = make(tmp_path, "moonshine")
    export = files[0]
    row = cast(dict[str, object], json.loads(export.read_bytes().splitlines()[0]))
    row["completion"] = ["unknown", "eos"]
    export.write_bytes(_dump([row]) + b"\n".join(export.read_bytes().splitlines()[1:]))
    result = run("moonshine", files)
    assert result.returncode == 2 and result.stdout == "" and "no complete-beam v1 baseline" in result.stderr
