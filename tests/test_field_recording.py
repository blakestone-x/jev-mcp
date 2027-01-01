"""Replay saved fictional jev_ask results through both offline CLIs."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "examples/field-support"
FIELD = ("jev_mcp.field_support", HERE / "fictional.json")
CALLER = ("jev_mcp.caller_contrast", HERE / "turns.json")
ARGS, RESULT = HERE / "recorded-args.json", HERE / "recorded-result.json"


def cli(*args: str | Path, status: int = 0) -> bytes:
    proc = subprocess.run([sys.executable, "-B", "-S", "-m", *args], cwd=ROOT, capture_output=True, timeout=15)
    assert proc.returncode == status, proc.stderr
    if status == 2:
        assert not proc.stdout and proc.stderr
    else:
        assert not proc.stderr
    for marker in (b"PRIVATE", b"Traceback", b"lunch room", b"clockwork whale", b"fictional-script", b"latency_ms"):
        assert marker not in proc.stdout + proc.stderr
    return proc.stdout


def test_field_recording_preserves_report_and_gate() -> None:
    recorded = ("--recorded", ARGS, RESULT)
    projected = ("--capture", HERE / "eager.json")
    expected = cli(*FIELD, *projected)
    assert cli(*FIELD, *recorded) == cli(*FIELD, *recorded, "--fail-unsupported", status=1) == expected
    cli(*FIELD, *recorded, *recorded, status=2)
    cli(*FIELD, *recorded, *projected, status=2)
    cli(*FIELD, *recorded, "--allow-raw-text", status=2)


def test_validate_before_discarding_metadata(tmp_path: Path) -> None:
    path = tmp_path / "PRIVATE.json"
    stale = json.loads(ARGS.read_bytes())
    stale["state"]["transcript"] += " PRIVATE"
    path.write_bytes(json.dumps(stale).encode())
    cli(*FIELD, "--recorded", path, RESULT, status=2)
    for key, value in (("confidence", True), ("probabilities", {"yes": -0.1}),
                       ("probabilities", {"PRIVATE": 0.2}), ("probabilities", {"yes": 0.1, "no": 0.9})):
        result = json.loads(RESULT.read_bytes())
        result["answers"]["guided_tour"][key] = value
        path.write_bytes(json.dumps(result).encode())
        cli(*FIELD, "--recorded", ARGS, path, status=2)
    invalid: dict[str, object] = {"ok": 1, "latency_ms": float("inf"), "usage": {}, "answers": {}, "PRIVATE": 0}
    for key, value in invalid.items():
        result = json.loads(RESULT.read_bytes())
        result[key] = value
        path.write_bytes(json.dumps(result).encode())
        cli(*FIELD, "--recorded", ARGS, path, status=2)


def recordings(directory: Path, fixture: Path) -> list[str | Path]:
    captures = json.loads(fixture.read_bytes())
    options: list[str | Path] = []
    for name in ("no_to_yes", "no", "prompt_only", "yes_to_no", "yes"):
        request, reply = directory / name, directory / f"{name}.result"
        request.write_bytes(json.dumps(captures[name]["arguments"], sort_keys=True).encode())
        decision = captures[name]["reply"]["answers"]["decision"]
        result = json.loads(RESULT.read_bytes())
        result["answers"] = {"decision": dict(decision, confidence=0.8, probabilities={decision["choice"]: 0.8})}
        reply.write_bytes(json.dumps(result).encode())
        options.extend(("--recorded", request, reply))
    return options


def test_shuffled_caller_recordings_match_projected_captures(tmp_path: Path) -> None:
    for name, status in (("corrected.json", 0), ("sticky.json", 1)):
        fixture = HERE / name
        expected = cli(*CALLER, "--captures", fixture, status=status)
        assert cli(*CALLER, *recordings(tmp_path, fixture), status=status) == expected


def test_caller_requires_distinct_requests_and_physical_replies(tmp_path: Path) -> None:
    options = recordings(tmp_path, HERE / "corrected.json")
    cli(*CALLER, *options[:-3], status=2)
    yes = tmp_path / "yes"
    original = yes.read_bytes()
    yes.write_bytes((tmp_path / "no_to_yes").read_bytes())
    cli(*CALLER, *options, status=2)
    yes.write_bytes(original)
    # Identical votes in separate files pass above. Reusing a single reply through an alias must fail.
    reply = tmp_path / "yes.result"
    reply.unlink()
    reply.hardlink_to(tmp_path / "no_to_yes.result")
    cli(*CALLER, *options, status=2)
