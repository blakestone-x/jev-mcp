"""End-to-end checks for two glossary arms, one saved list and one reference cohort."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from jev_mcp import glossary_compare

ROOT = Path(__file__).resolve().parents[1]
Files = tuple[Path, Path, Path, Path]
CASES: list[tuple[str, str, list[str]]] = [
    ("both", "Artemis moon.", ["Early moon.", "Artemis moon.", "Orion moon."]),
    ("wrong-only", "Quiet sky.", ["Quiet sky.", "Orion sky."]),
    ("matched-harm", "Clear sky.", ["Clear sky.", "Artemis sky."]),
    ("matched-help", "Vega moon.", ["Early moon.", "Vega moon."]),
    ("mismatch-fewer", "Rigel sky.", ["Quiet sky.", "Artemis sky.", "Rigel sky."]),
    ("keep", "Artemis moon.", ["Artemis moon.", "Evening moon."]),
    ("gap", "Amber bell.", ["Silver bell.", "Glass bell."]),
]


def _jsonl(rows: list[dict[str, object]]) -> bytes:
    return "".join(json.dumps(row) + "\n" for row in rows).encode("ascii")


def _terms(path: Path, phrases: list[str]) -> None:
    path.write_text(json.dumps({"schema": "jev-exact-glossary/v1", "phrases": phrases}), encoding="ascii")


def make(root: Path, arm: str) -> Files:
    export, refs, matched, mismatched = (root / name for name in ("export.jsonl", "refs.jsonl", "a.json", "b.json"))
    source: list[dict[str, object]] = []
    for key, _, options in CASES:
        scores = [-i for i in range(len(options))]
        if arm == "nemo":
            source.append({"utterance_id": key, "pred_text": options[0],
                           "beams": [[text, score] for text, score in zip(options, scores, strict=True)]})
        else:
            source.append({
                "schema": "jev-moonshine-export/v1", "utterance_id": key, "transformers_version": "4.57.6",
                "model_id": "moonshine-ai/moonshine-base", "length_penalty": 1, "num_return_sequences": len(options),
                "decoded_sequences": options, "sequences_scores": scores, "completion": ["eos"] * len(options),
            })
    export.write_bytes(_jsonl(source))
    refs.write_bytes(_jsonl([{"utterance_id": key, "reference": text} for key, text, _ in reversed(CASES)]))
    _terms(matched, ["Artemis", "Vega"])
    _terms(mismatched, ["Orion", "Rigel"])
    return export, refs, matched, mismatched


def run(arm: str, files: Files) -> subprocess.CompletedProcess[str]:
    export, refs, matched, mismatched = files
    return subprocess.run([sys.executable, "-S", "-m", "jev_mcp.glossary_compare", f"--{arm}", export,
                           "--references", refs, "--matched-glossary", matched, "--mismatched-glossary", mismatched],
                          cwd=ROOT, capture_output=True, text=True, timeout=10)


@pytest.mark.parametrize("arm", ["nemo", "moonshine"])
def test_real_cli_measures_aggregate_and_per_case_discordance(tmp_path: Path, arm: str) -> None:
    files = make(tmp_path, arm)
    result = run(arm, files)
    assert result.returncode == 0 and result.stderr == ""
    assert run(arm, files).stdout == result.stdout
    report = json.loads(result.stdout)
    assert report["schema"] == "jev-glossary-compare/v1"
    assert report["utterances"] == 7
    assert report["glossaries"]["phrase_count"] == 2 and report["source"]["adapter"] == arm
    digests = [report["source"]["export_sha256"], report["references_sha256"],
               report["glossaries"]["matched_sha256"], report["glossaries"]["mismatched_sha256"]]
    assert digests == [hashlib.sha256(path.read_bytes()).hexdigest() for path in files]
    for metric, edits in ((report["acoustic_top1"], 4), (report["closed_set_oracle"], 1),
                          (report["matched"]["wer"], 3), (report["mismatched"]["wer"], 4)):
        assert metric == {"edits": edits, "reference_words": 14, "wer": edits/14}
    assert report["matched"]["promotions"] == {"total": 4, "improved": 2, "worsened": 1, "tied": 1}
    assert report["mismatched"]["promotions"] == {"total": 3, "improved": 1, "worsened": 1, "tied": 1}
    assert report["between_arms"] == {"matched_fewer": 3, "mismatched_fewer": 2, "tied": 2}
    rows = report["outcomes"]
    assert [row["utterance_id"] for row in rows] == sorted(key for key, _, _ in CASES)
    by_id = {row["utterance_id"]: row for row in rows}
    assert by_id["both"]["matched"]["effect"] == "improved"
    assert by_id["both"]["mismatched"]["effect"] == "tied"
    assert by_id["matched-harm"]["matched"]["effect"] == "worsened"
    assert by_id["wrong-only"]["mismatched"]["effect"] == "worsened"
    assert by_id["gap"]["matched"]["effect"] == by_id["gap"]["mismatched"]["effect"] == "kept"
    assert by_id["gap"]["closed_set_oracle_edits"] == 1
    assert not any(secret in result.stdout for secret in ("Artemis", "Rigel", "Amber bell", "export.jsonl"))

    for role, terms in (("matched", files[2]), ("mismatched", files[3])):
        single = subprocess.run([sys.executable, "-S", "-m", "jev_mcp.glossary_eval",
                                 f"--{arm}", files[0], "--references", files[1], "--glossary", terms],
                                cwd=ROOT, capture_output=True, text=True, check=True, timeout=10)
        single_report = json.loads(single.stdout)
        assert report[role] == {"wer": single_report["glossary"], "promotions": single_report["promotions"]}
        for pair_row, single_row in zip(rows, single_report["outcomes"], strict=True):
            assert pair_row["utterance_id"] == single_row["utterance_id"]
            for key in ("selected_rank", "glossary_edits", "reason"):
                assert pair_row[role][key] == single_row[key]


def test_changed_reference_does_not_change_either_arm_selection(tmp_path: Path) -> None:
    files = make(tmp_path, "nemo")
    before = json.loads(run("nemo", files).stdout)
    files[1].write_bytes(_jsonl([{"utterance_id": key, "reference": "Invented replacement."} for key, _, _ in CASES]))
    after = json.loads(run("nemo", files).stdout)
    assert before["references_sha256"] != after["references_sha256"]
    assert before["acoustic_top1"] != after["acoustic_top1"]
    for a, b in zip(before["outcomes"], after["outcomes"], strict=True):
        for role in ("matched", "mismatched"):
            assert (a[role]["selected_rank"], a[role]["reason"]) == (b[role]["selected_rank"], b[role]["reason"])


def test_moved_gold_same_size_wrong_id_never_scores_an_intersection(tmp_path: Path) -> None:
    files = make(tmp_path, "nemo")
    refs = files[1]
    refs.write_bytes(refs.read_bytes().replace(b'"both"', b'"hidden-other-id"'))
    result = run("nemo", files)
    assert result.returncode == 2 and result.stdout == ""
    assert "1 missing IDs, 1 extra IDs" in result.stderr and "hidden-other-id" not in result.stderr


def test_bad_glossary_pairs_reject_unequal_or_normalized_overlap(tmp_path: Path) -> None:
    files = make(tmp_path, "nemo")
    _, _, matched, mismatched = files
    for left, right, message in (
        (["Ursa"], ["Orion", "Moon"], "same number"),
        (["Café", "Ursa"], [" CAFE\u0301 ", "Moon"], "disjoint"),
        (["Moon", "Ursa"], ["ursa", "moon"], "disjoint"),
    ):
        _terms(matched, left)
        _terms(mismatched, right)
        result = run("nemo", files)
        assert result.returncode == 2 and not result.stdout and message in result.stderr
    mismatched.write_bytes(b'{"schema":"jev-exact-glossary/v1","phrases":["SECRET"],"phrases":["SECRET"]}')
    bad = run("nemo", files)
    assert bad.returncode == 2 and bad.stdout == "" and "Mismatched glossary:" in bad.stderr
    assert "SECRET" not in bad.stderr


def test_saved_candidates_and_references_are_each_loaded_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    files = make(tmp_path, "nemo")
    events: list[Path] = []
    saved_reader = glossary_compare.read_saved
    reference_reader = glossary_compare.read_reviewed_references

    def read_saved(adapter: glossary_compare.Adapter, path: Path):
        events.append(path)
        return saved_reader(adapter, path)

    def read_refs(path: Path):
        events.append(path)
        return reference_reader(path)

    monkeypatch.setattr(glossary_compare, "read_saved", read_saved)
    monkeypatch.setattr(glossary_compare, "read_reviewed_references", read_refs)
    assert glossary_compare.compare("nemo", *files)["utterances"] == 7
    assert events == list(files[:2])
