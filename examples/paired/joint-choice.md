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

## Did the shortcut lose an exact match?

```sh
python -B -S examples/paired/joint_demo.py --matched
```

The demo prints `original` and `stress` as `jev-joint-matched/v1` reports.
Read `matched` as **Gated versus Always**, not versus Moonshine's first pick.
In stress, Gated fixes wind but breaks bell. Both policies make one word
error, on different clips.

| Stress counts | What they measure |
| --- | --- |
| `fewer: 1`, `equal: 1`, `more: 1` | Clips by change in word edits |
| `edits_removed: 1`, `edits_added: 1` | Word edits saved and introduced, counted separately |
| `gained_exact: 1`, `lost_exact: 1` | Clips reaching or leaving zero edits |
| `shared_equal: 0` | Equal-edit clips with a unique shared pick. The box ties but has no shared pick. |

Exact means zero word edits after case folding and splitting on whitespace.
Punctuation stays. Equal edit counts need not mean identical text.

For the **stress report only**, save the HTML and open it locally. Use a
new destination in a private directory: ordinary `>` can truncate a file
before scoring starts. This POSIX shell example prevents overwrites:

```sh
(set -C; python -B -S examples/paired/joint_demo.py --html > stress.html)
```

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
[Resume an interrupted run](#resume-an-interrupted-run) if you have only
some of the replies.

Freeze the replies before scoring against independent references:

```sh
python -B -S -m jev_mcp.joint_choice --moonshine DIR/moonshine.jsonl --nemo DIR/nemo.jsonl --context DIR/context.jsonl --replies DIR/replies.jsonl --references DIR/references.jsonl
```

For scoring only, append `--matched` for JSON or `--html` for a standalone
page, not both. Add `--require-preserved` alone or with either format to
include the matched counts and **exit 1 after printing the report** if
`lost_exact` is nonzero. A gain elsewhere cannot cancel a loss. A pass
does not rule out a worse result on an already inexact clip.

Keep all files private. The request ID checks the clip, shared pick and
prepared arguments, not the origin of a reply or the underlying audio.

## Resume an interrupted run

```sh
python -B -S examples/paired/joint_resume_demo.py
```

The offline demo saves two of three scripted replies, exports only the
remaining request, then records its reply separately. Look for
`partial.pending: 1` and `complete.pending: 0`. Only then does it score
the combined file against references. The `score` matches the original
[matched replay](#did-the-shortcut-lose-an-exact-match).

For your own run, keep the original exports and context unchanged. Supply
each saved reply file once with `--part`. To inspect progress without
reading references or sending requests:

```sh
python -B -S -m jev_mcp.joint_resume --moonshine DIR/moonshine.jsonl --nemo DIR/nemo.jsonl --context DIR/context.jsonl --part DIR/first.jsonl
```

The CLI prints counts and exits **1 if pending**, **0 if complete** or
**2 without a report on error**. To save only pending requests, append
`--requests DIR/pending.jsonl --allow-raw-text`. No file is created if
complete. **Pending means no recorded reply, not necessarily unsent.**
Reconcile unacknowledged work before retrying. There is no exactly-once
guarantee.

Save only additional replies in `rest.jsonl`. To join the parts instead
of exporting pending requests:

```sh
python -B -S -m jev_mcp.joint_resume --moonshine DIR/moonshine.jsonl --nemo DIR/nemo.jsonl --context DIR/context.jsonl --part DIR/first.jsonl --part DIR/rest.jsonl --combined DIR/replies.jsonl --allow-raw-text
```

Both output modes require new private paths. `--combined` writes only
when complete; use that file with `joint_choice --replies` above. Supply
1–128 nonempty parts, at most 256 KiB joined, including any LF inserted
between parts when the preceding file lacks a final newline. A partial
check cannot guarantee that the actual remaining replies will fit.
