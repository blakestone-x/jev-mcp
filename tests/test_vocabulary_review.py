"""Exercise the fictional graph-review CLI and the actual offline MCP Choice boundary."""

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
DEMO = ROOT / "examples" / "vocabulary-review"
CASE = DEMO / "fictional.json"
REPLY = DEMO / "scripted-choice.json"


def cli(case: Path = CASE, *args: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-BS", "-m", "jev_mcp.vocabulary_review", case, *args],
                          cwd=ROOT, capture_output=True, text=True, timeout=10)


def write(path: Path, value: object) -> Path:
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def load(path: Path) -> dict[str, Any]:  # JSON fixtures used as mutation inputs.
    return json.loads(path.read_text(encoding="utf-8"))


def freeze(case: Path, target: Path) -> Path:
    snapshot = cli(case, "--freeze", "--output", target)
    assert (snapshot.returncode, snapshot.stdout, snapshot.stderr) == (0, "", "")
    return target


def paired(case: Path, reply: Path, directory: Path) -> Path:
    directory.mkdir()
    snapshot = freeze(case, directory / "snapshot.json")
    target = directory / "pairing.json"
    save = cli(case, "--record", snapshot, "--reply", reply, "--output", target)
    assert (save.returncode, save.stdout, save.stderr) == (0, "", "")
    return target


def review(case: Path, reply: Path, directory: Path) -> subprocess.CompletedProcess[str]:
    return cli(case, "--review", paired(case, reply, directory))


def test_actual_cli_holds_batch_that_is_only_jointly_inconsistent(tmp_path: Path) -> None:
    pairing = paired(CASE, REPLY, tmp_path / "original")
    result = cli(CASE, "--review", pairing)
    assert (result.returncode, result.stderr) == (0, "")
    report = json.loads(result.stdout)
    assert report["schema"] == "jev-fictional-vocabulary-review/v1"
    assert report["status"] == "held_proposed_conflict"
    assert [(row["choice"], row["conflicts_alone"]) for row in report["proposals"]] == [
        ("exact", False), ("exact", False), ("abstain", None),
    ]
    assert report["baseline_conflicts"] == []
    assert report["new_batch_conflicts"] == [{
        "mapping_id": "known-category", "relation": "broad", "left": "handbell", "right": "percussion",
        "exact_chain": ["candidate-a", "candidate-b"],
    }]
    assert "Loan desk shorthand" not in result.stdout
    assert "fictional-script" not in result.stdout
    data, reply = load(CASE), load(REPLY)
    for key in ("concepts", "baseline", "proposals"):
        data[key].reverse()
    reply["answers"] = dict(reversed(list(reply["answers"].items())))
    reordered_case = write(tmp_path / "case", data)
    assert cli(reordered_case, "--review", pairing).stdout == result.stdout
    assert review(reordered_case, write(tmp_path / "reply", reply), tmp_path / "reordered").stdout == result.stdout
    assert "fictional-script" not in pairing.read_text(encoding="utf-8")


def test_viewer_embeds_actual_held_and_changed_cli_outputs(tmp_path: Path) -> None:
    html = (DEMO / "evidence.html").read_text(encoding="utf-8")
    held = review(CASE, REPLY, tmp_path / "held")
    changed = load(REPLY)
    changed["answers"]["candidate-b"]["choice"] = "close"
    close = review(CASE, write(tmp_path / "close.json", changed), tmp_path / "alternate")
    for name, result, status in (
        ("held", held, "held_proposed_conflict"),
        ("close", close, "no_listed_conflict"),
    ):
        marker = f'<script id="sample-{name}" type="application/json">\n'
        embedded = html.split(marker, 1)[1].split("</script>", 1)[0]
        assert (result.returncode, result.stderr) == (0, "")
        assert embedded == result.stdout
        assert json.loads(embedded)["status"] == status


def test_equal_length_exact_witness_uses_stable_neighbor_order(tmp_path: Path) -> None:
    case = load(CASE)
    case["concepts"].append({"id": "alternate-bell", "scheme": "archive", "description": "Bell entry."})
    case["baseline"].append({"id": "archive-edge", "left": "handbell", "right": "alternate-bell", "relation": "exact"})
    case["baseline"][0]["relation"] = "related"
    case["proposals"].append({"id": "candidate-d", "left": "alternate-bell", "right": "percussion"})
    reply = load(REPLY)
    reply["answers"]["candidate-d"] = {"type": "choice", "choice": "exact"}
    path = write(tmp_path / "reply", reply)
    original = write(tmp_path / "first", case)
    pairing = paired(original, path, tmp_path / "batch")
    result = cli(original, "--review", pairing)
    assert result.returncode == 0
    conflict = json.loads(result.stdout)["new_batch_conflicts"][0]
    assert conflict["relation"] == "related"
    assert conflict["exact_chain"] == ["archive-edge", "candidate-d"]
    case["baseline"].reverse()
    case["proposals"].reverse()
    assert cli(write(tmp_path / "reversed", case), "--review", pairing).stdout == result.stdout


