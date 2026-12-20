# Route the review without unblocking the release

A Decision Delta gate found that a previously reviewed fictional OCR scan
was accepted by the candidate. A human still needs to decide who inspects
it first. The operator assigned scan quality. A saved Jev Choice can
suggest a different queue for the human to consider, not replace the
owner or the gate. This example does not classify a scan or find the
cause of a failure.

From the Jev repo root, try it with Python 3.10+ and no dependencies:

```sh
cd examples/decision-delta-review
python -S review.py fictional-delta.json --reply agree.json
python -S review.py fictional-delta.json --reply disagree.json
python -S review.py fictional-delta.json
```

All three print a handoff and exit **1**: Decision Delta remains blocked.
They differ only in the optional advisory fields: same queue, different
queue, or unavailable. No queue assignment is sent. The two reply files
are scripted MCP application envelopes, not real model calls or measured
accuracy. A recorded application failure or abstention also leaves the
gate blocked. A malformed reply or a report other than the pinned
fictional audit is a tool error: exit **2** with no handoff.

Use `python -S review.py fictional-delta.json --request` to print the
typed `jev_ask` arguments without contacting a provider. This example
still exits **1** to preserve the blocked outcome. Request state includes
synthetic counts and a fictional observation, not case IDs, fingerprints,
file paths or scan content. It never calls the SDK or automatically
submits the arguments.

## Inspect the three receipts side by side

Download [the standalone fictional comparison](fictional-review.html)
using GitHub’s **Download raw file** button, then open it in a browser.
Expand any receipt to see the handoff JSON. No scripts, model, or
connection are needed.

Regenerate the same file from the Jev repo root:

```sh
python -S examples/decision-delta-review/render.py --fictional > review.html
```

The renderer can also take up to five handoff JSON files from the same
comparison. Its exit code only describes whether it produced displayable HTML
to stdout, not whether the gate passed. It formats supplied handoff results;
it doesn't re-run or certify the gate.

## Reproduce the gate result before reading the advisory

Use a separate trusted local checkout of
[Decision Delta at `cfaa1201`](https://github.com/blakestone-x/decision-delta/tree/cfaa1201118de58674b90f8be4c566959856c15b),
with Git checkout line-ending conversion disabled (`core.autocrlf=false`).
The raw fixture byte fingerprints depend on line endings.

From that checkout, run the read-only comparator with the same options
used to generate the checked-in `fictional-delta.json`:

```sh
python -S decision_delta.py examples/baseline.jsonl examples/candidate.jsonl \
  --policy examples/policy.json --cases examples/cases.json --counts-only --audit --json
```

Add `--verify PATH_TO_JEV/examples/decision-delta-review/fictional-delta.json`
to verify the checked-in report. The real CLI returns **1 in two different
situations**: verification matches a blocked report (JSON on stdout), or
verification finds a mismatch (diagnostic on stderr, no JSON). Exit 1 alone
cannot distinguish them. Only hand off JSON from the former; a verifier
failure is not an unavailable Jev advisory.

This Jev example accepts only the known fictional report content. It does
not run Decision Delta, authenticate a supplied report or bind a given
reply to an actual model run. There is no write, assignment, or release
integration.

## Check test completeness independently

The same review can show [Test Receipt](https://github.com/blakestone-x/test-receipt/tree/bbe7b81e8474c84e4c3a690e0fe2be5f31f5daf8)
evidence beside Decision Delta. With full tests, only Decision Delta
blocks this example; with one missing test, both block. A recorded
runner exit of zero does not make the partial XML complete. Neither an
agreeing Jev reply nor a complete test run reopens the decision gate.

From the Jev repository root:

```sh
cd examples/decision-delta-review
python -S review.py fictional-delta.json --reply disagree.json --test-verification test-full.json
python -S review.py fictional-delta.json --reply agree.json --test-verification test-partial.json
```

Both print a `jev-fictional-release-review/v1` result and exit **1**.
The first lists `decision_delta` as the blocker; the second adds
`test_receipt`. Without the optional flag, the existing review JSON and
exit codes are unchanged. The test file must be one of the two pinned
fictional verification results. Empty verification output, an omitted
runner status, unsupported JSON, or edited evidence exits **2** with
no handoff. This never reads raw XML or sends the test evidence to Jev.

### Reproduce both results from the peer CLIs

Use the pinned checkouts above. The example below takes their directories
as absolute paths in the `DELTA` and `TEST_RECEIPT` environment variables.
It uses a fresh temp directory; nothing is written to any checkout.
The declared test revision and reported runner exit are fictional inputs.
The tool does not attest that the files came from one build or run.

```bash
(
  set -eu
  demo="$PWD/examples/decision-delta-review"
  temp=$(mktemp -d)
  trap 'rm -r -- "$temp"' EXIT

  check_output() {
    local expected="$1" output="$2" status=0
    shift 2
    "$@" > "$output" 2> "$output.err" || status=$?
    [ "$status" -eq "$expected" ] && [ -s "$output" ] && [ ! -s "$output.err" ]
  }

  cd "${DELTA:?absolute path to pinned Decision Delta checkout}"
  check_output 1 "$temp/delta.json" python -S decision_delta.py \
    examples/baseline.jsonl examples/candidate.jsonl --policy examples/policy.json \
    --cases examples/cases.json --counts-only --audit --json --verify "$demo/fictional-delta.json"

  cd "${TEST_RECEIPT:?absolute path to pinned Test Receipt checkout}"
  revision=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
  for scenario in full partial; do
    expected=0
    [ "$scenario" = full ] || expected=1
    check_output "$expected" "$temp/create.txt" python -S test_receipt.py create "$temp/receipt.json" \
      "examples/$scenario.xml" --expected examples/expected.json --revision "$revision" --runner-exit 0
    check_output "$expected" "$temp/test-$scenario.json" python -S test_receipt.py verify "$temp/receipt.json" \
      "examples/$scenario.xml" --expected examples/expected.json --revision "$revision" --runner-exit 0 --json
    # Both peers use status 1 for a mismatch as well as a verified block.
    # Only the verified block emits JSON without a diagnostic.
    check_output 1 "$temp/review-$scenario.json" python -S "$demo/review.py" "$temp/delta.json" \
      --reply "$demo/agree.json" --test-verification "$temp/test-$scenario.json"
    cat "$temp/review-$scenario.json"
    rm -- "$temp/receipt.json"
  done
)
```
