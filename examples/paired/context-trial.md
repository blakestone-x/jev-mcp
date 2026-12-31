# Did prior context help or hurt?

Both runs make **two errors in six reference words**. But the errors
move. From the repository root, replay three fictional Choices with
Python 3.10+. No install, decoder, audio or service call is needed.

```sh
python -B -S examples/paired/context_trial_demo.py
```

The demo prepares both sets of requests in a temporary directory, saves
a receipt, then checks it when scoring the scripted replies.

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
    --requests DIR/requests.jsonl --allow-raw-text > KEEP/receipt.json
)
```

Preparation reads no references or replies. Only the `jev-context-plan/v1`
receipt goes to stdout: `cases` and SHA-256 digests of the exact export,
plan and generated request JSONL bytes (`export_sha256`, `plan_sha256`,
`requests_sha256`). Omit both request flags for the receipt alone.

The private JSONL contains raw text. Each clip has two rows with
`utterance_id`, `arm` (`neutral` or `prior`), `observation` and
`prepared_request`. Keep those original observations and requests with
their respective replies. Build one [completed-case manifest](../../docs/choice-capture-batch.md#review-completed-cases-without-writing-replay-archives)
per arm, not one manifest for both.

Keep the receipt private too. Use small batches: preparation checks the
minimum replay size per arm, but actual replies can still push a replay
past 16 KiB per row or 256 KiB per arm. The compact manifest check budgets
distinct filenames with two-character stems for each role. Longer names
or extra formatting can still exceed the 16 KiB limit per manifest.

### Check the receipt when scoring

```sh
python -B -S -m jev_mcp.context_trial --moonshine DIR/moonshine.jsonl --plan DIR/plan.jsonl \
  --references DIR/references.jsonl --neutral DIR/neutral.json --prior DIR/prior.json \
  --receipt KEEP/receipt.json
```

`--receipt` regenerates the planned packets in memory and checks the
original receipt. A match leaves the counts-only report unchanged. Even
a whitespace edit to the plan can cause a mismatch (exit 2, no report).
Do not replace the receipt after seeing replies.

Use `choice_ab` for identical observations; it still rejects changed context.
The receipt does not cover references or replies, authenticate the requests
sent, prove when the plan was written or rule out reference leakage.
