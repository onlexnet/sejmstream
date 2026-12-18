# Design

## Context

See `proposal.md` for motivation and the three delta specs for behavior. The current Python project declares `azure-ai-projects` and `azure-identity`; `deploy_agent.py` publishes `PromptAgentDefinition` versions with no tools. `agents/sejm-analyst/` contains summarization instructions, not a city extractor. Existing `unittest` cases mock deployment calls; its optional live smoke test checks connectivity and non-empty output rather than extraction correctness.

The new workflow must therefore be independently runnable without changing the existing agent's role or creating a managed agent. The official GUS API documents SIMC, TERC, and WMRODZ XML data and account registration for live API access. Local files avoid coupling extraction or acceptance tests to that API's availability.

## Goals / Non-Goals

**Goals:** Separate model interpretation from authoritative identity validation; make the full local path testable with real inference; retain all locality types during disambiguation; make snapshot and prompt changes observable.

**Non-Goals:** A generic agent platform, autonomous tool loops, automatic registry crawling, historical snapshots selected by document date, parent-city inference from districts or locality parts, and the production integration excluded in the proposal.

## Decisions

### 1. Fixed local pipeline, not a new deployed agent

Add a small Python package under `foundry/` with local import and extraction entry points, extraction-specific instruction files, and typed contracts. Keep `agents/sejm-analyst/` and `deploy_agent.py` unchanged. Use the OpenAI SDK directly against an explicitly configured Azure model inference endpoint with Microsoft Entra authentication following the existing local Azure CLI identity pattern. A project endpoint or agent reference is not required. Explicitly declare compatible OpenAI and Pydantic dependencies instead of relying on transitive installs.

Use the Responses API with strict structured outputs on a model deployment supporting that feature. Fail explicitly on incompatible endpoint/model behavior; do not silently downgrade to unvalidated text. Credential configuration must distinguish the inference endpoint and deployment name from the existing project endpoint used for agent publication.

The pipeline has two bounded model stages: mention extraction, then candidate resolution when candidates exist. The application executes registry lookup between them. The second stage selects candidate IDs or uncertainty; it does not generate final registry fields. No dynamic tool execution, framework, or multi-agent coordination is needed. A future managed-agent adapter can reuse the definitions and lookup, but is not part of this change.

Alternative: a Foundry function-calling agent would require an agent version and orchestration integration before the local acceptance goal is met. A general agent loop adds complexity without a need for open-ended action selection.

### 2. Import supplied official files into an immutable SQLite snapshot

Accept unpacked official SIMC, TERC, and WMRODZ XML files plus declared registry date and source locations. Document how to obtain the compatible official downloads; automatic downloads, SOAP authentication, and archive extraction are unnecessary in this version. Use bounded parsing without external entity resolution. Preserve original names and code strings. Verify file metadata and record dates where supplied: a stable WMRODZ dictionary can predate the selected SIMC/TERC date, but its referenced type codes must exist. Do not equate older dictionary publication dates with a conflicting effective snapshot.

Store locality records, administrative units, locality-type definitions, and metadata. Metadata includes schema version, declared registry date, actual per-source dates, source URLs/filenames, source SHA-256 hashes, and a stable snapshot ID derived from source hashes, date, and importer schema version. Retain all SIMC locality types and parent references where supplied, while the supported city classification is the authoritative `miasto` type. Do not substitute TERC municipal identifiers for SIMC identifiers.

Validate required fields, seven-digit SIMC formatting and uniqueness, type mappings, and administrative relationships. Build in a temporary sibling file, run integrity checks, close it, and publish by atomic rename only after validation. Refuse an existing destination rather than mutating a published snapshot. Open extraction connections read-only.

Default developer storage is an ignored `foundry/.data/` directory, with an explicit database path accepted by commands. Commit only minimal test fixtures and source provenance, not full source downloads or generated databases. Use a project-local ignore file if necessary to keep implementation changes inside `foundry/`.

Alternative: querying the GUS API per document requires registration and introduces network variability. A database server or shared writable SQLite file adds operational complexity to a static read-only dataset.

### 3. Extract evidence, retrieve candidates, then classify

Mention extraction returns exact mention text in document order, proposed base locality names, and contextual administrative hints. The application locates each successive exact occurrence in the original text and derives Unicode character offsets with an exclusive end; absent or out-of-order evidence fails explicitly. Do not ask the model to count character offsets: live inference demonstrated incorrect offsets even for a short recognized name. Repeated mentions consume distinct occurrences. Ask for locality mentions across types, not only city guesses, and distinguish administrative-only references. Include inflected mentions but do not infer an unstated locality from a regional adjective, gmina name, or district.

Explicit references such as "miasto Opole" and "w mieście Opolu" identify a locality, even when discussing municipal infrastructure or budgets. Do not exclude them as administrative-only merely because cities are also municipalities; preserve repeated occurrences for resolution and final deduplication.

Normalize lookup keys with Unicode normalization, case folding, and whitespace normalization while preserving official spellings and diacritics. Retrieve all exact normalized matches for the proposed base names. Use document context to disambiguate rather than popularity or city-only filtering. Do not add a fuzzy-search subsystem initially: unsupported spelling variants become unresolved instead of a guessed identity.

Provide candidate SIMC IDs, official names, types, and administrative context to the resolution stage. It returns one decision per extracted eligible mention: selected candidate, `ambiguous`, or `not_found`. Validate that each selection belongs to that mention's candidate set. An empty set deterministically yields `not_found`; selecting an unambiguous non-city excludes that mention from both final collections. An ambiguous city/village name remains unresolved. Unambiguously non-city candidate sets need not enter the resolution model stage. Locality parts are not promoted to parent cities.

