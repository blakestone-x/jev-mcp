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
