"""Diagnostic flags must not consume the client's stdio stream."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from jev_mcp import __version__


def run_cli(flag: str) -> tuple[int, str, str]:
    env = dict(os.environ)
    env.pop("TYPESAFE_API_KEY", None)
    with subprocess.Popen(
        [sys.executable, "-m", "jev_mcp", flag],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as process:
        try:
            # communicate() alone closes stdin, masking accidental server startup.
            status = process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            raise
        out, err = process.communicate()
    return status, out, err


def test_help_explains_default_transport_without_waiting_for_input() -> None:
    status, out, err = run_cli("--help")
    assert status == 0
    assert "stdio" in out and "--version" in out
    assert err == ""


def test_version_matches_package_without_waiting_for_input() -> None:
    assert run_cli("--version") == (0, f"jev-mcp {__version__}\n", "")


def test_unknown_flag_is_not_silently_treated_as_a_server_launch() -> None:
    status, out, err = run_cli("--vers")
    assert status == 2
    assert out == ""
    assert "--help" in err
