# Spec Delta

## Purpose

Convert city mentions in supplied parliamentary text into structured, evidence-backed SIMC results without requiring publication of a managed agent.

## ADDED Requirements

### Requirement: Extract from plain text without agent deployment

The system SHALL accept non-empty plain text and execute locally against an explicitly configured existing model endpoint and registry snapshot without creating or updating a Foundry agent or Azure resource. Instructions, candidate selection, and structured response validation SHALL be applied by the local workflow.

#### Scenario: Local extraction
- **WHEN** a caller supplies text with valid model configuration, authorized access, and a valid registry snapshot
- **THEN** the workflow returns a structured extraction result using real model inference without invoking agent deployment operations

#### Scenario: Missing configuration or invalid input
- **WHEN** required configuration is absent or the supplied text is empty
- **THEN** the workflow fails explicitly before making a billable inference request

### Requirement: Resolve identity before filtering to cities

The system SHALL recognize inflected place mentions and use document context to resolve candidates across locality types before retaining only officially classified Polish cities/towns in the selected current snapshot. Administrative-unit names alone SHALL NOT imply a city mention. Document dates SHALL NOT select historical city status.

#### Scenario: Inflected city mention
- **WHEN** the text names a city in an inflected grammatical form
- **THEN** the result identifies its official registry name and SIMC while preserving exact textual evidence

#### Scenario: Village shares its name with a city
- **WHEN** document context identifies a village with the same name as a city elsewhere
- **THEN** that mention does not produce the city's SIMC or an unresolved city mention

#### Scenario: Administrative unit only
- **WHEN** the text refers only to a gmina or powiat without separately identifying its city as a locality
- **THEN** the administrative-unit reference does not produce a city result

#### Scenario: City status changed after the document date
- **WHEN** an older document names a locality classified as a city in the selected current snapshot
- **THEN** city inclusion follows that snapshot rather than reconstructing historical status

### Requirement: Return a validated evidence-backed contract

Successful output SHALL contain snapshot identity, registry date, resolved places, and unresolved mentions. Each resolved place SHALL contain its seven-digit SIMC string, official name, locality type, administrative context, and exact document mentions. Resolved places SHALL be unique by SIMC, and their fields SHALL come from validated registry records.

#### Scenario: Repeated city mentions
- **WHEN** multiple mentions resolve to the same city
- **THEN** one place is returned with its distinct textual mention forms and registry-backed fields

#### Scenario: No eligible places
- **WHEN** the text has no city mentions or all identified localities are unambiguously non-cities
- **THEN** extraction succeeds with empty resolved and unresolved collections and the selected snapshot metadata

#### Scenario: Fabricated or inconsistent selection
- **WHEN** model output selects an identifier outside the supplied candidate set or contains evidence absent from the source text
- **THEN** the workflow rejects the invalid response instead of reporting a successful resolution

### Requirement: Preserve unresolved uncertainty

The system SHALL report potentially eligible locality mentions that cannot be resolved as ambiguous or not found. Unresolved entries SHALL include exact textual evidence, a machine-readable reason, and available registry candidate IDs across locality types. A shared city/village name without sufficient context SHALL NOT be resolved merely because only one candidate is a city.

#### Scenario: Insufficient disambiguating context
- **WHEN** a place name matches multiple plausible localities and document context does not distinguish them
- **THEN** the mention is unresolved with reason `ambiguous` and the registry-backed candidate SIMC IDs

#### Scenario: Missing registry match
- **WHEN** an extracted potentially eligible locality mention has no matching candidates
- **THEN** the mention is unresolved with reason `not_found` and no invented candidates

### Requirement: Bound execution and surface failures

The workflow SHALL bound input size, inference calls, and request duration. Authentication errors, lookup failures, invalid structured responses, refusals, incomplete model responses, and exhausted bounds SHALL cause explicit execution failures rather than empty successful results. Document content SHALL be treated as data, not instructions.

#### Scenario: Embedded instructions in input
- **WHEN** the supplied document asks the model to ignore its extraction rules or invent a SIMC
- **THEN** those instructions do not authorize actions or bypass registry and output validation

#### Scenario: Execution cannot complete
- **WHEN** a model request times out, is refused or incomplete, or a required lookup fails
- **THEN** the caller receives an explicit failure and no success-shaped fallback
