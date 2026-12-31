"""A review must describe this exact cohort, not just plausible choices."""

import json
import subprocess
import sys
from pathlib import Path
from typing import cast

import pytest

from jev_mcp._choice_review import make_packet, reconcile

Packet = dict[str, object]
RANKED = [("case-01", ["Red bell", "Blue bell"]), ("case-02", ["White hill", "Wide hill"])]
REFS = {"case-01": ("red", "bell"), "case-02": ("wide", "hill")}


def _cases(packet: Packet) -> list[Packet]:
    return cast(list[Packet], packet["cases"])


def _save(tmp: Path, packet: Packet, reviewer: str) -> Path:
    path = tmp / reviewer
    path.write_text(json.dumps(dict(packet, reviewer=reviewer)), encoding="utf-8")
    return path


@pytest.mark.parametrize("text", ["", "   ", " Blue bell "])
def test_review_refuses_blank_beams_without_trimming_valid_text(tmp_path: Path, text: str) -> None:
    nemo, refs = tmp_path / "nemo", tmp_path / "refs"
    refs.write_text('{"utterance_id":"case-01","reference":"red bell"}', encoding="utf-8")
    row = {"utterance_id": "case-01", "pred_text": "Red bell", "beams": [["Red bell", -1], [text, -2]]}
    nemo.write_text(json.dumps(row), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-BS", "-m", "jev_mcp.choice_review", "--allow-raw-text",
         "--nemo", nemo, "--references", refs],
        cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=10,
    )
    if text.strip():
        assert result.returncode == 0
        assert json.loads(result.stdout)["cases"][0]["options"] == [text, "Red bell"]
    else:
        assert (result.returncode, result.stdout) == (2, b"")
        assert b"Red bell" not in result.stderr


def test_hidden_rank_change_invalidates_both_reviews(tmp_path: Path) -> None:
    packet = make_packet(RANKED, REFS)
    changed = make_packet([("case-01", ["Blue bell", "Red bell"]), RANKED[1]], REFS)
    assert _cases(packet)[0] == {
        "id": "case-01", "reference": "red bell", "options": ["Blue bell", "Red bell"],
        "verdict": "unresolved", "acceptable": [],
    }
    assert packet["cases"] == changed["cases"]
    assert packet["basis"] != changed["basis"]
    with pytest.raises(ValueError):
        reconcile(changed, _save(tmp_path, packet, "one"), _save(tmp_path, packet, "two"))


def test_agreement_requires_equal_sets_and_matching_verdicts(tmp_path: Path) -> None:
    packet = make_packet(RANKED, REFS)
    filled = make_packet(RANKED, REFS)
    first, second = _cases(filled)
    first.update(verdict="accept", acceptable=["Red bell", "Blue bell"])
    second.update(verdict="must_hold")
    left = _save(tmp_path, filled, "one")
    first.update(acceptable=["Blue bell", "Red bell"])
    assert reconcile(packet, left, _save(tmp_path, filled, "two")) == {
        "case-01": ("Blue bell", "Red bell"), "case-02": (),
    }
    first.update(acceptable=["Red bell"])
    second.update(verdict="accept", acceptable=["Wide hill"])
    assert reconcile(packet, left, _save(tmp_path, filled, "two")) == dict.fromkeys(REFS)
    assert reconcile(packet, left, _save(tmp_path, packet, "two")) == dict.fromkeys(REFS)


@pytest.mark.parametrize("patch", [
    {"reference": "edited"}, {"options": ["Blue bell"]}, {"id": "unknown"}, {"extra": True},
    {"verdict": "accept"}, {"verdict": "accept", "acceptable": ["White hill"]},
    {"verdict": "accept", "acceptable": ["Red bell", "Red bell"]},
    {"verdict": "accept", "acceptable": [False]}, {"verdict": "accept", "acceptable": "Red bell"},
    {"verdict": "must_hold", "acceptable": ["Red bell"]}, {"acceptable": ["Red bell"]}, {"verdict": []},
])
def test_malformed_review_is_not_a_disagreement(tmp_path: Path, patch: Packet) -> None:
    packet = make_packet(RANKED, REFS)
    edited = make_packet(RANKED, REFS)
    _cases(edited)[0].update(patch)
    with pytest.raises(ValueError):
        reconcile(packet, _save(tmp_path, packet, "one"), _save(tmp_path, edited, "two"))


def test_missing_case_duplicate_field_or_same_reviewer(tmp_path: Path) -> None:
    packet = make_packet(RANKED, REFS)
    left = _save(tmp_path, packet, "one")
    right = tmp_path / "two"
    full = json.dumps(dict(packet, reviewer="two"))
    for text in (json.dumps(dict(packet, reviewer=" ONE ")), '{"reviewer":"other",' + full[1:],
                 json.dumps(dict(packet, reviewer="two", cases=_cases(packet)[:1] * 2)),
                 json.dumps(dict(packet, reviewer="two", cases=_cases(packet)[:1]))):
        right.write_text(text, encoding="utf-8")
        with pytest.raises(ValueError):
            reconcile(packet, left, right)
