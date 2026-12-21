"""Test the actual one-question CLI and its optional offline Choice boundary."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "lending-clarification"
CASE = DEMO / "fictional.json"
SAVED = DEMO / "scripted-choice.json"


def cli(path: Path, *args: str | Path) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([sys.executable, "-BS", "-m", "jev_mcp.lending_clarification", path, *args],
                          cwd=ROOT, capture_output=True, timeout=10)


def load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_bytes())


def write(path: Path, value: object) -> Path:
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def result(proc: subprocess.CompletedProcess[bytes]) -> dict[str, Any]:
    assert (proc.returncode, proc.stderr) == (0, b"")
    return json.loads(proc.stdout)


def test_scripted_choice_can_only_choose_an_equal_best_question() -> None:
    baseline = result(cli(CASE))
    assert baseline["mode"] == "shadow_only"
    assert baseline["suggestion"]["id"] == "ask-hdmi"
    assert baseline["equally_best_question_ids"] == ["ask-hdmi", "ask-usb-c"]
    assert baseline["excluded_by_declared_eligibility"] == ["old-vga-kit"]
    assert baseline["questions"][1] == {
        "id": "ask-outdoors", "yes_options": 0, "no_options": 2, "worst_known_answer": 2,
        "reduces_both": False, "resolves_both": False,
    }
    request = result(cli(CASE, "--request"))
    assert request["arguments"] == load(SAVED)["arguments"]
    assert set(request["arguments"]["questions"]["clarifier"]["criteria"]) == {"ask-hdmi", "ask-usb-c", "abstain"}
    for answer, expected in (("yes", ["usb-c-kit"]), ("no", ["hdmi-kit"]), ("unknown", ["hdmi-kit", "usb-c-kit"])):
        recorded = result(cli(CASE, "--choice", SAVED, "--asked", "ask-usb-c", "--answer", answer))
        assert recorded["remaining_options"] == expected and recorded["recorded_answer"] == answer
        assert recorded["suggestion_basis"] == "recorded_choice"
        assert recorded["status"] == ("unknown_answer_retained_all" if answer == "unknown" else "one_remaining")


def test_minimax_counts_distinct_options_not_worlds_and_excludes_suboptimal_choice(tmp_path: Path) -> None:
    options = ["kit-a", "kit-b", "kit-c", "kit-d"]
    payload: dict[str, Any] = {
        "schema": "jev-fictional-lending-clarification/v1",
        "options": [{"id": name, "eligible": True} for name in options],
        "questions": [{"id": "q-balanced", "text": "Balanced?"}, {"id": "q-lopsided", "text": "Lopsided?"}],
        "worlds": [
            {"id": name, "option": name, "answers": {"q-balanced": i < 2, "q-lopsided": i == 0}}
            for i, name in enumerate(options)
        ],
    }
    duplicate_world: dict[str, Any] = {
        "id": "extra-a", "option": "kit-a", "answers": {"q-balanced": True, "q-lopsided": True},
    }
    payload["worlds"].append(duplicate_world)
    path = write(tmp_path / "case", payload)
    report = result(cli(path))
    assert report["equally_best_question_ids"] == ["q-balanced"]
    assert [(row["worst_known_answer"], row["reduces_both"], row["resolves_both"]) for row in report["questions"]] == [
        (2, True, False), (3, True, False),
    ]
    # If one option has two conflicting worlds, it must survive in both
    # known-answer branches rather than being credited as two options.
    duplicate_world["answers"]["q-balanced"] = False
    write(path, payload)
    fingerprint = result(cli(path))["case_sha256"]
    report = result(cli(path, "--asked", "q-balanced", "--answer", "no", "--case-sha256", fingerprint))
    assert report["status"] == "still_ambiguous"
    assert report["remaining_options"] == ["kit-a", "kit-c", "kit-d"]
    assert report["questions"][0]["worst_known_answer"] == 3


def test_no_discriminator_already_one_none_and_explicit_choice_abstain(tmp_path: Path) -> None:
    other = DEMO / "no-discriminator.json"
    assert result(cli(other))["status"] == "no_discriminating_question"
    assert result(cli(other, "--request"))["arguments"] is None
    path = tmp_path / "case"
    modified = load(CASE)
    for row in modified["options"][1:]:
        row["eligible"] = False
    assert result(cli(write(path, modified)))["status"] == "already_one_eligible_option"
    modified["options"][0]["eligible"] = False
    assert result(cli(write(path, modified)))["status"] == "no_eligible_option"
    paired = load(SAVED)
    paired["reply"]["answers"]["clarifier"]["choice"] = "abstain"
    path = write(tmp_path / "abstain", paired)
    answer = result(cli(CASE, "--choice", path))
    assert answer["status"] == "recorded_choice_abstained" and answer["suggestion"] is None
    assert answer["eligible_options"] == answer["remaining_options"]
    rejected = cli(CASE, "--choice", path, "--asked", "ask-usb-c", "--answer", "yes")
    assert rejected.returncode == 2 and not rejected.stdout


def test_stale_or_incomplete_input_fails_without_printing_raw_data(tmp_path: Path) -> None:
    for edit in ("missing", "unknown", "null", "duplicate", "numeric-eligibility"):
        case = load(CASE)
        if edit == "missing":
            del case["worlds"][0]["answers"]["ask-outdoors"]
        elif edit == "unknown":
            case["worlds"][0]["option"] = "private-option"
        elif edit == "null":
            case["worlds"][0]["answers"]["ask-usb-c"] = None
        elif edit == "duplicate":
            case["worlds"].append(case["worlds"][0])
        else:
            case["options"][0]["eligible"] = 1
        rejected = cli(write(tmp_path / "case", case))
        assert rejected.returncode == 2 and not rejected.stdout and b"private-option" not in rejected.stderr
    for edit in ("unoffered", "changed-request", "error"):
        paired = load(SAVED)
        if edit == "unoffered":
            paired["reply"]["answers"]["clarifier"]["choice"] = "ask-outdoors"
        elif edit == "changed-request":
            paired["arguments"]["state"]["task"] = "PRIVATE"
        else:
            paired["reply"] = {"ok": False, "error": "PRIVATE"}
        rejected = cli(CASE, "--choice", write(tmp_path / "pair", paired))
        assert rejected.returncode == 2 and not rejected.stdout and b"PRIVATE" not in rejected.stderr
    rejected = cli(CASE, "--asked", "ask-usb-c", "--answer", "yes")
    assert rejected.returncode == 2 and not rejected.stdout


def test_changed_world_mapping_with_same_offered_args_rejects_old_pairing_and_manual_answer(tmp_path: Path) -> None:
    payload = load(CASE)
    first, second = payload["worlds"][:2]
    first["answers"]["ask-usb-c"], second["answers"]["ask-usb-c"] = (
        second["answers"]["ask-usb-c"], first["answers"]["ask-usb-c"],
    )
    changed = write(tmp_path / "changed", payload)
    before, after = result(cli(CASE, "--request")), result(cli(changed, "--request"))
    assert before["arguments"] == after["arguments"]
    assert before["case_sha256"] != after["case_sha256"]
    denied = cli(changed, "--choice", SAVED, "--asked", "ask-usb-c", "--answer", "yes")
    assert (denied.returncode, denied.stdout) == (2, b"")
    assert b"differs from the current local case" in denied.stderr
    denied_manual = cli(changed, "--asked", "ask-hdmi", "--answer", "yes", "--case-sha256", before["case_sha256"])
    assert (denied_manual.returncode, denied_manual.stdout) == (2, b"")
    good = result(cli(CASE, "--asked", "ask-hdmi", "--answer", "yes", "--case-sha256", before["case_sha256"]))
    assert good["remaining_options"] == ["hdmi-kit"]
    reordered = load(CASE)
    for key in ("options", "questions", "worlds"):
        reordered[key].reverse()
    assert result(cli(write(tmp_path / "reordered", reordered), "--request")) == before


def test_real_offline_jev_choice_arguments_and_returned_envelope_replay(tmp_path: Path) -> None:
    async def check() -> None:
        recorded = result(cli(CASE, "--request"))
        args: dict[str, Any] = recorded["arguments"]
        env = dict(os.environ)
        env.pop("TYPESAFE_API_KEY", None)
        launch = """
