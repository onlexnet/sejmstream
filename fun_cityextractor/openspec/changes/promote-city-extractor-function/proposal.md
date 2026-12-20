# Proposal

## Why

The registry-backed city-to-SIMC extractor lives inside `foundry/` next to the unrelated `sejm-analyst` prompt agent and runs only as a local CLI against a registry that exists on one developer machine. To be usable by other components (first of all `fun_sejmlive`, in a later change), it needs its own project, a reproducible nationwide registry, and a hosted, authenticated endpoint in Azure.

## What Changes

- Move `foundry/city_extractor`, `foundry/acceptance`, the `test_city_*` tests and the extractor's OpenSpec history into a new top-level project `fun_cityextractor/`. `foundry/` keeps only the `sejm-analyst` agent and `deploy_agent.py`. The CLI (`python -m city_extractor import|extract`) and the acceptance runner keep their behavior.
- Add a Python 3.13 Azure Functions app to `fun_cityextractor/` that exposes the existing extraction pipeline over HTTP (`POST /api/extract`) and a non-billable registry health endpoint, both protected by a function key (`authLevel=FUNCTION`).
- Commit the official GUS TERYT source archives (SIMC, TERC, WMRODZ; ~3.5 MB) with a pinned manifest. CI builds the nationwide SQLite snapshot with the existing importer and ships it read-only inside the function package. Registry refresh becomes an explicit, reviewable commit.
- Model authentication in Azure uses the Function App's managed identity; local CLI and acceptance runs keep using the Azure CLI login.
- Terraform: a dedicated Flex Consumption plan, storage account and Python Function App; `Cognitive Services OpenAI User` for its identity on the existing Entra-only `foundry_agent` account; a generated function key stored in Key Vault; GitHub environment values for deployment.
- GitHub Actions: a new `fun_cityextractor` CI/deploy workflow (tests, registry build, package, deploy on `main`, non-billable post-deploy check); the existing acceptance and `foundry-agent` workflows are re-pointed to the new paths.
- No change to `fun_sejmlive` or its `FoundryLocationExtractionAdapter`; wiring it to the new service (and moving to Entra app-to-app auth) is a follow-up change.

## Capabilities

### New Capabilities
- `city-extraction-service`: the hosted HTTP interface to registry-backed city extraction: request/response contract, access control, error semantics, the pinned registry snapshot it serves, and its health reporting.

### Modified Capabilities
<!-- None. The extractor's own behavior is described by its unarchived changes, which move with it unchanged; `fun_cityextractor/openspec/` has no main specs yet. No spec in `foundry/openspec/` or the repo-level `openspec/` is affected. -->

## Impact

- **Code**: new `fun_cityextractor/` (moved package plus `function_app.py`, `host.json`, registry sources, build script); `foundry/` slimmed; `city_extractor/model.py` gains a pluggable credential.
- **Dependencies**: `azure-functions` added; `azure-ai-projects` stays only in `foundry/requirements.txt`.
- **Infra**: new Azure resources (plan, storage, Function App, role assignment, Key Vault secret) with consumption-based cost; every extract call is billable model inference.
- **CI**: new workflow; `.github/workflows/city-extraction-acceptance.yml` and `foundry-agent.yml` path changes; Dependabot entry for the new pip project.
- **OpenSpec**: one OpenSpec root per deployable project. `fun_cityextractor/openspec/` is created; the three `foundry/openspec/changes/*` city changes move there, and so does this change, which starts in the repo-level `openspec/` only because the new root does not exist yet. It is archived in `fun_cityextractor/openspec/`, so `city-extraction-service` lands next to `city-extraction`. `add-bounded-rate-limit-retries` stays open and is deferred until after this change.
- **Repository**: ~3.5 MB of official GUS archives committed per registry date.
