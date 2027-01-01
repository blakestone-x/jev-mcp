# When two decoders share the wrong answer

Could you skip a Choice when both lists contain the same transcript?
Replay three fictional clips twice from the repository root with Python
3.10+. No decoder, audio, provider, key or install is needed.

```sh
python -B -S examples/paired/joint_demo.py
```

Both runs have six reference words. The primary baseline always takes
Moonshine's first candidate. **Always** uses a recorded Choice for each
clip. **Gated** takes the shared text if exactly one distinct string
appears in both lists, at **any rank**. With zero or multiple matches,
it uses the same Choice as Always. An abstention or weak Choice falls
back to Moonshine's first candidate.

| Replay | Primary edits | Always edits | Gated edits | Wrong shared picks |
| --- | ---: | ---: | ---: | ---: |
| Original | 2 | 1 | 0 | 0 of 2 |
| Stress | 2 | 1 | 1 | 1 of 2 |

- **Wind:** Both lists contain “Wind.” at rank two. Gated takes it even
  though the scripted Choice abstains.
- **Box:** Only NeMo offers “Open blue box.” The script picks it from
  the combined list using a blue-box clue.
- **Bell:** The stress run changes only NeMo's second candidate, from
  “Morning bell.” to “Ringing bell.” That becomes the only shared text.
  Gated replaces a correct first pick with a wrong one.

In stress, Always and Gated tie on total edits. Against Moonshine's first
pick, Gated helps two clips and hurts one; Always helps one and hurts
none. Helped and hurt count clips with fewer or more edits. `shared_wrong`
counts shared picks with any word error, even if the first pick was worse.

**Three requests versus one is hypothetical.** The demo scripts all three
replies in each run before either is scored. It measures neither real
savings nor accuracy on new speech.

## Replay your own saved results

Use [complete Moonshine beams and NeMo exports](../../RECIPES.md#compare-nemo-and-moonshine-on-one-exact-cohort)
for exactly the same clip IDs. Independently verify that both decoders
used the same recordings. Limit UTF-8 JSONL files to 128 rows, 16 KiB
per line and 256 KiB total. Supply one nonblank, printable context per
clip (up to 500 characters) in `context.jsonl`:

```json
{"utterance_id":"box-02","prior_context":"The clerk has only the blue box left."}
```

Prepare without references. Use a private directory and a new output path:
requests contain context and transcript candidates.

```sh
python -B -S -m jev_mcp.joint_choice --moonshine DIR/moonshine.jsonl --nemo DIR/nemo.jsonl --context DIR/context.jsonl --requests DIR/requests.jsonl --allow-raw-text
```

Each union needs 2–8 distinct, nonblank strings. Exact duplicates collapse
to their first occurrence: Moonshine order first, then new NeMo texts.
Scores are not merged. Only `arguments` is the `jev_ask` input. Keep
`utterance_id` and `request_id` local. For **every** packet, including
shared picks, copy those two IDs and replace `arguments` with `response`,
the successful application result containing `answers.context_fit`.
Use an offered ID and valid Choice evidence (confidence and probabilities
over every option, including `abstain`), or an explicit abstention.
Never substitute abstention for a missing reply.

Freeze the replies before scoring against independent references:

```sh
python -B -S -m jev_mcp.joint_choice --moonshine DIR/moonshine.jsonl --nemo DIR/nemo.jsonl --context DIR/context.jsonl --replies DIR/replies.jsonl --references DIR/references.jsonl
```

Keep all files private. The request ID checks the clip, shared pick and
prepared arguments, not the origin of a reply or the underlying audio.
