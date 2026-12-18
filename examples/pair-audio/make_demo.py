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


def make_demo(root: Path) -> None:
    root.mkdir()  # Fail if it exists; do not overwrite a previous demo.
    data = {"example-01": synthetic_wave(b"\0\0" * 80), "example-02": synthetic_wave(b"\1\0" * 120)}
    for arm in ("nemo", "moonshine"):
        directory = root / arm
        directory.mkdir()
        for key, content in data.items():
            (directory / (key + ".wav")).write_bytes(content)
        ordered = data if arm == "nemo" else reversed(data)
        rows = [json.dumps({"utterance_id": key, "wav_sha256": sha256(data[key]).hexdigest()}) for key in ordered]
        (directory / "audio.jsonl").write_bytes(("\n".join(rows) + "\n").encode("ascii"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="new demo directory")
    args = parser.parse_args()
    make_demo(args.directory)


if __name__ == "__main__":
    main()
