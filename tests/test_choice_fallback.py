"""Exercise explicit fallback simulations through the dependency-free CLI."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import cast

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "examples" / "glossary"
EXPORT = FIXTURES / "counterfactual-nemo.jsonl"
REFERENCES = FIXTURES / "counterfactual-references.jsonl"
GLOSSARY = FIXTURES / "counterfactual-matched.json"
REPLAYS = FIXTURES / "recorded-choice-replays.jsonl"


def run(module: str = "choice_fallback", replay: Path = REPLAYS, *,
        source: Path = EXPORT, decoder: str = "nemo") -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-S", "-m", f"jev_mcp.{module}", f"--{decoder}", source,
                           "--references", REFERENCES, "--glossary", GLOSSARY, "--choice-replays", replay],
                          cwd=ROOT, capture_output=True, text=True, timeout=10)


def read(path: Path) -> list[dict[str, object]]:
    return [cast(dict[str, object], json.loads(line)) for line in path.read_bytes().splitlines()]


def write(path: Path, rows: list[dict[str, object]]) -> None:
    path.write_bytes("".join(json.dumps(row) + "\n" for row in rows).encode("ascii"))


def test_embedded_comparison_keeps_exact_old_output_and_actual_abstention() -> None:
    original = run("choice_compare")
    simulated = run()
    assert original.returncode == simulated.returncode == 0
    assert original.stderr == simulated.stderr == ""
    out = json.loads(simulated.stdout)
    assert out["schema"] == "jev-choice-fallback/v1"
    assert json.dumps(out["comparison"], indent=2) + "\n" == original.stdout
    assert out["comparison"]["choice"]["selected_only"]["reference_words"] == 12
    assert out["fallbacks"]["first_pick"] == out["fallbacks"]["glossary"] == {
        "wer": {"edits": 4, "reference_words": 24, "wer": 4/24},
        "fallback_utterances": 4, "fallback_reference_words": 12, "fallback_edits": 3,
    }
    assert out["paired"] == {"first_pick_fewer": 0, "glossary_fewer": 0, "tied": 8}
    recorded = {row["utterance_id"]: row for row in out["comparison"]["outcomes"]}
    for row in out["outcomes"]:
        actual = recorded[row["utterance_id"]]["choice"]
        if actual["selected_rank"] is not None:
            assert row["first_pick"] == row["glossary"] == {
                "source": "recorded_choice", "selected_rank": actual["selected_rank"], "edits": actual["choice_edits"],
            }
        else:
            assert actual["choice_edits"] is None
            assert row["first_pick"]["source"] == "first_pick" and row["glossary"]["source"] == "glossary"


def test_one_changed_abstention_can_make_policies_disagree(tmp_path: Path) -> None:
    replay = tmp_path / "fictional-replays.jsonl"
    rows = read(REPLAYS)
    target = next(row for row in rows if row["utterance_id"] == "case-02")
    target["choice_response"] = {"ok": True, "answers": {"context_fit": {"type": "choice", "choice": "abstain"}}}
    write(replay, rows)
    result = run(replay=replay)
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["comparison"]["acoustic_top1"]["edits"] == 5
    assert out["comparison"]["glossary"]["wer"]["edits"] == 7
    assert out["fallbacks"]["first_pick"] == {
        "wer": {"edits": 4, "reference_words": 24, "wer": 4/24},
        "fallback_utterances": 5, "fallback_reference_words": 15, "fallback_edits": 3,
    }
    assert out["fallbacks"]["glossary"] == {
        "wer": {"edits": 7, "reference_words": 24, "wer": 7/24},
        "fallback_utterances": 5, "fallback_reference_words": 15, "fallback_edits": 6,
    }
    assert out["paired"] == {"first_pick_fewer": 1, "glossary_fewer": 0, "tied": 7}
    simulated = next(row for row in out["outcomes"] if row["utterance_id"] == "case-02")
    assert simulated["first_pick"] == {"source": "first_pick", "selected_rank": 1, "edits": 0}
    assert simulated["glossary"] == {"source": "glossary", "selected_rank": 2, "edits": 3}
    actual = next(row for row in out["comparison"]["outcomes"] if row["utterance_id"] == "case-02")
    assert actual["choice"] == {"selected_rank": None, "reason": "context_abstains", "choice_edits": None}


def test_all_abstentions_do_not_invent_a_choice_wer(tmp_path: Path) -> None:
    replay = tmp_path / "fictional-replays.jsonl"
    rows = read(REPLAYS)
    for row in rows:
        row["choice_response"] = {"ok": False, "error": "SECRET_RECORDED_PROVIDER_ERROR"}
    write(replay, rows)
    result = run(replay=replay)
    assert result.returncode == 0 and "SECRET" not in result.stdout
    out = json.loads(result.stdout)
    recorded = out["comparison"]
    assert recorded["choice"]["selected_only"] == {"edits": 0, "reference_words": 0, "wer": None}
    assert recorded["choice"]["abstained_utterances"] == 8
    for arm, baseline in (("first_pick", recorded["acoustic_top1"]), ("glossary", recorded["glossary"]["wer"])):
        summary = out["fallbacks"][arm]
        assert summary["wer"] == baseline
        assert summary["fallback_utterances"] == 8
        assert summary["fallback_reference_words"] == baseline["reference_words"] == 24
        assert summary["fallback_edits"] == baseline["edits"]


def test_all_selections_leave_zero_branch_counts(tmp_path: Path) -> None:
    replay = tmp_path / "fictional-replays.jsonl"
    rows = read(REPLAYS)
    for row in rows:
        observation = cast(dict[str, object], row["observation"])
        candidates = cast(list[dict[str, object]], observation["candidates"])
        ids = [str(item["id"]) for item in candidates]
        support = {key: 0.06 / (len(ids) - 1) for key in ids[1:]}
        support.update({"h1": 0.9, "abstain": 0.04})
        row["choice_response"] = {"ok": True, "answers": {"context_fit": {
            "type": "choice", "choice": "h1", "confidence": 0.9, "probabilities": support,
        }}}
    write(replay, rows)
    x = run(replay=replay)
    assert x.returncode == 0, x.stderr
    report = json.loads(x.stdout)
    assert report["comparison"]["choice"]["selected_utterances"] == 8
    assert report["fallbacks"]["first_pick"] == report["fallbacks"]["glossary"] == {
        "wer": report["comparison"]["acoustic_top1"], "fallback_utterances": 0,
        "fallback_reference_words": 0, "fallback_edits": 0,
    }


def test_cohort_or_bad_success_cannot_enter_simulation(tmp_path: Path) -> None:
    replay = tmp_path / "secret-replays.jsonl"
    replay.write_bytes(REPLAYS.read_bytes().replace(b'"case-01"', b'"secret-new-id"'))
    wrong_id = run(replay=replay)
    assert wrong_id.returncode == 2 and wrong_id.stdout == "" and "1 missing, 1 extra" in wrong_id.stderr
    assert "secret-" not in wrong_id.stderr
    rows = read(REPLAYS)
    rows[0]["choice_response"] = {"ok": True, "answers": {}}
    write(replay, rows)
    wrong_choice = run(replay=replay)
    assert wrong_choice.returncode == 2 and wrong_choice.stdout == "" and "inconsistent" in wrong_choice.stderr
