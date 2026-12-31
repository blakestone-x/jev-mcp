# Compare two vocabularies on the same saved candidates

Open [the counterfactual viewer](counterfactual.html). If you are on GitHub,
choose **Download raw file**, then open the saved HTML in your browser.
This is a new report type; the [single-glossary viewer](evidence.html) is
unchanged.

Start with **case-02** and **case-06**. Each went from zero first-pick edits
to three with one vocabulary, but a different vocabulary was responsible
in each case. In **case-01**, the matched vocabulary helps while the
mismatched one hurts. Both vocabularies finish at **7 edits over 24 words**,
worse than the decoder first pick at **5 over 24**. The best saved list
could do **1 over 24**. These are handwritten cases, not results from
running or measuring a recognizer.

From the repository root, regenerate the same report with Python 3.10+.
Use an unused output filename because shell redirection replaces files.

```sh
python -S -m jev_mcp.glossary_compare --nemo examples/glossary/counterfactual-nemo.jsonl --references examples/glossary/counterfactual-references.jsonl --matched-glossary examples/glossary/counterfactual-matched.json --mismatched-glossary examples/glossary/counterfactual-mismatched.json > counterfactual-report.json
```

Open the output JSON with **Open local report**. The CLI does the
selection, scoring, and pairing. The viewer only checks and presents the
recorded results. Both vocabularies must be disjoint and the same size;
the caller’s labels and equal phrase counts do not establish that the
vocabularies are comparable or that one belongs to the domain. The
saved-list oracle sees the reference and does not measure what another
decoder could do.

No audio, models, packages, provider key, or network are needed. Imported
case IDs are shown on screen; use deidentified IDs and keep private
reports local.

## Replay a recorded Choice on the same cohort

In the same viewer, choose **Load fictional Choice example**. It uses the
same candidates and references as the two-vocabulary example above, and
the same glossary as that example’s matched arm. The Choice responses,
context, and guard-scale scores were written by hand. Nothing queried Jev.

- **case-02:** Choice keeps rank 1 and avoids the glossary's three edits.
- **case-04:** Choice makes one edit on a case both baselines got right.
- **case-06:** The acoustic guard blocks the recorded alternate. The
  replay makes no selection and does not assign a rank-1 fallback.

Choice selected **4 of 8 cases**. On those same four cases it had **1 edit
over 12 words**, versus **2 over 12** for the decoder first pick and **4
over 12** for the glossary. The other four cases are not in those three
WER denominators. The all-case section has only the two baselines and the
oracle, not an all-case Choice claim.

To recreate the counts-only report locally, choose an unused output filename:

```sh
python -S -m jev_mcp.choice_compare --nemo examples/glossary/counterfactual-nemo.jsonl --references examples/glossary/counterfactual-references.jsonl --glossary examples/glossary/counterfactual-matched.json --choice-replays examples/glossary/recorded-choice-replays.jsonl > choice-comparison.json
```

Open that JSON under **Open local report**. Real replay input contains
hypotheses and context; keep it private. The viewer opens only the
counts-only report, and it cannot authenticate the replay or establish
that a model ran.

## Compare what happens after abstention

Choose **Load fictional fallback example**. It uses the same saved
candidates, references, and glossary, but a separate handwritten replay
variant. On **case-02**, the acoustic guard now blocks a recorded
proposal. The first-pick fallback uses rank 1 and makes no edits;
the glossary fallback uses rank 2 and makes three. Both policies keep
every recorded selection. Neither changes what Choice abstained on.

The selected-only result is **1 edit over 9 words**. That is not the
full-cohort result. After each policy fills the same five abstentions,
the first-pick version has **4 edits over 24 words** and the glossary
version has **7 over 24**. The fallback section shows exactly what it
added. These are two explicit simulations, not live results or
recommended defaults.

To reproduce this counts-only report, choose an unused output filename:

```sh
python -S -m jev_mcp.choice_fallback --nemo examples/glossary/counterfactual-nemo.jsonl --references examples/glossary/counterfactual-references.jsonl --glossary examples/glossary/counterfactual-matched.json --choice-replays examples/glossary/fallback-choice-replays.jsonl > choice-fallback.json
```

