# Spec Delta

## Purpose

Provide authoritative, reproducible locality lookup from official GUS registry snapshots while preserving the distinctions needed to identify Polish cities correctly.

## ADDED Requirements

### Requirement: Import a consistent official registry snapshot

The system SHALL accept locally supplied official GUS SIMC, TERC, and WMRODZ files and produce a queryable snapshot preserving identifiers as strings, official names, locality types, administrative relationships, and source provenance. Import SHALL reject malformed or inconsistent input without publishing a usable partial snapshot.

#### Scenario: Successful snapshot import
- **WHEN** a contributor imports compatible official files for a declared registry date
- **THEN** the resulting snapshot retains SIMC identifiers including leading zeros, official locality types, administrative identifiers and names, source hashes, and the registry date

#### Scenario: Inconsistent or malformed sources
- **WHEN** required fields, unique identifiers, locality-type references, or required administrative references are invalid, or source dates conflict
- **THEN** import fails explicitly and leaves any previously usable snapshot unchanged

### Requirement: Search across locality types

Lookup SHALL return registry-backed candidates for normalized locality names with their SIMC IDs, official names, locality types, and administrative context. Lookup SHALL preserve same-name alternatives across locality types and administrative areas rather than returning only cities or arbitrarily selecting one candidate.

#### Scenario: A city and village share a name
- **WHEN** a name lookup matches both a city and a village
- **THEN** both candidates are available for identity resolution with their distinguishing administrative context and types

#### Scenario: No matching locality
- **WHEN** a supplied normalized name has no matching registry record
- **THEN** lookup reports no candidates without creating a name or identifier

### Requirement: Explicit snapshot selection

Every extraction SHALL use one explicitly selected, validated snapshot and expose its registry date and stable snapshot identifier. Snapshot use SHALL be read-only and SHALL NOT silently download, refresh, or substitute another snapshot.

#### Scenario: Pinned snapshot used repeatedly
- **WHEN** two invocations select the same validated snapshot
- **THEN** they use the same registry records and expose the same snapshot identity regardless of newer files being available elsewhere

#### Scenario: Snapshot is unavailable or incompatible
- **WHEN** the selected snapshot is missing, corrupt, or has an unsupported schema version
- **THEN** the invocation fails explicitly rather than using an empty or alternative registry
