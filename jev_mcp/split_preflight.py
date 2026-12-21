"""Check exact local dev/test separation before preparing a paired decoder evaluation."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import NamedTuple, TypedDict

from ._local_output import write_new_private
from ._nbest_io import exact_object
from ._rank_baseline import OPAQUE_ID, utterance_id
from .choice_capture import PrivateArguments
from .pair_audio import InputReceipt, SlicedInputReceipt, read_paired_input_rows, read_preflight_snapshot


class Split(NamedTuple):
    preflight: InputReceipt | SlicedInputReceipt
    audio: dict[str, str]
    groups: set[str]
    groups_digest: str


class SplitSummary(TypedDict):
    preflight: InputReceipt | SlicedInputReceipt
    declared_groups: int
    groups_sha256: str


def _split(root: Path, label: str) -> Split:
    try:
        preflight, audio = read_preflight_snapshot(root / "nemo", root / "moonshine", root / "references.jsonl")
        rows, digest = read_paired_input_rows(root / "groups.jsonl", "group input")
        seen: set[str] = set()
        groups: set[str] = set()
        for line, row in rows:
            try:
                fields = exact_object(row, {"utterance_id", "group"}, "group row")
                utterance_id(fields["utterance_id"], seen)
                group = fields["group"]
                if not isinstance(group, str) or OPAQUE_ID.fullmatch(group) is None:
                    raise ValueError("expected an opaque group identifier")
                groups.add(group)
            except ValueError as exc:
                raise ValueError(f"group input line {line}: {exc}") from None
        missing, extra = audio.keys() - seen, seen - audio.keys()
        if missing or extra:
            raise ValueError(f"group IDs differ from verified cohort: {len(missing)} missing, {len(extra)} extra")
        return Split(preflight, audio, groups, digest)
    except (OSError, ValueError, RuntimeError) as exc:
        detail = str(exc) if type(exc) is ValueError else "unreadable or missing local input"
        raise ValueError(f"{label}: {detail}") from None


def _public(split: Split) -> SplitSummary:
    return {"preflight": split.preflight, "declared_groups": len(split.groups), "groups_sha256": split.groups_digest}


def main() -> int:
    parser = PrivateArguments(description=__doc__, allow_abbrev=False)
    parser.add_argument("--dev-dir", type=Path, required=True, help="local dev root with both arms and sidecars")
    parser.add_argument("--test-dir", type=Path, required=True, help="local held-out test root, same explicit layout")
    parser.add_argument("--output", type=Path, help="save JSON to a new local file instead of stdout")
    args = parser.parse_args()
    try:
        dev = _split(args.dev_dir, "Dev")
        test = _split(args.test_dir, "Test")
        shared_ids = len(dev.audio.keys() & test.audio.keys())
        shared_wavs = len(set(dev.audio.values()) & set(test.audio.values()))
        shared_groups = len(dev.groups & test.groups)
        if shared_ids or shared_wavs or shared_groups:
            raise ValueError(
                f"dev/test overlap: {shared_ids} case IDs, {shared_wavs} distinct exact WAV byte fingerprints, "
                f"{shared_groups} declared groups"
            )
        report = {"schema": "jev-paired-split-preflight/v1", "dev": _public(dev), "test": _public(test)}
        encoded = json.dumps(report, indent=2) + "\n"
        if args.output is not None:
            write_new_private(args.output, encoded.encode("utf-8"))
        else:
            sys.stdout.write(encoded)
    except ValueError as exc:
        print(f"jev-paired-split-preflight: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
