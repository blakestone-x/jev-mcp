"""Exercise the stdlib crosswalk through the documented CLI."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path
from typing import cast

import httpx2
import pytest
from mcp.types import CallToolResult
from typesafe_sdk import RetryPolicy, TypeSafeClient

from jev_mcp import server
from jev_mcp.client import JevClient

HERE = Path(__file__).resolve().parents[1] / "examples" / "header-crosswalk"


def run(case: Path, *args: str | Path) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([sys.executable, "-B", "-S", HERE / "crosswalk.py", case, *args],
                          capture_output=True, timeout=10, check=False)


def test_only_reviewed_metadata_reaches_choice_and_conflicts_remain_unapproved() -> None:
    case = HERE / "fictional.json"
    prepared = run(case, "--request")
    assert (prepared.returncode, prepared.stderr) == (0, b"")
    arguments = json.loads(prepared.stdout)
    assert set(arguments["questions"]) == {"column_2", "column_3", "column_4"}
    assert set(arguments["questions"]["column_2"]["criteria"]) == {"requested_on", "collected_on", "abstain"}
    assert b"replacement_fee" not in prepared.stdout and b"item_id" not in prepared.stdout
    result = run(case, "--reply", HERE / "scripted-choice.json")
    assert (result.returncode, result.stderr) == (0, b"")
    report = json.loads(result.stdout)
    assert report["advisory"] == "recorded"
    rows = {row["source"]: row for row in cast(list[dict[str, object]], report["rows"])}
    assert rows["item_id"]["exact_target"] == "item_id"
    assert rows["replacement_fee"]["status"] == "exact_name_type_mismatch"
    assert rows["Extra"]["status"] == "unmapped"
    assert rows["Loan notes"]["status"] == "suggested_for_review"
    for source in ("Desk date", "Paper date"):
        assert rows[source]["status"] == "suggestion_collision"
        assert rows[source]["suggested_target"] == "collected_on"
        assert rows[source]["exact_target"] is None
    pending = run(case)
    assert pending.returncode == 0 and pending.stdout.count(b"pending_review") == 3


@pytest.mark.parametrize("problem", ["wrong_option", "locked_question", "missing_answer"])
def test_reply_cannot_inject_target_or_answer_locked_field(tmp_path: Path, problem: str) -> None:
    reply = json.loads((HERE / "scripted-choice.json").read_bytes())
    if problem == "wrong_option":
        reply["answers"]["column_2"]["choice"] = "PRIVATE_UNOFFERED_TARGET"
    elif problem == "locked_question":
        reply["answers"]["column_6"] = {"type": "choice", "choice": "replacement_fee"}
    else:
        del reply["answers"]["column_3"]
    file = tmp_path / "PRIVATE_reply.json"
    file.write_text(json.dumps(reply), encoding="utf-8")
    result = run(HERE / "fictional.json", "--reply", file)
    assert (result.returncode, result.stdout) == (2, b"")
    assert b"PRIVATE" not in result.stderr


def test_explicit_null_reply_does_not_become_pending(tmp_path: Path) -> None:
    file = tmp_path / "reply.json"
    file.write_text("null", encoding="utf-8")
    result = run(HERE / "fictional.json", "--reply", file)
    assert (result.returncode, result.stdout) == (2, b"")
    assert b"expected a recorded application reply object" in result.stderr


def test_a_reviewed_candidate_cannot_change_the_type_or_be_reserved(tmp_path: Path) -> None:
    case = json.loads((HERE / "fictional.json").read_bytes())
    file = tmp_path / "case.json"
    for key in ("return_notes", "replacement_fee"):
        case["reviewed_candidates"]["Desk date"] = [key]
        file.write_text(json.dumps(case), encoding="utf-8")
        result = run(file, "--request")
        assert (result.returncode, result.stdout) == (2, b"")
        assert b"type-mismatched candidate" in result.stderr



def test_generated_args_round_trip_through_registered_tool_and_real_mocked_sdk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = HERE / "fictional.json"
    prepared = run(case, "--request")
    assert (prepared.returncode, prepared.stderr) == (0, b"")
    arguments = cast(dict[str, object], json.loads(prepared.stdout))
    scripted = json.loads((HERE / "scripted-choice.json").read_bytes())
    calls = 0

    def transport(request: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        assert request.url.host == "jev-offline.invalid"
        body = json.loads(request.content)
        assert body["state"] == arguments["state"]
        assert body["questions"] == arguments["questions"]
        return httpx2.Response(200, json={"model": "fictional", "answers": scripted["answers"],
                                         "usage": {"input_tokens": 0, "output_tokens": 0}})

    http = httpx2.Client(transport=httpx2.MockTransport(transport), trust_env=False)
    try:
        sdk = TypeSafeClient(api_key="fictional-only", base_url="https://jev-offline.invalid",
                             retry=RetryPolicy(max_retries=0), http_client=http)
        try:
            gateway = JevClient(client=sdk)
            monkeypatch.setattr(server, "get_client", lambda: gateway)
            result = asyncio.run(server.mcp.call_tool("jev_ask", arguments))
        finally:
            sdk.close()
    finally:
        http.close()
    assert calls == 1
    assert isinstance(result, CallToolResult) and not result.is_error
    assert result.structured_content is not None and result.structured_content["ok"] is True
    file = tmp_path / "mocked-reply.json"
    file.write_text(json.dumps(result.structured_content), encoding="utf-8")
    replayed = run(case, "--reply", file)
    standard = run(case, "--reply", HERE / "scripted-choice.json")
    assert (replayed.returncode, replayed.stderr) == (0, b"")
    assert replayed.stdout == standard.stdout


def test_embedded_browser_sample_is_the_actual_v2_cli_receipt() -> None:
    case, reply = HERE / "fictional.json", HERE / "scripted-choice.json"
    enriched = run(case, "--reply", reply, "--review-evidence")
    default = run(case, "--reply", reply)
    assert (enriched.returncode, enriched.stderr) == (0, b"")
    assert (default.returncode, default.stderr) == (0, b"")
    page = (HERE / "evidence.html").read_text(encoding="utf-8")
    embedded = page.split('<script type="application/json" id="fixture">', 1)[1].split("</script>", 1)[0].strip()
    produced = enriched.stdout.decode("utf-8").replace("\r\n", "\n").strip()
    assert embedded == produced.replace("<", "\\u003c")
    v1, v2 = json.loads(default.stdout), json.loads(enriched.stdout)
    assert v1["schema"].endswith("/v1") and v2["schema"].endswith("/v2")
    for before, after in zip(v1["rows"], v2["rows"], strict=True):
        evidence = after.pop("evidence")
        assert after == before
        if after["source"] == "replacement_fee":
            assert evidence == {"source_type": "string", "same_name_target_type": "number", "reviewed_targets": []}
        if after["source"] == "Desk date":
            assert evidence["reviewed_targets"] == ["requested_on", "collected_on"]


def test_human_handoff_resolves_proposals_without_changing_advice(tmp_path: Path) -> None:
    case, reply = HERE / "fictional.json", HERE / "scripted-choice.json"
    reviewed = HERE / "human-review.json"
    evidence = run(case, "--reply", reply, "--review-evidence")
    result = run(case, "--reply", reply, "--human-review", reviewed)
    assert (result.returncode, result.stderr) == (0, b"")
    handoff = json.loads(result.stdout)
    assert handoff["schema"] == "jev-fictional-header-handoff/v1"
    assert handoff["advisory_review"] == json.loads(evidence.stdout)
    assert [row["status"] for row in handoff["advisory_review"]["rows"]].count("suggestion_collision") == 2
    assert handoff["human_proposals"] == [
        {"source": "Desk date", "status": "proposed_for_handoff", "proposed_target": "requested_on"},
        {"source": "Paper date", "status": "proposed_for_handoff", "proposed_target": "collected_on"},
        {"source": "Loan notes", "status": "deferred", "proposed_target": None},
    ]
    partial = json.loads(reviewed.read_bytes())
    del partial["decisions"]["Paper date"]
    partial_file = tmp_path / "partial-review.json"
    partial_file.write_text(json.dumps(partial), encoding="utf-8")
    result = run(case, "--human-review", partial_file)
    assert (result.returncode, result.stderr) == (0, b"")
    handoff = json.loads(result.stdout)
    assert handoff["advisory_review"]["advisory"] == "not_supplied"
    assert handoff["human_proposals"][1] == {
        "source": "Paper date", "status": "not_reviewed", "proposed_target": None,
    }


@pytest.mark.parametrize(
    "problem", ["duplicate", "unoffered", "locked", "unknown", "stale_options", "stale_type", "null"],
)
def test_human_handoff_refuses_conflicts_or_incompatible_evidence(tmp_path: Path, problem: str) -> None:
    reviewed = json.loads((HERE / "human-review.json").read_bytes())
    if problem == "duplicate":
        reviewed["decisions"]["Desk date"]["proposed_target"] = "collected_on"
    elif problem == "unoffered":
        reviewed["decisions"]["Desk date"]["proposed_target"] = "PRIVATE_UNOFFERED"
    elif problem == "locked":
        reviewed["decisions"]["replacement_fee"] = reviewed["decisions"]["Desk date"]
    elif problem == "unknown":
        reviewed["decisions"]["PRIVATE_UNKNOWN"] = reviewed["decisions"]["Desk date"]
    elif problem == "stale_options":
        reviewed["decisions"]["Desk date"]["reviewed_targets"] = ["requested_on"]
    elif problem == "stale_type":
        reviewed["decisions"]["Desk date"]["source_type"] = "datetime"
    else:
        reviewed = None
    file = tmp_path / "PRIVATE-review.json"
    file.write_text(json.dumps(reviewed), encoding="utf-8")
    result = run(HERE / "fictional.json", "--human-review", file)
    assert (result.returncode, result.stdout) == (2, b"")
    assert result.stderr.startswith(b"INVALID:") and b"PRIVATE" not in result.stderr



def test_human_choices_follow_source_names_not_question_ordinals(tmp_path: Path) -> None:
    case = json.loads((HERE / "fictional.json").read_bytes())
    fields = case["source"]["fields"]
    fields[1], fields[2] = fields[2], fields[1]
    file = tmp_path / "reordered-schema.json"
    file.write_text(json.dumps(case), encoding="utf-8")
    result = run(file, "--human-review", HERE / "human-review.json")
    assert (result.returncode, result.stderr) == (0, b"")
    assert json.loads(result.stdout)["human_proposals"][:2] == [
        {"source": "Paper date", "status": "proposed_for_handoff", "proposed_target": "collected_on"},
        {"source": "Desk date", "status": "proposed_for_handoff", "proposed_target": "requested_on"},
    ]


def test_embedded_browser_handoff_is_actual_cli_output() -> None:
    result = run(HERE / "fictional.json", "--reply", HERE / "scripted-choice.json",
                 "--human-review", HERE / "human-review.json")
    assert (result.returncode, result.stderr) == (0, b"")
    page = (HERE / "evidence.html").read_text(encoding="utf-8")
    marker = '<script type="application/json" id="handoff-fixture">'
    embedded = json.loads(page.split(marker, 1)[1].split("</script>", 1)[0])
    assert set(embedded) == {"schema", "human_proposals"}
    advice_marker = '<script type="application/json" id="fixture">'
    embedded["advisory_review"] = json.loads(page.split(advice_marker, 1)[1].split("</script>", 1)[0])
    assert embedded == json.loads(result.stdout)
