# Design

## Context

See proposal.md (Why). Facts that shape the approach:

- `city_extractor` (~730 LOC) is a pure Python package: `registry.py` (GUS XML importer + read-only SQLite `Registry`), `extract.py` (two-stage pipeline), `model.py` (`ModelSession`, Responses API with strict structured output, `max_retries=0`), `contracts.py`, `errors.py` (`ConfigurationError`, `RegistryError`, `ModelError`, `ModelRefusalError`, `BoundError`). It imports only `azure-identity`, `azure-core`, `openai`, `pydantic` and the standard library.
- `ModelSession.__enter__` hard-codes `AzureCliCredential`; there is no Azure CLI inside a Function App.
- The importer takes unpacked XML, validates it, derives `snapshot_id` from the registry date and source SHA-256 hashes, and refuses to overwrite an output. `Registry` opens with `mode=ro` and re-verifies the identity.
- Full official sources are SIMC.zip 3.3 MB, TERC.zip 0.1 MB, WMRODZ.zip 0.05 MB (SIMC.xml unpacks to 28.6 MB, under the importer's 64 MiB per-source limit). The built SQLite is 12.6 MB. Today they exist only in gitignored `foundry/.data/`.
- `fun_sejmlive` runs on a Flex Consumption (FC1) plan with a Java runtime, connection-string host storage (a documented Kudu/MSI workaround), Key Vault references for secrets and Terraform-managed GitHub environment secrets (`AZURE_FUNCTIONAPP_NAME`) consumed by `fun_sejmlive-ci.yml`.
- The `foundry_agent` account (azapi, `disableLocalAuth`) already serves the acceptance CI through `CITY_MODEL_ENDPOINT` + `AZURE_AI_MODEL_DEPLOYMENT_NAME`; the support group already has `Cognitive Services OpenAI User` on it.
- Terraform has no `azuread` provider.

## Goals / Non-Goals

**Goals:**
- One deployable Python project whose CLI, acceptance runner and HTTP functions share the same pipeline code.
- The deployed registry can be traced to a commit, and its `snapshot_id` is checked in CI.
- Deploying the service never triggers billable inference automatically.

**Non-Goals:**
- Changing extraction prompts, contracts, limits or matching rules.
- Calling the service from `fun_sejmlive`, or Entra/Easy Auth on the endpoint.
- Bounded rate-limit retries (`add-bounded-rate-limit-retries` stays open and deferred).
- Private networking, multi-region or a custom domain.
- Asynchronous/queue-based extraction.

## Decisions

### D1. Project layout: one flat Functions project

```
fun_cityextractor/
  function_app.py            # Functions v2 programming model: extract + health
  host.json                  # functionTimeout 00:04:00, sampling excludes Request bodies
  requirements.txt           # azure-functions, azure-identity, openai, pydantic
  local.settings.json.example
  city_extractor/            # moved as-is (+ credential seam, D4)
  acceptance/                # moved as-is
  tests/                     # test_city_* moved; new test_function_app.py
  registry/
    manifest.json            # date, expected snapshot_id, sha256 of each zip
    sources/<date>/{SIMC,TERC,WMRODZ}.zip
    provenance.md            # GUS source URLs, licence/attribution note
  scripts/build_registry.py  # verify zips -> unzip to temp -> import -> verify snapshot_id
  openspec/                  # moved from foundry/openspec (city changes only)
  README.md                  # city sections moved from foundry/README.md
```

The Python v2 model requires `function_app.py` at the package root, and keeping the package at the same level means `PYTHONPATH=.`, `python -m city_extractor` and `python -m acceptance` keep working unchanged. Alternative considered: a `src/` layout with an installable package. It is cleaner for libraries but adds a packaging step to the Functions build for no current consumer.

Use `git mv` so history follows the files.

### D2. Registry: committed zips, CI import, packaged SQLite

`scripts/build_registry.py` checks each zip against `manifest.json`, extracts the XML into a temporary directory, runs the existing `import_snapshot` into `fun_cityextractor/registry/teryt.sqlite` (gitignored), and fails unless the resulting `snapshot_id` equals `manifest.json.snapshot_id`. The function reads `CITY_REGISTRY_PATH` (default `registry/teryt.sqlite`, relative to the function root). Flex mounts the package read-only, which matches `mode=ro`.

Pinning the expected `snapshot_id` in the manifest makes a GUS file swap or importer change visible in review. Alternatives: blob upload (data not tied to a commit) and committing the SQLite (12.6 MB that can't be reviewed and duplicates the importer). Both were rejected during exploration. Plain git rather than LFS: ~3.5 MB per refresh is acceptable, and LFS adds checkout configuration to every workflow.

### D3. HTTP surface

`function_app.py` uses `func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)`, with two routes:

- `POST /api/extract`: parse a JSON `{"text": str}` body (400 on anything else), then call `validate_text`, `Registry`, `ModelSession` and `extract`, the same sequence as the CLI.
- `GET /api/health`: open the `Registry` and return `registry_as_of`, `snapshot_id` and the locality count.

Error mapping (one function, unit-tested):

| Exception | Status | code |
|---|---|---|
| bad JSON / missing `text` / blank (`ConfigurationError` from `validate_text`) | 400 | `invalid_request` |
| `BoundError` from input length | 413 | `input_too_large` |
| other `BoundError` | 422 | `bound_exceeded` |
| `ModelRefusalError` | 422 | `model_refused` |
| `ModelError` | 502 | `model_error` |
| `RegistryError`, `ConfigurationError` from env, anything else | 500 | `internal_error` |
| health: registry missing/unreadable | 503 | `registry_unavailable` |

Input-length detection stays in `validate_text`. The handler distinguishes it by calling `validate_text` itself before opening the model session, so no new exception type is needed.

Each handler thread opens its own `Registry` on first use and keeps it in a `threading.local`, because opening and re-verifying the nationwide snapshot costs about 85 ms while a lookup costs about 0.25 ms. The Python worker runs synchronous handlers on a thread pool, and a `Registry` must not be shared between those threads. With the default `check_same_thread=True`, a shared connection raises `ProgrammingError`. Disabling that check is not enough either: Python's `sqlite3` module reuses one prepared statement for identical SQL, so concurrent lookups interleave and fail with `InterfaceError` or return corrupted rows, which a test reproduced. `Registry` therefore stays unchanged and confined to the thread that opened it. A thread's cache is filled only after a successful open, so a failed open is retried on that thread's next request. The cost is one open per pool thread on its first request. Alternatives: one shared `Registry` with a lock around each query, which changes the library for a concern only the Function has, and opening a `Registry` per request, which adds about 85 ms to every call. `ModelSession` stays per request because it tracks the per-document call budget. Because `max_retries=0`, two calls at 60 s each give a worst case of about 120 s, well under the 230 s HTTP front-end limit. `functionTimeout` is set to 4 minutes.

Logging records request size, status, error code, latency, call count and usage taken from `ModelSession.calls`. It never records `text` or payloads. App Insights request/dependency telemetry does not capture bodies by default, and nothing must turn that on.

### D4. Credential seam in `ModelSession`

`ModelSession` gains an optional `credential_factory` (default: the current `AzureCliCredential(process_timeout=...)`). The function passes `ManagedIdentityCredential()`. The CLI, acceptance runner and existing tests keep the default, so their behavior and `definition_hashes` inputs change only by this one parameter.

Alternative: `DefaultAzureCredential` everywhere. It was rejected because its probing chain can pick up unexpected identities in CI and locally, while the extractor deliberately uses one explicit identity.

Changing `model.py` changes the acceptance report's definition hashes. That is expected and noted in the README.

### D5. Infrastructure (new file `infra/cityextractor.tf`)

- **Plan and app:** `azurerm_service_plan` FC1 plus `azurerm_function_app_flex_consumption` with `runtime_name = "python"`, `runtime_version = "3.13"`, `instance_memory_in_mb = 2048`, a system-assigned identity, `https_only`, and a low `maximum_instance_count` (e.g. 10) to cap runaway spend. A FC1 plan hosts one app, hence a separate plan.
- **Storage:** a dedicated storage account with its own deployment container. Host storage uses the same connection-string workaround as `fun_sejmlive`, and the TODO is kept. The account is dedicated because host IDs are truncated to 32 characters, and two apps sharing host storage with similar long names can collide.
- **App settings:** `CITY_MODEL_ENDPOINT` and `CITY_MODEL_DEPLOYMENT` from the existing `foundry_agent` locals, `CITY_REGISTRY_PATH`, and the App Insights connection string (shared component).
- **Model access:** `azurerm_role_assignment` `Cognitive Services OpenAI User` for the app identity on `azapi_resource.foundry_agent_account`. That account is the same one the CI acceptance uses. It is deliberately not `foundry_location`, which is key-based and serves the Java adapter.
- **Function key:** a `random_password` (no special characters) is stored as a Key Vault secret `cityextractor-function-key` and registered as the host key `default-client` through `azapi_resource_action` (`PUT .../host/default/functionKeys/default-client`). Terraform owns the key and Key Vault holds the copy a future caller will reference. Rotation means tainting `random_password`.
- **GitHub (prod environment):** a secret `CITYEXTRACTOR_FUNCTIONAPP_NAME` and a variable `CITYEXTRACTOR_HOSTNAME`.
- **Outputs:** app name, hostname, principal ID, Key Vault secret versionless ID.
- **Tests:** `infra/tests/cityextractor.tftest.hcl` asserting the runtime, role scope, and that no key-based model settings exist.

### D6. CI/CD (new `.github/workflows/fun_cityextractor-ci.yml`)

- **Trigger:** PR and push to `main` on `fun_cityextractor/**` and the workflow file, plus `workflow_dispatch`. This follows `fun_sejmlive-ci.yml`.
- **`build` job (no Azure):** set up Python 3.13, install, run unit tests, run `scripts/build_registry.py` (which verifies the pinned `snapshot_id`), run `pip install --target .python_packages/lib/site-packages -r requirements.txt` on ubuntu-latest (linux-x64 matches Flex), assemble the package (excluding `tests/`, `acceptance/`, `openspec/`, `registry/sources/` and `.data/`), and upload the artifact.
- **`deploy` job (main only, `environment: prod`, OIDC):** download the artifact, deploy with `Azure/functions-action@v1` to `secrets.CITYEXTRACTOR_FUNCTIONAPP_NAME`, then run a non-billable check. It reads the key with `az functionapp keys list` and calls `GET /api/health` with retry for warm-up. It asserts the returned `snapshot_id` equals `manifest.json.snapshot_id` and checks that `POST /api/extract` without a key returns 401.
- **Acceptance workflow:** paths and `working-directory` change to `fun_cityextractor`. It stays independent of deployment and keeps testing the library path against the fixture registry. A billable smoke test against the deployed endpoint is left out on purpose.
- **`foundry-agent.yml`:** its unittest discovery no longer finds city tests. No change is needed beyond confirming the path filters.
- **Dependabot:** add a `pip` entry for `/fun_cityextractor` (and `/foundry`).

### D7. OpenSpec move

The repository keeps one OpenSpec root per deployable project, so a service's spec lives next to the specs of the code it exposes. Move `foundry/openspec/changes/{add-local-city-simc-extractor,add-live-city-acceptance-ci,add-bounded-rate-limit-retries}` to `fun_cityextractor/openspec/changes/` with `git mv`, and copy `foundry/openspec/config.yaml`. Move this change (`openspec/changes/promote-city-extractor-function`) there in the same step: it was created in the repo-level root only because `fun_cityextractor/openspec/` did not exist yet, and archiving it there puts `city-extraction-service` beside `city-extraction`. Later steps of this change are tracked from the new root. Archive the two completed changes in the new root after the move so `city-extraction` behavior gets a main spec there. Leave `add-bounded-rate-limit-retries` open and add a note that it must be revisited for HTTP timeouts. `foundry/openspec/` remains for the agent.

## Risks / Trade-offs

- [Python cold start plus a 12.6 MB registry on a read-only mount] → The first request is slower. The deploy check retries the health call. Always-ready instances are possible later but not needed now.
- [GUS licence or attribution requirements for redistributing archives] → Record source, date and terms in `registry/provenance.md` before committing the zips. If redistribution turns out not to be permitted, fall back to blob storage (D2 alternative) without spec changes.
- [Function key leakage enables billable calls] → The key lives only in Terraform state, Key Vault and Functions. `maximum_instance_count` limits concurrency. The deployment's TPM quota caps spend. Rotation is done by tainting `random_password`.
- [Shared model deployment quota (acceptance CI, agent smoke test, service)] → Throttling surfaces as 502 `model_error` and is never silent. Retries come later through the deferred retries change.
- [`azapi_resource_action` for host keys depends on the Functions host being up during apply] → Use `depends_on` on the app. If the first apply races, a re-apply converges.
- [Kudu/MSI deploy limitation on Flex] → Use the same connection-string host storage workaround as `fun_sejmlive`.
- [Moving files breaks open branches touching `foundry/city_extractor`] → Merge or rebase them first. `git mv` keeps the history.

## Migration Plan

1. Restructure the code (D1, D4), run tests locally, and build the registry from `foundry/.data/sources` zips into the committed layout.
2. Apply Terraform (`infra/cityextractor.tf`). Review the plan: it is additive only and `fun_sejmlive` is unchanged.
3. Merge to `main`: the new workflow deploys and runs the health check.
4. Verify manually once with a real `POST /api/extract` (billable, deliberate).
5. Rollback: the Function App is standalone with no callers, so disable it or destroy `cityextractor.tf` resources. Code can be reverted with git. The CLI is unaffected throughout.

## Open Questions

- Exact GUS terms text to put in `provenance.md` (affects wording only).
- `maximum_instance_count` value (10 is the proposed start; it can be tuned without spec changes).
