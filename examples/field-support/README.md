# Did the caller say no, or never say?

## Replay The Clockwork Whale

From the repository root with Python 3.10+, choose a new filename:

```sh
python -B -S examples/field-support/replay.py --output whale.html
```

Open `whale.html` locally. Omit `--output` to print the HTML to stdout.
This interactive museum desk replay uses scripted replies, no JavaScript,
network, credentials or live model. Nothing gets booked.

The default is **Yes → No**. Select **Silence** first: both replies abstain.
Switch back to **Yes → No**, then try **No → Yes**. **Sticky** keeps the
first answer both times. **Corrected** follows the last one.

The separate four-field booking compares **Eager** and **Careful**.
Look for the lunch room again: the caller never mentions it, yet Eager
fills in “yes.”

## Check the four booking fields

> Please book a guided tour of the clockwork whale. No audio guides, thanks.
> We're bringing 24 children and two teachers on a bus.

What if the caller answers and then [changes their mind](#did-the-caller-change-their-mind)?

Both scripted replies get the two explicit answers right. Only one leaves
the other fields blank. From the repository root, run each command separately
with Python 3.10+. No install, key or provider call is needed.

```sh
python -B -S -m jev_mcp.field_support examples/field-support/fictional.json --capture examples/field-support/eager.json --fail-unsupported
python -B -S -m jev_mcp.field_support examples/field-support/fictional.json --capture examples/field-support/careful.json --fail-unsupported
```

| Booking field | Evidence | Eager | Careful |
| --- | --- | --- | --- |
| Guided tour | Explicit request | yes | yes |
| Audio guides | Explicit refusal | no | no |
| School group | Plausible, not confirmed | yes | abstain |
| Lunch room | Never mentioned | yes | abstain |

The first command prints `unsupported_fills: 2` and **exits 1**.
The second reports zero and exits 0. Even **no** would be unsupported
for the lunch room. The gate checks only unsupported fills: inspect
`wrong` and `missed` for explicit answers. Omit `--fail-unsupported` to
report without blocking. Invalid inputs exit 2 without a report.

## Which fields depend on the transcript?

One utterance, not a correction. Neither fictional transcript gets the
whole booking right. Compare the first transcript’s answers with keeping
only the fields where **all** saved replies agree. From the repository
root (sh), inspect a private request and replay the scripted results:

```sh
d=examples/field-support/consensus
python -B -S -m jev_mcp.field_consensus "$d/review.json" --nemo "$d/nemo.jsonl" --request h1 --allow-raw-text
python -B -S -m jev_mcp.field_consensus "$d/review.json" --nemo "$d/nemo.jsonl" \
  --recorded "$d/first-args.json" "$d/first-result.json" \
  --recorded "$d/second-args.json" "$d/second-result.json"
```

The tour stays **yes**. Withholding both disputed answers avoids a wrong
audio-guide answer (`wrong_avoided: 1`) but loses a correct lunch-room
answer (`correct_withheld: 1`). Unanimous answers can still be wrong.
Exit 0 means a valid request or report, not a pass; invalid inputs exit 2.

- Swap `--nemo "$d/nemo.jsonl"` for `--moonshine "$d/moonshine.jsonl"`
  to replay the same texts. Use one export row matching the
  [review](consensus/review.json): exactly `utterance_id` and `case`
  (one independently reviewed field case).
- Exact duplicate texts count once. At least two distinct texts are
  required. Request each in first-seen order (`h1`, `h2`, …). Stdout
  contains the raw candidate text and questions, not review labels.
- Supply one [saved arguments/result pair](#use-saved-jev-results) per
  distinct text, in any order, with separate result files. Full arguments
  identify the candidate, but cannot detect swapped compatible results.

## Which questions should we ask again?

Replay the fictional NeMo booking offline:

```sh
python -B -S examples/field-support/reask_demo.py
```

Asking about just the two disagreements fixes the audio-guide answer
but loses the lunch-room answer to an abstention. Asking all three also
loses the correct tour answer. Each follow-up **replaces** the original,
even when the reply is `abstain` (counted as missed).

To inspect the plan directly, run from the repository root (sh):

```sh
d=examples/field-support/consensus
python -B -S -m jev_mcp.field_consensus "$d/review.json" --nemo "$d/nemo.jsonl" \
  --recorded "$d/first-args.json" "$d/first-result.json" \
  --recorded "$d/second-args.json" "$d/second-result.json" --plan
```

- `--plan` lists disputed field IDs regardless of support category.
  Disagreement, not the reviewed answer, determines what to ask.
- Replace `--plan` with `--followup "$d/followup.json"` for counts only.
  Every original field must be explicit. Supply the matching utterance ID
  and one option ID or `abstain` for **every** field, as in the
  [follow-up file](consensus/followup.json).

Compare `questions`, `correct`, `wrong` and `missed` for `top1` (no repeats),
`disputed_only` and `ask_all`. Counts of answers `recovered` or `lost` are
relative to `top1`. Both strategies reuse the same scripted replies and
assume unchanged preferences. This does not establish how asking affects
real callers. For a change of mind, see [corrections](#did-the-correction-erase-the-tour).

## What if follow-up replies are missing?

```sh
python -B -S examples/field-support/reask_demo.py --partial
```

Only the tour reply is recorded: **no**, contradicting the reviewed
**yes**. Asking about disputed fields keeps the correct tour answer;
asking about everything loses it. Both strategies ask about audio guides
and the lunch room. Each missing reply counts the same way for both, so
it cancels in the difference.

The ranges overlap (1–3 correct versus 0–2), yet `disputed_minus_all`
has `min: 1` and `max: 1`. That one-answer advantage assumes unchanged
preferences and the same reply to each shared question regardless of
what else was asked. It does **not** guarantee an improvement over
`top1` (2 correct).

For JSON, replace `--plan` in the [recorded replay](#which-questions-should-we-ask-again)
with `--partial "$d/partial.json"`, not alongside `--followup`.
Use [`jev-field-partial/v1`](consensus/partial.json) with the matching
utterance ID and every original field explicitly reviewed. Include every
answer key: `null` means unobserved; `"abstain"` is a known miss.

## Which reply belongs to the current question?

[Read the five fictional replays on GitHub](which-reply.md). The first
four change which replies the gallery links to its audio-guide question.
The fifth checks the recorded speech times. To print the same
Markdown from the repository root:

```sh
python -B -S examples/field-support/turn_demo.py --markdown
```

For the four interactive link choices, use a new filename:

```sh
python -B -S examples/field-support/turn_demo.py --output Jev-Which-Yes.html
```

Open `Jev-Which-Yes.html` locally. The fictional transfer and words stay
fixed. Only the question IDs attached to replies **#4** and **#5** change.
Switch from **#4 only** to **#5 only**. The accepted answer flips from
**no** to **yes**, though only **no** matches the reviewed booking.
Try **Both** for a conflict or **Neither** for a missing reply.
All four use the same offline scorer as
`field_consensus --turn`. No live call or model runs.

To inspect the [original case](consensus/turn.json) (#4 alone) as JSON (sh):

```sh
d=examples/field-support/consensus
python -B -S -m jev_mcp.field_consensus "$d/review.json" --nemo "$d/nemo.jsonl" \
  --recorded "$d/first-args.json" "$d/first-result.json" \
  --recorded "$d/second-args.json" "$d/second-result.json" --turn "$d/turn.json"
```

Expect `accepted`, 1 eligible and 3 ignored. Offset 3 is at the cutoff,
5 answers an older prompt, and 6 arrives late from the previous desk.
Only offset 4 is a matching final reply after the cutoff on the active leg.

Start with an all-explicit review. For the same utterance ID, provide a
[transfer trace](../transfer-continuity/README.md) and one prompt for a
disputed field. Set the prompt’s call and leg to the focus
call and active leg. Set `after_offset` between the latest transfer and
`through_offset`, inclusive. Each reply needs a unique segment offset,
a `prompt_id` and a field option or `abstain`, even for ignored replies.
Only canonical finals with the current prompt ID count, not duplicate deliveries.

Eligible replies must agree. None (`missing`) or disagreement (`conflict`)
leaves the answer unknown in the [bounds](#what-if-follow-up-replies-are-missing).
The replay trusts the supplied links and choices. It verifies neither
what was spoken nor permission to book.

## When did the caller speak?

The final transcript for #4 arrived late. The caller said “no” at
700–950 ms, **before** the prompt at 1000–1500 ms. Replay the
[same turn with speech times](consensus/timed-turn.json):

```sh
d=examples/field-support/consensus
python -B -S -m jev_mcp.field_consensus "$d/review.json" --nemo "$d/nemo.jsonl" \
  --recorded "$d/first-args.json" "$d/first-result.json" \
  --recorded "$d/second-args.json" "$d/second-result.json" --turn "$d/timed-turn.json"
```

Expect `missing`, 0 eligible and 4 ignored. In `jev-field-turn-report/v2`,
`before_prompt: 1` and `overlap: 0` are **part of** the ignored count.
After the v1 filters, exclude replies ending at or before the prompt’s
start (`before_prompt`), then any still starting before its end (`overlap`).
A reply starting exactly at 1500 ms qualifies here. An interruption may
be valid, but this replay conservatively excludes overlap.

For `jev-field-turn/v2`, set top-level `"clock": "call-ms"` and give the
prompt and **every** reply, even ignored ones, a `span_ms` array of two
integers: `0 <= start < end <= 86400000`. Align all spans to the same
call clock yourself. The tool does not synchronize clocks.

## Replay saved Amazon Transcribe Streaming results

Use the **untimed** [v1 turn](consensus/turn.json) with the same recordings.
Add `--transcribe LINKS RESULTS` once. This synthetic example runs offline
without calling AWS or Jev:

```sh
d=examples/field-support/consensus
python -B -S -m jev_mcp.field_consensus "$d/review.json" --nemo "$d/nemo.jsonl" \
  --recorded "$d/first-args.json" "$d/first-result.json" \
  --recorded "$d/second-args.json" "$d/second-result.json" \
  --turn "$d/turn.json" --transcribe "$d/links.json" "$d/results.json"
```

Expect the same report as `timed-turn.json`: `missing`, one reply before
the prompt. The staff “yes” on `ch_1` is not a caller reply. In a copy
of [results.json](consensus/results.json), change only `r4` to
`"StartTime": 1.5, "EndTime": 1.65`. Rerun with that copy as the last
argument. The caller’s “no” now starts at the prompt’s end: `accepted`.

- Supply one saved payload rooted at `Transcript.Results`, not an event
  wrapper or batch transcript. Every [result](https://docs.aws.amazon.com/transcribe/latest/APIReference/API_streaming_Result.html)
  needs a `ChannelId` (`ch_0` or `ch_1`), a unique `ResultId`,
  `IsPartial: false` and times in seconds convertible to exact milliseconds.
- In [links.json](consensus/links.json), declare the caller channel, matching
  utterance ID and prompt span in milliseconds on the same `call-ms` clock.
  Pair every annotated reply offset with one caller final by ID, using
  each caller final exactly once. Its first alternative must match the
  segment text exactly. Array order does not matter. The tool trusts
  your channel assignment and links; it does not synchronize clocks.

### Does a stable “yes” count as a final reply?

No. Replay the same v1 turn with `--transcribe-stream` **instead of**
`--transcribe`. This fictional stream includes a draft “yes” and a staff
echo. Neither counts as the visitor’s answer.

```sh
d=examples/field-support/consensus
python -B -S -m jev_mcp.field_consensus "$d/review.json" --nemo "$d/nemo.jsonl" \
  --recorded "$d/first-args.json" "$d/first-result.json" \
  --recorded "$d/second-args.json" "$d/second-result.json" \
  --turn "$d/turn.json" --transcribe-stream "$d/stream-links.json" "$d/stream.jsonl"
```

In `jev-transcribe-stream-report/v1`, expect the same `missing` report
under `turn`. The `counts` show 6 events, 1 partial, 4 caller finals and
1 other final. The replay validates then ignores [partial results](https://docs.aws.amazon.com/transcribe/latest/dg/streaming-partial-results.html)
even if an item is marked stable. It never links partial IDs to finals.

[stream.jsonl](consensus/stream.jsonl) uses a Jev wrapper, not raw AWS
logs. Each line has exactly `seq`, `session`, `call` and `event` (the
`Transcript.Results` payload). [stream-links.json](consensus/stream-links.json)
uses `jev-transcribe-links/v2`, adding `session` and `event_count`.
Use `seq` 1 through `event_count` in order, all for one session and the
focus call (here 1–6, `museum-a`, `amber`).
Link every caller final once as above. The counts check the declared
sequence, not whether the original capture was complete.

## When does another transcript hurt?

Replay three fictional bookings offline from the repository root.
Choose a new filename:

```sh
python -B -S examples/field-support/depth_demo.py --html --output depth.html
```

Open `depth.html` locally. Use the radio buttons (or arrow keys while
focused) to compare depths **1 → 2 → 3**. At `k=2`, agreement avoids one
wrong fill but withholds one correct answer. At `k=3`, it withholds a
second correct answer without avoiding another error. One previously
perfect booking now needs confirmation.

The controls switch between saved counts, not live model runs.
Omit both flags to print the same results as JSON.

- The counts-only rows compare the first `k` distinct transcripts with
  `k=1`. Keep a field only if all replies agree. `wrong_avoided`,
  `unsupported_avoided` and `correct_withheld` count fields.
- `utterances_disputed` counts clips with any disagreement; `perfect_lost`
  counts clips where all answers matched the review at rank one but no
  longer do.
- `at_k` counts clips with at least `k` distinct texts. Rows continue to
  the longest list. Shorter lists keep their last result. The singleton’s
  wrong answer remains: there’s no alternative to challenge it.

For private JSONL files, choose one decoder:

```sh
python -B -S -m jev_mcp.field_depth REVIEWS --nemo EXPORT --recordings SAVED
python -B -S -m jev_mcp.field_depth REVIEWS --moonshine EXPORT --recordings SAVED
```

Append `--html --output NEW_PATH` to either command for a local page.
Keep the report private: even counts can identify small groups.

Use the same utterance IDs throughout. Supply one [review](consensus/review.json)
(`utterance_id`, `case`) and one decoder export row per clip. In `SAVED`,
include one row per exact distinct transcript per clip, in any order:
`utterance_id`, `arguments` and `result` (the saved
[`structuredContent` object](#use-saved-jev-results)). Keep pairs intact and private. Each file
allows 128 rows, 16 KiB per line and 256 KiB total. Missing recordings
are errors, not abstentions.

## Did the correction erase the tour?

> Actually, please add audio guides.

Both scripted replies update the audio guides to **yes** and leave the two
unsupported fields blank. Only the first keeps the guided tour.

```sh
python -B -S -m jev_mcp.field_revision examples/field-support/fictional.json examples/field-support/revision.json --captures examples/field-support/careful.json examples/field-support/retained.json
python -B -S -m jev_mcp.field_revision examples/field-support/fictional.json examples/field-support/revision.json --captures examples/field-support/careful.json examples/field-support/dropped.json
```

Look for `guided_tour`: `kept` (exit 0) versus `lost` (exit 1).
Both snapshots must match **every** reviewed answer, including abstentions.
Invalid inputs exit 2. Each row shows the usual `before` and `after`
outcomes plus an `effect`:

- Revised answer: `updated`, `stale` (old answer), `missed` or `wrong`.
- Other explicit answers: `kept`, `lost`, `recovered` or `unresolved`.
- Unsupported fields: `withheld`, `new_fill`, `cleared` or `persisting_fill`.

For your own cases, append a space and nonblank text to the exact original
transcript. Keep the same two or more fields, questions, options and support
labels. Change exactly one explicit expected answer. Supply captures in
before/after order or replace `--captures FIRST SECOND` with two
[`--recorded ARGS RESULT`](#use-saved-jev-results) pairs in either order,
using distinct result files.

## Use saved Jev results

Replay the same eager choices from the [original arguments](recorded-args.json)
and [structured result](recorded-result.json). Both files are synthetic,
including the probabilities, usage and latency.

```sh
python -B -S -m jev_mcp.field_support examples/field-support/fictional.json --recorded examples/field-support/recorded-args.json examples/field-support/recorded-result.json --fail-unsupported
```

Expect the same two unsupported fills and exit 1. For your own saved
`jev_ask` call, replace `--capture FILE` with `--recorded ARGS_FILE RESULT_FILE`.

- `ARGS_FILE`: the arguments actually sent, with exactly `state` and
  `questions` at the root.
- `RESULT_FILE`: only the successful response's `structuredContent` value,
  not the MCP wrapper or a text block. Keep metadata intact. Each Choice
  answer must contain exactly `type` (`"choice"`), `choice`, `confidence`
  and `probabilities`.

The checker cannot detect a swap between compatible result files.
The [original capture format](eager.json) still works.

## Prepare a private request

Start with a [reviewed case](fictional.json). Use a single line of printable
text for the transcript (up to 4,000 characters), 1–16 fields and 2–12
options per field. The tool adds `abstain`. Only explicit fields get
an expected option; use `null` for inferred or unmentioned fields.
To inspect the **unredacted** `jev_ask` arguments without review labels:

```sh
python -B -S -m jev_mcp.field_support examples/field-support/fictional.json --request --allow-raw-text
```

Keep files and stdout private. Each input is UTF-8 JSON up to 256 KiB.
Requests and captures contain the transcript; reports expose field IDs
and review outcomes. The checker matches the full arguments to the case.
You must keep each result paired with its original arguments. A match
does not authenticate the result or prove where it came from.
The audit trusts your review labels, and these fictional examples are
not a model accuracy test.

## Did the caller change their mind?

**Agent, turn 1:** “Would you like to reserve the lunch room?” The agent's
question is not an answer. Only the caller can supply one or change it.

Run these separately from the repository root. Both captures are scripted.
No provider runs and no room gets booked.

```sh
python -B -S -m jev_mcp.caller_contrast examples/field-support/turns.json --captures examples/field-support/corrected.json
python -B -S -m jev_mcp.caller_contrast examples/field-support/turns.json --captures examples/field-support/sticky.json
```

| Local scenario | Caller, turn 2 | Caller, turn 3 | Expected choice |
| --- | --- | --- | --- |
| `prompt_only` | — | — | abstain |
| `yes` | Yes | — | yes |
| `no` | No | — | no |
| `yes_to_no` | Yes | Actually, no | no |
| `no_to_yes` | No | On second thought, yes | yes |

[Corrected](corrected.json) passes all five checks (exit 0).
[Sticky](sticky.json) keeps the first answer in both reversals: look for
two `stale` rows at `caller_turn: 3`. Any mismatch exits 1 after the
report. Malformed or mismatched inputs exit 2 without a report.

To inspect one private `jev_ask` request, substitute any scenario above:

```sh
python -B -S -m jev_mcp.caller_contrast examples/field-support/turns.json --request yes_to_no --allow-raw-text
```

Keep the scenario keys local: they reveal the expected answers. Only the
arguments for that scenario go to stdout, including the raw turns.

For [saved results](#use-saved-jev-results), replace `--captures FILE`
with five `--recorded ARGS_FILE RESULT_FILE` pairs, one per scenario,
in any order. The full arguments identify the scenario, not the filename.
Use five distinct result files; hard links to the same file are rejected.
The single-file `--captures` format remains supported.

For your own [turns](turns.json), have a person verify the yes/no labels
and both reversals. Use distinct caller lines, each turn trimmed and
printable (1–500 characters). The checker trusts those labels. These
five examples test the replay, not model accuracy or caller authorization.
