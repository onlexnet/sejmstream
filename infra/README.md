# Terraform Cloud execution

Terraform in `infra/` is configured for remote execution in the `onlexnet/sejmstream-dev` Terraform Cloud workspace.

## Required setup

1. Create the `sejmstream-dev` workspace in the `onlexnet` organization.
2. In the Terraform Cloud workspace, configure Azure authentication. Remote runs cannot use a local `az login`.
3. Add Terraform variables from `terraform.tfvars.example` as workspace variables or `TF_VAR_*` environment variables.

## Azure authentication options

Use one of these workspace configurations.

### Option 1: HCP Terraform dynamic credentials (recommended)

Configure Azure workload identity trust for the `onlexnet/sejmstream-dev` workspace, then add these workspace environment variables:

- `TFC_AZURE_PROVIDER_AUTH=true`
- `TFC_AZURE_RUN_CLIENT_ID=<azure-app-client-id>`
- `ARM_SUBSCRIPTION_ID=<azure-subscription-id>`
- `ARM_TENANT_ID=<azure-tenant-id>`

This avoids storing a long-lived Azure client secret in Terraform Cloud.

### Option 2: Azure service principal secret

Add these workspace environment variables:

- `ARM_CLIENT_ID`
- `ARM_CLIENT_SECRET`
- `ARM_SUBSCRIPTION_ID`
- `ARM_TENANT_ID`

## Troubleshooting

- If a remote run fails with `unable to build authorizer for Resource Manager API: no Authorizer could be configured`, the workspace is missing valid Azure authentication environment variables.
- If a remote run fails with `exec: "az": executable file not found in $PATH`, the workspace does not have Terraform Cloud-compatible Azure credentials configured yet.
- The `azurerm` provider is set with `use_cli = false`, so remote runs will not try to authenticate through Azure CLI.

## GitHub environment secrets (Terraform-managed)

The deployment workflow now expects the Azure login secrets to be available as GitHub Environment secrets for the `prod` environment. The `infra/` Terraform configuration can create and keep those secrets aligned with the current Function App name and Azure tenant/subscription IDs by using GitHub App authentication.

For GitHub environment and secret management, configure the GitHub provider with a GitHub App (`github_app_id`, `github_app_installation_id`, `github_app_pem`) instead of a personal access token.

Use this flow instead of manually populating repo secrets in GitHub UI:

```bash
export TF_VAR_github_owner="onlexnet"
export TF_VAR_github_repo="sejmstream"
export TF_VAR_github_app_id="<github-app-id>"
export TF_VAR_github_app_installation_id="<github-app-installation-id>"
export TF_VAR_github_app_pem="$(cat /path/to/github-app-private-key.pem)"

cd infra
terraform plan
terraform apply
```

## Upgrade checks and workflow behavior

The `Foundry agent` workflow checks formatting, validates the configuration and
runs all mocked Terraform tests on Terraform 1.17.0. It also validates the
configuration on the declared minimum, Terraform 1.8.0. Both versions use the
committed provider lock file; the 1.8 checks exclude test files because they use
newer mocking features. These offline checks use real providers for validation
but do not access Azure or the HCP workspace. The mocked tests target resource
subsets to avoid the live Key Vault import; they cannot check provider APIs,
state migration or the entire graph. CI does not run a remote plan.

For each Terraform or provider upgrade:

1. Change one provider at a time where practical and commit the updated
   `.terraform.lock.hcl`. For a Terraform CLI upgrade, update the version in the
   workflow as well and run the offline checks with that candidate.
2. Before applying, run and review a plan against the HCP workspace, especially
   deletes, replacements, imports, unknown values and changes to secrets,
   identities and persistent resources. CI does not run this plan.
3. The HCP workspace chooses the Terraform version used for **remote**
   execution independently of the GitHub Actions CLI version. Coordinate its
   version change and review the plan with the intended remote version before
   applying. Never assume an older Terraform version can read state written by
   a newer one.
4. Apply only after approval. Verify Function App startup, queue processing,
   scheduler and Key Vault access, and Foundry inference. The existing Foundry
   deployment smoke test and City extraction acceptance workflow exercise
   parts of this path; the latter invokes the live model.
5. Run a fresh `terraform plan -detailed-exitcode` against the HCP workspace
   and investigate any remaining changes (exit 0 means no changes, 2 means
   changes, and 1 means an error).

The workflow does not automatically apply infrastructure. Local `terraform
plan` and `terraform apply` execute remotely because of the `cloud` block in
`providers.tf`.

## Location extraction model deployment

The `location-extraction` deployment uses `GlobalStandard`. The default model,
`gpt-4.1-nano` version `2025-04-14`, does not support regional `Standard`
deployments in West Europe. Model availability and quota were checked against
Azure before selecting the supported SKU.

`GlobalStandard` can process prompts and responses outside the account's region,
including outside the EU. The model, deployment name and configured capacity
remain unchanged.

## fun_sejmlive Function App resources

