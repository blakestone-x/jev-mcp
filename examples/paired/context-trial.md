# Did prior context help or hurt?

Both runs make **two errors in six reference words**. But the errors
move. From the repository root, replay three fictional Choices with
Python 3.10+. No install, decoder, audio or service call is needed.

```sh
python -B -S examples/paired/context_trial_demo.py
```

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

Keep one [completed-case manifest](../../docs/choice-capture-batch.md#review-completed-cases-without-writing-replay-archives)
per run with its original observations, prepared requests and replies.
Keep those files private. Replace `DIR` with your directory and use the
matching export and references. The demo uses temporary files.

```sh
python -B -S -m jev_mcp.context_trial --moonshine examples/paired/moonshine.jsonl --plan DIR/plan.jsonl --references examples/paired/references.jsonl --neutral DIR/neutral.json --prior DIR/prior.json
```

Use `choice_ab` for identical observations; it still rejects changed context.
This trial checks the planned context difference but cannot authenticate
replies, prove when the plan was written or rule out reference leakage.
