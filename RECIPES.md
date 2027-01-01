# Jev recipes

These patterns keep the decision in a small, typed answer set and leave any consequential action to the caller.

[New to the speech tools? Start with the offline walkthrough.](docs/offline-speech-demo.md)

## Review an acoustic N-best list

A speech decoder can produce several existing hypotheses for one utterance.
This adapter asks Jev which one fits the recent context, then locally checks
whether the evidence is strong enough to recommend an ID. It cannot generate
a transcript, revise the decoder's candidates, or authorize a downstream action.

Open [the standalone receipt inspector](examples/nbest/inspector.html) from
a local checkout or download that HTML file and open it in a browser.
Choose any of its three synthetic examples, or paste/open a local JSON
receipt exported by the CLI. The inspector rejects contradictory receipt
fields (for example, a selected candidate with an acoustic-guard reason).
It does not authenticate the receipt, check scores against source data, or
repeat the decision. Nothing is uploaded or saved by the page.

From a source checkout, the fictional CLI replays need only Python 3.10+:
no installed SDK, key, audio, or network. They use recorded synthetic
Choice envelopes, not live Jev answers.

```sh
python -m jev_mcp.nbest examples/nbest/close.json
python -m jev_mcp.nbest examples/nbest/guarded.json
python -m jev_mcp.nbest examples/nbest/unclear.json
```

The first recommends `h2` (“Ursa Major”) over acoustic leader `h1` (“Ursula
Major”) when their synthetic decoder scores are close. The second returns
`acoustic_guard` with the same contextual preference but a bigger decoder
gap. The third returns `context_abstains`. Exit codes: **0** recommends an ID,
**1** abstains, **2** rejects invalid replay/observation input. The JSON
receipt contains only IDs, outcome/reason, and the decoder score gap;
candidate text and context are not echoed, logged or saved by the adapter.
Redirect the output to a new JSON file (for example,
`python -m jev_mcp.nbest examples/nbest/close.json > receipt.json`) to open
it in the inspector.

A caller supplies an observation with schema `jev-nbest/v1`, one nonblank
recent-context string and 2–8 distinct candidate IDs (`h1` through `h99`).
Each candidate has its existing decoder `text` and integer `acoustic_score`
on a caller-defined normalized 0–10,000 ranking scale (higher is better;
use the same scale within the list). Scores need not sum to anything. The
800-point override limit is a demo heuristic, **not** a conversion from
decoder log scores, a calibrated probability, or a portable threshold.

For an integration, parse the caller's input with
`parsed = Observation.parse(raw_observation)`. Pass
`parsed.choice_request()` to the existing `jev_ask` via your MCP client,
then call `parsed.decide(result.structured_content)` on the structured
response. The adapter offers a
closed Choice with explicit abstention and leaves the decoder scores local.
The replay command does not make that call. An actual Jev call sends
candidate text and relevant context to the configured provider; use only
when authorized and appropriate for that data. The adapter itself has no
network, persistent state, or audio processing path.

Before recommending a candidate, the example policy requires complete
finite contextual probabilities summing to within 0.02 of 1, confidence
at least 0.80, candidate support at least 0.55, and a lead of at least 0.15
over any other answer, including abstain. When the candidate trails the
acoustic leader by more than 800, the policy abstains rather than silently
falling back. The original decoder leader is available for review in the
receipt; exact acoustic ties use lexical ID order. These are uncalibrated
demo thresholds. The wrapper is not a security boundary for untrusted
speech, and the examples do not measure accuracy or latency.

An explicit `abstain` choice can omit confidence and probabilities.
If present, those values must be in 0–1 and any probability keys must be
offered choices. A supplied partial map need not sum to one to abstain.
Invalid attached evidence produces `invalid_choice` rather than
`context_abstains`; neither recommends a candidate. Strict capture and
archived comparison reject that malformed successful envelope.

