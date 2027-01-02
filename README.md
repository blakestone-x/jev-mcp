# jev-mcp

`jev-mcp` is an MCP server for Jev's typed judgments through [TypeSafe](https://typesafe.ai).
Give it a closed set of answers, such as candidate transcripts. It can
choose one or abstain without writing a new transcript.

**[Which reply counts after a transfer?](examples/field-support/which-reply.md)**
A museum visitor’s “no” arrives after the question. Did they say it before?
Explore five fictional replays right here on GitHub, no install needed.

[Install the server](#install) or try the offline examples below.

## Try it offline first

**Can the same clue help one speech recognizer and hurt another?**
Run four scripted trials on fictional NeMo and Moonshine candidates.
From the repository root, use Python 3.10+ with no packages, API key,
model or network. Choose a new filename:

```sh
python -B -S examples/paired/context_pair_demo.py --explore --output clues.html
```

Open `clues.html` locally. Leave **Weather** on and turn **Ringing** off.
NeMo goes from zero word errors to one; Moonshine goes from two to one.
The combined total stays at two. [Walk through the clues](examples/paired/context-trial.md#try-the-clues).

**[Did the caller say no, or never say?](examples/field-support/README.md)**
Replay the fictional museum desk at *The Clockwork Whale*:

```sh
python -B -S examples/field-support/replay.py --output whale.html
```

Open `whale.html`. It starts on **Yes → No**. Select **Silence**, then
switch back to **Yes → No**. Which reply still says to reserve the lunch room?

<details>
<summary>More offline examples by task</summary>

| Task | Start here |
| --- | --- |
| Replay speech decisions | [Walkthrough](docs/offline-speech-demo.md) · [HTML report](examples/paired/context-trial.md#read-the-html-report) · [Shuffle hints](examples/paired/context-trial.md#shuffle-the-hints) · [Resume over local MCP](examples/paired/context-trial.md#try-local-mcp) |
| Compare decoders | [Which exact match did the shortcut lose?](examples/paired/joint-choice.md#did-the-shortcut-lose-an-exact-match) · [Matched clips](examples/paired/context-trial.md#did-the-same-clips-improve) · [Verify paired WAV inputs](RECIPES.md#verify-paired-wav-input-bytes-locally) |
| Review a call after transfer | [Offline playback test](examples/transfer-continuity/fictional-evidence.html#playback) · [CLI walkthrough](examples/transfer-continuity/README.md#did-the-map-message-finish-playing) |
| Check silence and speech | [False transcripts](examples/nonspeech/README.md) · [Missed speech](examples/nonspeech/README.md#what-did-the-quieter-run-lose) · [Two blank transcripts](examples/nonspeech/README.md#two-blank-transcripts) |
| Compare choices | [Glossary baseline](examples/glossary/README.md) · [Fallback policies](examples/glossary/counterfactual.md#compare-what-happens-after-abstention) · [Decision Delta](examples/glossary/counterfactual.md#catch-a-different-pick-behind-the-same-override) |
| Review eight decisions | [Local editor](examples/glossary/choice-review.html) · [Score two reviews](examples/glossary/choice-review.md) · [Paired outcomes](examples/glossary/review-outcomes.md) · [Test Receipt](examples/glossary/choice-review.md#did-every-reviewed-case-reach-the-report) |
| Catch vocabulary conflicts | [Try held batch](https://github.com/blakestone-x/jev-mcp/blob/84bbe4eeecca80511446ea7902ea40fbd2a2b9bd/examples/vocabulary-review/evidence.html) · [Reproduce with Python](https://github.com/blakestone-x/jev-mcp/blob/84bbe4eeecca80511446ea7902ea40fbd2a2b9bd/examples/vocabulary-review/README.md) |
| Check stale photo replies | [Inspect event 6](examples/photo-retake/fictional-comparison.html) · [Reproduce with Python](examples/photo-retake/README.md#compare-the-release-gate-with-a-slot-only-baseline) |

For HTML files on GitHub, choose **Download raw file** and open locally.
Local MCP needs the project dependencies. Decision Delta and Test Receipt
demos need their respective local checkouts. On Windows, use trusted,
unchanging WAV directories; checks there do not hold directory-relative handles.

</details>

## Install

Use the pinned source revision below for the stdio server. The older
`v0.2.1` tag allows TypeSafe SDK 0.7.x, but a typed Choice request failed
before reaching the transport in a local test with SDK 0.7.6. The pinned
revision returned the expected typed payload over stdio with the same SDK
and an in-memory response. This checks the server path, not a fresh install
or live provider access.

Set `TYPESAFE_API_KEY` in the environment used by your MCP client, then run:

```powershell
uvx --from git+https://github.com/blakestone-x/jev-mcp@153e359ca7602920d1f41cbf67e0ed5a03533191 jev-mcp
```

Claude Code:

```text
claude mcp add --scope user jev -e TYPESAFE_API_KEY=... -- uvx --from git+https://github.com/blakestone-x/jev-mcp@153e359ca7602920d1f41cbf67e0ed5a03533191 jev-mcp
```

Codex (`~/.codex/config.toml`):

```toml
[mcp_servers.jev]
command = "uvx"
args = ["--from", "git+https://github.com/blakestone-x/jev-mcp@153e359ca7602920d1f41cbf67e0ed5a03533191", "jev-mcp"]
env = { TYPESAFE_API_KEY = "..." }
```

Cursor or another MCP client:

```json
{
  "mcpServers": {
    "jev": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/blakestone-x/jev-mcp@153e359ca7602920d1f41cbf67e0ed5a03533191", "jev-mcp"],
      "env": { "TYPESAFE_API_KEY": "..." }
    }
  }
}
```

Replace `...` with the key value. Passing it through the client environment keeps it out of tool arguments and request state.

The optional registration scripts still pin `v0.2.1`. Use the manual
client examples above for the reviewed source pin. The
`scripts/register.sh` helper requires Bash 4+; do not run it with `sh`. Apply mode reads
`TYPESAFE_API_KEY` from the environment and refuses to change client configuration when it is unset. `--apply` writes
the plaintext key into `~/.codex/config.toml` and the Claude Code user config. The key is briefly visible in the process
list while `claude mcp add` runs because that command receives it as an argument. On Windows, use
`scripts/register.ps1`; it restricts the resulting configuration files to the current user and keeps a `.bak` copy
before rewriting an existing Codex configuration.

The examples pin a source commit, not a new tagged release. Omitting the
pin tracks the default branch instead.

With no arguments the server waits silently for an MCP client on stdin. At this source pin, use
`jev-mcp --help` or `jev-mcp --version` to check an installation without starting the server.
The same flags work with `python -m jev_mcp`. Neither check needs a key or calls the provider.

## Worked example

This call classifies one state containing five support-ticket texts against one label map. It returns one label
for the combined state; send one request per ticket when you need an individual label for each ticket:

```json
{
  "state": [
    "The password reset link expired before I could use it.",
    "I do not recognize the charge on my statement.",
    "My order arrived two days late.",
    "The export button shows a blank screen.",
    "Please add a dark theme."
  ],
  "labels": {
    "account_access": "Login, password, or sign-in problems.",
    "billing": "Charges, invoices, or payment questions.",
    "delivery": "Late, missing, or damaged deliveries.",
    "bug": "Unexpected product behavior.",
    "feedback": "Suggestions or general comments."
  },
  "question": "Which category best fits the combined state of these five support tickets?",
  "add_other": true
}
```

The response is an ordinary MCP structured result with a stable envelope:

```json
{
  "ok": true,
  "model": "jev-latest",
  "answers": {
    "choice": "account_access",
    "confidence": 0.91,
    "probabilities": {
      "account_access": 0.91,
      "billing": 0.03,
      "delivery": 0.02,
      "bug": 0.02,
      "feedback": 0.01,
      "other": 0.01
    },
    "band": "act"
  },
  "usage": {
    "input_tokens": 420,
    "output_tokens": 0,
    "est_cost_usd": 0.00001764
  },
  "latency_ms": 130.0
}
```

If any evaluation omits a token count or reports it as `null`, that usage total is `null`, not a partial sum.
Missing input counts also make `est_cost_usd` unknown (`null`). Missing output counts do not affect the
input-only estimate. Explicit zeros count as reported.

Set `JEV_MCP_PRICE_PER_MTOK` to your USD price per million input tokens (for example, `0.10`).
Unset or blank uses the built-in estimate of $0.042 per million. Zero is valid. A malformed,
negative, or non-finite override makes `est_cost_usd` `null` instead of silently using the
default. The answers and token counts are still returned.

## Tools

| tool | use it for | not for |
| --- | --- | --- |
| `jev_ask` | Your own Choice, Score, and Noul question map | Text generation or numeric extraction |
| `jev_classify` | Selecting one label from a closed list | Open-ended writing or ranking without labels |
| `jev_score` | Placing state on an ordered rubric | Returning a number extracted from text |
| `jev_check` | Independent yes/no propositions | Treating a probability as proof |
| `jev_match` | Matching a query to candidates with abstention | Assuming the closest candidate is genuine |
| `jev_screen` | Filtering instruction-like or untrusted text | A security boundary or authorization decision |
| `jev_health` | Listing served models and measuring round-trip latency | Evaluating application content |

`jev_screen` includes `answers.verdict_basis`, which identifies the first matching rule:
`risk_block` or `risk_review` (risk score), `signal_review` (at least one qualifying signal),
or `below_thresholds` (no qualifying rule). `reasons` lists all qualifying signals, so it can
be empty when the score alone triggers review or block. Neither field proves the text is safe or unsafe.

## Design principles

- The key stays in the environment and never in the agent's context.
- All policy thresholds live in one file: `jev_mcp/questions.py`.
- Confidence is distribution concentration, not correctness.
- Screening is a filter, not a security boundary.
- Gate consequential decisions on the Score.
- Order-ensemble turns disagreement into a cheap review signal.
- Matching includes abstention through the `exists` Noul.

`jev_score` and the Score questions in `jev_ask` return 502 if a provider's legend describes a different
rubric from the one requested. Sparse legends are allowed; each reported entry must match the criterion
at that position. Structured criteria can reorder object keys without changing their meaning.
A complete probability table assigning exactly 1 to one level and 0 to all others
also returns 502 if the reported score differs from that level. Sparse or rounded
tables are not used to reconstruct the provider score.

## Profiles and recipes

By default, `jev_classify` adds an `other` fallback and tells the model when to use it. Set `add_other: false`
to use only your labels. If Jev selects the server-added fallback, the tool returns
`ok: true` with `band: "review"` and `band_reason: "automatic_other"`, regardless of
confidence or ensemble agreement. No submitted category was chosen. This is a completed
service result, not an error or a claim about correctness. If you supply your own exact
`other` label, its description defines what it means and the normal band rules apply.
A custom `question` replaces the default instructions in both ensemble passes.
With `ensemble: true`, at least two labels must remain after adding the fallback so their order can change.
One ordinary label plus the automatic `other` works. A lone `other` or a single label with `add_other: false`
returns 400 before either evaluation. Single-pass classification does not have this two-label minimum.

For ensembles, `confidence` and `probabilities` describe the first pass. The reordered pass returns
`alternate_choice` and `alternate_confidence`. Route on `band`: disagreement always means `review`.
When both passes choose the same label other than the automatic fallback, both must reach
0.90 for `act` or 0.50 for `verify`; otherwise the band is `review`. For example, 0.95 and 0.40 yield `review` in either order.

On success, `jev_ask` returns only the answers you requested, in question order. Extra provider answers are ignored. A missing answer or mismatched answer type returns a 502 error instead of a partial result.

`examples/triage.questions.json` and `examples/route.questions.json` are generic, complete `jev_ask` request examples. They contain a `state` object and a `questions` map in the wire shape accepted by `jev_ask`; replace `state` with your own data and send the whole object as the tool arguments. Jev intentionally does not load profiles for you.

```python
import json

with open("examples/triage.questions.json", encoding="utf-8") as file:
    request = json.load(file)

result = await session.call_tool("jev_ask", request)
```

See [RECIPES.md](RECIPES.md) for comparison, reference-in-state, descriptions, batching, calibration, and order-ensemble patterns.

## What we measured

The measurements below come from a field-service company's production data.

| measurement | result |
| --- | --- |
| Clean labels at confidence 0.8 to 1.0 | 95% agreement |
| One-line label descriptions | 81.0% agreement; 1,689 tokens/request |
| Rich label descriptions | 84.5% agreement; 4,745 tokens/request |
| Reversing criteria order | 32 of 200 choices flipped; flipped confidence averaged 0.42 |
| Candidate matching | 8 of 11 picks matched when a candidate existed; misses had low `exists` |
| Amount comparison | 100% on 64 cases where displayed amounts differed |
| Past-date comparison | 100% for “is it past”; 98% on a four-level overdue Score |

## Limits

The default serialized request budget is 120,000 characters for the state and questions sent to the service. Set
`JEV_MCP_MAX_REQUEST_CHARS` to use a different positive limit. `JEV_MCP_MAX_STATE_CHARS` remains accepted as a
compatibility alias for one release. For `jev_match`, the budget applies to the full candidate input and to each
serialized candidate window. All initial windows are checked before the first
provider request. A size error at `["request", "window", "2"]` means the second window was too large:
shorten the descriptions or reduce `window`. Finalist requests depend on earlier answers, so they
are checked separately once the finalists are known.
The service provider has not published rate limits. What we observed on one early-access key: small requests ran at
160 per second with flat latency and no rate-limit responses, while a sustained run of about 40 requests per second
at 1,700 tokens each drew 429s after three minutes. Treat the limit as tokens per minute rather than requests per
second, keep bulk jobs resumable, and back off for seconds on a 429, not milliseconds. This server's retry policy
backs off from 1 second to 20 seconds and honors `Retry-After`. A Noul carries evidence strength, not confidence. Jev is early access:
validate thresholds and outputs against your own data, and keep consequential actions behind your normal review controls.

`jev_match` requires a nonblank query and nonblank candidate descriptions. It rejects
blank or whitespace-only text with status 400 before a provider request. Nonblank
text is passed through unchanged. It accepts a `window` from 20 through 254 and
up to 2,000 candidates by default. Set
`JEV_MCP_MATCH_MAX_CANDIDATES` to change the candidate cap. For `n` candidates, the normal billed request count is
`ceil(n / window) + 1`: one request per window plus one finalist-selection request. A single-window call may need
only its initial request, and a call with no finalists may omit the extra request. `exists` is the maximum of the
per-window values, so more windows can inflate it; inspect `windows` and `exists_by_window` too.
`abstain_probability` is the reported probability for `none` in the choice used for the result. It is `null`
if that entry is missing or no final choice was made. A reported zero remains zero.
When all windows abstain in a multi-window call, no final choice is made: `top3` is empty
and `abstain_probability` is `null`. The per-window `exists_by_window` and overall review signal
are still reported. Single-window and actual finalist choices can still report a probability for `none`.
`best_window_index` points to the winner’s original window in `exists_by_window` (zero-based).
`best_window_confidence` is the confidence of that window’s choice before reranking. Compare it with
`confidence` to see how strongly the winner stood out locally versus among finalists. Routing uses the final
confidence, not the window confidence. On abstention, both window fields and `best_window_exists` are `null`.
`best_window_exists` is the existence score of the window containing `best_id`. The
`match` band requires that score to reach 0.70 and final confidence to reach 0.50. A strong score in another
window can trigger `review`, but cannot qualify the winner as a match. If you raise the candidate cap
and more than 254 finalists advance, selection takes extra requests. Even if every finalist group
abstains, `exists` of at least 0.30 still triggers `review` with no winner. The match deadline is
45 seconds by default and can be changed with `JEV_MCP_MATCH_DEADLINE_S`.
A local match deadline response reports `phase` (`preflight`, `windows`, or
`finalists`) and how many initial windows were completed. Once the budget is
exhausted at a checkpoint, no further evaluation starts. Jev checks again immediately after
the shared rate limiter admits a request. An expired wait can still consume that local
limiter slot without sending a provider request. An SDK request already
in flight may finish or time out after the match deadline.

`jev_health` returns `answers.configured_model_listed`: true when the configured name exactly matches a returned model name.
An unlisted alias may still work. `ok: true` means the model list was retrieved, not that an evaluation succeeded.
An empty model list or a blank model name returns a 502 provider error.

Evaluation responses must also identify the model. A blank name stops the tool immediately with a 502.
If the provider reports different model names within a single classification ensemble or multi-window match,
the tool stops with a 502 rather than attributing the combined judgment to the first model. The reported name
need not match the configured alias.

Set `JEV_MCP_MODEL` to select the model; it defaults to `jev-latest`. The timeout contract is: a single tool call can take up to about 30 seconds when the service is degraded; `jev_classify(ensemble=true)` can take about 60 seconds because it makes two sequential evaluations; `jev_match` checks its deadline between calls, not while an SDK call is in flight. SDK attempts use an 8-second HTTP timeout and a 20-second retry budget.

## License

MIT. See [LICENSE](LICENSE).
