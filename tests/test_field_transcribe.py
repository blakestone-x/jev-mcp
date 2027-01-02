"""Attach seconds from a saved fictional TranscriptEvent to a reviewed turn."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples/field-support/consensus"
TURN, TIMED = ("--turn", DATA / "turn.json"), ("--turn", DATA / "timed-turn.json")
LINKS, RESULTS = DATA / "links.json", DATA / "results.json"
IMPORT = ("--transcribe", LINKS, RESULTS)
STREAM = ("--transcribe-stream", DATA / "stream-links.json", DATA / "stream.jsonl")


def cli(*args: str | Path, status: int = 0) -> bytes:
    cmd = [sys.executable, "-B", "-S", "-m", "jev_mcp.field_consensus", DATA / "review.json",
           "--nemo", DATA / "nemo.jsonl", "--recorded", DATA / "first-args.json", DATA / "first-result.json",
           "--recorded", DATA / "second-args.json", DATA / "second-result.json", *args]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=15)
    assert proc.returncode == status, proc.stderr
    assert bool(proc.stderr) == (status == 2)
    if status == 2:
        assert not proc.stdout
    for token in (b"Traceback", b"PRIVATE", b"museum-a", b"amber", b"museum-01", b"audio-now", b"ch_0", b"Transcript"):
        assert token not in proc.stderr + proc.stdout
    return proc.stdout


def test_unordered_import_matches_timed_replay_and_respects_speech_clock(tmp_path: Path) -> None:
    expected = cli(*TIMED)
    assert cli(*TURN, *IMPORT) == expected
    assert json.loads(expected)["before_prompt"] == 1
    links, results = tmp_path / "links", tmp_path / "results"
    mapping = json.loads(LINKS.read_bytes())
    mapping["replies"].reverse()
    links.write_bytes(json.dumps(mapping).encode())
    event = json.loads(RESULTS.read_bytes())
    rows = event["Transcript"]["Results"]
    rows.reverse()
    results.write_bytes(json.dumps(event).encode())
    assert cli(*TURN, "--transcribe", links, results) == expected

    current = next(row for row in rows if row["ResultId"] == "r4")
    current.update(StartTime=1.5, EndTime=1.65)
    results.write_bytes(json.dumps(event).encode())
    accepted = json.loads(cli(*TURN, "--transcribe", links, results))
    assert accepted == dict(json.loads(cli(*TURN)), schema="jev-field-turn-report/v2", before_prompt=0, overlap=0)
    # This rounds to 1.5 as a float but is not an exact millisecond.
    results.write_bytes(results.read_bytes().replace(b"1.5,", b"1.4999999999999999999999999999999,"))
    cli(*TURN, "--transcribe", links, results, status=2)


def test_requires_one_complete_matching_join_on_a_v1_turn(tmp_path: Path) -> None:
    for args in (IMPORT, (*TIMED, *IMPORT), (*TURN, *IMPORT, *IMPORT), (*TURN, "--transcribe", LINKS)):
        cli(*args, status=2)
    path = tmp_path / "PRIVATE"
    links = json.loads(LINKS.read_bytes())
    a, b, c, d = links["replies"]
    for patch in (dict(utterance_id="PRIVATE"), dict(clock="PRIVATE"), dict(replies=[a, b, c]),
                  dict(replies=[a, b, c, dict(d, result_id="r3")]), dict(replies=[a, b, c, dict(d, offset=3)]),
                  dict(replies=[a, b, c, dict(d, result_id="staff")])):
        path.write_bytes(json.dumps(dict(links, **patch)).encode())
        cli(*TURN, "--transcribe", path, RESULTS, status=2)


def test_rejects_partials_extra_callers_and_stale_text_even_on_ignored_replies(tmp_path: Path) -> None:
    path = tmp_path / "PRIVATE"
    for key, patch in (("r4", dict(IsPartial=True)), ("staff", dict(IsPartial=True)),
                       ("staff", dict(ChannelId="ch_0")), ("staff", dict(ResultId="r4")),
                       ("r6", dict(Alternatives=[{"Transcript": "PRIVATE"}, {"Transcript": "yes"}])),
                       ("r4", dict(StartTime="0.7")), ("r4", dict(EndTime=0.7))):
        event = json.loads(RESULTS.read_bytes())
        row = next(item for item in event["Transcript"]["Results"] if item["ResultId"] == key)
        row.update(patch)
        path.write_bytes(json.dumps(event).encode())
        cli(*TURN, "--transcribe", LINKS, path, status=2)


def test_stream_uses_final_speech_time_not_stable_drafts_or_result_order(tmp_path: Path) -> None:
    expected = json.loads(cli(*TURN, *STREAM))
    assert expected == {
        "schema": "jev-transcribe-stream-report/v1",
        "counts": dict(events=6, partials=1, caller_finals=4, other_finals=1),
        "turn": json.loads(cli(*TIMED)),
    }
    path = tmp_path / "PRIVATE"
    rows = [json.loads(line) for line in STREAM[2].read_bytes().splitlines()]
    drafts = rows[1]["event"]["Transcript"]["Results"]
    drafts[0]["ResultId"] = "r4"
    drafts.append(dict(drafts[0], ResultId="r4"))
    rows[2]["event"]["Transcript"]["Results"][0].update(StartTime=1.5, EndTime=1.65)
    path.write_bytes(b"\n".join(json.dumps(row).encode() for row in rows))
    expected["counts"]["partials"] = 2
    expected["turn"] = dict(json.loads(cli(*TURN)), schema="jev-field-turn-report/v2", before_prompt=0, overlap=0)
    assert json.loads(cli(*TURN, *STREAM[:2], path)) == expected


def test_stream_requires_ordered_complete_call_and_session(tmp_path: Path) -> None:
    for args in (STREAM, (*TIMED, *STREAM), (*TURN, *STREAM, *IMPORT), (*TURN, *STREAM, *STREAM),
                 (*TURN, STREAM[0], LINKS, STREAM[2])):
        cli(*args, status=2)
    path = tmp_path / "PRIVATE"
    lines = STREAM[2].read_bytes().splitlines()
    links = dict(json.loads(STREAM[1].read_bytes()), event_count=7)
    path.write_bytes(json.dumps(links).encode())
    cli(*TURN, STREAM[0], path, STREAM[2], status=2)
    for changed in (lines[:-1], [lines[1], lines[0], *lines[2:]], [*lines[:-1], b"{"]):
        path.write_bytes(b"\n".join(changed))
        cli(*TURN, *STREAM[:2], path, status=2)
    for patch in (dict(seq=1), dict(session="PRIVATE"), dict(call="PRIVATE"), dict(extra=True)):
        draft = dict(json.loads(lines[1]), **patch)
        path.write_bytes(b"\n".join([lines[0], json.dumps(draft).encode(), *lines[2:]]))
        cli(*TURN, *STREAM[:2], path, status=2)
    for index, edit in ((1, dict(IsPartial=1)), (1, dict(EndTime=1.9501)), (2, dict(IsPartial=True)),
                        (3, dict(ChannelId="ch_0")), (5, dict(ResultId="r3"))):
        rows = [json.loads(line) for line in lines]
        rows[index]["event"]["Transcript"]["Results"][0].update(edit)
        path.write_bytes(b"\n".join(json.dumps(row).encode() for row in rows))
        cli(*TURN, *STREAM[:2], path, status=2)
