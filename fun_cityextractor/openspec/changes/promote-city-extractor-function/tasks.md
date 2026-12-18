# Tasks

## 1. Move the extractor into `fun_cityextractor/`

- [x] 1.1 `git mv` `foundry/city_extractor`, `foundry/acceptance` and `foundry/tests/test_city_*.py` into `fun_cityextractor/`; add `pytest.ini`, `.gitignore` (`.venv/`, `.data/`, `__pycache__/`, `registry/*.sqlite`, `.python_packages/`, `local.settings.json`) and `requirements.txt` without `azure-ai-projects`; verify `cd fun_cityextractor && PYTHONPATH=. python -m unittest discover -s tests -v` passes
- [x] 1.2 Verify `foundry/` still works without the city code: `PYTHONPATH=foundry python -m unittest discover -s foundry/tests -v` and `python foundry/deploy_agent.py --validate --model sejm-analyst-model` pass
- [x] 1.3 Move the city sections of `foundry/README.md` into `fun_cityextractor/README.md` with commands rewritten to run from `fun_cityextractor/`; leave a one-line pointer in `foundry/README.md` and update the root `README.md`; verify the fixture `import` and offline test commands run exactly as documented
- [x] 1.4 `git mv` the three city changes from `foundry/openspec/changes/` and this change from `openspec/changes/` to `fun_cityextractor/openspec/changes/`, and copy `foundry/openspec/config.yaml`; add a note to `add-bounded-rate-limit-retries/proposal.md` that it is deferred and must be revisited for HTTP timeouts; verify `openspec list --json` from `fun_cityextractor/` lists all four, from `foundry/` lists none of the city changes, and from the repository root no longer lists `promote-city-extractor-function`, and that the moved `tasks.md` keeps tasks 1.1–1.3 checked
- [x] 1.5 Re-point `.github/workflows/city-extraction-acceptance.yml` (paths, `working-directory`, `cache-dependency-path`, artifact path) to `fun_cityextractor`; verify with `actionlint` (or a YAML check) and by grepping that no `foundry/city_extractor|foundry/acceptance` references remain in `.github/`

## 2. Committed registry and build script

- [x] 2.1 Add `fun_cityextractor/registry/sources/2026-01-01/{SIMC,TERC,WMRODZ}.zip` (from the official GUS download), `registry/manifest.json` (date, zip SHA-256s, expected `snapshot_id`) and `registry/provenance.md` (source URLs, effective dates, GUS terms/attribution); verify the zip hashes match the manifest with `sha256sum`
- [x] 2.2 Implement `scripts/build_registry.py` (verify zip hashes, extract to a temp dir, `import_snapshot` to `registry/teryt.sqlite`, fail unless `snapshot_id` equals the manifest); add `tests/test_build_registry.py` with tampered-hash, mismatched-snapshot and existing-output cases; verify the tests pass and a real run produces a database whose `snapshot_id` matches the manifest
- [x] 2.3 Document registry build and refresh (new date folder, manifest update, review expectations) in `fun_cityextractor/README.md`; verify by following the documented steps from a clean checkout

## 3. Credential seam

- [x] 3.1 Add an optional `credential_factory` to `ModelSession`, defaulting to the current `AzureCliCredential(process_timeout=...)`; extend `tests/test_city_model.py` to assert the default stays `AzureCliCredential` and that an injected factory is used and closed; verify all existing tests pass unchanged
- [x] 3.2 Keep `Registry` confined to the thread that opened it (design D3); add a test to `tests/test_city_registry.py` asserting that a lookup from another thread fails with `RegistryError` instead of returning results, so sharing it is caught; verify `city_extractor/registry.py` is unchanged and all existing tests pass
- [x] 3.3 Note in the README that acceptance report definition hashes change with this release; verify the wording is present next to the acceptance section

## 4. Azure Functions app

