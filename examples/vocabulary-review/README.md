# Rehearse vocabulary links before reviewing a batch

A fictional instrument-lending exchange is aligning three controlled
vocabularies. It already records **handbell** as a narrower concept than
**pitched percussion**. Neither proposed exact link contradicts that
assertion on its own. Together they make handbell and pitched percussion
exact matches through the ambiguous **bell** entry. The review holds the
whole batch without deciding which suggestion is semantically wrong.

From the Jev checkout, with standard-library Python 3.10 or later:

```sh
python -B -S -m jev_mcp.vocabulary_review examples/vocabulary-review/fictional.json --freeze --output vocab-request.json
python -B -S -m jev_mcp.vocabulary_review examples/vocabulary-review/fictional.json --record vocab-request.json --reply examples/vocabulary-review/scripted-choice.json --output vocab-pairing.json
python -B -S -m jev_mcp.vocabulary_review examples/vocabulary-review/fictional.json --review vocab-pairing.json
```

Freeze saves the full validated case and the exact generated `jev_ask`
arguments under `request`. Every question offers the five fixed relations
or explicit `abstain`. The arguments contain the proposed endpoints'
descriptions, not the existing graph. The **snapshot and pairing files**
include the entire graph case and those descriptions; keep them local.
The review report shows only graph identifiers and closed-choice outcomes,
not descriptions, confidence, or reply metadata.

Record checks the case and request against the freeze. It associates the
saved application reply's exact expected typed Choice answers with that
snapshot, retaining only the selections. The sample reply is deliberately
scripted; none of these commands call a model. Review checks that same local
pairing against the current case before producing choices or witnesses.
Edits to descriptions, endpoints, even ask-invisible baseline changes, or
the embedded request are refused. Reordering case records without editing
their values is permitted; the generated arguments retain a stable order.
Both output commands create a new file and will not overwrite an existing
one. Use a private local directory.

This does **not** establish which request produced the supplied reply, who
created the files, or whether they were altered together. A different
same-ID reply can deliberately or accidentally be recorded against a fresh
matching case. Keep the original snapshot, and supply the application reply
saved for that request. Only a paired artifact is accepted for review.

The output includes each suggestion, whether it adds a conflict on its own,
existing conflicts, and new joint conflicts. The example has
`held_proposed_conflict`, a witness `["candidate-a", "candidate-b"]` against
`known-category`, and a separate abstention on the drum pair. No automatically
chosen subset, approval, triples, or updated vocabulary are emitted.
Exit **0** means a report was produced, not that any link is valid;
invalid input exits **2** with no report.

## Inspect the same report offline

Open [`evidence.html`](evidence.html) from your local checkout. On GitHub,
choose **Download raw file** and open the saved HTML. **Try held batch** shows
the actual CLI witness: the two exact links lead from `handbell` through
`bell` to `percussion`, while the recorded broader link says `percussion`
is broader. **Try close match instead** changes only the second scripted
choice; the CLI reports no listed conflict, not approval. Both examples
come from the same backend.

To inspect your own local report, rerun the final command above with
`--output vocab-report.json`, then choose **Open local report**. The page
accepts only final review reports up to 512 KiB; case and pairing files
contain context and are not accepted. It renders the recorded witness
rather than evaluating the graph. If existing links in a witness lack
endpoint details in the report, the page shows their IDs in order.
Nothing is sent, stored by the page, or applied.

## Compare two saved reviews of the same case

Run the freeze and record commands above to produce `vocab-request.json`
and `vocab-pairing.json` (A). Record the second fictional reply against
that same request (B), then compare:

```sh
python -B -S -m jev_mcp.vocabulary_review examples/vocabulary-review/fictional.json --record vocab-request.json --reply examples/vocabulary-review/scripted-choice-repeat.json --output vocab-pairing-b.json
python -B -S -m jev_mcp.vocabulary_review examples/vocabulary-review/fictional.json --compare vocab-pairing.json vocab-pairing-b.json
```

Both reports still hold with the same one conflict. But A abstains on the
drum pair while B suggests a close match: **two same relations, one B-only
suggestion**. The counts separate matching suggested relations, differing
relations, one-sided suggestions and mutual abstentions. The comparison
also counts new conflicts in only one pairing, and shared mapping conflicts
with identical versus changed recorded evidence. A changed witness
means the backend's reported evidence differs, not necessarily that the
vocabularies' meanings changed.

The counts-only comparison accepts exactly two complete local pairings for
the same current case and generated request. It refuses stale or partial
pairings rather than comparing an overlap. It does not include concept or
proposal IDs, descriptions, per-pair selections, witnesses, or raw
responses. Counts can still be identifying in a small known case. The
output is not a viewer input. Matching choices do not establish accuracy,
independent runs, or which request produced either supplied reply; comparing
a saved pairing with itself is allowed.

The deterministic check is a narrow projection of
[SKOS §10, especially S46 and exactMatch symmetry/transitivity](https://www.w3.org/TR/skos-reference/#mapping).
It follows only exact-match chains. An explicit broad, narrow, or related
mapping cannot join the same endpoints as an exact chain. Close matches are not
exact or transitive, and no equivalence is propagated into non-exact relations.
The witness is one deterministic shortest chain per conflict, not a minimal
set of removals. `no_listed_conflict` means only that this particular check
found no clash in the supplied projection. An already conflicting baseline holds
the review separately. The bounded JSON fixture is not RDF or a full SKOS
validator (64 concepts, 128 existing links, and 24 proposed pairs). Case and
reply files are limited to 64 KiB each; saved snapshots and pairings to 512 KiB.

[PoolParty](https://help.poolparty.biz/en/user-guide-for-knowledge-engineers/advanced-features/quality-management-in-poolparty.html)
already provides vocabulary-quality checks, and
[SSSOM](https://mapping-commons.github.io/sssom/dev/chaining-rules/) documents
mapping inference. This example only demonstrates batch review of bounded saved
suggestions, with advisory selection separate from a specific deterministic rule.
It never edits, merges, fetches or publishes a vocabulary.
