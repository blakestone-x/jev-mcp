"""Exercise bounded, explicit and non-clobbering offline Choice preparation."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "examples" / "choice-capture" / "observation.json"


def prepare(source: Path, output: Path, *extra: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([sys.executable, "-B", "-S", "-m", "jev_mcp.choice_prepare",
                          "--observation", source, "--output", output, *extra],
                          cwd=ROOT, capture_output=True, timeout=10)


def test_prepared_file_is_opt_in_and_does_not_replace_any_output(tmp_path: Path) -> None:
    output = tmp_path / "SECRET-arguments.json"
    refused = prepare(SOURCE, output)
    assert refused.returncode == 2 and not refused.stdout and not output.exists()
    assert b"explicit raw-text approval" in refused.stderr
    first = prepare(SOURCE, output, "--allow-raw-text")
    assert (first.returncode, first.stdout, first.stderr) == (0, b"", b"")
    raw = output.read_bytes()
    args = json.loads(raw)
    assert set(args) == {"state", "questions"} and set(args["questions"]) == {"context_fit"}
    assert set(args["questions"]["context_fit"]["criteria"]) == {"h1", "h2", "abstain"}
    assert b"acoustic_score" not in raw and b"7900" not in raw and raw.endswith(b"\n")
    duplicate = prepare(SOURCE, output, "--allow-raw-text")
    assert duplicate.returncode == 2 and not duplicate.stdout and output.read_bytes() == raw
    assert b"already exists" in duplicate.stderr and b"SECRET-" not in duplicate.stderr
    other_source = tmp_path / "malformed.json"
    other_source.write_bytes(b"{}")
    incompatible = prepare(other_source, output, "--allow-raw-text")
    assert incompatible.returncode == 2 and not incompatible.stdout and output.read_bytes() == raw
    assert b"observation" in incompatible.stderr
    if os.name == "posix":
        assert output.stat().st_mode & 0o077 == 0

    link, missing = tmp_path / "alias.json", tmp_path / "missing.json"
    try:
        link.symlink_to(missing.name)
    except (NotImplementedError, OSError):
        return  # Some Windows setups can't create symbolic links.
    duplicate = prepare(SOURCE, link, "--allow-raw-text")
    assert duplicate.returncode == 2 and not duplicate.stdout and link.is_symlink() and not missing.exists()


def test_utf8_context_is_preserved_only_inside_the_prepared_file(tmp_path: Path) -> None:
    obs = json.loads(SOURCE.read_bytes())
    obs["context"] = "Fictional café"
    source, output = tmp_path / "obs.json", tmp_path / "args.json"
    source.write_bytes(json.dumps(obs).encode())
    result = prepare(source, output, "--allow-raw-text")
    assert (result.returncode, result.stdout, result.stderr) == (0, b"", b"")
    assert "Fictional café".encode() in output.read_bytes()
    assert json.loads(output.read_bytes())["state"]["recent_context"] == obs["context"]


@pytest.mark.parametrize("variant", ["different_id", "reverse", "score_order", "duplicate", "oversized", "unexpected"])
def test_requests_that_cannot_be_archived_fail_before_output(tmp_path: Path, variant: str) -> None:
    raw = SOURCE.read_bytes()
    if variant == "different_id":
        raw = raw.replace(b'"h2"', b'"h3"')
    elif variant == "reverse":
        item = json.loads(raw)
        item["candidates"].reverse()
        raw = json.dumps(item).encode()
    elif variant == "score_order":
        raw = raw.replace(b"7550", b"9000")
    elif variant == "duplicate":
        raw = raw.replace(b'"context":', b'"context":"SECRET", "context":')
    elif variant == "oversized":
        raw += b" " * 16_384
    source, output = tmp_path / "SECRET-observation.json", tmp_path / "SECRET-arguments.json"
    source.write_bytes(raw)
    extra = ("--SECRET-token",) if variant == "unexpected" else ()
    result = prepare(source, output, "--allow-raw-text", *extra)
    assert result.returncode == 2 and not result.stdout and not output.exists()
    assert result.stderr and b"SECRET" not in result.stderr
