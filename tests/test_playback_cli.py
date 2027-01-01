"""Check the playback gate against advisories produced by the offline transfer CLI."""

import json
from hashlib import sha256
from importlib import import_module
from pathlib import Path

demo = import_module("examples.transfer-continuity.replay_advice")
TRACE = demo.HERE / "fictional.json"
QUEUE = {"offset": 1, "kind": "queue", "name": "private-mark"}
MARK = {"offset": 2, "kind": "mark", "name": "private-mark"}


def _run(*args: str | Path, status: int = 0) -> bytes:
    proc = demo.run(TRACE, *args)
    assert proc.returncode == status
    assert bool(proc.stdout) == (status != 2)
    assert bool(proc.stderr) == (status == 2)
    for private in (b"private-", b"gallery map?", b"paper workshop", b"Traceback"):
        assert private not in proc.stdout + proc.stderr
    return proc.stdout


def _save(path: Path, pair: Path, advisory: object, *events: object) -> None:
    payload = {
        "schema": "jev-playback-trace/v1", "pairing_sha256": sha256(pair.read_bytes()).hexdigest(),
        "advisory": advisory, "events": events,
    }
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_gate_changes_exit_not_report(tmp_path: Path) -> None:
    advisory = demo.walkthrough(tmp_path)["a"]
    path = tmp_path / "private-playback.json"
    pair = tmp_path / "pairing-a.json"
    args = ("--review", pair, "--playback", path)
    _save(path, pair, advisory, QUEUE, MARK)
    clean = _run(*args, "--fail-review")
    assert clean == _run(*args)
    assert json.loads(clean)["needs_review"] is False

    _save(path, pair, advisory, QUEUE, {"offset": 2, "kind": "correction"}, {"offset": 3, "kind": "clear"},
          dict(MARK, offset=4), dict(QUEUE, offset=5, name="private-repeat"))
    flagged = _run(*args)
    assert _run(*args, "--fail-review", status=1) == flagged
    assert json.loads(flagged) == {
        "schema": "jev-playback-audit/v1", "queued": 2, "completed": 0, "ambiguous": 1, "pending": 1,
        "stale_queues": 1, "repeat_queues": 1, "superseded_pending": 1, "needs_review": True,
    }


def test_rejects_swapped_advisory_abstention_and_invalid_inputs(tmp_path: Path) -> None:
    reports = demo.walkthrough(tmp_path)
    pair = tmp_path / "pairing-a.json"
    path = tmp_path / "private-playback.json"
    args = ("--review", pair, "--playback", path)
    _save(path, pair, reports["a"], QUEUE, MARK)
    _run("--playback", path, status=2)
    _run("--review", pair, "--fail-review", status=2)
    _run(*args, "--review", pair, status=2)
    _run(*args, "--playback", path, status=2)
    _run(*args, "--fail-review", "--fail-review", status=2)
    _save(path, pair, reports["a"], QUEUE, dict(QUEUE, offset=2))
    _run(*args, status=2)
    path.write_text('{"private-invalid":', encoding="utf-8")
    _run(*args, status=2)
    _save(path, pair, reports["b"], QUEUE, MARK)
    _run(*args, status=2)

    packet = json.loads(pair.read_bytes())
    packet["reply"]["answers"]["resource"]["choice"] = "abstain"
    pair.write_text(json.dumps(packet), encoding="utf-8")
    withheld = json.loads(_run("--review", pair))
    _save(path, pair, withheld, QUEUE, MARK)
    _run(*args, status=2)


def test_playback_binds_exact_pairing_bytes_even_when_advisory_matches(tmp_path: Path) -> None:
    advisory = demo.walkthrough(tmp_path)["a"]
    pair = tmp_path / "pairing-a.json"
    path = tmp_path / "private-playback.json"
    args = ("--review", pair, "--playback", path)
    _save(path, pair, advisory, QUEUE, MARK)
    _run(*args)
    original = pair.read_bytes()
    pair.write_text(json.dumps(json.loads(original), separators=(",", ":")), encoding="utf-8")
    assert pair.read_bytes() != original
    assert json.loads(_run("--review", pair)) == advisory
    _run(*args, status=2)
