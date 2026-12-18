"""Reproduce Windows CPython's asymmetric path and handle stat timestamps."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from jev_mcp import pair_audio


def _snapshot(
    info: os.stat_result, *, birth: int | None, change: int, mtime_delta: int = 0, no_file_id: bool = False,
) -> os.stat_result:
    # Linux os.stat_result does not expose Windows birthtime fields, so inject
    # a Windows-shaped snapshot while still reading a real temporary file.
    return cast(os.stat_result, SimpleNamespace(
        st_birthtime_ns=birth, st_ctime_ns=change, st_dev=info.st_dev, st_ino=0 if no_file_id else info.st_ino,
        st_mode=info.st_mode, st_mtime_ns=info.st_mtime_ns + mtime_delta, st_size=info.st_size,
    ))


@pytest.mark.parametrize(("windows", "birth", "before_fail", "after_fail"), [
    (True, 100, "", ""),
    (False, 100, "file changed before verification", ""),
    (True, None, "file changed before verification", ""),
    (True, 100, "", "path"),
    (True, 100, "", "handle"),
    (True, 100, "", "mtime"),
    (True, 100, "mismatched birthtime", ""),
    (True, 100, "missing birthtime on handle", ""),
    (True, 100, "missing file identity", ""),
])
def test_path_and_handle_change_times_are_only_compared_within_the_same_api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, windows: bool,
    birth: int | None, before_fail: str, after_fail: str,
) -> None:
    leaf = tmp_path / "audio.jsonl"
    leaf.write_bytes(b"fictional sample")
    observed = leaf.lstat()
    arm = pair_audio.Arm(tmp_path, tmp_path.lstat(), None)

    def path_stat(_arm: pair_audio.Arm, _name: str) -> os.stat_result:
        return _snapshot(observed, birth=birth, change=101 if after_fail == "path" else 100,
                         no_file_id=before_fail == "missing file identity")

    def handle_stat(fd: int) -> os.stat_result:
        info = real_fstat(fd)
        first_birth = birth
        if before_fail == "mismatched birthtime":
            first_birth = 999
        elif before_fail == "missing birthtime on handle":
            first_birth = None
        return _snapshot(info, birth=first_birth, change=201 if after_fail == "handle" else 200,
                         mtime_delta=int(after_fail == "mtime"), no_file_id=before_fail == "missing file identity")

    real_fstat = os.fstat
    monkeypatch.setattr(pair_audio, "_WINDOWS", windows)
    monkeypatch.setattr(pair_audio.Arm, "stat_leaf", path_stat)
    monkeypatch.setattr(os, "fstat", handle_stat)

    def read() -> None:
        nonlocal after_fail
        # Simulate edits during the read, not during the initial checks.
        pending, after_fail = after_fail, ""
        with pair_audio.open_regular(arm, leaf.name, minimum=1, limit=1024) as (stream, _size):
            assert stream.read() == b"fictional sample"
            after_fail = pending

    if before_fail or after_fail:
        error = "file changed before verification" if before_fail else "file changed during verification"
        with pytest.raises(ValueError, match=error):
            read()
    else:
        read()
