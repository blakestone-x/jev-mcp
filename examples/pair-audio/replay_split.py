"""Rehearse a two-split decoder evaluation with fictional bytes and scripted beams."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from make_demo import synthetic_wave, write_paired_wavs

ROOT = Path(__file__).resolve().parents[2]


def write_rows(path: Path, rows: list[dict[str, object]]) -> None:
    path.write_bytes("".join(json.dumps(row) + "\n" for row in rows).encode("ascii"))


def make_inputs(root: Path, *, reuse_dev_clip: bool = False) -> None:
    dev, test = root / "dev", root / "test"
    dev_clip = synthetic_wave(b"\x01\x00" * 16)
    dev_wavs = {"dev-block": dev_clip}
    test_wavs = {"test-bell": dev_clip if reuse_dev_clip else synthetic_wave(b"\x02\x00" * 16),
                 "test-drum": synthetic_wave(b"\x03\x00" * 16)}
    for directory, wave_files, references in (
        (dev, dev_wavs, {"dev-block": "Wood block."}),
        (test, test_wavs, {"test-bell": "Tin bell.", "test-drum": "Frame drum."}),
    ):
        write_paired_wavs(directory, wave_files)
        write_rows(directory / "references.jsonl",
                   [{"utterance_id": case, "reference": reference} for case, reference in references.items()])
        write_rows(directory / "groups.jsonl",
                   [{"utterance_id": case, "group": directory.name + "-session"} for case in wave_files])

    # Programmed candidate order, not recognition of the fixture WAV bytes.
    nemo, moonshine = [], []
    for case, left, right in (
        ("test-bell", ["Tin bell.", "Tin bowl."], ["Tin bowl.", "Tin bell."]),
        ("test-drum", ["Frame drone.", "Frame drum."], ["Frame drum.", "Frame drone."]),
    ):
        nemo.append({"utterance_id": case, "pred_text": left[0], "beams": [[left[0], -2], [left[1], -3]],
                     "wav_sha256": sha256(test_wavs[case]).hexdigest()})
        moonshine.append({"schema": "jev-moonshine-export/v1", "utterance_id": case,
                          "transformers_version": "4.57.6", "model_id": "moonshine-ai/moonshine-base",
                          "length_penalty": 1.0, "num_return_sequences": 2, "decoded_sequences": right,
                          "sequences_scores": [-0.5, -1.0], "completion": ["eos", "eos"]})
    write_rows(test / "nemo-beams.jsonl", nemo)
    write_rows(test / "moonshine-beams.jsonl", list(reversed(moonshine)))


def run(module: str, *args: str | Path) -> bytes:
    result = subprocess.run([sys.executable, "-B", "-S", "-m", f"jev_mcp.{module}", *args],
                            cwd=ROOT, capture_output=True, timeout=30)
    if result.returncode:
        # This wrapper passes only freshly generated fictional data to Jev.
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(message or f"{module} did not complete")
    return result.stdout


def build(output: Path | None, *, reuse_dev_clip: bool = False) -> bytes:
    with TemporaryDirectory(prefix="jev-fictional-split-") as dirname:
        work = Path(dirname)
        make_inputs(work, reuse_dev_clip=reuse_dev_clip)
        dev, test = work / "dev", work / "test"
        split = run("split_preflight", "--dev-dir", dev, "--test-dir", test)
        result = json.loads(split)
        if result["schema"] != "jev-paired-split-preflight/v1":
            raise ValueError("unexpected split preflight report")
        receipt = work / "test-preflight.json"
        receipt.write_bytes(json.dumps(result["test"]["preflight"], indent=2).encode("ascii") + b"\n")
        destination: tuple[str | Path, ...] = () if output is None else ("--output", output.absolute())
        return run("decoder_compare", "--nemo", test / "nemo-beams.jsonl",
                   "--moonshine", test / "moonshine-beams.jsonl", "--references", test / "references.jsonl",
                   "--nemo-dir", test / "nemo", "--moonshine-dir", test / "moonshine",
                   "--preflight", receipt, "--expected-saved-candidates", "2", *destination)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", type=Path, help="new UTF-8 report file instead of stdout")
    parser.add_argument("--reuse-dev-clip", action="store_true",
                        help="negative example: rename one exact dev WAV into the held-out test set")
    args = parser.parse_args()
    try:
        report = build(args.output, reuse_dev_clip=args.reuse_dev_clip)
    except (OSError, KeyError, TypeError, subprocess.TimeoutExpired):
        print("jev-split-demo: could not finish the local demo; do not use any incomplete output", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"jev-split-demo: {exc}", file=sys.stderr)
        return 2
    if args.output is None:
        sys.stdout.buffer.write(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
