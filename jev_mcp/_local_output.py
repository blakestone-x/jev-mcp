"""Create one new local artifact without replacing an existing leaf."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import cast


def _owner_only(path: str, flags: int) -> int:
    if sys.platform == "win32":
        import ctypes
        import msvcrt
        from ctypes import wintypes

        destination = Path(path).absolute()
        drive = destination.drive
        if len(drive) != 2 or not drive[0].isascii() or not drive[0].isalpha() or drive[1] != ":":
            raise ValueError("expected a local Windows output path")
        if destination.is_reserved() or any(":" in part for part in destination.parts[1:]):
            raise ValueError("expected an ordinary Windows output file")
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        create = kernel32.CreateFileW
        create.argtypes = (
            wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
            wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
        )
        create.restype = wintypes.HANDLE
        close = kernel32.CloseHandle
        close.argtypes = (wintypes.HANDLE,)
        close.restype = wintypes.BOOL

        generic_write = 0x40000000
        create_new = 1
        no_reparse_leaf = 0x00200000  # FILE_FLAG_OPEN_REPARSE_POINT
        # Windows CRT O_EXCL can follow an existing dangling symlink.
        # Check existence on the final directory entry in the same kernel call.
        handle = cast(int | None, create(str(destination), generic_write, 0, None, create_new, no_reparse_leaf, None))
        if handle is None or handle == ctypes.c_void_p(-1).value:
            code = ctypes.get_last_error()
            if code in (80, 183):  # ERROR_FILE_EXISTS, ERROR_ALREADY_EXISTS
                raise FileExistsError
            raise ctypes.WinError(code)
        try:
            return msvcrt.open_osfhandle(handle, os.O_BINARY)
        except BaseException:
            close(handle)  # Ownership transfers only when open_osfhandle succeeds.
            raise
    return os.open(path, flags, 0o600)


def write_new_private(destination: Path, row: bytes) -> None:
    try:
        # open owns the opener's returned descriptor, including wrap failures.
        stream = open(destination, "xb", opener=_owner_only)
    except FileExistsError:
        raise ValueError("output already exists; choose a new destination") from None
    except (OSError, ValueError):
        raise ValueError("could not create a new output file") from None
    try:
        with stream:
            stream.write(row)
    except (OSError, KeyboardInterrupt):
        # Don't unlink by name: another process could already have replaced it.
        raise ValueError("output write interrupted or failed; do not use the possibly incomplete output") from None