def test_close_is_not_transitive_narrow_is_disjoint_and_baseline_has_own_hold(tmp_path: Path) -> None:
    case, reply = load(CASE), load(REPLY)
    reply["answers"]["candidate-b"]["choice"] = "close"
    scenario = write(tmp_path / "reply", reply)
    close = json.loads(review(CASE, scenario, tmp_path / "close").stdout)
    assert close["status"] == "no_listed_conflict" and close["new_batch_conflicts"] == []
    for choice in reply["answers"].values():
        choice["choice"] = "abstain"
    assert json.loads(review(CASE, write(scenario, reply), tmp_path / "abstain").stdout)["status"] == "no_suggestion"
    reply["answers"]["candidate-a"]["choice"] = reply["answers"]["candidate-b"]["choice"] = "exact"
    case["baseline"][0].update({"relation": "narrow", "left": "percussion", "right": "handbell"})
    inverse = json.loads(review(write(tmp_path / "case", case), write(scenario, reply), tmp_path / "inverse").stdout)
    assert inverse["new_batch_conflicts"][0]["exact_chain"] == ["candidate-b", "candidate-a"]
    case["baseline"].append({"id": "original-equivalence", "left": "handbell", "right": "percussion",
                             "relation": "exact"})
    prior = json.loads(review(write(tmp_path / "case", case), scenario, tmp_path / "prior").stdout)
    assert prior["status"] == "held_existing_conflict"
    assert prior["baseline_conflicts"][0]["exact_chain"] == ["original-equivalence"]
    assert prior["new_batch_conflicts"] == []


def test_actual_cli_rejects_bad_cases_and_replies_without_disclosure(tmp_path: Path) -> None:
    case, reply = load(CASE), load(REPLY)
    unknown = load(CASE)
    unknown["proposals"][0]["left"] = "private-name"
    duplicate = load(CASE)
    duplicate["proposals"].append({"id": "duplicate", "left": "bell", "right": "handbell"})
    case_path, reply_path = tmp_path / "private-case", tmp_path / "private-reply"
    for bad in (unknown, duplicate, {"schema": "private-schema"}):
        check = cli(write(case_path, bad), "--request")
        assert (check.returncode, check.stdout) == (2, "")
        assert "private-" not in check.stderr
    snapshot = freeze(CASE, tmp_path / "frozen")
    for bad_reply in (
        None,
        {"ok": False, "error": "private-error"},
        {"ok": True, "answers": {"candidate-a": reply["answers"]["candidate-a"]}},
        {**reply, "answers": {**reply["answers"], "candidate-a": {"type": "choice", "choice": "private-choice"}}},
        {**reply, "answers": {**reply["answers"], "private-question": {"type": "choice", "choice": "close"}}},
    ):
        check = cli(write(case_path, case), "--record", snapshot, "--reply", write(reply_path, bad_reply))
        assert (check.returncode, check.stdout) == (2, "")
        assert "private-" not in check.stderr
    reply_path.write_bytes(b'{"ok":true,"ok":true}')
    assert cli(CASE, "--record", snapshot, "--reply", reply_path).returncode == 2


def test_changed_case_refuses_old_snapshot_and_paired_choices(tmp_path: Path) -> None:
    pairing = paired(CASE, REPLY, tmp_path / "recorded")
    snapshot = pairing.with_name("snapshot.json")
    for edit in ("description", "baseline", "endpoint"):
        case = load(CASE)
        if edit == "description":
            case["concepts"][1]["description"] = "PRIVATE revised catalog description."
        elif edit == "baseline":
            case["baseline"][0]["relation"] = "close"
        else:
            case["proposals"][0]["right"] = "skin-drum"
        edited = write(tmp_path / "edited.json", case)
        target = tmp_path / "must-not-exist.json"
        for args in (("--record", snapshot, "--reply", REPLY), ("--review", pairing)):
            result = cli(edited, *args, "--output", target)
            assert (result.returncode, result.stdout) == (2, "")
            assert "differs from the frozen case" in result.stderr and "PRIVATE" not in result.stderr
            assert not target.exists()

    # A caller could still attach another reply with the same IDs to a fresh
    # snapshot: this command verifies a local association, not answer origin.
    assert review(edited, REPLY, tmp_path / "fresh").returncode == 0


