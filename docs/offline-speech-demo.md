# Try Jev's speech tools offline

This walkthrough checks whether context would change a choice, whether a
saved list contained a better candidate, and how two lists compare on the
same cases. The examples are fictional and separate. You won't need
audio, a model, an API key, an MCP client, or any Python packages.

[Run the separate exact-phrase glossary baseline](../examples/glossary/README.md)
to see when vocabulary changes help, hurt or leave the word error count unchanged.
Then [compare two vocabularies on the same saved candidates](../examples/glossary/counterfactual.md)
to see how equal totals can hide different regressions.

Use a local checkout of the current default branch and run from its root.
The README's server install is not needed; these demos run from the source checkout.
The commands use Python 3.10+ (`python` or `python3`). In sections 1–2,
use unused output filenames and a shell that redirects in UTF-8 (for
example, PowerShell 7+, not Windows PowerShell 5). Section 3 saves UTF-8
directly, independent of shell redirection. If you're reading on GitHub,
open the linked HTML file, choose **Download raw file**, then open the saved file in your browser.

## 1. Replay a close call, then make the guard stop it

```sh
python -m jev_mcp.nbest examples/nbest/close.json > close-receipt.json
```

The fictional decoder prefers `h1` (“Ursula Major”). The supplied Jev Choice
answer prefers the existing `h2` (“Ursa Major”). The score gap is 350 on the
fixture's ranking scale, so the policy recommends `h2` and exits **0**.

```sh
python -m jev_mcp.nbest examples/nbest/guarded.json > guarded-receipt.json
```

Here the supplied Choice answer still prefers `h2`, but the decoder gap is
1,400. The policy writes a valid **abstained** receipt with reason
`acoustic_guard` and exits **1**. This is expected: exit 1 is not a broken
export.

Open [the receipt inspector](../examples/nbest/inspector.html) directly in
your browser. Pick each JSON file under **Or import a local UTF-8 JSON
file**. Compare **Selected candidate**, **Acoustic first pick**, and
**Context choice**. In the guarded receipt there is no selected ID. The
inspector also has built-in examples if you want to skip the CLI.

**What ran?** The CLI applied the guard to synthetic, recorded Choice
answers. The browser only displayed the receipts. It did not rerun the
guard or send anything to Jev. The 800-point limit is an example threshold,
not a calibrated decoder confidence.

## 2. Check whether a better candidate was in the saved list

Use a separate fictional NeMo beam manifest and its separate reference
file. This measures the list, not Jev.

```sh
python -m jev_mcp.nemo_beams examples/nemo/beams.jsonl --references examples/nemo/references.jsonl > nemo-baseline.json
```

Open [the baseline evidence viewer](../examples/nemo/evidence.html). Under
**Open a baseline report**, use the **Open a local report** file picker to
choose `nemo-baseline.json`. The built-in demo displays the same report.
Check three things:

- **Acoustic top-1:** 2 edits over 5 reference words (40%).
- **Best in saved list:** 1 edit over those same 5 words (20%).
- **Triage:** **Better beam available** finds `bird-01`; **Errors remain**
  finds `light-02`. Open a row to see its counts.

The best-in-list baseline uses the reviewed reference to pick the
lowest-error candidate after the fact. It is not a Jev recommendation or
a live accuracy result. The CLI leaves raw NeMo rank and scores alone and
does not turn them into an acoustic gap. The browser does not re-score the
text or verify the reported file hashes.

## 3. Compare two decoders on the same cases

Open [the paired evidence viewer](../examples/paired/evidence.html). The
fictional example has **2 first-pick edits over 6 words (33.33%)** for each
decoder. The paired rows show what that tie hides: each decoder made fewer
first-pick edits on one case, and they tied on the third. Try the filters
and open a row to see each list's saved candidate count and edit counts.

To replay the embedded demo from the command line, use `--output` with a
new filename. It writes UTF-8 JSON and won't replace an existing file:

```sh
python -S -m jev_mcp.decoder_compare --nemo examples/paired/nemo.jsonl --moonshine examples/paired/moonshine.jsonl --references examples/paired/references.jsonl --output paired-baseline.json
```

Choose that counts-only JSON with **Open local report**. Beam exports and
reference files do not open here. The CLI did the comparison; the browser
only checks and displays the report. Real reports can contain identifying
IDs and source hashes even without transcripts. Keep them local.

Select **Try held-out rehearsal** in the same viewer to inspect a
built-in report scored on only two held-out fictional cases. To reproduce
the report and try a refused duplicate clip, follow
[the two-split command](../RECIPES.md#rehearse-the-two-split-workflow-offline).
The browser displays saved results; it does not check the split or run a decoder.

## Which file opens where?

| Output | Where to read it |
| --- | --- |
| Single Choice replay receipt (`jev-nbest/v1`) | Receipt inspector. Use the generated receipt, not the input replay fixture of the same schema family. |
| Choice corpus evaluation | CLI JSON only; no viewer accepts it. |
| NeMo rank packet without `--references` (`jev-nemo-beams/v1`) | CLI JSON only. It contains hypothesis text, so keep it local if sensitive. |
| NeMo baseline report with `--references` (`jev-nemo-baseline/v1`) | Baseline evidence viewer. It has counts and IDs, not hypothesis or reference text. |
| Paired report (`jev-decoder-compare/v1`) | Paired evidence viewer. It opens the command's report, not the two beam files or the reference file. |

## Build a portable completed-Choice example

From the source checkout, choose a new filename:

```sh
python -S -m examples.choice_capture_showcase --output jev-completed-showcase.html
```

Open the generated HTML in a browser, even away from the checkout and
without network access. It opens the two fictional completed cases
immediately: **cue-01** selects rank 2 with **0 edits over 4 words**;
**cue-02** is a completed application failure and remains an abstention.
Only the counts report is attached to the offline viewer. No API call
or model run occurs; the inputs are handwritten. This example accepts
no external inputs and does not overwrite an existing output.

The runner uses the same preparation and comparison code as the
[explicit completed-cases workflow](choice-capture-batch.md#review-completed-cases-without-writing-replay-archives).
It briefly stages the checked-in fictional inputs and prepared arguments
in a temporary directory, then removes that directory on normal exit.
It never writes a raw replay archive or embeds one in the HTML.

## What to try next

- [Capture one already-returned Choice locally](choice-capture.md), then
  open its fictional counts-only comparison in the evidence viewer.

- [Generate a matched binding and comparison](../RECIPES.md#run-one-matched-paired-evidence-demo)
  from one fictional WAV and export cohort, with a separate reference file.

- [Verify paired WAV input bytes](../RECIPES.md#verify-paired-wav-input-bytes-locally)
  locally before comparing stored decoder outputs. It does not attest decoder use.

- [Compare stored NeMo and Moonshine results](../RECIPES.md#compare-nemo-and-moonshine-on-one-exact-cohort)
  on one exact synthetic cohort, with paired results even when aggregate WER ties.

- [Read a stored Moonshine export](../RECIPES.md#inspect-already-exported-moonshine-sequences)
  if you already have per-utterance beam scores; this has a separate CLI format.

- [Evaluate recorded recommendations](../RECIPES.md#measure-a-replay-corpus-without-mistaking-abstention-for-accuracy)
  when you want paired word-error counts, coverage, and the cost of abstaining.
- [Connect the adapter to `jev_ask`](../RECIPES.md#review-an-acoustic-n-best-list)
  only if you already have an authorized provider setup and want a live
  Choice answer. That call sends hypotheses and context to the provider;
  nothing in this walkthrough does.
