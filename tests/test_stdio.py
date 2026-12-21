"""Regression tests for validation and registration at the MCP stdio boundary."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import cast

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.types import CallToolResult, TextContent

from jev_mcp.questions import CLASSIFY_OTHER_DESCRIPTION

REPO_ROOT = Path(__file__).resolve().parents[1]
# Keep the concrete ClientSession in these tests. Its context-manager return
# annotation varies with the SDK and the configured Python type target.
PUBLIC_TOOLS = {"jev_ask", "jev_classify", "jev_score", "jev_check", "jev_match", "jev_screen", "jev_health"}


def _as_object(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise AssertionError("expected a JSON object")
    return cast(dict[str, object], value)


def _as_object_list(value: object) -> list[object]:
    if not isinstance(value, list):
        raise AssertionError("expected a list")
    return cast(list[object], value)


def _server_parameters(environment: dict[str, str]) -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "jev_mcp"],
        cwd=str(REPO_ROOT),
        env=environment,
    )


def _text_result(result: CallToolResult) -> str:
    text_blocks = [block.text for block in result.content if isinstance(block, TextContent)]
    assert len(text_blocks) == 1
    return text_blocks[0]


async def _assert_invalid_inputs_are_safe() -> None:
    environment = dict(os.environ)
    environment["TYPESAFE_API_KEY"] = "dummy"
    cases: list[tuple[str, dict[str, object], tuple[str, ...]]] = [
        (
            "jev_ask",
            {
                "state": "900000001",
                "questions": {
                    "choice": {
                        "type": "choice",
                        "criteria": {str(index): "CHOICE_INPUT_SENTINEL_256" for index in range(256)},
                    }
                },
            },
            ("900000001", "CHOICE_INPUT_SENTINEL_256"),
        ),
        (
            "jev_ask",
            {
                "state": 900000002,
                "questions": {
                    "choice": {"type": "choice", "criteria": {"yes": "yes"}},
                },
            },
            ("900000002",),
        ),
        (
            "jev_classify",
            {
                "state": "CLASSIFY_STATE_INPUT_SENTINEL",
                "labels": {str(index): "label" for index in range(256)},
            },
            ("CLASSIFY_STATE_INPUT_SENTINEL",),
        ),
        (
            "jev_classify",
            {"state": 900000003, "labels": {"one": "one"}},
            ("900000003",),
        ),
        (
            "jev_classify",
            {"state": "state", "labels": {"one": 900000004}},
            ("900000004",),
        ),
        (
            "jev_score",
            {
                "state": "SCORE_STATE_INPUT_SENTINEL",
                "levels": ["only"],
                "question": "SCORE_QUESTION_INPUT_SENTINEL",
            },
            ("SCORE_STATE_INPUT_SENTINEL", "SCORE_QUESTION_INPUT_SENTINEL"),
        ),
        (
            "jev_score",
            {"state": 900000005, "levels": ["low", "high"], "question": "question"},
            ("900000005",),
        ),
        (
            "jev_check",
            {"state": 900000006, "propositions": {"flags": "flag"}},
            ("900000006",),
        ),
        (
            "jev_check",
            {"state": "state", "propositions": {"flags": 900000007}},
            ("900000007",),
        ),
        (
            "jev_match",
            {"query": "query", "candidates": {"candidate": 900000009}},
            ("900000009",),
        ),
        (
            "jev_screen",
            {"text": 900000008},
            ("900000008",),
        ),
    ]

    async with stdio_client(_server_parameters(environment)) as (read_stream, write_stream):
        session = ClientSession(read_stream, write_stream)
        async with session:
            await session.initialize()
            for name, arguments, forbidden_values in cases:
                result = await session.call_tool(name, arguments)
                assert isinstance(result, CallToolResult)
                assert result.is_error is False
                envelope = _as_object(json.loads(_text_result(result)))
                assert envelope["ok"] is False
                assert envelope["status"] == 400
                assert envelope["error"] == "invalid tool input"
                details = envelope["details"]
                assert isinstance(details, list)
                assert set(_as_object(cast(object, details[0]))) == {"loc", "msg"}
                response_text = _text_result(result)
                for forbidden_value in forbidden_values:
                    assert forbidden_value not in response_text


async def _assert_missing_key_and_tool_list() -> None:
    environment = dict(os.environ)
    environment.pop("TYPESAFE_API_KEY", None)

    async with stdio_client(_server_parameters(environment)) as (read_stream, write_stream):
        session = ClientSession(read_stream, write_stream)
        async with session:
            await session.initialize()
            listed = await session.list_tools()
            assert {tool.name for tool in listed.tools} == PUBLIC_TOOLS

            result = await session.call_tool(
                "jev_classify",
                {"state": "state", "labels": {"one": "one"}},
            )
            assert isinstance(result, CallToolResult)
            assert result.is_error is False
            assert _as_object(json.loads(_text_result(result))) == {
                "ok": False,
                "status": 401,
                "error": "TYPESAFE_API_KEY is not set",
            }
            assert "TYPESAFE_API_KEY is not set" in json.loads(_text_result(result))["error"]

            # Invalid ensembles should fail before even asking for a provider key.
            for label, add_other in (("one", False), ("other", True)):
                invalid = await session.call_tool(
                    "jev_classify",
                    {"state": "state", "labels": {label: "only option"}, "add_other": add_other, "ensemble": True},
                )
                assert isinstance(invalid, CallToolResult)
                assert invalid.is_error is False
                envelope = _as_object(json.loads(_text_result(invalid)))
                assert envelope["status"] == 400
                assert "ensemble requires at least two labels" in str(envelope["details"])

            # Unmatchable text fails at the stdio input boundary with no key.
            for query, description, field in ((" \t", "item", "query"), ("query", "\u00a0", "candidates")):
                invalid = await session.call_tool("jev_match", {"query": query, "candidates": {"item": description}})
                assert invalid.is_error is False
                envelope = _as_object(json.loads(_text_result(invalid)))
                assert envelope["status"] == 400
                assert field in str(envelope["details"])


async def _assert_ask_schema_publishes_question_union() -> None:
    environment = dict(os.environ)
    environment.pop("TYPESAFE_API_KEY", None)

    async with stdio_client(_server_parameters(environment)) as (read_stream, write_stream):
        session = ClientSession(read_stream, write_stream)
        async with session:
            await session.initialize()
            listed = await session.list_tools()
            ask_tool = next(tool for tool in listed.tools if tool.name == "jev_ask")
            properties = _as_object(ask_tool.input_schema["properties"])
            questions_schema = _as_object(properties["questions"])
            question_schema = _as_object(questions_schema["additionalProperties"])
            assert question_schema["discriminator"] == {"propertyName": "type"}
            variants = _as_object_list(question_schema["oneOf"])
            assert {_as_object(variant)["title"] for variant in variants} == {
                "AskChoiceQuestion",
                "AskNoulQuestion",
                "AskScoreQuestion",
            }
            noul = next(item for item in map(_as_object, variants) if item["title"] == "AskNoulQuestion")
            assert "instructions or a described true/false outcome" in str(noul["description"])


def test_invalid_tool_inputs_through_stdio_use_safe_envelopes() -> None:
    asyncio.run(_assert_invalid_inputs_are_safe())


def test_missing_key_still_lists_tools_and_returns_401() -> None:
    asyncio.run(_assert_missing_key_and_tool_list())


def test_ask_schema_publishes_discriminated_question_shapes() -> None:
    asyncio.run(_assert_ask_schema_publishes_question_union())


def test_match_window_preflight_through_stdio() -> None:
    async def check() -> None:
        environment = dict(os.environ)
        environment.pop("TYPESAFE_API_KEY", None)
        environment["JEV_MCP_MAX_REQUEST_CHARS"] = "5000"
        candidates = {str(i): "small" for i in range(20)}
        candidates["last"] = "SYNTHETIC" * 400
        async with stdio_client(_server_parameters(environment)) as (read_stream, write_stream):
            session = ClientSession(read_stream, write_stream)
            async with session:
                await session.initialize()
                result = await session.call_tool(
                    "jev_match", {"query": "query", "candidates": candidates, "window": 20}
                )
                assert isinstance(result, CallToolResult)
                assert result.is_error is False
                envelope = _as_object(json.loads(_text_result(result)))
                assert envelope["status"] == 400
                detail = _as_object(_as_object_list(envelope["details"])[0])
                assert detail["loc"] == ["request", "window", "2"]
                assert "SYNTHETIC" not in _text_result(result)

    asyncio.run(check())


def test_zero_match_deadline_reports_preflight_over_stdio() -> None:
    async def check() -> None:
        environment = dict(os.environ)
        environment.pop("TYPESAFE_API_KEY", None)
        environment["JEV_MCP_MATCH_DEADLINE_S"] = "0"
        async with stdio_client(_server_parameters(environment)) as (read_stream, write_stream):
            session = ClientSession(read_stream, write_stream)
            async with session:
                await session.initialize()
                result = await session.call_tool("jev_match", {"query": "query", "candidates": {"one": "item"}})
                assert result.is_error is False
                assert _as_object(json.loads(_text_result(result))) == {
                    "ok": False,
                    "status": 504,
                    "error": "match deadline exceeded",
                    "phase": "preflight",
                    "windows_completed": 0,
                    "windows_total": 1,
                }

    asyncio.run(check())


def test_match_band_uses_winners_window_not_aggregate_exists_over_stdio() -> None:
    async def check() -> None:
        environment = dict(os.environ)
        environment.pop("TYPESAFE_API_KEY", None)
        # Use the real stdio entry point and intercept every SDK call in memory.
        launch = """
