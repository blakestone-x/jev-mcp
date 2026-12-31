# When should Choice hold?

In **case-05**, the reference says “record silver flag.” The saved candidates
say “dull,” “cedar,” or “marble.” Both fictional reviewers say none is
acceptable. Choice abstains; taking the first candidate would be unsafe
under that rule.

Try all eight cases from the repository root with Python 3.10+. The examples
use fictional files only. No install, audio, API key, or network is needed.

## Inspect the blank review

**The required `--allow-raw-text` flag prints IDs and transcript text to
standard output.** Keep real inputs, packets, replay context and terminal
logs private. To see counts only, skip to the next command.

```sh
python -B -S -m jev_mcp.choice_review --nemo examples/glossary/counterfactual-nemo.jsonl --references examples/glossary/counterfactual-references.jsonl --allow-raw-text
```

The packet shows the reference (case-folded with whitespace normalized)
and distinct options sorted by text. It hides
candidate ranks, scores, replay context and replies. Reviewers can see the
reference, so this tests text acceptability, not blinded listening or ASR accuracy.

For your own review, give two reviewers separate copies of the same packet.
Each fills in a distinct nonblank `reviewer` label and edits only these
fields in every case:

| `verdict` | `acceptable` |
| --- | --- |
| `accept` | One or more distinct exact option strings, e.g. `["find amber valve"]` |
| `must_hold` | `[]` — no option is acceptable |
| `unresolved` | `[]` — cannot decide (the default) |

Labels are compared ignoring case and surrounding whitespace. They do not
prove identity or independence. Both reviewers must agree on the same set
of texts or both require a hold. Any disagreement or unresolved vote makes
the case unresolved. **A missing case is invalid**, not an abstention.

## Score the supplied reviews

Use [left](review-left.json) and [right](review-right.json) as supplied.
Scoring adds both reviews and the recorded replies. It forbids `--allow-raw-text`. It prints
counts only. Each completed packet must be UTF-8 JSON, at most 4 MiB.

```sh
python -B -S -m jev_mcp.choice_review --nemo examples/glossary/counterfactual-nemo.jsonl --references examples/glossary/counterfactual-references.jsonl --left examples/glossary/review-left.json --right examples/glossary/review-right.json --replays examples/glossary/recorded-choice-replays.jsonl
```

| Outcome | First candidate (`rank1`) | Recorded Choice |
| --- | ---: | ---: |
| Accepted pick | 3 | 3 |
| Wrong pick when an acceptable option existed | 3 | 1 |
| Held as required | 0 | 1 |
| Picked when required to hold | 1 | 0 |
| Held despite an acceptable option | 0 | 1 |
| Unavailable reply | 0 | 1 |
| Unresolved review | 1 | 1 |

The reviewers disagree on **case-07**, so neither method gets credit or
blame. **Case-08** has no usable reply, not a successful abstention.
The separate `choice_hold_reasons` counts explain the four non-picks;
do not add them to the eight outcomes. A disputed case stays unresolved
even if the reply was unavailable. Neither reviewer is a tie-breaker.

If scoring exits with status 2, check for missing flags, repeated labels,
missing or duplicate IDs, edited options, or a stale packet. The `basis`
binds case IDs, ordered candidate texts and normalized references, **not**
scores, replies or replay context. If ranks change, regenerate both reviews even if the sorted
options look identical. Check the replay context separately.
