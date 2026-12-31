"""Compare completed Choice replies under two planned contexts on one Moonshine export."""

import json
from hashlib import sha256
from pathlib import Path
from typing import cast

from ._nbest_io import exact_object
from ._rank_baseline import MAX_BYTES, MAX_LINE_BYTES, parse_jsonl, read_jsonl, score, utterance_id
from .choice_capture import pack_replay, parse_document, read_capture_input
from .choice_compare import read_replay_evidence, score_choice_case
from .choice_completed import SCHEMA as COMPLETED_SCHEMA
from .choice_completed import read_completed_cases
from .choice_prepare import prepare_request
from .glossary_eval import read_reviewed_references, read_saved
from .nbest import SCHEMA, Observation
from .nbest_eval import wer

NEUTRAL_CONTEXT = "No prior context."
_Plan = dict[str, tuple[str, list[int]]]
_Packets = list[dict[str, object]]


def _plan(path: Path) -> tuple[_Plan, str]:
    rows, digest = read_jsonl(path)
    seen: set[str] = set()
    planned: dict[str, tuple[str, list[int]]] = {}
    for _, raw in rows:
        row = exact_object(raw, {"utterance_id", "prior_context", "acoustic_scores"}, "context plan")
        key = utterance_id(row["utterance_id"], seen)
        prior, scores = row["prior_context"], row["acoustic_scores"]
        if not isinstance(prior, str) or prior.strip() == NEUTRAL_CONTEXT:
            raise ValueError("expected a prior distinct from the neutral context")
        # Python would otherwise treat true and 1.0 as equal to an observed integer 1.
        if not isinstance(scores, list) or any(type(n) is not int for n in cast(list[object], scores)):
            raise ValueError("expected an array of integer acoustic scores")
        planned[key] = prior, cast(list[int], scores)
    return planned, digest


def _canonical(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def encode_packets(packets: _Packets) -> bytes:
    """The request digest covers these exact canonical JSONL bytes, including final LF."""
    return b"".join(_canonical(row) + b"\n" for row in packets)


def _prepare(
    ranked: list[tuple[str, list[str]]], export_digest: str, planned: _Plan, plan_digest: str,
) -> tuple[dict[str, object], _Packets]:
    if planned.keys() != {key for key, _ in ranked}:
        raise ValueError("plan must cover the exact Moonshine cohort")
    # Conservative manifest budget, not an absolute minimum: two-character
    # stems leave room for 384 distinct filenames across 128 three-file cases.
    roles = {"observation": "aa.json", "prepared_request": "ab.json", "choice_response": "ac.json"}
    cases = [{"utterance_id": key, **roles} for key, _ in ranked]
    if len(_canonical({"schema": COMPLETED_SCHEMA, "cases": cases})) > MAX_LINE_BYTES:
        raise ValueError("budgeted completed-case manifest exceeds 16 KiB")
    packets: _Packets = []
    minimum_bytes = {"neutral": 0, "prior": 0}
    for key, texts in ranked:  # read_saved sorts by utterance ID.
        prior, scores = planned[key]
        candidates = [
            {"id": f"h{i}", "text": text, "acoustic_score": acoustic}
            for i, (text, acoustic) in enumerate(zip(texts, scores, strict=True), 1)
        ]
        for arm, context in (("neutral", NEUTRAL_CONTEXT), ("prior", prior)):
            observation = {"schema": SCHEMA, "context": context, "candidates": candidates}
            raw = _canonical(observation)
            request = prepare_request(raw, allow_raw_text=True)
            if len(_canonical(request)) > MAX_LINE_BYTES:
                raise ValueError("prepared request exceeds 16 KiB")
            # Size only: the shortest completed failure sets a lower bound per arm.
            # No response is exported, and actual replies can still exceed the limit.
            minimum_bytes[arm] += len(pack_replay(key, raw, b'{"ok":false,"error":"x"}', allow_raw_text=True))
            if minimum_bytes[arm] > MAX_BYTES:
                raise ValueError("minimum completed replay exceeds 256 KiB for one arm")
            packets.append({"utterance_id": key, "arm": arm, "observation": observation, "prepared_request": request})
    return {
        "schema": "jev-context-plan/v1",
        "cases": len(ranked),
        "export_sha256": export_digest,
        "plan_sha256": plan_digest,
        "requests_sha256": sha256(encode_packets(packets)).hexdigest(),
    }, packets


def prepare(moonshine: Path, plan: Path) -> tuple[dict[str, object], _Packets]:
    """Freeze both planned arms without consulting references or replies."""
    ranked, source = read_saved("moonshine", moonshine)
    return _prepare(ranked, source["export_sha256"], *_plan(plan))


def compare(
    moonshine: Path, plan: Path, references: Path, neutral: Path, prior: Path, *, receipt: Path | None = None,
) -> dict[str, object]:
    ranked, source = read_saved("moonshine", moonshine)
    planned, plan_digest = _plan(plan)
    if receipt is not None:
        saved = parse_document(read_capture_input(receipt, "receipt"), "receipt")
        expected, _ = _prepare(ranked, source["export_sha256"], planned, plan_digest)
        if _canonical(saved) != _canonical(expected):
            raise ValueError("context plan receipt mismatch")
    refs, _ = read_reviewed_references(references)
    top1, _, baseline = score(ranked, refs)
    if planned.keys() != refs.keys():
        raise ValueError("plan must cover the exact Moonshine cohort")

    def arm(manifest: Path, *, use_prior: bool) -> tuple[dict[str, object], list[int]]:
        packet = read_completed_cases(manifest)
        replay = read_replay_evidence(packet, ranked)
        # The replay reader checks IDs, ranks and candidate text. Check the two
        # remaining observation fields against the plan on the same in-memory bytes.
        for _, row in parse_jsonl(packet)[0]:
            context, scores = planned[cast(str, row["utterance_id"])]
            observation = Observation.parse(row["observation"])
            if observation.context != (context if use_prior else NEUTRAL_CONTEXT):
                raise ValueError("observation context differs from the planned arm")
            if [candidate.acoustic_score for candidate in observation.candidates] != scores:
                raise ValueError("observation scores differ from the plan")

        helped = hurt = tied = 0
        edits: list[int] = []
        for (key, candidates), first in zip(ranked, baseline, strict=True):
            choice = score_choice_case(replay.decisions[key], candidates, refs[key])
            before = first["acoustic_top1_edits"]
            after = choice["choice_edits"]
            edits.append(before if after is None else after)
            if after is not None and choice["selected_rank"] != 1:
                helped += int(after < before)
                hurt += int(after > before)
                tied += int(after == before)
        return {
            "coverage": replay.reply_coverage,
            "overrides_helped": helped,
            "overrides_hurt": hurt,
            "overrides_tied": tied,
            "with_top1_fallback": wer(sum(edits), top1["reference_words"]),
        }, edits

    control, a = arm(neutral, use_prior=False)
    treatment, b = arm(prior, use_prior=True)
    pairs = list(zip(a, b, strict=True))
    return {
        "schema": "jev-context-trial/v1",
        "cases": len(ranked),
        "top1": top1,
        "neutral": control,
        "prior": treatment,
        "paired": {
            "prior_better": sum(y < x for x, y in pairs),
            "neutral_better": sum(x < y for x, y in pairs),
            "tied": sum(x == y for x, y in pairs),
        },
    }