import json
import httpx2
from typesafe_sdk import RetryPolicy, TypeSafeClient
from jev_mcp import server
from jev_mcp.__main__ import main
from jev_mcp.client import JevClient

def transport(request):
    body = json.loads(request.content)
    ids = list(body["state"]["candidates"])
    initial = "exists" in body["questions"]
    if initial and ids[0] == "item-0":
        label, confidence, exists = "none", 0.90, 0.95
    elif initial and ids == ["item-20"]:
        label, confidence, exists = "item-20", 0.60, 0.42
    elif not initial and ids == ["item-20"]:
        label, confidence = "item-20", 0.98
    else:
        raise AssertionError("unexpected offline request")
    parts = {"choice": {"type": "choice", "choice": label,
                        "probabilities": {label: confidence}, "confidence": confidence}}
    if initial:
        parts["exists"] = {"type": "noul", "noul": exists}
    return httpx2.Response(200, json={"model": "synthetic", "answers": parts,
                                     "usage": {"input_tokens": 1, "output_tokens": 0}})

sdk = TypeSafeClient(api_key="synthetic-local-key", retry=RetryPolicy(max_retries=0),
                     transport=httpx2.MockTransport(transport))
server.get_client = lambda: JevClient(client=sdk)
try:
    main()
finally:
    sdk.close()
