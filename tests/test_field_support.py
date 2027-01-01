"""Offline field-support CLI contracts using only the fictional museum call."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "examples/field-support"
CASE, EAGER, CAREFUL = HERE / "fictional.json", HERE / "eager.json", HERE / "careful.json"
REQUEST = ("--request", "--allow-raw-text")


def cli(*args: str | Path, status: int = 0) -> bytes:
    proc = subprocess.run([sys.executable, "-B", "-S", "-m", "jev_mcp.field_support", *args],
                          cwd=ROOT, capture_output=True, timeout=15)
    assert proc.returncode == status, proc.stderr
    if status == 2:
        assert not proc.stdout and proc.stderr
    else:
        assert not proc.stderr
    private = proc.stderr + (b"" if "--request" in args else proc.stdout)
    for marker in (b"clockwork whale", b"Does the caller", b"PRIVATE", b"Traceback"):
        assert marker not in private
    return proc.stdout


def test_request_requires_consent_and_is_blind_to_review(tmp_path: Path) -> None:
    cli(CASE, "--request", status=2)
    cli(CASE, "--capture", EAGER, "--allow-raw-text", status=2)
    cli(CASE, *REQUEST, "--fail-unsupported", status=2)
    request = json.loads(cli(CASE, *REQUEST))
    assert request == json.loads(EAGER.read_bytes())["arguments"]
    case = json.loads(CASE.read_bytes())
    fields = case["fields"]
    fields["guided_tour"]["expected"] = "no"
    fields["school_group"]["support"] = "unmentioned"
    path = tmp_path / "case.json"
    path.write_bytes(json.dumps(case).encode())
    assert json.loads(cli(path, *REQUEST)) == request
    fields["school_group"]["expected"] = "yes"
    path.write_bytes(json.dumps(case).encode())
    cli(path, *REQUEST, status=2)


def test_gate_reports_inferred_and_unmentioned_fills_separately() -> None:
    for capture, fills, outcome in ((EAGER, 1, "unsupported"), (CAREFUL, 0, "withheld")):
        report = cli(CASE, "--capture", capture)
        assert cli(CASE, "--capture", capture, "--fail-unsupported", status=fills) == report
        data = json.loads(report)
        assert set(data) == {"schema", "totals", "rows"}
        assert data["schema"] == "jev-field-report/v1"
        assert data["totals"] == {
            "explicit": 2, "inferred": 1, "unmentioned": 1, "correct": 2, "wrong": 0, "missed": 0,
            "inferred_fills": fills, "unmentioned_fills": fills, "unsupported_fills": 2 * fills,
        }
        assert sorted(data["rows"], key=lambda row: row["field"]) == [
            {"field": "audio_guide", "support": "explicit", "outcome": "correct"},
            {"field": "guided_tour", "support": "explicit", "outcome": "correct"},
            {"field": "lunch_room", "support": "unmentioned", "outcome": outcome},
            {"field": "school_group", "support": "inferred", "outcome": outcome},
        ]


def test_wrong_and_missed_are_not_unsupported_or_missing_answers(tmp_path: Path) -> None:
    path = tmp_path / "PRIVATE.json"
    capture = json.loads(CAREFUL.read_bytes())
    answers = capture["reply"]["answers"]
    answers["audio_guide"]["choice"] = "yes"
    answers["guided_tour"]["choice"] = "abstain"
    path.write_bytes(json.dumps(capture).encode())
    report = json.loads(cli(CASE, "--capture", path, "--fail-unsupported"))
    totals = report["totals"]
    assert (totals["wrong"], totals["missed"], totals["unsupported_fills"]) == (1, 1, 0)
    del answers["guided_tour"]
    path.write_bytes(json.dumps(capture).encode())
    cli(CASE, "--capture", path, status=2)


def test_reject_stale_failed_duplicate_or_invalid_captures(tmp_path: Path) -> None:
    path = tmp_path / "PRIVATE.json"
    raw = json.dumps(json.loads(EAGER.read_bytes()))
    for old, new in (("clockwork whale", "PRIVATE"), ('"ok": true', '"ok": 1'),
                     ('"ok": true', '"ok": false'),
                     ('"choice": "yes"', '"choice": "PRIVATE", "choice": "yes"'),
                     ('"choice": "yes"', '"choice": "PRIVATE"')):
        assert old in raw
        path.write_bytes(raw.replace(old, new, 1).encode())
        cli(CASE, "--capture", path, status=2)
