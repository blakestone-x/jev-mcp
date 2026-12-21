"""Exercise exact local transfer/request pairing through the public offline CLI."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEMO = Path("examples/transfer-continuity")
A = DEMO / "fictional.json"
B = DEMO / "swapped-origin.json"


def _run(*args: str | Path) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([sys.executable, "-B", "-S", *args], cwd=ROOT, capture_output=True, check=False, timeout=30)


def _cli(trace: Path, *args: str | Path) -> subprocess.CompletedProcess[bytes]:
    return _run("-m", "jev_mcp.transfer_continuity", trace, *args)


def _load(path: Path) -> dict[str, Any]:
    return json.loads((ROOT / path).read_bytes())


def _write(path: Path, value: object) -> Path:
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def _pairing(trace: Path, base: Path) -> dict[str, Any]:
    request = base / "request.json"
    proc = _cli(trace, "--request-output", request, "--allow-raw-text")
    assert (proc.returncode, proc.stderr) == (0, b"")
    return {
        "schema": "jev-transfer-continuity-pairing/v1",
        "trace": _load(trace), "request": _load(request),
        "reply": {"ok": True, "answers": {"resource": {"type": "choice", "choice": "gallery_map"}}},
    }


def _refused(response: subprocess.CompletedProcess[bytes], stage: bytes) -> None:
    assert (response.returncode, response.stdout) == (2, b"")
    assert stage in response.stderr and b"do-not-echo" not in response.stderr


def test_one_command_uses_real_scoping_and_refuses_swapped_pairing() -> None:
    demo = _run(DEMO / "replay_advice.py")
    assert (demo.returncode, demo.stderr) == (0, b"")
    result = json.loads(demo.stdout)
    assert result["basis"] == "scripted_reply_fixtures_no_provider"
    for side, trace, label in (("a", A, "gallery_map"), ("b", B, "workshop_info")):
        direct = _cli(trace)
        assert (direct.returncode, direct.stderr) == (0, b"")
        assert result[side]["evidence"] == json.loads(direct.stdout)
        assert result[side]["advisory"] == {"status": "suggested", "resource": label}
    assert result["a_on_b"] == {"status": "wrong_trace_refused", "exit": 2}
    for fixture in (A, B):
        assert all(
            e["text"].encode() not in demo.stdout for e in _load(fixture)["events"] if "text" in e
        )


def test_complete_trace_binding_even_when_args_and_evidence_are_unchanged(tmp_path: Path) -> None:
    archived = _write(tmp_path / "pairing.json", _pairing(A, tmp_path))
    _refused(_cli(B, "--review", archived), b"current transfer trace")

    altered = _load(A)
    altered["events"][5]["text"] = "do-not-echo: unrelated caller wording changed"
    changed = _write(tmp_path / "edited.json", altered)
    second_request = tmp_path / "second.json"
    prep = _cli(changed, "--request-output", second_request, "--allow-raw-text")
    assert (prep.returncode, prep.stderr) == (0, b"")
    assert second_request.read_bytes() == (tmp_path / "request.json").read_bytes()
    _refused(_cli(changed, "--review", archived), b"current transfer trace")

    altered["through_offset"] += 1
    altered["events"].append({"offset": 10, "kind": "start", "call": "new-call", "leg": "new-leg"})
    updated = _write(tmp_path / "later.json", altered)
    _refused(_cli(updated, "--review", archived), b"current transfer trace")
    reordered = _write(tmp_path / "reordered.json", dict(reversed(list(_load(A).items()))))
    assert _cli(A, "--review", archived).stdout == _cli(reordered, "--review", archived).stdout != b""


def test_request_and_type_drift_fail_before_advice(tmp_path: Path) -> None:
    pairing = _pairing(A, tmp_path)
    request = pairing["request"]
    request["evidence"]["current_evidence"][0]["seq"] = True  # Python True == 1, but different JSON types.
    _refused(_cli(A, "--review", _write(tmp_path / "review.json", pairing)), b"current scoped request")
    request["evidence"]["current_evidence"][0]["seq"] = 1
    request["arguments"]["state"]["finalized_current_leg"][0]["text"] = "do-not-echo"
    _refused(_cli(A, "--review", _write(tmp_path / "review.json", pairing)), b"current scoped request")
    request["arguments"] = _load(tmp_path / "request.json")["arguments"]
    resource = request["arguments"]["questions"]["resource"]
    resource["criteria"] = dict(reversed(list(resource["criteria"].items())))
    _refused(_cli(A, "--review", _write(tmp_path / "review.json", pairing)), b"current scoped request")
    pairing["request"] = _load(tmp_path / "request.json")
    pairing["trace"]["events"][0]["offset"] = True
    _refused(_cli(A, "--review", _write(tmp_path / "review.json", pairing)), b"current transfer trace")


def test_saved_reply_only_accepts_successful_typed_offered_choice_or_abstain(tmp_path: Path) -> None:
    pairing = _pairing(A, tmp_path)
    path = tmp_path / "review.json"
    for bad, reason in (
        ({"ok": False, "error": "do-not-echo"}, b"successful saved application reply"),
        ({"ok": True, "error": "do-not-echo"}, b"successful saved application reply"),
        ({"ok": 1, "answers": {"resource": {"type": "choice", "choice": "gallery_map"}}},
         b"successful saved application reply"),
        ({"ok": True, "answers": {"resource": {"type": "score", "choice": "gallery_map"}}}, b"unoffered or untyped"),
        ({"ok": True, "answers": {"resource": {"type": "choice", "choice": "do-not-echo"}}}, b"unoffered or untyped"),
        ({"ok": True, "answers": {"other": {"type": "choice", "choice": "gallery_map"}}}, b"saved answer set"),
    ):
        pairing["reply"] = bad
        _refused(_cli(A, "--review", _write(path, pairing)), reason)
    pairing["reply"] = {"ok": True, "answers": {"resource": {"type": "choice", "choice": "abstain"}}}
    result = _cli(A, "--review", _write(path, pairing))
    assert (result.returncode, result.stderr) == (0, b"")
    assert json.loads(result.stdout)["advisory"] == {"status": "abstained", "resource": None}

    _refused(_cli(A, "--review", _write(path, pairing["reply"])), b"local transfer pairing")
    pairing["foreign"] = None
    _refused(_cli(A, "--review", _write(path, pairing)), b"local transfer pairing")
    path.write_text('{"schema": "wrong", "schema": "do-not-echo"}', encoding="utf-8")
    _refused(_cli(A, "--review", path), b"unique keys")
    path.write_bytes(b" " * (256 * 1024 + 1))
    _refused(_cli(A, "--review", path), b"exceeds 256 KiB")


def test_valid_nonoffered_checkpoint_cannot_be_given_advice(tmp_path: Path) -> None:
    trace = _load(A)
    trace["events"] = trace["events"][:-1]
    trace["through_offset"] -= 1
    path = _write(tmp_path / "short.json", trace)
    saved = _write(tmp_path / "review.json", _pairing(path, tmp_path))
    _refused(_cli(path, "--review", saved), b"did not offer a Choice")