import json
import httpx2
from typesafe_sdk import RetryPolicy, TypeSafeClient
from jev_mcp import server
from jev_mcp.__main__ import main
from jev_mcp.client import JevClient

def transport(request):
    assert request.url.host == "jev-offline.invalid"
    data = json.loads(request.content)
    question = data["questions"]["clarifier"]
    assert list(question["criteria"]) == ["ask-hdmi", "ask-usb-c", "abstain"]
    assert data["state"]["known_answer_worst_case"] == 1
    return httpx2.Response(200, json={"model": "fictional",
        "answers": {"clarifier": {"type": "choice", "choice": "ask-usb-c", "confidence": 0.9,
                                 "probabilities": {"ask-usb-c": 0.9}}},
        "usage": {"input_tokens": 1, "output_tokens": 0}})

with httpx2.Client(transport=httpx2.MockTransport(transport), trust_env=False) as http, TypeSafeClient(
        api_key="fictional-only", base_url="https://jev-offline.invalid",
        retry=RetryPolicy(max_retries=0), http_client=http) as sdk:
    gateway = JevClient(client=sdk)
    server.get_client = lambda: gateway
    main()
"""
        params = StdioServerParameters(command=sys.executable, args=["-B", "-c", launch], cwd=str(ROOT), env=env)
        async with stdio_client(params) as (reader, writer):
            session = ClientSession(reader, writer)
            async with session:
                await session.initialize()
                reply = await session.call_tool("jev_ask", args)
                assert not reply.is_error and reply.structured_content
                assert reply.structured_content["ok"] is True
                payload = {"schema": "jev-lending-clarification-choice/v1", "arguments": args,
                           "case_sha256": recorded["case_sha256"], "reply": reply.structured_content}
                path = write(tmp_path / "pair", payload)
        actual = cli(CASE, "--choice", path, "--asked", "ask-usb-c", "--answer", "yes")
        assert actual.returncode == 0 and not actual.stderr
        assert actual.stdout == cli(CASE, "--choice", SAVED, "--asked", "ask-usb-c", "--answer", "yes").stdout

    asyncio.run(check())
