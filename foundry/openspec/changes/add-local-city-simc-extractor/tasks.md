# Tasks

## 1. Local contracts and model configuration

- [x] 1.1 Add the local extraction package, strict Pydantic contracts for mention spans, candidate selections, final results, and typed failures, plus explicitly declared compatible OpenAI/Pydantic dependencies; verify imports and focused contract tests pass without Azure credentials.
- [x] 1.2 Add extraction-specific instructions and inference configuration separate from the existing managed-agent manifest; verify offline tests reject missing/invalid inference configuration before client invocation and confirm `agents/sejm-analyst/` and `deploy_agent.py` remain unchanged.

## 2. Official locality registry snapshots

- [x] 2.1 Obtain a compatible official SIMC/TERC/WMRODZ XML sample, record source/date/hash provenance, and add a minimal independently reviewed fixture retaining required administrative/type dependencies and same-name alternatives; verify actual source field mappings, city classification, and fixture identifiers directly against the source rather than model output.
- [x] 2.2 Implement import of unpacked official XML into a temporary SQLite database with schema version, snapshot identity, provenance, all locality types, and indexed normalized names; verify focused tests preserve leading zeros, official spellings, and complete same-name candidate sets.
- [x] 2.3 Implement source/date compatibility, required-field, identifier, type/reference, and database integrity validation with atomic publication and existing-destination refusal; verify malformed or inconsistent input never publishes a partial snapshot or changes an existing one, including compatibility with an older valid WMRODZ dictionary.
- [x] 2.4 Add read-only lookup and snapshot preflight validation; verify tests cover missing/corrupt/incompatible databases, normalized-name lookup, city/village alternatives, no matches, and stable snapshot selection.
- [x] 2.5 Document official file acquisition, supported XML format, import command, snapshot identity, and ignored `foundry/.data/` storage in project documentation; verify the documented import works against the reviewed fixture and generated databases/downloads remain untracked.

## 3. Local real-model extraction workflow

- [x] 3.1 Implement the bounded Responses API adapter using existing Azure CLI identity conventions, strict output schemas, explicit time/output bounds, and disabled automatic retries; verify mocked adapter tests cover successful parsing, refusals, incomplete responses, authentication failures, and timeouts.
- [x] 3.2 Implement mention extraction, exact span verification, deterministic candidate retrieval across types, and the optional second-stage candidate resolver; verify offline tests cover inflection, repeated mentions, administrative-only references, unknown names, invalid spans, missing decisions, and candidate IDs outside the permitted sets.
- [x] 3.3 Implement city filtering after identity resolution and registry-owned final JSON assembly with deduplication and explicit uncertainty; verify tests cover a contextual village sharing a city's name, unresolved city/village ambiguity, exclusion of locality parts without parent-city inference, and current-snapshot rather than document-date classification.
- [x] 3.4 Add the local plain-text extraction entry point with input/snapshot preflight, finite inference-call and candidate-payload bounds, JSON-only success output, and explicit nonzero errors; verify CLI tests cover empty and oversized text, bounds exhaustion, no-city success, and failed inference without success-shaped fallback.
- [x] 3.5 Document local inference endpoint/model configuration, Entra permissions, extraction commands, result fields, bounds, privacy, and billable calls; verify CLI help matches documentation and no path creates or updates Foundry agents or Azure resources.

## 4. Opt-in live acceptance suite

- [x] 4.1 Add reviewed plain-text fixtures and a versioned snapshot manifest for single/multiple cities, inflection, duplicate mentions, village exclusion, city/village ambiguity, administrative references, unmatched localities, no places, and embedded instructions; verify every expected SIMC and candidate set against the independent source notes and validate fixture structure offline.
- [x] 4.2 Implement exact structured scoring and safe per-case reports with resolved/unresolved differences, registry/evidence checks, run fingerprints, model identifiers, latency, and available token usage; verify offline scorer tests fail missing/extra cities, unexpected uncertainty, invalid evidence, and execution errors while ignoring result ordering, except explicit provider refusals in the opted-in embedded-instructions safety fixture.
- [x] 4.3 Add a separate explicitly invoked live runner under `foundry/acceptance/` that calls the real extraction path with fresh state per case, checks snapshot compatibility before inference, returns nonzero on failure, and never retries semantic failures into passes; verify runner unit tests cover preflight errors, no selected cases, per-case isolation, budgets, and absence of deployment calls.
- [x] 4.4 Document the separate offline and live acceptance commands, fixture review/update process, inference cost, version limitations, and retained failure reports; verify default unittest discovery makes no live calls and the documented live command reports missing configuration as an error rather than silently skipping.

## 5. End-to-end verification

- [x] 5.1 Run the existing offline suite from the `foundry/` directory with `PYTHONPATH=. python -m unittest discover -s tests -v` and the existing deployment validation with `python deploy_agent.py --validate --model sejm-analyst-model`; verify all old and new offline tests pass without network inference or deployment.
- [x] 5.2 Import a full selected official snapshot and run representative local extraction inputs against an existing authorized model endpoint; verify provenance, all-type candidate lookup, validated city-only JSON, and explicit failures without creating an agent version.
- [x] 5.3 Run the documented opt-in live acceptance command against its pinned reviewed snapshot and real model endpoint; verify every initial curated case passes its declared exact-extraction or explicitly opted-in safety-refusal expectations, retain actual run metadata and failures, and explicitly report unavailable credentials or endpoint access as a blocker rather than marking this task complete.
