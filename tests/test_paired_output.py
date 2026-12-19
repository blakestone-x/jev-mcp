"""Run the real paired CLIs across the saved UTF-8 handoff."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GENERATOR = ROOT / "examples" / "pair-audio" / "make_demo.py"
AUDIO = ("--nemo-dir", "nemo", "--moonshine-dir", "moonshine")
BIND = (*AUDIO, "--nemo-export", "nemo-beams.jsonl", "--moonshine-export", "moonshine-beams.jsonl")
PREFLIGHT = (*AUDIO, "--references", "references.jsonl")
COMPARE = ("--nemo", "nemo-beams.jsonl", "--moonshine", "moonshine-beams.jsonl", "--references", "references.jsonl")


@pytest.fixture
def cohort(tmp_path: Path) -> Path:
    result = tmp_path / "review"
    subprocess.run([sys.executable, "-S", GENERATOR, result, "--with-comparison"],
                   cwd=ROOT, capture_output=True, check=True, timeout=10)
    return result


def cli(cohort: Path, module: str, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([sys.executable, "-B", "-S", "-m", f"jev_mcp.{module}", *args],
                          cwd=cohort, env={**os.environ, "PYTHONPATH": str(ROOT)}, capture_output=True, timeout=10)


def test_frozen_preflight_file_to_comparison_and_binding(cohort: Path) -> None:
    def saved(module: str, args: tuple[str, ...], filename: str) -> bytes:
        ordinary = cli(cohort, module, *args)
        direct = cli(cohort, module, *args, "--output", filename)
        assert ordinary.returncode == direct.returncode == 0
        assert direct.stdout == direct.stderr == ordinary.stderr == b""
        path = cohort / filename
        if os.name == "posix":
            assert path.stat().st_mode & 0o077 == 0
        payload = path.read_bytes()
        assert payload == ordinary.stdout.replace(b"\r\n", b"\n")
        assert payload.startswith(b"{\n") and payload.endswith(b"}\n")
        return payload

    saved("pair_audio", AUDIO, "audio.json")
    preflight = saved("pair_audio", PREFLIGHT, "preflight.json")
    # Equivalent to Windows PowerShell 5's default Unicode redirection; not raw input.
    (cohort / "legacy.json").write_bytes(preflight.decode("utf-8").replace("\n", "\r\n").encode("utf-16"))
    legacy = cli(cohort, "decoder_compare", *COMPARE, "--preflight", "legacy.json", "--output", "invalid.json")
    assert legacy.returncode == 2 and legacy.stdout == b"" and b"preflight:" in legacy.stderr
    assert not (cohort / "invalid.json").exists()
    saved("pair_audio", BIND, "binding.json")
    saved("decoder_compare", (*COMPARE, "--preflight", "preflight.json", *AUDIO), "comparison.json")


@pytest.mark.parametrize(("module", "args", "invalid"), [
    ("pair_audio", BIND, (*AUDIO, "--nemo-export", "nemo-beams.jsonl")),
    ("decoder_compare", COMPARE, (*COMPARE, "--expected-saved-candidates", "32")),
])
def test_invalid_or_existing_output_is_not_replaced(
    cohort: Path, module: str, args: tuple[str, ...], invalid: tuple[str, ...],
) -> None:
    existing = cohort / "confidential-existing.json"
    existing.write_bytes(b"preserve this")
    for filename, expected in ((existing.name, b"already exists"), ("absent/new.json", b"could not create")):
        refusal = cli(cohort, module, *args, "--output", filename)
        assert refusal.returncode == 2 and refusal.stdout == b"" and expected in refusal.stderr
        assert filename.encode() not in refusal.stderr
    assert existing.read_bytes() == b"preserve this"
    assert not (cohort / "absent").exists()

    refused = cli(cohort, module, *invalid, "--output", "unwritten.json")
    old_refusal = cli(cohort, module, *invalid)
    assert refused.returncode == old_refusal.returncode == 2
    assert refused.stdout == old_refusal.stdout == b"" and refused.stderr == old_refusal.stderr
    assert not (cohort / "unwritten.json").exists()

    link, target = cohort / "link.json", cohort / "missing.json"
    try:
        link.symlink_to(target.name)
    except (NotImplementedError, OSError):
        return  # Existing capture tests cover the shared writer's platform path.
    result = cli(cohort, module, *args, "--output", link.name)
    assert result.returncode == 2 and result.stdout == b"" and link.is_symlink() and not target.exists()
