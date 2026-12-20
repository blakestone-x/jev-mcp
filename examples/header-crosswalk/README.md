# Review a header crosswalk before importing a table

A fictional tool library received a loan-desk export with two differently
named date fields. A proposed crosswalk maps both to `collected_on`. That's
not two approvals: a reviewer has to resolve the collision. A separate
same-name fee field is text in one schema and numeric in the other; Jev
does not get to reinterpret it.

Using Python 3.10+ from the Jev repo root:

```sh
python -B -S examples/header-crosswalk/crosswalk.py examples/header-crosswalk/fictional.json --request
python -B -S examples/header-crosswalk/crosswalk.py examples/header-crosswalk/fictional.json --reply examples/header-crosswalk/scripted-choice.json
```

The first command prints arguments for the existing `jev_ask` tool. It puts
only unresolved fields with explicitly reviewed candidates into Choice
questions. The second reads a scripted application reply. It reports:

- `item_id`: an exact metadata match, left out of Jev.
- `Desk date` and `Paper date`: both suggestions collide on `collected_on`.
- `Loan notes`: one suggestion for a reviewer, not a confirmed mapping.
- `Extra`: unmapped; no candidate was authorized.
- `replacement_fee`: exact name but mismatched type, left out of Jev.

Without `--reply`, suggestions remain pending. A recorded abstention is
separate from a pending or collided suggestion. A reply inventing a target,
answering for a locked field, or missing a requested answer exits **2** with
no report. Exit **0** means a review report was produced, not approval.
The existing `jev_ask` server validates the typed provider response; this
illustration consumes only Choice type and selection, not confidence.
It associates saved choices by question/option membership; it cannot tell
which request or model originally produced a reply.

This is a header-only example, not a full
[Frictionless Table Schema v1 validator](https://specs.frictionlessdata.io/table-schema/).
It reads just the bounded `fields` subsets in the fixture (`name`, explicit
basic `type`, optional `title` and `description`). Neither command reads cell
values, sends a request, applies casts or mappings, or modifies files.
Tools such as [OpenRefine](https://openrefine.org/docs/manual/columnediting)
already edit columns; this example prepares a local review without editing.

## Open the offline reviewer

On GitHub, open [`evidence.html`](evidence.html), choose **Download raw file**,
then open the saved HTML locally. Or open it directly from your checkout.
Select **Try fictional example** to see both date fields grouped under
`collected_on`. Expand a field to see the reviewed alternatives and, for
the mismatched fee, the two recorded types. No selection is applied.

To load a fresh producer result, write the v2 JSON to a new file:

```sh
python -B -S examples/header-crosswalk/crosswalk.py examples/header-crosswalk/fictional.json --reply examples/header-crosswalk/scripted-choice.json --review-evidence > crosswalk-review.json
```

Use a shell that writes UTF-8, then choose **Open a local crosswalk receipt**.
The optional flag adds field types and reviewed target names; it does not
change the original decisions. The page also accepts default v1 receipts,
which do not carry those extra details. It groups recorded collisions
and checks report consistency without running the reducer, changing any
mapping, identifying who made a reply, storing data or fetching anything.
Treat a receipt's field names as local data.

## Hand off tentative human choices

After inspecting the competing suggestions, the fictional reviewer proposes
`requested_on` for **Desk date**, keeps `collected_on` for **Paper date**,
and explicitly defers **Loan notes**. Hand off those choices without changing
the advisory report:

```sh
python -B -S examples/header-crosswalk/crosswalk.py examples/header-crosswalk/fictional.json --reply examples/header-crosswalk/scripted-choice.json --human-review examples/header-crosswalk/human-review.json
```

The `jev-fictional-header-handoff/v1` output nests the untouched v2 advisory
report (including both original collisions) beside the manually supplied
proposals. Key each entry by the exact source name, copy its
`source_type` and `reviewed_targets` from v2 evidence, and supply
`proposed_target`: a reviewed target or `null` to defer. Omit the entire
entry to mark it `not_reviewed`. Only fields with reviewed options are
accepted. The CLI rejects changed source types or option lists, unoffered
targets, and duplicate proposed targets, with no partial handoff.

Use the same local case and reply the reviewer inspected. These checks
bind the proposal to names, types, and options only, not descriptions,
the actual files the reviewer saw, or who entered the decision. It is not an approved or importable mapping and never edits schemas or
reads rows. To inspect the handoff in the same offline viewer, save the command's UTF-8
JSON output and select **Open a local crosswalk receipt**. Or choose **Try
fictional handoff** to see the same CLI-generated example without Python.
The original Jev collisions stay visible above **Human proposals**, where a
tentative target, explicit deferral, and unreviewed field are distinct.
The viewer still accepts v1/v2 advisory reports and hides the human section
when no handoff is supplied.