def test_modified_embedded_request_and_unpaired_review_fail_closed(tmp_path: Path) -> None:
    pairing = paired(CASE, REPLY, tmp_path / "recorded")
    snapshot = pairing.with_name("snapshot.json")
    output = tmp_path / "unexpected.json"
    recorded = load(pairing)
    for field in ("state", "order", "schema", "choices"):
        changed = load(pairing)
        changed_snapshot = changed["snapshot"]
        if field == "state":
            changed_snapshot["request"]["state"]["concepts"]["bell"]["description"] = "PRIVATE"
        elif field == "order":
            choice = changed_snapshot["request"]["questions"]["candidate-a"]
            choice["criteria"] = dict(reversed(list(choice["criteria"].items())))
        elif field == "schema":
            changed_snapshot["schema"] = "unknown"
        else:
            changed["recorded_choices"]["candidate-a"] = "PRIVATE"
        result = cli(CASE, "--review", write(tmp_path / "edited.json", changed), "--output", output)
        assert (result.returncode, result.stdout) == (2, "")
        assert "PRIVATE" not in result.stderr and not output.exists()
    embedded = recorded["snapshot"]
    embedded["request"]["extra"] = "PRIVATE"
    result = cli(CASE, "--record", write(tmp_path / "mutated-request.json", embedded), "--reply", REPLY)
    assert (result.returncode, result.stdout) == (2, "")
    assert "saved request differs" in result.stderr
    assert cli(CASE, "--reply", REPLY).returncode == 2
    assert cli(CASE, "--review", REPLY).returncode == 2
    before = snapshot.read_bytes()
    assert cli(CASE, "--freeze", "--output", snapshot).returncode == 2
    assert snapshot.read_bytes() == before


