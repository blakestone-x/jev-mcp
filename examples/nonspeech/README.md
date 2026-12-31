# Which non-speech clip started producing text?

Both fictional runs emit text on **2 of 4 clips**, totaling **4 words**
each. But `clip-02` goes from blank to “all clear” while `clip-03` goes
from “stand by” to blank. Would you accept the new text just because the
totals stayed flat?

## Compare saved outputs

From the Jev repository root with Python 3.10+ (no install, audio, model
or API key needed):

```sh
python -B -S -m jev_mcp.nonspeech --reviewed-nonspeech examples/nonspeech/reviewed.json --baseline examples/nonspeech/baseline.jsonl --candidate examples/nonspeech/candidate.jsonl
```

The counts-only report shows `quiet_to_text: 1` and `text_to_quiet: 1`.
Only the first beam counts. In [baseline.jsonl](baseline.jsonl), “studio
tone” is a lower-ranked alternative, so `clip-01` stays quiet. Any nonblank
top pick counts as text, even punctuation alone. Words are case-folded
whitespace tokens with punctuation retained.

## Block new text with Decision Delta

Use a trusted sibling checkout of [Decision Delta](https://github.com/blakestone-x/decision-delta/tree/14711942b1990cb6b6d1437770baf2be7a2511e1).
From the same root in a POSIX shell, export to a fresh directory. The
paired JSONL and comparison output contain linkable IDs; keep them private.

```sh
(
  set -e
  out=$(mktemp -d)
  d=examples/nonspeech
  python -B -S -m jev_mcp.nonspeech --reviewed-nonspeech "$d/reviewed.json" \
    --baseline "$d/baseline.jsonl" --candidate "$d/candidate.jsonl" \
    --decision-delta-pair > "$out/pairs.jsonl"
  python -B -S ../decision-delta/decision_delta.py --paired "$out/pairs.jsonl" \
    --cases "$d/reviewed.json" --deny quiet text
)
```

Expect Decision Delta to exit **1**: `clip-02` breaks the rule. The
improvement on `clip-03` does not cancel it. This rule misses a longer
wrong transcript on a clip that already emitted text (`text` → `text`).

Jev itself exits **0** for
a valid comparison, even with regressions, or **2** with no report for
invalid input.

## Use your own files

- Independently review the clips as non-speech. Save their IDs as a UTF-8
  JSON array like [reviewed.json](reviewed.json): 1–128 unique IDs matching
  `[a-z0-9][a-z0-9_-]{0,31}`, at most 16 KiB in total.
- Before extracting rows, independently verify that both runs used the same
  audio segment for each ID and completed successfully. The comparison cannot
  check this. Never just strip failure or status information or substitute
  blank predictions for missing results.
- Supply **strict three-field extracts**, not arbitrary raw NeMo output.
  Each row needs exactly `utterance_id`, `pred_text` and `beams` (1–32
  `[text, score]` pairs). Extra fields such as `audio_filepath`, `duration`
  or `status` are rejected. The prediction must match the first beam exactly.
  Both UTF-8 JSONL files must cover the reviewed IDs exactly once, in any
  order. Limit each file to 256 KiB and each line to 16 KiB.
