# Tasks

## 1. Bounded adapter recovery

- [ ] 1.1 Add validated retry-policy configuration and an application-owned HTTP 429-only retry loop in the model adapter, preserving disabled SDK retries and retry-free ordinary extraction; add focused tests proving zero-retry compatibility, 429-to-success, retry exhaustion, unchanged logical-stage budgets, and single-attempt treatment of non-429 failures and semantic results, including after a recovered 429.
- [ ] 1.2 Implement provider delay parsing and finite elapsed-time enforcement with safe per-attempt traces; verify mocked-clock tests cover millisecond/second/date headers, case-insensitive header names, malformed/negative/nonfinite values, past dates, fallback jitter bounds, delays exceeding the budget, deadline checks around pacing/sleep, remaining-time request timeouts, and absence of raw provider secrets in traces.
- [ ] 1.3 Update the README's extraction failure and retry descriptions to distinguish explicitly enabled transport recovery from semantic retries and retry-free ordinary extraction; verify documented policy defaults, limits, and delay precedence match the implementation.

## 2. Acceptance and CI integration

- [ ] 2.1 Add acceptance retry-count and elapsed-budget options with defaults of two retries and 120 seconds, wire the policy through fresh case sessions, and report effective settings plus logical/physical request bounds and attempt outcomes; verify focused runner/CLI/scorer tests cover invalid options before inference, retry opt-out, no fixed sleep on unthrottled success, persisted recovered/exhausted attempts, unchanged safety-refusal scoring, and a 66-request conservative bound for the default 11-case suite.
- [ ] 2.2 Replace CI's 20-second pacing with explicit zero spacing and bounded retry options, retaining timeout, concurrency and failure artifact upload; update README local/CI examples, request bounds and failure investigation, then verify workflow linting and documented commands/options agree with CLI help without changing fixture expectations or completed historical change artifacts.

## 3. Integration verification

- [ ] 3.1 Run the full offline unittest suite, existing deployment validation, strict OpenSpec validation and whitespace checks; verify an end-to-end mocked 429 recovery retains evidence without actual sleep or live calls, terminal throttling still fails, the new workflow is valid, and report any unavailable GitHub-hosted or live validation explicitly.

## Workflow follow-up

- After review and publication, inspect a deliberate live acceptance run and retain its full report; compare elapsed time and throttling without selecting only passing attempts.
- Do not claim a green GitHub-hosted run from local mocked verification, or intentionally exhaust shared Azure quota to trigger retries.