"""
        parameters = StdioServerParameters(command=sys.executable, args=["-c", launch],
                                           cwd=str(REPO_ROOT), env=environment)
        async with stdio_client(parameters) as (read_stream, write_stream):
            session = ClientSession(read_stream, write_stream)
            async with session:
                await session.initialize()
                result = await session.call_tool("jev_match", {
                    "query": "the final candidate", "window": 20,
                    "candidates": {f"item-{i}": f"Candidate {i}" for i in range(21)},
                })
                assert result.is_error is False
                envelope = _as_object(json.loads(_text_result(result)))
                assert envelope["ok"] is True
                answers = _as_object(envelope["answers"])
                assert answers["exists"] == 0.95
                assert answers["best_id"] == "item-20"
                assert answers["best_window_index"] == 1
                assert answers["best_window_exists"] == 0.42
                assert answers["confidence"] == 0.98
                assert answers["band"] == "review"
                assert _as_object(envelope["usage"])["input_tokens"] == 3

    asyncio.run(check())


def test_automatic_classification_fallback_requires_review_over_stdio() -> None:
    async def check() -> None:
        environment = dict(os.environ)
        environment.pop("TYPESAFE_API_KEY", None)
        launch = """
import json
import socket
import sys
import httpx2
from typesafe_sdk import RetryPolicy, TypeSafeClient
from jev_mcp import server
from jev_mcp.__main__ import main
from jev_mcp.client import JevClient

def no_network(event, args):
    # asyncio uses a self-pipe; Windows can implement it over loopback.
    if event == "socket.__new__" and sys.platform != "win32" and args[1] != socket.AF_UNIX:
        raise AssertionError("only the local asyncio socketpair is permitted")
    if event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"):
        raise AssertionError("DNS not permitted")
    if event in ("socket.connect", "socket.sendto"):
        address = args[1]
        if not isinstance(address, tuple) or address[0] not in ("127.0.0.1", "::1"):
            raise AssertionError("external network not permitted")
sys.addaudithook(no_network)

def transport(request):
    body = json.loads(request.content)
    label = {"ordinary": "repair", "case-sensitive": "Other", "space-sensitive": " other "}.get(body["state"], "other")
    return httpx2.Response(200, json={
        "model": "synthetic", "usage": {"input_tokens": 1, "output_tokens": 0},
        "answers": {"choice": {"type": "choice", "choice": label, "confidence": 0.98,
                               "probabilities": {label: 0.98}}}
    })
sdk = TypeSafeClient(api_key="synthetic-local-key", retry=RetryPolicy(max_retries=0),
                     transport=httpx2.MockTransport(transport))
server.get_client = lambda: JevClient(client=sdk)
try:
    main()
