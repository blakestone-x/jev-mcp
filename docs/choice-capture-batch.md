# Assemble saved Choice captures for one comparison

[Capture](choice-capture.md) writes one case at a time, but a cohort
comparison requires exactly one replay for every case. Use an explicit
manifest to join those saved rows without hand-concatenating raw JSONL.
Assembly does not call Jev or choose, score, or omit cases.

## Try two fictional cases locally

From a local checkout's root, run on Python 3.10+ in a fresh private
temporary directory. In PowerShell 7+, set `$out` to that directory
instead of running the first line. These are handwritten fixtures, not
provider results.

```sh
out="$(mktemp -d)"
python -S -m jev_mcp.choice_capture --utterance-id cue-01 --observation examples/choice-capture/observation.json --choice-response examples/choice-capture/application-response.json --output "$out/cue-01-replay.jsonl" --allow-raw-text
python -S -m jev_mcp.choice_capture --utterance-id cue-02 --observation examples/choice-capture/batch-observation.json --choice-response examples/choice-capture/batch-application-response.json --output "$out/cue-02-replay.jsonl" --allow-raw-text
cp examples/choice-capture/batch-manifest.json "$out/assembly.json"
python -S -m jev_mcp.choice_assemble --manifest "$out/assembly.json" --output "$out/cohort-replay.jsonl" --allow-raw-text
python -S -m jev_mcp.choice_compare --nemo examples/choice-capture/batch-nemo.jsonl --references examples/choice-capture/batch-references.jsonl --glossary examples/choice-capture/glossary.json --choice-replays "$out/cohort-replay.jsonl" > "$out/cohort-report.json"
echo "$out/cohort-report.json"
```

Open the [evidence viewer](../examples/glossary/counterfactual.html).
From GitHub, choose **Download raw file** first, then open the saved HTML.
Use **Open local report** for `cohort-report.json`, not the raw JSONL.
Expected results for these fixtures:

- **cue-01:** the recorded Choice selects rank 2, with **0 edits over 4 words**.
- **cue-02:** a completed application failure is kept as an abstention,
  not dropped or made into a first-pick fallback.
- The report shows **1 selected case of 2**. All three selected-only figures
  use the same **4 words**; the full-cohort baselines cover **8 words**.
  This checks the workflow, not a model's performance.

For your own run, use trusted local captures with one LF-terminated UTF-8
row each. The manifest lists lowercase `.jsonl` basenames, not paths or
globs, in assembly order. Keep the captures next to the manifest. Keep the manifest and the
raw replay in private local storage outside the checkout. Explicit
`--allow-raw-text` is required again because the combined replay still
contains unredacted inputs and responses. Delete raw copies when they
are no longer needed.

Assembly refuses duplicate case IDs, invalid captures or an existing
destination. There is no partial result on input validation failure.
Use a new output name; if a write fails after creation, do not use the
possibly incomplete file. The comparison still checks exact case IDs
and saved candidate order before producing a report.

## Review completed cases without writing replay archives

When you only need the counts, pass an explicit completed-case manifest
instead of `--choice-replays`. Each entry names one case, its local
observation, the **original** prepared arguments and the completed
application response. Input files must be bounded regular JSON files
(not symlink leaves), named by portable lowercase basenames and located
beside the manifest. The original files still contain raw text; keep
them in a trusted private directory.

Try this with the same handwritten fixtures. The first two Python
commands prepare arguments for the demo only; for real captures keep
the original arguments rather than recreating them after the call.

```sh
out="$(mktemp -d)"
for artifact in completed-manifest observation application-response batch-observation batch-application-response; do
  cp "examples/choice-capture/$artifact.json" "$out/"
done
python -S -m jev_mcp.choice_prepare --observation "$out/observation.json" --output "$out/arguments.json" --allow-raw-text
python -S -m jev_mcp.choice_prepare --observation "$out/batch-observation.json" --output "$out/batch-arguments.json" --allow-raw-text
python -S -m jev_mcp.choice_compare --nemo examples/choice-capture/batch-nemo.jsonl --references examples/choice-capture/batch-references.jsonl --glossary examples/choice-capture/glossary.json --completed-cases "$out/completed-manifest.json"
```

The last command emits only the usual counts-only report. It does not
create raw replay files, call a provider, change inputs, drop cases or
impute a response. It checks prepared-argument agreement and applies
the same capture and cohort validation. The replay digest identifies
the canonical rows in manifest order, not an on-disk replay or a real
call. It does not authenticate artifact origin, associate a response
with an actual request, or detect changed acoustic scores in arguments
that never carried those scores. IDs and digests may still be sensitive.
