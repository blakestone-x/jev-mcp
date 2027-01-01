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

Before collecting replies, freeze one plan row per clip in JSONL, with
exactly these fields:

```json
{"utterance_id":"wind-03","prior_context":"The weather station is listing outdoor conditions.","acoustic_scores":[8000,7800]}
```

Use the same IDs, ranked candidate texts and scores in both runs. Supply
one integer guard score (0–10000) per candidate in rank order, independently
of Moonshine sequence scores. The neutral context must be exactly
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
reply row per clip and arm (`neutral` and `prior`), in any order, with
exactly `utterance_id`, `arm`, `packet_sha256` and `choice_response` (the
response object). Use lowercase SHA-256 hex of the exact corresponding
packet line, **including its final LF**, not reserialized JSON.

Keep batches small: 16 KiB per reply line, 512 KiB for both arms together.
After joining observations and replies, the replay must also fit 16 KiB
per row and 256 KiB per arm.

### Resume an interrupted trial

Try an interruption after **three of six replies**: one clip has both
replies, one has just one, and one has neither.

```sh
python -B -S examples/paired/context_trial_demo.py --resume
```

The demo uses the same adapter. It prints `resume` counts (three missing), then the full `trial`
after filling the gaps with scripted replies. To check your own partial
file offline without references, scoring or sending requests:

```sh
python -B -S -m jev_mcp.context_resume --moonshine DIR/moonshine.jsonl --plan DIR/plan.jsonl \
  --replies DIR/partial.jsonl --receipt KEEP/receipt.json
```

Only counts go to stdout. **Missing means no recorded reply, not necessarily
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
`--neutral DIR/neutral.json --prior DIR/prior.json`. The receipt is optional
in this mode. Each manifest must fit 16 KiB; longer filenames and formatting
can push it beyond preparation’s estimate.
