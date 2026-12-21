"""Exercise direct counts-only review against the literal archival workflow."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "examples" / "choice-capture"
COMPARE = ("--nemo", FIXTURES / "batch-nemo.jsonl", "--references", FIXTURES / "batch-references.jsonl",
           "--glossary", FIXTURES / "glossary.json")


def cli(module: str, *args: str | Path) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([sys.executable, "-B", "-S", "-m", f"jev_mcp.{module}", *args],
                          cwd=ROOT, capture_output=True, timeout=10)


@pytest.fixture
def inputs(tmp_path: Path) -> Path:
    for name in ("completed-manifest", "observation", "application-response",
                 "batch-observation", "batch-application-response"):
        (tmp_path / f"{name}.json").write_bytes((FIXTURES / f"{name}.json").read_bytes())
    for prefix in ("", "batch-"):
        prepared = cli("choice_prepare", "--observation", tmp_path / f"{prefix}observation.json",
                       "--output", tmp_path / f"{prefix}arguments.json", "--allow-raw-text")
        assert (prepared.returncode, prepared.stdout, prepared.stderr) == (0, b"", b"")
    return tmp_path


def test_actual_direct_review_matches_explicit_capture_assembly_and_comparison(inputs: Path) -> None:
    before = {p.name: p.read_bytes() for p in inputs.iterdir()}
    direct = cli("choice_compare", *COMPARE, "--completed-cases", inputs / "completed-manifest.json")
    assert direct.returncode == 0 and not direct.stderr
    assert {p.name: p.read_bytes() for p in inputs.iterdir()} == before
    for index, prefix in enumerate(("", "batch-"), 1):
        name = f"cue-0{index}"
        archive = cli("choice_capture", "--utterance-id", name, "--observation", inputs / f"{prefix}observation.json",
                      "--choice-response", inputs / f"{prefix}application-response.json",
                      "--prepared-request", inputs / f"{prefix}arguments.json",
                      "--output", inputs / f"{name}-replay.jsonl", "--allow-raw-text")
        assert (archive.returncode, archive.stdout, archive.stderr) == (0, b"", b"")
    index_file, cohort = inputs / "assembly.json", inputs / "cohort.jsonl"
    index_file.write_bytes((FIXTURES / "batch-manifest.json").read_bytes())
    assert cli("choice_assemble", "--manifest", index_file, "--output", cohort, "--allow-raw-text").returncode == 0
    archived = cli("choice_compare", *COMPARE, "--choice-replays", cohort)
    assert (archived.returncode, archived.stdout, archived.stderr) == (direct.returncode, direct.stdout, direct.stderr)
    direct_basis = cli("choice_compare", *COMPARE, "--completed-cases", inputs / "completed-manifest.json",
                       "--replay-basis")
    archived_basis = cli("choice_compare", *COMPARE, "--choice-replays", cohort, "--replay-basis")
    assert direct_basis.returncode == archived_basis.returncode == 0
    assert direct_basis.stdout == archived_basis.stdout and not (direct_basis.stderr or archived_basis.stderr)
    report = json.loads(direct.stdout)
    assert report["choice"]["selected_utterances"] == 1 and report["choice"]["abstained_utterances"] == 1
    assert report["choice"]["selected_only"]["reference_words"] == 4
    assert all(value not in direct.stdout for value in (b"Planetarium", b"Ursula", b"acoustic_score"))


@pytest.mark.parametrize("mode", ["missing", "wrong-id", "wrong-args", "traversal", "duplicate", "no-response"])
def test_fails_closed_on_partial_or_mismatched_inputs(inputs: Path, mode: str) -> None:
    manifest = inputs / "completed-manifest.json"
    raw = json.loads(manifest.read_bytes())
    case = raw["cases"][1]
    if mode == "missing":
        raw["cases"].pop()
    elif mode == "wrong-id":
        case["utterance_id"] = "secret-case"
    elif mode == "wrong-args":
        case["prepared_request"] = "arguments.json"
    elif mode == "duplicate":
        case["utterance_id"] = "cue-01"
    elif mode == "traversal":
        case["observation"] = "../secret-input.json"
    else:
        (inputs / case["choice_response"]).write_text('{"ok":false,"secret-input":"PRIVATE"}', encoding="utf-8")
    manifest.write_text(json.dumps(raw), encoding="utf-8")
    before = {p.name: p.read_bytes() for p in inputs.iterdir()}
    result = cli("choice_compare", *COMPARE, "--completed-cases", manifest)
    assert result.returncode == 2 and not result.stdout and result.stderr
    assert all(secret not in result.stderr for secret in (b"secret", b"PRIVATE", b"Planetarium"))
    assert {p.name: p.read_bytes() for p in inputs.iterdir()} == before


def test_ab_from_two_manifests_and_mixed_sources_matches_archived_bytes(inputs: Path) -> None:
    a = inputs / "completed-manifest.json"
    alternate = {
        "ok": True, "answers": {"context_fit": {"type": "choice", "choice": "abstain"}},
    }
    (inputs / "b-response.json").write_text(json.dumps(alternate), encoding="utf-8")
    b = inputs / "b-manifest.json"
    data = json.loads(a.read_bytes())
    data["cases"][0]["choice_response"] = "b-response.json"
    b.write_text(json.dumps(data), encoding="utf-8")
    before = {p.name: p.read_bytes() for p in inputs.iterdir()}
    expected = cli("choice_ab", *COMPARE, "--a-completed-cases", a, "--b-completed-cases", b)
    cover = cli("choice_ab", *COMPARE, "--a-completed-cases", a, "--b-completed-cases", b, "--reply-coverage")
    assert (expected.returncode, expected.stderr) == (0, b"")
    assert (cover.returncode, cover.stderr) == (0, b"")
    assert {p.name: p.read_bytes() for p in inputs.iterdir()} == before
    old_archive, new_archive = inputs / "a.jsonl", inputs / "b.jsonl"
    for manifest, destination in ((a, old_archive), (b, new_archive)):
        records: list[str] = []
        for index, row in enumerate(json.loads(manifest.read_bytes())["cases"]):
            capture = inputs / f"{destination.stem}-capture-{index}.jsonl"
            result = cli("choice_capture", "--utterance-id", row["utterance_id"],
                         "--observation", inputs / row["observation"],
                         "--prepared-request", inputs / row["prepared_request"],
                         "--choice-response", inputs / row["choice_response"],
                         "--output", capture, "--allow-raw-text")
            assert (result.returncode, result.stdout, result.stderr) == (0, b"", b"")
            records.append(capture.name)
        index_file = inputs / f"{destination.stem}-assembly.json"
        manifest_data = json.loads((FIXTURES / "batch-manifest.json").read_bytes())
        manifest_data["captures"] = records
        index_file.write_text(json.dumps(manifest_data), encoding="utf-8")
        result = cli("choice_assemble", "--manifest", index_file, "--output", destination, "--allow-raw-text")
        assert (result.returncode, result.stdout, result.stderr) == (0, b"", b"")

    for mode in (
        ("--a-replays", old_archive, "--b-replays", new_archive),
        ("--a-completed-cases", a, "--b-replays", new_archive),
        ("--a-replays", old_archive, "--b-completed-cases", b),
    ):
        archived = cli("choice_ab", *COMPARE, *mode)
        assert (archived.returncode, archived.stdout, archived.stderr) == (0, expected.stdout, b"")
        archived_cover = cli("choice_ab", *COMPARE, *mode, "--reply-coverage")
        assert (archived_cover.returncode, archived_cover.stdout, archived_cover.stderr) == (0, cover.stdout, b"")

    report = json.loads(expected.stdout)
    assert report["coverage"] == {"both": 0, "a_only": 1, "b_only": 0, "neither": 1}
    assert report["common_selected"]["a"]["wer"] is None
    fallback = report["whole_cohort_top1_fallback"]
    assert fallback["a"]["reference_words"] == fallback["b"]["reference_words"] == 8
    assert fallback["a"]["edits"] + 1 == fallback["b"]["edits"]
    assert all(value not in expected.stdout + cover.stdout for value in (b"cue-01", b"Ursula", b"Planetarium"))


@pytest.mark.parametrize("mode", ["stale-request", "changed-scores", "missing-case", "bad-failure"])
def test_ab_from_manifests_refuses_invalid_or_mismatched_second_arm(inputs: Path, mode: str) -> None:
    a = inputs / "completed-manifest.json"
    b = inputs / "b-manifest.json"
    data = json.loads(a.read_bytes())
    row = data["cases"][0]
    if mode in ("stale-request", "changed-scores"):
        observation = json.loads((inputs / row["observation"]).read_bytes())
        if mode == "stale-request":
            observation["context"] = "PRIVATE_CHANGED_CONTEXT"
        else:
            observation["candidates"][0]["acoustic_score"] += 1
        row["observation"] = "b-observation.json"
        (inputs / row["observation"]).write_text(json.dumps(observation), encoding="utf-8")
    elif mode == "missing-case":
        data["cases"].pop()
    else:
        row["choice_response"] = "b-response.json"
        (inputs / row["choice_response"]).write_text('{"ok": false}', encoding="utf-8")
    b.write_text(json.dumps(data), encoding="utf-8")
    before = {p.name: p.read_bytes() for p in inputs.iterdir()}
    result = cli("choice_ab", *COMPARE, "--a-completed-cases", a, "--b-completed-cases", b)
    assert (result.returncode, result.stdout) == (2, b"")
    reasons = {
        "stale-request": b"prepared request arguments differ",
        "changed-scores": b"must have identical observations",
        "missing-case": b"1 missing",
        "bad-failure": b"completed failure needs a nonblank",
    }
    assert reasons[mode] in result.stderr and b"PRIVATE" not in result.stderr
    assert {p.name: p.read_bytes() for p in inputs.iterdir()} == before
