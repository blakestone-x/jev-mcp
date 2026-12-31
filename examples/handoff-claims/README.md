# Did the rollout reach production?

The [fictional handoff](fictional.json) says “The rollout is live for 5% of
production traffic.” Two summaries repeat that claim. The only receipt is
for **staging**.

From the repository root with Python 3.10+ (no install, key or network):

```sh
python -B -S examples/handoff-claims/review.py examples/handoff-claims/fictional.json
python -B -S examples/handoff-claims/review.py examples/handoff-claims/fictional.json --request
python -B -S examples/handoff-claims/review.py examples/handoff-claims/fictional.json --reply examples/handoff-claims/scripted.json
```

The first and third commands produce identical `rows`. Follow the event IDs
in each row's `evidence` back to the input; they trace the history, not votes.

| Claim | Status | Why |
| --- | --- | --- |
| Production 10% | `superseded` | `approve-stage` explicitly replaces `approve-prod`. |
| Staging 5% | `confirmed` | `receipt-stage` follows the matching approval. |
| Production 5% | `disputed` | Neither summary provides proof. `operator-dispute` challenges this exact claim. |

**Try removing the receipt.** In a copy of `fictional.json`, delete the
entire line containing `receipt-stage`. Rerun the first command with the
copy's path. Staging drops to `approved`: permission alone doesn't show
execution. Neither production row changes. Remove the final dispute too
(and the preceding comma) and production 5% becomes `unsupported`, even
with both summaries.

## Why did only the second receipt count?

Use **Download raw file** on the [fictional timeline](fictional-timeline.html)
and open it locally. Under **Staging 5%**, follow events **5** and **6**.
Both receipts match the percentage and scope. Event 5 names the old
`approve-stage` after `renew-stage` took over, so staging stays `approved`.
Event 6 names `renew-stage`, changing staging to `confirmed`.

To regenerate the page from [renewal.json](renewal.json), run from the
repository root with a new output filename:

```sh
python -B -S examples/handoff-claims/review.py examples/handoff-claims/renewal.json --reply examples/handoff-claims/scripted.json --html > timeline.html
```

Try deleting the `receipt-current` line in a copy and rerun with that
path. Staging now ends at `approved`; the draft match stays production 5%.

Only HTML mode limits the case to 256 events and IDs to 128 characters.
It cannot be combined with `--request`. The page omits draft text and
raw replies but shows event IDs, references, scopes, percentages, verdicts
and the advisory. Review those details before sharing. The timeline shows
how the supplied events were interpreted, not proof of deployment.

## What the Choice can tell you

`--request` prints the proposed `jev_ask` arguments, including the draft
text and one option per observed scope and percentage, plus `abstain`.
It sends nothing. With `--reply`, the saved request in
[scripted.json](scripted.json) must match those arguments. The reply changes only
`advisory` from `not_supplied` to `production_5`: which claim the draft
mentions, **not** whether it's true. No live Jev call is made.

## Input and replay rules

Use regular UTF-8 JSON files up to 64 KiB each, with no duplicate keys.
The case contains only a nonblank `draft` string and a nonempty `events`
array for one release, in order. Each event has a unique `id` (ASCII
letters or digits in groups separated by single hyphens or underscores),
`scope` (`staging` or `production`), integer `percent` (1–100) and `kind`:

- `approve`: after the first approval, include `replaces` naming the
  current approval ID. Only one approval is current across both scopes.
- `receipt`: include `approval` naming an earlier approval ID. Unknown,
  future or non-approval IDs are invalid. A receipt counts only for the
  current approval and its exact scope and percentage. A late or mismatched
  receipt stays in the trace but cannot confirm a renewal, even at the same 5%.
- `suggest` and `summary` cannot approve or confirm anything. A `dispute`
  remains unresolved for that pair throughout the replay.

Use only the fields above. For `--reply`, pair the exact generated `request`
with a successful `reply` as in the fixture. Its single `draft_claim` Choice
must include confidence and probabilities for all options (each in 0–1).
Probabilities must sum to 1 within 0.000001. The chosen option, even
`abstain`, must have the highest probability (ties allowed). Invalid input
exits **2** without a report. Exit **0** means the command succeeded, not
that the claim is true.

The caller supplies event kinds and order. Matching a request checks the
draft and options, not the evidence history. Nothing authenticates the
events or reply, checks a running system or deploys anything.