finally:
    sdk.close()
"""
        parameters = StdioServerParameters(command=sys.executable, args=["-c", launch],
                                           cwd=str(REPO_ROOT), env=environment)
        async with stdio_client(parameters) as (read_stream, write_stream):
            session = ClientSession(read_stream, write_stream)
            async with session:
                await session.initialize()
                for ensemble in (False, True):
                    for state, labels, label, band in (
                        ("no submitted label fits", {"repair": "repairs"}, "other", "review"),
                        ("caller-owned", {"repair": "repairs", "other": CLASSIFY_OTHER_DESCRIPTION}, "other", "act"),
                        ("case-sensitive", {"repair": "repairs", "Other": "approved queue"}, "Other", "act"),
                        ("space-sensitive", {"repair": "repairs", " other ": "approved queue"}, " other ", "act"),
                        ("ordinary", {"repair": "repairs"}, "repair", "act"),
                    ):
                        response = await session.call_tool("jev_classify", {
                            "state": state, "labels": labels, "ensemble": ensemble,
                        })
                        assert response.is_error is False
                        envelope = _as_object(json.loads(_text_result(response)))
                        assert envelope["ok"] is True
                        assert response.structured_content == envelope
                        answer = _as_object(envelope["answers"])
                        assert (answer["choice"], answer["band"], answer["confidence"]) == (label, band, 0.98)
                        assert answer["probabilities"] == {label: 0.98}
                        if band == "review":
                            assert answer["band_reason"] == "automatic_other"
                        else:
                            assert "band_reason" not in answer
                        if ensemble:
                            assert answer["agreement"] is True and answer["alternate_choice"] == label

    asyncio.run(check())


def test_choice_receipt_rejects_a_reported_winner_below_an_alternative() -> None:
    async def check() -> None:
        environment = dict(os.environ)
        environment.pop("TYPESAFE_API_KEY", None)
        launch = """
import json
import socket
import sys
import httpx2
from typesafe_sdk import RetryPolicy, TypeSafeClient
from jev_mcp import server
from jev_mcp.__main__ import main
from jev_mcp.client import JevClient

def no_network(event, args):
    if event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"):
        raise AssertionError("DNS not permitted")
    if event in ("socket.connect", "socket.sendto"):
        address = args[1]
        if (sys.platform != "win32" or not isinstance(address, tuple)
                or address[0] not in ("127.0.0.1", "::1")):
            raise AssertionError("network not permitted")
sys.addaudithook(no_network)

def transport(request):
    assert request.url.host == "jev-offline.invalid"
    body = json.loads(request.content)
    state = body["state"]
    scenario = state if isinstance(state, str) else state["query"]
    probabilities = {"hold": 0.9, "route": 0.1}
    if scenario == "tied":
        probabilities = {"hold": 0.5, "route": 0.5}
    elif scenario == "sparse":
        probabilities = {"hold": 0.3}
    has_exists = "exists" in body["questions"]
    selected = "route"
    if scenario == "contradiction only at finalist":
        ids = list(state["candidates"])
        selected = ids[0]
        # Window replies are internally sound; only the final comparison disagrees.
        probabilities = {selected: 0.98} if has_exists else {selected: 0.1, ids[1]: 0.9}
    answers = {"choice": {"type": "choice", "choice": selected,
                          "confidence": 0.98, "probabilities": probabilities}}
    if has_exists:
        answers["exists"] = {"type": "noul", "noul": 0.95}
    return httpx2.Response(200, json={"model": "fictional", "answers": answers,
                                     "usage": {"input_tokens": 1, "output_tokens": 0}})

with httpx2.Client(transport=httpx2.MockTransport(transport), trust_env=False) as http, TypeSafeClient(
        api_key="fictional-only", base_url="https://jev-offline.invalid",
        retry=RetryPolicy(max_retries=0), http_client=http) as sdk:
    gateway = JevClient(client=sdk)
    server.get_client = lambda: gateway
    main()
