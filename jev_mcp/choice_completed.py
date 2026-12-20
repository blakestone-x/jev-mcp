"""Read a bounded, explicit set of completed Choice inputs without writing archives."""

from __future__ import annotations

import re
from pathlib import Path
from typing import cast

from ._nbest_io import exact_object
from ._rank_baseline import MAX_BYTES, MAX_LINE_BYTES, MAX_ROWS, utterance_id
from .choice_assemble import read_leaf
from .choice_capture import pack_replay, parse_document
from .pair_audio import Arm, open_arm

SCHEMA = "jev-choice-completed/v1"
_FIELDS = ("observation", "prepared_request", "choice_response")
_BASENAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}\.json")
_DEVICE = re.compile(r"con|prn|aux|nul|com[0-9]|lpt[0-9]")


def _read(directory: Arm, name: str, label: str) -> bytes:
    try:
        return read_leaf(directory, name, MAX_LINE_BYTES)
    except (OSError, ValueError):
        raise ValueError(f"{label}: expected a bounded regular file, not a link") from None


def _packet(directory: Arm, name: str) -> bytes:
    manifest = exact_object(parse_document(_read(directory, name, "manifest"), "manifest"),
                            {"schema", "cases"}, "completed-case manifest")
    items = manifest["cases"]
    if (manifest["schema"] != SCHEMA or not isinstance(items, list)
            or not 1 <= len(cast(list[object], items)) <= MAX_ROWS):
        raise ValueError(f"expected {SCHEMA} and 1 to {MAX_ROWS} cases")
    ids: set[str] = set()
    packet = bytearray()
    for number, item in enumerate(cast(list[object], items), 1):
        try:
            row = exact_object(item, {"utterance_id", *_FIELDS}, "completed case")
            ident = utterance_id(row["utterance_id"], ids)
            names: list[str] = []
            for field in _FIELDS:
                value = row[field]
                if not isinstance(value, str) or not _BASENAME.fullmatch(value) or _DEVICE.fullmatch(value[:-5]):
                    raise ValueError(f"{field}: expected a portable lowercase JSON basename")
                names.append(value)
            if len(set(names)) != len(names):
                raise ValueError("case must use a different file for each input role")
            observation, prepared, response = (_read(directory, leaf, role)
                                               for leaf, role in zip(names, _FIELDS, strict=True))
            packed = pack_replay(ident, observation, response, allow_raw_text=True, prepared_request_json=prepared)
            if len(packet) + len(packed) > MAX_BYTES:
                raise ValueError("in-memory replay exceeds 256 KiB")
            packet.extend(packed)
        except ValueError as exc:
            raise ValueError(f"completed case {number}: {exc}") from None
    return bytes(packet)


def read_completed_cases(manifest: Path) -> bytes:
    """Return the same canonical replay bytes an explicit archive would contain, in memory only."""
    try:
        with open_arm(manifest.parent) as directory:
            return _packet(directory, manifest.name)
    except (OSError, RuntimeError):
        raise ValueError("expected a readable local manifest directory") from None
