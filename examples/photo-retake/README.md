# Fictional photo-retake evidence replay

The base example models a local evidence handoff, not image inspection. Every
input ID and verdict is fictional. There are no photos, uploads, models,
provider calls, credentials, network requests, image-safety findings, or
equipment-identity claims.

**Review it without Python:** On GitHub, open the
[checked-in comparison](fictional-comparison.html), choose **Download raw file**,
then open the saved HTML locally. Choose **Inspect event 6** to see the old reply
and active attempt side by side. From a local checkout, open the HTML file directly.
This static example shows a difference in readiness, not image quality or approval.

From the repository root, using Python 3.10+:

```sh
python3 -S examples/photo-retake/replay.py examples/photo-retake/fictional.json
python3 -m unittest discover -s examples/photo-retake
```

The checked-in `fictional-result.json` is the exact stdout of that command.
A valid replay exits 0 even when the required slots are not all marked ready;
this is not an approval gate. Invalid or conflicting fixture evidence exits 2
with a diagnostic and no partial JSON.

## What this fixture shows

- An accepted overview clears only its own required slot.
- Label attempt A needs a retake. Capturing B supersedes A and leaves B queued.
  A late fictional “usable” verdict for A is visible in the trace but never
  clears B. Repeating that exact reply ID and binding has no effect.
- B times out and remains pending. There is no fabricated verdict.
- The serial slot has inaccessible text. Its opaque draft asset remains the
  current asset, and the slot requires human review.

The reducer is the sole authority for the exported current states, counts and
`ready` field. A viewer should display the exported result, not replay its
trace or derive a different status. `ready` means every required current
attempt received a fictional usable verdict in this replay, nothing more.

## Contract

`jev-photo-retake-events/v1` requires `source: "fictional"`, one fixed rubric
identifier, a distinct nonempty list of required slot IDs, and events in
local arrival order. Captures, replies and timeouts identify an immutable
slot, attempt, rubric and opaque asset; a reply also has a unique reply ID
and one of `usable`, `retake`, or `inaccessible_text`. No paths, image bytes
or free-text payload are accepted. Run scope is at most 8 slots, 256 events,
and 128 KiB. A rubric change requires a different fixture/run.

A capture selects a new current attempt for that slot. A reply for a
known superseded attempt is recorded as stale without modifying current
state. Changed evidence for an existing reply ID, or conflicting verdicts
on a current attempt, rejects the replay. An exact duplicate may add an
audit observation but does not change counts or status. A timeout alone
does not decide the current attempt; a later valid reply for the same
current attempt can still resolve it. Replaying the saved local JSON
reconstructs the same display state; no additional persistence is implied.

## Exercise the image and Choice wire contract offline

With TypeSafe SDK **0.7.6** already installed, run:

```sh
python3 examples/photo-retake/mock_image_choice.py
```

This separate command feeds generated 280 × 280 PNG swatches and a typed
closed Choice through the real SDK and an in-memory HTTP transport.
It accepts no caller files, uses a synthetic key and a reserved fake host,
and blocks socket operations. Following the [official image contract](https://docs.typesafe.ai/images),
it sends the explicit `jev-1.16.0` model and opt-in header to the **mock**
and checks what the SDK serialized, including the referenced image part.
No images, keys, raw replies or HTTP details enter the output receipt.

The responses are scripted independently of the pixels. Requests use the
capture's own slot, attempt, rubric and asset, and the same reducer handles
their recorded arrival order. The late usable response for label A stays
stale; the typed abstention on label B is not a verdict, so B remains
pending with the scripted timeout. The receipt is byte-identical to the
base replay. This exercises serialization and handoff binding, not
recognition, provider acceptance, model accuracy, or equipment safety.
The preview opt-in is not enabled in the Jev MCP server.

For a cold replay, invoke the script in a fresh Python process and compare its
stdout with the golden result (a POSIX example):

```sh
out=$(mktemp)
python3 -S examples/photo-retake/replay.py examples/photo-retake/fictional.json > "$out"
cmp "$out" examples/photo-retake/fictional-result.json
```

## Open the showcase offline

In Bash, replay and render in one command, then open the resulting HTML file locally:

```bash
(set -o pipefail
 python3 -S examples/photo-retake/replay.py examples/photo-retake/fictional.json |
   python3 -S examples/photo-retake/render.py > retake-showcase.html)
```

Open the file only if the command succeeds. If replay fails, the renderer
rejects the empty input and writes no HTML. Alternatively pass
`examples/photo-retake/fictional-result.json` as an argument to `render.py`. The page contains no JavaScript, remote fonts, images, or network
dependencies. Its header, slot cards, counts, and ordered history present the
reducer's exported fields. A receipt is not authenticated merely because it
fits the display contract.

## Compare the release gate with a slot-only baseline

```sh
python3 -S examples/photo-retake/compare.py examples/photo-retake/fictional.json
```

The diagnostic runs the **same bounded, ordered fictional events** through
the existing gate and a deliberately permissive comparison: the latest
unique completed reply changes readiness by slot, without checking which
attempt is current. Both clear their slot on capture; duplicate replies
and timeouts supply no new verdict. Invalid or conflicting evidence is
rejected before any differential report is emitted. This is not an
alternate release policy to use in production.

In the checked-in example, **event 6** makes the slot-only baseline mark
label ready using a reply for **label-a**, while the bound gate holds the
current **label-b**. The duplicate and timeout do not create another
unsupported ready event. The discrepancy persists for **5 event frames**,
but both runs still finish unready overall. This is why a final ready
flag alone misses an unsupported slot release. Event frames are snapshots
after input events, not elapsed time. The withheld-ready list covers the
opposite divergence, where only the bound gate considers a slot ready.

“Unsupported” means baseline-only readiness relative to the fixture gate,
not a judgment about any photo, visual quality, or equipment safety.

The checked-in `fictional-comparison.html` is generated directly from this
fixture through the comparison CLI and the renderer. To reproduce it, run
the following from the repository root (use a new filename; shell redirection
can overwrite it):

```sh
python3 -S examples/photo-retake/compare.py examples/photo-retake/fictional.json |
  python3 -S examples/photo-retake/render.py --differential > retake-comparison.html
```

Use a shell that preserves UTF-8 bytes (for example, bash or Command
Prompt with `python` in place of `python3`, with the pipe on one line).
Open `retake-comparison.html` locally and follow **Inspect event 6**. In Bash,
`cmp retake-comparison.html examples/photo-retake/fictional-comparison.html`
checks byte-for-byte parity with the checked-in page.
The page separates the reply's original attempt from the active attempt,
new discrepancies from persistent ones, and slot readiness from whole-run
readiness. It validates and displays the comparison receipt; it does not
replay the events or certify the receipt's origin. It needs no browser
scripts, network, or SDK. The original single-run renderer still works
without `--differential`.
