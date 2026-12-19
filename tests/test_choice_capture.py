"""Exercise the opt-in capture at its real offline CLI and replay consumer."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path
from typing import cast

import pytest

from jev_mcp.choice_capture import pack_replay

ROOT = Path(__file__).resolve().parents[1]
OBSERVATION = {
    "schema": "jev-nbest/v1", "context": "PRIVATE FICTIONAL OBSERVATION: café",
    "candidates": [
        {"id": "h1", "text": "Blue kite", "acoustic_score": 9000},
        {"id": "h2", "text": "Blue light", "acoustic_score": 8900},
    ],
}
APP_SELECTION = {"ok": True, "answers": {"context_fit": {
    "type": "choice", "choice": "h2", "confidence": 0.9,
    "probabilities": {"h1": 0.05, "h2": 0.9, "abstain": 0.05},
}}, "model": "fictional"}
APP_ABSTENTION = {"ok": True, "answers": {"context_fit": {"type": "choice", "choice": "abstain"}}}
APP_FAILURE = {"ok": False, "status": 504, "error": "PRIVATE FICTIONAL APPLICATION ERROR"}


def _json(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


def _invoke(module: str, *args: str | Path) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([sys.executable, "-B", "-S", "-m", f"jev_mcp.{module}", *args],
                          cwd=ROOT, capture_output=True, timeout=10)


def _capture(tmp: Path, observation: bytes, response: bytes, *extra: str,
             approve: bool = True, output: Path | None = None, ident: str = "case-01",
             ) -> tuple[subprocess.CompletedProcess[bytes], Path]:
    obs, app = tmp / "PRIVATE-obs.json", tmp / "PRIVATE-app.json"
    obs.write_bytes(observation)
    app.write_bytes(response)
    out = output if output is not None else tmp / "PRIVATE-new.jsonl"
    return _invoke("choice_capture", "--utterance-id", ident, "--observation", obs, "--choice-response", app,
                   "--output", out, *(("--allow-raw-text",) if approve else ()), *extra), out


@pytest.mark.parametrize(("response", "reason", "rank"), [
    (APP_SELECTION, "context_override", 2),
    (APP_ABSTENTION, "context_abstains", None),
    (APP_FAILURE, "invalid_choice", None),
])
def test_cli_and_real_compare_preserve_actual_outcomes(
    tmp_path: Path, response: dict[str, object], reason: str, rank: int | None,
) -> None:
    result, out = _capture(tmp_path, _json(OBSERVATION), _json(response))
    assert (result.returncode, result.stdout, result.stderr) == (0, b"", b"")
    raw = out.read_bytes()
    assert raw == pack_replay("case-01", _json(OBSERVATION), _json(response), allow_raw_text=True)
    assert raw.count(b"\n") == 1 and raw.endswith(b"\n")
    assert json.loads(raw) == {"utterance_id": "case-01", "observation": OBSERVATION, "choice_response": response}
    if os.name == "posix":
        assert stat.S_IMODE(out.stat().st_mode) & ~0o600 == 0

    audio, refs, terms = (tmp_path / name for name in ("synthetic.jsonl", "refs.jsonl", "glossary.json"))
    audio.write_bytes(_json({"utterance_id": "case-01", "pred_text": "Blue kite",
                             "beams": [["Blue kite", -1], ["Blue light", -2]]}) + b"\n")
    refs.write_bytes(_json({"utterance_id": "case-01", "reference": "Blue light"}) + b"\n")
    terms.write_bytes(_json({"schema": "jev-exact-glossary/v1", "phrases": ["Blue light"]}))
    compare = _invoke("choice_compare", "--nemo", audio, "--references", refs, "--glossary", terms,
                      "--choice-replays", out)
    assert compare.returncode == 0 and not compare.stderr and b"PRIVATE" not in compare.stdout
    data = json.loads(compare.stdout)
    assert data["outcomes"][0]["choice"] == {"reason": reason, "selected_rank": rank,
                                             "choice_edits": 0 if rank else None}


@pytest.mark.parametrize(("obs", "response"), [
    (_json(OBSERVATION), b'{"ok":false}'),
    (_json(OBSERVATION), b'{"ok":false,"error":"PRIVATE","answers":{}}'),
    (_json(OBSERVATION), b'{"jsonrpc":"2.0","result":{"ok":false,"error":"PRIVATE"}}'),
    (_json(OBSERVATION), b'{"ok":true,"answers":{"context_fit":{"type":"choice","choice":"h2"}}}'),
    (_json(OBSERVATION), b'{"ok":true,"answers":{"context_fit":{"type":"choice","choice":"h9"}}}'),
    (_json(OBSERVATION), b'{"ok":false,"error":"PRIVATE","error":"duplicate"}'),
    (_json(OBSERVATION), b'{"ok":false,"error":"PRIVATE","meta":{"label":1,"label":2}}'),
    (_json(OBSERVATION), b'{"ok":false,"error":"PRIVATE","meta":[1e900]}'),
    (_json(OBSERVATION), b'{"ok":false,"error":"PRIVATE","meta":[NaN]}'),
    (_json(OBSERVATION), b'{"ok":false,"error":"PRIVATE","meta":"\\ud800"}'),
    (_json(OBSERVATION), b'{"ok":false,"error":"PRIVATE\xff"}'),
    (_json(OBSERVATION), b'{"ok":false,"error":"PRIVATE","field":' + b"[" * 100 + b"0" + b"]" * 100 + b"}"),
    (_json(OBSERVATION), b'{"ok":false,"error":"PRIVATE"}' + b" " * 16_384),
    (_json(OBSERVATION), b'{"ok":false,"error":"' + b"x" * 16_250 + b'"}'),  # Combined row too large.
    (_json(OBSERVATION), b""),
    (b'{"schema":"PRIVATE","schema":"jev-nbest/v1"}', _json(APP_FAILURE)),
    (_json(OBSERVATION).replace(b"h2", b"h3"), _json(APP_FAILURE)),
    (_json(OBSERVATION).replace(b"8900", b"9900"), _json(APP_FAILURE)),
])
def test_bad_payload_is_refused_before_creation(tmp_path: Path, obs: bytes, response: bytes) -> None:
    result, out = _capture(tmp_path, obs, response)
    assert result.returncode == 2 and not result.stdout and b"PRIVATE" not in result.stderr
    assert b"Traceback" not in result.stderr and not out.exists()


def test_consent_and_unknown_cli_arguments_never_echo(tmp_path: Path) -> None:
    for opts, approve, ident in [((), False, "case-01"), (("PRIVATE EXTRA",), True, "case-01"),
                                 ((), True, "PRIVATE BAD ID")]:
        result, out = _capture(tmp_path, _json(OBSERVATION), _json(APP_FAILURE), *opts, approve=approve, ident=ident)
        assert result.returncode == 2 and not result.stdout and b"PRIVATE" not in result.stderr
        assert not out.exists()
    with pytest.raises(ValueError, match="explicit raw-text approval"):
        pack_replay("case-01", _json(OBSERVATION), _json(APP_FAILURE))


def test_no_clobber_when_destination_is_file_or_input_or_directory(tmp_path: Path) -> None:
    existing = tmp_path / "PRIVATE-existing.jsonl"
    existing.write_bytes(b"original\n")
    for destination in (existing, tmp_path / "PRIVATE-obs.json", tmp_path, tmp_path / "absent" / "PRIVATE-new.jsonl"):
        result, _ = _capture(tmp_path, _json(OBSERVATION), _json(APP_FAILURE), output=destination)
        assert result.returncode == 2 and not result.stdout and b"PRIVATE" not in result.stderr
        assert existing.read_bytes() == b"original\n"
        assert (tmp_path / "PRIVATE-obs.json").read_bytes() == _json(OBSERVATION)
        assert not (tmp_path / "absent").exists()


@pytest.mark.parametrize("dangling", [True, False])
def test_existing_output_symlink_is_not_followed(tmp_path: Path, dangling: bool) -> None:
    target = tmp_path / "target"
    if not dangling:
        target.write_bytes(b"original\n")
    link = tmp_path / "PRIVATE-replay.jsonl"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("platform cannot create local symlinks")
    result, _ = _capture(tmp_path, _json(OBSERVATION), _json(APP_FAILURE), output=link)
    assert result.returncode == 2 and not result.stdout and b"PRIVATE" not in result.stderr
    assert link.is_symlink()
    if dangling:
        assert not target.exists()
    else:
        assert target.read_bytes() == b"original\n"


@pytest.mark.skipif(os.name != "nt", reason="Windows named file streams")
def test_windows_does_not_create_an_alternate_output_stream(tmp_path: Path) -> None:
    existing = tmp_path / "normal.txt"
    existing.write_bytes(b"original\n")
    stream = tmp_path / "normal.txt:sensitive"
    result, _ = _capture(tmp_path, _json(OBSERVATION), _json(APP_FAILURE), output=stream)
    assert result.returncode == 2 and not result.stdout and b"normal.txt" not in result.stderr
    assert existing.read_bytes() == b"original\n"
    assert not stream.exists()


def test_parsed_row_has_semantic_json_content_not_input_formatting() -> None:
    raw = pack_replay("case-01", b"\r\n" + _json(OBSERVATION) + b"\r\n", _json(APP_FAILURE),
                      allow_raw_text=True)
    data = cast(dict[str, object], json.loads(raw))
    assert data["observation"] == OBSERVATION and data["choice_response"] == APP_FAILURE
    assert b"caf\xc3\xa9" in raw and b"\r" not in raw


def test_output_line_inclusive_limit(tmp_path: Path) -> None:
    response: dict[str, object] = {"ok": False, "error": "x"}
    size = len(pack_replay("case-01", _json(OBSERVATION), _json(response), allow_raw_text=True)) - 1
    response["error"] = "x" * (1 + 16_384 - size)
    result, out = _capture(tmp_path, _json(OBSERVATION), _json(response))
    assert result.returncode == 0 and len(out.read_bytes()) == 16_385
    response["error"] = "x" * (2 + 16_384 - size)
    result, absent = _capture(tmp_path, _json(OBSERVATION), _json(response), output=tmp_path / "not-there.jsonl")
    assert result.returncode == 2 and b"replay row exceeds" in result.stderr and not absent.exists()


def test_prepared_request_matches_semantically_and_keeps_old_archive_bytes(tmp_path: Path) -> None:
    fixture = ROOT / "examples" / "choice-capture"
    obs = fixture / "observation.json"
    response = fixture / "application-response.json"
    request, legacy, gated = (tmp_path / name for name in ("request.json", "legacy.jsonl", "gated.jsonl"))
    prepared = _invoke("choice_prepare", "--observation", obs, "--output", request, "--allow-raw-text")
    assert (prepared.returncode, prepared.stdout, prepared.stderr) == (0, b"", b"")
    original_request = json.loads(request.read_bytes())
    request.write_text(json.dumps(original_request, sort_keys=True, separators=(",", ":")), encoding="utf-8")
    args = ("--utterance-id", "cue-01", "--observation", obs, "--choice-response", response, "--allow-raw-text")
    before = _invoke("choice_capture", *args, "--output", legacy)
    after = _invoke("choice_capture", *args, "--output", gated, "--prepared-request", request)
    assert (before.returncode, before.stdout, before.stderr) == (after.returncode, after.stdout, after.stderr) == (
        0, b"", b"",
    )
    assert gated.read_bytes() == legacy.read_bytes()


@pytest.mark.parametrize("change", ["context", "text", "rank_assignment", "scores", "duplicate", "mcp_wrapper"])
def test_prepared_request_gate_catches_supported_drift_without_claiming_provenance(
    tmp_path: Path, change: str,
) -> None:
    fixture = ROOT / "examples" / "choice-capture"
    obs, request = tmp_path / "SECRET_observation.json", tmp_path / "SECRET_request.json"
    legacy, gated = tmp_path / "legacy.jsonl", tmp_path / "gated.jsonl"
    obs.write_bytes((fixture / "observation.json").read_bytes())
    prepared = _invoke("choice_prepare", "--observation", obs, "--output", request, "--allow-raw-text")
    assert prepared.returncode == 0
    data = json.loads(obs.read_bytes())
    if change == "context":
        data["context"] = "SECRET fictional drift"
    elif change == "text":
        data["candidates"][0]["text"] = "SECRET fictional candidate"
    elif change == "rank_assignment":
        first, second = data["candidates"]
        first["text"], second["text"] = second["text"], first["text"]
    elif change == "scores":
        data["candidates"][1]["acoustic_score"] = 6200
    elif change == "duplicate":
        request.write_bytes(request.read_bytes().replace(b'"questions":', b'"questions":"SECRET", "questions":'))
    elif change == "mcp_wrapper":
        request.write_bytes(_json({"arguments": json.loads(request.read_bytes()), "name": "jev_ask"}))
    obs.write_bytes(_json(data))
    args = ("--utterance-id", "cue-01", "--observation", obs,
            "--choice-response", fixture / "application-response.json", "--allow-raw-text")
    # The old route stays open for clients without an original request artifact.
    unchecked = _invoke("choice_capture", *args, "--output", legacy)
    assert (unchecked.returncode, unchecked.stdout, unchecked.stderr) == (0, b"", b"")
    checked = _invoke("choice_capture", *args, "--output", gated, "--prepared-request", request)
    if change == "scores":
        # Scores never leave the observation, so these arguments still match.
        assert (checked.returncode, checked.stdout, checked.stderr) == (0, b"", b"")
        assert gated.read_bytes() == legacy.read_bytes()
    else:
        assert checked.returncode == 2 and not checked.stdout and not gated.exists()
        assert b"prepared request" in checked.stderr and b"SECRET" not in checked.stderr
