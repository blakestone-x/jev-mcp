# Which non-speech clip started producing text?

Both fictional runs emit text on **2 of 4 clips**, totaling **4 words**
each. But `clip-02` goes from blank to “all clear” while `clip-03` goes
from “stand by” to blank. Would you accept the new text just because the
totals stayed flat?

Matching clip IDs can also hide a changed recording.
[Try the offline WAV check](#check-the-recordings).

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

## What did the quieter run lose?

The candidate stops inventing “all clear” on a non-speech clip. Would you
notice if it also stopped transcribing every spoken word? Try this separate
fictional example from the repository root:

```sh
python -B -S -m jev_mcp.mixed_speech --reviewed-nonspeech examples/nonspeech/mixed/reviewed.json --references examples/nonspeech/mixed/references.jsonl --baseline examples/nonspeech/mixed/baseline.jsonl --candidate examples/nonspeech/mixed/candidate.jsonl
```

| First choice | Baseline | Candidate |
| --- | ---: | ---: |
| Non-speech clips with text | 1 of 2 | 0 of 2 |
| Speech clips left blank | 0 of 2 | 2 of 2 |
| Speech word errors | 0 of 5 | 5 of 5 |

Look at [the candidate beams](mixed/candidate.jsonl). “Doors closing” and
“mind the gap” both survive in second place, behind blank first choices.
The report keeps the two groups separate: no combined score, automatic
verdict or estimate of real-world accuracy.

For your own comparison, supply a nonempty [non-speech ID list](mixed/reviewed.json)
and separate [speech references](mixed/references.jsonl) with at least one
clip and no shared IDs. Both exports must cover every ID exactly once,
with **128 IDs maximum across both groups combined**.

The mixed report is counts-only; it does not support `--decision-delta-pair`.
Optional [`--reviewed-audio DIR`](#check-the-recordings) checks the WAVs and
five-field exports across both groups and adds `verified_wav_files` to the report.

## Two blank transcripts

Did the quieter run leave out part of the speech? Add the fictional
[window traces](mixed/windows.jsonl) to the same comparison:

```sh
python -B -S -m jev_mcp.mixed_speech --reviewed-nonspeech examples/nonspeech/mixed/reviewed.json --references examples/nonspeech/mixed/references.jsonl --baseline examples/nonspeech/mixed/baseline.jsonl --candidate examples/nonspeech/mixed/candidate.jsonl --speech-windows examples/nonspeech/mixed/windows.jsonl
```

The baseline windows cover all **1,400 ms** of reviewed speech. Both
candidate transcripts are blank, but the windows tell different stories:

| Clip | Reviewed speech | Candidate coverage |
| --- | ---: | --- |
| `clip-03` · doors closing | 600 ms | Partial: the first window starts at 200 ms, missing speech from 100 to 200 ms |
| `clip-04` · mind the gap | 800 ms | Full: both speech spans are covered |

The `jev-mixed-speech-windows/v1` report adds `speech_windows`. For each
run, `missed_ms` counts uncovered reviewed speech. Full, partial and missed
clips retain all, some or none of that speech. The `blank_*` counts restrict
each group to blank first picks. Here the candidate reports
`blank_partial_clips: 1` and `blank_full_clips: 1`.

Across clips, `newly_missed_ms` (100) counts reviewed speech covered only
by the baseline; `restored_ms` (0) counts speech covered only by the
candidate. These compare actual intervals, not just duration totals.

Supply one JSONL row per **speech ID only**, with exactly `utterance_id`,
`duration_ms` (integer 1–86,400,000), `speech_ms` (nonempty reviewed
spans), `baseline_ms` and `candidate_ms` (either may be empty). Each list
uses sorted, nonoverlapping integer millisecond intervals `[start, end)`
with `0 ≤ start < end ≤ duration_ms`. Touching intervals are allowed.

Freeze the same clip clock and run order before comparing. Independently
check each window trace against its export. Even with `--reviewed-audio`,
this comparison does not verify the declared duration against the WAV,
prove what audio reached the decoder or explain why a transcript is blank.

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
- By default, supply **strict three-field extracts**, not raw NeMo output.
  Each row needs exactly `utterance_id`, `pred_text` and `beams` (1–32
  `[text, score]` pairs). Extra fields such as `audio_filepath`, `duration`
  or `status` are rejected. The prediction must match the first beam exactly.
  Both UTF-8 JSONL files must cover the reviewed IDs exactly once, in any
  order. Limit each file to 256 KiB and each line to 16 KiB.

## Check the recordings

From the repository root, try the check with temporary synthetic WAVs:

```sh
python -B -S examples/nonspeech/audio_demo.py
```

All four files verify. Then the demo changes one byte of `clip-02.wav`
without changing its ID or file size. The comparison exits **2** with no
paired output. The demo itself exits **0** when both checks work. It uses
fictional predictions and never runs a decoder.

For your own runs, freeze the recordings **before decoding**:

1. Cut each reviewed segment into its own `<id>.wav` (16 MiB per file,
   128 MiB total). Keep the independent
   `--reviewed-nonspeech` ID list. In the WAV directory, freeze an
   `audio.jsonl` with one row per reviewed ID and exactly two fields:
   `utterance_id` and `wav_sha256` (64 lowercase hex digits for the whole file).
2. **`audio.jsonl` is the review record, not the decoder input.** Before
   decoding, a separate input manifest beside the pre-cut WAVs can carry
   `utterance_id`, `audio_filepath` and `wav_sha256`.
3. Check both completed exports. Jev requires a bounded five-field extract,
   not the default output of the [pinned NeMo writer](https://github.com/NVIDIA-NeMo/Speech/blob/1d4ee423806d461f9146ae982f9da8eb32495ae7/nemo/collections/asr/parts/utils/transcribe_utils.py#L474-L499):
   `utterance_id`, `pred_text`,
   `beams`, `audio_filepath` (literally `<id>.wav`) and `wav_sha256`.
   No directory prefixes, segment, offset or status fields. Never attach
   today's hashes to old predictions.
4. Supply the frozen directory and both five-field exports. Replace the
   paths below with yours; the three-field examples above won't work here.

```sh
python -B -S -m jev_mcp.nonspeech --reviewed-nonspeech reviewed.json --reviewed-audio wavs --baseline baseline.jsonl --candidate candidate.jsonl
```

The `jev-nonspeech-audio/v1` report adds `verified_wav_files`, the number
of files checked. `--decision-delta-pair` still emits the same ID and label
rows. The check verifies the RIFF/WAVE header, declared size and file bytes,
not decoded samples. It cannot establish reviewer approval, segment choice,
which audio a decoder consumed or whether it finished.
