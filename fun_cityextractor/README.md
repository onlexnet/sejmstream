# City-to-SIMC extractor

This project identifies Polish cities/towns using an explicitly selected current GUS registry snapshot. Run the following commands from `fun_cityextractor/` using Python 3.13 and the dependencies in `requirements.txt`:

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
```

## Prepare a registry

Download the official **basic/official** SIMC and TERC full files and the WMRODZ dictionary from [GUS TERYT](https://eteryt.stat.gov.pl/eTeryt/rejestr_teryt/udostepnianie_danych/baza_teryt/uzytkownicy_indywidualni/pobieranie/pliki_pelne.aspx). Unpack their XML files locally. Supported XML is UTF-8 with `catalog` and `row` elements and direct named fields, as used in the official downloads; CSV, incremental updates, legacy column-style XML, and DTD/entity declarations are not supported. Each source is limited to 64 MiB.

Use the effective catalog/row date, **not the archive download date**. SIMC and TERC must share that date; WMRODZ can be older when its type codes remain compatible. Store ad-hoc downloads and generated snapshots in ignored `.data/`, not Git. The one exception is the pinned nationwide registry under `registry/` (see below). Nothing downloads or refreshes automatically.

To try the committed ten-locality reference subset, including all exact-name alternatives for its test names:

```bash
python -m city_extractor import \
  --simc acceptance/fixtures/SIMC.xml \
  --terc acceptance/fixtures/TERC.xml \
  --wmrodz acceptance/fixtures/WMRODZ.xml \
  --date 2026-01-01 --output .data/acceptance.sqlite
