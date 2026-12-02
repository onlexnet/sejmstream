# Design

## Context

See `proposal.md` for motivation. `.github/workflows/foundry-agent.yml` already runs Python 3.13 unit tests and mocked Terraform validation, then deploys and smoke-tests the summarizer on `main`. Its OIDC login uses the existing `prod` environment. That smoke test is not the local city extractor's semantic evaluation.

The local runner already validates pinned fixtures, isolates cases, enforces finite inference bounds, optionally paces requests, persists reports after each case, and exits nonzero on failure. Its Azure CLI credential can use the CLI session established by GitHub OIDC login. `infra/foundry-agent.tf` currently publishes project endpoint and model deployment variables, but not the separate inference endpoint. Its mocked tests assert the existing variable counts.

## Goals / Non-Goals

**Goals:** Reuse the production extraction and scoring paths; make fresh-runner preparation reproducible; keep inference credentials away from PR code; retain trustworthy failures without retries.

**Non-Goals:** Changing extractor semantics, adding a new evaluation framework, blocking existing deployments, enabling PR inference, nightly schedules, changing Azure resources or roles, or publishing an agent as part of acceptance.

## Decisions

### 1. Dedicated acceptance workflow

Add `.github/workflows/city-extraction-acceptance.yml` rather than extending the deployment workflow. Trigger it for pushes to `main` affecting extractor code, acceptance fixtures, dependency declarations, its own workflow, or the relevant Foundry infrastructure files, plus `workflow_dispatch`. Require `github.ref == 'refs/heads/main'` on the credentialed job; do not register PR triggers or use `pull_request_target`.

The dedicated job checks out trusted code, uses Python 3.13 and `foundry/requirements.txt`, runs the existing offline unittest command, imports fixture XML into a fresh `.data/acceptance.sqlite`, checks model configuration, logs in with OIDC, and invokes the existing acceptance runner. Default its run directory to `foundry/`.

This keeps a manual acceptance invocation free of the existing workflow's deployment side effects. An acceptance failure fails its workflow, but is not added as a dependency of summarizer deployment or made a required PR check. The existing deployment workflow remains unchanged.

Alternative: putting acceptance after the deploy job would couple extraction verification to publication and skip it on unrelated deployment errors. Credentialed PR runs require an approval and trust model that is deliberately deferred.

### 2. Explicit endpoint through existing infrastructure ownership

Add `CITY_MODEL_ENDPOINT` to the existing Terraform-managed GitHub environment-variable map using the configured Foundry account's public Azure OpenAI inference URL, `https://<account-name>.openai.azure.com/openai/v1/`. Continue using the existing `AZURE_AI_MODEL_DEPLOYMENT_NAME` value, mapped to `CITY_MODEL_DEPLOYMENT` in the workflow.

Update the current mocked Terraform assertions to check the endpoint value and propagation to every configured environment, alongside dependent variable-count assertions. No API key, extra GitHub secret, new role, or manually maintained resource name is needed. Apply the infrastructure configuration before enabling a successful live run; missing configuration fails explicitly.

Alternative: deriving inference routing from the project URL in shell would conflate two separately validated endpoint contracts. Manually setting an unmanaged variable would weaken reproducible provisioning.

### 3. Existing OIDC identity and least workflow permissions

Reuse `prod` and its `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, and `AZURE_SUBSCRIPTION_ID` secrets with the existing Azure login action. Give only the live job `id-token: write` and retain `contents: read`. Preserve existing environment protections and OIDC trust; do not run Terraform apply or change Azure permissions from the acceptance workflow.

The CI identity must have inference data access, not merely permission to deploy agents. If its existing role does not suffice, expose the authorization failure and treat permission configuration as a blocker rather than silently granting broader rights.

### 4. Explicit budgets and retained attempts

Use the full reviewed fixture collection with `--request-interval-seconds 20 --output-tokens 1024`. Retain the runner's default maximum of two model requests per case and disabled SDK retries. Set a 20-minute job timeout and a stable, acceptance-specific concurrency group with `cancel-in-progress: false`, independent of branch or run ID.

Do not introduce shell retries or `continue-on-error` around acceptance. Preserve the current fixture version's exact extraction expectations and its sole explicitly permitted safety refusal. Serialization only governs these CI jobs: local callers and the separate summarizer smoke test can still share quota, and throttling remains a reported failure.

Write a report named with the GitHub run ID and attempt. Upload it using an unconditional post-test artifact step, with the same run-specific identity and 14-day retention. A setup failure before any report exists can produce an explicit missing-artifact warning, but must not hide the failed setup step or generate passing evidence.

### 5. Verify the integration without deploying

Run the existing offline Python suite, import the reviewed XML into a newly named temporary snapshot and validate its manifest, validate workflow syntax and trusted trigger/permission/concurrency configuration using available repository-compatible tooling, and run Terraform formatting, validation and the existing mocked Foundry tests. These checks do not require new infrastructure.

Actual GitHub-hosted execution requires the implementation to be pushed, the endpoint variable to be provisioned, and an authenticated GitHub session. This session currently lacks `gh` authentication. Do not claim a green remote CI run based on local validation or the previously successful local live suite.

## Risks / Trade-offs

- [Model variability] -> Preserve each failure, distinguish exact extraction from accepted safety refusal, and do not initially make the job a deployment gate.
- [Shared quota and charges] -> Serialize acceptance jobs, pace every request, retain finite budgets, and document remaining competition from other clients.
- [Configuration rollout ordering] -> Publish the endpoint through reviewed Terraform changes before invoking the new workflow; fail clearly while it is missing.
- [CI identity differs from local user] -> Check real CI authentication and inference independently; local model access does not prove CI access.
- [Planning and integration paths differ] -> Keep planning artifacts under `foundry/openspec/`; implementation must explicitly account for the user-requested repository workflow and its Terraform wiring outside the planning root.

## Migration Plan

Implement the workflow, environment-variable wiring, mocked tests, and documentation together. Review and apply the existing infrastructure root through its normal process to publish the endpoint variable; do not apply it from acceptance. After pushing to `main`, inspect the live run and its downloadable report. Manual reruns use distinct run-attempt artifacts and retain prior failures.

Rollback removes the new workflow and its documentation/configuration addition without altering the existing summarizer deployment workflow, model, or local extraction behavior.