`infra/main.tf` now provisions the Azure resources required by the demo `fun_sejmlive` Durable Functions module:

- Flex Consumption Function service plan (`azurerm_service_plan`, SKU `FC1`)
- Dedicated storage account for Function host bookkeeping and deployment artifacts (`azurerm_storage_account`)
- Durable Task Scheduler backend (`azapi_resource.durable_task_scheduler`) with task hub (`azapi_resource.durable_task_scheduler_task_hub`)
- Linux Function App Flex Consumption on Java 25 (`azurerm_function_app_flex_consumption`)
- System-assigned managed identity on the Function App
- Azure Storage Queue resources for interpellation publish flow:
   - main queue (`azurerm_storage_queue.interpellation_publish`)
   - dead-letter queue (`azurerm_storage_queue.interpellation_publish_dead_letter`)
- Azure Storage Queue resource for collect-orchestrator outbound events:
   - queue (`azurerm_storage_queue.collect_orchestrator`)
- Storage data-plane role assignments for that identity:
   - `Storage Blob Data Contributor`
   - `Storage Queue Data Contributor`
   - `Storage Table Data Contributor`
- Durable Task Scheduler RBAC assignment for Function App identity:
   - `Durable Task Data Contributor` (task hub scope)
- Storage blob data-plane role assignment for the deployment principal (`data.azurerm_client_config.current.object_id`) used by the GitHub OIDC deploy job
- Key Vault secret read access for the Function App managed identity via `azurerm_key_vault_access_policy.function_app`
- Application Insights telemetry enabled by default for the Function App runtime
- Diagnostic settings routing Function logs and metrics to Log Analytics

The Function App runtime settings include:

- host storage via `AzureWebJobsStorage` (connection string)
- scheduler connection via `DURABLE_TASK_SCHEDULER_CONNECTION_STRING`
- task hub selection via `TASKHUB_NAME` (`function_durable_hub_name`)

For interpellation queue processing, the Function App app settings are also set from Terraform variables:

- `INTERPELLATION_PUBLISH_QUEUE_NAME`
- `INTERPELLATION_PUBLISH_DEAD_LETTER_QUEUE_NAME`
- `INTERPELLATION_PUBLISH_MAX_ATTEMPTS` (default `5`)
- `INTERPELLATION_PUBLISH_RETRY_DELAY_SECONDS`
- `INTERPELLATION_PUBLISH_BACKOFF_MULTIPLIER`
- `INTERPELLATION_PUBLISH_MAX_RETRY_DELAY_SECONDS`

For collect-orchestrator queue publishing, the Function App app settings include:

- `COLLECT_ORCHESTRATOR_QUEUE_NAME`

### Queue RBAC assessment

No additional RBAC role assignments are required for runtime queue access. Existing role assignment `azurerm_role_assignment.function_storage_queue_data_contributor` grants the Function App managed identity `Storage Queue Data Contributor` on the storage account scope, which covers read/write/dequeue operations on both publish queues.

## City extractor Function App resources

`infra/cityextractor.tf` provisions the HTTP service in [`fun_cityextractor/`](../fun_cityextractor/README.md). It is additive and does not change `fun_sejmlive` resources:

- A dedicated `FC1` plan (`sejmstr-dev-cityx-plan-flex`); a Flex Consumption plan hosts one app.
- A dedicated host storage account with a `function-deploy` container. Host storage uses the same connection-string workaround as `fun_sejmlive` (see the TODO in `main.tf`), plus the same blob, queue and table role assignments for the app identity and blob access for the deployer.
- A Python 3.13 Flex Consumption Function App with a system-assigned identity, `https_only`, 2048 MB instances and `maximum_instance_count` from `cityextractor_maximum_instance_count` (default 10). App settings point `CITY_MODEL_ENDPOINT` and `CITY_MODEL_DEPLOYMENT` at the Entra-only `foundry_agent` account and its `sejm-analyst-model` deployment, set `CITY_MODEL_CREDENTIAL=managed_identity` and `CITY_REGISTRY_PATH`, and reuse the shared Application Insights component.
- `Cognitive Services OpenAI User` for the app identity on the `foundry_agent` account. There are no model API keys; the key-based `foundry_location` account is not used.
- A generated function key: `random_password` is stored as Key Vault secret `cityextractor-function-key` and registered as the host key `default-client` through `azapi_resource_action`. Registration needs the Functions host to be running; if the first apply races app creation, apply again. To rotate, replace the password (`terraform apply -replace=random_password.cityextractor_function_key`).
- GitHub environment secret `CITYEXTRACTOR_FUNCTIONAPP_NAME` and variable `CITYEXTRACTOR_HOSTNAME` for each deployment environment, used by `fun_cityextractor-ci.yml`.

Cost: the plan, storage and idle app cost little, but every `POST /api/extract` is billable model inference on the `foundry_agent` deployment, and it shares that deployment's quota with the agent smoke test and the acceptance workflow. The instance cap and the deployment's tokens-per-minute quota bound spend if the function key leaks. Health checks and deployment never call the model.

