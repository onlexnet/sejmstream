# Proposal

> **Deferred.** This change is on hold until `promote-city-extractor-function` is complete. That change exposes the extractor as an HTTP Function where every request must finish well within the 230-second HTTP front-end limit (`functionTimeout` 4 minutes). Before implementing, revisit the retry bounds, total elapsed time per logical call, and whether throttling should be reported to HTTP callers as retryable instead of being retried in the service.

## Why

The acceptance workflow waits 20 seconds between every request even when Azure has available capacity. Replace this unconditional delay with explicit, bounded HTTP 429 recovery so successful sequential requests proceed immediately without concealing semantic failures.

## What Changes

- Add application-owned retries exclusively for explicit HTTP 429 responses, respecting valid provider retry delays or using exponential backoff with jitter.
- Limit physical attempts and total elapsed time per logical model call; leave SDK retries disabled.
- Enable bounded retries for local acceptance by default, allow disabling them, and remove fixed CI pacing while retaining optional manual pacing.
- Report retry settings, physical request bounds, attempts, delays, and exhaustion without logging raw provider errors, documents, or credentials.
- Preserve exact scoring, safety-refusal policy, two logical model stages, and no retry of semantic failures or non-429 errors.

## Capabilities

### New Capabilities

- `model-rate-limit-recovery`: Bounded, observable recovery from explicit model-service throttling without automatic semantic retries.

### Modified Capabilities

None in main specs, which are currently empty. This capability intentionally supersedes the completed extractor change's blanket no-retry behavior only for opted-in HTTP 429 recovery, and the completed CI change's unconditional request pacing. Preserve those completed artifacts as historical decisions rather than rewriting them.

## Impact

Update the model adapter and retry configuration, acceptance CLI/runner/report metadata, focused offline tests, README, and `.github/workflows/city-extraction-acceptance.yml`. Keep ordinary extraction retry-free unless explicitly configured by its caller. No parallelism, dependency additions, Azure capacity changes, Terraform changes, deployed-agent changes, or automatic semantic reruns are included.
