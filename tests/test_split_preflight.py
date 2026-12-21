"""Exercise the split gate through both real pre-provider entry points."""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
import sys
import wave
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def cli(module: str, *args: str | Path) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([sys.executable, "-BS", "-m", f"jev_mcp.{module}", *args],
                          cwd=ROOT, capture_output=True, timeout=10)


def rows(path: Path, values: list[dict[str, str]]) -> None:
    path.write_bytes("".join(json.dumps(row) + "\n" for row in values).encode("ascii"))


def fictional_wav(frame: int) -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(16_000)
        writer.writeframes(frame.to_bytes(2, "little") * 16)
    return output.getvalue()


def cohort(directory: Path, cases: list[tuple[str, str, int]]) -> None:
    directory.mkdir()
    rows(directory / "references.jsonl",
         [{"utterance_id": case, "reference": "Fictional bell."} for case, _, _ in cases])
    rows(directory / "groups.jsonl", [{"utterance_id": case, "group": group} for case, group, _ in cases])
    for name in ("nemo", "moonshine"):
        arm = directory / name
        arm.mkdir()
        index: list[dict[str, str]] = []
        for key, _, frame in cases:
            content = fictional_wav(frame)
            (arm / f"{key}.wav").write_bytes(content)
            index.append({"utterance_id": key, "wav_sha256": hashlib.sha256(content).hexdigest()})
        rows(arm / "audio.jsonl", index if name == "nemo" else list(reversed(index)))


def standalone(directory: Path) -> subprocess.CompletedProcess[bytes]:
    return cli("pair_audio", "--nemo-dir", directory / "nemo", "--moonshine-dir", directory / "moonshine",
               "--references", directory / "references.jsonl")


def split(dev: Path, test: Path, *extra: str | Path) -> subprocess.CompletedProcess[bytes]:
    return cli("split_preflight", "--dev-dir", dev, "--test-dir", test, *extra)


def snapshot(path: Path) -> dict[Path, bytes]:
    return {p.relative_to(path): p.read_bytes() for p in path.rglob("*") if p.is_file()}


def test_disjoint_splits_keep_nested_receipts_and_intrasplit_repeat(tmp_path: Path) -> None:
    dev, test = tmp_path / "dev", tmp_path / "test"
    cohort(dev, [("dev-a", "session-a", 1), ("dev-b", "session-a", 1)])
    cohort(test, [("test-a", "session-b", 2), ("test-b", "session-c", 3)])
    before = snapshot(tmp_path)
    outputs = [standalone(dev), standalone(test), split(dev, test)]
    assert all((out.returncode, out.stderr) == (0, b"") for out in outputs)
    prior_dev, prior_test, report = (json.loads(out.stdout) for out in outputs)
    assert report == {
        "schema": "jev-paired-split-preflight/v1",
        "dev": {"preflight": prior_dev, "declared_groups": 1,
                "groups_sha256": hashlib.sha256((dev / "groups.jsonl").read_bytes()).hexdigest()},
        "test": {"preflight": prior_test, "declared_groups": 2,
                 "groups_sha256": hashlib.sha256((test / "groups.jsonl").read_bytes()).hexdigest()},
    }
    assert prior_dev["audio"]["verified_cases"] == prior_test["audio"]["verified_cases"] == 2
    assert prior_dev["reference_words"] == prior_test["reference_words"] == 4
    assert b"session-a" not in outputs[2].stdout and b"dev-a" not in outputs[2].stdout
    assert hashlib.sha256(fictional_wav(1)).hexdigest().encode("ascii") not in outputs[2].stdout
    assert snapshot(tmp_path) == before
    report_path = tmp_path / "counts.json"
    wrote = split(dev, test, "--output", report_path)
    assert (wrote.returncode, wrote.stdout, wrote.stderr) == (0, b"", b"")
    assert json.loads(report_path.read_bytes()) == report
    assert split(dev, test, "--output", report_path).returncode == 2
    assert json.loads(report_path.read_bytes()) == report


@pytest.mark.parametrize(("row", "reason"), [
    (("test-a", "session-b", 1), b"0 case IDs, 1 distinct exact WAV byte fingerprints, 0 declared groups"),
    (("test-a", "session-a", 2), b"0 case IDs, 0 distinct exact WAV byte fingerprints, 1 declared groups"),
    (("dev-a", "session-b", 2), b"1 case IDs, 0 distinct exact WAV byte fingerprints, 0 declared groups"),
])
def test_independent_preflights_pass_while_combined_guard_refuses(
    tmp_path: Path, row: tuple[str, str, int], reason: bytes,
) -> None:
    dev, test = tmp_path / "dev", tmp_path / "test"
    cohort(dev, [("dev-a", "session-a", 1), ("dev-b", "session-a", 1)])
    cohort(test, [row])
    before = snapshot(tmp_path)
    assert standalone(dev).returncode == standalone(test).returncode == 0
    target = tmp_path / "absent"
    result = split(dev, test, "--output", target)
    assert (result.returncode, result.stdout, target.exists()) == (2, b"", False)
    assert reason in result.stderr
    assert all(value not in result.stderr for value in (b"dev-a", b"test-a", b"session-a", b"Fictional bell"))
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize(("body", "reason"), [
    (b'{"utterance_id":"extra","group":"SECRET-x"}\n', b"opaque group"),
    (b'{"utterance_id":"extra","group":"private"}\n', b"1 missing, 1 extra"),
    (b'{"utterance_id":"test","group":"valid","group":"another"}\n', b"duplicate"),
    (b'{"utterance_id":"test","group":"valid"}\n{"utterance_id":"test","group":"other"}\n', b"duplicate"),
])
def test_invalid_group_join_does_not_report(tmp_path: Path, body: bytes, reason: bytes) -> None:
    dev, test = tmp_path / "dev", tmp_path / "test"
    cohort(dev, [("dev-a", "session-a", 1)])
    cohort(test, [("test", "session-b", 2)])
    (test / "groups.jsonl").write_bytes(body)
    result = split(dev, test)
    assert (result.returncode, result.stdout) == (2, b"")
    assert reason in result.stderr and b"SECRET" not in result.stderr and b"private" not in result.stderr
