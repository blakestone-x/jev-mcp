# Did the caller say no, or never say?

> Please book a guided tour of the clockwork whale. No audio guides, thanks.
> We're bringing 24 children and two teachers on a bus.

What if the caller answers and then [changes their mind](#did-the-caller-change-their-mind)?

Both scripted replies get the two explicit answers right. Only one leaves
the other fields blank. From the repository root, run each command separately
with Python 3.10+. No install, key or provider call is needed.

```sh
python -B -S -m jev_mcp.field_support examples/field-support/fictional.json --capture examples/field-support/eager.json --fail-unsupported
python -B -S -m jev_mcp.field_support examples/field-support/fictional.json --capture examples/field-support/careful.json --fail-unsupported
```

| Booking field | Evidence | Eager | Careful |
| --- | --- | --- | --- |
| Guided tour | Explicit request | yes | yes |
| Audio guides | Explicit refusal | no | no |
| School group | Plausible, not confirmed | yes | abstain |
| Lunch room | Never mentioned | yes | abstain |

The first command prints `unsupported_fills: 2` and **exits 1**.
The second reports zero and exits 0. Even **no** would be unsupported
for the lunch room. The gate checks only unsupported fills: inspect
`wrong` and `missed` for explicit answers. Omit `--fail-unsupported` to
report without blocking. Invalid inputs exit 2 without a report.

## Check a saved reply

Start with a [reviewed case](fictional.json). Use a single line of printable
text for the transcript (up to 4,000 characters), 1–16 fields and 2–12
options per field. The tool adds `abstain`. Only explicit fields get
an expected option; use `null` for inferred or unmentioned fields.
To inspect the **unredacted** `jev_ask` arguments without review labels:

```sh
python -B -S -m jev_mcp.field_support examples/field-support/fictional.json --request --allow-raw-text
```

For an authorized, saved successful `jev_ask` result, follow the
[capture example](careful.json):

1. Set `schema` to `jev-field-capture/v1`. Copy the actual request
   arguments into `arguments`; they must match the prepared object.
2. From the structured result keep only `ok: true` and `answers` under
   `reply`. Keep every field ID and only its original `type` and `choice`.
   Drop confidence, probabilities and metadata. Never convert a missing
   answer or failure into `abstain`.
3. Run the capture command with your own case and capture paths.

Keep files and stdout private. Each input is UTF-8 JSON up to 256 KiB.
Requests and captures contain the transcript; reports expose field IDs
and review outcomes. Matching arguments does not authenticate a reply.
The audit trusts your review labels, and these fictional examples are
not a model accuracy test.

## Did the caller change their mind?

**Agent, turn 1:** “Would you like to reserve the lunch room?” The agent's
question is not an answer. Only the caller can supply one or change it.

Run these separately from the repository root. Both captures are scripted.
No provider runs and no room gets booked.

```sh
python -B -S -m jev_mcp.caller_contrast examples/field-support/turns.json --captures examples/field-support/corrected.json
python -B -S -m jev_mcp.caller_contrast examples/field-support/turns.json --captures examples/field-support/sticky.json
```

| Local scenario | Caller, turn 2 | Caller, turn 3 | Expected choice |
| --- | --- | --- | --- |
| `prompt_only` | — | — | abstain |
| `yes` | Yes | — | yes |
| `no` | No | — | no |
| `yes_to_no` | Yes | Actually, no | no |
| `no_to_yes` | No | On second thought, yes | yes |

[Corrected](corrected.json) passes all five checks (exit 0).
[Sticky](sticky.json) keeps the first answer in both reversals: look for
two `stale` rows at `caller_turn: 3`. Any mismatch exits 1 after the
report. Malformed or mismatched inputs exit 2 without a report.

To inspect one private `jev_ask` request, substitute any scenario above:

```sh
python -B -S -m jev_mcp.caller_contrast examples/field-support/turns.json --request yes_to_no --allow-raw-text
```

Keep the scenario keys local: they reveal the expected answers. Only the
arguments for that scenario go to stdout, including the raw turns. Save
each [projected capture](#check-a-saved-reply) under its scenario key
in one private JSON object. Both input files must be UTF-8 JSON, each
at most 256 KiB.

For your own [turns](turns.json), have a person verify the yes/no labels
and both reversals. Use distinct caller lines, each turn trimmed and
printable (1–500 characters). The checker trusts those labels. These
five examples test the replay, not model accuracy or caller authorization.
