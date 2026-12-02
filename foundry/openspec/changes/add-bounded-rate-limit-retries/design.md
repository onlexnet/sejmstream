# Design

## Context

See `proposal.md` for motivation. `ModelSession.generate` currently appends one trace per logical call, counts those traces against the two-call limit, invokes the Responses API with SDK retries disabled, and wraps provider errors as typed failures. `RequestPacer` supplies the fixed delay before each call. The acceptance runner creates a fresh session per case and writes the session traces and generation settings into reports.

The acceptance CLI already defaults fixed spacing to zero, but CI explicitly sets 20 seconds. Reports currently equate logical calls with physical requests, and README describes all retries as disabled. No main specs have been synchronized; earlier completed change artifacts remain historical.

## Goals / Non-Goals

**Goals:** Eliminate unnecessary sleeps when capacity is available, recover only explicit throttling, keep runtime and request counts finite and visible, preserve scoring integrity and existing extraction defaults.

**Non-Goals:** Parallel workers, connection pooling changes, quota discovery or changes, generic network resiliency, semantic reruns, or modifications to the deployed summarizer.

## Decisions

### 1. Application-owned policy, no SDK retries

Add a validated immutable retry-policy value alongside existing configuration: maximum retries, elapsed-time budget, base backoff, and capped fallback delay. Ordinary `ModelSession` callers default to zero retries. Acceptance explicitly enables two retries (three physical attempts per logical call), a 120-second logical-call budget, and fallback backoff starting at 5 seconds capped at 30 seconds. Bound configured retries to 0-5 and the elapsed budget to 1-300 seconds; reject booleans, nonfinite values, and invalid ranges before opening a model session.

Expose acceptance `--rate-limit-retries` (default 2) and `--retry-budget-seconds` (default 120). Use these explicit values in CI with `--request-interval-seconds 0`, retaining 1,024 output tokens, the existing job timeout, concurrency controls and artifact step. Keep optional pacing for users who prefer it.

Keeping SDK retries disabled avoids hidden retries of timeouts, server errors, or connection failures. Do not retry an entire case; retry only the same `responses.parse` invocation that received HTTP 429, using unchanged payload and schema.

### 2. Bounded delay handling

Recognize the SDK's explicit HTTP 429 error. Prefer a valid `retry-after-ms` header, then numeric or HTTP-date `Retry-After`. Header matching is case-insensitive. Missing, malformed, negative, or nonfinite values are unusable; try the next supported representation, then use fallback backoff. HTTP dates in the past imply zero wait.

Fallback delay after retry index k uses equal jitter: half of `min(30, 5 * 2**k)` plus a uniformly sampled value in its remaining half. This avoids synchronized retry bursts and zero-delay fallback loops. A valid provider delay is not capped to the shorter fallback maximum: either honor it or fail if it exceeds the remaining budget.

Use a monotonic deadline covering physical requests, retry sleeps and optional pacing for the logical call; use wall-clock time only for interpreting HTTP dates. Check the deadline before and after each wait and before dispatch. Set each SDK request timeout to the smaller of the ordinary request timeout and remaining budget. A synchronous HTTP client's timeout is not a hard process-kill deadline: do not claim a strict wall-clock cancellation guarantee; the CI timeout remains the outer bound.

After the final permitted attempt, or when no time remains to honor a required delay, raise an explicit typed model failure without another request. A valid zero provider delay remains safe because the number of attempts is bounded.

### 3. Preserve logical limits and safe attempt traces

Retain one `session.calls` entry per logical stage so recovery does not consume the resolver's allowance. Add nested `attempts` entries for physical requests, each including attempt index, normalized outcome or status code, latency, and selected retry delay when applicable. Retain intermediate HTTP 429 attempts even when the final attempt succeeds, and annotate terminal exhaustion. Preserve available response model identifiers and usage for successful responses; never copy raw exception messages, headers wholesale, or provider bodies into the report.

Add effective retry policy to generation settings and distinguish maximum logical calls from maximum physical requests: selected case count times logical stages times `(1 + maximum retries)`. For 11 cases with two stages and two retries, the conservative bound becomes 66 physical requests, not 22. Actual counts come from attempt traces. Preserve old no-retry callers' behavior and adapt injected session factories and existing tests without broad catches or type-unsafe shims.

### 4. Acceptance integrity and documentation

Only HTTP 429 transport failures can be recovered. An incorrect semantic result, refusal, invalid schema, incomplete response, timeout, authentication failure, connection failure, or another status is terminal for that logical request. Existing result validation and the safety case's opted-in refusal scoring remain unchanged.

Update README descriptions of disabled retries, pacing examples, request bounds, and CI settings together. Explain that retries may improve unconstrained throughput but cannot exceed deployment quota, may still exhaust under shared load, and do not guarantee a speedup. Preserve all earlier run reports and completed OpenSpec artifacts.

## Risks / Trade-offs

- [More physical attempts and possible charges] -> Explicit retry limits, elapsed budgets, conservative report bounds, and zero-retry opt-out.
- [Provider delay exceeds budget] -> Fail explicitly rather than ignoring the requested delay or sleeping indefinitely.
- [Persistent throttling] -> Retain terminal failures; do not loop until green or alter Azure capacity automatically.
- [No semantic retry guarantee regresses] -> Focused tests prove every non-429 outcome is attempted once, including after an earlier recoverable 429.
- [CI changes outside the Foundry planning root] -> Restrict integration edits to the already-related acceptance workflow explicitly requested by this change.

## Migration Plan

Implement policy, adapter traces, acceptance options, CI settings, and documentation together. Run focused deterministic tests with mocked clocks, randomness, sleep and provider responses, then the full offline suite and workflow linting. Verify a 429-to-success sequence and exhaustion without live quota consumption. A deliberate live run may retain additional evidence, but do not provoke Azure throttling solely to test retries or claim remote CI verification from mocks.

Rollback selects zero retries and restores optional pacing without changing fixtures, models, registry data, or Azure resources.
