# Example Foundry agent

`sejm-analyst` is a prompt agent that summarizes parliamentary documents supplied
by the caller. It responds in Polish, distinguishes missing information, and has
no browsing, database, Sejm API or publishing tools. It is not connected to the
running Functions application.

The manifest in `agents/sejm-analyst/agent.json` is a small repository-specific
configuration file, not a Foundry or Copilot agent schema. `deploy_agent.py` reads
it and `instructions.md`, builds a `PromptAgentDefinition`, creates an immutable
agent version, and reads that version back from Foundry. No hosted agent,
container registry or `azd` installation is required.

## 1. Provision infrastructure

The existing Terraform root and Terraform Cloud workspace are reused. See
[`infra/README.md`](../infra/README.md) for authentication and GitHub App setup.
Foundry resources are an unconditional part of this infrastructure. Applying
Terraform provisions them alongside the existing application resources and can
incur Azure costs.

Review a Terraform plan and apply it through the existing `infra/` workflow,
using the `onlexnet/sejmstream-dev` Terraform Cloud workspace:

```bash
terraform -chdir=infra init
terraform -chdir=infra plan
terraform -chdir=infra apply
```

These commands use remote execution and the existing workspace credentials.
They plan/apply the **entire** infrastructure root, not just Foundry; review all
changes before approving.

State migration blocks preserve the existing Foundry resources if the previous
count-based configuration was already applied.

`infra/foundry-agent.tf` adds:

- A separate Foundry `AIServices` account with project support, system-assigned
  identity, and key authentication disabled.
- A `sejmstream-agents` project with its own managed identity.
- A model deployment named `sejm-analyst-model`, defaulting to `gpt-4.1-mini`
  version `2025-04-14`, `GlobalStandard`, capacity `10`, in `swedencentral`.
- `Foundry User` at the new account scope for the deployment principal and
  project identity.
- GitHub Environment variables `AZURE_AI_PROJECT_ENDPOINT` and
  `AZURE_AI_MODEL_DEPLOYMENT_NAME` for the existing deployment environments.

The built-in `Foundry User` role is referenced by its stable ID
`53ca6127-db72-4b80-b1b0-d745d6d5456d`, not its former display name
`Azure AI User`. This avoids role lookup failures after display-name changes.

The existing location-extraction account/model and Function App are unchanged.
Check model availability and subscription quota before applying. Override
`foundry_agent_location` or the `foundry_agent_model` object in Terraform Cloud
when necessary. `GlobalStandard` does not guarantee EU-only inference processing.
The public endpoint requires Microsoft Entra authentication; this example does
not provision private networking.

The Terraform principal must be able to create Cognitive Services resources and
role assignments. Register `Microsoft.CognitiveServices` on the subscription if
it is not already registered. The GitHub App needs permission to write Actions
environment variables, in addition to the repository's existing environment and
secret management permissions.

## 2. Deploy through GitHub Actions

After applying Terraform, every push to **main** runs validation and then
deploys the agent, regardless of which files changed. Pull requests affecting
the Foundry sources, infrastructure or workflow run validation only.

Manual deployment remains available through **Actions > Foundry agent >
Run workflow**, selecting **main**. Runs on other branches do not deploy.
The pipeline does not provision infrastructure; apply Terraform before the
first deployment or after infrastructure changes.

