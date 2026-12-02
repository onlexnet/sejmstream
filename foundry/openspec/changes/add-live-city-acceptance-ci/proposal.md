# Proposal

## Why

Current CI runs offline unit tests and a deployed summarizer smoke test, but neither checks city extraction with real model inference. The reviewed local acceptance suite should also produce retained CI evidence of model and prompt behavior.

## What Changes

- Add a dedicated GitHub Actions workflow for real-model city extraction acceptance on relevant pushes to `main` and explicit manual invocation from `main`.
- Run offline tests and build the pinned SQLite snapshot from committed fixture XML before inference; never depend on a developer's ignored `.data/`.
- Reuse the existing `prod` environment and Azure OIDC identity, with no credentialed execution of PR code, API keys, agent deployment, or Azure provisioning.
- Publish the explicit inference endpoint through the existing Terraform-managed GitHub environment-variable mechanism.
- Bound and serialize live runs, pace model requests, preserve exact extraction and approved safety-refusal expectations, and upload reports even when acceptance fails.
- Document configuration, charges, retained evidence, and the distinction from the existing summarizer deployment smoke test.

## Capabilities

### New Capabilities

- `city-extraction-ci`: Execute trusted, bounded, real-model city extraction acceptance in GitHub Actions and retain diagnosable results.

### Modified Capabilities

None. The completed local extractor change remains unchanged; its existing runner, pinned fixtures, and scoring are reused.

## Impact

The implementation targets a new repository workflow, the Foundry GitHub-variable map and its mocked Terraform tests, and `foundry/README.md`. These repository-level integration files sit outside the `foundry/` planning root but specifically connect the Foundry project to CI. The existing Foundry deployment workflow and its deployment gates remain unchanged. No new Python dependencies, model resources, role assignments, or agent versions are required.

Terraform must publish the inference endpoint variable before the new live workflow can run successfully. Existing OIDC trust and inference permissions must cover the CI identity; configuration or authorization failures must remain explicit. GitHub CLI authentication is unavailable in this session, so remote workflow execution and repository-variable inspection cannot currently be verified.
