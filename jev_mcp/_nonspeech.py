"""Compare recorded top picks on caller-reviewed speech and non-speech cohorts, not the audio itself."""

import json
from pathlib import Path
from typing import cast

from ._nbest_io import exact_object
from ._rank_baseline import MAX_LINE_BYTES, MAX_ROWS, parse_references, read_jsonl, score, utterance_id
from .choice_capture import read_capture_input
from .nbest_eval import words
from .nemo_beams import parse_manifest
from .pair_audio import verify_reviewed_wavs


def _reviewed_ids(path: Path) -> set[str]:
    raw = read_capture_input(path, "reviewed IDs")
    if len(raw) > MAX_LINE_BYTES:
        raise ValueError("reviewed IDs exceed 16 KiB")
    try:
        value: object = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        raise ValueError("expected UTF-8 JSON for reviewed IDs") from None
    if not isinstance(value, list) or not 1 <= len(cast(list[object], value)) <= MAX_ROWS:
        raise ValueError(f"expected an array of 1 to {MAX_ROWS} reviewed IDs")
    found: set[str] = set()
    for item in cast(list[object], value):
        utterance_id(item, found)
    return found


def _top_picks(
    path: Path,
    reviewed: set[str],
    verified: dict[str, str] | None,
) -> dict[str, str]:
    rows, _ = read_jsonl(path)
    fields = {"utterance_id", "pred_text", "beams"}
    if verified is not None:
        fields.update(("audio_filepath", "wav_sha256"))
    for _, row in rows:
        exact_object(row, fields, "NeMo manifest row")
        if verified is not None:
            # This is a literal declaration, never a path to open.
            ident = row["utterance_id"]
            if (
                not isinstance(ident, str)
                or ident not in verified
                or row["audio_filepath"] != f"{ident}.wav"
                or row["wav_sha256"] != verified[ident]
            ):
                raise ValueError("export does not match the reviewed WAV files")

    # NeMo validates all beams and checks pred_text against rank 1.
    picks = {clip["utterance_id"]: clip["beams"][0]["text"] for clip in parse_manifest(rows)}
    if picks.keys() != reviewed:
        raise ValueError("manifest must match the reviewed cohort exactly")
    return picks


def _read_pair(
    ids: set[str],
    baseline: Path,
    candidate: Path,
    reviewed_audio: Path | None,
) -> tuple[dict[str, str], dict[str, str]]:
    verified = verify_reviewed_wavs(reviewed_audio, ids) if reviewed_audio is not None else None
    return _top_picks(baseline, ids, verified), _top_picks(candidate, ids, verified)


def _nonspeech(
    ids: set[str],
    before: dict[str, str],
    after: dict[str, str],
) -> tuple[dict[str, object], list[dict[str, str]]]:
    def metrics(picks: dict[str, str]) -> dict[str, int]:
        return {
            "text_clips": sum(bool(picks[key].strip()) for key in ids),
            "inserted_words": sum(len(words(picks[key])) for key in ids),
        }

    pairs = [
        {
            "id": key,
            "baseline": "text" if before[key].strip() else "quiet",
            "candidate": "text" if after[key].strip() else "quiet",
        }
        for key in sorted(ids)
    ]
    return {
        "clips": len(ids),
        "baseline": metrics(before),
        "candidate": metrics(after),
        "quiet_to_text": sum(row["baseline"] == "quiet" and row["candidate"] == "text" for row in pairs),
        "text_to_quiet": sum(row["baseline"] == "text" and row["candidate"] == "quiet" for row in pairs),
    }, pairs


def compare(
    reviewed: Path,
    baseline: Path,
    candidate: Path,
    *,
    reviewed_audio: Path | None = None,
) -> tuple[dict[str, object], list[dict[str, str]]]:
    """Return counts separately from the optional identity-bearing Decision Delta rows."""
    ids = _reviewed_ids(reviewed)
    metrics, pairs = _nonspeech(ids, *_read_pair(ids, baseline, candidate, reviewed_audio))
    report = {"schema": "jev-nonspeech/v1", **metrics}
    if reviewed_audio is not None:
        report["schema"] = "jev-nonspeech-audio/v1"
        report["verified_wav_files"] = len(ids)
    return report, pairs


def compare_mixed(
    reviewed: Path,
    references: Path,
    baseline: Path,
    candidate: Path,
    *,
    reviewed_audio: Path | None = None,
    speech_windows: Path | None = None,
) -> dict[str, object]:
    """Keep non-speech insertions out of the speech reference-word denominator."""
    nonspeech = _reviewed_ids(reviewed)
    refs = parse_references(read_jsonl(references)[0])
    if not nonspeech.isdisjoint(refs):
        raise ValueError("speech and non-speech IDs must be disjoint")
    ids = nonspeech | refs.keys()
    before, after = _read_pair(ids, baseline, candidate, reviewed_audio)
    noise, _ = _nonspeech(nonspeech, before, after)

    def speech(picks: dict[str, str]) -> tuple[dict[str, object], set[str]]:
        blanks = {key for key in refs if not picks[key].strip()}
        top, _, _ = score([(key, [picks[key]]) for key in refs], refs)
        return {"blank_clips": len(blanks), **top}, blanks

    a, old_blanks = speech(before)
    b, new_blanks = speech(after)
    report: dict[str, object] = {
        "schema": "jev-mixed-speech/v1",
        "nonspeech": noise,
        "speech": {
            "clips": len(refs),
            "baseline": a,
            "candidate": b,
            "text_to_blank": len(new_blanks - old_blanks),
            "blank_to_text": len(old_blanks - new_blanks),
        },
    }
    if reviewed_audio is not None:
        report["verified_wav_files"] = len(ids)
    if speech_windows is not None:
        from ._speech_windows import summarize_windows

        report["schema"] = "jev-mixed-speech-windows/v1"
        report["speech_windows"] = summarize_windows(speech_windows, set(refs), old_blanks, new_blanks)
    return report