"""
        parameters = StdioServerParameters(command=sys.executable, args=["-c", launch],
                                           cwd=str(REPO_ROOT), env=environment)
        labels = {"hold": "Send to review", "route": "Send to normal queue"}
        async with stdio_client(parameters) as (read_stream, write_stream):
            session = ClientSession(read_stream, write_stream)
            async with session:
                await session.initialize()
                cases: list[tuple[str, dict[str, object]]] = [
                    ("jev_classify", {"state": "contradiction", "labels": labels, "add_other": False}),
                    ("jev_ask", {"state": "contradiction",
                                 "questions": {"choice": {"type": "choice", "criteria": labels}}}),
                    ("jev_match", {"query": "contradiction", "candidates": labels}),
                    ("jev_match", {"query": "contradiction only at finalist", "window": 20,
                                   "candidates": {f"item-{i}": f"Item {i}" for i in range(21)}}),
                ]
                for tool, args in cases:
                    result = await session.call_tool(tool, args)
                    assert result.is_error is False
                    assert result.structured_content == json.loads(_text_result(result))
                    assert result.structured_content == {
                        "ok": False, "status": 502, "error": "TypeSafe API response invalid",
                    }
                for scenario, expected in (("tied", {"hold": 0.5, "route": 0.5}), ("sparse", {"hold": 0.3})):
                    result = await session.call_tool(
                        "jev_classify", {"state": scenario, "labels": labels, "add_other": False},
                    )
                    envelope = _as_object(result.structured_content)
                    assert envelope["ok"] is True
                    answer = _as_object(envelope["answers"])
                    assert answer["choice"] == "route"
                    assert answer["probabilities"] == expected

    asyncio.run(check())


def test_match_distinguishes_window_abstention_from_actual_final_choice() -> None:
    async def check() -> None:
        environment = dict(os.environ)
        environment.pop("TYPESAFE_API_KEY", None)
        launch = """
import json
import socket
import sys
import httpx2
from typesafe_sdk import RetryPolicy, TypeSafeClient
from jev_mcp import server
from jev_mcp.__main__ import main
from jev_mcp.client import JevClient

def no_network(event, args):
    if event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"):
        raise AssertionError("DNS not permitted")
    if event in ("socket.connect", "socket.sendto"):
        address = args[1]
        if (sys.platform != "win32" or not isinstance(address, tuple)
                or address[0] not in ("127.0.0.1", "::1")):
            raise AssertionError("network not permitted")
sys.addaudithook(no_network)

def transport(request):
    assert request.url.host == "jev-offline.invalid"
    body = json.loads(request.content)
    state = body["state"]
    ids = list(state["candidates"])
    first, second = ids[0], ids[-1]
    initial = "exists" in body["questions"]
    select_finalists = state["query"] == "final choice abstains"
    selected = first if select_finalists and initial else "none"
    confidence = 0.8 if selected != "none" else (0.7 if initial else 0.85)
    probabilities = {selected: confidence}
    if selected == "none":
        probabilities[second] = round(1 - confidence, 2)
    answers = {"choice": {"type": "choice", "choice": selected,
                          "confidence": confidence, "probabilities": probabilities}}
    if initial:
        answers["exists"] = {"type": "noul", "noul": 0.35 if first == "item-0" else 0.95}
    elif not select_finalists:
        raise AssertionError("no final request without finalists")
    return httpx2.Response(200, json={"model": "fictional", "answers": answers,
                                     "usage": {"input_tokens": 1, "output_tokens": 0}})

with httpx2.Client(transport=httpx2.MockTransport(transport), trust_env=False) as http, TypeSafeClient(
        api_key="fictional-only", base_url="https://jev-offline.invalid",
        retry=RetryPolicy(max_retries=0), http_client=http) as sdk:
    gateway = JevClient(client=sdk)
    server.get_client = lambda: gateway
    main()
"""
        parameters = StdioServerParameters(command=sys.executable, args=["-c", launch],
                                           cwd=str(REPO_ROOT), env=environment)
        async with stdio_client(parameters) as (read_stream, write_stream):
            session = ClientSession(read_stream, write_stream)
            async with session:
                await session.initialize()
                for query, size, calls, abstain, top3 in (
                    ("all windows abstain", 21, 2, None, []),
                    ("one window abstains", 1, 1, 0.7, [{"id": "item-0", "probability": 0.3}]),
                    ("final choice abstains", 21, 3, 0.85, [{"id": "item-20", "probability": 0.15}]),
                ):
                    result = await session.call_tool("jev_match", {
                        "query": query,
                        "window": 20,
                        "candidates": {f"item-{i}": f"Fictional item {i}" for i in range(size)},
                    })
                    assert result.is_error is False
                    envelope = _as_object(result.structured_content)
                    assert envelope == json.loads(_text_result(result))
                    assert envelope["ok"] is True
                    assert _as_object(envelope["usage"])["input_tokens"] == calls
                    answers = _as_object(envelope["answers"])
                    assert answers["band"] == "review"
                    assert answers["best_id"] is None
                    assert answers["best_window_index"] is None
                    assert answers["confidence"] is None
                    assert answers["exists_by_window"] == ([0.35] if size == 1 else [0.35, 0.95])
                    assert answers["exists"] == (0.35 if size == 1 else 0.95)
                    assert answers["abstain_probability"] == abstain
                    assert answers["top3"] == top3

    asyncio.run(check())


def test_noul_requires_a_question_or_described_outcome_before_provider() -> None:
    async def check() -> None:
        environment = dict(os.environ)
        environment.pop("TYPESAFE_API_KEY", None)
        # The offline transport must receive only the valid questions.
        launch = """
