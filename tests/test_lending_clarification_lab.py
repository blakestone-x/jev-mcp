from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = Path("examples/lending-clarification")
BUILDER = EXAMPLE / "build_lab.py"
PAGE = EXAMPLE / "fictional-lab.html"


def _run(cwd: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, "-B", "-S", *args], cwd=cwd, capture_output=True, check=False, timeout=30
    )


def test_committed_lab_exactly_matches_actual_cli_receipts() -> None:
    artifact = (ROOT / PAGE).read_bytes()
    checked = _run(ROOT, str(BUILDER), "--check")
    assert (checked.returncode, checked.stdout, checked.stderr) == (0, b"", b"")
    generated = _run(ROOT, str(BUILDER))
    assert (generated.returncode, generated.stdout, generated.stderr) == (0, artifact, b"")
    embedded = re.search(rb'<script type="application/json" id="cli-receipts">(.+?)</script>', artifact)
    assert embedded is not None
    data = json.loads(embedded[1])

    case_args = (str(EXAMPLE / "fictional.json"), "--choice", str(EXAMPLE / "scripted-choice.json"))
    module = ("-m", "jev_mcp.lending_clarification")
    cases = {
        "unanswered": case_args,
        "no_question": (str(EXAMPLE / "no-discriminator.json"),),
        **{answer: (*case_args, "--asked", "ask-usb-c", "--answer", answer) for answer in ("yes", "no", "unknown")},
    }
    assert data.keys() == cases.keys()
    for name, args in cases.items():
        cli = _run(ROOT, *module, *args)
        assert (cli.returncode, cli.stderr) == (0, b"")
        assert data[name] == json.loads(cli.stdout)


def _copy_example(tmp_path: Path) -> None:
    shutil.copytree(ROOT / "jev_mcp", tmp_path / "jev_mcp", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / EXAMPLE, tmp_path / EXAMPLE)


def test_check_catches_edited_html_and_explicit_write_restores_exact_bytes(tmp_path: Path) -> None:
    _copy_example(tmp_path)
    page = tmp_path / PAGE
    dirty = page.read_bytes() + b"\n<!-- edit -->\n"
    page.write_bytes(dirty)
    checked = _run(tmp_path, str(BUILDER), "--check")
    assert (checked.returncode, checked.stdout) == (2, b"")
    assert checked.stderr.startswith(b"STALE:")
    assert page.read_bytes() == dirty

    rebuilt = _run(tmp_path, str(BUILDER), "--write")
    assert (rebuilt.returncode, rebuilt.stdout, rebuilt.stderr) == (0, b"", b"")
    assert page.read_bytes() == (ROOT / PAGE).read_bytes()


def test_stale_choice_or_invalid_second_scenario_never_replace_html(tmp_path: Path) -> None:
    _copy_example(tmp_path)
    original = (tmp_path / PAGE).read_bytes()
    fixture = tmp_path / EXAMPLE / "fictional.json"
    value = json.loads(fixture.read_bytes())
    value["worlds"][0]["option"], value["worlds"][1]["option"] = (
        value["worlds"][1]["option"],
        value["worlds"][0]["option"],
    )
    fixture.write_text(json.dumps(value), encoding="utf-8")
    stale = _run(tmp_path, str(BUILDER), "--write")
    assert (stale.returncode, stale.stdout) == (2, b"")
    assert stale.stderr.startswith(b"INVALID:")
    assert (tmp_path / PAGE).read_bytes() == original

    shutil.copyfile(ROOT / EXAMPLE / "fictional.json", fixture)
    (tmp_path / EXAMPLE / "no-discriminator.json").write_text('{"private-sentinel": 1}', encoding="utf-8")
    invalid = _run(tmp_path, str(BUILDER))
    assert (invalid.returncode, invalid.stdout) == (2, b"")
    assert invalid.stderr.startswith(b"INVALID:")
    assert b"private-sentinel" not in invalid.stderr
    assert (tmp_path / PAGE).read_bytes() == original
