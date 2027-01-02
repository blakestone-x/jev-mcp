"""Replay field unanimity at every distinct transcript depth on a fixed cohort."""

from typing import cast

from ._field_consensus import evaluate_consensus, requests_for
from ._field_recording import project_recordings
from ._field_support import build_request, evaluate
from ._nbest_io import exact_object
from ._rank_baseline import utterance_id

_CHANGES = ("disputed", "wrong_avoided", "unsupported_avoided", "correct_withheld")


def field_depth(
    cases: dict[str, object],
    ranked: dict[str, list[str]],
    recordings: dict[str, list[tuple[dict[str, object], dict[str, object]]]],
) -> dict[str, object]:
    if not cases or not cases.keys() == ranked.keys() == recordings.keys():
        raise ValueError("expected the same nonempty cohort for cases, ranks and recordings")

    texts: dict[str, list[str]] = {}
    for key, candidates in ranked.items():
        utterance_id(key, set())
        if not candidates or type(candidates) is not list or any(type(t) is not str for t in candidates):
            raise ValueError("expected ranked candidate texts")
        texts[key] = list(dict.fromkeys(candidates))
        if len(texts[key]) > 32:
            raise ValueError("expected at most 32 distinct candidate texts")

    rows: list[dict[str, int]] = [
        {"k": k, "at_k": 0, "utterances_disputed": 0, "perfect_lost": 0,
         **dict.fromkeys(_CHANGES, 0), "wrong_remaining": 0, "unsupported_remaining": 0}
        for k in range(1, max(map(len, texts.values())) + 1)
    ]
    fields = 0
    for key, options in texts.items():
        case = exact_object(cases[key], {"schema", "fields", "transcript"}, "case")
        top = {**case, "transcript": options[0]}
        if len(options) == 1:
            build_request(case)  # Validate the review before replacing its transcript.
            expected: dict[str, object] = {"h1": build_request(top)}
        else:
            expected = requests_for(case, options)
        captures = project_recordings(expected, recordings[key])
        baseline = cast(dict[str, int], evaluate(top, captures["h1"])["totals"])
        fields += baseline["explicit"] + baseline["inferred"] + baseline["unmentioned"]
        perfect = not (baseline["wrong"] or baseline["missed"] or baseline["unsupported_fills"])

        changes: dict[str, int] = dict.fromkeys(_CHANGES, 0)
        prefix = {"h1": captures["h1"]}
        for row in rows:
            k = row["k"]
            # Keep the last result for shorter lists, including singletons.
            if k <= len(options):
                row["at_k"] += 1
                if k > 1:
                    slot = f"h{k}"
                    prefix[slot] = captures[slot]
                    report = evaluate_consensus(case, options[:k], prefix)
                    changes = cast(dict[str, int], report["totals"])
            for name in _CHANGES:
                row[name] += changes[name]
            row["utterances_disputed"] += int(changes["disputed"] > 0)
            row["perfect_lost"] += int(perfect and changes["correct_withheld"] > 0)
            row["wrong_remaining"] += baseline["wrong"] - changes["wrong_avoided"]
            row["unsupported_remaining"] += baseline["unsupported_fills"] - changes["unsupported_avoided"]

    return {
        "schema": "jev-field-depth/v1", "utterances": len(cases), "fields": fields,
        "singletons": sum(len(options) == 1 for options in texts.values()), "rows": rows,
    }
