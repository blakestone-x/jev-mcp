"""Offline regression checks for the single-release handoff example."""

import json
import runpy
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO = Path("examples/handoff-claims")
audit = runpy.run_path(str(ROOT / DEMO / "claims.py"))["audit"]

APPROVAL = {"id": "a", "kind": "approve", "scope": "staging", "percent": 5}
RECEIPT = dict(APPROVAL, id="r", kind="receipt", approval="a")
RENEWAL = dict(APPROVAL, id="b", replaces="a")


def invoke(source: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, "-B", "-S", DEMO / "review.py", source, *args],
        cwd=ROOT, capture_output=True, timeout=10, check=False,
    )


def test_confirmation_needs_exact_receipt_after_current_approval() -> None:
    assert audit([APPROVAL, RECEIPT])[0]["status"] == "confirmed"
    assert audit([APPROVAL, RECEIPT, RENEWAL])[0]["status"] == "approved"
    for mismatch in (dict(RECEIPT, scope="production"), dict(RECEIPT, percent=10)):
        assert [r["status"] for r in audit([APPROVAL, mismatch])] == ["approved", "unsupported"]


def test_delayed_receipt_cannot_confirm_same_key_renewal(tmp_path: Path) -> None:
    path = tmp_path / "renewal.json"
    for target, expected in (("a", "approved"), ("b", "confirmed")):
        events = [APPROVAL, RENEWAL, dict(RECEIPT, approval=target)]
        path.write_text(json.dumps({"events": events, "draft": "5% in staging"}), encoding="utf-8")
        result = invoke(path)
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)["rows"] == [
            {"scope": "staging", "percent": 5, "status": expected, "evidence": ["a", "b", "r"]},
        ]


def test_repetition_is_not_proof_and_disputes_survive_new_evidence() -> None:
    summaries = [dict(APPROVAL, id=f"s{i}", kind="summary") for i in range(3)]
    assert audit(summaries)[0]["status"] == "unsupported"
    dispute = dict(APPROVAL, id="d", kind="dispute")
    assert audit([APPROVAL, dispute, RENEWAL, dict(RECEIPT, approval="b")])[0]["status"] == "disputed"


def test_supersession_records_the_replacement_even_after_late_receipt() -> None:
    replacement = dict(RENEWAL, scope="production")
    assert audit([APPROVAL, replacement, RECEIPT]) == [
        {"scope": "staging", "percent": 5, "status": "superseded", "evidence": ["a", "b", "r"]},
        {"scope": "production", "percent": 5, "status": "approved", "evidence": ["b"]},
    ]


def test_invalid_records_produce_no_report(tmp_path: Path) -> None:
    source = tmp_path / "input.json"
    for events in (
        [],
        [APPROVAL, APPROVAL],
        [RENEWAL],
        [RECEIPT, APPROVAL],
        [APPROVAL, dict(APPROVAL, id="r", kind="receipt")],
        [APPROVAL, dict(RECEIPT, approval="unknown")],
        [APPROVAL, dict(APPROVAL, id="s", kind="summary"), dict(RECEIPT, approval="s")],
        [APPROVAL, dict(RENEWAL, approval="a")],
        [APPROVAL, dict(RECEIPT, kind="suggest")],
        [APPROVAL, dict(RECEIPT, kind="summary")],
        [APPROVAL, dict(RECEIPT, kind="dispute")],
        [APPROVAL, dict(APPROVAL, id="b")],
        [APPROVAL, RENEWAL, dict(RENEWAL, id="c")],
        [APPROVAL, dict(RECEIPT, replaces="a")],
        [dict(APPROVAL, percent=True)],
        [dict(APPROVAL, percent=0)],
        [dict(APPROVAL, percent=101)],
        [dict(APPROVAL, id="café")],
        [dict(APPROVAL, proof=True)],
    ):
        source.write_text(json.dumps({"events": events, "draft": "Synthetic draft"}), encoding="utf-8")
        result = invoke(source)
        assert (result.returncode, result.stdout) == (2, b""), events
        assert result.stderr and b"Traceback" not in result.stderr


def test_draft_label_does_not_rewrite_the_record(tmp_path: Path) -> None:
    source = DEMO / "fictional.json"
    case = json.loads((ROOT / source).read_bytes())
    plain = invoke(source)
    request = invoke(source, "--request")
    replay = invoke(source, "--reply", str(DEMO / "scripted.json"))
    for result in (plain, request, replay):
        assert (result.returncode, result.stderr) == (0, b"")

    args = json.loads(request.stdout)
    assert set(args) == {"state", "questions"} and args["state"] == case["draft"]
    question = args["questions"]["draft_claim"]
    assert question["type"] == "choice"
    assert set(question["criteria"]) == {"production_10", "staging_5", "production_5", "abstain"}

    assert json.loads(plain.stdout)["advisory"] == "not_supplied"
    rows = json.loads(plain.stdout)["rows"]
    assert [row["status"] for row in rows] == ["superseded", "confirmed", "disputed"]
    assert json.loads(replay.stdout) == {"rows": rows, "advisory": "production_5"}

    case["events"] = [e for e in case["events"] if e["kind"] != "receipt"]
    altered = tmp_path / "without-receipt.json"
    altered.write_text(json.dumps(case), encoding="utf-8")
    rerun = invoke(altered, "--reply", str(DEMO / "scripted.json"))
    assert rerun.returncode == 0
    assert json.loads(rerun.stdout)["rows"][1] == {
        "scope": "staging", "percent": 5, "status": "approved", "evidence": ["approve-stage"],
    }


def test_rejects_stale_request_or_unoffered_choice(tmp_path: Path) -> None:
    path = tmp_path / "recording.json"
    for stale in (True, False):
        recording = json.loads((ROOT / DEMO / "scripted.json").read_bytes())
        if stale:
            recording["request"]["state"] = "Another draft."
        else:
            recording["reply"]["answers"]["draft_claim"]["choice"] = "production_100"
        path.write_text(json.dumps(recording), encoding="utf-8")
        result = invoke(DEMO / "fictional.json", "--reply", str(path))
        assert (result.returncode, result.stdout) == (2, b"")
