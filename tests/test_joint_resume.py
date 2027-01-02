"""Resume intact fictional Choice replies without opening references."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples/paired"
RESUME = ("-m", "jev_mcp.joint_resume")
CHOICE = ("-m", "jev_mcp.joint_choice")
ALLOW = "--allow-raw-text"
PARTIAL = {"clips": 3, "completed": 2, "pending": 1}
COMPLETE = {"clips": 3, "completed": 3, "pending": 0}


def cli(*args: str | Path, status: int = 0) -> bytes:
    proc = subprocess.run([sys.executable, "-B", "-S", *args], cwd=ROOT, capture_output=True, timeout=30)
    assert proc.returncode == status, proc.stderr
    assert bool(proc.stderr) == (status == 2)
    if status == 2:
        assert not proc.stdout
    for marker in (b"PRIVATE", b"clip-", b"bell-01", b"Quiet.", b"blue box", b"Traceback"):
        assert marker not in proc.stdout + proc.stderr
    return proc.stdout


def test_demo_finishes_the_original_trial() -> None:
    demo = json.loads(cli(DATA / "joint_resume_demo.py"))
    score = json.loads(cli(DATA / "joint_demo.py", "--matched"))["original"]
    assert demo == {"partial": PARTIAL, "complete": COMPLETE, "score": score}


def prepare(root: Path, count: int = 3) -> tuple[tuple[str | Path, ...], list[bytes], list[bytes]]:
    args: list[str | Path] = []
    for name in ("moonshine", "nemo", "context"):
        path = root / name
        source: dict[str, object] = {"prior_context": "PRIVATE"}
        if name != "context":
            source = json.loads((DATA / f"{name}.jsonl").read_bytes().splitlines()[0])
        path.write_bytes(b"\n".join(json.dumps(dict(source, utterance_id=f"clip-{i}")).encode() for i in range(count)))
        args.extend(("--" + name, path))
    requests = root / "all"
    cli(*CHOICE, *args, "--requests", requests, ALLOW)
    packets = requests.read_bytes().splitlines(keepends=True)
    rows: list[bytes] = []
    for line in packets:
        packet = json.loads(line)
        del packet["arguments"]
        packet["response"] = {"ok": True, "answers": {"context_fit": {"type": "choice", "choice": "abstain"}}}
        rows.append(json.dumps(packet).encode())
    return tuple(args), packets, rows


def test_exact_pending_packets_and_byte_preserving_join(tmp_path: Path) -> None:
    inputs, packets, rows = prepare(tmp_path)
    a, b, c, pending, combined = (tmp_path / name for name in ("a", "b", "c", "pending", "combined"))
    a.write_bytes(rows[2] + b"\r\n")
    b.write_bytes(rows[0])
    c.write_bytes(rows[1])
    partial = (*RESUME, *inputs, "--part", a, "--part", b)
    complete = (*partial, "--part", c)
    assert json.loads(cli(*partial, "--combined", combined, ALLOW, status=1)) == PARTIAL
    assert json.loads(cli(*complete, "--requests", pending, ALLOW)) == COMPLETE
    assert not combined.exists() and not pending.exists()
    for args, flag, output, status, expected in (
        (partial, "--requests", pending, 1, PARTIAL), (complete, "--combined", combined, 0, COMPLETE),
    ):
        cli(*args, flag, output, status=2)
        assert not output.exists()
        assert json.loads(cli(*args, flag, output, ALLOW, status=status)) == expected
        if os.name == "posix":
            assert output.stat().st_mode & 0o077 == 0
        cli(*args, flag, output, ALLOW, status=2)
    assert pending.read_bytes() == packets[1]
    assert combined.read_bytes() == a.read_bytes() + rows[0] + b"\n" + rows[1]
    refs = tmp_path / "refs"
    refs.write_bytes(b"\n".join(
        json.dumps(dict(utterance_id=f"clip-{i}", reference="Wind.")).encode() for i in range(3)
    ))
    score = (*CHOICE, *inputs, "--references", refs, "--replies")
    cli(*score, a, status=2)
    assert json.loads(cli(*score, combined))["clips"] == 3


def test_invalid_parts_never_release_requests(tmp_path: Path) -> None:
    inputs, _, rows = prepare(tmp_path)
    a, b, pending = tmp_path / "a", tmp_path / "PRIVATE", tmp_path / "pending"
    a.write_bytes(rows[0])
    args = (*RESUME, *inputs, "--part", a)
    cli(*args, ALLOW, status=2)
    cli(*args, "--references", DATA / "references.jsonl", status=2)
    for invalid in (b"", rows[1][:-1], rows[0], rows[1].replace(b"abstain", b"PRIVATE"),
                    json.dumps(dict(json.loads(rows[1]), request_id="0" * 64)).encode()):
        b.write_bytes(invalid)
        cli(*args, "--part", b, "--requests", pending, ALLOW, status=2)
        assert not pending.exists()


def test_pending_reply_must_still_fit_256_kib(tmp_path: Path) -> None:
    inputs, _, rows = prepare(tmp_path, 17)
    part, pending = tmp_path / "part", tmp_path / "pending"
    args = (*RESUME, *inputs, "--part", part)
    # Each line individually fits; leave just 16 bytes for the seventeenth.
    part.write_bytes(b"".join(row.ljust(16382) + b"\n" for row in rows[:-1]))
    cli(*args, "--requests", pending, ALLOW, status=2)
    assert not pending.exists()
    part.write_bytes(part.read_bytes().rstrip())
    assert json.loads(cli(*args, status=1))["pending"] == 1
