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
