"""Exercise the reference-free preparation CLI and receipt-checked scoring."""

from __future__ import annotations

import json
import os
import runpy
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples" / "paired"
EXPORT = DATA / "moonshine.jsonl"


@pytest.fixture
def trial(tmp_path: Path) -> Path:
    runpy.run_path(str(DATA / "context_trial_demo.py"))["fixtures"](tmp_path)
    return tmp_path


def cli(directory: Path, *extra: str | Path, score: bool = False, status: int = 0, export: Path = EXPORT) -> bytes:
    module = "jev_mcp.context_trial" if score else "jev_mcp.context_prepare"
    args: list[str | Path] = ["--moonshine", export, "--plan", directory / "plan.jsonl"]
    if score:
        args.extend(["--references", DATA / "references.jsonl", "--neutral", directory / "neutral.json",
                     "--prior", directory / "prior.json"])
    result = subprocess.run(
        [sys.executable, "-B", "-S", "-m", module, *args, *extra], cwd=ROOT, capture_output=True, timeout=10,
    )
    assert result.returncode == status, result.stderr
    assert bool(result.stderr) == (status == 2)
    if status == 2:
        assert not result.stdout
    for marker in (b"PRIVATE", b"wind-03", b"Quiet.", b"weather station", b"Traceback"):
        assert marker not in result.stdout + result.stderr
    return result.stdout


def test_receipt_binds_exact_inputs_and_reproducible_private_packets(trial: Path) -> None:
    receipt = cli(trial)
    packets = trial / "PRIVATE.jsonl"
    assert cli(trial, "--requests", packets, "--allow-raw-text") == receipt
    if os.name == "posix":
        assert packets.stat().st_mode & 0o077 == 0
    raw = packets.read_bytes()
    assert raw == (trial / "requests.jsonl").read_bytes()
    assert json.loads(receipt) == {
        "schema": "jev-context-plan/v1", "cases": 3,
        "export_sha256": sha256(EXPORT.read_bytes()).hexdigest(),
        "plan_sha256": sha256((trial / "plan.jsonl").read_bytes()).hexdigest(),
        "requests_sha256": sha256(raw).hexdigest(),
    }
    rows = [json.loads(line) for line in raw.splitlines()]
    assert len(rows) == 6
    assert all(set(row) == {"utterance_id", "arm", "observation", "prepared_request"} for row in rows)
    assert {(row["utterance_id"], row["arm"]) for row in rows} == {
        (key, arm) for key in ("wind-03", "bell-01", "box-02") for arm in ("neutral", "prior")
    }


def test_raw_output_requires_consent_and_new_path(trial: Path) -> None:
    dest = trial / "PRIVATE.jsonl"
    cli(trial, "--requests", dest, status=2)
    cli(trial, "--allow-raw-text", status=2)
    cli(trial, "--references", DATA / "references.jsonl", status=2)
    assert not dest.exists()
    dest.write_bytes(b"keep")
    cli(trial, "--requests", dest, "--allow-raw-text", status=2)
    assert dest.read_bytes() == b"keep"


def test_bad_plan_never_exports_partial_packets(trial: Path) -> None:
    path = trial / "plan.jsonl"
    original = path.read_bytes()
    dest = trial / "PRIVATE.jsonl"
    for bad in (original + b'{"PRIVATE":', original.replace(b"8000", b"true"), original.splitlines()[0]):
        path.write_bytes(bad)
        cli(trial, "--requests", dest, "--allow-raw-text", status=2)
        assert not dest.exists()


def test_saved_receipt_detects_coordinated_score_drift(trial: Path) -> None:
    receipt = trial / "receipt.json"
    original = cli(trial, score=True)
    assert cli(trial, "--receipt", receipt, score=True) == original
    plan = trial / "plan.jsonl"
    rows = [json.loads(line) for line in plan.read_bytes().splitlines()]
    rows[0]["acoustic_scores"][0] -= 1
    plan.write_bytes(b"".join(json.dumps(row).encode() + b"\n" for row in rows))
    for arm in ("prior", "neutral"):
        path = trial / f"{arm}-{rows[0]['utterance_id']}-obs.json"
        obs = json.loads(path.read_bytes())
        obs["candidates"][0]["acoustic_score"] -= 1
        path.write_text(json.dumps(obs), encoding="utf-8")
    assert cli(trial, score=True) == original
    cli(trial, "--receipt", receipt, score=True, status=2)


def test_each_receipt_digest_is_required(trial: Path) -> None:
    saved = json.loads(cli(trial))
    path = trial / "PRIVATE.json"
    for key in ("plan_sha256", "export_sha256", "requests_sha256"):
        path.write_text(json.dumps({**saved, key: "0" * 64}), encoding="utf-8")
        cli(trial, "--receipt", path, score=True, status=2)


def test_replay_and_manifest_budgets_prevent_unusable_exports(tmp_path: Path) -> None:
    export = tmp_path / "moonshine.jsonl"
    plan = tmp_path / "plan.jsonl"
    dest = tmp_path / "PRIVATE.jsonl"
    source = EXPORT.read_bytes().splitlines()[0]
    with export.open("wb") as beams, plan.open("wb") as plans:
        for n in range(128):
            key = f"case-{n:03d}"
            beams.write(source.replace(b"wind-03", key.encode()) + b"\n")
            # 1,920 UTF-8 bytes per prior fit the plan but not the replay with observations.
            row = {"utterance_id": key, "prior_context": "🌳" * 480, "acoustic_scores": [8000, 7800]}
            plans.write(json.dumps(row, ensure_ascii=False).encode() + b"\n")
    assert max(export.stat().st_size, plan.stat().st_size) < 262_144
    cli(tmp_path, "--requests", dest, "--allow-raw-text", export=export, status=2)
    assert not dest.exists()
    plan.write_bytes(plan.read_bytes().replace("🌳".encode(), b"x"))
    assert json.loads(cli(tmp_path, export=export))["cases"] == 128
    # Same small beams, but 29-character IDs exceed the 16 KiB manifest budget.
    for path in (export, plan):
        path.write_bytes(path.read_bytes().replace(b"case-", b"a" * 26))
    cli(tmp_path, "--requests", dest, "--allow-raw-text", export=export, status=2)
    assert not dest.exists()
