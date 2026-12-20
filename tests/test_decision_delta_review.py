"""Offline handoff CLI contract; Decision Delta's independent replay is in the recipe."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

DEMO = Path(__file__).resolve().parents[1] / "examples" / "decision-delta-review"


def invoke(*args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, "-B", "-S", "review.py", *args],
        cwd=DEMO, capture_output=True, timeout=10, check=False,
    )


def test_queue_advice_never_changes_blocked_result() -> None:
    for args, relation, queue in (
        (("--reply", "agree.json"), b"agrees", b'"scan_quality"'),
        (("--reply", "disagree.json"), b"disagrees", b'"evaluation_data"'),
        ((), b"unavailable", b"null"),
    ):
        result = invoke("fictional-delta.json", *args)
        assert (result.returncode, result.stderr) == (1, b"")
        assert b'"gate": "fail"' in result.stdout
        assert b'"gate_exit": 1' in result.stdout
        assert b'"operator_queue": "scan_quality"' in result.stdout
        assert b'"advisory_queue": ' + queue in result.stdout
        assert b'"advisory_status": "' + relation + b'"' in result.stdout
        assert b'"sha256"' not in result.stdout and b"smudge-02" not in result.stdout


def test_request_prepares_typed_choice_without_dispatch() -> None:
    result = invoke("fictional-delta.json", "--request")
    assert (result.returncode, result.stderr) == (1, b"")
    assert b'"type": "choice"' in result.stdout
    assert b'"reviewer"' in result.stdout and b'"abstain"' in result.stdout
    for omitted in (b'"sha256"', b"smudge-02", b'"transitions"', b"fixture.json"):
        assert omitted not in result.stdout


def test_rejection_is_not_unavailable_advice(tmp_path: Path) -> None:
    source = (DEMO / "fictional-delta.json").read_text(encoding="utf-8")
    altered = tmp_path / "PRIVATE-altered.json"
    altered.write_text(source.replace('"matched": 4', '"matched": 5'), encoding="utf-8")
    reply = tmp_path / "PRIVATE-reply.json"
    reply.write_text('{"ok": true, "answers": {"reviewer": {"choice": "PRIVATE-choice"}}}', encoding="utf-8")
    for params in (
        (str(altered),),
        ("fictional-delta.json", "--reply", str(reply)),
        ("fictional-delta.json", "--reply", str(reply.with_suffix(".missing"))),
    ):
        result = invoke(*params)
        assert (result.returncode, result.stdout) == (2, b"")
        assert result.stderr.startswith(b"INVALID:")
        assert b"PRIVATE" not in result.stderr


def test_explicit_failure_and_abstention_are_distinct(tmp_path: Path) -> None:
    reply = tmp_path / "reply.json"
    for payload, relation in (
        ('{"ok": false, "error": "fictional"}', b"recorded_failure"),
        ((DEMO / "agree.json").read_text(encoding="utf-8").replace("scan_quality", "SWAP")
         .replace("abstain", "scan_quality").replace("SWAP", "abstain"), b"recorded_abstention"),
    ):
        reply.write_text(payload, encoding="utf-8")
        result = invoke("fictional-delta.json", "--reply", str(reply))
        assert (result.returncode, result.stderr) == (1, b"")
        assert b'"advisory_queue": null' in result.stdout
        assert b'"advisory_status": "' + relation + b'"' in result.stdout


def render(*args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, "-B", "-S", "render.py", *args],
        cwd=DEMO, capture_output=True, timeout=15, check=False,
    )


def test_viewer_reproduces_three_real_receipts() -> None:
    result = render("--fictional")
    assert (result.returncode, result.stderr) == (0, b"")
    assert result.stdout == (DEMO / "fictional-review.html").read_bytes()
    for marker in (b"Blocked", b"Agrees", b"Disagrees", b"Unavailable", b"<details>"):
        assert marker in result.stdout
    assert b"<script" not in result.stdout and b"src=" not in result.stdout
    assert b"smudge-02" not in result.stdout and b"sha256" not in result.stdout


def test_viewer_rejects_mixed_gate_and_escapes_receipt_text(tmp_path: Path) -> None:
    first = invoke("fictional-delta.json", "--reply", "agree.json")
    assert first.returncode == 1
    one = tmp_path / "one.json"
    two = tmp_path / "two.json"
    one.write_bytes(first.stdout)
    two.write_bytes(first.stdout.replace(b'"matched": 4', b'"matched": 5'))
    mixed = render(str(one), str(two))
    assert (mixed.returncode, mixed.stdout) == (2, b"")
    marker = b"<img src=https://example.invalid/test>"
    two.write_bytes(first.stdout.replace(b'"from": "review"', b'"from": "' + marker + b'"'))
    escaped = render(str(two))
    assert escaped.returncode == 0
    assert marker not in escaped.stdout and b"&lt;img" in escaped.stdout
    two.write_bytes(first.stdout.replace(b'"matched": 4', b'"matched": 4, "matched": 5'))
    invalid = render(str(two))
    assert (invalid.returncode, invalid.stdout) == (2, b"")


def test_test_report_completeness_remains_independent_of_the_decision_gate() -> None:
    for name, outcome, extra_blocker in (
        ("test-full.json", b"verified_pass", False),
        ("test-partial.json", b"verified_block", True),
    ):
        for reply in (("agree.json", b"agrees"), ("disagree.json", b"disagrees")):
            result = invoke("fictional-delta.json", "--reply", reply[0], "--test-verification", name)
            assert (result.returncode, result.stderr) == (1, b"")
            assert b'"schema": "jev-fictional-release-review/v1"' in result.stdout
            assert b'"release_status": "blocked"' in result.stdout
            assert b'"decision_delta"' in result.stdout
            assert (b'"test_receipt"' in result.stdout) == extra_blocker
            assert b'"gate": "fail"' in result.stdout
            assert b'"advisory_status": "' + reply[1] + b'"' in result.stdout
            assert b'"outcome": "' + outcome + b'"' in result.stdout
            assert b'"runner_exit": 0' in result.stdout
            assert b'"sha256"' not in result.stdout


def test_missing_or_changed_test_verification_cannot_produce_a_review(tmp_path: Path) -> None:
    result_path = tmp_path / "PRIVATE-test.json"
    full = (DEMO / "test-full.json").read_text(encoding="utf-8")
    for source in ("", full.replace('"runner_exit": 0', '"runner_exit": null'),
                   full.replace('"passed": 2', '"passed": 1')):
        result_path.write_text(source, encoding="utf-8")
        result = invoke("fictional-delta.json", "--test-verification", str(result_path))
        assert (result.returncode, result.stdout) == (2, b"")
        assert b"INVALID:" in result.stderr and b"PRIVATE" not in result.stderr


def test_release_replay_rejects_unavailable_checkout_without_output(tmp_path: Path) -> None:
    absent = tmp_path / "PRIVATE missing checkout"
    result = subprocess.run(
        [sys.executable, "-B", "-S", DEMO / "replay_release.py",
         "--decision-delta", absent, "--test-receipt", absent],
        capture_output=True, timeout=10, check=False,
    )
    assert (result.returncode, result.stdout) == (2, b"")
    assert b"Decision Delta checkout" in result.stderr
    assert b"PRIVATE" not in result.stderr


def test_release_replay_distinguishes_matching_block_from_empty_stdout() -> None:
    result = subprocess.run(
        [sys.executable, "-B", "-S", "-c", """
import sys
from pathlib import Path
from replay_release import command, ReplayError
script = (sys.executable, '-I', '-S', '-c')
assert command('peer', (*script, 'print("{}"); raise SystemExit(1)'), Path.cwd(), 1).strip() == b'{}'
try:
    command('peer', (*script, 'raise SystemExit(1)'), Path.cwd(), 1)
except ReplayError as exc:
    assert 'empty output' in str(exc)
else:
    raise AssertionError('Accepted an empty verifier result')
"""],
        cwd=DEMO, capture_output=True, timeout=10, check=False,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, b"", b"")