## Phase 1 baseline confirmation

The current hosting baseline has been verified against the repo state and matches the existing `fun_sejmlive` runtime contract:

- Flex Consumption plan (`sku_name = "FC1"`) with Java 25 runtime on `azurerm_function_app_flex_consumption`.
- System-assigned managed identity plus storage RBAC for blobs, queues, and tables.
- Durable host app settings in `infra/main.tf`:
  - `FUNCTIONS_WORKER_RUNTIME=java`
   - `AzureWebJobsStorage = azurerm_storage_account.function_app.primary_connection_string`
   - `DURABLE_TASK_SCHEDULER_CONNECTION_STRING = Endpoint=<scheduler-endpoint>;Authentication=ManagedIdentity`
   - `TASKHUB_NAME = var.function_durable_hub_name` (default `SejmApiDemoHub`)
- Diagnostic settings routed to the shared Log Analytics workspace.

Verified commands from this baseline review:

- `terraform fmt -check -recursive && terraform validate` → passed
- `terraform plan -refresh=false -no-color` → remote plan is additive for the current hosting resources
- `mvn -B -q -pl fun_sejmlive -am test && mvn -B -q -pl fun_sejmlive -am -DskipTests package` → passed

No phase 1 infrastructure changes are required beyond this documented baseline confirmation.

Phase 2 hardening adds explicit Key Vault secret read access for the Function App managed identity and Application Insights runtime telemetry.

## Relevant non-secret outputs

Use these outputs to discover the deployed Function infrastructure without exposing secrets:

- `function_app_name`
- `function_app_default_hostname`
- `function_app_id`
- `function_service_plan_name`
- `function_service_plan_id`
- `function_storage_account_name`
- `function_storage_account_id`
- `function_storage_blob_service_endpoint`
- `function_storage_queue_service_endpoint`
- `function_storage_table_service_endpoint`
- `durable_task_scheduler_name`
- `durable_task_scheduler_endpoint`
- `durable_task_hub_name`
- `interpellation_publish_queue_name`
- `interpellation_publish_queue_url`
- `interpellation_publish_dead_letter_queue_name`
- `interpellation_publish_dead_letter_queue_url`
- `collect_orchestrator_queue_name`
- `collect_orchestrator_queue_url`
- `cityextractor_function_app_name`
- `cityextractor_function_app_hostname`
- `cityextractor_function_app_principal_id`
- `cityextractor_function_key_secret_versionless_id` (Key Vault secret ID, not the key)

Example:

```bash
terraform output -raw function_app_name
terraform output -raw function_app_default_hostname
terraform output -raw function_storage_account_name
terraform output -raw interpellation_publish_queue_name
terraform output -raw interpellation_publish_dead_letter_queue_name
terraform output -raw collect_orchestrator_queue_name
terraform output -raw collect_orchestrator_queue_url
```

## Queue/retry Terraform variables

The interpellation publish queue resources and retry behavior can be customized with these variables (safe defaults included):

- `interpellation_publish_queue_name` (default `sejm-interpellations-publish`)
- `interpellation_publish_dead_letter_queue_name` (default `sejm-interpellations-publish-deadletter`)
- `interpellation_publish_max_attempts` (default `5`)
- `interpellation_publish_retry_delay_seconds` (default `60`)
- `interpellation_publish_backoff_multiplier` (default `2.0`)
- `interpellation_publish_max_retry_delay_seconds` (default `900`)
- `collect_orchestrator_queue_name` (default `sejm-collect-events`)

Do not print or share sensitive outputs in logs or documentation.

## Setting Telegram webhook

Use `set-telegram-webhook.sh` when Telegram must (re)learn the public URL of your deployed Function App.

Run it from `infra/`:

```bash
./set-telegram-webhook.sh
```

Optional route override (default is `api/telegram/webhook`):

```bash
./set-telegram-webhook.sh api/telegram/webhook
```

### When to use this script

- After first deployment of the Function App with Telegram support.
- After Function App recreation or hostname change.
- After changing to a different Telegram bot token/bot.
- After manually removing/resetting webhook on Telegram side.

### When you usually do not need it

- Regular app code deployments where Function hostname and bot token did not change.

### Requirements

- Terraform state access for `infra/` (script reads `function_app_default_hostname` output).
- Telegram bot token available in one of these ways:
   - `TELEGRAM_BOT_TOKEN` environment variable, or
   - `TF_VAR_telegram_bot_token` environment variable, or
   - Azure CLI login + permission to read Key Vault secret `telegram-bot-token`.

The script calls Telegram `setWebhook` and then `getWebhookInfo` so you can verify registration immediately.

## Passing Key Vault endpoint to Spring Boot

Use Terraform output `key_vault_uri` as the single source of truth for the app runtime endpoint.

Example:

```bash
export AZURE_KEYVAULT_ENABLED=true
export AZURE_KEYVAULT_ENDPOINT="$(terraform output -raw key_vault_uri)"
```

Then start the app from the repository root:

```bash
mvn spring-boot:run
```
