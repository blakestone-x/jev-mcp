# Ask one question at a fictional equipment lending desk

Two eligible adapter kits are possible. Asking whether the event is
outdoors tells the volunteer nothing about which eligible kit is needed.
A question about the connector leaves one candidate after either known
answer. An old VGA kit stays excluded even if its possible world agrees
with a recorded answer. This is a shortlist, not a release decision.

## Try it without Python

Open [fictional-lab.html](fictional-lab.html) in a browser. On GitHub, use
**Download raw file**, then open the downloaded HTML locally. Try **Yes**,
**No** and **Not sure**, then switch to **No useful question**. Switching
scenarios clears the answer. The lab has no file picker or service calls.

The page selects among five precomputed reports from the CLI below. It
doesn't run Jev or evaluate new answers. The recorded Jev Choice is
scripted, and the shortlisted kits are not cleared for lending.

## Run the CLI

From the Jev checkout, with no API key:

```sh
python -B -S -m jev_mcp.lending_clarification examples/lending-clarification/fictional.json
python -B -S -m jev_mcp.lending_clarification examples/lending-clarification/fictional.json --request
python -B -S -m jev_mcp.lending_clarification examples/lending-clarification/fictional.json --choice examples/lending-clarification/scripted-choice.json --asked ask-usb-c --answer yes
python -B -S -m jev_mcp.lending_clarification examples/lending-clarification/no-discriminator.json
```

The default tie-break chooses `ask-hdmi`. The scripted Jev reply chooses the
equally informative `ask-usb-c`; recording **yes** leaves `usb-c-kit`.
Change the final answer to `unknown` and both eligible options survive.
In the last scenario no question narrows both known-answer branches, so
the planner does not ask one and `--request` returns null arguments.

The backend filters declared eligibility first. Each world explicitly
names one option and a Boolean answer for every question. A question is
useful only if each possible known answer leaves a nonempty, smaller set
of distinct eligible options. An option can survive in both branches if
different worlds for that option permit both answers. The planner minimizes
the larger remaining option count, then sorts tied question IDs lexically.
It reports whether both known answers would actually leave one option, not
just whether the question reduces the set. It never guesses a probability,
derives eligibility from text, or writes a loan transaction.

The optional `--request` envelope contains ready-to-use `jev_ask` arguments
under `arguments` only when a question helps. Jev can choose among the
equally best allowed question IDs or abstain. A saved pairing must match
the exact generated arguments, including criteria and order, and the case
fingerprint alongside them. That fingerprint stays outside the Jev request.
A changed world-to-option mapping is refused even when it leaves the offered
question set and counts unchanged. Replies are supplied, not obtained live.
This local case/argument check cannot prove who produced a reply, which
request was sent, or who answered. To record an answer without a saved Jev
Choice, use the earlier plan's `case_sha256` as `--case-sha256` alongside
`--asked` and `--answer`. Unknown answers never remove options. Neither the selection
nor one remaining option overrides the operator's actual lending policy.

A missing world, invalid answer, or stale saved request produces no report.
Inputs are bounded (12 options/questions, 48 worlds, 16 KiB per JSON file).
This demonstrates the familiar idea of
[choosing a binary split](https://scikit-learn.org/stable/modules/tree.html),
using worst-case remaining *option counts* rather than a trained decision
tree, entropy, or an assumption of uniform probabilities.

## What if eligibility changes before pickup?

From the repository root, replay the scripted USB-C question and **yes**:

```sh
python -B -S examples/lending-clarification/replay_pickup.py
```

The planner shortlists `usb-c-kit`. A separate fictional authorization
lookup says the kit is eligible at version 7. Each policy faces the same
proposal in three alternative futures, not three successive attempts:
unchanged (v7), withdrawn (v8, ineligible) or renewed (v8, eligible).

| Pickup policy | Completed | Incorrect | Held | Rejected |
| --- | ---: | ---: | ---: | ---: |
| Trust the earlier lookup | 2 | 1 | 0 | 0 |
| Always hold | 0 | 0 | 3 | 0 |
| Check the version atomically at pickup | 1 | 0 | 0 | 2 |

The version check blocks the withdrawn kit but also misses a valid pickup
after renewal. Neither rejection counts as a completion. This simulation
makes no live calls or loans and does not measure model accuracy.

To try other futures, pass a copy of [pickup-worlds.json](pickup-worlds.json)
as the script's only argument. Keep `jev-pickup-worlds/v1` and 1–48 worlds
with distinct IDs. Eligibility cannot change without a newer version.

Related work: [Section 8 of arXiv:2612.45789](https://arxiv.org/html/2612.45789v1)
assumes no change after the read. This example varies that assumption.

## Is it still the same reservation?

In `rebooked`, pickup code `desk-4` still points to an eligible USB-C kit,
but the reservation changed from `loan-a` to `loan-b`. Replay the same
scripted clarification offline, this time allowing one retry:

```sh
python -B -S examples/lending-clarification/replay_pickup.py --retry
```

All three policies atomically check the slot version at pickup. On conflict,
`versioned` stops. The others read again: `by_code` accepts any eligible
reservation at that code; `by_id` also requires the original reservation.
A retry checks the newly read version atomically. Another conflict ends
the attempt (`exhausted`).

| World | `versioned` | `by_code` | `by_id` |
| --- | --- | --- | --- |
| unchanged | completed | completed | completed |
| withdrawn | conflict | ineligible | ineligible |
| renewed | conflict | completed | completed |
| rebooked | conflict | incorrect | replaced |
| changed-again | conflict | exhausted | exhausted |
| recovered | conflict | completed | completed |

Both retry policies complete three correct pickups. Only `by_code` also
releases the wrong reservation. The simulation scores each release against
eligibility and the original reservation **at the moment of pickup**.

To change the scenario, pass a copy of [retry-worlds.json](retry-worlds.json)
after `--retry`. In `jev-pickup-retry/v1`, each world starts at the shared
`lookup`, then supplies `first`, `recheck` and `final` snapshots. The slot
version never decreases and must advance whenever eligibility or reservation
changes. A replaced reservation ID cannot return in that world.

## Rebuild the lab

From the repository root, run:

```sh
python -B -S examples/lending-clarification/build_lab.py --check
```

Replace `--check` with `--write` to regenerate the checked-in HTML. A failed
CLI replay (including a stale saved Choice) produces no generated HTML and
does not replace the existing file.
