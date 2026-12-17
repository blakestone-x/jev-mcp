# Changelog

## Unreleased

- `jev_score` and Score questions in `jev_ask` reject contradictory provider rubric legends with a 502.
  Matching sparse legends and fractional scores still work.

- `jev_screen` reports the rule behind its verdict in `verdict_basis`, including when the risk
  score alone determines the result. Verdicts, thresholds, and provider call counts are unchanged.

- `jev_match` now reports the winner’s original `best_window_index` and `best_window_confidence`
  without changing routing or adding provider requests.

- Classification ensembles now report `alternate_confidence` and use the weaker confidence to set
  the band on agreement. A weak reordered pass can now downgrade `act` to `verify` or `review`.

- Evaluation tools now reject blank provider model names with a 502 before routing or making further calls.
- `jev_score` and `jev_ask` now reject blank text levels in score rubrics with a 400 before calling the provider.
- Classification ensembles now reject a single effective label before calling the provider.
  Previously, two identical label orders could produce misleading agreement.

- The shared request limiter now timestamps admissions under its lock, so time spent
  waiting for the lock no longer shortens the sliding window.
- Invalid nonblank `JEV_MCP_PRICE_PER_MTOK` overrides now produce a null estimate rather
  than silently pricing the call at the default rate. Unset and blank values still use the default.
- Fixed `_response_data`, `_request_char_count` and `jev_health` so they also serialize
  `typesafe-sdk` 0.7 pydantic responses and questions. Before this change every tool
  answered a 500 "Jev tool failed" envelope against that SDK version.
- Retry backoff on 429 and 5xx now starts at 1 second and grows to 20 seconds, matching what a
  sustained token-per-minute limit needs; the README documents the observed limits.

## 0.2.1 - Safer boundaries and bounded matching

- Kept malformed and invalid tool calls inside the safe 400 envelope, with bounded error details; no input values are
  echoed, and mapping keys that appear in `loc` are truncated.
- Added a bounded serialized request budget across state and questions, with a one-release alias for the previous
  environment variable name; matching also caps each candidate window and the full candidate input.
- Bounded matching fan-out and window size, added a wall-clock deadline, abstention probability, per-window existence scores, and honest no-match bands.
- Validated provider choices against submitted labels, score legend keys, and question criteria; out-of-set answers
  now use a safe 502 response.
- Hardened registration helpers so apply mode requires `TYPESAFE_API_KEY`, rejects unsafe key characters, backs up
  existing configuration, and writes it with restrictive permissions.
- Added read-only CI permissions, pinned dependency upper bounds, and a history-aware vocabulary check that is
  opt-in for local development and enabled in CI.
- Documented the two-call ensemble timeout and the security boundary around plaintext key registration.
- Corrected the batching guidance, removed the obsolete question alias, refreshed packaging metadata, and expanded offline, concurrency, ensemble, matching, vocabulary, and wheel tests.

## 0.2.0 - Initial public release

- Published the seven-tool MCP surface.
- Added typed classification, scoring, checks, matching, screening, and health.
- Added offline tests, examples, recipes, registration helpers, and CI.

## Known limitations

- Framework-level argument type mismatches, such as a string where an integer is expected or a missing required
  argument, use the framework's error text rather than the Jev envelope; echoed values are truncated by the input
  validator. Unknown extra arguments are ignored.
