"""Compare completed Choice replies under two planned contexts on one saved decoder export."""

import json
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import cast

from ._choice_review import make_packet, reconcile
from ._nbest_io import exact_object
from ._rank_baseline import MAX_BYTES, MAX_LINE_BYTES, parse_jsonl, read_jsonl, score, utterance_id
from .choice_capture import pack_replay, parse_document, read_capture_input
from .choice_compare import read_replay_evidence, score_choice_case
from .choice_completed import SCHEMA as COMPLETED_SCHEMA
from .choice_completed import read_completed_cases
from .choice_prepare import prepare_request
from .choice_review import choice_outcome
from .glossary_eval import Adapter, read_reviewed_references, read_saved
from .nbest import SCHEMA, Decision, Observation
from .nbest_eval import wer

NEUTRAL_CONTEXT = "No prior context."
_MIN_FAILURE = {"ok": False, "error": "x"}  # Byte budgeting only; never recorded.
ClipEdits = dict[str, tuple[int, int]]  # Private clip ID -> (neutral, prior) after fallback.
_Packets = list[dict[str, object]]
_References = dict[str, tuple[str, ...]]
_PlanSnapshot = tuple[list[tuple[int, dict[str, object]]], str]


@dataclass(frozen=True)
class _Plan:
    rows: dict[str, tuple[str, list[int]]]
    digest: str
    rank_only: bool
    adapter: Adapter
    export_digest: str
    ranked: list[tuple[str, list[str]]]
    eligible: list[tuple[str, list[str]]]

    @property
    def singletons(self) -> int:
        return len(self.ranked) - len(self.eligible)

    @property
    def marker(self) -> dict[str, object]:
        fields: dict[str, object] = {"guard_mode": "rank_only"} if self.rank_only else {}
        if self.adapter == "nemo":
            fields.update(adapter="nemo", singletons=self.singletons)
        return fields


def _plan(export: Path, path: Path | _PlanSnapshot, adapter: Adapter) -> _Plan:
    if adapter not in ("moonshine", "nemo"):
        raise ValueError("unsupported context adapter")
    ranked, source = read_saved(adapter, export)
    eligible = [(key, texts) for key, texts in ranked if len(texts) > 1]
    if not eligible or (adapter != "nemo" and len(eligible) != len(ranked)):
        raise ValueError("expected a Choice cohort; only NeMo can include singletons")
    rows, digest = read_jsonl(path) if isinstance(path, Path) else path
    sizes = {key: len(texts) for key, texts in ranked}
    # One explicit mode for the entire cohort. Supplied ties never imply rank-only.
    rank_only = "guard_mode" in rows[0][1]
    fields = {"utterance_id", "prior_context", "guard_mode" if rank_only else "acoustic_scores"}
    seen: set[str] = set()
    planned: dict[str, tuple[str, list[int]]] = {}
    for _, raw in rows:
        row = exact_object(raw, fields, "context plan")
        key = utterance_id(row["utterance_id"], seen)
        prior = row["prior_context"]
        if not isinstance(prior, str) or prior.strip() == NEUTRAL_CONTEXT:
            raise ValueError("expected a prior distinct from the neutral context")
        if rank_only:
            if row["guard_mode"] != "rank_only":
                raise ValueError("unsupported context guard mode")
            # A tie keeps h1 first and makes every gap zero, without weakening Choice checks.
            planned[key] = prior, [0] * sizes.get(key, 0)
        else:
            scores = row["acoustic_scores"]
            # Python would otherwise treat true and 1.0 as equal to an observed integer 1.
            if not isinstance(scores, list) or any(type(n) is not int for n in cast(list[object], scores)):
                raise ValueError("expected an array of integer acoustic scores")
            planned[key] = prior, cast(list[int], scores)
    if planned.keys() != sizes.keys():
        raise ValueError("plan must cover the exact saved cohort")
    # Singletons never pass through Observation.parse. Validate their plan
    # without inventing a second candidate or manufacturing a Choice reply.
    for key, texts in ranked:
        if len(texts) == 1:
            context, scores = planned[key]
            if not texts[0].strip() or not context.strip() or len(context) > 500 or not context.isprintable():
                raise ValueError("invalid singleton text or context")
            if len(scores) != 1 or not 0 <= scores[0] <= 10_000:
                raise ValueError("invalid singleton score")
    return _Plan(planned, digest, rank_only, adapter, source["export_sha256"], ranked, eligible)


