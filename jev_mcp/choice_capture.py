"""Pack one completed Choice application response into a local raw replay row."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import NoReturn, cast

from ._nbest_io import exact_object, reject_duplicate_fields
from ._rank_baseline import MAX_LINE_BYTES, utterance_id
from .choice_compare import validate_replay

MAX_NESTING = 64


def require_raw_approval(allow_raw_text: bool) -> None:
    if allow_raw_text is not True:
        raise ValueError("explicit raw-text approval is required (--allow-raw-text)")


def _read_input(path: Path, label: str) -> bytes:
    try:
        if not path.is_file():
            raise ValueError
        with path.open("rb") as stream:
            return stream.read(MAX_LINE_BYTES + 1)
    except (OSError, ValueError):
        raise ValueError(f"{label}: expected a readable regular file") from None


def _check_depth(value: object, level: int = 0) -> None:
    if level > MAX_NESTING:
        raise ValueError
    if isinstance(value, dict):
        for child in cast(dict[str, object], value).values():
            _check_depth(child, level + 1)
    elif isinstance(value, list):
        for child in cast(list[object], value):
            _check_depth(child, level + 1)


def _reject_constant(_literal: str) -> NoReturn:
    raise ValueError


def parse_document(raw: bytes, label: str) -> dict[str, object]:
    if len(raw) > MAX_LINE_BYTES:
        raise ValueError(f"{label}: exceeds 16 KiB")
    try:
        value: object = json.loads(raw.decode("utf-8"), object_pairs_hook=reject_duplicate_fields,
                                   parse_constant=_reject_constant)
        if not isinstance(value, dict):
            raise ValueError
        document = cast(dict[str, object], value)
        _check_depth(document)
        return document
    except (ValueError, RecursionError):
        raise ValueError(f"{label}: expected bounded UTF-8 JSON object with unique keys") from None


def pack_replay(
    case_id: str, observation_json: bytes, choice_response_json: bytes, *, allow_raw_text: bool = False,
) -> bytes:
    """Produce one validated replay row (UTF-8 + LF) without accessing any files or services.

    The bytes contain raw context, hypotheses and the full supplied application response.
    This checks replay compatibility, not that either input came from a real call.
    """
    require_raw_approval(allow_raw_text)
    ident = utterance_id(case_id, set())
    obs = parse_document(observation_json, "observation")
    response = parse_document(choice_response_json, "Choice response")
    return _encode_capture(ident, obs, response)


def check_capture_line(line: bytes, seen: set[str]) -> None:
    """Validate an original completed-capture row without changing its wire bytes."""
    row = exact_object(parse_document(line, "capture"), {"utterance_id", "observation", "choice_response"},
                       "capture row")
    ident = utterance_id(row["utterance_id"], seen)
    response = row["choice_response"]
    if not isinstance(response, dict):
        raise ValueError("Choice response: expected an application object")
    _encode_capture(ident, row["observation"], cast(dict[str, object], response))


def _encode_capture(ident: str, obs: object, response: dict[str, object]) -> bytes:
    if response.get("ok") is False:
        # A completed application error is different from caller timeout/no reply.
        error = response.get("error")
        if not isinstance(error, str) or not error.strip():
            raise ValueError("Choice response: completed failure needs a nonblank application error")
    try:
        # Capture has no external decoder export; compare joins that text later.
        validate_replay(obs, response)
    except ValueError as exc:
        # The shared replay validator raises only fixed validation messages.
        raise ValueError(f"replay: {exc}") from None

    try:
        row = json.dumps({"utterance_id": ident, "observation": obs, "choice_response": response},
                         separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, RecursionError):
        raise ValueError("replay: contains invalid UTF-8 text or non-finite numbers") from None
    if len(row) > MAX_LINE_BYTES:
        raise ValueError("replay row exceeds 16 KiB")
    return row + b"\n"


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


class PrivateArguments(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # Never echo unexpected argument values, which could be supplied raw text.
        super().error("invalid arguments; use --help for required flags")


def main() -> int:
    parser = PrivateArguments(description=__doc__, allow_abbrev=False)
    parser.add_argument("--utterance-id", required=True, help="opaque case ID")
    parser.add_argument("--observation", required=True, type=Path, help="exact local pre-call observation JSON")
    parser.add_argument("--choice-response", required=True, type=Path, help="completed local Choice application JSON")
    parser.add_argument("--output", required=True, type=Path, help="new private local replay JSONL")
    parser.add_argument("--allow-raw-text", action="store_true", help="approve saving unredacted replay text locally")
    args = parser.parse_args()
    try:
        require_raw_approval(args.allow_raw_text)
        row = pack_replay(args.utterance_id, _read_input(args.observation, "observation"),
                          _read_input(args.choice_response, "Choice response"), allow_raw_text=args.allow_raw_text)
        write_new_private(args.output, row)
    except ValueError as exc:
        print(f"jev-choice-capture: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