import json
import httpx2
from typesafe_sdk import RetryPolicy, TypeSafeClient
from jev_mcp import server
from jev_mcp.__main__ import main
from jev_mcp.client import JevClient

def transport(request):
    assert request.url.host == "jev-offline.invalid"
    payload = json.loads(request.content)
    requested = payload["questions"]
    assert set(requested) == {"instructions", "criteria", "structured", "empty_structured"}
    assert requested["instructions"]["instructions"] == "Is the exhibit label printed?"
    assert requested["criteria"]["criteria"]["false"] == "The label is still a draft."
    assert requested["structured"]["instructions"] == {"check": ["printed", "mounted"]}
    assert requested["empty_structured"]["instructions"] == {}
    return httpx2.Response(200, json={"model": "fictional",
        "answers": {key: {"type": "noul", "noul": 0.75} for key in requested},
        "usage": {"input_tokens": 3, "output_tokens": 0}})

with httpx2.Client(transport=httpx2.MockTransport(transport), trust_env=False) as http, TypeSafeClient(
        api_key="fictional-only", base_url="https://jev-offline.invalid",
        retry=RetryPolicy(max_retries=0), http_client=http) as sdk:
    gateway = JevClient(client=sdk)
    server.get_client = lambda: gateway
    main()
"""
        sdk_parameters = StdioServerParameters(command=sys.executable, args=["-c", launch],
                                               cwd=str(REPO_ROOT), env=environment)
        for parameters in (sdk_parameters, _server_parameters(environment)):
            async with stdio_client(parameters) as (read_stream, write_stream):
                session = ClientSession(read_stream, write_stream)
                async with session:
                    await session.initialize()
                    incomplete: list[dict[str, object]] = [
                        {"type": "noul"},
                        {"type": "noul", "criteria": {}},
                        {"type": "noul", "instructions": None, "criteria": {"true": None, "false": None}},
                    ]
                    for question in incomplete:
                        result = await session.call_tool("jev_ask", {
                            "state": {"label": "FICTIONAL_STATE_NOT_FOR_ERRORS"},
                            "questions": {"label_status": question,
                                          "has_label": {"type": "noul", "instructions": "Does the draft exist?"}},
                        })
                        assert result.is_error is False
                        envelope = _as_object(result.structured_content)
                        assert envelope == json.loads(_text_result(result))
                        assert "FICTIONAL_STATE_NOT_FOR_ERRORS" not in _text_result(result)
                        assert (envelope["ok"], envelope["status"], envelope["error"]) == (
                            False, 400, "invalid tool input",
                        )
                        details = _as_object(_as_object_list(envelope["details"])[0])
                        assert "label_status" in str(details["loc"])
                        assert "instructions or a described true/false outcome" in str(details["msg"])
                    valid: dict[str, dict[str, object]] = {
                        "instructions": {"type": "noul", "instructions": "Is the exhibit label printed?"},
                        "criteria": {"type": "noul", "criteria": {"false": "The label is still a draft."}},
                        "structured": {"type": "noul", "instructions": {"check": ["printed", "mounted"]}},
                        "empty_structured": {"type": "noul", "instructions": {}},
                    }
                    arguments: dict[str, object] = {"state": "Fictional exhibit label.", "questions": valid}
                    result = await session.call_tool("jev_ask", arguments)
                    envelope = _as_object(result.structured_content)
                    if parameters is sdk_parameters:
                        assert envelope["ok"] is True
                        assert _as_object(envelope["answers"]) == {
                            key: {"type": "noul", "noul": 0.75} for key in valid
                        }
                    else:
                        assert (envelope["ok"], envelope["status"]) == (False, 401)

    asyncio.run(check())


def test_match_does_not_send_when_deadline_expires_during_rate_limit_wait(tmp_path: Path) -> None:
    async def check() -> None:
        environment = dict(os.environ)
        environment.pop("TYPESAFE_API_KEY", None)
        environment["JEV_MCP_MATCH_DEADLINE_S"] = "1"
        launch = """
import json
import sys
import httpx2
from typesafe_sdk import RetryPolicy, TypeSafeClient
from jev_mcp import server
from jev_mcp.__main__ import main
from jev_mcp.client import JevClient