Use **Open local report** to open the JSON. Prior glossary and
selected-only Choice reports still open in the same viewer.

## Check what an equal edit count can hide

Add `--watched-phrases examples/glossary/counterfactual-watched.json` to the
`glossary_compare` command above, then choose **Open local report** in the
same viewer. Or choose **Load fictional phrase audit** to see the built-in
report without running Python. A separately supplied `jev-exact-glossary/v1`
watchlist evaluates the same case × phrase cells for all three arms without
changing their ranks or WER. Each normalized phrase counts at most once per
case; `reference_matches` counts phrases also in the reference, while
`spurious_matches` counts watched phrases absent from it. Denominators are
case × phrase cells, not words or occurrences. A zero denominator is shown as
zero cells, not converted to a rate.

In **case-05**, the first pick and both glossary selections make one edit.
The first pick adds no watched phrase; each glossary selection adds one
absent from the reference. Across the fictional cohort, the first pick
recovers 1 of 5 present cells and hits 0 of 27 absent cells; the matched
glossary is 2 of 5 and 2 of 27, and the mismatched glossary is 2 of 5 and 3
of 27. This is exact phrase presence under the existing normalization, not
semantic accuracy, occurrence-level error, or evidence from a recognizer.
The report does not include phrase text or transcripts; keep IDs and hashes
private when warranted.

## Audit watched phrases on actual Choice overrides

In the [offline viewer](counterfactual.html), choose **Load fictional
override audit**. To review your own counts-only report, add
`--watch-overrides examples/glossary/choice-watched.json` to the
`choice_compare` command above and open its `jev-choice-override-watch/v1`
JSON with **Open local report**. It shows the unchanged comparison plus a
phrase audit of rank 1 versus Choice's selected candidate **only where
Choice overrode rank 1**. Agreement and abstention are outside these
denominators. Start with spurious additions and lost reference matches,
or switch **Show overrides** to **All audited overrides**.

With the fictional fixture, Choice adds two reference-present matches
across **2 present cells** and adds one spurious match on **case-04**
across **7 absent cells** over the three overrides. The watched list
is separate from the glossary used to choose a candidate. No selection
changes. Additions and removals are counted separately, even if one
wrong phrase replaces another and total edit counts tie. An utterance ×
phrase is one cell, not a word, occurrence, or severity rating. Zero
override cases produce zero denominators and no rows, not a perfect rate.
There is no phrase text or transcript in the output; IDs and hashes
may still need to stay private.

## Check the replay basis before comparing experiments

