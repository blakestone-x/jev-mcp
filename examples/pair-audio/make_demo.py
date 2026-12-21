"""Create fictional local WAV pairs in a new directory for the receipt demo."""

from __future__ import annotations

import argparse
import io
import json
import wave
from hashlib import sha256
from pathlib import Path


def synthetic_wave(frames: bytes) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16_000)
        output.writeframes(frames)
    return buffer.getvalue()


def write_paired_wavs(root: Path, data: dict[str, bytes]) -> None:
    """Write two paired WAV directories and their manifests below a new root."""
    root.mkdir()  # Fail if it exists; do not overwrite a previous demo.
    for arm in ("nemo", "moonshine"):
        directory = root / arm
        directory.mkdir()
        for key, content in data.items():
            (directory / (key + ".wav")).write_bytes(content)
        ordered = data if arm == "nemo" else reversed(data)
        rows = [json.dumps({"utterance_id": key, "wav_sha256": sha256(data[key]).hexdigest()}) for key in ordered]
        (directory / "audio.jsonl").write_bytes(("\n".join(rows) + "\n").encode("ascii"))


def make_demo(root: Path, *, with_exports: bool = False, with_comparison: bool = False) -> None:
    data = {"example-01": synthetic_wave(b"\0\0" * 80), "example-02": synthetic_wave(b"\1\0" * 120)}
    write_paired_wavs(root, data)
    if with_exports or with_comparison:
        nemo = []
        moonshine = []
        for key, content in data.items():
            nemo.append({
                "utterance_id": key, "pred_text": "Fictional bell.", "beams": [["Fictional bell.", -2]],
                "wav_sha256": sha256(content).hexdigest(),
            })
            moonshine.append({
                "schema": "jev-moonshine-export/v1", "utterance_id": key, "transformers_version": "4.57.6",
                "model_id": "moonshine-ai/moonshine-base", "length_penalty": 1.0,
                "num_return_sequences": 1, "decoded_sequences": ["Imaginary bell."],
                "sequences_scores": [-0.5], "completion": ["eos"],
            })
        for name, records in (("nemo-beams.jsonl", nemo), ("moonshine-beams.jsonl", list(reversed(moonshine)))):
            (root / name).write_bytes("".join(json.dumps(record) + "\n" for record in records).encode("ascii"))
    if with_comparison:
        # Supply independent fictional gold, not a runtime copy of either decoder's predictions.
        gold = {"example-02": "Imaginary bell.", "example-01": "Fictional bell."}
        rows = [json.dumps({"utterance_id": key, "reference": text}) for key, text in gold.items()]
        (root / "references.jsonl").write_bytes(("\n".join(rows) + "\n").encode("ascii"))




def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="new demo directory")
    parser.add_argument("--with-exports", action="store_true", help="also write two fictional raw beam exports")
    parser.add_argument("--with-comparison", action="store_true",
                        help="write the same fictional exports and a separate reviewed-reference fixture")
    args = parser.parse_args()
    make_demo(args.directory, with_exports=args.with_exports, with_comparison=args.with_comparison)


if __name__ == "__main__":
    main()
