# Spec Delta

## Purpose

Provide trusted, bounded CI evidence of real-model city extraction using the reviewed local acceptance suite without deploying an agent.

## ADDED Requirements

### Requirement: Run live acceptance only on trusted main code

CI SHALL run the live suite automatically for relevant changes pushed to `main` and on manual invocation selecting `main`. PRs and non-main manual runs SHALL NOT execute the credentialed live job. Existing offline PR checks and agent deployment behavior SHALL remain unchanged.

#### Scenario: Relevant main change
- **WHEN** extractor code, acceptance fixtures, dependency declarations, the acceptance workflow, or its infrastructure configuration changes on `main`
- **THEN** CI runs offline tests followed by the real-model acceptance suite

#### Scenario: Manual main invocation
- **WHEN** a contributor manually invokes the acceptance workflow for `main`
- **THEN** it tests extraction without deploying an agent

#### Scenario: Untrusted or non-main code
- **WHEN** a pull request is opened or the acceptance workflow is manually invoked for another branch
- **THEN** that event does not execute the credentialed acceptance job

### Requirement: Prepare the exact reviewed registry

The workflow SHALL build its SQLite snapshot from committed fixture XML and verify the fixture manifest before inference. It SHALL NOT depend on local developer files, download fresh registry data, replace expected answers, or substitute mock model responses.

#### Scenario: Fresh CI checkout
- **WHEN** the runner has no generated database
- **THEN** it imports the reviewed XML and uses the resulting pinned snapshot for actual model calls

#### Scenario: Provenance mismatch
- **WHEN** fixture data and the pinned manifest disagree
- **THEN** the job fails before billable inference rather than silently updating the fixture

### Requirement: Authenticate with existing federated identity

Live CI SHALL use the existing protected GitHub environment and Azure OIDC identity with explicit inference endpoint and model configuration. No API key, new Azure resource, agent version, or role assignment SHALL be created by the acceptance workflow.

#### Scenario: Authorized inference
- **WHEN** existing environment variables, OIDC trust, and inference permissions are valid
- **THEN** the local runner authenticates through Azure CLI and calls the existing deployment

#### Scenario: Missing access or configuration
- **WHEN** configuration, OIDC login, or model authorization is unavailable
- **THEN** the job fails explicitly rather than skipping tests or returning a passing empty result

### Requirement: Bound and preserve live outcomes

Live CI SHALL serialize its own runs, impose a job timeout, pace requests, and retain the runner's finite request and output budgets. Failed extraction outcomes SHALL fail the job without automatic passing retries. Existing exact-result and explicitly opted-in safety-refusal expectations SHALL remain unchanged.

#### Scenario: Overlapping runs
- **WHEN** another live acceptance run is active
- **THEN** the new run waits instead of canceling it or issuing concurrent acceptance requests

#### Scenario: Incorrect extraction or execution failure
- **WHEN** a case returns an unexpected result or encounters a non-accepted execution error
- **THEN** the live job fails and does not replace that attempt with a retry

### Requirement: Retain diagnosable CI evidence

The workflow SHALL attempt to upload the generated JSON report on success and failure with a bounded retention period and a run-specific artifact identity. Reports SHALL retain existing provenance, errors, differences, model settings, and usage without adding credentials or full input documents.

#### Scenario: Failed case has a report
- **WHEN** the suite writes a report and then exits unsuccessfully
- **THEN** the report remains downloadable from that workflow run

#### Scenario: Failure before report creation
- **WHEN** setup or authentication fails before a report can be written
- **THEN** the job remains failed with explicit step diagnostics and does not fabricate a successful report
