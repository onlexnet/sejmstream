# Tasks

## 1. Inference configuration

- [x] 1.1 Add `CITY_MODEL_ENDPOINT` to the Foundry GitHub environment-variable map in `infra/foundry-agent.tf`, and update `infra/tests/foundry-agent.tftest.hcl` to verify its exact account-specific value and propagation to all configured environments; verify Terraform formatting and the existing mocked Foundry tests pass without changing Azure resources, roles, or existing variable values.
- [x] 1.2 Document the required endpoint variable, existing model variable and OIDC secrets, inference permission prerequisite, and normal Terraform rollout in `foundry/README.md`; verify names match the workflow's planned inputs and clearly distinguish inference configuration from the project endpoint.

## 2. Live acceptance workflow

- [x] 2.1 Add `.github/workflows/city-extraction-acceptance.yml` with trusted main-only push/manual execution, Python 3.13, offline tests before inference, fixture XML import and manifest preflight, existing `prod` OIDC login, a 20-minute timeout, serialized live runs, 20-second request pacing, 1,024 output-token budgets, and unconditional run-specific JSON artifact upload with 14-day retention; verify workflow syntax and inspect trigger, permission, failure-propagation, no-deployment, and artifact paths against every CI spec scenario.
- [x] 2.2 Document automatic/manual CI invocation, billable calls, quota competition, report downloads, accepted safety refusals, failure investigation, and unchanged PR/deployment gates in `foundry/README.md`; verify the documented steps and artifact names match the implemented workflow and do not imply a verified remote CI run.

## 3. Integration verification

- [x] 3.1 Run the existing offline Python suite and deployment validation, build a newly named temporary snapshot from the same fixture inputs used by CI, validate its pinned manifest without inference, and run workflow validation plus the existing Terraform validation/mocked tests; verify all feasible checks pass, temporary verification files are cleaned up, the existing deployment workflow remains unchanged, and any unavailable validation is reported explicitly.

## Workflow follow-up

- Review and apply the existing infrastructure root through its normal process to publish `CITY_MODEL_ENDPOINT`; do not provision resources from the acceptance workflow.
- Push the implementation and invoke the new workflow on `main` once GitHub authentication is available; verify the CI identity can perform inference and download the actual success or failure report.
- Treat missing CI authorization or a failed live case as an explicit operational blocker, retaining the attempt rather than claiming that local checks prove a green CI run.
