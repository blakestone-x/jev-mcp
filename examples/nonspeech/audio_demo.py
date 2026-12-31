"""Verify four synthetic silent WAVs, then change one sample without changing its clip ID."""

import json
import subprocess
import sys
import wave
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
PAIR = "--decision-delta-pair"


def fixtures(directory):
    # Freeze the audio inventory independently of both fictional decoder exports.
    digests = {}
    for n in range(1, 5):
        key = f"clip-{n:02d}"
        path = directory / f"{key}.wav"
        with wave.open(str(path), "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            wav.writeframes(b"\0\0" * (1600 * n))
        digests[key] = sha256(path.read_bytes()).hexdigest()

    with (directory / "audio.jsonl").open("w", encoding="utf-8") as manifest:
        for key, digest in digests.items():
            print(json.dumps({"utterance_id": key, "wav_sha256": digest}), file=manifest)

    for name in ("baseline.jsonl", "candidate.jsonl"):
        with (directory / name).open("w", encoding="utf-8") as export:
            for line in (HERE / name).read_bytes().splitlines():
                row = json.loads(line)
                key = row["utterance_id"]
                row.update(audio_filepath=f"{key}.wav", wav_sha256=digests[key])
                print(json.dumps(row), file=export)


def demo(directory):
    fixtures(directory)

    def run(*flags):
        return subprocess.run(
            [sys.executable, "-E", "-B", "-S", "-m", "jev_mcp.nonspeech",
             "--reviewed-nonspeech", HERE / "reviewed.json", "--reviewed-audio", directory,
             "--baseline", directory / "baseline.jsonl", "--candidate", directory / "candidate.jsonl", *flags],
            cwd=HERE.parents[1], capture_output=True, timeout=10,
        )

    counts = run()
    counts.check_returncode()
    report = json.loads(counts.stdout)
    arm = {"text_clips": 2, "inserted_words": 4}
    if report != {
        "schema": "jev-nonspeech-audio/v1", "verified_wav_files": 4, "clips": 4,
        "baseline": arm, "candidate": arm, "quiet_to_text": 1, "text_to_quiet": 1,
    }:
        raise ValueError("unexpected fixture counts")

    # First prove the exact export command works with the original bytes.
    control = run(PAIR)
    control.check_returncode()
    exported = [json.loads(line)["id"] for line in control.stdout.splitlines()]
    if exported != sorted(json.loads((HERE / "reviewed.json").read_bytes())):
        raise ValueError("incomplete export")

    path = directory / "clip-02.wav"
    changed = bytearray(path.read_bytes())
    changed[-2] ^= 1  # Low byte of the last PCM sample; header and length stay intact.
    path.write_bytes(changed)
    rejected = run(PAIR)
    if rejected.returncode != 2 or rejected.stdout or not rejected.stderr.startswith(b"jev-nonspeech:"):
        raise ValueError("expected rejection without output")
    return report


def main():
    try:
        with TemporaryDirectory() as temp:
            report = demo(Path(temp).resolve())
    except (OSError, ValueError, KeyError, TypeError, wave.Error, subprocess.SubprocessError):
        sys.exit("Could not reproduce the synthetic WAV comparison.")

    print(f"Verified WAV files: {report['verified_wav_files']}")
    for name in ("baseline", "candidate"):
        arm = report[name]
        print(f"{name.title()}: {arm['text_clips']}/{report['clips']} text clips, "
              f"{arm['inserted_words']} inserted words")
    print(f"Quiet to text: {report['quiet_to_text']} | Text to quiet: {report['text_to_quiet']}")
    print("Same ID, one changed WAV byte: rejected (exit 2, no paired output)")


if __name__ == "__main__":
    main()
