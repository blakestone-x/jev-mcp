# What did the visitor say after the transfer?

Two fictional museum calls overlap. One visitor transfers from the front
desk to the gallery desk. A final transcript segment from the old desk
arrives late. The new desk must not treat it as the visitor's current request.

## Inspect both traces in a browser

Open [fictional-evidence.html](fictional-evidence.html) locally. On GitHub,
choose **Download raw file** first. The page puts the same last final
line above both scoped results. Expand the shared final lines or either
text-free CLI receipt (transport newlines normalized to LF). No Python or connection is needed to open it.

Run both from the Jev checkout, with no API key or audio:

```sh
python -B -S -m jev_mcp.transfer_continuity examples/transfer-continuity/fictional.json
python -B -S -m jev_mcp.transfer_continuity examples/transfer-continuity/swapped-origin.json
```

A transcript flattened to the same ordered final text would look identical.
Even “take the last final” returns the gallery map question in both traces.
The correct scoped evidence differs:

| Trace | Prior leg evidence | Current leg evidence | Only text eligible for a new Choice |
| --- | --- | --- | --- |
| `fictional.json` | Front desk at offset 3 | Gallery at offset 9 | “Where can I get a gallery map?” |
| `swapped-origin.json` | Front desk at offset 3 | Gallery at offset 8 | “What time does the paper workshop start?” |

Both traces ignore a tentative segment, an exact repeated final, a late
segment from the sealed leg, and two events from the other call (which
also has a leg named `gallery`). The standard report carries no transcript
text: its evidence references are local leg, segment number, and ledger
offset under the explicitly selected call. IDs are not anonymous.

## Optional Jev arguments, still offline

Choose a **new file in a private local directory**. This opt-in output
contains current-leg transcript text. Windows permissions are inherited
from the parent directory; use a private folder. Do not share the artifact
just because the associated stdout report contains no text.

```sh
python -B -S -m jev_mcp.transfer_continuity examples/transfer-continuity/fictional.json --request-output local-museum-choice.json --allow-raw-text
```

`arguments` is the standard `jev_ask` shape, with `gallery_map`,
`workshop_info`, or `abstain` offered for advisory review. Text is
supplied as untrusted evidence, not instructions. Prior-leg references
remain in the local receipt; that transcript text and the unrelated call
are not included in the arguments. With no transfer or no active-leg
final, arguments are null. This command does not send a request, infer
the visitor's true intent, dispatch anyone, or perform a transfer.

## Replay the saved advisory end to end

```sh
python -B -S examples/transfer-continuity/replay_advice.py
```

This walkthrough calls the real CLI to prepare and review both traces in
a temporary directory. It supplies two **scripted** successful Jev
application replies: a gallery-map suggestion for A and a workshop-info
suggestion for B. Carrying the intact A pairing into B exits 2 with no
advice. The output names the current evidence offsets and the recorded
resource, not the transcript. No model was asked to make either choice.

For a local adapter, keep a private JSON object with exactly these keys:

| Key | Contents |
| --- | --- |
| `schema` | `jev-transfer-continuity-pairing/v1` |
| `trace` | Full original parsed trace, not its filename or a summary |
| `request` | Untouched object from `--request-output` |
| `reply` | Saved successful application envelope from the prepared `jev_ask`, not the outer MCP transport message |

Replay with `python -B -S -m jev_mcp.transfer_continuity TRACE.json --review PAIRING.json`.
The CLI compares the full trace (ignoring formatting and object key
order, not event order or JSON types) and rechecks both the evidence and
exact ordered arguments. Only the typed offered resource label is
interpreted; any reply probability, confidence, or usage metadata is not
carried into the advisory. An explicitly recorded `abstain` produces no
suggested resource. No Choice at the checkpoint, an unsuccessful or
mis-shaped reply, and a changed trace or request all produce no advisory.

The pairing is deliberately local and contains the complete transcript
and the prepared arguments. Keep it private. The check rejects accidental
reuse of an **intact** pairing. It checks local literal-value agreement,
not reply origin: replacing only the reply in an otherwise matching packet
can pass if that reply has the right typed, offered label. It does not
authenticate a caller, a provider, the original pairing, or real-world
freshness, and does not execute advice.
The review file is limited to 256 KiB.

## Did the map message finish playing?

