"""Build reference-blind Choice observations from two saved decoder ranks."""

from __future__ import annotations

import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from ._nbest_io import exact_object
from ._rank_baseline import read_jsonl, utterance_id
from .glossary_eval import read_saved
from .nbest import SCHEMA, Observation


@dataclass(frozen=True)
class JointClip:
    key: str
    observation: Observation
    shared_id: str | None


def plan(moonshine: Path, nemo: Path, context: Path) -> tuple[JointClip, ...]:
    primary = dict(read_saved("moonshine", moonshine)[0])
    secondary = dict(read_saved("nemo", nemo)[0])
    contexts: dict[str, object] = {}
    seen: set[str] = set()
    for _, raw in read_jsonl(context)[0]:
        row = exact_object(raw, {"utterance_id", "prior_context"}, "joint context")
        key = utterance_id(row["utterance_id"], seen)
        contexts[key] = row["prior_context"]
    if not primary.keys() == secondary.keys() == contexts.keys():
        raise ValueError("decoder exports and contexts must cover the same utterances")

    clips: list[JointClip] = []
    for key in sorted(primary):
        first, second = primary[key], secondary[key]
        texts = dict.fromkeys(first + second)  # Exact text, first occurrence wins.
        shared = set(first).intersection(second)
        observation = Observation.parse({
            "schema": SCHEMA,
            "context": contexts[key],
            "candidates": [
                {"id": f"h{i}", "text": text, "acoustic_score": 0}
                for i, text in enumerate(texts, 1)
            ],
        })
        shared_id = None
        if len(shared) == 1:
            shared_id = next(row.id for row in observation.candidates if row.text in shared)
        clips.append(JointClip(key, observation, shared_id))
    return tuple(clips)


def request_id(clip: JointClip) -> str:
    """Bind the request to the clip and exact agreement, not just the visible union."""
    payload = [clip.key, clip.shared_id, clip.observation.choice_request()]
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return sha256(encoded.encode("ascii")).hexdigest()
