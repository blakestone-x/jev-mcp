# See which handoff needs another human look after a source correction

In a fictional volunteer exhibit, the recorded display-rail width changes
from 32 cm to 28 cm. The saved Jev suggestion for the wall-label proof is
still **stage proof**, but the old review cannot carry forward on unchanged
advice alone. The storage-slip proof does not read that source. A different
saved welcome-card suggestion changes despite identical input, so it is
flagged separately rather than attributed to the correction.

From the repository root, with Python 3.10+ and no API key:

```sh
python -B -S -m jev_mcp.handoff_revision examples/source-correction/fictional.json --request before
python -B -S -m jev_mcp.handoff_revision examples/source-correction/fictional.json --request after
python -B -S -m jev_mcp.handoff_revision examples/source-correction/fictional.json --before-pairing examples/source-correction/scripted-before.json --after-pairing examples/source-correction/scripted-after.json
```

The first two commands prepare separate `jev_ask` arguments for each handoff,
not one shared state: each receives only its declared source records. They
do not send calls. The third command verifies the saved before and after
arguments against the exact regenerated requests, then reads one closed
Choice per handoff from the supplied scripted replies. A missing or unknown
dependency, stale request, unsuccessful reply, omitted answer or unoffered
action fails with exit **2** and no report.

The `jev-handoff-revision-review/v1` report shows a stable choice that needs
rechecking because its source changed, a changed choice with unchanged
sources, and an unaffected row. It shows which source IDs changed, not
their values. The source-change reason takes precedence when source and
choice both change; both saved choices remain visible. **No recorded
change** means neither the declared input nor saved choice changed; it is
not permission to stage, publish or release anything. Nothing is applied.

## Inspect the same evidence offline

Open [`fictional-report.html`](fictional-report.html), generated from
the exact CLI output above. On GitHub, choose **Download raw file** and
open the saved HTML. Use **Source changed** to see both saved suggestions
and the corrected source ID. The **Advice changed** and **No recorded
change** groups are separate, so the latter never reads as approval.

To render a local v1 report, run
`python -B -S examples/source-correction/render.py handoff-report.json`
or omit the path to pass report JSON on stdin. For example, from a shell
that preserves UTF-8, regenerate the checked-in fictional page:

```sh
python -B -S -m jev_mcp.handoff_revision examples/source-correction/fictional.json --before-pairing examples/source-correction/scripted-before.json --after-pairing examples/source-correction/scripted-after.json | python -B -S examples/source-correction/render.py > handoff-evidence.html
```

The renderer writes complete HTML to stdout only after validating the v1
report's shape and internal consistency. A malformed report exits **2**
without HTML; a shell redirection may still create an empty file. Do not
pass source cases or raw pairings. The page includes reported IDs and both
saved choices, not source values, prompts, replies, or input filenames.
It has no scripts, external assets, network, or storage and does not
recheck the underlying evidence.

This is a bounded shadow rehearsal, not a queue, dependency discovery
system, or origin check. The pairings contain source descriptions and must
stay local. Correctly regenerated matching arguments do not attest which
call produced the reply or whether any human reviewed it. Completeness of
the declared dependencies remains the operator's responsibility.

Related patterns already exist: [DVC invalidates changed pipeline dependencies](https://doc.dvc.org/user-guide/pipelines/defining-pipelines),
and [GitHub can dismiss approvals after a reviewed diff changes](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches).
This fixture just shows why a stable advisory label does not eliminate the
need to recheck a specific proof after one declared source changes.