A returned mark can mean two things. [Twilio Media Streams](https://www.twilio.com/docs/voice/media-streams/websocket-messages)
returns marks when playback finishes, but also for buffered media removed
by a clear. Replay three fictional histories for the same gallery-map
suggestion. No audio, calls or provider traffic are involved.

Open the [playback test](fictional-evidence.html#playback). On GitHub,
choose **Download raw file**, open the saved HTML locally and select
**Jump to the playback test**. Expand **Read the cleared receipt** and
compare it with **Read the clean receipt**. Both marks returned, but only
one counted as completed. The page displays saved CLI results, not live
call events.

To reproduce the reports from the repository root:

```sh
python -B -S examples/transfer-continuity/replay_playback.py
```

Append `--timeline` to include each history’s ordered event kinds
(`events`), audit `report` and actual `--fail-review` exit code (`exit_code`).

| History | Local event order | Audit with `--fail-review` |
| --- | --- | --- |
| `clean` | queue → mark | One clean completion (exit 0) |
| `cleared` | queue → clear → mark | One ambiguous return (exit 1) |
| `stale` | queue → correction → mark → queue → mark | Two clean marks, but one outstanding at correction and a stale repeat (exit 1) |

The walkthrough exits 0 when all three gate results match expectations.
Even a clean mark **does not prove the visitor heard the message**.

### Audit a local playback trace

```sh
python -B -S -m jev_mcp.transfer_continuity TRACE.json --review PAIRING.json --playback PLAYBACK.json --fail-review
```

Use one normalized shadow log, **not raw WebSocket messages**. Keep it
private. The playback file is a JSON object (16 KiB maximum) with exactly:

- `schema`: `jev-playback-trace/v1`.
- `pairing_sha256`: lowercase hex SHA-256 of the exact pairing file bytes
  (`hashlib.sha256(pairing.read_bytes()).hexdigest()` for a Python `Path`).
  Formatting and final newlines count. Different pairings can yield the
  same advisory; this checksum distinguishes them but does not authenticate
  either file. Keep the checksum private too.
- `advisory`: the entire JSON output of `--review` without playback,
  not just the suggested resource.
- `events`: 0–64 events in observed order, with consecutive integer
  `offset` values starting at 1. A `queue` represents one nonempty
  audio message followed by a uniquely named mark on the same stream,
  never a bare mark against an empty buffer. Example:
  `{"offset":1,"kind":"queue","name":"map"}`.
  Names match `[a-z][a-z0-9-]{0,31}`. A returned `mark` uses that name
  at most once. A `clear` or `correction` has only `offset` and `kind`.

Each queue ends up `completed`, `ambiguous` (a clear intervened before
the return), or `pending` (no return). A correction supersedes the advice:
`superseded_pending` counts outstanding queues at the first correction;
`stale_queues` counts later queues. Every queue after the first counts
toward `repeat_queues`.

Only one clean completion with no other queues, stale use or superseded
pending work avoids review. Omit `--fail-review` to report without blocking.
Invalid input or an abstained advisory exits 2 without a playback report.
Matching labels and offsets do not authenticate events or prove their order.

## Check transfer isolation

```sh
python -B -S examples/transfer-continuity/check_isolation.py
```

The [nine fictional cases](ISOLATION.md) count evidence-scope checks,
unchanged arguments when excluded speech changes, scripted suggestions,
recorded abstentions, and refusals when no Choice was offered. Replies
are supplied by the fixtures, so these counts do not measure model accuracy.

## Declared ledger contract

The fictional JSON document has a version, one focus call, a declared
`through_offset` checkpoint, and at most 64 original events (16 KiB input,
240 printable characters per segment). This is an ordered replay, not
a live ingestion buffer. Offsets must be exactly 1 through the declared
checkpoint. A producer declares that checkpoint; matching offsets do not
prove a recording or producer is complete or authentic.

- A focused `start` opens one leg; there must be only one start. An explicit
  `transfer` names that currently open leg and a never-used successor,
  and seals the old leg at that event. It cannot be reopened or branched.
- Current-leg finalized `segment` numbers start at 1 and must be
  contiguous. An exact repeat of a final's text under the same coordinate
  is idempotent. A different final there, a missing slot before an
  accepted final, an unknown leg, or an invalid transfer fails closed.
- Tentative segments are never retained as evidence. Any segment arriving
  on a sealed leg is late for this snapshot, even if marked final. It never
  changes the historical record or the active leg. This policy does not
  guess when the words were spoken or recover a dropped event.
- Rows for other calls must be well-formed, but their timelines are not
  projected. There is no inferred correlation by text, timestamps, or
  speaker labels, and no support for bridging overlapping legs of the
  **same** call as a conference.

Invalid input produces no report or new request file. Existing output
is never replaced; if a local write fails after exclusive creation, do
not use a possibly incomplete output. This example is not a provider
adapter or an evaluation of real conversations. Transfer-link metadata
and transcript sequence metadata are established capabilities; see
[Amazon Connect's transfer records](https://docs.aws.amazon.com/connect/latest/adminguide/identify-conferences-transfers.html)
and [Twilio's transcription callbacks](https://www.twilio.com/docs/voice/twiml/transcription).

## Rebuild the standalone page

From the repo root:

```sh
python -B -S examples/transfer-continuity/build_evidence.py --check
```

Use `--write` to regenerate the checked-in page. The generator calls the
actual CLI for the two fixed fictional inputs and uses its evidence
references to display fixture quotes. It also runs `replay_playback.py --timeline`
to populate the playback test. It does not accept private input,
reimplement the scoping policy, or run a model.