N-best contextual reranking is established work
([IJCAI 2024](https://www.ijcai.org/proceedings/2024/716)); using Jev for an
acoustic N-best list has also been proposed
([public Jev write-up](https://marsggbo.github.io/blog/2026/20260919-jev/)).
This example is a concrete adapter with replay and an acoustic guard, not
a new recognition method or a claim of improved word error rates.

## Measure a replay corpus without mistaking abstention for accuracy

```sh
python -m jev_mcp.nbest_eval examples/nbest-eval.json
```

This fictional corpus deliberately contains one improved recommendation,
one worsened recommendation and three abstentions. Acoustic top-1 is 5
edits over 20 reference words; an oracle that always picks the lowest-error
candidate in the supplied N-best list is 3 over 20. The adapter selected 2
of 5 utterances. On those two utterances it and acoustic top-1 both make 1
edit over 8 words. An **explicit simulation** using acoustic top-1 for
abstentions makes 5 edits over 20 words; the adapter does not actually do
that fallback.

To score reviewed local data, use schema `jev-nbest-eval/v1` and a
`cases` array. Each case has a unique opaque lowercase `id`, nonblank
`reference` transcription, normal `observation`, and a captured
`choice_response` for **that observation**. No call is made for missing
or invalid Choice evidence; the existing adapter abstains. The reference
is for scoring only and is never passed into the Choice request or used to
select a prediction. The report contains counts, reason codes and case IDs,
not references or hypotheses. Keep the input file local and private.

Word error rate (WER) here is the sum of word substitutions, deletions and
insertions divided by **total reference words**, not an average of
per-utterance percentages. It can exceed 100% with extra words. The scorer
case-folds and splits on whitespace; punctuation remains significant.
Selected-only WER and its paired acoustic baseline share precisely the
same cases and reference-word denominator. With no selections, both WERs
are `null`, not zero. Improved/worsened/unchanged count only selected
utterances; every other case is counted as an abstention. The oracle measures
best possible WER for this closed list and reference, not real-world
recognition accuracy. Exit **0** reports a valid corpus even if the results
are bad; **2** reports malformed input with no partial metrics. The fictional
corpus tests reporting, not a live model or a change in word error rate.

## Inspect stored NeMo beams without converting raw scores

```sh
python -m jev_mcp.nemo_beams examples/nemo/beams.jsonl
python -m jev_mcp.nemo_beams examples/nemo/beams.jsonl --references examples/nemo/references.jsonl
```

The first command exports a rank-preserving candidate packet. The second
uses a separate reference sidecar and returns only rank-baseline counts:
the synthetic example has 2 edits over 5 reference words for acoustic
top-1 and 1 over 5 for the closed-set oracle. Both commands use only Python
3.10+, no NeMo installation, audio access, model, key, or network.

This reader targets the unprefixed, non-append manifest shape of the
[pinned NeMo v2.7.3 writer](https://github.com/NVIDIA-NeMo/Speech/blob/1d4ee423806d461f9146ae982f9da8eb32495ae7/nemo/collections/asr/parts/utils/transcribe_utils.py#L410-L499).
Add a stable, opaque lowercase `utterance_id` (up to 32 ASCII letters,
digits, hyphens or underscores, starting with a letter or digit) to your
input dataset manifest before decoding. The writer copies that field.
Use no blank lines in the input manifest. If decoding a manifest with gold
stripped elsewhere, configure the decoder not to calculate WER
(`calculate_wer=false` in the [pinned driver](https://github.com/NVIDIA-NeMo/Speech/blob/1d4ee423806d461f9146ae982f9da8eb32495ae7/examples/asr/transcribe_speech.py#L193-L205)). This project only consumes
results already available; it does not run the driver or verify decoder
configuration/version.

The adapter checks `pred_text` exactly matches the first beam, treats the
array order as the decoder's ranking, and preserves ties and duplicate
texts. Raw scores can increase down the ranked list when the decoder ranked
by a normalized score but wrote the unnormalized values. It never re-sorts,
rescales or turns them into a guarded Jev `acoustic_score`. The output records
the file's SHA-256, source line, 1-based rank and raw score (not a confidence,
margin, or calibrated probability). It can contain hypotheses; keep it local
if your inputs are sensitive. It ignores copied manifest fields, including
audio filenames and embedded gold, and does not produce a Choice request.

To score, provide **exactly one** JSONL sidecar row
`{"utterance_id":"bird-01","reference":"An umber bird."}` per beam record,
in any order. Missing, extra and duplicate IDs fail rather than silently
changing the denominator. Use opaque IDs without sensitive details. Scoring
shares the corpus WER normalization above and does not return candidate or
reference text. A guarded Jev replay still requires separately reviewed
scores on an explicit policy scale and a captured Choice response.

This example accepts UTF-8 JSONL, 1–128 utterances per file and 1–32 ranked
beams per record, up to 256 KiB per file / 16 KiB per line. Blank hypothesis
text is retained as an empty prediction. One explicit beam still counts
toward both baselines; a row with only `pred_text` and no `beams` does not
qualify. Missing beam arrays, append outputs, malformed/non-finite scores
and oversized records are rejected for the whole
file, not truncated, filtered or counted as abstentions. Exit **0** writes a
complete packet or baseline and **2** reports invalid input without a result.

### Read the baseline report offline

Open [the evidence viewer](examples/nemo/evidence.html) from a local checkout,
or download that one HTML file and open it in a browser. It starts with the
synthetic report above. To inspect a fresh local export, save the second
command's stdout to a new JSON file and pick it under **Open a baseline
report**. The viewer has no network or storage path.

The side-by-side cards show the recorded WER and exact denominator. In
**Triage by utterance**, open a row to see its counts, or filter to **Better
beam available** or **Errors remain**. Those groups can overlap. The viewer
checks that rows, counts and rates agree, but does not recalculate word
comparisons, check source hashes, estimate live accuracy or authenticate a report.

## Export one Moonshine clip

Can a shorter beam finish before its neighbor? Try the synthetic example
from the repository root. It needs no audio, decoder or network.

```sh
python -B -S examples/paired/moonshine_export_demo.py
```

Three clips reach scoring and [context preparation](examples/paired/context-trial.md).
Change one beam to stop at the token cap and both checks reject the export.
Without calibrated guard scores, [try a rank-only trial](examples/paired/context-trial.md#try-moonshine-without-calibrated-guard-scores).

For an existing local **Transformers 4.57.6** setup, use one clip's
processor inputs as `inputs` and the loaded checkpoint's exact `model_id`.
Use ordinary beam search with 2–8 beams, return every beam, and supply
no decoder prefix, forced tokens or custom stopping rules. The helper
cannot verify which settings you used. This narrow profile rejects a
second start token (ID 1) or a nonzero initial beam parent.

```python
import json
import transformers
from jev_mcp.moonshine_export import export_utterance

beams, cap, penalty = 2, 64, 1.0
result = model.generate(
    **inputs, do_sample=False, num_beams=beams, num_return_sequences=beams,
    max_new_tokens=cap, length_penalty=penalty, decoder_start_token_id=1,
    eos_token_id=2, pad_token_id=2, forced_eos_token_id=None,
    return_dict_in_generate=True, output_scores=True,
)
row = export_utterance(
    utterance_id="clip-01", model_id=model_id,
    transformers_version=transformers.__version__, length_penalty=penalty,
    num_beams=beams, max_new_tokens=cap, sequences=result.sequences.tolist(),
    sequences_scores=result.sequences_scores.tolist(),
    beam_indices=result.beam_indices.tolist(), decode=processor.tokenizer.decode,
)
with open("clip-01.jsonl", "x", encoding="utf-8") as out:
    print(json.dumps(row, ensure_ascii=False, allow_nan=False), file=out)
```

Keep the new file private. EOS and padding share ID 2, so pass the original
beam indices. The helper calls `decode` with a list of text token IDs only,
excluding start, terminal EOS and padding. An active EOS before the cap
means `eos`; EOS exactly at the cap is `unknown`. Without EOS, reaching the
cap means `length_limit`; stopping early means `unknown`.

## Inspect already exported Moonshine sequences

```sh
python -S -m jev_mcp.moonshine_beams examples/moonshine/complete.jsonl
python -S -m jev_mcp.moonshine_beams examples/moonshine/complete.jsonl --references examples/moonshine/references.jsonl
python -S -m jev_mcp.moonshine_beams examples/moonshine/unfinished.jsonl
```

These files are fictional examples of a **Jev-specific JSONL export**, not
a native Moonshine format or captures from a model run. No audio, model,
Transformers/PyTorch install, provider key, or network is needed. The
adapter targets
[Moonshine through Transformers v4.57.6](https://github.com/huggingface/transformers/blob/v4.57.6/src/transformers/models/moonshine/modeling_moonshine.py#L889-L923)
and its
[beam generation output](https://github.com/huggingface/transformers/blob/v4.57.6/src/transformers/generation/utils.py#L3117-L3145).
It does not accept a Moonshine Voice, NeMo or plain top-1 export.

Each UTF-8 JSONL line has exactly the fields in the synthetic fixture.
Use `schema: jev-moonshine-export/v1`, an opaque `utterance_id`, declared
`transformers_version: 4.57.6`, the exact supported `model_id`
([base](https://huggingface.co/moonshine-ai/moonshine-base) or
[tiny](https://huggingface.co/moonshine-ai/moonshine-tiny), under the current
`moonshine-ai/` or historical `UsefulSensors/` namespace), and
`length_penalty`. Preserve one exact model spelling across the file; the
adapter does not normalize names or resolve an alias. Give 1–32 `num_return_sequences` per utterance. An
exporter would group each utterance's `generate` output before decoding
the token sequences, aligning `decoded_sequences`, `sequences_scores`
and the exporter-supplied `completion` array. Generation must have
returned beam scores (with `return_dict_in_generate` and `output_scores`);
the adapter neither runs nor verifies generation.

`sequences_scores` are generation's already length-adjusted scores, not
token scores, probabilities or Jev's normalized acoustic scale. Keep them
in the returned order. Increasing scores and sentinel-range scores
(≤ -1e9) are rejected rather than rescued; equal scores, duplicates and
valid empty strings retain their original ranks. Input order is not
a promise of identical tie order across devices.

`completion` is exporter metadata, not a Transformers result field.
Declare `eos` only when the exporter can establish an actual non-padding
EOS ending, not forced EOS at a length cap. Use `length_limit` for capped
slots without EOS and `unknown` when termination cannot be established. Decoded text,
padded EOS tokens and finite scores alone do not establish completion.
Unfilled slots make the export invalid. Model, version and completion are
declarations, not verified origin; files may contain hypotheses and
should remain local if sensitive.

With no reference argument, the CLI emits `jev-moonshine-beams/v1` with
ranks, scores, completion and export hash. With a separate reference JSONL,
it emits only `jev-moonshine-baseline/v1` counts, opaque IDs and hashes.
IDs must match exactly in any order. The complete synthetic example
reports top-1 **2 edits / 3 words** vs best in list **0 / 3**. The third
command preserves unfinished/unknown ranks for inspection; adding
`--references` to it exits **2** without a report. This app's v1
complete-beam baseline requires every slot to declare EOS rather than
silently shrinking the corpus; this is not a requirement of other WER tools.

These are CLI formats, not inputs to the NeMo evidence viewer or Jev receipt
inspector. They do not run Jev, convert a gap, align two decoders' cases, or
prove a gain in recognition accuracy. Comparing decoders requires the same
reviewed utterance IDs, references and evaluation population. Both formats
allow up to 128 rows, 256 KiB per file and 16 KiB per line. Exit **0** means
a complete packet/report; exit **2** means no output.

## Compare NeMo and Moonshine on one exact cohort

```sh
python -S -m jev_mcp.decoder_compare --nemo examples/paired/nemo.jsonl --moonshine examples/paired/moonshine.jsonl --references examples/paired/references.jsonl
```

The [paired evidence viewer](examples/paired/evidence.html) opens the
counts-only JSON produced by this command and includes the fictional
example. It does not accept beam exports or reference files.

Use the raw NeMo and Moonshine JSONL files accepted by their individual
readers, not an earlier packet or report. Supply one frozen, reviewed
reference file: exactly one reference row per opaque `utterance_id`. All
three sets of IDs must match exactly; file row order can differ. An extra
or missing ID, duplicate, blank reference, or invalid decoder row rejects
the entire comparison. Moonshine requires all slots to declare EOS under
the project’s complete-beam rule. The NeMo manifest contract has no
completion attestation, so its termination is not audited.

The demo's first-pick results tie at **2 edits / 6 words** per decoder.
The paired rows show what that aggregate hides: Moonshine has fewer edits
on the bell, NeMo has fewer on the box, and the wind case ties. The
best-saved-candidate results are **0 / 6** for NeMo and **1 / 6** for Moonshine.
A tie in edit count does not mean two outputs contained the same words.

In the viewer, choose **Compare by → Best in saved list**, then **Show →
Paired result changes between views**. On **bell-01**, Moonshine has fewer
first-pick edits, but both lists contain a candidate with zero edits.
**Different saved candidate counts** isolates **box-02**, where one list
contains one candidate and the other contains two. These filters narrow
the cases on screen; the paired totals always use the full shared cohort.
No case was excluded from either decoder's report.

When you rerun only one decoder or change its export settings, save
a fresh comparison against the **same reference file** and the **same
other decoder export**. Open the new comparison with **Open local
report**, then use **Open earlier report** under **Review a single-decoder
rerun**. The viewer refuses to compare different references, IDs, word
counts, or reports where both export hashes changed. It also checks that
the fixed arm's recorded counts and source fields agree. Review the
changed rows even if first-pick totals tie, and check the saved-depth
warning before comparing best-list results. Opening another current
report clears the earlier one. This view compares two supplied reports;
it does not rerun scoring, verify model or audio identity, or attribute
a change to a decoder setting.

The report gives both corpus WERs (total edits / total reference words),
paired counts of which arm had fewer edits or tied, and per-case edit
counts and saved candidate counts. The oracle uses each decoder's own
saved list, so unequal candidate counts are not a controlled beam-depth
comparison. Candidate order is preserved and scores are not compared,
converted to confidence or sent to Jev.

For a protocol that requires exactly **K saved candidates per case in
both arms**, add `--expected-saved-candidates K` (1–32). For example, add
`--expected-saved-candidates 2` to the command above: it exits **2** without
a report because one case in the NeMo export has only one saved candidate.
This option refuses any short or long list before scoring; it never
truncates candidates or drops cases. Without it, unequal list sizes are
allowed and reported. Success emits the usual viewer-ready JSON. Equal
saved counts do not establish equal search effort, the requested count,
or why a candidate was missing. Keep actual producer settings separately.

`jev-decoder-compare/v1` contains no candidate/reference text, paths, or
candidate scores. The paired viewer accepts it; the other viewers do not.
SHA-256 identifies bytes read, not verified audio, model, or run provenance.
Matching IDs and references do not prove both exports used the same audio;
the caller must establish that. Opaque IDs and hashes are not anonymization.
The synthetic numbers do not show real decoder performance. The command
only uses local Python: exit **0** emits a complete report; **2** emits no
report. It does not load any audio, run a provider, or drop an utterance.

### How many saved ranks help?

Before a [context trial](examples/paired/context-trial.md), check how many
word edits a perfect chooser could avoid by looking past rank one.

```sh
python -B -S -m jev_mcp.decoder_depth --nemo examples/paired/nemo.jsonl --moonshine examples/paired/moonshine.jsonl --references examples/paired/references.jsonl
```

On these **three fictional clips / six reference words**, the second rank
could save two edits for NeMo but only one for Moonshine:

| Saved ranks considered | NeMo oracle edits | Moonshine oracle edits | Clips with rank k in both |
| --- | ---: | ---: | ---: |
| First only (k=1) | 2 | 2 | 3 |
| First two (k=2) | 0 | 1 | 2 |

For each clip the oracle uses the reference to pick the lowest edit count
among the first `k` saved candidates, in producer order. Shorter lists use
everything available. NeMo's single box candidate still counts at k=2;
nothing is padded or dropped. Neither Moonshine box candidate says “blue,”
so that error remains even with perfect selection.

The `jev-decoder-depth/v1` JSON covers every rank through the longest list.
`at_k` counts clips reaching that rank per decoder; `both_at_k` counts the
overlap. Neither changes the scoring denominator. `oracle_edits` sums the
per-clip minima and `gained_edits` is the reduction from the previous row
(zero at rank one).

Append `--html --output depth.html` to save a standalone page, or
`--output depth.json` to save JSON. Use a new file. This measures the
opportunity in saved lists, not real chooser accuracy or what changing
beam width and rerunning a decoder would produce.

### See which declared slice moves under an aggregate tie

Use the same paired fixture, with a separately declared partition:

```sh
python -B -S -m jev_mcp.decoder_compare --nemo examples/paired/nemo.jsonl --moonshine examples/paired/moonshine.jsonl --references examples/paired/references.jsonl --slice-manifest examples/paired/slices.jsonl --output slices-report.json
```

Open [the same paired evidence viewer](examples/paired/evidence.html) locally
and choose **Open local report** to read `slices-report.json`, or select
**Try fictional slices** to open the bundled CLI output. It shows the shared
denominator, reported WER and paired counts for each nonempty slice; it does
not score transcripts or verify slice labels or membership. The slice file
has no individual cases; use the normal comparison for case or rerun review.

The first picks tie overall at **2 edits / 6 reference words**. In the
fictional `objects` slice, NeMo has **0/3** versus Moonshine **1/3**. In
`signals`, Moonshine has **1/3** versus NeMo **2/3**. Those are descriptive
counts for this tiny fictional fixture, not an accuracy claim. Oracle
counts describe the saved lists; unequal list depth affects headroom.

The manifest has one UTF-8 JSONL row per already declared case:
`{"utterance_id":"bell-01","slice":"signals"}`. Each case must appear
exactly once; duplicate, foreign, and missing cases fail, not silently
drop out. Tags are lowercase ASCII slugs of 1–32 characters, with a letter
or digit first and letters, digits, hyphens or underscores thereafter.
At most 16 nonempty slices are emitted, in lexical order. A slice with no
assigned cases is absent. Use neutral tags, not names or notes.

The opt-in `jev-decoder-slices/v1` report carries the same overall totals
and gives both arms' edit counts and reference-word denominators, plus
paired win/tie counts, for each slice. The counts sum across the
partition; WER is a ratio, not an average of slice rates. It contains no
per-case IDs or source text. Slice tags, small-cell counts and byte
fingerprints can still identify or correlate data. The tool does not
verify when labels were assigned or prove model, audio, or run identity.
The default paired v1 output and its viewer are unchanged; slices are
a distinct CLI report, and all requested preflight and depth checks still apply.

### Reproduce the fictional single-decoder rerun

Open the [paired evidence viewer](examples/paired/evidence.html) and choose
**Try fictional rerun**. Moonshine's first-pick total stays at **2 edits
/ 6 words**, but **bell-01** goes from **0 to 1** first-pick edits and
**wind-03** goes from **1 to 0**. Open those rows to see the changes.
**wind-03** also goes from **2 to 3 saved candidates**. The best-list
results are not a same-depth comparison.

To generate the same reports from the source checkout, use two new output
filenames. Both commands keep the same NeMo export and reference bytes:

```sh
python -S -m jev_mcp.decoder_compare --nemo examples/paired/nemo.jsonl --moonshine examples/paired/moonshine.jsonl --references examples/paired/references.jsonl --output paired-earlier.json
python -S -m jev_mcp.decoder_compare --nemo examples/paired/nemo.jsonl --moonshine examples/paired/moonshine-rerun.jsonl --references examples/paired/references.jsonl --output paired-current.json
```

Choose **Open local report** for `paired-current.json`, then **Open earlier
report** for `paired-earlier.json`. The original **Load fictional example**
button still opens just the earlier report. The examples use fictional
saved candidates, not actual decoder executions or measured accuracy.

## Verify paired WAV input bytes locally

Matching IDs and references in the [paired decoder comparison](#compare-nemo-and-moonshine-on-one-exact-cohort)
does not prove the two audio sets match. Use this optional companion to
check the actual files you intend to provide to each decoder:

```sh
python -S examples/pair-audio/make_demo.py pair-audio-demo
python -S -m jev_mcp.pair_audio --nemo-dir pair-audio-demo/nemo --moonshine-dir pair-audio-demo/moonshine
```

The demo creates 2 fictional WAV files in each arm (488 bytes per arm).
Use a new output directory; the fixture generator refuses to overwrite
one. The audio-only verifier reads only those WAVs and manifests, never transcripts
or other files. It does not create, alter or transmit your inputs.
The receipt is a separate `jev-pair-audio/v1` JSON result on stdout, not
input to either decoder command or evidence viewer.

Supply two distinct local directories you are authorized to read. Each
has `audio.jsonl`, with exactly one line per case:

```json
{"utterance_id":"example-01","wav_sha256":"<64 lowercase hexadecimal digits>"}
```

Set the expected digest from the reviewed file bytes before verification.
An ID is lowercase ASCII (up to 32 letters, digits, hyphens or underscores,
starting with a letter or digit; Windows device basenames are excluded).
The only WAV leaf the verifier reads for an ID is `<utterance_id>.wav` in
that arm directory. The manifest cannot specify paths. Unlisted files are
not inspected. Both manifests must have exactly the same IDs and declared
digests. The verifier then hashes **both** files and checks each agrees
with the declaration. Row order can differ; changing a manifest's bytes
still changes its reported manifest SHA-256.

The receipt records the count, verified total bytes per arm, both raw
manifest SHA-256 values, and one cohort SHA-256. The cohort hash starts
with ASCII `jev-pair-audio/v1` plus LF; then for each sorted ID it hashes
the ID's ASCII bytes, a NUL, the digest's 32 raw bytes, and the length as
an unsigned 8-byte big-endian integer. No filenames, IDs or audio are in
the receipt. That is not anonymization: compare and share hashes only
when appropriate.

Limits: at most 128 cases, 256 KiB per manifest, 16 KiB per manifest line,
16 MiB per WAV and 128 MiB across WAVs per arm. The verifier checks only
the 12-byte `RIFF`/`WAVE` envelope and RIFF length; it does not decode PCM, verify
audio contents or accept RF64/RIFX. It rejects leaf symlinks and special
files and performs identity and size checks around reads. Use trusted,
non-mutating directories; this is not an atomic snapshot or a defense
against an adversary changing the filesystem concurrently. On Windows
the portable fallback uses path and file identity checks rather than
directory-relative file descriptors.

The receipt says the files read matched the declared byte digests and
lengths. It does not prove independent copies, who supplied the files,
decoder consumption, model identity, or a connection to a paired export.
Nothing calls a model or provider. Exit **0** emits a receipt; **2** fails
without one.

### Preflight reviewed references before decoding

The paired comparison requires exactly one reviewed reference per WAV ID.
Check that before spending time on either decoder, using the existing
demo fixture (it includes fictional exports, which this mode does not read):

```sh
python -S examples/pair-audio/make_demo.py pair-inputs-demo --with-comparison
python -S -m jev_mcp.pair_audio --nemo-dir pair-inputs-demo/nemo --moonshine-dir pair-inputs-demo/moonshine --references pair-inputs-demo/references.jsonl
```

The separate `jev-pair-inputs/v1` receipt nests the WAV receipt, with the
exact reviewed reference file's SHA-256 and its word denominator. The
demo has two cases and four reference words. Even a same-size file with
different case IDs fails, as do invalid or duplicate reference rows. This
mode does not run the decoders, read their exports, show reference text,
change any source, or prove that the references are accurate. Use a
separate reviewed reference file, not text generated by a decoder.
Do not combine `--references` with either export option.

To carry that check into scoring, save the preflight receipt with
`--output` and pass it alongside the same reference file:

```sh
python -S -m jev_mcp.pair_audio --nemo-dir pair-inputs-demo/nemo --moonshine-dir pair-inputs-demo/moonshine --references pair-inputs-demo/references.jsonl --output pair-preflight.json
python -S -m jev_mcp.decoder_compare --nemo pair-inputs-demo/nemo-beams.jsonl --moonshine pair-inputs-demo/moonshine-beams.jsonl --references pair-inputs-demo/references.jsonl --preflight pair-preflight.json
```

The optional gate checks the exact reviewed reference bytes, case count and
reference word denominator before scoring. Both export ID sets must still
match the reference IDs exactly. Reorder or edit the reference file and the
gate refuses to score until you rerun preflight. A successful gated run emits
the same comparison report as a normal run with those inputs.

With `--preflight` alone, the scorer checks the receipt's shape and feasible
audio counts, but does not open WAVs or check the reported audio hashes.
The gate cannot establish who
created the receipt, whether any decoder consumed those WAVs, or which model
ran. Use an original local receipt you trust, not a report from an unknown
source.

### Recheck the frozen WAV cohort before scoring

When both original WAV directories are available, add both directory flags
to the scoring command along with the original preflight receipt:

```sh
python -S -m jev_mcp.decoder_compare --nemo pair-inputs-demo/nemo-beams.jsonl --moonshine pair-inputs-demo/moonshine-beams.jsonl --references pair-inputs-demo/references.jsonl --preflight pair-preflight.json --nemo-dir pair-inputs-demo/nemo --moonshine-dir pair-inputs-demo/moonshine
```

This uses the same audio and export checks as the binding command below,
including NeMo per-row WAV declarations when present. It refuses to score
if the read-back WAV cohort, case count, or byte count differs from the
original receipt, or if either bound export differs from the bytes used
for scoring. Changing only manifest layout or row order is fine if the
verified WAV cohort is identical. Keep the original receipt; generating a
fresh one after replacing inputs would not check the original cohort.

It returns the ordinary comparison JSON for **Open local report**. Add
`--output PATH` to save it directly, or omit the flag for stdout. The
report contains no extra receipt fields. Keep the original preflight and use the separate binding command
if you also want a binding receipt for the viewer. This is not an atomic
filesystem snapshot, does not authenticate any artifact, and does not
prove that a decoder consumed the verified WAVs. Use trusted, stable local
directories.

### Freeze declared slices along with the input cohort

If the same subgroup report will guide a decision, save the partition and
its preflight receipt before producing exports. The existing fictional
paired-audio generator writes saved fictional exports for the rehearsal; no decoder runs:

```sh
python -B -S examples/pair-audio/make_demo.py slice-anchor-demo --with-comparison
python -B -S -m jev_mcp.pair_audio --nemo-dir slice-anchor-demo/nemo --moonshine-dir slice-anchor-demo/moonshine --references slice-anchor-demo/references.jsonl --slice-manifest examples/pair-audio/slices.jsonl --output slice-anchor-demo/preflight.json
python -B -S -m jev_mcp.decoder_compare --nemo slice-anchor-demo/nemo-beams.jsonl --moonshine slice-anchor-demo/moonshine-beams.jsonl --references slice-anchor-demo/references.jsonl --slice-manifest examples/pair-audio/slices.jsonl --preflight slice-anchor-demo/preflight.json --nemo-dir slice-anchor-demo/nemo --moonshine-dir slice-anchor-demo/moonshine --output slice-anchor-demo/slices-report.json
```

The v2 input receipt checks the exact case partition and records the manifest's
original byte fingerprint alongside the existing reference and audio fields.
The scorer requires that same manifest on readback. Relabeling case assignments,
or even reordering otherwise equivalent lines, refuses the run before it scores.
The ordinary v1 preflight remains supported, but does not lock the slice
partition even if a later scoring command uses `--slice-manifest`. Successful
scoring still emits the normal viewer-compatible slice report.

Use the original receipt you trust; another newly generated receipt does not
prove the slices were set before anyone saw results, that the assignments are
appropriate, or which audio a decoder consumed. Labels and digests may be
identifying even in a counts-only report.

### Check dev and held-out test inputs before running decoders

Individual preflights can both pass even when a test clip is an exact copy
of a dev clip under a different ID. Before running either decoder, check
both explicitly prepared split roots together:

```sh
python -B -S -m jev_mcp.split_preflight --dev-dir prepared-dev --test-dir prepared-test
```

Each root has the existing paired `nemo/` and `moonshine/` directories
(each with `audio.jsonl` and its declared WAVs), a separate reviewed
`references.jsonl`, and a local `groups.jsonl`. The group sidecar is exact
UTF-8 JSONL: one `{"utterance_id":"clip-01","group":"session-01"}` per
verified case with no extra IDs. Groups use the same lowercase opaque
identifier syntax as cases. Use the same naming convention in both splits,
for example one stable group per recording session if session separation
is the objective. The command cannot replace trustworthy group labeling.

The tool checks both existing preflights and refuses any shared case ID,
distinct exact WAV byte fingerprint, or declared group across the splits.
Same-byte repeats within one split are permitted as before. A bad join,
unchecked input or overlap exits **2** with no JSON. The overlap error
lists only aggregate counts. Exit **0** reports separate group counts and
fingerprints and nests the usual input preflight for each split; use
`test.preflight` as the held-out cohort's existing `--preflight` shape if
needed. No files are created unless you explicitly pass `--output` for a
new local report path. Individual clip hashes, case IDs, group labels, and
transcripts aren't printed. Use trusted, non-changing local directories.

This is an exact byte and declared-group check at read time. Encoded or
edited copies can pass; the tool cannot discover an undeclared shared
speaker, verify permissions, or prove decoder usage or test accuracy.
Small counts and fingerprints can still correlate datasets.

### Rehearse the two-split workflow offline

Open [the offline paired evidence viewer](examples/paired/evidence.html)
and select **Try held-out rehearsal** to load the report without Python.
On GitHub, choose **Download raw file** before opening the saved HTML.
To regenerate it from the Jev checkout, run the whole fictional path:

```sh
python -B -S examples/pair-audio/replay_split.py --output held-out-report.json
```

The script builds separate dev and test inputs in a temporary directory,
runs the real split preflight, then passes its exact nested test receipt
to the real paired scorer. The scorer rechecks both test WAV directories,
compares the two saved candidates per case, and produces the normal paired
report. Only the two held-out cases are scored. The WAV bytes are not speech
and the candidates are scripted; no decoder, model, API key, or recording
is needed. All synthetic inputs are removed when the command exits normally.

Both decoders' first picks total **1 edit / 4 reference words**: NeMo has
fewer edits on the bell; Moonshine has fewer on the drum. Both saved lists
contain the exact reference (oracle **0 / 4**). Use **Open local report**
to load the regenerated `held-out-report.json` into the same viewer. Omitting
`--output` emits that same report on stdout; the output option writes UTF-8
to a new file without relying on shell redirection.

Run the same command with `--reuse-dev-clip` and a new output name to see
the split check refuse a renamed byte-identical dev clip in test. The
scorer isn't run and no report is created. The split checks still cannot
prove that real datasets are authorized, detect transformed duplicates,
or measure decoder performance.

### Bind exact beam exports to that WAV cohort

```sh
python -S examples/pair-audio/make_demo.py pair-audio-bind-demo --with-exports
python -S -m jev_mcp.pair_audio --nemo-dir pair-audio-bind-demo/nemo --moonshine-dir pair-audio-bind-demo/moonshine --nemo-export pair-audio-bind-demo/nemo-beams.jsonl --moonshine-export pair-audio-bind-demo/moonshine-beams.jsonl
```

Pass both export paths or neither. With both, the command verifies the WAV
inputs and applies the existing NeMo and Moonshine readers to the **same
raw bytes it hashes**. Each raw export must have exactly the verified WAV
IDs under its own role. Moonshine must meet the same declared-EOS rule as
the paired comparison. NeMo may carry `wav_sha256` from its input manifest:
if any row does, every row must declare the digest and match the verified WAV
for that ID. The receipt reports `matched` or `not-present`. Moonshine v1
does not carry a WAV hash declaration, so its per-row WAV claim remains
unverified. This step takes only local regular export files (not symlink
leaves), up to 256 KiB each, and retains the existing reader limits.

The separate `jev-pair-audio-bind/v1` receipt includes the audio-only
receipt, both role-specific raw export digests and one binding digest. It
is SHA-256 of ASCII `jev-pair-audio-bind/v1` plus LF, the raw 32-byte cohort
digest, then for each role in order (`nemo`, `moonshine`), the ASCII role
name, NUL and its raw 32-byte export digest. Changing an export's final newline
changes its export and binding digests even if the predictions do not change.
The binding remains stable if only the order or formatting of the audio
manifests changed and all per-ID WAV bytes still match.

To relate a fresh local paired comparison to this receipt, compare its
`source.nemo.beams_sha256` and `source.moonshine.export_sha256` to the
respective binding export digests. References are not read or bound here.
Matching IDs and recorded bytes **do not establish which audio a decoder
actually consumed**, where an export came from, that a model ran, or that
the receipt is authentic. A different export can use the same IDs and
produce a different valid binding. No paths, hypotheses, audio, provider
calls, signatures or partial receipts. Omitting both flags still gives the
unchanged audio-only receipt.

## Run one matched paired-evidence demo

These commands build one local, fictional cohort, bind the WAV and export
bytes, and score the same two exports against a **separate** reference
file. Start in the source checkout and choose a new directory. Both commands
write UTF-8 JSON directly with `--output`, so the report is ready for the
viewer even when your shell defaults to a different encoding.

```sh
python -S examples/pair-audio/make_demo.py chain-demo --with-comparison
python -S -m jev_mcp.pair_audio --nemo-dir chain-demo/nemo --moonshine-dir chain-demo/moonshine --nemo-export chain-demo/nemo-beams.jsonl --moonshine-export chain-demo/moonshine-beams.jsonl --output chain-demo/binding.json
python -S -m jev_mcp.decoder_compare --nemo chain-demo/nemo-beams.jsonl --moonshine chain-demo/moonshine-beams.jsonl --references chain-demo/references.jsonl --output chain-demo/comparison.json
```

`--output` works for audio-only verification, preflight, binding, and
comparison. It writes only after validation and exits silently on success;
it refuses existing destinations and requires an existing parent directory.
Use trusted local directories (on Windows, a local drive path). If the write
fails after a file has been created, discard that incomplete file. Omit
`--output` to keep the original stdout behavior.

Use **Open local report** in the [paired evidence viewer](examples/paired/evidence.html)
with `chain-demo/comparison.json`. The comparison reports **1 edit / 4
words** in each arm: NeMo has fewer edits on the first case and Moonshine
on the second. The binding independently reports **2 verified cases / 488
audio bytes per arm**. After loading the comparison, choose **Open binding
receipt** and load `chain-demo/binding.json`. The viewer checks both export
digests, the case count, and the binding checksum.

You can also check each arm's **raw export SHA-256** in both newly
generated reports:

| Binding receipt field | Paired report field |
| --- | --- |
| `exports.nemo.sha256` | `source.nemo.beams_sha256` |
| `exports.moonshine.sha256` | `source.moonshine.export_sha256` |

The viewer's built-in comparison-only example is a separate cohort. Use
the two files from the same run here; if an export changes, regenerate both
reports. Even a newline changes its hash. Matching digests show that the
reports agree on the export bytes. They do not authenticate either report,
prove decoder consumption, or verify a model run. The WAV receipt does
not bind the separate references; the comparison records their own hash.

The `--with-comparison` flag writes the same bytes as `--with-exports` plus
the fictional reference file. Without either flag, the old audio-only
demo is unchanged. These WAVs and beam texts are generated examples, not
actual decoder outputs. The commands do not decode audio, call Jev, or
need a provider. Keep real IDs, inputs and reports local.

## Compare in state

Put both values in `state` and ask for the comparison. The service is good at deciding what is larger or later; it is not a replacement for a parser when the caller needs an exact number back.

```json
{
  "state": {
    "quoted_amount": "$1,500.00",
    "approved_limit": "1.50k",
    "today": "2026-09-16",
    "due_date": "09/10/2026"
  },
  "questions": {
    "over_limit": {
      "type": "noul",
      "instructions": "The quoted amount is greater than the approved limit.",
      "criteria": {
        "true": "The quote is greater than the limit.",
        "false": "The quote is equal to or below the limit."
      }
    },
    "past_due": {
      "type": "noul",
      "instructions": "The due date is before today.",
      "criteria": {
        "true": "The due date has passed.",
        "false": "The due date is today or in the future."
      }
    }
  }
}
```

Across 64 amount cases with visibly different values, the comparison was right 100% of the time. A four-level distance Score was exact 90% of the time, with misses limited to hidden sub-dollar ties. Dates were right 100% of the time for the simple “is it past” question and 98% for a four-level overdue Score.

## Put a reference table in state

Give the decision a small catalog in the same state and ask a second Noul whether it used the reference.

```json
{
  "state": {
    "item": {"maker": "Northwind", "part": "AX-410"},
    "reference": {
      "AX-": "air-moving equipment",
      "BX-": "water-moving equipment"
    }
  },
  "questions": {
    "equipment_type": {
      "type": "choice",
      "instructions": "Which type best fits the item, using the reference when it helps?",
      "criteria": {
        "air_moving": "Equipment that moves or conditions air.",
        "water_moving": "Equipment that moves or conditions water.",
        "other": "A different equipment type."
      }
    },
    "used_reference": {
      "type": "noul",
      "instructions": "The reference table materially informed the equipment type answer.",
      "criteria": {
        "true": "The answer used a relevant entry from the reference.",
        "false": "The answer did not use a relevant reference entry."
      }
    }
  }
}
```

On 300 items, adding a hand-written prefix catalog raised agreement from 30% to 39% and raised the number clearing a 0.9 confidence gate from 37 to 88. The `used_reference` Noul fired on 97 rows, and 70% of those calls were right. The reference needs to be real and maintained; a thin catalog can add the wrong confidence.

## Descriptions buy coverage, not precision

Richer label descriptions mostly help more answers clear the confidence gate:

| criteria | agreement | agreement at confidence >= 0.9 | tokens/request |
| --- | ---: | ---: | ---: |
| Bare label names | 64.5% | 91.5% inside the band | 735 |
| One-line `what` | 81.0% | 92.8% inside the band | 1,689 |
| `what`, `not_for`, and `examples` | 84.5% | 94.6% inside the band | 4,745 |

Start with one-line `what` descriptions. Add the other fields to the confusing pairs, where extra coverage pays for the tokens.

## Batch related questions

Batch questions that share a state. Adding two related Nouls changed 1 of 100 choices; adding 20 changed 3 of 100, moved the top probability by 0.016 on average, added 6% tokens, and added 26 ms. Batching is nearly free and nearly independent, but keep a decision that cannot drift in its own request.

## Read a flat calibration curve as a label warning

On clean labels, agreement was 95% at confidence 0.8 to 1.0, 71% at 0.7 to 0.8, and near a coin flip below 0.6. A vendor-line label curve was flat because the labels were wrong as often as the judgment. A flat calibration curve means the labels are bad or ambiguous; it is not automatically a model failure.

## Use order-ensemble as abstention

Set `ensemble: true` on a classification that gates a consequential action. Jev makes a second request with the labels in a different order. Reversing criteria flipped 32 of 200 choices; the flipped items averaged 0.42 confidence, while stable items averaged 0.81. If the two choices disagree, the result is always in the `review` band.

## Match with abstention

Route on the returned `band`, not on `exists` alone. `jev_match` pairs a Choice
with a Noul for each candidate window. `exists` is the **maximum** Noul across
all windows. A high score in another window can flag something for review,
but doesn't qualify the selected candidate as a match.

- `match`: there is a selected candidate, its own window's
  `best_window_exists` is at least 0.70, and its final Choice `confidence`
  is at least 0.50.
- `review`: the match requirements were not met, but at least one window
  scored 0.30 or higher. The result can have no selected candidate.
- `none`: no window reached 0.30 and the match requirements were not met.

For example, `exists: 0.95`, `best_window_exists: 0.42` and
`confidence: 0.98` mean `review`, not `match`. Use `best_window_index`
to find the selected candidate's original score in `exists_by_window`.

Window size is configurable from 20 to 254. More windows create more chances
for a high maximum. The normal billed request count is
`ceil(n / window) + 1` when there are multiple windows and at least one
finalist. Even a single finalist is compared with abstention in that case.
A single window or no finalists needs no final request; very large finalist
sets may need more than one.

## Keep reviewer advice separate from a blocked release

The [fictional Decision Delta handoff](examples/decision-delta-review/README.md)
shows how an existing deterministic gate can stay blocked when recorded Jev
Choice advice agrees, disagrees, or is unavailable. The advisory suggests
a human review queue; it does not release any work or dispatch a request.

## Recheck a handoff after its source is corrected

The [fictional exhibit handoff replay](examples/source-correction/README.md)
shows why unchanged Jev advice can still need another human look when its
declared source changes. It also separates that case from changed advice
on unchanged inputs. The replay never approves or applies anything.

## Review ambiguous table headers without importing rows

The [fictional header crosswalk](examples/header-crosswalk/README.md) prepares
a Jev Choice from reviewed Table Schema metadata. See why two individually
plausible suggestions still need review when they name the same target.

## Ask one question before narrowing a shortlist

The [fictional lending desk](examples/lending-clarification/README.md)
checks which allowed question can narrow both known-answer branches. A
recorded Jev Choice can pick only a tied best question or abstain; an
unknown answer keeps all eligible options, and nothing is released.
Try both cases in the [standalone HTML lab](examples/lending-clarification/fictional-lab.html):
download the raw file and open it locally; no Python or key is needed.

[Replay pickup after an eligibility change](examples/lending-clarification/README.md#what-if-eligibility-changes-before-pickup)
to see why a version check blocks both a withdrawal and a valid renewal.

## Keep finalized call evidence scoped after a transfer

In the [fictional museum replay](examples/transfer-continuity/README.md),
two traces have identical flat final text but different active-leg
evidence. Inspect the text-free scope receipt or prepare an opt-in
local Jev Choice. Nothing is called or routed. To compare them in a
browser, download the [standalone evidence page](examples/transfer-continuity/fictional-evidence.html)
as a raw file and open it locally.

## Check a rollout claim against a handoff

[Replay a fictional rollout](examples/handoff-claims/README.md) to see why
a receipt for 5% of staging traffic cannot confirm 5% in production.