- [x] 4.1 Add `function_app.py` (v2 model, `AuthLevel.FUNCTION`), `host.json` (`functionTimeout` 00:04:00, no body capture) and `local.settings.json.example`; add `azure-functions` to `requirements.txt`; verify `func start` locally lists `extract` and `health`
- [x] 4.2 Implement `POST /api/extract`: JSON `{"text"}` parsing, `validate_text` before opening the model, per-thread cached read-only `Registry` from `CITY_REGISTRY_PATH` (`threading.local`, stored only after a successful open), per-request `ModelSession` with `ManagedIdentityCredential`, and the error mapping from design D3; add `tests/test_function_app.py` covering 200, 400 (non-JSON, missing/blank text), 413, 422 `bound_exceeded`, 422 `model_refused`, 502 and 500 with a fake model, plus concurrent requests from several threads each using their own `Registry` and a failed open being retried; verify the tests pass
- [x] 4.3 Implement `GET /api/health` (snapshot metadata plus locality count, 503 `registry_unavailable` when the file is missing) and add tests for both; verify they pass and that no model session is created
- [x] 4.4 Add structured logging of size, status, error code, latency, call count and usage; add a test asserting that a failing request's log records do not contain the document text; verify it passes
- [x] 4.5 Document the HTTP API (routes, body, status/error codes, `x-functions-key`, billing and residency note) and local `func start` usage with `AzureCliCredential` vs. managed identity in the README; verify a local `curl` against `func start` matches the documented examples

## 5. Infrastructure

- [x] 5.1 Add `infra/cityextractor.tf`: dedicated storage account and deployment container, FC1 plan, Python 3.13 Flex Function App (system identity, `https_only`, `maximum_instance_count = 10`, app settings `CITY_MODEL_ENDPOINT`/`CITY_MODEL_DEPLOYMENT`/`CITY_REGISTRY_PATH`/App Insights) and the storage role assignments mirroring `fun_sejmlive`; verify `terraform -chdir=infra validate`
- [x] 5.2 Add `Cognitive Services OpenAI User` for the app identity on `azapi_resource.foundry_agent_account`; verify in `terraform plan` that the scope is the `foundry_agent` account and no key-based settings are present
- [ ] 5.3 Add `random_password`, Key Vault secret `cityextractor-function-key` and an `azapi_resource_action` registering it as the host key `default-client`; verify via plan, and after apply with `az functionapp keys list`
- [x] 5.4 Publish `CITYEXTRACTOR_FUNCTIONAPP_NAME` (environment secret) and `CITYEXTRACTOR_HOSTNAME` (variable) to the GitHub deployment environments and add outputs (name, hostname, principal ID, key secret ID); verify they appear in the plan
- [x] 5.5 Add `infra/tests/cityextractor.tftest.hcl` asserting the Python runtime, role scope and instance cap; update `infra/README.md` with the new resources and cost note; verify `terraform -chdir=infra test` passes
- [ ] 5.6 Apply through the normal Terraform Cloud workflow after reviewing that the plan is additive only (no `fun_sejmlive` changes); verify the app exists and `GET /api/health` returns 503 or 404 before the first deploy (host up, no code)

## 6. CI/CD

- [ ] 6.1 Add `.github/workflows/fun_cityextractor-ci.yml` `build` job: Python 3.13, unit tests, `scripts/build_registry.py`, `pip install --target .python_packages/lib/site-packages`, package assembly excluding `tests/`, `acceptance/`, `openspec/`, `registry/sources/` and `.data/`; verify on a PR that the job is green and the artifact contains `function_app.py`, `registry/teryt.sqlite` and `.python_packages`
- [ ] 6.2 Add the `deploy` job (main only, `environment: prod`, OIDC, `Azure/functions-action@v1`) with the post-deploy check: health with warm-up retries, `snapshot_id` equals the manifest, keyless `POST /api/extract` returns 401; verify on the first `main` run
- [x] 6.3 Add Dependabot `pip` entries for `/fun_cityextractor` and `/foundry`; verify `dependabot.yml` validates

## 7. End-to-end verification

- [ ] 7.1 Run one deliberate billable `POST /api/extract` against the deployed app with the key from Key Vault on a public sample (`Interpelacja dotyczy miasta Opole.`); verify a 200 response with Opole's SIMC and the manifest's `snapshot_id`, and that App Insights traces contain no document text
- [ ] 7.2 Run the City extraction acceptance workflow manually on `main`; verify it runs from `fun_cityextractor/` and uploads its report

## Workflow follow-up

- Archive `add-local-city-simc-extractor` and `add-live-city-acceptance-ci` in `fun_cityextractor/openspec`.
- Archive this change after review, from `fun_cityextractor/openspec/`.
- Follow-up change: call the service from `fun_sejmlive` (replacing `FoundryLocationExtractionAdapter`), with Entra app-to-app auth.
- Revisit `add-bounded-rate-limit-retries` for the HTTP context.