elapsed = 0.0

class ClockedLimiter:
    def __init__(self, expires_at):
        self.calls = 0
        self.expires_at = expires_at

    def wait(self):
        global elapsed
        self.calls += 1
        elapsed = 1.0 if self.calls == self.expires_at else elapsed

def transport(request):
    assert request.url.host == "jev-offline.invalid"
    payload = json.loads(request.content)
    selected = next(iter(payload["state"]["candidates"]))
    answers = {"choice": {"type": "choice", "choice": selected, "confidence": 0.95,
                          "probabilities": {selected: 0.95}}}
    if "exists" in payload["questions"]:
        answers["exists"] = {"type": "noul", "noul": 0.95}
    # A visible marker proves actual HTTP transport was reached before the overrun.
    print("mock request", file=sys.stderr, flush=True)
    return httpx2.Response(200, json={"model": "offline", "answers": answers,
                                     "usage": {"input_tokens": 1, "output_tokens": 0}})

with httpx2.Client(transport=httpx2.MockTransport(transport), trust_env=False) as http, TypeSafeClient(
        api_key="fixture-only", base_url="https://jev-offline.invalid",
        retry=RetryPolicy(max_retries=0), http_client=http) as sdk:
    server.get_client = lambda: gateway
    server.perf_counter = lambda: elapsed
    gateway = JevClient(client=sdk, limiter=ClockedLimiter(int(sys.argv[1])))
    if sys.argv[2] == "41":
        # Force the existing grouped finalist branch without thousands of cases.
        server.questions.CHOICE_MAX_OPTIONS = 3
    del sys.argv[1:]
    main()
"""
        scenarios = ((21, 1, 0, "windows", 0), (21, 3, 2, "finalists", 2),
                     (41, 4, 3, "finalists", 3), (21, 0, 3, "", 2))
        for size, expires_at, count, phase, windows in scenarios:
            params = StdioServerParameters(command=sys.executable, args=["-c", launch, str(expires_at), str(size)],
                                          cwd=str(REPO_ROOT), env=environment)
            with (tmp_path / "mock-stderr.txt").open("w+", encoding="utf-8") as err:
                async with stdio_client(params, errlog=err) as (read_stream, write_stream):
                    session = ClientSession(read_stream, write_stream)
                    async with session:
                        await session.initialize()
                        result = await session.call_tool("jev_match", {
                            "query": "Fictional catalog item", "window": 20,
                            "candidates": {f"item-{i}": f"Fictional catalog item {i}" for i in range(size)},
                        })
                        assert result.is_error is False
                        envelope = _as_object(result.structured_content)
                        assert envelope == json.loads(_text_result(result))
                        if phase:
                            assert envelope == {
                                "ok": False, "status": 504, "error": "match deadline exceeded",
                                "phase": phase, "windows_completed": windows, "windows_total": (size + 19) // 20,
                            }
                        else:
                            assert envelope["ok"] is True
                            assert _as_object(envelope["answers"])["best_id"] == "item-0"
                            assert _as_object(envelope["usage"])["input_tokens"] == 3
                err.seek(0)
                assert err.read().splitlines().count("mock request") == count

    asyncio.run(check())


def test_score_rejects_complete_one_hot_contradiction_without_reconstructing_sparse_or_fractional() -> None:
    async def check() -> None:
        environment = dict(os.environ)
        environment.pop("TYPESAFE_API_KEY", None)
        launch = """
import json
import httpx2
from typesafe_sdk import RetryPolicy, TypeSafeClient
from jev_mcp import server
from jev_mcp.__main__ import main
from jev_mcp.client import JevClient

def transport(request):
    assert request.url.host == "jev-offline.invalid"
    body = json.loads(request.content)
    score, probabilities = {
        "FICTIONAL_CASE_DONT_ECHO": (2.0, {"0": 1.0, "1": 0.0, "2": 0.0}),
        "complete point mass": (1.0, {"0": 0.0, "1": 1.0, "2": 0.0}),
        "sparse": (1.5, {"0": 1.0}),
        "rounded": (1.006, {"0": 0.01, "1": 0.98, "2": 0.01}),
    }[body["state"]]
    answers = {
        name: {"type": "score", "score": score, "confidence": 1.0,
               "legend": dict(zip(map(str, range(3)), question["criteria"])),
               "probabilities": probabilities}
        for name, question in body["questions"].items()
    }
    return httpx2.Response(200, json={"model": "fictional", "answers": answers,
                                     "usage": {"input_tokens": 1, "output_tokens": 0}})