The deploy job uses the existing **prod** GitHub Environment and its secrets:
`AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, and `AZURE_SUBSCRIPTION_ID`. Terraform
already maintains these secrets using its deployment principal. That Entra
application must have a federated credential for:

```text
issuer:   https://token.actions.githubusercontent.com
subject:  repo:onlexnet/sejmstream:environment:prod
audience: api://AzureADTokenExchange
```

This is the same environment trust used by `fun_sejmlive-ci.yml`; the example
does not create or alter the application's federated credentials.

The job logs in with OIDC, creates and reads back a new agent version, then
invokes **that exact version** using a synthetic parliamentary document. A
failed, incomplete or empty response fails the job. The response is printed in
the job log. This is a connectivity smoke test, not a semantic quality evaluation.
Every deployment creates a new version, even if the instructions are unchanged.
If the smoke test fails, the created version remains available for diagnosis.

New RBAC assignments can take a few minutes to propagate; rerun the workflow
after propagation if the first deployment returns an authorization error.
Model calls, including the smoke test, incur usage charges.

Open the deployed `sejmstream-agents` project in the Foundry portal and select
**Agents > sejm-analyst** to inspect or test the agent. Treat Git as the source of
truth: portal edits are not synchronized back to this repository.

## Local validation and deployment

Use Python 3.13:

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -r foundry/requirements.txt
PYTHONPATH=foundry python -m unittest discover -s foundry/tests -v
python foundry/deploy_agent.py --validate --model sejm-analyst-model
```

For an actual deployment, sign in with `az login`. The signed-in identity needs
`Foundry User` on the Foundry account (provisioning grants it to the Terraform
deployment identity, not automatically to every developer). Export the endpoint
and deployment name from the Terraform outputs:

```bash
export AZURE_AI_PROJECT_ENDPOINT="$(terraform -chdir=infra output -raw foundry_agent_project_endpoint)"
export AZURE_AI_MODEL_DEPLOYMENT_NAME="$(terraform -chdir=infra output -raw foundry_agent_model_deployment_name)"
python foundry/deploy_agent.py --smoke-test
```

Omit `--smoke-test` to create/read back the version without a model invocation.
For another agent, create another manifest/instructions directory and pass
`--manifest foundry/agents/<name>/agent.json` to the same script.

## References

