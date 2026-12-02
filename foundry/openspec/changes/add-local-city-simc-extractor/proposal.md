# Proposal

## Why

Parliamentary text contains inflected and ambiguous place names that must be linked to authoritative SIMC identifiers rather than model guesses. A local extraction workflow and real-LLM acceptance suite will let contributors verify city identification before publishing any Foundry agent.

## What Changes

- Add a local importer for official GUS SIMC, TERC, and WMRODZ snapshot files, producing a validated, read-only SQLite registry with provenance.
- Extract mentions from supplied plain text, resolve locality identity using registry candidates and document context, and return only officially classified Polish cities/towns.
- Return schema-validated JSON with deduplicated cities, exact textual evidence, snapshot identity, and unresolved mentions; reject invented IDs and surface execution failures explicitly.
- Run the workflow locally against an existing Azure model endpoint, sharing instructions and schemas without an agent framework or published Foundry agent.
- Add deterministic offline tests and an explicitly invoked live-LLM acceptance suite using independently reviewed text-to-SIMC fixtures.
- Use a selected current registry snapshot, pinned for tests; defer document-date historical resolution.
- Defer production Blob storage, hosted lookup services, MCP, deployed-agent adapters, infrastructure changes, and production application integration.

## Capabilities

### New Capabilities

- `locality-registry`: Import, validate, identify, and query authoritative locality snapshots, retaining non-city candidates to avoid false city matches.
- `city-simc-extraction`: Resolve city mentions from plain text into evidence-backed, validated SIMC results using a locally orchestrated model workflow.
- `city-extraction-acceptance`: Evaluate the complete local workflow with real model calls and verified reference answers without deploying an agent.

### Modified Capabilities

None.

## Impact

Implementation is confined to the `foundry/` project: new local extraction/import entry points, reusable definitions, focused tests and fixtures, dependency declarations, and usage documentation. Python's SQLite support can host the registry; the OpenAI SDK and Pydantic should be declared explicitly for model invocation and schema validation. Existing `sejm-analyst`, `deploy_agent.py`, deployment tests, and default offline test behavior remain compatible. Live tests require access to an existing model endpoint and incur inference charges; source registry files and generated databases remain local rather than being committed wholesale.
