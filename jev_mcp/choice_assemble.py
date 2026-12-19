"""Assemble explicitly listed completed Choice captures into one local replay."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import cast

from ._local_output import write_new_private
from ._nbest_io import exact_object
from ._rank_baseline import MAX_BYTES, MAX_LINE_BYTES, MAX_ROWS
from .choice_capture import (
    PrivateArguments,
    check_capture_line,
    parse_document,
    require_raw_approval,
)
from .pair_audio import Arm, open_arm, open_regular

SCHEMA = "jev-choice-assembly/v1"
_CAPTURE_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}\.jsonl")
_DEVICE_NAME = re.compile(r"con|prn|aux|nul|com[0-9]|lpt[0-9]")


def _manifest(raw: bytes) -> list[str]:
    manifest = exact_object(parse_document(raw, "manifest"), {"schema", "captures"}, "manifest")
    if manifest["schema"] != SCHEMA:
        raise ValueError("unsupported assembly manifest schema")
    names = manifest["captures"]
    if not isinstance(names, list) or not 1 <= len(cast(list[object], names)) <= MAX_ROWS:
        raise ValueError(f"manifest must list 1 to {MAX_ROWS} captures")
    result: list[str] = []
    used: set[str] = set()
    for number, name in enumerate(cast(list[object], names), 1):
        if (not isinstance(name, str) or not _CAPTURE_NAME.fullmatch(name)
                or _DEVICE_NAME.fullmatch(name[:-6])):
            raise ValueError(f"manifest entry {number}: expected a portable lowercase JSONL basename")
        if name in used:
            raise ValueError(f"manifest entry {number}: duplicate capture filename")
        used.add(name)
        result.append(name)
    return result


def _read_leaf(directory: Arm, name: str, limit: int) -> bytes:
    with open_regular(directory, name, minimum=1, limit=limit) as (stream, size):
        snapshot = stream.read(size + 1)
        if len(snapshot) != size:
            raise ValueError("file changed while being read")
    return snapshot


def _assemble_from(directory: Arm, manifest_name: str) -> bytes:
    try:
        index = _read_leaf(directory, manifest_name, MAX_LINE_BYTES)
    except (OSError, ValueError):
        raise ValueError("manifest: expected a bounded readable regular file, not a link") from None
    names = _manifest(index)
    seen: set[str] = set()
    rows = bytearray()
    for number, name in enumerate(names, 1):
        try:
            row = _read_leaf(directory, name, MAX_LINE_BYTES + 1)
        except (OSError, ValueError):
            raise ValueError(f"capture {number}: expected a bounded readable regular file, not a link") from None
        if not row.endswith(b"\n") or row.count(b"\n") != 1 or b"\r" in row:
            raise ValueError(f"capture {number}: expected exactly one LF-terminated capture row")
        try:
            check_capture_line(row[:-1], seen)
        except ValueError as exc:
            # All shared capture/replay validation messages are fixed text.
            raise ValueError(f"capture {number}: {exc}") from None
        if len(rows) + len(row) > MAX_BYTES:
            raise ValueError("assembly exceeds 256 KiB")
        rows.extend(row)
    return bytes(rows)


def assemble(manifest: Path, destination: Path, *, allow_raw_text: bool = False) -> None:
    """Validate all captures, then create a new replay without changing any input."""
    require_raw_approval(allow_raw_text)
    try:
        with open_arm(manifest.parent) as directory:
            packet = _assemble_from(directory, manifest.name)
    except (OSError, RuntimeError):
        raise ValueError("expected a readable local manifest directory") from None
    write_new_private(destination, packet)


def main() -> int:
    parser = PrivateArguments(description=__doc__, allow_abbrev=False)
    parser.add_argument("--manifest", required=True, type=Path, help="local assembly manifest JSON")
    parser.add_argument("--output", required=True, type=Path, help="new private local replay JSONL")
    parser.add_argument("--allow-raw-text", action="store_true", help="approve saving unredacted replay text locally")
    args = parser.parse_args()
    try:
        assemble(args.manifest, args.output, allow_raw_text=args.allow_raw_text)
    except ValueError as exc:
        print(f"jev-choice-assemble: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
