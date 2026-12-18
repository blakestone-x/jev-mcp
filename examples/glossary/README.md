# Try the exact glossary baseline offline

Open [evidence.html](evidence.html) in a browser. If you are on GitHub, use
**Download raw file** first. The built-in report uses handwritten examples,
not captured model runs. Both first-pick and glossary totals are **5 edits
over 21 words**. Open **case-01** for the fix, **case-02** for the regression,
and **case-03** for a change that ties. The first pick was kept on four
cases, including **case-04**, where no candidate matched the glossary.

In a multi-word glossary phrase, tokens must be separated by whitespace:
`amber valve` can match `amber valve.` but not `amber-valve`.
Even the best candidate in a saved list can still make an error; the
oracle says nothing about what another decoder might produce.

From the repository root, regenerate that report with Python 3.10+ and
choose the resulting JSON under **Open local report**. Use an unused output
filename: shell redirection replaces any existing file at that path.

```sh
python -S -m jev_mcp.glossary_eval --nemo examples/glossary/nemo.jsonl --references examples/glossary/references.jsonl --glossary examples/glossary/glossary.json > glossary-report.json
```

The CLI selects and scores; the browser only checks and displays the
recorded report. No packages, audio, model, API key, or network are needed.
Imported case IDs are shown on screen. Use deidentified IDs before sharing
and keep private reports local.

Next: [Compare two vocabularies on the same saved candidates](counterfactual.md).