def test_generated_request_and_returned_application_reply_through_real_offline_mcp(tmp_path: Path) -> None:
    snapshot = freeze(CASE, tmp_path / "mcp.snapshot.json")
    arguments = load(snapshot)["request"]
    request = cli(CASE, "--request")
    assert json.loads(request.stdout) == arguments
    assert set(arguments["questions"]) == {"candidate-a", "candidate-b", "candidate-c"}
    assert "known-category" not in request.stdout
    assert all(q["type"] == "choice" and "abstain" in q["criteria"] for q in arguments["questions"].values())

    async def run() -> None:
        env = dict(os.environ)
        env.pop("TYPESAFE_API_KEY", None)
        launch = """
import json
import httpx2
from typesafe_sdk import RetryPolicy, TypeSafeClient
from jev_mcp import server
from jev_mcp.__main__ import main
from jev_mcp.client import JevClient

def mock(request):
    assert request.url.host == "jev-offline.invalid"
    body = json.loads(request.content)
    assert "known-category" not in json.dumps(body)
    assert "abstain" in body["questions"]["candidate-c"]["criteria"]
    selected = {"candidate-a": "exact", "candidate-b": "exact", "candidate-c": "abstain"}
    return httpx2.Response(200, json={"model": "scripted-transport",
        "answers": {key: {"type": "choice", "choice": selected[key], "confidence": 0.9,
                          "probabilities": {selected[key]: 0.9}}
                    for key in body["questions"]}, "usage": {"input_tokens": 1, "output_tokens": 0}})

with httpx2.Client(transport=httpx2.MockTransport(mock), trust_env=False) as http, TypeSafeClient(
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
                saved = await session.call_tool("jev_ask", arguments)
                assert not saved.is_error and saved.structured_content
                assert saved.structured_content["ok"] is True
                record = tmp_path / "mcp.pairing.json"
                association = cli(CASE, "--record", snapshot, "--reply",
                                  write(tmp_path / "saved.json", saved.structured_content), "--output", record)
                assert (association.returncode, association.stdout, association.stderr) == (0, "", "")
                result = cli(CASE, "--review", record)
                assert (result.returncode, result.stderr) == (0, "")
                assert result.stdout == review(CASE, REPLY, tmp_path / "scripted").stdout

    asyncio.run(run())


def test_repeat_review_counts_changed_advice_under_identical_holds(tmp_path: Path) -> None:
    a = paired(CASE, REPLY, tmp_path / "a")
    b = paired(CASE, DEMO / "scripted-choice-repeat.json", tmp_path / "b")
    result = cli(CASE, "--compare", a, b)
    assert (result.returncode, result.stderr) == (0, "")
    comparison = json.loads(result.stdout)
    assert comparison == {
        "schema": "jev-vocabulary-repeat-review/v1",
        "proposal_count": 3,
        "choice_agreement": {"same_relation": 2, "different_relations": 0, "a_only_suggested": 0,
                             "b_only_suggested": 1, "both_abstained": 0},
        "a": {"status": "held_proposed_conflict", "new_conflicts": 1},
        "b": {"status": "held_proposed_conflict", "new_conflicts": 1},
        "new_conflict_agreement": {"same_evidence": 1, "changed_evidence": 0, "a_only": 0, "b_only": 0},
    }
    assert not any(value in result.stdout for value in ("candidate-a", "handbell", "Loan desk", "known-category",
                                                        "fictional-script", str(tmp_path), '"close"'))
    swapped = json.loads(cli(CASE, "--compare", b, a).stdout)
    assert swapped["choice_agreement"]["a_only_suggested"] == 1
    assert swapped["choice_agreement"]["b_only_suggested"] == 0
    same = json.loads(cli(CASE, "--compare", a, a).stdout)
    assert same["choice_agreement"] == {"same_relation": 2, "different_relations": 0, "a_only_suggested": 0,
                                       "b_only_suggested": 0, "both_abstained": 1}
    changed = load(REPLY)
    changed["answers"]["candidate-b"]["choice"] = "close"
    alternate = paired(CASE, write(tmp_path / "close-reply", changed), tmp_path / "close-case")
    diverged = json.loads(cli(CASE, "--compare", a, alternate).stdout)
    assert diverged["choice_agreement"] == {"same_relation": 1, "different_relations": 1, "a_only_suggested": 0,
                                           "b_only_suggested": 0, "both_abstained": 1}
    assert diverged["b"] == {"status": "no_listed_conflict", "new_conflicts": 0}
    assert diverged["new_conflict_agreement"]["a_only"] == 1



def test_repeat_review_distinguishes_shared_conflict_changing_witness_from_different_conflicts(tmp_path: Path) -> None:
    case = load(CASE)
    # Two possible exact paths can contradict the same recorded bridge relation.
    case["concepts"].extend([
        {"id": "alternate-bell", "scheme": "archive", "description": "A separate bell entry."},
        {"id": "drum", "scheme": "school", "description": "A broad drum heading."},
    ])
    case["baseline"].append({"id": "drum-category", "left": "frame-drum", "right": "drum", "relation": "broad"})
    case["proposals"].extend([
        {"id": "candidate-d", "left": "handbell", "right": "alternate-bell"},
        {"id": "candidate-e", "left": "alternate-bell", "right": "percussion"},
        {"id": "candidate-f", "left": "skin-drum", "right": "drum"},
    ])
    case_path = write(tmp_path / "fixed-case", case)
    templates = (
        ("exact", "exact", "abstain", "abstain", "abstain", "abstain"),
        ("abstain", "abstain", "abstain", "exact", "exact", "abstain"),
        ("abstain", "abstain", "exact", "abstain", "abstain", "exact"),
    )
    records: list[Path] = []
    for i, relations in enumerate(templates):
        reply = {"ok": True, "answers": {entry["id"]: {"type": "choice", "choice": relation}
                                         for entry, relation in zip(case["proposals"], relations, strict=True)}}
        records.append(paired(case_path, write(tmp_path / f"reply-{i}", reply), tmp_path / f"packet-{i}"))
    for other, agreement in ((records[1], {"same_evidence": 0, "changed_evidence": 1, "a_only": 0, "b_only": 0}),
                             (records[2], {"same_evidence": 0, "changed_evidence": 0, "a_only": 1, "b_only": 1})):
        result = cli(case_path, "--compare", records[0], other)
        assert (result.returncode, result.stderr) == (0, "")
        data = json.loads(result.stdout)
        assert data["a"] == data["b"] == {"status": "held_proposed_conflict", "new_conflicts": 1}
        assert data["new_conflict_agreement"] == agreement
        assert sum(data["choice_agreement"].values()) == 6


def test_repeat_review_rejects_stale_or_incomplete_second_pairing_without_report(tmp_path: Path) -> None:
    a = paired(CASE, REPLY, tmp_path / "a")
    output = tmp_path / "must-not-exist"
    for edit in ("missing-choice", "stale-baseline", "changed-request"):
        other = load(a)
        if edit == "missing-choice":
            del other["recorded_choices"]["candidate-c"]
        elif edit == "stale-baseline":
            other["snapshot"]["case"]["baseline"][0]["relation"] = "related"
        else:
            other["snapshot"]["request"]["state"]["concepts"]["bell"]["description"] = "PRIVATE"
        result = cli(CASE, "--compare", a, write(tmp_path / "invalid", other), "--output", output)
        assert (result.returncode, result.stdout, output.exists()) == (2, "", False)
        assert "PRIVATE" not in result.stderr
    huge = tmp_path / "oversized"
    huge.write_bytes(b" " * (512 * 1024 + 1))
    assert (r := cli(CASE, "--compare", a, huge)).returncode == 2 and not r.stdout
    assert (r := cli(CASE, "--compare", a, REPLY)).returncode == 2 and not r.stdout
