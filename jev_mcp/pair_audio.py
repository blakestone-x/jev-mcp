"""Verify paired local RIFF/WAVE files against two explicit SHA-256 manifests."""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
from collections.abc import Generator, Set
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import BinaryIO, Literal, NoReturn, TypedDict, cast

from . import moonshine_beams, nemo_beams
from ._local_output import write_new_private
from ._nbest_io import exact_object, reject_duplicate_fields
from ._rank_baseline import MAX_BYTES, MAX_LINE_BYTES, MAX_ROWS, parse_jsonl, parse_references, utterance_id
from ._slice_manifest import read_slice_manifest

SCHEMA = "jev-pair-audio/v1"
BIND_SCHEMA = "jev-pair-audio-bind/v1"
INPUT_SCHEMA = "jev-pair-inputs/v1"
SLICED_INPUT_SCHEMA = "jev-pair-inputs/v2"
MAX_INPUT_RECEIPT_BYTES = 4_096
MAX_WAV_BYTES = 16 * 1024 * 1024
MAX_ARM_BYTES = 128 * 1024 * 1024
BLOCK_BYTES = 65_536
HEX_DIGEST = re.compile(r"[0-9a-f]{64}")
DEVICE_ID = re.compile(r"con|prn|aux|nul|com[0-9]|lpt[0-9]")
OPEN_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
_WINDOWS = os.name == "nt"


class Receipt(TypedDict):
    schema: str
    verified_cases: int
    verified_bytes_per_arm: int
    nemo_manifest_sha256: str
    moonshine_manifest_sha256: str
    cohort_sha256: str


class NemoExport(TypedDict):
    sha256: str
    wav_digest_declarations: Literal["matched", "not-present"]


class MoonshineExport(TypedDict):
    sha256: str


class Exports(TypedDict):
    nemo: NemoExport
    moonshine: MoonshineExport


class _InputFields(TypedDict):
    audio: Receipt
    references_sha256: str
    reference_words: int


class InputReceipt(_InputFields):
    schema: Literal["jev-pair-inputs/v1"]


class SlicedInputReceipt(_InputFields):
    schema: Literal["jev-pair-inputs/v2"]
    slice_manifest_sha256: str


class BoundReceipt(TypedDict):
    schema: str
    audio: Receipt
    exports: Exports
    binding_sha256: str


def _link(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & REPARSE)


@dataclass(frozen=True)
class Arm:
    path: Path
    identity: os.stat_result
    fd: int | None

    def stat_leaf(self, name: str) -> os.stat_result:
        if self.fd is not None:
            return os.stat(name, dir_fd=self.fd, follow_symlinks=False)
        identity = self.path.lstat()
        if _link(identity) or not os.path.samestat(self.identity, identity):
            raise ValueError("arm directory changed during verification")
        return (self.path / name).lstat()

    def open_leaf(self, name: str) -> int:
        if self.fd is not None:
            return os.open(name, OPEN_FLAGS, dir_fd=self.fd)
        return os.open(self.path / name, OPEN_FLAGS)


@contextmanager
def open_arm(path: Path) -> Generator[Arm, None, None]:
    # The CLI argument chooses the directory; manifest contents cannot choose paths.
    resolved = path.resolve(strict=True)
    initial = resolved.lstat()
    if _link(initial) or not stat.S_ISDIR(initial.st_mode):
        raise ValueError("arm must resolve to a local directory")
    if os.open in os.supports_dir_fd and os.stat in os.supports_dir_fd and os.stat in os.supports_follow_symlinks:
        fd = os.open(resolved, OPEN_FLAGS | getattr(os, "O_DIRECTORY", 0))
        try:
            held = os.fstat(fd)
            if not os.path.samestat(initial, held):
                raise ValueError("arm directory changed during verification")
            yield Arm(resolved, held, fd)
        finally:
            os.close(fd)
    else:
        yield Arm(resolved, initial, None)


def _same_file(before: os.stat_result, after: os.stat_result) -> bool:
    return (os.path.samestat(before, after) and before.st_size == after.st_size
            and before.st_mtime_ns == after.st_mtime_ns)


def _unchanged(before: os.stat_result, after: os.stat_result) -> bool:
    return _same_file(before, after) and before.st_ctime_ns == after.st_ctime_ns


