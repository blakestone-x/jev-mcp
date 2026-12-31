# When should Choice hold?

In **case-05**, the reference says “record silver flag.” The saved candidates
say “dull,” “cedar,” or “marble.” Both fictional reviewers say none is
acceptable. Choice abstains; taking the first candidate would be unsafe
under that rule.

## Review offline

On GitHub, open [choice-review.html](choice-review.html), choose **Download raw file**,
then open the saved HTML locally. Select **Try eight examples** for the
fictional cases or **Open blank packet** for a file generated below.

Give two reviewers the same blank packet to complete independently:

1. Enter a distinct alias under **Reviewer label** (1–32 ASCII letters, digits,
   dots, underscores or hyphens).
2. Check all acceptable options, choose **Must hold** if none work, or
   **Unresolved** if unsure. Skipping a case leaves it unanswered.
3. After every case has a decision, choose **Download review JSON**. Keep
   the two files under different names and verify both before closing.

Downloads get distinct filenames without your alias. Check the file before
leaving: the browser may still warn about unsaved work because the editor
cannot verify downloads. It only opens blank packets, not completed or
partial reviews.

## Generate a blank packet

Run from the repository root with Python 3.10+. No packages or API key needed.
Every candidate must be nonblank for Choice replay.
Use a new filename in a private location: `>` overwrites existing files.

**The required `--allow-raw-text` flag prints IDs and transcript text to
standard output.** Keep inputs, packets, replay context, terminal
logs and downloads private. To see counts only, skip to the next command.

```sh
python -B -S -m jev_mcp.choice_review --nemo examples/glossary/counterfactual-nemo.jsonl --references examples/glossary/counterfactual-references.jsonl --allow-raw-text > blank-review.json
```

The packet shows the reference (case-folded with whitespace normalized)
and distinct options sorted by text. It hides
candidate ranks, scores, replay context and replies. Reviewers can see the
reference, so this tests text acceptability, not blinded listening or ASR accuracy.

The editor records each decision as follows:

| `verdict` | `acceptable` |
| --- | --- |
| `accept` | One or more distinct exact option strings, e.g. `["find amber valve"]` |
| `must_hold` | `[]` — no option is acceptable |
| `unresolved` | `[]` — cannot decide (choose explicitly) |

Labels are compared ignoring case and surrounding whitespace. They do not
prove identity or independence. Both reviewers must agree on the same set
of texts or both require a hold. Any disagreement or unresolved vote makes
the case unresolved. **A missing case is invalid**, not an abstention.

## Score two reviews

[Read the paired outcomes](review-outcomes.md). The first candidate and
recorded Choice each earned three accepted picks, but both were acceptable
on **only one case**. Choice corrected two wrong picks. Of the other two
cases where the first candidate was acceptable, Choice picked a wrong
option once and held once. These are judgments about the supplied text,
not an accuracy estimate.

For the counts below, use [left](review-left.json) and [right](review-right.json)
as supplied. For your own results, replace the paths after `--left` and
`--right` with the two downloads and use the matching candidates, references
and replays. Each review must be UTF-8 JSON, at most 4 MiB. Default scoring prints
counts only and forbids `--allow-raw-text`.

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

To regenerate the paired report, add `--markdown` to the scoring command.
Use a new output path. Both formats omit IDs and transcripts, but small
counts can still reveal individual outcomes. Keep real reports private.

```sh
python -B -S -m jev_mcp.choice_review --nemo examples/glossary/counterfactual-nemo.jsonl --references examples/glossary/counterfactual-references.jsonl --left examples/glossary/review-left.json --right examples/glossary/review-right.json --replays examples/glossary/recorded-choice-replays.jsonl --markdown > review-outcomes.md
```

If scoring exits with status 2, check for missing flags, repeated labels,
missing or duplicate IDs, edited options, or a stale packet. The `basis`
binds case IDs, ordered candidate texts and normalized references, **not**
scores, replies or replay context. If ranks change, regenerate both reviews even if the sorted
options look identical. Check the replay context separately.

## Did every reviewed case reach the report?

A missing test changes the report. A changed experiment can leave it
**byte-for-byte identical**. Try both offline from the Jev repository root
with a trusted sibling checkout of [Test Receipt](https://github.com/blakestone-x/test-receipt/tree/649505deee18b133505597352793ff4b781dbd29).
The demo runs that local script.

```sh
python -B -S examples/glossary/coverage_demo.py --test-receipt ../test-receipt/test_receipt.py
```

| Fictional run | Present | What to look for |
| --- | ---: | --- |
| Original | 8/8 | 4 passed, 2 failures, 1 error, 1 skipped. |
| Remove one failing case from the XML before creating a fresh receipt | 7/8 | Only 1 failure, but the frozen inventory exposes 1 missing case. |
| Change only the replay context | 8/8 | The XML is identical and the original receipt still verifies. `choice_ab` accepts the original paired with itself but rejects this comparison. |

All three checks return `verified_block`. Exit **0** means the demo
reproduced those results, not that the tests passed. An unexpected result
exits **2**.

### Create and verify a receipt yourself

Freeze the expected cases **before** scoring. `--inventory` uses both
reviews and refuses `--replays`. Review and retain this list separately;
never derive it from the XML or regenerate it to fit a run.

Use the same checkouts and a POSIX shell from the Jev repository root.
The revision below is fictional. For real runs, record the full tested
revision and actual runner exit. At verification, obtain the target revision
independently, never from the receipt.

```sh
(
  set -e
  d=examples/glossary
  out=$(mktemp -d)
  echo "Private files: $out"
  review() {
    python -B -S -m jev_mcp.choice_review --nemo "$d/counterfactual-nemo.jsonl" \
      --references "$d/counterfactual-references.jsonl" \
      --left "$d/review-left.json" --right "$d/review-right.json" "$@"
  }
  review --inventory > "$out/expected.json"

  runner=0
  review --junit --replays "$d/recorded-choice-replays.jsonl" > "$out/report.xml" || runner=$?
  [ "$runner" -le 1 ] || exit "$runner"
  receipt() {
    python -B -S ../test-receipt/test_receipt.py "$@" "$out/receipt.json" "$out/report.xml" \
      --expected "$out/expected.json" --runner-exit "$runner"
  }
  created=0
  receipt create --revision aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa || created=$?
  [ "$created" -le 1 ] || exit "$created"
  receipt verify --json --revision aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
)
```

Expect `BLOCK` on creation and `verified_block` on verification (both exit 1).
A verification mismatch also exits 1 but prints no JSON. All eight cases
are present in the example, but only four pass.
`--junit` scores recorded Choice, not rank 1. Accepted picks and required
holds pass. Wrong, unsafe and missed picks fail. An unavailable reply is
an error; an unresolved review is skipped. Any non-pass exits **1**, all
passes exit **0**, and invalid input exits **2** without a report.

The `jev-choice` suite numbers slots in sorted case-ID order. Its
`review-<digest>` class binds the packet basis and reconciled verdicts.
The inventory and XML omit raw labels and transcripts but are not anonymous:
slots can be linked back to cases. Keep both private. The digest does not
authenticate the inputs.

**Coverage is not comparability.** Changed replay context or scores can
still match the same inventory. For like-for-like reply comparisons, use
[`choice_ab`](counterfactual.md#compare-two-recorded-reply-sets). If the
reviewers’ agreed verdicts change, freeze a new inventory.