Add `--replay-basis` to the `choice_compare` command above (or to the
[direct completed-cases command](../../docs/choice-capture-batch.md#review-completed-cases-without-writing-replay-archives)).
Read the `jev-choice-replay-basis/v1` JSON directly, not in the viewer.
It wraps the unchanged comparison and separately fingerprints the
validated observations and full recorded responses. For example, an
acoustic score change can turn a selection into an abstention even if the
saved decoder export, references, glossary, and response are unchanged.
The observation fingerprint changes in that case; the response one does not.

Each SHA-256 starts with its domain identifier (`jev-choice-observations/v1`
or `jev-choice-responses/v1`) and LF. It then hashes one compact ASCII JSON
pair per case, `[utterance_id, value]` followed by LF, sorted by case ID.
JSON object keys are sorted, while arrays preserve order. Input formatting
and JSONL row order do not change these two fingerprints; the existing raw
replay SHA still tracks exact bytes. The observation includes context and
ordered candidate IDs, text and integer scores; the response includes all
recorded fields, even metadata such as latency. Non-finite values are refused.

Matching hashes do not establish source identity, privacy, or that a
provider ran. To isolate policy effects, hold the scoring and guard
implementation/version fixed separately and explicitly compare the same
selection population or the same whole-cohort fallback policy. These
digests can correlate related inputs; do not share them automatically.

## Compare two recorded reply sets

Use one saved export, reference file and glossary with two replay JSONL
files. A and B must have the same validated observations, including case
IDs, context, ordered candidates and caller acoustic scores. The command
runs both through the same current local guard and scorer. It does not
accept precomputed reports or call Jev.

Try the existing fictional replay as A. Make B by changing only the
recorded response for **case-04** to an explicit abstention:

```sh
out="$(mktemp -d)"
python -S - "$out/b.jsonl" <<'PY'
import json
import sys
from pathlib import Path

source = Path("examples/glossary/recorded-choice-replays.jsonl")
with open(sys.argv[1], "x", encoding="utf-8") as target:
    for line in source.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row["utterance_id"] == "case-04":
            row["choice_response"] = {
                "ok": True, "answers": {"context_fit": {"type": "choice", "choice": "abstain"}}
            }
        target.write(json.dumps(row) + "\n")
PY
python -S -m jev_mcp.choice_ab --nemo examples/glossary/counterfactual-nemo.jsonl --references examples/glossary/counterfactual-references.jsonl --glossary examples/glossary/counterfactual-matched.json --a-replays examples/glossary/recorded-choice-replays.jsonl --b-replays "$out/b.jsonl"
```

Both select three cases in common and score **0 edits / 9 words** there.
Only A selects case-04. With the same rank-1 fallback on each arm, A
has **4 edits / 24 words** and B has **3 / 24**. The CLI-only report
separates both-selected, A-only, B-only and neither, and counts which arm
has fewer edits or ties in each evaluated population. With no common
selections, the common-selected WERs are `null`, not zero. The full-cohort
metric is a simulation with acoustic top-1 for abstentions, not an
assumed production fallback. Glossary WER is a separate shared baseline.

The counts-only report contains no case IDs or source paths. The hashes
fingerprint supplied inputs; they can correlate datasets and do not
authenticate replies or prove which system sent them. The fictional
change demonstrates reporting, not accuracy or causal policy evidence.

### Separate saved failures from policy abstentions

Add `--reply-coverage` to a Choice A/B command when equal fallback metrics
might hide a difference in the replies you captured. For example, use the
same A as above and create a different B by changing only case-08's old
`{"ok": false}` marker to a fictional completed application failure:

```sh
out="$(mktemp -d)"
python -B -S - "$out/b.jsonl" <<'PYCODE'
import json
import sys
from pathlib import Path

source = Path("examples/glossary/recorded-choice-replays.jsonl")
with open(sys.argv[1], "x", encoding="utf-8") as target:
    for line in source.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row["utterance_id"] == "case-08":
            row["choice_response"] = {"ok": False, "error": "Fictional application failure"}
        target.write(json.dumps(row) + "\n")
PYCODE
python -B -S -m jev_mcp.choice_ab --nemo examples/glossary/counterfactual-nemo.jsonl --references examples/glossary/counterfactual-references.jsonl --glossary examples/glossary/counterfactual-matched.json --a-replays examples/glossary/recorded-choice-replays.jsonl --b-replays "$out/b.jsonl" --reply-coverage
```

Both arms still score **4 edits / 24 words** with rank-1 fallback. In the
optional report, A has one `legacy_no_usable_reply` and B has one
`completed_application_failure`. Both are separate from explicit Choice
abstention, weak context, the acoustic guard, and an actual selection.
The six categories partition the same exact archived cases per arm. A
missing replay row still invalidates the comparison, and a legacy marker is
not evidence of a timeout or even of a completed application response.

`jev-choice-ab-reply-coverage/v1` wraps the unchanged A/B report and adds
these counts only: no case IDs, raw errors, or reply text. This is archive
evidence, not an uptime measurement, policy-purity guarantee, or provider
attestation. Keep fingerprints and small-cell counts local when needed.

### Gate a change in override behavior

The aggregate report is for comparing errors. To check whether specific
cases move into an override, export both arms for
[Decision Delta](https://github.com/blakestone-x/decision-delta/tree/cfaa1201118de58674b90f8be4c566959856c15b).
Use the same unchanged files and the temporary B reply set from the
example above. Each invocation validates **both** arms before writing
any rows. The two invocations do not bind the exports to each other; use
unchanged copies of all inputs for both. The opt-in output contains only stable case IDs and labels:
`keep_acoustic` (selected the acoustic top pick), `override_acoustic`
(selected a different saved pick), or `hold` (no selection, regardless
of why). An application failure must have a nonblank `error` and no
`answers`. Direct replay still accepts the exact historical placeholder
`{"ok":false}` as a hold with no usable reply, not a completed failure.
New captures require a completed reply and do not accept this placeholder.
A hold is not a fallback: the separate aggregate simulation
uses acoustic top-1 for abstentions. IDs can be sensitive; keep
nonfictional exports private. The default report still omits IDs.

In Bash, set `DELTA` to your local Decision Delta checkout and run:

```bash
(
  set -eu
  for arm in a b; do
    python -B -S -m jev_mcp.choice_ab --nemo examples/glossary/counterfactual-nemo.jsonl \
      --references examples/glossary/counterfactual-references.jsonl \
      --glossary examples/glossary/counterfactual-matched.json \
      --a-replays examples/glossary/recorded-choice-replays.jsonl --b-replays "$out/b.jsonl" \
      --decision-delta-arm "$arm" > "$out/arm-$arm.jsonl"
  done

  # Treat B as the baseline. Proposed A adds an override for case-04.
  python -B -S "${DELTA:?path to Decision Delta}/decision_delta.py" "$out/arm-b.jsonl" "$out/arm-a.jsonl" \
    --deny hold override_acoustic --counts-only --json
)
```

Decision Delta exits **1** with one blocked transition and seven unchanged
cases. Swapping the last command's two input files exits **0**: the same
rule permits moving from override to hold. This checks directional policy,
not whether a changed transcript is correct or whether observed results
would generalize. Neither CLI runs a model or approves a release.

### Catch a different pick behind the same override

For a single comparison, use `--decision-delta-pair` instead of exporting
each arm separately. One invocation validates both arms and writes one
JSONL row per case: `id`, `baseline` (A) and `candidate` (B). Pick the
label you want to gate:

- `action`: the same `keep_acoustic`, `override_acoustic` or `hold` as
  `--decision-delta-arm`.
- `candidate`: the selected rank ID (`h1` through `h8`) or `hold`.
- `reason`: the local decision reason. Where action and candidate both
  say `hold`, this can distinguish `context_abstains` from `invalid_choice`.
  A legacy missing reply and a completed application failure both yield
  `invalid_choice`; use `--reply-coverage` separately for their counts.

From the Jev repo root with [Decision Delta](https://github.com/blakestone-x/decision-delta/tree/14711942b1990cb6b6d1437770baf2be7a2511e1)
checked out at `../decision-delta`, try the first two modes in Bash. Keep the
inputs fixed across runs. This creates a temporary B with only case-01's
recorded pick and its two probabilities swapped.

```bash
(
  set -eu
  g=examples/glossary
  out="$(mktemp -d)"
  python -B -S - "$g/recorded-choice-replays.jsonl" "$out/b.jsonl" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as source, open(sys.argv[2], "x", encoding="utf-8") as target:
    for line in source:
        row = json.loads(line)
        if row["utterance_id"] == "case-01":
            answer = row["choice_response"]["answers"]["context_fit"]
            answer["choice"] = "h3"
            p = answer["probabilities"]
            p["h2"], p["h3"] = p["h3"], p["h2"]
            line = json.dumps(row) + "\n"
        target.write(line)
PY
  for mode in action candidate; do
    python -B -S -m jev_mcp.choice_ab --nemo "$g/counterfactual-nemo.jsonl" \
      --references "$g/counterfactual-references.jsonl" --glossary "$g/counterfactual-matched.json" \
      --a-replays "$g/recorded-choice-replays.jsonl" --b-replays "$out/b.jsonl" \
      --decision-delta-pair "$mode" > "$out/$mode.jsonl"
    python -B -S ../decision-delta/decision_delta.py --paired "$out/$mode.jsonl" \
      --max-changed 0 --counts-only --json
  done
)
```

**Action passes (exit 0):** all eight labels match because case-01 still
overrides the acoustic pick. **Candidate fails (exit 1, intentional):**
`h2` → `h3` exceeds the zero-change budget. Seven labels match.

Ranks refer to the fixed candidate list, not transcript identity or
correctness. The two sides share
IDs by construction; use an independently reviewed `--cases` list in
Decision Delta to catch shared omissions. Paired files contain IDs even
with counts-only reporting. Keep them private. Neither gate releases work.
