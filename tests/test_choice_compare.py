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


def _choice(label: str, weak: bool = False, *, third: bool = False) -> dict[str, object]:
    if label == "invalid":
        return {"ok": False, "error": "SECRET_UNSHARED_GATEWAY"}
    if label == "abstain":
        return {"ok": True, "answers": {"context_fit": {"type": "choice", "choice": label}}}
    probs = {"h1": 0.06, "h2": 0.06, "abstain": 0.04}
    if third:
        probs = {"h1": 0.03, "h2": 0.03, "h3": 0.03, "abstain": 0.04}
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


def run(arm: str, files: Files, *extra: str | Path) -> subprocess.CompletedProcess[str]:
    export, refs, glossary, replays = files
    return subprocess.run([sys.executable, "-S", "-m", "jev_mcp.choice_compare", f"--{arm}", export,
                           "--references", refs, "--glossary", glossary, "--choice-replays", replays, *extra],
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


def test_public_watch_audits_only_overrides_and_keeps_the_regular_report() -> None:
    base = ROOT / "examples" / "glossary"
    files = tuple(base / name for name in (
        "counterfactual-nemo.jsonl", "counterfactual-references.jsonl", "counterfactual-matched.json",
        "recorded-choice-replays.jsonl",
    ))
    watch = base / "choice-watched.json"
    result = run("nemo", cast(Files, files), "--watch-overrides", watch)
    assert result.returncode == 0 and not result.stderr
    data = json.loads(result.stdout)
    assert data["schema"] == "jev-choice-override-watch/v1"
    html = (base / "counterfactual.html").read_text(encoding="utf-8")
    embedded = html.split('<script id="override-sample" type="application/json">\n', 1)[1].split("</script>", 1)[0]
    assert json.loads(embedded) == data
    assert data["comparison"] == json.loads(run("nemo", cast(Files, files)).stdout)
    assert data["watched_phrases_sha256"] == hashlib.sha256(watch.read_bytes()).hexdigest()
    assert data["overrides_audited"] == 3 and data["watched_phrase_count"] == 3
    assert data["totals"] == {
        "reference_present_cells": 2, "reference_absent_cells": 7,
        "reference_matches_removed": 0, "reference_matches_added": 2,
        "spurious_matches_added": 1, "spurious_matches_removed": 0,
    }
    assert [row["utterance_id"] for row in data["outcomes"]] == ["case-01", "case-03", "case-04"]
    assert data["outcomes"][2]["spurious_matches_added"] == 1
    assert not any(text in result.stdout for text in ("attic floor", "amber valve", "juniper vent"))


@pytest.mark.parametrize("arm", ["nemo", "moonshine"])
def test_watched_override_detects_phrase_swap_even_if_both_have_one_edit(tmp_path: Path, arm: str) -> None:
    files = make(tmp_path, arm)
    refs = _read(files[1])
    for row in refs:
        if row["utterance_id"] == "harm":
            row["reference"] = "Cloudy sky."
    files[1].write_bytes(_dump(refs))
    watched = tmp_path / "PRIVATE-watch.json"
    watched.write_text('{"schema":"jev-exact-glossary/v1","phrases":["Quiet sky","Noisy sky"]}', encoding="utf-8")
    result = run(arm, files, "--watch-overrides", watched)
    assert result.returncode == 0 and not result.stderr
    data = json.loads(result.stdout)
    case = next(row for row in data["comparison"]["outcomes"] if row["utterance_id"] == "harm")
    assert case["acoustic_top1_edits"] == case["choice"]["choice_edits"] == 1
    row = next(row for row in data["outcomes"] if row["utterance_id"] == "harm")
    assert row["spurious_matches_added"] == row["spurious_matches_removed"] == 1
    watched.write_text('{"schema":"jev-exact-glossary/v1","phrases":["Private","PRIVATE"]}', encoding="utf-8")
    refusal = run(arm, files, "--watch-overrides", watched)
    assert refusal.returncode == 2 and refusal.stdout == "" and "duplicate after normalization" in refusal.stderr
    assert "PRIVATE" not in refusal.stderr


def test_no_actual_overrides_is_zero_cells_not_a_rate(tmp_path: Path) -> None:
    files = make(tmp_path, "nemo")
    replays = _read(files[3])
    for row in replays:
        row["choice_response"] = _choice("abstain")
    files[3].write_bytes(_dump(replays))
    result = run("nemo", files, "--watch-overrides", files[2])
    assert result.returncode == 0 and not result.stderr
    data = json.loads(result.stdout)
    assert data["comparison"]["choice"]["abstained_utterances"] == len(CASES)
    assert data["overrides_audited"] == 0 and data["outcomes"] == []
    assert set(data["totals"].values()) == {0}


@pytest.mark.parametrize("arm", ["nemo", "moonshine"])
def test_replay_basis_separates_guard_inputs_and_recorded_replies(tmp_path: Path, arm: str) -> None:
    files = make(tmp_path, arm)
    archive = files[-1]
    original = archive.read_bytes()
    rows = _read(archive)

    def basis() -> dict[str, object]:
        result = run(arm, files, "--replay-basis")
        assert result.returncode == 0 and not result.stderr and "SECRET_UNSHARED" not in result.stdout
        return cast(dict[str, object], json.loads(result.stdout))

    before = basis()
    assert before["schema"] == "jev-choice-replay-basis/v1"
    assert before["comparison"] == json.loads(run(arm, files).stdout)
    baseline = cast(dict[str, str], before["fingerprints"])

    archive.write_bytes(_dump(list(reversed(rows))))
    permuted = basis()
    assert permuted["fingerprints"] == baseline
    assert permuted["comparison"] != before["comparison"]

    row = next(r for r in rows if r["utterance_id"] == "help")
    observation = cast(dict[str, object], row["observation"])
    alternate = cast(list[dict[str, object]], observation["candidates"])[1]
    alternate["acoustic_score"] = 8000
    archive.write_bytes(_dump(rows))
    changed = basis()
    scores = cast(dict[str, str], changed["fingerprints"])
    assert scores["observation_cohort_sha256"] != baseline["observation_cohort_sha256"]
    assert scores["choice_responses_sha256"] == baseline["choice_responses_sha256"]
    report = cast(dict[str, object], changed["comparison"])
    changed_case = next(r for r in cast(list[dict[str, object]], report["outcomes"]) if r["utterance_id"] == "help")
    assert changed_case["choice"] == {"selected_rank": None, "choice_edits": None, "reason": "acoustic_guard"}

    alternate["acoustic_score"] = 8700
    row["choice_response"] = _choice("abstain")
    archive.write_bytes(_dump(rows))
    replies = cast(dict[str, str], basis()["fingerprints"])
    assert replies["observation_cohort_sha256"] == baseline["observation_cohort_sha256"]
    assert replies["choice_responses_sha256"] != baseline["choice_responses_sha256"]

    archive.write_bytes(original)
    assert basis() == before


def test_replay_basis_refuses_nonfinite_extras_without_exposing_text(tmp_path: Path) -> None:
    files = make(tmp_path, "nemo")
    archive = files[-1]
    archive.write_bytes(archive.read_bytes().replace(b'"ok": true', b'"ok": true,"SECRET_VALUE": 1e999', 1))
    assert run("nemo", files).returncode == 0  # Existing successful output stays compatible.
    result = run("nemo", files, "--replay-basis")
    assert result.returncode == 2 and not result.stdout
    assert "non-finite" in result.stderr and "SECRET" not in result.stderr


def run_ab(arm: str, files: Files, second: Path, *args: str) -> subprocess.CompletedProcess[str]:
    export, refs, glossary, original = files
    return subprocess.run([sys.executable, "-B", "-S", "-m", "jev_mcp.choice_ab", f"--{arm}", export,
                           "--references", refs, "--glossary", glossary, "--a-replays", original,
                           "--b-replays", second, *args],
                          cwd=ROOT, capture_output=True, text=True, timeout=10)


@pytest.mark.parametrize("arm", ["nemo", "moonshine"])
def test_reply_ab_separates_selection_and_fixed_fallback_population(tmp_path: Path, arm: str) -> None:
    files = make(tmp_path, arm)
    second = tmp_path / "PRIVATE-second.jsonl"
    rows = _read(files[-1])
    changes = {"help": "abstain", "harm": "h1", "keep": "abstain", "abstain": "h2"}
    for row in rows:
        key = cast(str, row["utterance_id"])
        if key in changes:
            row["choice_response"] = _choice(changes[key])
    second.write_bytes(_dump(list(reversed(rows))))
    result = run_ab(arm, files, second)
    assert result.returncode == 0 and not result.stderr
    forbidden = ("PRIVATE", "SECRET", "choice-only", "utterance_id", "Quiet sky")
    assert all(secret not in result.stdout for secret in forbidden)
    data = json.loads(result.stdout)
    assert data["schema"] == "jev-choice-ab/v1"
    assert data["coverage"] == {"both": 2, "a_only": 2, "b_only": 1, "neither": 3}
    assert data["common_selected"] == {
        "a": {"edits": 1, "reference_words": 4, "wer": 0.25},
        "b": {"edits": 0, "reference_words": 4, "wer": 0.0},
        "paired": {"a_fewer": 0, "b_fewer": 1, "tied": 1},
    }
    assert data["whole_cohort_top1_fallback"] == {
        "a": {"edits": 3, "reference_words": 16, "wer": 3 / 16},
        "b": {"edits": 4, "reference_words": 16, "wer": 4 / 16},
        "paired": {"a_fewer": 2, "b_fewer": 1, "tied": 5},
    }

    for side, expected in (
        ("a", {"help": "override_acoustic", "harm": "override_acoustic", "keep": "keep_acoustic",
               "abstain": "hold"}),
        ("b", {"help": "hold", "harm": "keep_acoustic", "keep": "hold", "abstain": "override_acoustic"}),
    ):
        labels = run_ab(arm, files, second, "--decision-delta-arm", side)
        assert labels.returncode == 0 and not labels.stderr
        parsed = [json.loads(line) for line in labels.stdout.splitlines()]
        assert len(parsed) == 8 and all(set(row) == {"id", "label"} for row in parsed)
        ids = [row["id"] for row in parsed]
        assert ids == sorted(set(ids))
        assert {row["id"]: row["label"] for row in parsed if row["id"] in expected} == expected
        assert all(secret not in labels.stdout for secret in forbidden if secret != "choice-only")

    # Same reply sets as above, but caller acoustic scores are no longer frozen.
    observation = cast(dict[str, object], rows[0]["observation"])
    cast(list[dict[str, object]], observation["candidates"])[1]["acoustic_score"] = 8500
    second.write_bytes(_dump(rows))
    denied = run_ab(arm, files, second)
    assert denied.returncode == 2 and not denied.stdout and "identical observations" in denied.stderr
    assert "SECRET" not in denied.stderr and "PRIVATE" not in denied.stderr
    for side in ("a", "b"):
        denied_export = run_ab(arm, files, second, "--decision-delta-arm", side)
        assert denied_export.returncode == 2 and not denied_export.stdout
        assert "identical observations" in denied_export.stderr


def test_reply_ab_empty_intersection_is_not_zero_wer(tmp_path: Path) -> None:
    files = make(tmp_path, "nemo")
    rows = _read(files[-1])
    for row in rows:
        row["choice_response"] = _choice("abstain")
    second = tmp_path / "abstain.jsonl"
    second.write_bytes(_dump(rows))
    result = run_ab("nemo", files, second)
    assert result.returncode == 0 and not result.stderr
    data = json.loads(result.stdout)
    assert data["coverage"] == {"both": 0, "a_only": 4, "b_only": 0, "neither": 4}
    assert data["common_selected"]["a"] == data["common_selected"]["b"] == {
        "edits": 0, "reference_words": 0, "wer": None,
    }
    assert data["whole_cohort_top1_fallback"]["b"] == data["acoustic_top1"]
    assert data["whole_cohort_top1_fallback"]["a"]["reference_words"] == 16

    second.write_bytes(_dump(rows[:-1]))
    denied = run_ab("nemo", files, second)
    assert denied.returncode == 2 and not denied.stdout and "1 missing" in denied.stderr


def test_incomplete_failure_cannot_enter_counts_or_delta_labels(tmp_path: Path) -> None:
    base = ROOT / "examples" / "glossary"
    original = base / "recorded-choice-replays.jsonl"
    candidate = tmp_path / "PRIVATE-replay.jsonl"
    export = base / "counterfactual-nemo.jsonl"
    refs = base / "counterfactual-references.jsonl"
    glossary = base / "counterfactual-matched.json"
    rows = _read(original)
    changed = next(row for row in rows if row["utterance_id"] == "case-04")
    invalid_responses: list[dict[str, object]] = [
        {"ok": False, "status": 504},
        {"ok": False, "error": " \t"},
        {"ok": False, "error": None},
        {"ok": False, "error": {"not": "SECRET_NONSTRING"}},
    ]
    accepted_responses: list[dict[str, object]] = [
        {"ok": False},
        {"ok": False, "error": "SECRET_COMPLETED_APPLICATION_FAILURE"},
    ]
    for response, accepted in [(r, False) for r in invalid_responses] + [(r, True) for r in accepted_responses]:
        changed["choice_response"] = response
        candidate.write_bytes(_dump(rows))
        single = run("nemo", (export, refs, glossary, candidate))
        ab = run_ab("nemo", (export, refs, glossary, original), candidate)
        labels = run_ab("nemo", (export, refs, glossary, original), candidate, "--decision-delta-arm", "b")
        for result in (single, ab, labels):
            assert "SECRET" not in result.stderr + result.stdout
            assert "PRIVATE" not in result.stderr + result.stdout
        if not accepted:
            for result in (single, ab, labels):
                assert result.returncode == 2 and not result.stdout
                assert "completed failure needs a nonblank application error" in result.stderr
        else:
            assert (single.returncode, single.stderr) == (0, "")
            report = json.loads(single.stdout)
            assert report["choice"]["selected_utterances"] == 3
            assert report["choice"]["selected_only"]["reference_words"] == 9
            assert (ab.returncode, ab.stderr) == (0, "")
            assert json.loads(ab.stdout)["coverage"]["a_only"] == 1
            assert (labels.returncode, labels.stderr) == (0, "")
            assert {"id": "case-04", "label": "hold"} in [json.loads(line) for line in labels.stdout.splitlines()]


@pytest.mark.parametrize("adapter", ["nemo", "moonshine"])
def test_ab_reply_coverage_distinguishes_missing_reply_evidence_from_a_completed_error(
    tmp_path: Path, adapter: str,
) -> None:
    files = make(tmp_path, adapter)
    _, _, _, original = files
    b = tmp_path / "b.jsonl"
    rows = _read(original)
    for row in rows:
        if row["utterance_id"] == "absent":
            row["choice_response"] = {"ok": False}
    b.write_bytes(_dump(rows))
    plain = run_ab(adapter, files, b)
    result = run_ab(adapter, files, b, "--reply-coverage")
    assert (plain.returncode, result.returncode, result.stderr) == (0, 0, "")
    report = json.loads(result.stdout)
    assert report["schema"] == "jev-choice-ab-reply-coverage/v1"
    assert report["comparison"] == json.loads(plain.stdout)
    shared = {"selected": 4, "explicit_abstain": 1, "acoustic_guard": 1, "context_weak": 1}
    assert report["reply_coverage"] == {
        "a": {**shared, "completed_application_failure": 1, "legacy_no_usable_reply": 0},
        "b": {**shared, "completed_application_failure": 0, "legacy_no_usable_reply": 1},
    }
    assert all(sum(arm.values()) == 8 for arm in report["reply_coverage"].values())
    fallback = report["comparison"]["whole_cohort_top1_fallback"]
    assert fallback["a"] == fallback["b"]
    assert all(value not in result.stdout for value in (
        "SECRET_", '"absent"', "Bronze lamps", str(tmp_path), "error",
    ))

    missing = [row for row in rows if row["utterance_id"] != "absent"]
    assert len(missing) == len(rows) - 1
    b.write_bytes(_dump(missing))
    rejected = run_ab(adapter, files, b, "--reply-coverage")
    assert (rejected.returncode, rejected.stdout) == (2, "")
    assert "1 missing" in rejected.stderr and "absent" not in rejected.stderr
    mixed = run_ab(adapter, files, b, "--reply-coverage", "--decision-delta-arm", "a")
    assert mixed.returncode == 2 and not mixed.stdout


def test_ab_reply_coverage_never_counts_malformed_rich_failure(tmp_path: Path) -> None:
    files = make(tmp_path, "nemo")
    b = tmp_path / "b.jsonl"
    rows = _read(files[-1])
    for row in rows:
        if row["utterance_id"] == "absent":
            row["choice_response"] = {"ok": False, "status": 503, "error": " "}
    b.write_bytes(_dump(rows))
    result = run_ab("nemo", files, b, "--reply-coverage")
    assert (result.returncode, result.stdout) == (2, "")
    assert "nonblank application error" in result.stderr


def test_delta_pair_distinguishes_two_overrides_without_exporting_text(tmp_path: Path) -> None:
    files = make(tmp_path, "nemo")
    export, _, _, original = files
    second = tmp_path / "b.jsonl"
    beams = _read(export)
    cast(list[object], beams[0]["beams"]).append(["Third transcript.", -12])
    export.write_bytes(_dump(beams))

    rows = _read(original)
    help_case = next(row for row in rows if row["utterance_id"] == "help")
    observation = cast(dict[str, object], help_case["observation"])
    third = {"id": "h3", "text": "Third transcript.", "acoustic_score": 8650}
    cast(list[object], observation["candidates"]).append(third)
    help_case["choice_response"] = _choice("h2", third=True)
    original.write_bytes(_dump(rows))
    help_case["choice_response"] = _choice("h3", third=True)
    next(row for row in rows if row["utterance_id"] == "abstain")["choice_response"] = {"ok": False}
    next(row for row in rows if row["utterance_id"] == "harm")["choice_response"] = _choice("abstain")
    second.write_bytes(_dump(list(reversed(rows))))

    def labels(*args: str) -> list[dict[str, str]]:
        result = run_ab("nemo", files, second, *args)
        assert (result.returncode, result.stderr) == (0, "")
        assert not any(text in result.stdout for text in ("SECRET", "Third transcript", "Ursa Major"))
        return [json.loads(line) for line in result.stdout.splitlines()]

    candidates = labels("--decision-delta-pair", "candidate")
    assert candidates == [
        {"id": key, "baseline": a, "candidate": b} for key, a, b in (
            ("absent", "hold", "hold"), ("abstain", "hold", "hold"), ("choice-only", "h2", "h2"),
            ("guard", "hold", "hold"), ("harm", "h2", "hold"), ("help", "h2", "h3"),
            ("keep", "h1", "h1"), ("weak", "hold", "hold"),
        )
    ]
    actions = labels("--decision-delta-pair", "action")
    assert all(set(row) == {"id", "baseline", "candidate"} for row in actions)
    for arm, column in (("a", "baseline"), ("b", "candidate")):
        assert [{"id": row["id"], "label": row[column]} for row in actions] == labels("--decision-delta-arm", arm)
    assert {"id": "help", "baseline": "override_acoustic", "candidate": "override_acoustic"} in actions
    assert {"id": "abstain", "baseline": "hold", "candidate": "hold"} in actions
    reasons = labels("--decision-delta-pair", "reason")
    assert {"id": "abstain", "baseline": "context_abstains", "candidate": "invalid_choice"} in reasons


def test_delta_pair_rejects_mixed_exports_and_drift(tmp_path: Path) -> None:
    files = make(tmp_path, "moonshine")
    second = tmp_path / "b.jsonl"
    for extra in (("--reply-coverage",), ("--decision-delta-arm", "a")):
        result = run_ab("moonshine", files, files[-1], "--decision-delta-pair", "action", *extra)
        assert (result.returncode, result.stdout) == (2, "")
    rows = _read(files[-1])
    cast(dict[str, object], rows[-1]["observation"])["context"] = "SECRET_CHANGED_CONTEXT"
    second.write_bytes(_dump(rows))
    for mode in ("action", "candidate", "reason"):
        result = run_ab("moonshine", files, second, "--decision-delta-pair", mode)
        assert (result.returncode, result.stdout) == (2, "")
        assert "identical observations" in result.stderr and "SECRET" not in result.stderr
