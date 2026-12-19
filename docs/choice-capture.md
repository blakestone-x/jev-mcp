# Save a Choice replay locally

`choice_capture` packages one result your application already received.
It never calls Jev, reenacts the request, or turns on logging. The
original provider call is separate and must already be authorized.

## Try it without a provider

From a local checkout's root, use Python 3.10+ and a fresh private
temporary directory outside the checkout. The example reuses the fictional planetarium cue from the speech walkthrough.
Its observation and response were written by hand, not captured from a model.

```sh
out="$(mktemp -d)"
python -S -m jev_mcp.choice_prepare --observation examples/choice-capture/observation.json --output "$out/jev-ask-arguments.json" --allow-raw-text
python -S -m jev_mcp.choice_capture --utterance-id cue-01 --observation examples/choice-capture/observation.json --choice-response examples/choice-capture/application-response.json --prepared-request "$out/jev-ask-arguments.json" --output "$out/cue-01-replay.jsonl" --allow-raw-text
python -S -m jev_mcp.choice_compare --nemo examples/choice-capture/nemo.jsonl --references examples/choice-capture/references.jsonl --glossary examples/choice-capture/glossary.json --choice-replays "$out/cue-01-replay.jsonl" > "$out/cue-01-report.json"
echo "$out/cue-01-report.json"
```

In PowerShell 7+, set `$out` to a new private temporary directory instead
of running the first line. Capture is quiet on success and writes one
UTF-8 JSONL row. It preserves JSON values, not input whitespace. The
comparison writes a counts-only report; don't reuse the same directory
without choosing an unused report filename. Open the
[offline evidence viewer](../examples/glossary/counterfactual.html) and choose `cue-01-report.json` with **Open local report**. From GitHub,
use **Download raw file** first. On **cue-01**, the recorded Choice selects
rank 2 with **0 edits over 4 words**; rank 1 and the intentionally unrelated
glossary each have **1 edit over 4 words**. The demo measures the replay
mechanics, not model accuracy. Do not open the raw replay in the viewer.

## Prepare matching tool arguments without using Python in the caller

If your MCP caller accepts JSON arguments, generate them from the same
local observation you will retain for capture, rather than copying
candidate IDs or text by hand. The first Python command above creates
that arguments file without sending anything.

The file is the `state` and `questions` arguments for the existing
`jev_ask` tool, not a tool envelope or a result. The command does not
invoke the tool. It uses the same request builder as the Python adapter,
requires ordered `h1` through `hK` with nonincreasing caller scores for
later replay, and does not put acoustic scores into the request. It checks
the observation, not that any future return will meet the replay policy.

The file contains raw context and candidate text; keep it private and
outside the checkout. Explicit opt-in is required. Preparation writes
UTF-8 JSON only to a new file; stdout stays empty. It requests owner-only
permissions on POSIX, but does not restrict Windows ACLs, so use a private
local directory. A failed write after creation can leave an incomplete
file. To stay offline, use the fictional completed application response
above. Sending these arguments using a separately authorized MCP client
would send the text to its configured provider.

At capture, `--prepared-request` compares the original arguments file
with the request that the current observation would produce. A change
to the context, candidate text or ID-to-text assignment refuses capture
before creating the archive. JSON whitespace and object member order may
differ. Keep the original arguments instead of regenerating them from
a potentially edited observation.

The check does not detect changes to acoustic scores, which are not
part of the request. It cannot tell whether the supplied response came
from those arguments or whether anything was sent. Save the original
observation and pair it with the response from the same call. Omit
`--prepared-request` if your caller did not save arguments. The original
capture behavior and existing replay files remain unchanged.

## What your caller must save

- Keep the exact `jev-nbest/v1` observation used to build the original
  request, including its candidate IDs, text, order and scores. For a
  cohort comparison those candidates must also match the saved decoder
  list exactly, with one replay per case. Do not rebuild scores or reorder
  candidates to make a replay pass.
- Save the **completed application response** consumed by
  `Observation.decide`: the object with top-level `ok` and, on success,
  `answers`. For the Python MCP client this is
  `call.structured_content`, not the outer MCP/JSON-RPC tool result
  containing `content`, `structuredContent` or `isError`.
- Explicitly opt in with `--allow-raw-text`. The new JSONL file contains
  context, candidate text, scores and the response, without redaction.
  Save raw input copies only when you opt in, in private local storage
  outside your checkout. Delete raw copies and replays when no longer
  needed. Capture never appends to or overwrites an existing destination. On POSIX it requests owner-only
  file permissions where enforceable; this is not a privacy guarantee on
  other systems or shared storage. Use trusted local input files, not
  remote or untrusted directories. Each input and replay row has a 16 KiB
  limit (not counting the row's final newline).

A completed application failure (`ok: false`, a nonblank `error`, and no
`answers`) can be saved; the replay treats it as an abstention. A transport
timeout with no application result cannot be saved. Do not fabricate
a response. Capture does not authenticate either input.
An application response can report success yet lack the complete support
needed by the stricter replay. Capture rejects it rather than inventing
confidence or probabilities. A missing opt-in, invalid input or used
destination exits **2**, with a short error on stderr and no replay on
stdout. Input validation happens before creating the destination. A
write failure after creation may leave an incomplete file. Don't use that
output; check and remove it if present, then retry
with a new filename. Capture does not guarantee an atomic or durable write.

Next: [Assemble multiple saved captures into one cohort](choice-capture-batch.md).