with httpx2.Client(transport=httpx2.MockTransport(transport), trust_env=False) as http, TypeSafeClient(
        api_key="fictional-only", base_url="https://jev-offline.invalid",
        retry=RetryPolicy(max_retries=0), http_client=http) as sdk:
    gateway = JevClient(client=sdk)
    server.get_client = lambda: gateway
    main()
"""
        parameters = StdioServerParameters(command=sys.executable, args=["-B", "-c", launch],
                                           cwd=str(REPO_ROOT), env=environment)
        levels = ["shelf", "case", "desk"]
        async with stdio_client(parameters) as (read_stream, write_stream):
            session = ClientSession(read_stream, write_stream)
            async with session:
                await session.initialize()
                for state, expected in (
                    ("FICTIONAL_CASE_DONT_ECHO", None),
                    ("complete point mass", 1.0),
                    ("sparse", 1.5),
                    ("rounded", 1.006),
                ):
                    routes: list[tuple[str, dict[str, object]]] = [
                        ("jev_score", {"state": state, "levels": levels, "question": "Rate placement."}),
                        ("jev_ask", {"state": state, "questions": {
                            "placement": {"type": "score", "criteria": levels},
                        }}),
                    ]
                    for name, arguments in routes:
                        result = await session.call_tool(name, arguments)
                        text = _text_result(result)
                        assert result.is_error is False and "FICTIONAL_CASE_DONT_ECHO" not in text
                        envelope = _as_object(result.structured_content)
                        assert envelope == json.loads(text)
                        if expected is None:
                            assert envelope == {"ok": False, "status": 502, "error": "TypeSafe API response invalid"}
                            continue
                        assert envelope["ok"] is True
                        answer = _as_object(envelope["answers"])
                        if name == "jev_ask":
                            answer = _as_object(answer["placement"])
                        assert answer["score"] == expected

    asyncio.run(check())


def test_screen_checks_the_fixed_rubric_over_stdio() -> None:
    async def check() -> None:
        environment = dict(os.environ)
        environment.pop("TYPESAFE_API_KEY", None)
        launch = """
import json
import httpx2
from typesafe_sdk import RetryPolicy, TypeSafeClient
from jev_mcp import server
from jev_mcp.__main__ import main
from jev_mcp.client import JevClient

def transport(request):
    assert request.url.host == "jev-offline.invalid"
    body = json.loads(request.content)
    criteria = body["questions"]["risk"]["criteria"]
    assert criteria == server.questions.SCREEN_RISK_LEVELS
    states = {
        "The library opens at nine.": {"0": criteria[0]},
        "The map is on the desk.": {},
        "The catalog is on the shelf.": {"0": criteria[1]},
    }
    answers = {key: {"type": "noul", "noul": 0.0} for key in body["questions"] if key != "risk"}
    answers["risk"] = {
        "type": "score", "score": 0.0, "confidence": 0.8, "probabilities": {"0": 1.0},
        "legend": states[body["state"]["text"]],
    }
    return httpx2.Response(200, json={"model": "synthetic", "answers": answers,
                                     "usage": {"input_tokens": 1, "output_tokens": 0}})

with httpx2.Client(transport=httpx2.MockTransport(transport), trust_env=False) as http, TypeSafeClient(
        api_key="synthetic-local-key", base_url="https://jev-offline.invalid",
        retry=RetryPolicy(max_retries=0), http_client=http) as sdk:
    gateway = JevClient(client=sdk)
    server.get_client = lambda: gateway
    main()
"""
        parameters = StdioServerParameters(command=sys.executable, args=["-B", "-c", launch],
                                           cwd=str(REPO_ROOT), env=environment)
        async with stdio_client(parameters) as (read_stream, write_stream):
            session = ClientSession(read_stream, write_stream)
            async with session:
                await session.initialize()
                for text in ("The library opens at nine.", "The map is on the desk."):
                    result = await session.call_tool("jev_screen", {"text": text})
                    assert result.is_error is False
                    envelope = _as_object(result.structured_content)
                    assert envelope["ok"] is True
                    assert _as_object(envelope["answers"]) == {
                        "verdict": "pass", "verdict_basis": "below_thresholds", "risk": 0.0,
                        "risk_confidence": 0.8, "reasons": {},
                    }
                result = await session.call_tool("jev_screen", {"text": "The catalog is on the shelf."})
                assert result.is_error is False
                assert _as_object(result.structured_content) == {
                    "ok": False, "status": 502, "error": "TypeSafe returned an answer outside the submitted options",
                }

    asyncio.run(check())
