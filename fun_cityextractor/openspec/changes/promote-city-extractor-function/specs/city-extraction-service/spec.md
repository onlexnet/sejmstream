# Spec Delta

## Purpose

Exposes registry-backed Polish city extraction as an authenticated HTTP service in Azure, so other components can turn document text into official SIMC-identified cities without running the extractor locally.

## ADDED Requirements

### Requirement: Extract cities over HTTP
The service SHALL accept `POST /api/extract` with a JSON body `{"text": "<document>"}` and, on success, respond `200` with `application/json` whose body is the extractor's existing result: `registry_as_of`, `snapshot_id`, `places` and `unresolved`, with the same fields and semantics as the CLI's standard output.

#### Scenario: Document naming a city
- **WHEN** an authorized client posts `{"text": "Interpelacja dotyczy miasta Opole."}`
- **THEN** the response is `200` with `places` containing the official Opole record with its seven-digit `simc`, and `mentions` containing `Opole`

#### Scenario: Document naming no city
- **WHEN** an authorized client posts text that mentions no locality
- **THEN** the response is `200` with empty `places` and `unresolved` and the served `snapshot_id`

#### Scenario: Ambiguous name stays unresolved
- **WHEN** a posted document names a city whose name matches several registry localities and the context does not decide between them
- **THEN** the mention appears in `unresolved` with reason `ambiguous` and its `candidate_simcs`, and not in `places`

### Requirement: Function key access
Both endpoints SHALL require a valid function key. Requests without a valid key SHALL be rejected before any model call or document processing.

#### Scenario: Missing key
- **WHEN** a client calls `POST /api/extract` without a function key
- **THEN** the response is `401` and no model inference is performed

#### Scenario: Valid key
- **WHEN** a client supplies the provisioned key as the `x-functions-key` header
- **THEN** the request is processed

### Requirement: Invalid requests are rejected explicitly
The service SHALL reject malformed input with a `4xx` status and a JSON error body `{"error": "<code>", "message": "<text>"}`, and SHALL NOT return a successful empty result for them. Oversized input SHALL NOT be truncated.

#### Scenario: Not JSON or missing text
- **WHEN** the body is not a JSON object with a string `text` field
- **THEN** the response is `400` with error code `invalid_request`

#### Scenario: Blank text
- **WHEN** `text` is empty or whitespace only
- **THEN** the response is `400` with error code `invalid_request`

#### Scenario: Document above the input limit
- **WHEN** `text` exceeds the 100,000-character input limit
- **THEN** the response is `413` with error code `input_too_large` and no model call is made

#### Scenario: Resolution payload above its limit
- **WHEN** the registry candidates for a document exceed the resolution payload limit
- **THEN** the response is `422` with error code `bound_exceeded`

### Requirement: Execution failures are never reported as success
When model inference fails, is refused, is incomplete, or returns output that fails validation against the registry or the document, the service SHALL respond with an error status and JSON error body, never `200`.

#### Scenario: Provider refusal
- **WHEN** the model provider refuses the request or the response through its content filter or a structured refusal
- **THEN** the response is `422` with error code `model_refused`

#### Scenario: Model failure or invalid output
- **WHEN** inference fails, times out, is incomplete, or its output names a SIMC or mention not supported by the registry or the document
- **THEN** the response is `502` with error code `model_error`

#### Scenario: Unexpected internal failure
- **WHEN** the registry cannot be opened or an unexpected error occurs
- **THEN** the response is `500` with error code `internal_error` and no stack trace or document text in the body

### Requirement: Document content stays out of telemetry
The service SHALL NOT write document text or model payloads to logs, traces or error bodies. It MAY log request size, outcome, error code, latency, model call count and token usage.

#### Scenario: Failed request is logged
- **WHEN** a request fails with `model_error`
- **THEN** the logged record contains the error code and request metadata but not the document text

### Requirement: Pinned nationwide registry
The service SHALL serve exactly one immutable registry snapshot, built from the official GUS source archives committed in the repository for one effective date, and SHALL open it read-only. The served `snapshot_id` SHALL equal the identity the importer derives from those archives.

#### Scenario: Snapshot matches the committed sources
- **WHEN** the service is deployed from a commit
- **THEN** the `snapshot_id` in its responses equals the snapshot identity built from that commit's registry sources and pinned date

#### Scenario: Registry refresh
- **WHEN** a new registry date is required
- **THEN** it is introduced only by committing new source archives and date, and a new deployment; the running service never downloads or refreshes the registry itself

### Requirement: Registry health without inference
The service SHALL provide `GET /api/health` that opens the registry and responds `200` with `registry_as_of`, `snapshot_id` and the locality count, without calling the model.

#### Scenario: Healthy deployment
- **WHEN** an authorized client calls `GET /api/health`
- **THEN** the response is `200` with the served snapshot metadata and no billable model call is made

#### Scenario: Registry missing from the package
- **WHEN** the registry file is absent or unreadable
- **THEN** `GET /api/health` responds `503` with error code `registry_unavailable`

### Requirement: Keyless model authentication
In Azure, the service SHALL authenticate to the model endpoint with its own managed identity and SHALL NOT use model API keys.

#### Scenario: Deployed service calls the model
- **WHEN** the deployed service performs inference
- **THEN** it presents a Microsoft Entra token for its managed identity to the Entra-only model account
