# Spec Delta

## Purpose

Recover from explicit model-service throttling within visible finite budgets while allowing unthrottled acceptance requests to proceed without fixed waits.

## ADDED Requirements

### Requirement: Retry explicit rate limits only

When recovery is enabled, the client SHALL retry only explicit HTTP 429 responses for the same logical model request. It SHALL NOT retry semantic results, refusals, invalid structured output, authentication failures, timeouts, connection errors, or other HTTP statuses. Disabling recovery SHALL preserve single-attempt behavior.

#### Scenario: Throttling followed by success
- **WHEN** a request receives HTTP 429 and a later permitted attempt returns valid structured output
- **THEN** the workflow uses that output and preserves the earlier throttling attempt in its report

#### Scenario: Incorrect extraction or another execution error
- **WHEN** a model returns an incorrect answer or an error other than HTTP 429
- **THEN** no automatic retry replaces that outcome and existing validation and scoring apply

### Requirement: Respect bounded retry delays

Recovery SHALL honor valid nonnegative finite provider retry delays, including millisecond, second, and HTTP-date forms. Without a usable delay it SHALL apply capped exponential backoff with jitter. Physical attempts and elapsed time per logical call SHALL have explicit finite limits; the client SHALL fail rather than retry sooner than an indicated delay that exceeds the remaining budget.

#### Scenario: Provider indicates a delay
- **WHEN** HTTP 429 includes a valid supported retry delay within the remaining budget
- **THEN** the next attempt starts no sooner than that delay

#### Scenario: Missing or malformed delay
- **WHEN** HTTP 429 contains no usable retry delay
- **THEN** the client uses bounded backoff with jitter instead of an immediate retry loop

#### Scenario: Budget exhausted
- **WHEN** the attempt limit is reached or the required delay cannot fit within the elapsed-time budget
- **THEN** the call fails explicitly and no further physical attempt is sent

### Requirement: Separate physical attempts from logical stages

Retries SHALL NOT consume additional logical extraction stages or bypass their limit. Reports SHALL distinguish logical calls from physical attempts and expose conservative maximum physical-request counts. SDK-level retries SHALL remain disabled.

#### Scenario: Retry in the first stage
- **WHEN** mention extraction succeeds after HTTP 429 recovery
- **THEN** candidate resolution remains eligible under the existing two-stage budget, with all physical attempts counted separately

### Requirement: Remove unconditional acceptance pacing

Local acceptance SHALL default to bounded HTTP 429 recovery and zero fixed spacing. CI SHALL explicitly select that policy instead of its existing 20-second delay, retaining its timeout and serialized runs. Optional pacing and a retry-disable option SHALL remain available. Ordinary extraction SHALL remain single-attempt unless its caller opts into recovery.

#### Scenario: Available provider capacity
- **WHEN** sequential acceptance requests succeed without throttling and no optional spacing is configured
- **THEN** the next eligible request starts without an intentional pacing sleep

#### Scenario: Recovery disabled
- **WHEN** a contributor configures zero rate-limit retries
- **THEN** the first HTTP 429 ends that logical request as an explicit failure

### Requirement: Preserve retry evidence safely

Acceptance reports SHALL record effective retry settings and each physical attempt's outcome, latency, chosen delay, and budget exhaustion. Intermediate throttling attempts SHALL remain visible even after recovery. Reports SHALL NOT add credentials, raw provider error bodies, or full document text, and failure reports SHALL remain eligible for CI artifact upload.

#### Scenario: Recovered throttling
- **WHEN** a case succeeds after rate-limit recovery
- **THEN** its report distinguishes the successful final attempt from retained earlier HTTP 429 attempts and their waits

#### Scenario: Terminal throttling
- **WHEN** recovery cannot complete within its bounds
- **THEN** the case fails with explicit retry-exhaustion evidence rather than a success-shaped empty result