def _same_path_and_handle(named: os.stat_result, opened: os.stat_result) -> bool:
    if not _WINDOWS:
        return _unchanged(named, opened)
    if not named.st_ino or not opened.st_ino:
        return False  # Equal missing file IDs cannot establish identity.
    # CPython 3.12 Windows lstat reports creation time in st_ctime_ns for
    # compatibility, whereas fstat can report the handle's ChangeTime.
    # Compare creation time across APIs; keep ctime comparisons within each API.
    named_birth = getattr(named, "st_birthtime_ns", None)
    opened_birth = getattr(opened, "st_birthtime_ns", None)
    if named_birth is None and opened_birth is None:
        return _unchanged(named, opened)
    return _same_file(named, opened) and named_birth == opened_birth


@contextmanager
def open_regular(arm: Arm, name: str, *, minimum: int, limit: int) -> Generator[tuple[BinaryIO, int], None, None]:
    initial = arm.stat_leaf(name)
    if _link(initial) or not stat.S_ISREG(initial.st_mode):
        raise ValueError("expected a regular file, not a link or special file")
    if not minimum <= initial.st_size <= limit:
        raise ValueError("file size is outside verification limits")
    fd = arm.open_leaf(name)
    with os.fdopen(fd, "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or not _same_path_and_handle(initial, opened):
            raise ValueError("file changed before verification")
        # Also check the named leaf before reading, especially on platforms
        # without O_NOFOLLOW and directory-relative descriptors.
        named = arm.stat_leaf(name)
        if _link(named) or not _unchanged(initial, named) or not _same_path_and_handle(named, opened):
            raise ValueError("file changed before verification")
        yield stream, opened.st_size
        final = arm.stat_leaf(name)
        handle_final = os.fstat(stream.fileno())
        if (_link(final) or not _unchanged(initial, final) or not _unchanged(opened, handle_final)
                or not _same_path_and_handle(final, handle_final)):
            raise ValueError("file changed during verification")


def _manifest(arm: Arm) -> tuple[dict[str, str], str]:
    with open_regular(arm, "audio.jsonl", minimum=1, limit=MAX_BYTES) as (stream, size):
        raw = stream.read(size + 1)
        if len(raw) != size:
            raise ValueError("manifest changed while it was read")
    records: dict[str, str] = {}
    ids: set[str] = set()
    lines = raw.split(b"\n")
    if lines[-1] == b"":
        lines.pop()
    if not 1 <= len(lines) <= MAX_ROWS:
        raise ValueError("manifest must contain 1 to 128 records")
    for number, line in enumerate(lines, 1):
        try:
            if not line.strip() or len(line) > MAX_LINE_BYTES:
                raise ValueError("blank or oversized manifest record")
            value: object = json.loads(line.decode("utf-8"), object_pairs_hook=reject_duplicate_fields)
            record = exact_object(value, {"utterance_id", "wav_sha256"}, "audio manifest row")
            ident = utterance_id(record["utterance_id"], ids)
            if DEVICE_ID.fullmatch(ident):
                raise ValueError("reserved file basename")
            digest = record["wav_sha256"]
            if not isinstance(digest, str) or HEX_DIGEST.fullmatch(digest) is None:
                raise ValueError("wav_sha256 must be 64 lowercase hexadecimal digits")
        except (ValueError, RecursionError) as exc:
            raise ValueError(f"manifest line {number}: invalid or duplicate ID, digest, shape or record limit") from exc
        records[ident] = digest
    return records, sha256(raw).hexdigest()


def _wav(arm: Arm, ident: str, expected: str, budget: int) -> int:
    with open_regular(arm, ident + ".wav", minimum=12, limit=min(MAX_WAV_BYTES, budget)) as (stream, size):
        header = stream.read(12)
        if (len(header) != 12 or header[:4] != b"RIFF" or header[8:] != b"WAVE"
                or int.from_bytes(header[4:8], "little") + 8 != size):
            raise ValueError("expected a RIFF/WAVE header with matching file size")
        digest = sha256(header)
        remaining = size - len(header)
        while remaining:
            block = stream.read(min(BLOCK_BYTES, remaining))
            if not block:
                raise ValueError("WAV changed while it was read")
            digest.update(block)
            remaining -= len(block)
        if stream.read(1):
            raise ValueError("WAV changed while it was read")
        if digest.hexdigest() != expected:
            raise ValueError("WAV bytes disagree with the declared SHA-256")
        return size


def _detail(error: Exception) -> str:
    return str(error) if type(error) is ValueError else "unreadable or missing local input"


def verify_reviewed_wavs(directory: Path, reviewed_ids: Set[str]) -> dict[str, str]:
    """Return verified digests for one reviewed directory, independent of decoder exports."""
    with open_arm(directory) as arm:
        records, _ = _manifest(arm)
        if records.keys() != reviewed_ids:
            raise ValueError("audio manifest must match the reviewed IDs exactly")
        remaining = MAX_ARM_BYTES
        for ident, digest in records.items():
            remaining -= _wav(arm, ident, digest, remaining)
    return records


def _verify_audio(
    nemo_dir: Path, moonshine_dir: Path, *, reference_ids: Set[str] | None = None,
) -> tuple[Receipt, dict[str, str]]:
    with open_arm(nemo_dir) as nemo, open_arm(moonshine_dir) as moon:
        if os.path.samestat(nemo.identity, moon.identity):
            raise ValueError("choose two distinct arm directories")
        try:
            left, left_hash = _manifest(nemo)
        except (OSError, ValueError) as exc:
            raise ValueError(f"NeMo manifest: {_detail(exc)}") from exc
        try:
            right, right_hash = _manifest(moon)
        except (OSError, ValueError) as exc:
            raise ValueError(f"Moonshine manifest: {_detail(exc)}") from exc

        missing = left.keys() - right.keys()
        extra = right.keys() - left.keys()
        if missing or extra:
            raise ValueError(f"arm IDs differ: {len(missing)} missing in Moonshine, {len(extra)} extra in Moonshine")
        mismatch = sum(left[key] != right[key] for key in left)
        if mismatch:
            raise ValueError(f"declared WAV digests differ for {mismatch} case(s)")

        if reference_ids is not None:
            missing, extra = left.keys() - reference_ids, reference_ids - left.keys()
            if missing or extra:
                raise ValueError(f"reference IDs differ from audio: {len(missing)} missing, {len(extra)} extra")

        total = 0
        cohort = sha256((SCHEMA + "\n").encode("ascii"))
        for index, ident in enumerate(sorted(left), 1):
            try:
                nemo_size = _wav(nemo, ident, left[ident], MAX_ARM_BYTES - total)
            except (OSError, ValueError) as exc:
                raise ValueError(f"NeMo case {index}: {_detail(exc)}") from exc
            try:
                moon_size = _wav(moon, ident, right[ident], MAX_ARM_BYTES - total)
            except (OSError, ValueError) as exc:
                raise ValueError(f"Moonshine case {index}: {_detail(exc)}") from exc
            if nemo_size != moon_size:
                raise ValueError("paired WAV byte counts differ")
            total += nemo_size
            # ID has no NUL; the fixed-length hash and size make framing unambiguous.
            cohort.update(ident.encode("ascii") + b"\0" + bytes.fromhex(left[ident]) + nemo_size.to_bytes(8, "big"))
    receipt: Receipt = {
        "schema": SCHEMA,
        "verified_cases": len(left),
        "verified_bytes_per_arm": total,
        "nemo_manifest_sha256": left_hash,
        "moonshine_manifest_sha256": right_hash,
        "cohort_sha256": cohort.hexdigest(),
    }

    return receipt, left


def verify(nemo_dir: Path, moonshine_dir: Path) -> Receipt:
    return _verify_audio(nemo_dir, moonshine_dir)[0]


def read_paired_input_rows(path: Path, label: str) -> tuple[list[tuple[int, dict[str, object]]], str]:
    # An explicit CLI filename is the only path consulted. Parse and
    # hash its one snapshot rather than reopening the file for a receipt.
    with open_arm(path.parent) as arm, open_regular(arm, path.name, minimum=1, limit=MAX_BYTES) as (stream, size):
        raw = stream.read(size + 1)
        if len(raw) != size:
            raise ValueError(f"{label} changed while it was read")
    return parse_jsonl(raw)


def read_preflight_snapshot(
    nemo_dir: Path, moonshine_dir: Path, references: Path, *, slice_manifest: Path | None = None,
) -> tuple[InputReceipt | SlicedInputReceipt, dict[str, str]]:
    """Check one reference snapshot and return private IDs and verified WAV digests."""
    try:
        rows, digest = read_paired_input_rows(references, "reference input")
        reviewed = parse_references(rows)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValueError(f"References: {_detail(exc)}") from exc
    manifest = None if slice_manifest is None else read_slice_manifest(slice_manifest)
    if manifest is not None:
        manifest.check_cohort(reviewed.keys())
    audio, verified = _verify_audio(nemo_dir, moonshine_dir, reference_ids=reviewed.keys())
    receipt: _InputFields = {"audio": audio, "references_sha256": digest,
                             "reference_words": sum(map(len, reviewed.values()))}
    if manifest is None:
        return {"schema": INPUT_SCHEMA, **receipt}, verified
    return {"schema": SLICED_INPUT_SCHEMA, **receipt, "slice_manifest_sha256": manifest.digest}, verified


def preflight(
    nemo_dir: Path, moonshine_dir: Path, references: Path, *, slice_manifest: Path | None = None,
) -> InputReceipt | SlicedInputReceipt:
    """Verify one separately reviewed reference snapshot before producing any exports."""
    return read_preflight_snapshot(nemo_dir, moonshine_dir, references, slice_manifest=slice_manifest)[0]


def _receipt_hash(value: object) -> bool:
    return isinstance(value, str) and HEX_DIGEST.fullmatch(value) is not None


class AudioAnchor(TypedDict):
    cohort_sha256: str
    verified_cases: int
    verified_bytes_per_arm: int


def _receipt_fields(value: object) -> set[str]:
    fields = {"schema", "audio", "references_sha256", "reference_words"}
    if isinstance(value, dict) and cast(dict[str, object], value).get("schema") == SLICED_INPUT_SCHEMA:
        fields.add("slice_manifest_sha256")
    return fields


def check_input_receipt(
    path: Path, *, reference_digest: str, cases: int, words: int, slice_digest: str | None = None,
) -> AudioAnchor:
    """Check references and return the qualifying, still unverified audio claims."""
    try:
        with open_arm(path.parent) as arm, open_regular(arm, path.name, minimum=1,
                                                      limit=MAX_INPUT_RECEIPT_BYTES) as (stream, size):
            raw = stream.read(size + 1)
            if len(raw) != size:
                raise ValueError
        value: object = json.loads(raw.decode("utf-8"), object_pairs_hook=reject_duplicate_fields)
        outer = exact_object(value, _receipt_fields(value), "receipt")
        audio = exact_object(outer["audio"], {"schema", "verified_cases", "verified_bytes_per_arm",
                                              "nemo_manifest_sha256", "moonshine_manifest_sha256", "cohort_sha256"},
                             "audio receipt")
    except (OSError, RuntimeError, ValueError):
        raise ValueError("preflight: expected a bounded local jev-pair-inputs receipt with unique fields") from None
    if outer["schema"] not in (INPUT_SCHEMA, SLICED_INPUT_SCHEMA) or audio["schema"] != SCHEMA:
        raise ValueError("preflight: unsupported receipt schema")
    if not all(_receipt_hash(item) for item in (
        outer["references_sha256"], audio["nemo_manifest_sha256"], audio["moonshine_manifest_sha256"],
        audio["cohort_sha256"],
    )):
        raise ValueError("preflight: invalid SHA-256 fields")
    if outer["schema"] == SLICED_INPUT_SCHEMA:
        if not _receipt_hash(outer["slice_manifest_sha256"]):
            raise ValueError("preflight: invalid slice manifest SHA-256")
        if slice_digest is None:
            raise ValueError("preflight: anchored slices require --slice-manifest")
        if outer["slice_manifest_sha256"] != slice_digest:
            raise ValueError("preflight: slice manifest bytes changed")
    declared_cases = audio["verified_cases"]
    declared_bytes = audio["verified_bytes_per_arm"]
    declared_words = outer["reference_words"]
    if (type(declared_cases) is not int or type(declared_bytes) is not int or type(declared_words) is not int
            or not 1 <= declared_cases <= MAX_ROWS
            or not 12 * declared_cases <= declared_bytes <= min(MAX_ARM_BYTES, MAX_WAV_BYTES * declared_cases)
            or not declared_cases <= declared_words <= 250 * declared_cases):
        raise ValueError("preflight: inconsistent case, WAV byte, or reference word counts")
    if outer["references_sha256"] != reference_digest:
        raise ValueError("preflight: reference bytes changed")
    if declared_cases != cases or declared_words != words:
        raise ValueError("preflight: reference cohort count or word denominator differs")
    return {"cohort_sha256": cast(str, audio["cohort_sha256"]), "verified_cases": declared_cases,
            "verified_bytes_per_arm": declared_bytes}


def _same_ids(ids: set[str], expected: dict[str, str]) -> None:
    missing, extra = expected.keys() - ids, ids - expected.keys()
    if missing or extra:
        raise ValueError(f"export IDs differ from verified audio: {len(missing)} missing, {len(extra)} extra")


def _nemo_declarations(
    records: list[tuple[int, dict[str, object]]], expected: dict[str, str],
) -> Literal["matched", "not-present"]:
    present = sum("wav_sha256" in row for _, row in records)
    if not present:
        return "not-present"
    if present != len(records):
        raise ValueError("wav_sha256 declarations must be present for every NeMo export row or none")
    for line, row in records:
        ident = row["utterance_id"]
        # The strict NeMo parser and exact cohort check ran first.
        if not isinstance(ident, str) or row["wav_sha256"] != expected[ident]:
            raise ValueError(f"export line {line}: declared wav_sha256 differs from verified audio")
    return "matched"


def bind(nemo_dir: Path, moonshine_dir: Path, nemo_export: Path, moonshine_export: Path) -> BoundReceipt:
    audio, expected = _verify_audio(nemo_dir, moonshine_dir)
    try:
        records, nemo_digest = read_paired_input_rows(nemo_export, "export")
        nemo = nemo_beams.parse_manifest(records)
        _same_ids({row["utterance_id"] for row in nemo}, expected)
        declarations = _nemo_declarations(records, expected)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValueError(f"NeMo export: {_detail(exc)}") from exc
    try:
        source, moonshine = moonshine_beams.parse_export(*read_paired_input_rows(moonshine_export, "export"))
        moonshine_beams.require_complete_beams(moonshine)
        _same_ids({row["utterance_id"] for row in moonshine}, expected)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValueError(f"Moonshine export: {_detail(exc)}") from exc
    moonshine_digest = source["export_sha256"]
    binding = sha256(
        (BIND_SCHEMA + "\n").encode("ascii") + bytes.fromhex(audio["cohort_sha256"])
        + b"nemo\0" + bytes.fromhex(nemo_digest)
        + b"moonshine\0" + bytes.fromhex(moonshine_digest)
    )
    return {
        "schema": BIND_SCHEMA,
        "audio": audio,
        "exports": {
            "nemo": {"sha256": nemo_digest, "wav_digest_declarations": declarations},
            "moonshine": {"sha256": moonshine_digest},
        },
        "binding_sha256": binding.hexdigest(),
    }


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # argparse can echo arbitrary unexpected arguments, including filenames.
        self.exit(2, "jev-pair-audio: pass --nemo-dir DIR and --moonshine-dir DIR (see --help)\n")


def main() -> int:
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--nemo-dir", type=Path, required=True,
                        help="directory containing audio.jsonl and ID.wav files")
    parser.add_argument("--moonshine-dir", type=Path, required=True, help="separate directory with the paired inputs")
    parser.add_argument("--nemo-export", type=Path, help="optional raw NeMo beam JSONL to bind; supply both exports")
    parser.add_argument("--moonshine-export", type=Path, help="optional raw Moonshine export JSONL to bind")
    parser.add_argument("--references", type=Path,
                        help="preflight a separately reviewed reference JSONL before decoding")
    parser.add_argument("--slice-manifest", type=Path, help="freeze one declared slice per reviewed case")
    parser.add_argument("--output", type=Path, help="save UTF-8 JSON to a new local file instead of stdout")
    args = parser.parse_args()
    try:
        if args.slice_manifest is not None and args.references is None:
            raise ValueError("--slice-manifest requires --references for preflight")
        receipt: Receipt | BoundReceipt | InputReceipt | SlicedInputReceipt
        if args.references is not None:
            if args.nemo_export is not None or args.moonshine_export is not None:
                raise ValueError("use --references for preflight without export paths")
            receipt = preflight(args.nemo_dir, args.moonshine_dir, args.references, slice_manifest=args.slice_manifest)
        elif args.nemo_export is None and args.moonshine_export is None:
            receipt = verify(args.nemo_dir, args.moonshine_dir)
        elif args.nemo_export is None or args.moonshine_export is None:
            raise ValueError("supply both --nemo-export and --moonshine-export, or neither")
        else:
            receipt = bind(args.nemo_dir, args.moonshine_dir, args.nemo_export, args.moonshine_export)
        encoded = json.dumps(receipt, indent=2)
        if args.output is not None:
            write_new_private(args.output, (encoded + "\n").encode("utf-8"))
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"jev-pair-audio: {_detail(exc)}", file=sys.stderr)
        return 2
    if args.output is None:
        print(encoded)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