def _canonical(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def encode_packets(packets: _Packets) -> bytes:
    """The request digest covers these exact canonical JSONL bytes, including final LF."""
    return b"".join(_canonical(row) + b"\n" for row in packets)


def _prepare(planned: _Plan) -> tuple[dict[str, object], _Packets]:
    # Conservative manifest budget, not an absolute minimum: two-character
    # stems leave room for 384 distinct filenames across 128 three-file cases.
    roles = {"observation": "aa.json", "prepared_request": "ab.json", "choice_response": "ac.json"}
    cases = [{"utterance_id": key, **roles} for key, _ in planned.eligible]
    if len(_canonical({"schema": COMPLETED_SCHEMA, "cases": cases})) > MAX_LINE_BYTES:
        raise ValueError("budgeted completed-case manifest exceeds 16 KiB")
    packets: _Packets = []
    minimum_bytes = {"neutral": 0, "prior": 0}
    for key, texts in planned.eligible:  # read_saved sorts by utterance ID.
        prior, scores = planned.rows[key]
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
            minimum_bytes[arm] += len(pack_replay(key, raw, _canonical(_MIN_FAILURE), allow_raw_text=True))
            if minimum_bytes[arm] > MAX_BYTES:
                raise ValueError("minimum completed replay exceeds 256 KiB for one arm")
            packets.append({"utterance_id": key, "arm": arm, "observation": observation, "prepared_request": request})
    return {
        "schema": "jev-context-plan/v1",
        **planned.marker,
        "cases": len(planned.ranked),
        "export_sha256": planned.export_digest,
        "plan_sha256": planned.digest,
        "requests_sha256": sha256(encode_packets(packets)).hexdigest(),
    }, packets


def prepare(moonshine: Path, plan: Path, *, adapter: Adapter = "moonshine") -> tuple[dict[str, object], _Packets]:
    """Freeze both planned arms without consulting references or replies."""
    return _prepare(_plan(moonshine, plan, adapter))


def _verified_packets(receipt: Path, planned: _Plan) -> _Packets:
    saved = parse_document(read_capture_input(receipt, "receipt"), "receipt")
    expected, packets = _prepare(planned)
    if _canonical(saved) != _canonical(expected):
        raise ValueError("context plan receipt mismatch")
    return packets


@dataclass
class ReplyBudget:
    """Spare bytes after reserving one minimum response for every missing packet."""

    combined: int
    per_arm: dict[str, int]

    def charge(self, arm: str, compact_response: bytes) -> None:
        # The same compact UTF-8 object replaces the placeholder in both envelopes.
        extra = len(compact_response) - len(_canonical(_MIN_FAILURE))
        if extra > min(self.combined, self.per_arm[arm]):
            raise ValueError("reply exceeds remaining capture budget")
        self.combined -= extra
        self.per_arm[arm] -= extra


def _check_room(raw: bytes, arms: dict[str, bytearray], missing: _Packets) -> ReplyBudget:
    """Reject impossible appends. Real replies may need more space than these lower bounds."""
    sizes = {arm: len(data) for arm, data in arms.items()}
    # Separate adjacent rows, including a previously unterminated last row.
    # The final appended reply does not itself need a trailing LF.
    total = len(raw) + max(0, len(missing) - 1)
    if missing and raw and not raw.endswith(b"\n"):
        total += 1
    for packet in missing:
        key, arm = cast(str, packet["utterance_id"]), cast(str, packet["arm"])
        envelope = {"utterance_id": key, "arm": arm, "packet_sha256": "0" * 64, "choice_response": _MIN_FAILURE}
        total += len(_canonical(envelope))
        sizes[arm] += len(pack_replay(key, _canonical(packet["observation"]), _canonical(_MIN_FAILURE),
                                      allow_raw_text=True))
    if total > 2 * MAX_BYTES or max(sizes.values()) > MAX_BYTES:
        raise ValueError("not enough room to complete the reply file or replay arm")
    return ReplyBudget(2 * MAX_BYTES - total, {arm: MAX_BYTES - size for arm, size in sizes.items()})


def _join_replies(packets: _Packets, replies: Path) -> tuple[dict[str, bytearray], _Packets, int, ReplyBudget]:
    """Validate every recorded reply and retain unmatched packets in preparation order."""
    pending = {(packet["utterance_id"], packet["arm"]): packet for packet in packets}
    raw = read_capture_input(replies, "replies", limit=2 * MAX_BYTES)
    if len(raw) > 2 * MAX_BYTES:
        raise ValueError("replies exceed 512 KiB")
    lines = raw.removesuffix(b"\n").split(b"\n", len(pending)) if raw else []
    if len(lines) > len(pending):
        raise ValueError("too many replies")

    arms = {"neutral": bytearray(), "prior": bytearray()}
    failures = 0
    for line in lines:
        row = exact_object(parse_document(line, "reply"), {"utterance_id", "arm", "packet_sha256", "choice_response"},
                           "context reply")
        key, arm = row["utterance_id"], row["arm"]
        if not isinstance(key, str) or not isinstance(arm, str):
            raise ValueError("invalid reply identifiers")
        packet = pending.pop((key, arm), None)
        if packet is None or row["packet_sha256"] != sha256(encode_packets([packet])).hexdigest():
            raise ValueError("unknown, repeated or mismatched context packet")
        response = json.dumps(row["choice_response"], ensure_ascii=False, separators=(",", ":"),
                              allow_nan=False).encode("utf-8")
        packed = pack_replay(key, _canonical(packet["observation"]), response, allow_raw_text=True,
                             prepared_request_json=_canonical(packet["prepared_request"]))
        if len(arms[arm]) + len(packed) > MAX_BYTES:
            raise ValueError("completed replay exceeds 256 KiB for one arm")
        arms[arm].extend(packed)
        # pack_replay requires a completed failure, never a bare {"ok": false}.
        if cast(dict[str, object], row["choice_response"])["ok"] is False:
            failures += 1
    missing = list(pending.values())
    return arms, missing, failures, _check_room(raw, arms, missing)


def capture_inputs(
    moonshine: Path, plan: Path, recorded: Path, receipt: Path, *, adapter: Adapter = "moonshine",
) -> tuple[_Packets, ReplyBudget]:
    """Use resume's snapshot checks, reserving the final LF emitted by capture too."""
    packets = _verified_packets(receipt, _plan(moonshine, plan, adapter))
    _, missing, _, budget = _join_replies(packets, recorded)
    if missing:
        if not budget.combined:
            raise ValueError("no room for the final reply separator")
        budget.combined -= 1
    return missing, budget


def resume(
    moonshine: Path, plan: Path, replies: Path, *, receipt: Path, adapter: Adapter = "moonshine",
) -> tuple[dict[str, object], bytes]:
    """Recover only unrecorded packets, without consulting references or scoring."""
    planned = _plan(moonshine, plan, adapter)
    packets = _verified_packets(receipt, planned)
    _, missing, failures, _ = _join_replies(packets, replies)
    return {
        "schema": "jev-context-resume/v1",
        **planned.marker,
        "cases": len(planned.ranked),
        "complete_pairs": len(planned.eligible) - len({row["utterance_id"] for row in missing}),
        "recorded": len(packets) - len(missing),
        "recorded_failures": failures,
        "missing": len(missing),
        "missing_neutral": sum(row["arm"] == "neutral" for row in missing),
        "missing_prior": sum(row["arm"] == "prior" for row in missing),
    }, encode_packets(missing)


def compare_replies(
    moonshine: Path, plan: Path, references: Path, replies: Path, *, receipt: Path,
    reviews: tuple[Path, Path] | None = None, adapter: Adapter = "moonshine",
) -> dict[str, object]:
    """Join completed replies to the frozen packet lines without writing replay archives."""
    planned = _plan(moonshine, plan, adapter)
    return _score_replies(planned, references, replies, receipt, reviews)


def score_bound_replies(
    export: Path, plan: _PlanSnapshot, refs: _References, replies: Path, *,
    receipt: Path, adapter: Adapter, export_digest: str, clip_edits: ClipEdits | None = None,
) -> dict[str, object]:
    """Score against shared snapshots only if the parsed ranking matches its WAV binding."""
    planned = _plan(export, plan, adapter)
    if not planned.rank_only or planned.export_digest != export_digest:
        raise ValueError("expected rank-only context and the bound export")
    return _score_replies(planned, refs, replies, receipt, None, clip_edits=clip_edits)


def _score_replies(
    planned: _Plan, references: Path | _References, replies: Path, receipt: Path, reviews: tuple[Path, Path] | None,
    *, clip_edits: ClipEdits | None = None,
) -> dict[str, object]:
    packets = _verified_packets(receipt, planned)
    arms, missing, _, _ = _join_replies(packets, replies)
    if missing:
        raise ValueError("expected one reply per case and arm")
    return _score(planned, references, bytes(arms["neutral"]), bytes(arms["prior"]), reviews, clip_edits=clip_edits)


def compare(
    moonshine: Path, plan: Path, references: Path, neutral: Path, prior: Path, *, receipt: Path | None = None,
    reviews: tuple[Path, Path] | None = None, adapter: Adapter = "moonshine",
) -> dict[str, object]:
    planned = _plan(moonshine, plan, adapter)
    if (planned.rank_only or adapter == "nemo") and receipt is None:
        raise ValueError("rank-only or NeMo manifests require a plan receipt")
    if receipt is not None:
        _verified_packets(receipt, planned)
    return _score(planned, references, neutral, prior, reviews)


def _score(
    planned: _Plan, references: Path | _References, neutral: Path | bytes, prior: Path | bytes,
    reviews: tuple[Path, Path] | None, *, clip_edits: ClipEdits | None = None,
) -> dict[str, object]:
    if reviews is not None and planned.singletons:
        raise ValueError("review requires multiple candidates on every clip")
    ranked = planned.ranked
    refs = read_reviewed_references(references)[0] if isinstance(references, Path) else references
    top1, _, baseline = score(ranked, refs)

    def arm(
        source: Path | bytes, *, use_prior: bool,
    ) -> tuple[dict[str, object], list[int], dict[str, Decision]]:
        packet = source if isinstance(source, bytes) else read_completed_cases(source)
        replay = read_replay_evidence(packet, planned.eligible)
        # The replay reader checks IDs, ranks and candidate text. Check the two
        # remaining observation fields against the plan on the same in-memory bytes.
        for _, row in parse_jsonl(packet)[0]:
            context, scores = planned.rows[cast(str, row["utterance_id"])]
            observation = Observation.parse(row["observation"])
            if observation.context != (context if use_prior else NEUTRAL_CONTEXT):
                raise ValueError("observation context differs from the planned arm")
            if [candidate.acoustic_score for candidate in observation.candidates] != scores:
                raise ValueError("observation scores differ from the plan")

        helped = hurt = tied = 0
        edits: list[int] = []
        for (key, candidates), first in zip(ranked, baseline, strict=True):
            before = first["acoustic_top1_edits"]
            if len(candidates) == 1:
                edits.append(before)
                continue
            choice = score_choice_case(replay.decisions[key], candidates, refs[key])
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
        }, edits, replay.decisions

    control, a, neutral_choices = arm(neutral, use_prior=False)
    treatment, b, prior_choices = arm(prior, use_prior=True)
    pairs = list(zip(a, b, strict=True))
    if clip_edits is not None:
        # Both arms walked this same validated ranking, including singletons.
        clip_edits.update((key, pair) for (key, _), pair in zip(ranked, pairs, strict=True))
    trial: dict[str, object] = {
        "schema": "jev-context-trial/v1",
        **planned.marker,
        "cases": len(planned.ranked),
        "top1": top1,
        "neutral": control,
        "prior": treatment,
        "paired": {
            "prior_better": sum(y < x for x, y in pairs),
            "neutral_better": sum(x < y for x, y in pairs),
            "tied": sum(x == y for x, y in pairs),
        },
    }

    if reviews is None:
        return trial

    # Review actual decisions, never the top-1 substitutes used for WER.
    agreed = reconcile(make_packet(ranked, refs), *reviews)
    transitions: Counter[tuple[str, str]] = Counter()
    for key, candidates in ranked:
        before = choice_outcome(agreed[key], candidates, neutral_choices[key])
        after = choice_outcome(agreed[key], candidates, prior_choices[key])
        transitions[before, after] += 1
    return {
        "schema": "jev-context-review/v1",
        **planned.marker,
        "trial": trial,
        "transitions": [
            {"neutral": before, "prior": after, "cases": count}
            for (before, after), count in sorted(transitions.items())
        ],
    }
