# Does excluded speech change the Choice request?

From the Jev checkout, run:

```sh
python -B -S examples/transfer-continuity/check_isolation.py
```

No arguments, key, provider, audio or installation. The script uses the
real transfer CLI twice per case: prepare a request, then review a
scripted reply in a temporary directory. Only aggregate counts go to
stdout. Exit 0 means all checks passed, 1 means at least one mismatch,
and 2 means the run couldn't finish or was invoked with arguments.

Starting from the fictional museum ledger:

| Change | Required current offsets | Scripted outcome |
| --- | --- | --- |
| Original | 9 | Map suggestion |
| Change prior speech (including its duplicate), the other call, tentative speech, or the late old leg, one source at a time | 9 in all four cases | Map suggestion |
| Swap only the calls on the two gallery finals with sequence 1 | 6 | Recorded abstention |
| Append a second current final asking about a workshop | 9, 10 | Recorded abstention |
| Stop just before the gallery final | None | Refuse proposed map |
| Transfer again, then receive a late gallery final | None | Refuse proposed map |

Read the counts separately. All nine cases check current evidence and exact
request state (or absent arguments). The four excluded-source edits must
also preserve the **entire** ordered arguments object, including questions.
These comparisons catch a change even if the scripted suggestion stays
the same. The other counters check five suggestions, two abstentions and
two refusals. A refusal means there was no Choice to answer, not that
a model opted to abstain. Failures may overlap.

This tests scope and replay behavior on fixed fixtures, not intent
accuracy, model behavior, or general resistance to malicious text.
Run the positive and injected-failure controls with
`python -B -S tests/test_transfer_isolation.py -v`.
