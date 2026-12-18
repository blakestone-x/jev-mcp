"""Exercise the real offline Choice/glossary comparison with fictional cases."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import cast

import pytest

ROOT = Path(__file__).resolve().parents[1]
Files = tuple[Path, Path, Path, Path]
CASES = [
    ("help", "Ursa Major.", ["Ursula Major.", "Ursa Major."], "h2"),
    ("choice-only", "Evening bell.", ["Early bell.", "Evening bell."], "h2"),
    ("harm", "Quiet sky.", ["Quiet sky.", "Noisy sky."], "h2"),
    ("keep", "Orion sky.", ["Orion sky.", "Dim sky."], "h1"),
    ("guard", "Ursa Major.", ["Ursula Major.", "Ursa Major."], "h2"),
    ("abstain", "First words.", ["First words.", "Second words."], "abstain"),
    ("absent", "Amber lamps.", ["Silver lamps.", "Bronze lamps."], "invalid"),
    ("weak", "Small light.", ["Small light.", "Bright light."], "h2"),
]


def _dump(rows: list[dict[str, object]]) -> bytes:
    return "".join(json.dumps(row) + "\n" for row in rows).encode("ascii")


def _read(path: Path) -> list[dict[str, object]]:
    return [cast(dict[str, object], json.loads(line)) for line in path.read_bytes().splitlines()]


def _choice(label: str, weak: bool = False) -> dict[str, object]:
    if label == "invalid":
        return {"ok": False, "error": "SECRET_UNSHARED_GATEWAY"}
    if label == "abstain":
        return {"ok": True, "answers": {"context_fit": {"type": "choice", "choice": label}}}
    probs = {"h1": 0.06, "h2": 0.06, "abstain": 0.04}
    probs[label] = 0.9
    return {"ok": True, "answers": {"context_fit": {
        "type": "choice", "choice": label, "confidence": 0.7 if weak else 0.9, "probabilities": probs,
    }}}


def make(tmp: Path, arm: str) -> Files:
    paths = ("export.jsonl", "refs.jsonl", "terms.json", "choice.jsonl")
    export, refs, glossary, replays = (tmp / name for name in paths)
    saved: list[dict[str, object]] = []
    recorded: list[dict[str, object]] = []
    for ident, _, hypotheses, label in CASES:
        if arm == "nemo":
            saved.append({"utterance_id": ident, "pred_text": hypotheses[0],
                          "beams": [[hypotheses[0], -10], [hypotheses[1], -5]]})
        else:
            saved.append({
                "schema": "jev-moonshine-export/v1", "utterance_id": ident, "transformers_version": "4.57.6",
                "model_id": "moonshine-ai/moonshine-base", "length_penalty": 1.0, "num_return_sequences": 2,
                "decoded_sequences": hypotheses, "sequences_scores": [-1, -2], "completion": ["eos", "eos"],
            })
        recorded.append({
            "utterance_id": ident, "choice_response": _choice(label, ident == "weak"),
            "observation": {"schema": "jev-nbest/v1", "context": "SECRET_UNSHARED_CONTEXT", "candidates": [
                {"id": "h1", "text": hypotheses[0], "acoustic_score": 9000},
                {"id": "h2", "text": hypotheses[1], "acoustic_score": 8000 if ident == "guard" else 8700},
            ]},
        })
    export.write_bytes(_dump(saved))
    refs.write_bytes(_dump([{"utterance_id": key, "reference": ref} for key, ref, _, _ in reversed(CASES)]))
    glossary.write_text(json.dumps({"schema": "jev-exact-glossary/v1", "phrases": ["Ursa Major", "Orion"]}),
                        encoding="ascii")
    replays.write_bytes(_dump(list(reversed(recorded))))
    return export, refs, glossary, replays


def run(arm: str, files: Files) -> subprocess.CompletedProcess[str]:
    export, refs, glossary, replays = files
    return subprocess.run([sys.executable, "-S", "-m", "jev_mcp.choice_compare", f"--{arm}", export,
                           "--references", refs, "--glossary", glossary, "--choice-replays", replays],
                          cwd=ROOT, capture_output=True, text=True, timeout=10)


@pytest.mark.parametrize("arm", ["nemo", "moonshine"])
def test_actual_cli_keeps_guarded_cases_out_of_all_three_paired_denominators(tmp_path: Path, arm: str) -> None:
    files = make(tmp_path, arm)
    report = run(arm, files)
    assert report.returncode == 0 and report.stderr == ""
    assert run(arm, files).stdout == report.stdout
    data = json.loads(report.stdout)
    assert data["schema"] == "jev-choice-compare/v1" and data["source"]["adapter"] == arm
    digests = [data["source"]["export_sha256"], data["references_sha256"],
               data["glossary_sha256"], data["choice_replay_sha256"]]
    assert digests == [hashlib.sha256(path.read_bytes()).hexdigest() for path in files]
    assert data["utterances"] == 8
    assert data["acoustic_top1"] == {"edits": 4, "reference_words": 16, "wer": 0.25}
    assert data["closed_set_oracle"]["edits"] == 1 and data["glossary"]["wer"]["edits"] == 2
    assert data["choice"] == {
        "selected_utterances": 4, "abstained_utterances": 4,
        "selected_only": {"edits": 1, "reference_words": 8, "wer": 0.125},
        "acoustic_on_selected": {"edits": 2, "reference_words": 8, "wer": 0.25},
        "glossary_on_selected": {"edits": 1, "reference_words": 8, "wer": 0.125},
        "reason_counts": {"acoustic_guard": 1, "context_abstains": 1, "context_agrees": 1,
                          "context_override": 3, "context_weak": 1, "invalid_choice": 1},
    }
    assert data["paired_on_selected"] == {"choice_fewer": 1, "glossary_fewer": 1, "tied": 2}
    rows = {row["utterance_id"]: row for row in data["outcomes"]}
    assert rows["guard"]["choice"] == {"selected_rank": None, "reason": "acoustic_guard", "choice_edits": None}
    assert rows["guard"]["glossary"]["selected_rank"] == 2
    assert rows["harm"]["choice"]["choice_edits"] > rows["harm"]["acoustic_top1_edits"]
    assert rows["absent"]["closed_set_oracle_edits"] == 1
    assert not any(text in report.stdout for text in ("SECRET", "Ursa", "Evening", "refs.jsonl"))


def test_all_abstentions_have_null_wer_and_not_a_fallback(tmp_path: Path) -> None:
    files = make(tmp_path, "nemo")
    rows = _read(files[-1])
    for row in rows:
        row["choice_response"] = _choice("abstain")
    files[-1].write_bytes(_dump(rows))
    result = run("nemo", files)
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["choice"]["selected_utterances"] == 0 and data["choice"]["abstained_utterances"] == 8
    for key in ("selected_only", "acoustic_on_selected", "glossary_on_selected"):
        assert data["choice"][key] == {"edits": 0, "reference_words": 0, "wer": None}
    assert data["paired_on_selected"] == {"choice_fewer": 0, "glossary_fewer": 0, "tied": 0}


def test_wrong_cohort_order_or_text_never_scores_a_partial_report(tmp_path: Path) -> None:
    files = make(tmp_path, "nemo")
    replays = files[-1]
    original = replays.read_bytes()
    replays.write_bytes(original.replace(b'"help"', b'"secret-other-id"'))
    mismatch = run("nemo", files)
    assert mismatch.returncode == 2 and not mismatch.stdout and "1 missing, 1 extra" in mismatch.stderr
    assert "secret-other-id" not in mismatch.stderr
    for mutation, message in (
        ("order", "saved IDs, text and rank order"),
        ("text", "saved IDs, text and rank order"),
        ("scores", "scores must preserve saved rank order"),
    ):
        replays.write_bytes(original)
        rows = _read(replays)
        obs = cast(dict[str, object], rows[0]["observation"])
        candidates = cast(list[dict[str, object]], obs["candidates"])
        if mutation == "order":
            candidates.reverse()
        elif mutation == "text":
            candidates[0]["text"] = "SECRET_SUBSTITUTED_TEXT"
        else:
            candidates[0]["acoustic_score"] = 100
        replays.write_bytes(_dump(rows))
        rejected = run("nemo", files)
        assert rejected.returncode == 2 and not rejected.stdout and message in rejected.stderr
        assert "SECRET" not in rejected.stderr


def test_bogus_success_is_rejected_rather_than_disguised_as_abstention(tmp_path: Path) -> None:
    files = make(tmp_path, "nemo")
    replays = files[-1]
    originals = replays.read_bytes()
    bad: list[tuple[dict[str, object], str]] = [
        (_choice("h9"), "successful Choice is inconsistent"),
        ({"ok": True, "answers": {}}, "successful Choice is inconsistent"),
        ({"ok": False, "answers": {}}, "failed Choice cannot also carry answers"),
        ({"ok": 1}, "Boolean ok field"),
        ({"ok": True, "answers": {"context_fit": {
            "type": "choice", "choice": "abstain", "probabilities": {"h9": 0.1},
        }}}, "abstention contains invalid or foreign probabilities"),
    ]
    for response, message in bad:
        replays.write_bytes(originals)
        rows = _read(replays)
        rows[0]["choice_response"] = response
        replays.write_bytes(_dump(rows))
        rejected = run("nemo", files)
        assert rejected.returncode == 2 and not rejected.stdout and message in rejected.stderr
        assert "h9" not in rejected.stderr


def test_reference_drift_and_unsupported_candidate_depth_fail_closed(tmp_path: Path) -> None:
    files = make(tmp_path, "nemo")
    export, refs, _, _ = files
    previous = refs.read_bytes()
    refs.write_bytes(previous.replace(b'"help"', b'"secret-reference-id"'))
    result = run("nemo", files)
    assert result.returncode == 2 and not result.stdout and "1 missing IDs, 1 extra IDs" in result.stderr
    assert "secret-reference-id" not in result.stderr
    refs.write_bytes(previous)
    rows = _read(export)
    for depth in (1, 9):
        rows[0]["beams"] = [["Ursula Major.", -i] for i in range(depth)]
        export.write_bytes(_dump(rows))
        result = run("nemo", files)
        assert result.returncode == 2 and not result.stdout and "no truncation" in result.stderr
