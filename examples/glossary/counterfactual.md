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