- [Foundry prompt agents](https://learn.microsoft.com/azure/foundry/agents/concepts/prompt-agents)
- [Create a prompt agent](https://learn.microsoft.com/azure/foundry/agents/quickstarts/prompt-agent)
- [Foundry project ARM definition](https://learn.microsoft.com/azure/templates/microsoft.cognitiveservices/2025-06-01/accounts/projects)

## Local city-to-SIMC extractor

This independent local workflow identifies Polish cities/towns using an explicitly selected current GUS registry snapshot. It does not change `sejm-analyst`, publish an agent, or provision Azure resources. Run the following commands from `foundry/` using Python 3.13 and the dependencies in `requirements.txt`.

### Prepare a registry

Download the official **basic/official** SIMC and TERC full files and the WMRODZ dictionary from [GUS TERYT](https://eteryt.stat.gov.pl/eTeryt/rejestr_teryt/udostepnianie_danych/baza_teryt/uzytkownicy_indywidualni/pobieranie/pliki_pelne.aspx). Unpack their XML files locally. Supported XML is UTF-8 with `catalog` and `row` elements and direct named fields, as used in the official downloads; CSV, incremental updates, legacy column-style XML, and DTD/entity declarations are not supported. Each source is limited to 64 MiB.

Use the effective catalog/row date, **not the archive download date**. SIMC and TERC must share that date; WMRODZ can be older when its type codes remain compatible. Store downloads and generated snapshots in ignored `.data/`, not Git. Nothing downloads or refreshes automatically.

To try the committed ten-locality reference subset, including all exact-name alternatives for its test names:

```bash
python -m city_extractor import \
  --simc acceptance/fixtures/SIMC.xml \
  --terc acceptance/fixtures/TERC.xml \
  --wmrodz acceptance/fixtures/WMRODZ.xml \
  --date 2026-01-01 --output .data/acceptance.sqlite
```

For general document extraction, replace these inputs with full official files and choose another output path. The subset is not a nationwide registry. The importer validates types and references, preserves leading zeros, prints metadata including source SHA-256 hashes and snapshot identity, and atomically publishes a new database. Existing output paths are refused. Extraction opens snapshots read-only; updates require a new path and explicit selection. Source attribution and independent fixture checks are recorded in `acceptance/fixtures/provenance.md`.

### Extract cities locally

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

### Offline and live acceptance tests

Ordinary tests run without Azure credentials or model calls:

```bash
PYTHONPATH=. python -m unittest discover -s tests -v
python deploy_agent.py --validate --model sejm-analyst-model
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

Model calls can vary even with unchanged inputs. A deployment name or returned model identifier may not expose an immutable underlying model version; the report explicitly records that limitation. Inspect multiple deliberately requested runs when evaluating variability, retaining every outcome rather than selecting a passing attempt.

To add or change a fixture, review its expected SIMC IDs, locality types, same-name alternatives, and administrative context directly against the official source, not the extractor's output. Record the review rationale and source provenance, update the fixture version, and regenerate snapshot hashes only when intentionally changing the registry subset. Review all affected expectations when changing the pinned snapshot. The included small subset tests the listed cases, not nationwide extraction recall.

### CI acceptance configuration

The live acceptance workflow uses the existing **prod** GitHub Environment. Apply the reviewed `infra/` configuration through the normal Terraform process before running it: Terraform publishes `CITY_MODEL_ENDPOINT` alongside the existing `AZURE_AI_MODEL_DEPLOYMENT_NAME`. The workflow maps the latter to `CITY_MODEL_DEPLOYMENT`. `CITY_MODEL_ENDPOINT` is the account's `https://<account-name>.openai.azure.com/openai/v1/` inference URL, not `AZURE_AI_PROJECT_ENDPOINT`.

Authentication reuses the environment's `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, and `AZURE_SUBSCRIPTION_ID` secrets with Azure OIDC login and the existing `repo:onlexnet/sejmstream:environment:prod` federated trust. The resulting Azure CLI identity must have model inference data access, such as `Cognitive Services OpenAI User` or another role granting those actions; local developer access does not prove CI access. Missing configuration, trust, or permissions fails the job explicitly. The acceptance workflow does not apply Terraform, grant roles, create Azure resources, or deploy agents.

### Run acceptance in GitHub Actions

`.github/workflows/city-extraction-acceptance.yml` runs the **City extraction acceptance** workflow on pushes to `main` affecting extractor code, acceptance fixtures, tests, Python requirements, the relevant Foundry infrastructure files, or the workflow itself. For an explicit run, select **Actions > City extraction acceptance > Run workflow > main**. Manual runs selecting another branch skip the credentialed job; pull requests do not trigger this workflow. Existing offline PR checks and the separate summarizer deployment/smoke-test workflow remain unchanged. Live acceptance failure fails its own workflow but does not gate deployment or automatically become a required PR check.

Each run executes offline tests, builds SQLite from the committed XML, verifies the pinned manifest, and uses the existing real model endpoint. Calls are billable: the current 11 cases permit at most 22 model requests, paced 20 seconds apart with 1,024 output tokens per request and a 20-minute job timeout. Acceptance runs share a fixed concurrency group without canceling an active run. GitHub may replace older pending runs when newer runs arrive; this is not a guarantee to evaluate every intervening commit. Other clients and the separate deployment smoke test can still compete for the same quota.

Download **city-extraction-acceptance-&lt;run-id&gt;-&lt;attempt&gt;** from the workflow run's **Artifacts** section. Its JSON report is retained for 14 days and records provenance, exact-result differences, errors, request settings, and usage. Upload is attempted even after failure. The explicitly opted-in embedded-instructions case may pass with `accepted_refusal: true`; this is a safe provider refusal, not successful city extraction. All other execution failures and incorrect results fail the run without automatic retries.

For missing configuration or OIDC errors, inspect the failed setup step; a failure before report creation has no JSON artifact. For inference failures, inspect the report and distinguish authorization, throttling, and incomplete-response errors from semantic differences. Deliberate reruns create a distinct attempt artifact; do not discard earlier failures. Local validation does not establish that the GitHub-hosted CI identity has working access: verify the actual workflow and artifact after publishing the changes and applying the endpoint configuration.
