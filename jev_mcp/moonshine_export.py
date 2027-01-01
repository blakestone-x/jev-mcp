"""Convert one declared Moonshine beam-search result to a Jev export row."""

from collections.abc import Callable
from typing import cast

from .moonshine_beams import EXPORT, Completion, parse_export

_START = 1
_EOS_PAD = 2


def _array(value: object, size: int) -> list[object]:
    if not isinstance(value, list) or len(cast(list[object], value)) != size:
        raise ValueError("expected one entry per beam")
    return cast(list[object], value)


def _ids(value: object) -> list[int]:
    if not isinstance(value, list) or any(type(i) is not int for i in cast(list[object], value)):
        raise ValueError("expected integer token or beam IDs")
    return cast(list[int], value)


def _slot(sequence: object, lineage: list[int], beams: int, cap: int) -> tuple[list[int], Completion]:
    tokens = _ids(sequence)
    if len(tokens) != len(lineage) + 1 or tokens[0] != _START or any(i < 0 for i in tokens):
        raise ValueError("expected one start token followed by aligned generated tokens")

    # Padding and EOS have the same token ID. Only lineage identifies active steps.
    steps = lineage.index(-1) if -1 in lineage else len(lineage)
    # Only beam zero is live at the first step of standard single-clip search.
    if lineage[0] != 0 or any(not 0 <= i < beams for i in lineage[:steps]) or any(i != -1 for i in lineage[steps:]):
        raise ValueError("invalid or empty beam lineage")
    active = tokens[1:steps + 1]
    # Reject a generated start token rather than silently stripping or decoding it.
    if any(i != _EOS_PAD for i in tokens[steps + 1:]) or _START in active or _EOS_PAD in active[:-1]:
        raise ValueError("unexpected special token or padding")
    if active[-1] == _EOS_PAD:
        # EOS on the last allowed step does not establish a natural stop.
        return active[:-1], "unknown" if steps == cap else "eos"
    return active, "length_limit" if steps == cap else "unknown"


def export_utterance(
    *, utterance_id: str, model_id: str, transformers_version: str, length_penalty: int | float,
    num_beams: int, max_new_tokens: int, sequences: object, sequences_scores: object, beam_indices: object,
    decode: Callable[[list[int]], str],
) -> dict[str, object]:
    """Pass .tolist() arrays from one deterministic Transformers 4.57.6 clip.

    Return all beams in producer order. Requires one decoder start token, no
    custom stops or forced EOS, and num_return_sequences equal to num_beams.
    These generation settings are caller declarations, not inferred from text.
    """
    if type(num_beams) is not int or not 2 <= num_beams <= 8:
        raise ValueError("expected two to eight beams")
    if type(max_new_tokens) is not int or max_new_tokens < 1:
        raise ValueError("expected a positive generation cap")
    rows = _array(sequences, num_beams)
    scores = _array(sequences_scores, num_beams).copy()
    lineages = [_ids(row) for row in _array(beam_indices, num_beams)]
    width = len(lineages[0])
    if not 1 <= width <= max_new_tokens or any(len(row) != width for row in lineages):
        raise ValueError("expected rectangular beam indices within the generation cap")

    # Transformers crops single-clip output to its longest active lineage.
    if all(row[-1] == -1 for row in lineages):
        raise ValueError("unexpected trailing padding column")

    texts: list[list[int]] = []
    endings: list[Completion] = []
    for sequence, lineage in zip(rows, lineages, strict=True):
        ids, end = _slot(sequence, lineage, num_beams, max_new_tokens)
        texts.append(ids)
        endings.append(end)

    row: dict[str, object] = {
        "schema": EXPORT, "utterance_id": utterance_id, "model_id": model_id,
        "transformers_version": transformers_version, "length_penalty": length_penalty,
        "num_return_sequences": num_beams, "sequences_scores": scores, "completion": endings,
        "decoded_sequences": [""] * num_beams,
    }
    # Check provenance, sentinel scores and ordering before invoking the decoder.
    parse_export([(1, row)], "")
    try:
        row["decoded_sequences"] = [decode(ids) for ids in texts]
    except Exception:
        raise ValueError("Moonshine token decoding failed") from None
    parse_export([(1, row)], "")
    return row