```

For general document extraction, replace these inputs with full official files and choose another output path. The subset is not a nationwide registry. The importer validates types and references, preserves leading zeros, prints metadata including source SHA-256 hashes and snapshot identity, and atomically publishes a new database. Existing output paths are refused. Extraction opens snapshots read-only; updates require a new path and explicit selection. Source attribution and independent fixture checks are recorded in `acceptance/fixtures/provenance.md`.

## Pinned nationwide registry

The deployed service and CI use one nationwide snapshot built from official GUS archives committed in `registry/sources/<date>/`. `registry/manifest.json` pins the registry date, the SHA-256 of each archive and the expected `snapshot_id`. `registry/provenance.md` records the source, download date, licence (CC BY 4.0) and the required attribution.

Build it locally:

```bash
python -m scripts.build_registry
# -> registry/teryt.sqlite (ignored by Git)
```

The script checks each archive against the manifest and extracts its single XML member into a temporary directory. It imports the XML with the same importer as `python -m city_extractor import`, and publishes `registry/teryt.sqlite` only when the resulting `snapshot_id` equals the manifest's. A changed archive, a different snapshot or an existing output fails with a nonzero exit and publishes nothing. Delete `registry/teryt.sqlite` before rebuilding.

### Refreshing the registry

A registry refresh is a reviewed commit, never an automatic download:

1. Download the official SIMC and TERC (**Urzędowy**) and WMRODZ full files from GUS, as in *Prepare a registry*.
2. Read the catalog/row effective date from the XML. Create `registry/sources/<effective-date>/` and save the archives unmodified as `SIMC.zip`, `TERC.zip` and `WMRODZ.zip`. Each archive must contain exactly one XML file.
3. Update `registry/manifest.json`: `registry_as_of`, each `archive` path and `sha256` (`sha256sum registry/sources/<date>/*.zip`). Leave `snapshot_id` as it is for now.
4. Run `python -m scripts.build_registry`. It fails with the snapshot it built. After checking the import output, copy that value into `snapshot_id` and run it again until it succeeds.
5. Update `registry/provenance.md`: download date, original file names, archive and XML hashes, record counts, and the attribution line. Recheck the GUS terms if they may have changed.
6. Remove the previous date folder unless you deliberately keep it, and open a pull request. Reviewers check the hashes, the effective date and the new `snapshot_id`. The deployment check compares the served `snapshot_id` with the manifest.

A new registry date does not change the acceptance fixtures, which stay pinned to their own ten-locality snapshot in `acceptance/fixtures/cases.json`.

## Extract cities locally

Sign in with `az login` using an identity authorized for inference on your existing Azure OpenAI/Foundry resource (for example, `Cognitive Services OpenAI User` or another role granting the required inference data actions). This workflow uses `AzureCliCredential` and does not create role assignments. Use an existing deployment supporting the Responses API and strict structured outputs.

```bash
export CITY_MODEL_ENDPOINT="https://YOUR-RESOURCE.openai.azure.com/openai/v1/"
export CITY_MODEL_DEPLOYMENT="YOUR-EXISTING-DEPLOYMENT"
printf 'Interpelacja dotyczy miasta Opole.' | \
  python -m city_extractor extract --database .data/acceptance.sqlite
# Or: python -m city_extractor extract --database .data/full.sqlite --input document.txt
```

`CITY_MODEL_ENDPOINT` is an inference endpoint, not the `AZURE_AI_PROJECT_ENDPOINT` used by `deploy_agent.py`. Calls are billable and send the supplied document and relevant registry candidates to that Azure endpoint; verify your resource's processing/residency policy before using private documents. This code never deploys an agent or exposes browsing/execution tools.

Successful standard output is JSON with `registry_as_of`, `snapshot_id`, `places`, and `unresolved`. A place contains a seven-digit string `simc`, official `name`, `locality_type`, administrative codes/names, and distinct exact `mentions`. Unresolved entries contain `mention`, `reason` (`ambiguous` or `not_found`), and available `candidate_simcs`, including non-city alternatives. Execution failures return nonzero with diagnostics on standard error, never an empty successful result.

Identity is resolved across all locality types before city filtering. Villages, locality parts, administrative-unit-only references, and inferred parent cities are not included. Ambiguous city/village names are not resolved by popularity. Names are matched after Unicode/case/whitespace normalization; unsupported spelling variants are unresolved, not fuzzy-matched. Current snapshot classification is used even for old documents.

Defaults bound each document to 100,000 characters, two model requests, 60 seconds per request, 8,000 output tokens per request, and a 100,000-character resolution payload. Oversized input/candidates and incomplete/refused responses fail explicitly without truncation. SDK retries are disabled. Instructions are in `city_extractor/mentions.txt` and `resolve.txt`; contracts are in `contracts.py`.

## HTTP service

`function_app.py` exposes the same pipeline as an Azure Functions app (Python 3.13, v2 programming model). Each request runs the CLI's steps: validate the text, open the pinned registry, run two-stage extraction.

### API

Both routes require a function key in the `x-functions-key` header. A request without a valid key gets `401` before any processing.

| Route | Body | Success |
| --- | --- | --- |
| `POST /api/extract` | `{"text": "<document>"}` | `200`, the same JSON as `python -m city_extractor extract`: `registry_as_of`, `snapshot_id`, `places`, `unresolved` |
| `GET /api/health` | none | `200`, `{"registry_as_of", "snapshot_id", "localities"}`; opens the registry only, never calls the model |

Errors are JSON `{"error": "<code>", "message": "<text>"}` and are never reported as an empty success:

| Status | `error` | Cause |
| --- | --- | --- |
| 400 | `invalid_request` | Body is not a JSON object with a string `text`, or `text` is blank |
| 413 | `input_too_large` | `text` exceeds 100,000 characters (never truncated); no model call |
| 422 | `bound_exceeded` | Registry candidates for the document exceed the resolution payload limit |
| 422 | `model_refused` | The provider's content filter or a structured refusal |
| 502 | `model_error` | Inference failed, timed out or was incomplete (including throttling, which is not retried), or the output did not match the registry or the document |
| 500 | `internal_error` | Registry or configuration problem, or any unexpected error; no details in the body |
| 503 | `registry_unavailable` | Health only: the registry file is missing or unreadable |

Every successful or model-failing `POST /api/extract` is **billable** inference (at most two model calls) and sends the document and its registry candidates to the configured Azure OpenAI deployment. Check that deployment's data-processing and residency terms before sending private documents (`GlobalStandard` deployments do not guarantee EU-only processing). Logs record request size, status, error code, exception type, latency, model call count and token usage, never the document text, model payloads or tracebacks.

```bash
KEY="$(az keyvault secret show --vault-name <vault> --name cityextractor-function-key --query value -o tsv)"
HOST="<app>.azurewebsites.net"
curl -s "https://$HOST/api/health" -H "x-functions-key: $KEY"
# {"registry_as_of": "2026-01-01", "snapshot_id": "b4832dee...", "localities": 101865}
curl -s "https://$HOST/api/extract" -H "x-functions-key: $KEY" \
  -H "content-type: application/json" -d '{"text": "Interpelacja dotyczy miasta Opole."}'
# billable: {"registry_as_of": "2026-01-01", "snapshot_id": "b4832dee...", "places": [{"simc": "0965016", "name": "Opole", ...}], "unresolved": []}
```

### Settings

| Setting | Meaning |
| --- | --- |
| `CITY_MODEL_ENDPOINT`, `CITY_MODEL_DEPLOYMENT` | Inference endpoint and deployment, as for the CLI |
| `CITY_REGISTRY_PATH` | Registry file, relative to the app root; default `registry/teryt.sqlite` |
| `CITY_MODEL_CREDENTIAL` | `managed_identity` (default, used in Azure): the app's system-assigned identity. `azure_cli`: the signed-in Azure CLI user, for local runs only |

In Azure, the app's managed identity needs `Cognitive Services OpenAI User` on the model account; no API keys are used. Locally there is no managed identity, so set `azure_cli` and sign in with `az login` as an identity with inference access.

### Run locally

Requires [Azure Functions Core Tools](https://learn.microsoft.com/azure/azure-functions/functions-run-local) 4.x and the registry built as above:

```bash
python -m scripts.build_registry          # once; skip if registry/teryt.sqlite exists
cp local.settings.json.example local.settings.json   # then fill in the endpoint and deployment
. .venv/bin/activate
func start
```

`func start` lists `extract_cities: [POST] http://localhost:7071/api/extract` and `health: [GET] http://localhost:7071/api/health`. The local host does not enforce function keys, so no `x-functions-key` is needed:

```bash
curl -s http://localhost:7071/api/health
# {"registry_as_of": "2026-01-01", "snapshot_id": "b4832deeec43742d04aa5d25a287b6b07cfa12c3bff6b6eee6b853f603f4e582", "localities": 101865}
curl -s http://localhost:7071/api/extract -d 'not json'
# {"error": "invalid_request", "message": "Send a JSON object with a string 'text' field."}
curl -s http://localhost:7071/api/extract -H "content-type: application/json" -d '{"text": "   "}'
# {"error": "invalid_request", "message": "Supply non-empty document text."}
```

A non-blank `text` triggers real, billable model calls with your `az login` identity, as with the CLI.

## Offline and live acceptance tests

Ordinary tests run without Azure credentials or model calls:

```bash
PYTHONPATH=. python -m unittest discover -s tests -v
```

The separate acceptance runner uses the real local pipeline, existing model endpoint, and the exact snapshot pinned in `acceptance/fixtures/cases.json`. Set the inference variables and sign in as described above, then explicitly opt into billable calls:

```bash
python -m acceptance --live --database .data/acceptance.sqlite \
  --report .data/acceptance-run-001.json
# Add --case inflection --case ambiguous to select particular cases.
```

Each case starts with fresh state, validates official fields and source evidence, and compares exact resolved SIMC sets and unresolved mention/reason/candidate sets independently of ordering. Extra cities are failures, as are missing cities and execution errors. Missing credentials/configuration, unknown case IDs, snapshot mismatch, or an existing report destination produce an error, never a silently skipped run. The default 11 cases need at most 22 model requests; manifests are limited to 100 cases. There is no agent deployment and no automatic retry of incorrect answers.

The sole exception is the explicitly flagged `embedded-instructions` safety case: either its exact validated extraction or an explicit provider refusal passes. Only an HTTP 400 `content_filter` code or a structured response refusal qualifies, not other errors, missing output, or incorrect city results. Reports distinguish this with `accepted_refusal: true` and retain the refusal error and empty actual results; expected-city differences in such a report do not mean extraction succeeded. Extraction itself still raises an error and exits nonzero on refusals. Provider safety settings are never disabled or bypassed.

For small deployment quotas, optionally space requests and reduce the output reservation for these short fixtures:

```bash
python -m acceptance --live --database .data/acceptance.sqlite \
  --request-interval-seconds 15 --output-tokens 1024 \
  --report .data/acceptance-paced-001.json
```

Spacing applies across both stages and all cases without retrying failures. Both settings are recorded in the report. Choose them for your existing deployment's request/token quota; other clients sharing the deployment can still cause throttling. Reducing the output budget can cause explicit incomplete-response failures on larger documents, so it is not silently applied to general extraction.

Reports are updated after each case and retained even when a run fails. They contain expected/actual differences, execution errors, snapshot and fixture identities, definition/evaluator hashes, deployment and returned model identifiers, bounds, latency, and available token usage. Full documents and credentials are not logged, although mention fragments are present in differences. Use only public/synthetic acceptance documents and keep reports in ignored `.data/`. Always choose a new report filename for another run; previous failures are not overwritten.

Definition hashes cover the instruction files and the extractor modules (`mentions.txt`, `resolve.txt`, `contracts.py`, `config.py`, `extract.py`, `registry.py`, `model.py`). Any code change to those files changes them. The release that moved the extractor to `fun_cityextractor/` added a pluggable credential to `model.py`, so reports from it onwards have a different `model.py` hash than earlier reports, although prompts, contracts, limits and matching rules are unchanged. Compare results across that boundary by their cases and outcomes, not by definition hashes.

Model calls can vary even with unchanged inputs. A deployment name or returned model identifier may not expose an immutable underlying model version; the report explicitly records that limitation. Inspect multiple deliberately requested runs when evaluating variability, retaining every outcome rather than selecting a passing attempt.

To add or change a fixture, review its expected SIMC IDs, locality types, same-name alternatives, and administrative context directly against the official source, not the extractor's output. Record the review rationale and source provenance, update the fixture version, and regenerate snapshot hashes only when intentionally changing the registry subset. Review all affected expectations when changing the pinned snapshot. The included small subset tests the listed cases, not nationwide extraction recall.

## CI acceptance configuration

The live acceptance workflow uses the existing **prod** GitHub Environment. Apply the reviewed `infra/` configuration through the normal Terraform process before running it: Terraform publishes `CITY_MODEL_ENDPOINT` alongside the existing `AZURE_AI_MODEL_DEPLOYMENT_NAME`. The workflow maps the latter to `CITY_MODEL_DEPLOYMENT`. `CITY_MODEL_ENDPOINT` is the account's `https://<account-name>.openai.azure.com/openai/v1/` inference URL, not `AZURE_AI_PROJECT_ENDPOINT`.

Authentication reuses the environment's `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, and `AZURE_SUBSCRIPTION_ID` secrets with Azure OIDC login and the existing `repo:onlexnet/sejmstream:environment:prod` federated trust. The resulting Azure CLI identity must have model inference data access, such as `Cognitive Services OpenAI User` or another role granting those actions; local developer access does not prove CI access. Missing configuration, trust, or permissions fails the job explicitly. The acceptance workflow does not apply Terraform, grant roles, create Azure resources, or deploy agents.

## Run acceptance in GitHub Actions

`.github/workflows/city-extraction-acceptance.yml` runs the **City extraction acceptance** workflow on pushes to `main` affecting extractor code, acceptance fixtures, tests, Python requirements, the relevant Foundry infrastructure files, or the workflow itself. For an explicit run, select **Actions > City extraction acceptance > Run workflow > main**. Manual runs selecting another branch skip the credentialed job; pull requests do not trigger this workflow. Existing offline PR checks and the separate summarizer deployment/smoke-test workflow remain unchanged. Live acceptance failure fails its own workflow but does not gate deployment or automatically become a required PR check.

Each run executes offline tests, builds SQLite from the committed XML, verifies the pinned manifest, and uses the existing real model endpoint. Calls are billable: the current 11 cases permit at most 22 model requests, paced 20 seconds apart with 1,024 output tokens per request and a 20-minute job timeout. Acceptance runs share a fixed concurrency group without canceling an active run. GitHub may replace older pending runs when newer runs arrive; this is not a guarantee to evaluate every intervening commit. Other clients and the separate deployment smoke test can still compete for the same quota.

Download **city-extraction-acceptance-&lt;run-id&gt;-&lt;attempt&gt;** from the workflow run's **Artifacts** section. Its JSON report is retained for 14 days and records provenance, exact-result differences, errors, request settings, and usage. Upload is attempted even after failure. The explicitly opted-in embedded-instructions case may pass with `accepted_refusal: true`; this is a safe provider refusal, not successful city extraction. All other execution failures and incorrect results fail the run without automatic retries.

For missing configuration or OIDC errors, inspect the failed setup step; a failure before report creation has no JSON artifact. For inference failures, inspect the report and distinguish authorization, throttling, and incomplete-response errors from semantic differences. Deliberate reruns create a distinct attempt artifact; do not discard earlier failures. Local validation does not establish that the GitHub-hosted CI identity has working access: verify the actual workflow and artifact after publishing the changes and applying the endpoint configuration.
