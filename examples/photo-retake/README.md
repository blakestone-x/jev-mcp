# Fictional photo-retake evidence replay

This example models a local evidence handoff, not image inspection. Every
input ID and verdict is fictional. There are no photos, uploads, models,
provider calls, credentials, network requests, image-safety findings, or
equipment-identity claims.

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

## Future Choice boundary (not implemented here)

A future adapter could map validated Choice selections `usable`, `retake`,
and `inaccessible_text` to the three recorded verdicts. It would have to
bind the response to the same slot, attempt, rubric, and asset; only a reply
for the current bound attempt can affect the slot. An abstention or a
transport failure is not an authoritative verdict and leaves the current
attempt pending. This fixture neither calls Choice nor describes visual or
safety accuracy.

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
