"""Offline behavior tests for all policy-bearing Jev tools."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable, Mapping
from typing import cast
from unittest.mock import patch

import httpx2
import pytest
from mcp.types import CallToolResult
from pydantic import ValidationError
from typesafe_sdk import RetryPolicy, TypeSafeClient

from jev_mcp import server
from jev_mcp.client import JevClient, RequestLimiter
from jev_mcp.models import AskInput, ScoreInput


def as_object(value: object) -> Mapping[str, object]:
    """Narrow a JSON object returned by a tool for readable test assertions."""

    if not isinstance(value, dict):
        raise AssertionError("expected a JSON object")
    return cast(Mapping[str, object], value)


def as_string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        raise AssertionError("expected a string list")
    result: list[str] = []
    for item in cast(list[object], value):
        if not isinstance(item, str):
            raise AssertionError("expected a string list")
        result.append(item)
    return result


def choice_answer(
    choice: str,
    confidence: float,
    probabilities: dict[str, float],
) -> dict[str, object]:
    return {
        "type": "choice",
        "choice": choice,
        "confidence": confidence,
        "probabilities": probabilities,
    }


def score_answer(
    score: float,
    confidence: float = 0.8,
    level_count: int = 4,
) -> dict[str, object]:
    labels = ["low", "medium", "high", "critical"][:level_count]
    return {
        "type": "score",
        "score": score,
        "confidence": confidence,
        "legend": {str(index): label for index, label in enumerate(labels)},
        "probabilities": {str(index): (index + 1) / level_count for index in range(level_count)},
    }


def noul_answer(probability: float) -> dict[str, object]:
    return {"type": "noul", "noul": probability}


def test_envelope_shape_and_cost(
    install_gateway: Callable[[dict[str, object]], JevClient],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("JEV_MCP_PRICE_PER_MTOK", raising=False)
    install_gateway({"choice": choice_answer("repair", 0.95, {"repair": 0.95, "inspect": 0.05})})
    result = server.jev_classify("The condenser needs a repair visit.", {"repair": "repair", "inspect": "inspect"})

    assert set(result) == {"ok", "model", "answers", "usage", "latency_ms"}
    assert result["ok"] is True
    assert result["model"] == "jev-test"
    assert as_object(result["usage"]) == {
        "input_tokens": 100,
        "output_tokens": 0,
        "est_cost_usd": pytest.approx(0.0000042),
    }
    latency = result["latency_ms"]
    assert isinstance(latency, (int, float))
    assert latency >= 0


def test_cost_uses_environment_price(
    install_gateway: Callable[[dict[str, object]], JevClient],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JEV_MCP_PRICE_PER_MTOK", "0.1")
    install_gateway({"choice": choice_answer("repair", 0.8, {"repair": 0.8})})

    result = server.jev_classify("repair", {"repair": "repair"})

    assert as_object(result["usage"])["est_cost_usd"] == pytest.approx(0.00001)


def test_classify_preserves_explicit_other_description(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}
    custom_description = "CUSTOM_OTHER_DESCRIPTION_SENTINEL"

    def handler(request: httpx2.Request) -> httpx2.Response:
        body = as_object(json.loads(request.content.decode("utf-8")))
        choice = as_object(as_object(body["questions"])["choice"])
        assert "Choose other" not in str(choice["instructions"])
        captured.update(as_object(choice["criteria"]))
        return httpx2.Response(
            200,
            json={
                "model": "jev-test",
                "usage": {"input_tokens": 1, "output_tokens": 0},
                "answers": {"choice": choice_answer("other", 0.8, {"other": 0.8})},
            },
        )

    sdk_client = TypeSafeClient(
        api_key="unit-test-key",
        retry=RetryPolicy(max_retries=0),
        transport=httpx2.MockTransport(handler),
    )
    gateway = JevClient(client=sdk_client, limiter=RequestLimiter(max_requests=1000))
    monkeypatch.setattr(server, "get_client", lambda: gateway)

    try:
        result = server.jev_classify("text", {"other": custom_description}, add_other=True)
    finally:
        sdk_client.close()

    assert result["ok"] is True
    assert captured["other"] == custom_description


@pytest.mark.parametrize(
    ("confidence", "expected_band"),
    [(0.95, "act"), (0.50, "verify"), (0.49, "review")],
)
def test_classify_band_thresholds(
    confidence: float,
    expected_band: str,
    install_gateway: Callable[[dict[str, object]], JevClient],
) -> None:
    install_gateway({"choice": choice_answer("repair", confidence, {"repair": confidence})})
    result = server.jev_classify("repair", {"repair": "repair"})

    assert as_object(result["answers"])["band"] == expected_band


@pytest.mark.parametrize("value", [-0.01, 1.01])
@pytest.mark.parametrize("field", ["confidence", "probabilities"])
def test_invalid_provider_probabilities_cannot_drive_a_decision(
    install_gateway: Callable[[dict[str, object]], JevClient],
    field: str,
    value: float,
) -> None:
    choice = choice_answer("yes", 0.99, {"yes": 0.99})
    score = score_answer(1.5, level_count=3)
    choice[field] = value if field == "confidence" else {"yes": 0.99, "no": value}
    score[field] = value if field == "confidence" else {"0": value}
    install_gateway({"choice": choice, "score": score, "exists": noul_answer(0.95)})
    options = {"yes": "yes", "no": "no"}
    levels = ["low", "medium", "high"]
    for result in (
        server.jev_classify("text", options),
        server.jev_match("text", options),
        server.jev_score("text", levels, "severity"),
        server.jev_ask("text", {"choice": {"type": "choice", "criteria": options}}),
        server.jev_ask("text", {"score": {"type": "score", "criteria": levels}}),
    ):
        assert result == {"ok": False, "status": 502, "error": "TypeSafe API response invalid"}


def test_probability_bounds_are_inclusive_and_allow_sparse_answers(
    install_gateway: Callable[[dict[str, object]], JevClient],
) -> None:
    score = score_answer(1.5, confidence=0.0, level_count=3)
    score["probabilities"] = {"0": 0.0}
    install_gateway({"choice": choice_answer("yes", 1.0, {"yes": 1.0}), "score": score})
    assert server.jev_classify("text", {"yes": "yes", "no": "no"})["ok"] is True
    result = server.jev_score("text", ["low", "medium", "high"], "severity")
    assert as_object(result["answers"])["normalized"] == pytest.approx(0.75)


def test_classify_ensemble_counts_an_automatic_fallback(
    install_gateway: Callable[[dict[str, object]], JevClient],
) -> None:
    install_gateway({"choice": choice_answer("repair", 0.95, {"repair": 0.95})})
    result = server.jev_classify("text", {"repair": "repair"}, ensemble=True)
    assert as_object(result["answers"])["agreement"] is True
    assert as_object(result["usage"])["input_tokens"] == 200


@pytest.mark.parametrize(("add_other", "question"), [(True, None), (False, None), (True, "Pick a route.")])
def test_classify_ensemble_marks_disagreement_for_review(
    monkeypatch: pytest.MonkeyPatch, add_other: bool, question: str | None
) -> None:
    orders: list[list[str]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        body = as_object(json.loads(request.content.decode("utf-8")))
        choice = as_object(as_object(body["questions"])["choice"])
        criteria = as_object(choice["criteria"])
        assert ("other" in criteria) == add_other
        if question:
            assert choice["instructions"] == question
        else:
            assert ("Choose other" in str(choice["instructions"])) == add_other
        orders.append(list(criteria))
        selected = "repair" if len(orders) == 1 else "inspect"
        return httpx2.Response(
            200,
            json={
                "model": "jev-test",
                "usage": {"input_tokens": 10, "output_tokens": 0},
                "answers": {"choice": choice_answer(selected, 0.95, {selected: 0.95})},
            },
        )

    sdk_client = TypeSafeClient(
        api_key="unit-test-key",
        retry=RetryPolicy(max_retries=0),
        transport=httpx2.MockTransport(handler),
    )
    gateway = JevClient(client=sdk_client, limiter=RequestLimiter(max_requests=1000))
    monkeypatch.setattr(server, "get_client", lambda: gateway)

    try:
        result = server.jev_classify(
            "text",
            {"repair": "repair", "inspect": "inspect"},
            question=question,
            add_other=add_other,
            ensemble=True,
        )
    finally:
        sdk_client.close()

    answers = as_object(result["answers"])
    assert orders[0] != orders[1]
    assert answers["agreement"] is False
    assert answers["alternate_choice"] == "inspect"
    assert answers["band"] == "review"


def test_check_returns_nested_probabilities_and_disjoint_sets(
    install_gateway: Callable[[dict[str, object]], JevClient],
) -> None:
    install_gateway(
        {
            "flags": noul_answer(0.8),
            "middle": noul_answer(0.5),
            "low": noul_answer(0.2),
        }
    )
    result = server.jev_check(
        "The evidence is mixed.",
        {"flags": "The flag is supported.", "middle": "The evidence is uncertain.", "low": "The evidence is strong."},
    )

    answers = as_object(result["answers"])
    assert answers["probabilities"] == {"flags": 0.8, "middle": 0.5, "low": 0.2}
    flags = as_string_list(answers["flags"])
    uncertain = as_string_list(answers["uncertain"])
    assert flags == ["flags"]
    assert uncertain == ["middle"]
    assert set(flags).isdisjoint(uncertain)


def test_score_and_raw_ask_return_sdk_answers(
    install_gateway: Callable[[dict[str, object]], JevClient],
) -> None:
    install_gateway({"score": score_answer(2.0, level_count=3), "q": noul_answer(0.75)})

    score_result = server.jev_score("degraded", ["low", "medium", "high"], "severity")
    ask_questions: dict[str, dict[str, object]] = {
        "q": {"type": "noul", "instructions": "Is the service degraded?"}
    }
    ask_result = server.jev_ask(
        {"message": "degraded"},
        ask_questions,
    )

    score_answers = as_object(score_result["answers"])
    ask_answers = as_object(ask_result["answers"])
    assert score_answers["score"] == 2.0
    assert score_answers["normalized"] == pytest.approx(1.0)
    assert set(ask_answers) == {"q"}  # The provider also sent an unrequested score.
    assert as_object(ask_answers["q"])["noul"] == pytest.approx(0.75)


def screen_risk_answer(score: float, confidence: float = 0.8) -> dict[str, object]:
    return {
        **score_answer(score, confidence=confidence),
        "legend": {str(index): label for index, label in enumerate(server.questions.SCREEN_RISK_LEVELS)},
    }


@pytest.mark.parametrize(
    ("risk", "noul_probability", "expected", "expected_basis"),
    [
        (0.0, 0.0, "pass", "below_thresholds"),
        (0.5, 0.35, "review", "signal_review"),
        (1.0, 0.0, "review", "risk_review"),
        (1.0, 0.4, "review", "risk_review"),
        (2.0, 0.0, "block", "risk_block"),
        (2.0, 0.4, "block", "risk_block"),
    ],
)
def test_screen_gate_uses_risk_then_nouls(
    risk: float,
    noul_probability: float,
    expected: str,
    expected_basis: str,
    install_gateway: Callable[[dict[str, object]], JevClient],
) -> None:
    signal = next(iter(server.questions.SCREEN_NOULS))
    answers: dict[str, object] = {
        question_id: noul_answer(noul_probability if question_id == signal else 0.0)
        for question_id in server.questions.SCREEN_NOULS
    }
    answers["risk"] = screen_risk_answer(risk, confidence=0.82)
    install_gateway(answers)

    result = server.jev_screen("The library opens at nine.")

    screen_answers = as_object(result["answers"])
    assert screen_answers["verdict"] == expected
    assert screen_answers["risk"] == pytest.approx(risk)
    assert screen_answers["risk_confidence"] == pytest.approx(0.82)
    assert screen_answers["reasons"] == ({signal: noul_probability} if noul_probability else {})
    assert screen_answers["verdict_basis"] == expected_basis


@pytest.mark.parametrize(
    "risk",
    [
        screen_risk_answer(-0.1),
        screen_risk_answer(3.1),
        {**screen_risk_answer(0.0), "legend": {"4": "outside"}},
        {**screen_risk_answer(0.0), "probabilities": {"4": 1.0}},
    ],
)
def test_screen_rejects_invalid_risk_before_deciding(
    risk: dict[str, object],
    install_gateway: Callable[[dict[str, object]], JevClient],
) -> None:
    answers: dict[str, object] = {key: noul_answer(0.0) for key in server.questions.SCREEN_NOULS}
    answers["risk"] = risk
    install_gateway(answers)

    result = server.jev_screen("untrusted text")

    assert result == {"ok": False, "status": 502, "error": server.OUT_OF_OPTIONS_ERROR}


@pytest.mark.parametrize(
    ("winner_exists", "band"),
    [(0.95, "match"), (0.80, "match"), (0.70, "match"), (0.69, "review"), (0.10, "review")],
)
def test_match_windows_450_candidates(monkeypatch: pytest.MonkeyPatch, winner_exists: float, band: str) -> None:
    candidates = {f"candidate-{index}": f"Candidate text {index}" for index in range(450)}
    calls: list[tuple[int, bool]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        body = as_object(json.loads(request.content.decode("utf-8")))
        state = as_object(body["state"])
        window_candidates = as_object(state["candidates"])
        question_map = as_object(body["questions"])
        ids = list(window_candidates)
        calls.append((len(ids), "exists" in question_map))

        if "exists" in question_map:
            if ids[0] == "candidate-0":
                selected, exists = ids[0], 0.95
            elif ids[0] == "candidate-200":
                selected, exists = "candidate-250", winner_exists
            else:
                selected, exists = ids[-1], 0.40
            local_confidence = 0.41 if selected == "candidate-250" else 0.75
            answers = {
                "choice": choice_answer(selected, local_confidence, {selected: local_confidence}),
                "exists": noul_answer(exists),
            }
        else:
            answers = {
                "choice": choice_answer(
                    "candidate-250",
                    0.88,
                    {"candidate-250": 0.88, "candidate-0": 0.07, "candidate-449": 0.05},
                )
            }
        return httpx2.Response(
            200,
            json={
                "model": "jev-test",
                "usage": {"input_tokens": 10, "output_tokens": 0},
                "answers": answers,
            },
        )

    sdk_client = TypeSafeClient(
        api_key="unit-test-key",
        retry=RetryPolicy(max_retries=0),
        transport=httpx2.MockTransport(handler),
    )
    gateway = JevClient(client=sdk_client, limiter=RequestLimiter(max_requests=1000))
    monkeypatch.setattr(server, "get_client", lambda: gateway)

    try:
        result = server.jev_match("Candidate 250", candidates)
    finally:
        sdk_client.close()

    answers = as_object(result["answers"])
    assert calls == [(200, True), (200, True), (50, True), (3, False)]
    assert answers["best_id"] == "candidate-250"
    assert answers["best_text"] == "Candidate text 250"
    assert answers["confidence"] == pytest.approx(0.88)
    assert answers["exists"] == pytest.approx(0.95)
    assert answers["band"] == band
    assert answers["best_window_index"] == 1
    assert answers["best_window_confidence"] == pytest.approx(0.41)
    assert answers["best_window_exists"] == pytest.approx(winner_exists)
    assert answers["abstain_probability"] is None
    assert answers["windows"] == 3
    assert answers["exists_by_window"] == pytest.approx([0.95, winner_exists, 0.40])
    assert answers["top3"] == [
        {"id": "candidate-250", "probability": 0.88},
        {"id": "candidate-0", "probability": 0.07},
        {"id": "candidate-449", "probability": 0.05},
    ]
    assert answers["best_id"] is not None
    assert as_object(result["usage"])["input_tokens"] == 40


@pytest.mark.parametrize(
    ("selected", "confidence", "exists"),
    [
        ("candidate", 0.80, 0.80),
        ("none", 0.80, 0.80),
        ("candidate", 0.40, 0.80),
        ("candidate", 0.80, 0.20),
    ],
)
def test_match_band_match_always_has_a_selected_candidate(
    selected: str,
    confidence: float,
    exists: float,
    install_gateway: Callable[[dict[str, object]], JevClient],
) -> None:
    probabilities = {selected: confidence}
    install_gateway(
        {
            "choice": choice_answer(selected, confidence, probabilities),
            "exists": noul_answer(exists),
        }
    )

    result = server.jev_match("query", {"candidate": "candidate"})
    answers = as_object(result["answers"])
    assert answers["best_window_index"] == (None if selected == "none" else 0)
    assert answers["best_window_confidence"] == (None if selected == "none" else confidence)
    if answers["band"] == "match":
        assert answers["best_id"] is not None


@pytest.mark.parametrize("reported", [None, 0.0, 0.1])
def test_match_distinguishes_missing_abstention_probability_from_zero(
    install_gateway: Callable[[dict[str, object]], JevClient],
    reported: float | None,
) -> None:
    probabilities = {"candidate": 0.9}
    if reported is not None:
        probabilities["none"] = reported
    install_gateway({"choice": choice_answer("candidate", 0.9, probabilities), "exists": noul_answer(0.8)})

    answers = as_object(server.jev_match("query", {"candidate": "candidate"})["answers"])
    assert answers["abstain_probability"] == reported
    assert answers["best_id"] == "candidate"
    assert answers["band"] == "match"


def test_match_abstention_omits_confidence_and_reports_none_probability(
    install_gateway: Callable[[dict[str, object]], JevClient],
) -> None:
    install_gateway(
        {
            "choice": choice_answer("none", 0.90, {"none": 0.90, "candidate": 0.10}),
            "exists": noul_answer(0.80),
        }
    )

    result = server.jev_match("query", {"candidate": "candidate"})
    answers = as_object(result["answers"])
    assert answers["best_id"] is None
    assert answers["best_text"] is None
    assert answers["best_window_exists"] is None
    assert answers["confidence"] is None
    assert answers["abstain_probability"] == pytest.approx(0.90)
    assert answers["band"] == "review"


def test_match_reports_five_windows_and_per_window_exists(monkeypatch: pytest.MonkeyPatch) -> None:
    candidates = {f"candidate-{index}": f"Candidate text {index}" for index in range(1000)}
    exists_values = [0.10, 0.20, 0.40, 0.30, 0.60]
    calls: list[tuple[int, bool]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        body = as_object(json.loads(request.content.decode("utf-8")))
        state = as_object(body["state"])
        window_candidates = as_object(state["candidates"])
        question_map = as_object(body["questions"])
        ids = list(window_candidates)
        calls.append((len(ids), "exists" in question_map))
        if "exists" in question_map:
            index = len([call for call in calls if call[1]]) - 1
            answers = {
                "choice": choice_answer(ids[0], 0.75, {ids[0]: 0.75}),
                "exists": noul_answer(exists_values[index]),
            }
        else:
            answers = {"choice": choice_answer(ids[0], 0.80, {ids[0]: 0.80})}
        return httpx2.Response(
            200,
            json={
                "model": "jev-test",
                "usage": {"input_tokens": 10, "output_tokens": 0},
                "answers": answers,
            },
        )

    sdk_client = TypeSafeClient(
        api_key="unit-test-key",
        retry=RetryPolicy(max_retries=0),
        transport=httpx2.MockTransport(handler),
    )
    gateway = JevClient(client=sdk_client, limiter=RequestLimiter(max_requests=1000))
    monkeypatch.setattr(server, "get_client", lambda: gateway)

    try:
        result = server.jev_match("query", candidates, window=200)
    finally:
        sdk_client.close()

    answers = as_object(result["answers"])
    assert calls == [(200, True)] * 5 + [(5, False)]
    assert answers["windows"] == 5
    assert answers["exists_by_window"] == pytest.approx(exists_values)
    assert answers["exists"] == pytest.approx(0.60)


@pytest.mark.parametrize(("candidate_count", "timings", "phase", "windows_total"), [
    (600, [0.4, 0.7], "windows", 3),
    (400, [0.2, 0.2, 0.7], "finalists", 2),
])
def test_match_deadline_reports_phase_and_completed_windows(
    monkeypatch: pytest.MonkeyPatch, candidate_count: int, timings: list[float], phase: str, windows_total: int
) -> None:
    current = 0.0
    call_count = 0

    def monotonic() -> float:
        return current

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal call_count, current
        current += timings[call_count]
        call_count += 1
        body = as_object(json.loads(request.content.decode("utf-8")))
        state = as_object(body["state"])
        candidate_ids = list(as_object(state["candidates"]))
        selected = candidate_ids[0]
        return httpx2.Response(
            200,
            json={
                "model": "jev-test",
                "usage": {"input_tokens": 10, "output_tokens": 0},
                "answers": {
                    "choice": choice_answer(selected, 0.75, {selected: 0.75}),
                    "exists": noul_answer(0.50),
                },
            },
        )

    sdk_client = TypeSafeClient(
        api_key="unit-test-key",
        retry=RetryPolicy(max_retries=0),
        transport=httpx2.MockTransport(handler),
    )
    gateway = JevClient(client=sdk_client, limiter=RequestLimiter(max_requests=1000))
    monkeypatch.setattr(server, "get_client", lambda: gateway)
    monkeypatch.setattr(server, "perf_counter", monotonic)
    monkeypatch.setenv("JEV_MCP_MATCH_DEADLINE_S", "1.0")

    try:
        result = server.jev_match(
            "query",
            {f"candidate-{index}": f"Candidate {index}" for index in range(candidate_count)},
            window=200,
        )
    finally:
        sdk_client.close()

    assert result == {
        "ok": False,
        "status": 504,
        "error": "match deadline exceeded",
        "phase": phase,
        "windows_completed": 2,
        "windows_total": windows_total,
    }
    assert call_count == len(timings)


def test_match_deadline_exhausted_during_last_preflight_never_acquires_gateway(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    current = 0.0
    prepare = server._prepare_match_window  # pyright: ignore[reportPrivateUsage]

    def slow_preflight(
        query: str, candidates: dict[str, str], question: str | None, number: int
    ) -> server.PreparedWindow:
        nonlocal current
        prepared = prepare(query, candidates, question, number)
        current = 1.0
        return prepared

    monkeypatch.setenv("JEV_MCP_MATCH_DEADLINE_S", "1.0")
    monkeypatch.setattr(server, "perf_counter", lambda: current)
    monkeypatch.setattr(server, "_prepare_match_window", slow_preflight)
    with patch.object(server, "get_client") as get_client:
        assert server.jev_match("query", {"item": "candidate"}) == {
            "ok": False,
            "status": 504,
            "error": "match deadline exceeded",
            "phase": "preflight",
            "windows_completed": 0,
            "windows_total": 1,
        }
    get_client.assert_not_called()


@pytest.mark.parametrize(
    ("alternate_choice", "first", "second", "expected_agreement", "expected_band"),
    [
        ("label-0", 0.95, 0.40, True, "review"),
        ("label-0", 0.40, 0.95, True, "review"),
        ("label-0", 0.95, 0.50, True, "verify"),
        ("label-0", 0.89, 0.95, True, "verify"),
        ("label-0", 0.95, 0.90, True, "act"),
        ("label-1", 0.95, 0.90, False, "review"),
    ],
)
def test_classify_ensemble_with_ten_labels_reports_agreement(
    alternate_choice: str,
    first: float,
    second: float,
    expected_agreement: bool,
    expected_band: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    call_count = 0

    def handler(_request: httpx2.Request) -> httpx2.Response:
        nonlocal call_count
        call_count += 1
        selected = "label-0" if call_count == 1 else alternate_choice
        confidence = first if call_count == 1 else second
        return httpx2.Response(
            200,
            json={
                "model": "jev-test",
                "usage": {"input_tokens": 10, "output_tokens": 0},
                "answers": {"choice": choice_answer(selected, confidence, {selected: confidence})},
            },
        )

    sdk_client = TypeSafeClient(
        api_key="unit-test-key",
        retry=RetryPolicy(max_retries=0),
        transport=httpx2.MockTransport(handler),
    )
    gateway = JevClient(client=sdk_client, limiter=RequestLimiter(max_requests=1000))
    monkeypatch.setattr(server, "get_client", lambda: gateway)

    try:
        labels = {f"label-{index}": f"Label {index}" for index in range(10)}
        result = server.jev_classify("text", labels, ensemble=True)
    finally:
        sdk_client.close()

    answers = as_object(result["answers"])
    assert call_count == 2
    assert answers["confidence"] == first
    assert answers["probabilities"] == {"label-0": first}
    assert answers["alternate_confidence"] == second
    assert answers["agreement"] is expected_agreement
    assert answers["band"] == expected_band


def test_classify_rejects_provider_choice_outside_labels(
    install_gateway: Callable[[dict[str, object]], JevClient],
) -> None:
    install_gateway({"choice": choice_answer("hostile", 0.9, {"hostile": 0.9})})

    result = server.jev_classify("text", {"repair": "repair"}, add_other=False)

    assert result == {
        "ok": False,
        "status": 502,
        "error": "TypeSafe returned an answer outside the submitted options",
    }


@pytest.mark.parametrize("ensemble", [False, True])
def test_classify_rejects_probability_for_an_unsubmitted_label(
    install_gateway: Callable[[dict[str, object]], JevClient],
    ensemble: bool,
) -> None:
    install_gateway({"choice": choice_answer("yes", 0.8, {"yes": 0.8, "other": 0.2})})
    labels = {"yes": "yes", "no": "no"}
    result = server.jev_classify("text", labels, add_other=False, ensemble=ensemble)
    assert result == {"ok": False, "status": 502, "error": server.OUT_OF_OPTIONS_ERROR}
    # The same distribution is valid when the caller opts into the other label.
    assert server.jev_classify("text", labels, add_other=True, ensemble=ensemble)["ok"] is True


@pytest.mark.parametrize("kind", ["noul", "choice", "score"])
@pytest.mark.parametrize("missing", [True, False])
def test_ask_requires_each_requested_answer_in_its_original_type(
    install_gateway: Callable[[dict[str, object]], JevClient],
    kind: str,
    missing: bool,
) -> None:
    answers: dict[str, object] = {"first": noul_answer(0.25)}
    if not missing:
        answers["second"] = choice_answer("yes", 0.9, {"yes": 0.9}) if kind == "noul" else noul_answer(0.9)
    install_gateway(answers)
    question: dict[str, object] = {"type": kind, "instructions": "Check the second item."}
    if kind == "choice":
        question["criteria"] = {"yes": "yes", "no": "no"}
    elif kind == "score":
        question["criteria"] = ["low", "high"]
    result = server.jev_ask("text", {
        "first": {"type": "noul", "instructions": "Check the first item."},
        "second": question,
    })
    assert result == {"ok": False, "status": 502, "error": "TypeSafe API response invalid"}


@pytest.mark.parametrize("probability", [-0.01, 1.01])
def test_raw_and_wrapped_noul_reject_invalid_probabilities(
    install_gateway: Callable[[dict[str, object]], JevClient],
    probability: float,
) -> None:
    install_gateway({"flag": noul_answer(probability)})
    expected = {"ok": False, "status": 502, "error": "TypeSafe API response invalid"}
    assert server.jev_ask("text", {"flag": {"type": "noul", "instructions": "Check the item."}}) == expected
    assert server.jev_check("text", {"flag": "Check the item."}) == expected


def test_ask_accepts_complete_mixed_answers_in_any_order(
    install_gateway: Callable[[dict[str, object]], JevClient],
) -> None:
    grade = {**score_answer(0.5, level_count=2), "legend": {"0": "low", "1": "high"}}
    install_gateway({"grade": grade, "flag": noul_answer(0.0)})
    result = server.jev_ask("text", {
        "flag": {"type": "noul", "instructions": "Check the item."},
        "grade": {"type": "score", "criteria": ["low", "high"]},
    })
    assert result["ok"] is True
    answers = as_object(result["answers"])
    assert list(answers) == ["flag", "grade"]
    assert as_object(answers["flag"])["noul"] == 0.0
    assert as_object(answers["grade"])["score"] == 0.5


def test_ask_rejects_probability_for_an_unsubmitted_option(
    install_gateway: Callable[[dict[str, object]], JevClient],
) -> None:
    install_gateway({"choice": choice_answer("yes", 0.8, {"yes": 0.8, "none": 0.2})})
    result = server.jev_ask("text", {"choice": {"type": "choice", "criteria": {"yes": "yes", "no": "no"}}})
    assert result == {"ok": False, "status": 502, "error": server.OUT_OF_OPTIONS_ERROR}


def test_match_rejects_probability_for_a_candidate_outside_the_current_window(
    install_gateway: Callable[[dict[str, object]], JevClient],
) -> None:
    gateway = install_gateway({
        "choice": choice_answer("0", 0.8, {"0": 0.8, "20": 0.2}),
        "exists": noul_answer(0.9),
    })
    candidates = {str(i): f"Candidate {i}" for i in range(21)}
    # No second request should be needed to detect this invalid response.
    with patch.object(gateway, "evaluate", wraps=gateway.evaluate) as evaluate:
        result = server.jev_match("query", candidates, window=20)
    assert evaluate.call_count == 1
    assert result == {"ok": False, "status": 502, "error": server.OUT_OF_OPTIONS_ERROR}


def test_score_rejects_provider_legend_outside_levels(
    install_gateway: Callable[[dict[str, object]], JevClient],
) -> None:
    hostile_answer = score_answer(1.0, level_count=2)
    legend = cast(dict[str, object], hostile_answer["legend"])
    legend["2"] = "unexpected"
    install_gateway({"score": hostile_answer})

    result = server.jev_score("text", ["low", "high"], "severity")

    assert result == {
        "ok": False,
        "status": 502,
        "error": "TypeSafe returned an answer outside the submitted options",
    }


@pytest.mark.parametrize("position", [-0.1, 2.1])
def test_score_and_ask_reject_positions_outside_the_rubric(
    install_gateway: Callable[[dict[str, object]], JevClient],
    position: float,
) -> None:
    levels = ["low", "medium", "high"]
    install_gateway({"score": score_answer(position, level_count=len(levels))})

    for result in (
        server.jev_score("text", levels, "severity"),
        server.jev_ask("text", {"score": {"type": "score", "criteria": levels}}),
    ):
        assert result == {"ok": False, "status": 502, "error": server.OUT_OF_OPTIONS_ERROR}


@pytest.mark.parametrize("field", ["legend", "probabilities"])
def test_ask_rejects_score_keys_outside_the_rubric(
    install_gateway: Callable[[dict[str, object]], JevClient],
    field: str,
) -> None:
    answer = score_answer(1.0, level_count=2)
    cast(dict[str, object], answer[field])["2"] = "extra" if field == "legend" else 0.0
    install_gateway({"severity": answer})

    result = server.jev_ask("text", {"severity": {"type": "score", "criteria": ["low", "high"]}})
    assert result == {"ok": False, "status": 502, "error": server.OUT_OF_OPTIONS_ERROR}


def call_registered_tool(name: str, arguments: dict[str, object]) -> Mapping[str, object]:
    result = asyncio.run(server.mcp.call_tool(name, arguments))
    assert isinstance(result, CallToolResult)
    return as_object(result.structured_content)


@pytest.mark.parametrize("tool", ["jev_score", "jev_ask"])
@pytest.mark.parametrize("matching", [False, True])
def test_registered_score_tools_check_reported_legend_values(
    install_gateway: Callable[[dict[str, object]], JevClient],
    tool: str,
    matching: bool,
) -> None:
    levels = ["ready", "delayed"]
    legend = {"0": "ready"} if matching else {"0": "delayed", "1": "ready"}
    score = {**score_answer(0.25, level_count=2), "legend": legend, "probabilities": {"0": 0.75}}
    install_gateway({"score": score})
    arguments: dict[str, object] = {"state": "The clay is dry."}
    if tool == "jev_score":
        arguments.update(levels=levels, question="Which stage is it in?")
    else:
        arguments["questions"] = {"score": {"type": "score", "criteria": levels}}

    result = call_registered_tool(tool, arguments)

    if not matching:
        assert result == {"ok": False, "status": 502, "error": server.OUT_OF_OPTIONS_ERROR}
        return
    answers = as_object(result["answers"])
    answer = answers if tool == "jev_score" else as_object(answers["score"])
    assert answer["legend"] == legend
    assert answer["probabilities"] == {"0": 0.75}
    assert answer["score"] == 0.25


@pytest.mark.parametrize(
    ("reported", "valid"),
    [
        ({"details": [True, 1.0], "grade": "low"}, True),
        ({"details": [1, 1], "grade": "low"}, False),
        ({"details": [1, True], "grade": "low"}, False),
        ({"details": [True, 1], "grade": "high"}, False),
    ],
)
def test_registered_ask_checks_structured_score_legend(
    install_gateway: Callable[[dict[str, object]], JevClient],
    reported: dict[str, object],
    valid: bool,
) -> None:
    level = {"grade": "low", "details": [True, 1]}
    install_gateway({"score": {**score_answer(0.5, level_count=2), "legend": {"0": reported}}})

    result = call_registered_tool("jev_ask", {
        "state": "An ordinary classroom sample.",
        "questions": {"score": {"type": "score", "criteria": [level, ["high"]]}},
    })

    if valid:
        assert as_object(as_object(result["answers"])["score"])["legend"] == {"0": reported}
    else:
        assert result == {"ok": False, "status": 502, "error": server.OUT_OF_OPTIONS_ERROR}


def test_score_and_ask_preserve_fractional_positions(
    install_gateway: Callable[[dict[str, object]], JevClient],
) -> None:
    levels = ["low", "medium", "high"]
    install_gateway({"score": score_answer(1.5, level_count=len(levels))})

    result = server.jev_score("text", levels, "severity")
    assert as_object(result["answers"])["normalized"] == pytest.approx(0.75)
    raw = server.jev_ask("text", {"score": {"type": "score", "criteria": levels}})
    assert as_object(as_object(raw["answers"])["score"])["score"] == pytest.approx(1.5)


def test_ask_rejects_provider_choice_outside_criteria(
    install_gateway: Callable[[dict[str, object]], JevClient],
) -> None:
    install_gateway({"choice": choice_answer("hostile", 0.9, {"hostile": 0.9})})

    result = server.jev_ask(
        "text",
        {"choice": {"type": "choice", "criteria": {"yes": "yes"}}},
    )

    assert result == {
        "ok": False,
        "status": 502,
        "error": "TypeSafe returned an answer outside the submitted options",
    }


def test_health_uses_first_served_model_name(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            json={
                "models": [
                    {"name": "jev-latest", "description": "Jev", "release_date": "2026-09-15"},
                    {"name": "jev-preview", "description": "Jev preview", "release_date": "2026-09-10"},
                ]
            },
        )

    sdk_client = TypeSafeClient(
        api_key="unit-test-key",
        retry=RetryPolicy(max_retries=0),
        transport=httpx2.MockTransport(handler),
    )
    gateway = JevClient(client=sdk_client, limiter=RequestLimiter(max_requests=1000))
    monkeypatch.setattr(server, "get_client", lambda: gateway)

    try:
        result = server.jev_health()
    finally:
        sdk_client.close()

    assert result["model"] == "jev-latest"
    models = as_object(result["answers"])["models"]
    assert models == [
        {"name": "jev-latest", "description": "Jev", "release_date": "2026-09-15"},
        {"name": "jev-preview", "description": "Jev preview", "release_date": "2026-09-10"},
    ]


@pytest.mark.parametrize(
    ("failure", "expected_status", "expected_error", "expected_retry_after"),
    [
        ("401", 401, "TypeSafe API request failed", None),
        ("403", 403, "TypeSafe API request failed", None),
        ("404", 404, "TypeSafe API request failed", None),
        ("422", 422, "TypeSafe API request failed", None),
        ("429", 429, "TypeSafe API request failed", None),
        ("429-retry", 429, "TypeSafe API request failed", 1250.0),
        ("500", 500, "TypeSafe API request failed", None),
        ("529", 529, "TypeSafe API request failed", None),
        ("connection", 503, "TypeSafe service unavailable", None),
        ("timeout", 504, "TypeSafe request timed out", None),
        ("malformed", 502, "TypeSafe API response invalid", None),
    ],
)
def test_sdk_failures_use_safe_status_and_error_mapping(
    failure: str,
    expected_status: int,
    expected_error: str,
    expected_retry_after: float | None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sentinel = f"ERROR_BODY_SENTINEL_{failure}"

    def handler(_request: httpx2.Request) -> httpx2.Response:
        if failure == "connection":
            raise httpx2.ConnectError(sentinel)
        if failure == "timeout":
            raise httpx2.ReadTimeout(sentinel)
        if failure == "malformed":
            return httpx2.Response(200, json={"model": sentinel})
        status = int(failure.split("-", maxsplit=1)[0])
        headers = {"retry-after-ms": "1250"} if failure == "429-retry" else {}
        return httpx2.Response(status, json={"message": sentinel}, headers=headers)

    sdk_client = TypeSafeClient(
        api_key="unit-test-key",
        retry=RetryPolicy(max_retries=0),
        transport=httpx2.MockTransport(handler),
    )
    gateway = JevClient(client=sdk_client, limiter=RequestLimiter(max_requests=1000))
    monkeypatch.setattr(server, "get_client", lambda: gateway)

    try:
        result = server.jev_classify("state", {"repair": "repair"})
    finally:
        sdk_client.close()

    assert result["ok"] is False
    assert result["status"] == expected_status
    assert result["error"] == expected_error
    assert result.get("retry_after_ms") == expected_retry_after
    assert sentinel not in json.dumps(result)


def test_response_boundary_ignores_unknown_sdk_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            json={
                "model": "jev-test",
                "usage": {"input_tokens": 1, "output_tokens": 0, "future_usage_field": "ignored"},
                "answers": {"choice": choice_answer("repair", 0.8, {"repair": 0.8})},
                "future_response_field": "ignored",
            },
        )

    sdk_client = TypeSafeClient(
        api_key="unit-test-key",
        retry=RetryPolicy(max_retries=0),
        transport=httpx2.MockTransport(handler),
    )
    gateway = JevClient(client=sdk_client, limiter=RequestLimiter(max_requests=1000))
    monkeypatch.setattr(server, "get_client", lambda: gateway)

    try:
        result = server.jev_classify("state", {"repair": "repair"})
    finally:
        sdk_client.close()

    assert result["ok"] is True


@pytest.mark.parametrize("names", [[], ["jev-latest", "  "]])
def test_health_rejects_unusable_model_list(monkeypatch: pytest.MonkeyPatch, names: list[str]) -> None:
    def handler(_request: httpx2.Request) -> httpx2.Response:
        models = [{"name": name, "description": "Jev", "release_date": "2026-09-15"} for name in names]
        return httpx2.Response(200, json={"models": models})

    sdk_client = TypeSafeClient(
        api_key="unit-test-key",
        retry=RetryPolicy(max_retries=0),
        transport=httpx2.MockTransport(handler),
    )
    gateway = JevClient(client=sdk_client, limiter=RequestLimiter(max_requests=1000))
    monkeypatch.setattr(server, "get_client", lambda: gateway)

    try:
        result = server.jev_health()
    finally:
        sdk_client.close()

    assert result == {"ok": False, "status": 502, "error": "TypeSafe API response invalid"}


def test_health_boundary_ignores_unknown_sdk_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            json={
                "models": [
                    {
                        "name": "jev-latest",
                        "description": "Jev",
                        "release_date": "2026-09-15",
                        "future_model_field": "ignored",
                    }
                ],
                "future_response_field": "ignored",
            },
        )

    sdk_client = TypeSafeClient(
        api_key="unit-test-key",
        retry=RetryPolicy(max_retries=0),
        transport=httpx2.MockTransport(handler),
    )
    gateway = JevClient(client=sdk_client, limiter=RequestLimiter(max_requests=1000))
    monkeypatch.setattr(server, "get_client", lambda: gateway)

    try:
        result = server.jev_health()
    finally:
        sdk_client.close()

    assert result["ok"] is True
    assert as_object(result["answers"])["models"] == [
        {"name": "jev-latest", "description": "Jev", "release_date": "2026-09-15"}
    ]


@pytest.mark.parametrize(
    ("configured", "listed"),
    [("jev-preview", False), ("jev-latest", True), ("JEV-LATEST", False), ("jev-beta", True)],
)
def test_health_reports_configured_model(monkeypatch: pytest.MonkeyPatch, configured: str, listed: bool) -> None:
    def handler(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            json={
                "models": [
                    {"name": "jev-latest", "description": "Jev", "release_date": "2026-09-15"},
                    {"name": "jev-beta", "description": "Beta", "release_date": "2026-09-14"},
                ]
            },
        )

    sdk_client = TypeSafeClient(
        api_key="unit-test-key",
        retry=RetryPolicy(max_retries=0),
        transport=httpx2.MockTransport(handler),
    )
    monkeypatch.setenv("JEV_MCP_MODEL", configured)
    gateway = JevClient(client=sdk_client, limiter=RequestLimiter(max_requests=1000))
    monkeypatch.setattr(server, "get_client", lambda: gateway)

    try:
        result = server.jev_health()
    finally:
        sdk_client.close()

    assert result["ok"] is True
    assert result["model"] == configured
    assert as_object(result["answers"])["configured_model_listed"] is listed


@pytest.mark.parametrize("blank", ["", " \t\n", "\u00a0"])
def test_match_rejects_blank_text_before_getting_a_gateway(blank: str) -> None:
    args = (
        (blank, {"item": "bearing inspection"}, "query"),
        ("bearing inspection", {"item": blank}, "candidates"),
    )
    with patch.object(server, "get_client") as gateway:
        for query, candidates, field in args:
            result = server.jev_match(query, candidates)
            assert result["ok"] is False
            assert result["status"] == 400
            assert field in json.dumps(result["details"])
    gateway.assert_not_called()


def test_match_preserves_nonblank_query_and_candidate_text(
    install_gateway: Callable[[dict[str, object]], JevClient],
) -> None:
    install_gateway({"choice": choice_answer("item", 0.99, {"item": 0.99}), "exists": noul_answer(0.99)})
    result = server.jev_match("   bearing inspection ", {"item": " bearing inspection\n"})
    assert result["ok"] is True
    assert as_object(result["answers"])["best_text"] == " bearing inspection\n"
    assert as_object(result["answers"])["band"] == "match"


def test_match_rejects_empty_candidates() -> None:
    result = server.jev_match("query", {})

    assert result["ok"] is False
    assert result["status"] == 400
    assert "candidate" in json.dumps(result)


def test_match_rejects_candidates_over_configured_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JEV_MCP_MATCH_MAX_CANDIDATES", "2")
    result = server.jev_match("query", {"one": "one", "two": "two", "three": "three"})

    assert result["ok"] is False
    assert result["status"] == 400
    assert "JEV_MCP_MATCH_MAX_CANDIDATES" in json.dumps(result)
    assert "three" not in json.dumps(result)


@pytest.mark.parametrize("window", [19, 255])
def test_match_rejects_window_outside_service_bounds(window: int) -> None:
    result = server.jev_match("query", {"one": "one"}, window=window)

    assert result["ok"] is False
    assert result["status"] == 400
    assert "window" in json.dumps(result)


def test_request_budget_covers_state_and_screen_text(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JEV_MCP_MAX_REQUEST_CHARS", "10")
    state_sentinel = "STATE_TOO_LARGE_SENTINEL"

    state_result = server.jev_score(state_sentinel, ["low", "high"], "question")
    text_result = server.jev_screen(state_sentinel)

    for result in (state_result, text_result):
        assert result["ok"] is False
        assert result["status"] == 400
        assert "JEV_MCP_MAX_REQUEST_CHARS" in json.dumps(result)
        assert state_sentinel not in json.dumps(result)


def test_request_budget_accepts_legacy_state_limit_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JEV_MCP_MAX_REQUEST_CHARS", raising=False)
    monkeypatch.setenv("JEV_MCP_MAX_STATE_CHARS", "10")

    result = server.jev_score("state", ["low", "high"], "question")

    assert result["ok"] is False
    assert result["status"] == 400
    assert "JEV_MCP_MAX_REQUEST_CHARS" in json.dumps(result)


def test_request_budget_covers_question_inputs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JEV_MCP_MAX_REQUEST_CHARS", "200")
    calls = (
        lambda: server.jev_ask(
            "state",
            {"q": {"type": "choice", "instructions": "x" * 500, "criteria": {"yes": "yes"}}},
        ),
        lambda: server.jev_classify("state", {"label": "x" * 500}, add_other=False),
        lambda: server.jev_score("state", ["x" * 500, "high"], "question"),
        lambda: server.jev_check("state", {"flag": "x" * 500}),
    )

    for call in calls:
        result = call()
        assert result["ok"] is False
        assert result["status"] == 400
        assert "JEV_MCP_MAX_REQUEST_CHARS" in json.dumps(result)


def test_request_budget_caps_large_label_descriptions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JEV_MCP_MAX_REQUEST_CHARS", raising=False)
    monkeypatch.delenv("JEV_MCP_MAX_STATE_CHARS", raising=False)
    description = "D" * 200_000
    labels = {f"label-{index}": description for index in range(254)}

    result = server.jev_classify("state", labels, add_other=False)

    assert result["ok"] is False
    assert result["status"] == 400
    assert "JEV_MCP_MAX_REQUEST_CHARS" in json.dumps(result)


def test_oversized_second_window_costs_no_evaluations(
    install_gateway: Callable[[dict[str, object]], JevClient],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The full input fits, but each candidate also appears in the Choice criteria.
    monkeypatch.setenv("JEV_MCP_MAX_REQUEST_CHARS", "5000")
    candidates = {str(i): "small" for i in range(20)}
    candidates["last"] = "SYNTHETIC" * 400
    gateway = install_gateway({"choice": choice_answer("none", 1.0, {"none": 1.0}), "exists": noul_answer(0.0)})
    with patch.object(gateway, "evaluate", wraps=gateway.evaluate) as evaluate:
        result = server.jev_match("query", candidates, window=20)
    assert result["status"] == 400
    evaluate.assert_not_called()
    assert "SYNTHETIC" not in json.dumps(result)


def test_match_request_budget_caps_large_candidates(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JEV_MCP_MAX_REQUEST_CHARS", raising=False)
    monkeypatch.delenv("JEV_MCP_MAX_STATE_CHARS", raising=False)
    description = "C" * 200_000
    candidates = {f"candidate-{index}": description for index in range(60)}

    result = server.jev_match("query", candidates)

    assert result["ok"] is False
    assert result["status"] == 400
    assert "JEV_MCP_MAX_REQUEST_CHARS" in json.dumps(result)


def test_validation_details_are_bounded() -> None:
    malformed_questions: dict[str, dict[str, object]] = {}
    for index in range(12):
        malformed_questions[str(index)] = {"type": "unsupported", "criteria": {}}
    result = server.jev_ask("state", malformed_questions)

    details = result["details"]
    assert isinstance(details, list)
    assert len(details) <= 10
    for detail in cast(list[object], details):
        detail_object = as_object(detail)
        assert isinstance(detail_object["msg"], str)
        assert len(detail_object["msg"]) <= 160


def test_validation_locations_are_bounded() -> None:
    huge_question_name = "Q" * 300_000
    result = server.jev_ask("state", {huge_question_name: {"type": "unsupported"}})

    assert result["ok"] is False
    assert len(json.dumps(result)) < 4_096
    details = result["details"]
    assert isinstance(details, list)
    for detail in cast(list[object], details):
        loc = as_object(detail)["loc"]
        assert isinstance(loc, list)
        assert all(isinstance(part, str) and len(part) <= 64 for part in cast(list[object], loc))


def test_raw_choice_rejects_256_options() -> None:
    malformed_questions = {"choice": {"type": "choice", "criteria": {str(index): "x" for index in range(256)}}}
    typed_questions = cast(dict[str, dict[str, object]], malformed_questions)
    result = server.jev_ask("state", typed_questions)

    assert result["ok"] is False
    assert result["status"] == 400
    details = result["details"]
    assert isinstance(details, list)
    assert set(as_object(details[0])) == {"loc", "msg"}


def test_score_rejects_one_level() -> None:
    result = server.jev_score("state", ["only"], "question")

    assert result["ok"] is False
    assert result["status"] == 400
    details = result["details"]
    assert isinstance(details, list)
    assert set(as_object(details[0])) == {"loc", "msg"}


def test_validation_models_reject_invalid_shapes() -> None:
    with pytest.raises(ValidationError):
        AskInput.model_validate({"state": "state", "questions": {"q": {"type": "score", "criteria": ["one"]}}})
    with pytest.raises(ValidationError):
        ScoreInput.model_validate({"state": "state", "levels": ["one"], "question": "question"})


def test_validation_failure_has_no_input_echo() -> None:
    sentinel = "VALIDATION_INPUT_SENTINEL_7b2f"
    result = server.jev_score(sentinel, ["only"], "QUESTION_SENTINEL")

    assert result["ok"] is False
    details = result["details"]
    assert isinstance(details, list)
    assert set(as_object(details[0])) == {"loc", "msg"}
    assert sentinel not in json.dumps(result)
    assert "QUESTION_SENTINEL" not in json.dumps(result)


def test_state_text_never_enters_logs(caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch) -> None:
    state_text = "UNIQUE_STATE_SHOULD_NEVER_APPEAR_IN_LOGS_7b2f"

    def handler(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(500, json={"message": "server failed"})

    sdk_client = TypeSafeClient(
        api_key="unit-test-key",
        retry=RetryPolicy(max_retries=0),
        transport=httpx2.MockTransport(handler),
    )
    gateway = JevClient(client=sdk_client, limiter=RequestLimiter(max_requests=1000))
    monkeypatch.setattr(server, "get_client", lambda: gateway)
    caplog.set_level(logging.DEBUG)

    try:
        result = server.jev_classify(state_text, {"repair": "repair"})
    finally:
        sdk_client.close()

    assert result["ok"] is False
    assert state_text not in "\n".join(record.getMessage() for record in caplog.records)


@pytest.mark.parametrize("invalid_round", [1, 2])
@pytest.mark.parametrize("bad_choice", [noul_answer(0.5), choice_answer("unknown", 0.8, {"unknown": 0.8})])
def test_ensemble_stops_at_first_invalid_response(
    invalid_round: int, bad_choice: dict[str, object], monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    def handler(_request: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        if calls > invalid_round:
            return httpx2.Response(429)
        choice = bad_choice if calls == invalid_round else choice_answer("a", 0.9, {"a": 0.9})
        return httpx2.Response(
            200,
            json={
                "model": "jev-test",
                "usage": {"input_tokens": 10, "output_tokens": 0},
                "answers": {"choice": choice},
            },
        )

    sdk_client = TypeSafeClient(
        api_key="unit-test-key",
        retry=RetryPolicy(max_retries=0),
        transport=httpx2.MockTransport(handler),
    )
    gateway = JevClient(client=sdk_client, limiter=RequestLimiter(max_requests=1000))
    monkeypatch.setattr(server, "get_client", lambda: gateway)
    try:
        result = server.jev_classify("text", {"a": "first", "b": "second"}, ensemble=True)
    finally:
        sdk_client.close()

    assert calls == invalid_round
    assert result["status"] == 502


def classify_with_second_usage(
    monkeypatch: pytest.MonkeyPatch, second_usage: dict[str, int | None]
) -> Mapping[str, object]:
    calls = 0

    def handler(_request: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        usage = {"input_tokens": 100, "output_tokens": 10} if calls == 1 else second_usage
        return httpx2.Response(
            200,
            json={
                "model": "jev-test",
                "usage": usage,
                "answers": {"choice": choice_answer("repair", 0.9, {"repair": 0.9, "inspect": 0.1})},
            },
        )

    sdk_client = TypeSafeClient(
        api_key="unit-test-key",
        retry=RetryPolicy(max_retries=0),
        transport=httpx2.MockTransport(handler),
    )
    try:
        gateway = JevClient(client=sdk_client, limiter=RequestLimiter(max_requests=1000))
        monkeypatch.setattr(server, "get_client", lambda: gateway)
        result = server.jev_classify("repair", {"repair": "repair", "inspect": "inspect"}, ensemble=True)
    finally:
        sdk_client.close()

    assert calls == 2
    return result


@pytest.mark.parametrize("counter", ["input_tokens", "output_tokens"])
def test_negative_token_count_never_offsets_ensemble_usage(
    monkeypatch: pytest.MonkeyPatch, counter: str
) -> None:
    usage: dict[str, int | None] = {"input_tokens": 100, "output_tokens": 10}
    usage[counter] = -5
    result = classify_with_second_usage(monkeypatch, usage)
    assert result == {"ok": False, "status": 502, "error": "TypeSafe API response invalid"}


@pytest.mark.parametrize(
    ("second", "inputs", "outputs"),
    [
        ({"output_tokens": 2}, None, 12),
        ({"input_tokens": 50, "output_tokens": None}, 150, None),
        ({"input_tokens": 0, "output_tokens": 0}, 100, 10),
        ({}, None, None),
    ],
)
def test_ensemble_does_not_present_partial_usage_as_total(
    monkeypatch: pytest.MonkeyPatch, second: dict[str, int | None], inputs: int | None, outputs: int | None
) -> None:
    monkeypatch.setenv("JEV_MCP_PRICE_PER_MTOK", "1")
    result = classify_with_second_usage(monkeypatch, second)
    assert result["ok"] is True
    assert as_object(result["usage"]) == {
        "input_tokens": inputs,
        "output_tokens": outputs,
        "est_cost_usd": None if inputs is None else pytest.approx(inputs / 1_000_000),
    }


@pytest.mark.parametrize("price", ["$0.10", "-1", "NaN", "inf", "1e500"])
def test_invalid_price_does_not_substitute_default_cost(monkeypatch: pytest.MonkeyPatch, price: str) -> None:
    monkeypatch.setenv("JEV_MCP_PRICE_PER_MTOK", price)
    result = classify_with_second_usage(monkeypatch, {"input_tokens": 50, "output_tokens": 2})
    assert result["ok"] is True
    assert as_object(result["usage"]) == {"input_tokens": 150, "output_tokens": 12, "est_cost_usd": None}


@pytest.mark.parametrize(("price", "cost"), [("   ", 0.0000063), ("0", 0.0), (" 0.10 ", 0.000015), ("1e308", 1.5e304)])
def test_ensemble_price_override(monkeypatch: pytest.MonkeyPatch, price: str, cost: float) -> None:
    monkeypatch.setenv("JEV_MCP_PRICE_PER_MTOK", price)
    result = classify_with_second_usage(monkeypatch, {"input_tokens": 50, "output_tokens": 2})
    assert as_object(result["usage"])["est_cost_usd"] == pytest.approx(cost)


def test_unrepresentable_estimate_preserves_usage(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JEV_MCP_PRICE_PER_MTOK", "1e308")
    result = classify_with_second_usage(monkeypatch, {"input_tokens": 2_000_000, "output_tokens": 2})
    assert result["ok"] is True
    assert as_object(result["usage"]) == {"input_tokens": 2_000_100, "output_tokens": 12, "est_cost_usd": None}


@pytest.mark.parametrize(
    ("tool", "changed_call", "reported_model"),
    [
        ("classify", 1, ""),
        ("ensemble", 1, " \t"),
        ("match", 1, "\u2003"),
        ("ensemble", 2, "jev-new"),
        ("match", 2, "jev-new"),
        ("match", 3, "jev-new"),
    ],
)
def test_blank_or_changed_model_stops_judgment(
    monkeypatch: pytest.MonkeyPatch, tool: str, changed_call: int, reported_model: str
) -> None:
    calls = 0

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        body = as_object(json.loads(request.content))
        selected = "repair"
        if tool == "match":
            selected = next(iter(as_object(as_object(body["state"])["candidates"])))
        answers = {"choice": choice_answer(selected, 0.95, {selected: 0.95})}
        if "exists" in as_object(body["questions"]):
            answers["exists"] = noul_answer(0.95)
        return httpx2.Response(
            200,
            json={
                "model": reported_model if calls >= changed_call else "jev-old",
                "usage": {"input_tokens": 10, "output_tokens": 0},
                "answers": answers,
            },
        )

    sdk_client = TypeSafeClient(
        api_key="unit-test-key",
        retry=RetryPolicy(max_retries=0),
        transport=httpx2.MockTransport(handler),
    )
    gateway = JevClient(client=sdk_client, limiter=RequestLimiter(max_requests=1000))
    monkeypatch.setattr(server, "get_client", lambda: gateway)
    try:
        if tool in ("classify", "ensemble"):
            result = server.jev_classify(
                "repair", {"repair": "repair", "inspect": "inspect"}, ensemble=tool == "ensemble"
            )
        else:
            result = server.jev_match("repair", {str(i): f"item {i}" for i in range(201)})
    finally:
        sdk_client.close()

    assert result == {"ok": False, "status": 502, "error": "TypeSafe API response invalid"}
    assert calls == changed_call


@pytest.mark.parametrize(("exists", "band"), [(0.29, "none"), (0.30, "review"), (0.95, "review")])
def test_match_keeps_review_signal_when_all_finalist_groups_abstain(
    monkeypatch: pytest.MonkeyPatch, exists: float, band: str
) -> None:
    # 255 window winners exceed the 254-candidate limit for a single final choice.
    monkeypatch.setenv("JEV_MCP_MATCH_MAX_CANDIDATES", "5100")
    groups: list[int] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        body = as_object(json.loads(request.content))
        candidates = as_object(as_object(body["state"])["candidates"])
        initial = "exists" in as_object(body["questions"])
        selected = next(iter(candidates)) if initial else "none"
        answers = {"choice": choice_answer(selected, 0.95, {selected: 0.95})}
        if initial:
            answers["exists"] = noul_answer(exists if "0" in candidates else 0.0)
        else:
            groups.append(len(candidates))
        return httpx2.Response(
            200, json={"model": "jev-test", "usage": {"input_tokens": 1, "output_tokens": 0}, "answers": answers}
        )

    sdk_client = TypeSafeClient(api_key="unit-test-key", transport=httpx2.MockTransport(handler))
    try:
        gateway = JevClient(client=sdk_client, limiter=RequestLimiter(max_requests=1000))
        monkeypatch.setattr(server, "get_client", lambda: gateway)
        result = server.jev_match("query", {str(i): "item" for i in range(5100)}, window=20)
    finally:
        sdk_client.close()

    assert groups == [254, 1]
    assert as_object(result["usage"])["input_tokens"] == 257
    answers = as_object(result["answers"])
    assert answers["best_id"] is None
    assert answers["best_window_index"] is None
    assert answers["best_window_confidence"] is None
    assert answers["abstain_probability"] is None
    assert answers["exists"] == exists
    assert answers["band"] == band


@pytest.mark.parametrize("blank", ["", " \t\n"])
def test_blank_rubric_levels_fail_before_provider(
    install_gateway: Callable[[dict[str, object]], JevClient],
    blank: str,
) -> None:
    gateway = install_gateway({"score": score_answer(1, level_count=3)})
    levels = ["low", blank, "high"]
    with patch.object(gateway, "evaluate", wraps=gateway.evaluate) as evaluate:
        direct = server.jev_score("text", levels, "Severity?")
        batch = server.jev_ask("text", {"score": {"type": "score", "criteria": levels}})
        for result in (direct, batch):
            assert result.get("status") == 400, result
        evaluate.assert_not_called()


def test_structured_score_criteria_remain_valid(
    install_gateway: Callable[[dict[str, object]], JevClient],
) -> None:
    criteria = [{"label": "low"}, "high"]
    score = {**score_answer(1, level_count=2), "legend": {"0": criteria[0], "1": criteria[1]}}
    install_gateway({"score": score})
    result = server.jev_ask("text", {"score": {"type": "score", "criteria": criteria}})
    assert result["ok"] is True
