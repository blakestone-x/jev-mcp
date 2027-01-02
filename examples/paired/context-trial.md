# Did prior context help or hurt?

Both runs make **two errors in six reference words**. But the errors
move. From the repository root, replay three fictional Choices with
Python 3.10+. No install, decoder, audio or service call is needed.

```sh
python -B -S examples/paired/context_trial_demo.py
```

The [demo](context_trial_demo.py) prepares both sets of requests, saves
a receipt and scores **one file of scripted replies**. No per-clip files
or manifests are needed.

The neutral replies abstain on all three clips. With prior context, two
replies switch to the second candidate. Both runs use the first candidate
whenever there is no pick, so every clip counts toward word error rate.

| Clip | Neutral after fallback | With prior context | Result |
| --- | --- | --- | --- |
| `wind-03` | Quiet. | Wind. | One fewer error |
| `bell-01` | Morning bell. | Ringing bell. | One more error |
| `box-02` | Open red box. | Open red box. | Both abstain; the reference says blue |

The counts-only report separates reply coverage from scoring. `overrides_*`
compares non-first picks with rank one. `paired` compares the two runs
after fallback: one win each and one tie. These scripted replies illustrate
the comparison, not model accuracy.

Before collecting replies, [check how many saved ranks help](../../RECIPES.md#how-many-saved-ranks-help).
Even a perfect chooser cannot pick “blue” from these Moonshine candidates.

## Try the clues

Which clue changes the result? From the repository root, run this
standalone demo with Python 3.10+:

```sh
python -B -S examples/paired/context_pair_demo.py --explore --output clues.html
```

`--output` saves the self-contained UTF-8 page to a new file without
overwriting an existing one. Omit it to print the page to stdout.

1. Open `clues.html` locally. Both clues start on. The scripted picks
   leave NeMo with zero edits and Moonshine with two.
2. Turn off **Ringing**, keeping **Weather** on. Both now have one edit. The
   combined total stays at two, but removing the clue hurts NeMo and
   helps Moonshine on the bell clip.
3. Turn off **Weather** too. Both lose the correction on wind and finish
   with two edits each.

The page switches among four synthetic replays captured before scoring.
It runs no model or provider. The script picks rank two for either clue
and otherwise abstains. Choosing clues after seeing these three clips'
scores would tune to the examples, not measure performance on new clips.

## Compare both decoders on the same clips

**Synthetic demo:** three silent WAV files, fictional candidate lists and
scripted replies. Neither decoder runs. Why does the same cue help one
list and hurt the other?

```sh
python -B -S examples/paired/context_pair_demo.py
```

Append `--html` to print a standalone page instead of JSON. Both trials
use the same six reference words and one rank-only plan.

| Saved candidates | Neutral edits | Prior edits | Clips helped / hurt / tied |
| --- | ---: | ---: | ---: |
| NeMo | 2 | 0 | 2 / 0 / 1 |
| Moonshine | 2 | 2 | 1 / 1 / 1 |

The ringing cue makes the script pick rank two: “Morning bell.” for
NeMo but “Ringing bell.” for Moonshine. The reference says “Morning bell.”
NeMo's single box candidate counts in both totals without a request.
These are comparisons **within** each decoder, not a live accuracy ranking.

### Did the same clips improve?

```sh
python -B -S examples/paired/context_pair_demo.py --matched
```

Add `--matched` to the demo or paired CLI, with or without `--html`.
Each clip counts once in each of two comparisons, using word edits
after fallback:

- **`matched.effects`** compares prior with each decoder's own neutral
  result. Read NeMo rows and Moonshine columns as `better`, `same` or
  `worse`. Both improve on wind. On the bell, NeMo improves and
  Moonshine gets worse. Neither changes on the box.
- **`matched.prior`** compares the two prior results directly. NeMo has
  fewer edits on the bell and box (`nemo_better: 2`), Moonshine on none
  (`moonshine_better: 0`), and wind ties (`tied: 1`).

The box shows why these differ: **no change for either decoder** still
leaves NeMo with zero edits and Moonshine with one.

### Does one group account for the gain?

```sh
python -B -S examples/paired/context_pair_demo.py --groups
```

NeMo saves two word edits. Leave out the bell and wind together and it
saves **zero**. Leave out the box instead and it still saves **two**.
Moonshine saves zero either way: its wind gain cancels its bell loss.
Add `--matched` to see the clip comparisons or `--html` for a page, or both.

In `group_effect`, each decoder's `edits_saved` is neutral minus prior
word edits after fallback. `min_remaining` and `max_remaining` bound the
total savings on the remaining clips after omitting each group in turn.
`better`, `same` and `worse` count omissions with positive, zero and
negative savings respectively. This checks sensitivity, not statistical
significance. It neither retrains a model nor verifies group membership.

For your own trial, declare groups **before** looking at results. Add
`--groups groups.jsonl` to the paired CLI below. Use the `split_preflight`
format: one row per clip, no extras, at least two distinct opaque groups.

```jsonl
{"utterance_id":"bell-01","group":"group-a"}
{"utterance_id":"wind-03","group":"group-a"}
{"utterance_id":"box-02","group":"group-b"}
```

### Replay your own paired trials

1. Before decoding, [preflight the paired WAVs and references](../../RECIPES.md#preflight-reviewed-references-before-decoding).
   Use `DIR/nemo/`, `DIR/moonshine/` and `DIR/references.jsonl`. Keep
   the original receipt separately as `KEEP/preflight.json`.
2. Save the raw exports as `DIR/nemo-beams.jsonl` and
   `DIR/moonshine-beams.jsonl`. Use one [rank-only plan](#compare-your-own-completed-cases)
   at `DIR/plan.jsonl` for both. Run `context_prepare` once per export
   with `--nemo` or `--moonshine`, saving `DIR/nemo-receipt.json` and
   `DIR/moonshine-receipt.json` before collecting replies.
3. [Capture each trial](#save-both-runs-in-one-replies-file) with its own
   export, adapter and receipt. Save `DIR/nemo-replies.jsonl` and
   `DIR/moonshine-replies.jsonl`, then run:

```sh
python -B -S -m jev_mcp.context_pair --root DIR --preflight KEEP/preflight.json
```

The `jev-context-pair/v1` report contains both trial results under `nemo`
and `moonshine`. Append `--html --output DIR/pair.html` for a new local
page. The checks match WAV bytes and references to preflight and verify
the saved exports and shared plan against the trial receipts. They cannot
prove which audio the decoders used or who supplied the replies.

Add `--require-complete` to the paired CLI (not the demo) to withhold
the report if any of the four runs records an application failure.
The CLI scores first, then exits 2 without printing or saving the report
if it counts a failed or unusable reply. Explicit abstentions and NeMo
singletons are allowed. A bare `{"ok":false}` fails validation **before**
scoring with or without this flag.

## Catch a lost correction

Can two byte-identical `--matched` reports hide a regression? In this
synthetic replay, NeMo loses the wind correction but recovers the bell.
Moonshine stays fixed. The counts match, but the corrected clips do not.

Put the pinned [Decision Delta checkout](https://github.com/blakestone-x/decision-delta/tree/926ee38f294517d0d139d4809dc46cfc740f11d3)
beside `jev-mcp` as `decision-delta`. From the `jev-mcp` root, use a new
output file:

```sh
python -B -S examples/paired/lost_correction.py --output pairs.jsonl
python -B -S ../decision-delta/decision_delta.py --paired pairs.jsonl --cases examples/paired/exact-cases.json --deny exact inexact
```

The demo verifies the matching reports before exporting. Decision Delta
checks [six expected IDs](exact-cases.json) and **exits 1 as intended**:
it blocks `nemo:wind-03` (`exact` → `inexact`) even though `nemo:bell-01`
improves. Four cases stay unchanged.

For your own [paired bundle](#replay-your-own-paired-trials), keep the
baseline replies in `BUNDLE`. Supply only new `nemo-replies.jsonl` and
`moonshine-replies.jsonl` in `DIR`. Both runs must have complete, usable
replies for the same frozen requests. Explicit abstentions are valid.
Reusing the baseline directory or sharing a reply file is rejected.
Separate files may have identical bytes; that does not prove the runs
were independent.

```sh
python -B -S -m jev_mcp.context_delta --root BUNDLE --preflight BUNDLE/preflight.json --candidate DIR --allow-case-ids --output NEW_PATH
```

Use each flag once. Keep the export and gate results private: IDs link
back to clips. For `--cases`, supply a separate reviewed JSON array of
expected `decoder:clip` IDs, including singletons (64 KiB maximum).
Keep the trusted, reviewed baseline, inputs, inventory and gate separate
from the new replies.

By default each row compares **prior** outputs after fallback:
`exact` means zero word edits, not byte equality.
This gate cannot detect changes between two inexact outputs or distinguish
a correct pick from a correct fallback.

## When a wrong transcript gets worse

In this synthetic replay, NeMo makes **three word edits in both runs**.
All six exact/inexact labels stay the same. With the [Decision Delta
checkout above](#catch-a-lost-correction), compare edit counts instead:

```sh
python -B -S examples/paired/lost_correction.py --worse-miss --output counts.jsonl
python -B -S ../decision-delta/decision_delta.py --paired counts.jsonl --cases examples/paired/exact-cases.json --best-first examples/paired/edit-order.json
```

Decision Delta **exits 1**: `nemo:bell-01` gets worse (1 → 2 edits).
The improvement on `nemo:wind-03` (2 → 1) cannot cancel that regression.

For your own runs, add `--edit-counts` to `jev_mcp.context_delta`. Each
label is the prior output's word edit count after fallback, written as
a decimal string. Decision Delta uses **array order**, not numeric sorting.
The [demo order](edit-order.json) `["0","1","2"]` may be too short for
longer clips. Approve an ascending list of counts independently of the
candidate before running the comparison. An unlisted count is an input
error (exit 2), not a blocked downgrade.

## Try Moonshine without calibrated guard scores

Have [ranked Moonshine beams](../../RECIPES.md#export-one-moonshine-clip)
but no independent acoustic guard scores? Try **rank-only** instead of
converting sequence scores into confidence. Save the page to a new file
and open it locally:

```sh
python -B -S examples/paired/context_trial_demo.py --rank-only --review --html > rank-only.html
```

Both arms keep the original order and fall back to `h1` on a non-pick.
Every guard score is zero, so the **acoustic gap cannot veto a pick**.
Confidence, support, margin and replay evidence checks still apply.
This scripted example tests the workflow, not live accuracy.

In the demo, use `--rank-only` alone or with `--review`, `--html` or both,
not with `--resume` or `--permute`. For your own trial,
[choose the mode in the plan](#compare-your-own-completed-cases).

## Try NeMo with a single candidate

Why are there four replies for three clips? Run the [NeMo fixture](nemo.jsonl):

```sh
python -B -S examples/paired/context_trial_demo.py --nemo
```

Only the bell and wind clips have a choice. Each gets a neutral and a
prior reply. The box has just one candidate, “Open blue box.” Both arms
keep it, so it counts in WER and as a paired tie. It generates **no packet
or reply** and counts as neither an abstention nor a completed reply pair.

Look for `cases: 3`, `singletons: 1` and two replies per arm. The scripted
prior picks cut edits from two to zero across six words. This is not a
model accuracy result. The NeMo demo uses rank-only by default. Add
`--html` for a page; `--review`, `--resume` and `--permute` are unavailable
with this demo mode.

### Use your own NeMo beams

Use [saved NeMo beams](../../RECIPES.md#inspect-stored-nemo-beams-without-converting-raw-scores)
with 1–8 nonblank candidates per clip and at least one clip with multiple
candidates. Include **every clip** in the [plan](#compare-your-own-completed-cases)
and separate references, even singletons. Use rank-only throughout or
supply one guard score per candidate, including one for each singleton.

Replace `--moonshine` with `--nemo` in preparation, resume and scoring.
Keep the original receipt for **all** NeMo trials. For example, after
[capturing replies](#save-both-runs-in-one-replies-file):

```sh
python -B -S -m jev_mcp.context_trial --nemo DIR/nemo.jsonl --plan DIR/plan.jsonl \
  --references DIR/references.jsonl --replies DIR/replies.jsonl --receipt KEEP/receipt.json
```

For `iter_replies` or `iter_mcp_replies`, pass the NeMo file as the first
argument and add `adapter="nemo"`. Only clips with multiple candidates
belong in reply rows or completed-case manifests. Two-reviewer scoring
requires multiple candidates on **every** clip.

## Was abstaining the right call?

```sh
python -B -S examples/paired/context_trial_demo.py --review
```

The two fictional reviewers accept “Wind.” and “Morning bell.” but require
a hold for the box. The `jev-context-review/v1` report keeps the usual
fallback scores in `trial`. Each sorted `transitions` row gives `neutral`,
`prior` and the number of `cases` **before fallback**. Only observed pairs
appear. In the demo each maps to one clip:

| Clip | Neutral | Prior |
| --- | --- | --- |
| `wind-03` | `missed_pick` | `accepted_pick` |
| `bell-01` | `missed_pick` | `wrong_pick` |
| `box-02` | `required_hold` | `required_hold` |

Neutral never picked “Morning bell.” The fallback supplied it. Conversely,
both runs correctly held on the box despite the word error after fallback.
[Try your own reviews](#score-with-two-reviewers).

## Read the HTML report

How can prior context gain an accepted pick without lowering word error
rate? Run this from the repository root and open the saved page locally.
Choose a fresh filename: `>` truncates an existing file even if scoring fails.

```sh
python -B -S examples/paired/context_trial_demo.py --review --html > context-demo.html
```

Under **Decisions before fallback**, one hold becomes an accepted pick
(“Wind.”), but another becomes a wrong pick (“Ringing bell.”). Neutral
got the bell right only through fallback. Those two changes cancel out:
**Word error rate** stays at 33.3% (two edits in six words) for both runs.

Omit `--review` for the original page without reviewer decisions. The
demo accepts `--review` and `--html` in either order, not with `--resume`
or `--permute`.

In **Reply coverage**, check **Application failure** and **Legacy unusable
reply** separately from **Explicit abstention**. All three use the first
candidate, but only the last records a deliberate abstention. The page
omits raw text and clip IDs. Small groups can still reveal individual
outcomes, so keep real reports private.

## Try local MCP

With the project's dependencies available, run from the repository root
without `-S` so Python can load the MCP SDK:

```sh
python -B examples/paired/context_mcp_demo.py
```

The [demo](context_mcp_demo.py) runs the MCP client, local Jev server over
stdio and TypeSafe SDK. Only the provider transport is mocked. Look for
`before_stop: 3` and `after_resume: 3`: three saved replies, then the three
missing ones. This tests the handoff, not model accuracy. No key is needed.

## Shuffle the hints

Can the wrong hint improve a transcript? Try all six ways to assign the
three hints to the clips, including the original assignment. Use this
mode instead of `--resume`:

```sh
python -B -S examples/paired/context_trial_demo.py --permute
```

The demo prepares and captures all six runs through the scripted callback
before scoring any of them. Neutral has **2 edits in 6 reference words**.
Under `vs_neutral`, two assignments do better, two tie and two do worse.

Look for `{"matched_priors": 0, "edits": 1}` in `assignments`.
`matched_priors` counts clips that kept their original hint, **not** correct
transcripts. Here the bell hint goes to the wind clip. The script sees
“ringing” and picks the second candidate, “Wind.” It picks second whenever
it sees “weather” or “ringing” and otherwise abstains. The improvement
comes from that rule, not a model understanding the hint.

## Compare your own completed cases

Before collecting replies, choose one format for **every** JSONL plan row.
For rank-only, use `"guard_mode":"rank_only"` **instead of** `acoustic_scores`:

```json
{"utterance_id":"wind-03","prior_context":"The weather station is listing outdoor conditions.","guard_mode":"rank_only"}
```

If you have independent acoustic guard scores, supply one integer
(0–10000) per candidate in rank order:

```json
{"utterance_id":"wind-03","prior_context":"The weather station is listing outdoor conditions.","acoustic_scores":[8000,7800]}
```

Do not mix formats. Use the same IDs, ranked candidate texts and scores
in both runs. The neutral context must be exactly
`No prior context.`; each `prior_context` must differ from it.

### Freeze the inputs before collecting replies

Replace `DIR` with a private working directory and `KEEP` with a separate
trusted directory for the original receipt. Use your own Moonshine export
in both commands. This POSIX shell example avoids overwriting existing files:

```sh
(
  set -C
  python -B -S -m jev_mcp.context_prepare --moonshine DIR/moonshine.jsonl --plan DIR/plan.jsonl \
    > KEEP/receipt.json
)
```

Preparation reads no references or replies. Only the `jev-context-plan/v1`
receipt goes to stdout: `cases` and SHA-256 digests of the exact export,
plan and generated request JSONL bytes (`export_sha256`, `plan_sha256`,
`requests_sha256`). Keep the receipt private. No packet export is needed.

Rank-only adds `"guard_mode":"rank_only"` to the receipt, resume summary,
trial and review report (including its nested `trial`). Manually supplying
all zeros gives the same score ties but a different plan hash and no such
marker. The receipts are not interchangeable.

### Save both runs in one replies file

Use `iter_replies` in your caller. Your synchronous `ask` receives only the
`prepared_request` dictionary. Leave it unchanged and return the complete
Jev response as UTF-8 JSON **bytes**, not a label. Set `allow_raw_text=True`
only if the callback may see the transcript candidates and context.

Start with an empty `DIR/partial.jsonl` or your latest validated partial
file. Save new rows separately in a private directory, one at a time:

```python
import os
from pathlib import Path
from jev_mcp.context_capture import iter_replies

def capture(ask):
    work = Path("DIR")
    rows = iter_replies(
        work / "moonshine.jsonl", work / "plan.jsonl", work / "partial.jsonl",
        receipt=Path("KEEP/receipt.json"), ask=ask, allow_raw_text=True,
    )
    with (work / "rest.jsonl").open("xb") as out:
        for row in rows:
            out.write(row)
            out.flush()
            os.fsync(out.fileno())
```

Call `capture(ask)` once. Each missing packet yields one LF-terminated
row. A completed application failure counts as a reply. If transport
breaks, raise rather than inventing a response. The adapter stops without
retrying. It reads a snapshot: never run concurrent collectors or restart
from stale files. Reconcile any uncertain sends and [combine saved rows](#resume-an-interrupted-trial)
before restarting with the updated recording and a new output path.

**Manual format.** To export the original packets, add
`--requests DIR/requests.jsonl --allow-raw-text` to preparation. Write one
reply row per multi-candidate clip and arm (`neutral` and `prior`), in any order, with
exactly `utterance_id`, `arm`, `packet_sha256` and `choice_response` (the
response object). Use lowercase SHA-256 hex of the exact corresponding
packet line, **including its final LF**, not reserialized JSON.

Keep batches small: 16 KiB per reply line, 512 KiB for both arms together.
After joining observations and replies, the replay must also fit 16 KiB
per row and 256 KiB per arm.

### Use an existing MCP session

Instead of the synchronous callback, pass an initialized, authorized MCP
`ClientSession` to this async function. **Unlike the demo, a configured
server may send candidate text and context to an external provider and
incur charges.** Only opt in if both are authorized.

```python
import os
from pathlib import Path
from jev_mcp.context_capture import iter_mcp_replies

async def capture_mcp(session):
    work = Path("DIR")
    with (work / "rest.jsonl").open("xb") as out:
        async for row in iter_mcp_replies(
            work / "moonshine.jsonl", work / "plan.jsonl", work / "partial.jsonl",
            receipt=Path("KEEP/receipt.json"), session=session, allow_raw_text=True,
        ):
            out.write(row)
            out.flush()
            os.fsync(out.fileno())
```

Run `await capture_mcp(session)` with the same private files as above.
A valid Jev `ok: false` response counts as recorded. MCP `is_error` or
a transport failure stops capture without a row for that call. The iterator
does not retry, but it cannot control server or SDK retries. There is no
exactly-once guarantee. Reconcile uncertain calls before resuming.

### Resume an interrupted trial

Try an interruption after **three of six replies**: one clip has both
replies, one has just one, and one has neither.

```sh
python -B -S examples/paired/context_trial_demo.py --resume
```

The scripted demo prints `resume` counts (three missing), then the full `trial`
after filling the gaps with scripted replies. To check your own partial
file offline without references, scoring or sending requests:

```sh
python -B -S -m jev_mcp.context_resume --moonshine DIR/moonshine.jsonl --plan DIR/plan.jsonl \
  --replies DIR/partial.jsonl --receipt KEEP/receipt.json
```

The summary contains no raw text. **Missing means no recorded reply, not necessarily
never sent.** Check your records before retrying. A valid application
failure counts as recorded. Invalid or duplicate rows stop the check.

Resume rejects a partial file if appending even the shortest remaining
replies would exceed 512 KiB total or 256 KiB of replay per arm. Passing
this check does not guarantee that actual replies will fit.

To export just the missing request packets, append
`--missing DIR/missing.jsonl --allow-raw-text`. This creates a new private
file with the exact packet lines, empty if complete. It never overwrites.

Save only the additional **replies** in `DIR/rest.jsonl`. In your private
directory, combine them into a new file without joining two rows if the
first file lacks a final newline:

```sh
python -B -S - <<'PYTHON'
from pathlib import Path
first = Path("DIR/partial.jsonl").read_bytes()
rest = Path("DIR/rest.jsonl").read_bytes()
with Path("DIR/replies.jsonl").open("xb") as out:
    out.write(first)
    if first and rest and not first.endswith(b"\n"):
        out.write(b"\n")
    out.write(rest)
PYTHON
```

Recheck with `--replies DIR/replies.jsonl`. Score only when `missing` is zero.

### Check the receipt when scoring

```sh
python -B -S -m jev_mcp.context_trial --moonshine DIR/moonshine.jsonl --plan DIR/plan.jsonl \
  --references DIR/references.jsonl --replies DIR/replies.jsonl --receipt KEEP/receipt.json
```

For the [HTML report](#read-the-html-report) instead of JSON, append
`--html > DIR/context-report.html` to the command above. Use a fresh path.

`--replies` requires the original receipt. Scoring regenerates the packets
in memory. A changed plan, missing row or mismatched packet digest exits
2 without a report. Do not replace the receipt after seeing replies.

The digest checks that the clip and arm labels match the planned packet.
It cannot detect a swap of just the `choice_response` objects. Neither
digest nor receipt authenticates replies, proves when the plan was written
or rules out reference leakage. Use `choice_ab` for identical observations;
it still rejects changed context.

**Already have [completed-case manifests](../../docs/choice-capture-batch.md#review-completed-cases-without-writing-replay-archives)?**
Replace `--replies DIR/replies.jsonl` with
`--neutral DIR/neutral.json --prior DIR/prior.json`. Keep the matching
`--receipt` for NeMo or rank-only. It is optional only for Moonshine
manifests with explicit `acoustic_scores`. Each manifest must fit 16 KiB; longer filenames and formatting
can push it beyond preparation’s estimate.

### Score with two reviewers

Generate one blank packet from the same export and references. Its IDs,
references and candidate text are sensitive. Use a new private path:

```sh
(
  set -C
  python -B -S -m jev_mcp.choice_review --moonshine DIR/moonshine.jsonl \
    --references DIR/references.jsonl --allow-raw-text > DIR/blank.json
)
```

Have each reviewer open a separate copy in the [local editor](../glossary/choice-review.md#review-offline)
and decide independently. Mark all acceptable options, **Must hold** if
none work, or **Unresolved** if unsure. Save the completed downloads as
`left.json` and `right.json`. Distinct labels do not verify identity.

```sh
python -B -S -m jev_mcp.context_trial --moonshine DIR/moonshine.jsonl --plan DIR/plan.jsonl \
  --references DIR/references.jsonl --replies DIR/replies.jsonl --receipt KEEP/receipt.json \
  --left DIR/left.json --right DIR/right.json
```

For completed manifests, replace `--replies DIR/replies.jsonl` with
`--neutral DIR/neutral.json --prior DIR/prior.json`. Both review files
are required together. With either input format, append
`--html > DIR/review.html` for the [combined report](#read-the-html-report)
instead of JSON. Use a new private filename.

Disagreement or either unresolved vote makes both outcomes `unresolved`.
Otherwise a failed reply is `unavailable`, never a successful hold. A guard
that blocks a pick counts like an abstention: `required_hold` if no option
was acceptable, `missed_pick` otherwise. Picking despite a required hold
is `unsafe_pick`.