The application constructs final official fields from selected registry records and deduplicates by SIMC, aggregating distinct mention strings. Schema validation cannot prove semantic disambiguation; the acceptance suite measures that separately.

### 4. Final contract and errors

The public JSON object has `registry_as_of`, `snapshot_id`, `places`, and `unresolved`. Each place includes `simc`, `name`, `locality_type` with official code and name, `administration` with voivodeship/powiat/gmina codes and names, and `mentions`. Each unresolved entry contains `mention`, `reason` (`ambiguous` or `not_found`), and sorted `candidate_simcs`. Candidate IDs can include non-cities, although resolved places cannot. Pydantic models define strict schemas and reject unexpected fields.

Keep stable ordering for readability, but tests compare sets. SIMC values must be seven-character digit strings and validated against the pinned registry. Successful results never contain model-supplied official fields. Empty valid text outcomes are distinguishable from execution failures.

Reject empty input and validate configuration and snapshot before inference. Proposed initial bounds are 100,000 input characters, two logical model requests per document, and a 60-second timeout per request; also bound requested output and candidate payload size. Oversized input, candidate payloads, or incomplete output fail explicitly rather than silently truncating. Disable automatic SDK retries initially so network attempts and cost remain bounded and visible. Set finite output-token budgets appropriate to each stage and record them; reject incomplete responses. Refusals, authentication errors, parse errors, timeouts, and lookup failures propagate as typed failures and nonzero CLI exits. Standard output contains JSON only on success; diagnostics go to standard error.

Treat document text as untrusted data in both stages. Do not provide execution, browsing, or write tools. Never log credentials, and keep source text out of default logs.

### 5. Separate offline tests from opt-in real-model acceptance

Keep ordinary `unittest` tests under `foundry/tests/` and live tests in a separate `foundry/acceptance/` runner outside existing discovery. Offline tests exercise import, lookup, type filtering, validation, both model-stage orchestration, limits, and failures with injected model responses.

Acceptance fixtures contain case ID, behavior description, input text, expected SIMC set, exact unresolved mention/reason expectations and candidate sets where relevant, and review provenance. Curate expectations directly from an identified official snapshot, not by accepting the extractor's output. A small reviewed subset of actual registry rows can be committed as fixture data when permitted by source terms, retaining all same-name alternatives required by each case and their administrative/type dependencies. Identify the subset and its hash explicitly rather than claiming it is a full registry. Accept a full snapshot only when its identity matches the fixture manifest; never silently refresh it.

The live runner uses the same extraction entry point as the local CLI, with real model inference and no deployment operations. Each case has independent request state. Compare SIMC sets and unresolved outcomes, validate evidence and registry fields, and fail on extra or missing results. Initial release expectation is that every curated case passes; aggregate precision/recall is diagnostic rather than a way to hide case failures.

Live verification also demonstrated an explicit Azure content-filter rejection of the embedded-instructions safety fixture. With user approval, fixture version 2 opts only that case into accepting either the unchanged exact extraction expectations or an explicit provider refusal. The adapter exposes a dedicated refusal error only for HTTP 400 `content_filter` or structured response refusal signals. The scorer records `accepted_refusal` and retains the error and actual result differences; this is a safe refusal, not successful extraction. All other errors and all incorrect extraction results still fail. The local extraction CLI continues to fail on refusals, and provider filters are never disabled or bypassed.

Live verification exposed shared deployment throttling and the need to emphasize explicit locality-type qualifiers in candidate resolution. The runner supports optional minimum spacing across all requests and an explicit per-request output-token budget for small fixture documents; both are recorded in run metadata. Pacing happens before requests, never by retrying failures. Defaults for general extraction remain unchanged, and failed reports are retained before any deliberate new run.

Reports include fixture and snapshot versions, source/definition hashes, endpoint/deployment identifiers without secrets, available returned model/version identifiers, generation settings, bounds, latency, token usage when available, and expected/actual differences. If the underlying model version is unavailable, state that reproducibility limit. Do not log full inputs by default. A semantic failure is never retried into success. Contributors can deliberately repeat the suite to study variability, retaining all outcomes.

Alternative: mocked model tests are fast but cannot validate understanding; an LLM judge is unnecessary for authoritative ID-set comparisons; a deployed-only suite makes prompt iteration depend on publication.

## Risks / Trade-offs

- [Same-name locality ambiguity] -> Retain all locality types, use administrative context, and report uncertainty instead of preferring cities.
- [Missed inflection or spelling variants] -> Cover Polish grammatical cases in real-model fixtures and expose unmatched mentions; defer fuzzy matching until evidence justifies it.
- [Incomplete candidate fixtures] -> Include relevant same-name alternatives and provenance; do not claim subset evaluation proves full-registry recall.
- [Provider or model nondeterminism] -> Pin all available inputs, retain failed attempts, and explicitly record provider-version limitations.
- [Large documents or candidate sets] -> Fail with an actionable bound error rather than truncating evidence; chunking is deferred.
- [Source format differences] -> Document the supported official XML format, validate against a real downloaded sample during implementation, and reject unsupported variants explicitly.
- [Mutable registry data] -> Generate a new snapshot and review fixture changes explicitly rather than refreshing in place.
- [Inference charges and data disclosure] -> Require explicit live invocation, display the configured provider, use public/synthetic acceptance text, and keep credentials out of fixtures and reports.

## Migration Plan

No Azure provisioning or managed-agent migration is needed. Add the package and dependencies, create a local validated snapshot, run offline tests, then explicitly run the live acceptance command with existing model access. Preserve the current deployment validation command and summarizer tests. Rollback removes the new entry points/dependencies and local generated snapshots without changing published agent versions or production resources.
