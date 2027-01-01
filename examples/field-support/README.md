# Did the caller say no, or never say?

> Please book a guided tour of the clockwork whale. No audio guides, thanks.
> We're bringing 24 children and two teachers on a bus.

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
