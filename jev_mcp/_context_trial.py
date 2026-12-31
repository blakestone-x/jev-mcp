"""Compare completed Choice replies under two planned contexts on one Moonshine export."""

from pathlib import Path
from typing import cast

from ._nbest_io import exact_object
from ._rank_baseline import parse_jsonl, read_jsonl, score, utterance_id
from .choice_compare import read_replay_evidence, score_choice_case
from .choice_completed import read_completed_cases
from .glossary_eval import read_reviewed_references, read_saved
from .nbest import Observation
from .nbest_eval import wer

NEUTRAL_CONTEXT = "No prior context."


def _plan(path: Path) -> dict[str, tuple[str, list[int]]]:
    rows, _ = read_jsonl(path)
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
    return planned


def compare(moonshine: Path, plan: Path, references: Path, neutral: Path, prior: Path) -> dict[str, object]:
    ranked, _ = read_saved("moonshine", moonshine)
    refs, _ = read_reviewed_references(references)
    top1, _, baseline = score(ranked, refs)
    planned = _plan(plan)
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
