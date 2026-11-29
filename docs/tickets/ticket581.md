# ticket581 — Keep optional monitoring services out of the minimum Nova proposal

PR: #581
Branch: `fix/nova-minimal-resource-repair-581`

## Problem / goal

The deployed v39 hosted plan-only run failed before Terraform planning after
Nova proposed `aws_amp_workspace` and `aws_grafana_workspace`, which are outside
the fixed plan-access profile. The pinned synthetic customer's actual request
requires API behavior, private upload/download, relational reads/writes,
asynchronous job completion, and deterministic health checks; it also says to
avoid unnecessary services. The source review added Prometheus and Grafana as
recommended observability components, so the generated proposal treated those
recommendations as required. Keep the deterministic runtime checks while
selecting the smallest supported infrastructure that meets the customer's
stated requirements. If a user explicitly requires an unsupported service,
preserve it and explain the limitation.

## Current repo state

- Backend main and deployed control plane are at
  `25cb1057224276512007e2ab952ede69f4b9c5b4` (PR #580).
- Protected Terraform apply run `46217580645` succeeded for that exact SHA,
  including saved-plan verification, apply, and database migrations. API
  health returned HTTP 200; the six Lambda packages match the exact release
  ZIP hash.
- Fresh submitted review revision
  `48779721-5020-44ce-8f33-56f1ff25225d` preserves source digest
  `fb7384977baea8ff63b83d19be71ff5e0fcd54d45b19466a4f79a9722779cd4e` and is
  unapproved. Its generated-plan run
  `dc549efe-24c9-4e59-b4c3-7e4bb4410e4a` failed in v39 before CodeBuild with
  `plan_access_profile_mismatch`; safe diagnostics list `aws_amp_workspace`
  and `aws_grafana_workspace`. It used two attempts/one repair and 16,125 input
  plus 6,424 output tokens; metered or model-estimated price was unavailable.
- The source customer request explicitly requires API request/response,
  private file upload/download, relational database write/read, asynchronous
  job completion, and health checks for each behavior; it asks for the
  smallest reliable app and says to avoid unnecessary services. Prometheus
  and Grafana appear in the planner's recommendation, not the request's hard
  requirements.
- Open PR #519 remains draft and DIRTY. It is an independent ECS Express
  renderer lifecycle package; this PR does not modify it.

## Research / references used

- `NOVA_TERRAFORM_GENERATION_TASK` currently says to generate for the approved
  architecture and to preserve the architecture during repair. It does not
  distinguish user requirements from optional planner recommendations.
- The generation input binds the immutable approved plan and its trusted
  context. This PR must not edit that input, reduce explicit customer
  requirements, change the plan-access allowlist, broaden IAM, or bypass
  schema/policy validation.
- The product guidance in `AGENTS.md` says to start with the cheapest,
  simplest option that meets hard requirements; optional modules are not
  customer service choices.
- The AWS Terraform provider identifies `aws_prometheus_workspace` as the AMP
  resource, not Nova's rejected `aws_amp_workspace` label. This PR will not
  enable new resource types; it will guide Nova to omit optional monitoring
  resources where the stated user needs do not require them.

## Work planned for the PR

- Clarify generation and plan-access repair instructions to separate explicit
  user/workload requirements from optional planner components, module hints,
  and cost assumptions.
- Keep required deterministic health assertions for every stated application
  behavior. Permit omitting optional Prometheus/Grafana infrastructure when
  the user did not require a managed metrics backend or dashboard.
- For explicit requirements that cannot be represented by the fixed profile,
  require an honest limitation rather than removing or substituting them.
- Add a focused regression case using the real synthetic request: optional
  monitoring recommendations are omitted while API, private storage,
  relational data, asynchronous work, and health checks remain; the fixed
  guidance directs Nova to report an explicitly required unsupported service.
- Bump the generation prompt version. Leave contract, access policy, IAM,
  approvals, runner dispatch, and customer execution behavior unchanged.

## Acceptance criteria

- [x] Prompt distinguishes hard customer requirements from optional
  architecture/module recommendations and cost assumptions.
- [x] A synthetic repair regression preserves API, storage, relational,
  async behavior and required health checks while omitting optional managed
  metrics/dashboard resources.
- [x] Fixed feedback instructs Nova to preserve explicitly required unsupported
  services as a limitation, never silently remove or weaken them.
- [x] Focused generation tests (93 passed), full `make verify` (2,133 passed),
  Ruff, Actions configuration, OpenAPI, Compose syntax, documentation
  conventions, and diff checks pass locally.
- [x] Implementation-head CI run `46233987204` passed all seven checks,
  including GitHub-hosted `local-e2e`; automated review completed with no
  findings on code head `ae1a0ef`. A final evidence-head CI run is required
  after this documentation update.
- [ ] After merge and exact control-plane deployment verification, one fresh
  same-digest unapproved hosted plan-only run is recorded. No customer plan is
  approved or applied in this PR.

## Acceptance status

Implementation commit `474f0856b667c75fff7073030e90300034da7aca` is locally
verified on the PR branch. Final GitHub CI/review and a fresh post-deployment
hosted plan-only verification remain pending. The prompt is guidance rather
than a deterministic semantic-completeness checker; the full goal still
requires deterministic validation and real behavior checks. The v39 hosted
run is a confirmed failure before CodeBuild; it created no proposal artifact,
Terraform plan, or CodeBuild run.

## Tests / validation performed

- Authenticated read of the submitted synthetic plan and sanitized v39
  generation diagnostics; no secrets, proposal body, or saved-plan values
  were retrieved.
- `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest tests/test_terraform_generation.py -q` — 93 passed.
- The first full verification attempt found two stale assertions expecting v39; those tests were updated to v40, then the full gate was rerun.
- `GITHUB_PR_NUMBER=581 make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399` — 2,133 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose syntax passed.
- `GITHUB_PR_NUMBER=581 python3 scripts/check_doc_conventions.py` and `git diff --check` — passed.
- Implementation-head CI `46233987204` passed all seven checks. Automated
  code review found no issues on code head `ae1a0ef`. Final evidence-head CI
  and deployed v40 hosted plan-only outcome remain pending.

## Evidence files produced

- `docs/test/test581.md`

## Boundaries

- Do not change the AWS account, verified connection, IAM permission profile,
  execution role, policy decisions, state, or deployed control plane in this
  PR.
- Do not approve or apply a customer workload. The user must approve the exact
  costed saved plan if a valid one is produced.
- Do not change the immutable source plan, remove any explicit customer
  requirement, add optional AWS resources, or broaden plan-role permissions.
- GitHub-hosted `local-e2e` runs the required Compose integration proof; do not
  start the local Compose stack or run a local clean-room cycle.

## Follow-up work

- Record the fresh deployed hosted run and inspect any resulting exact plan,
  price evidence, behavioral assertions, and policy outcome.
- Continue with the next unmet hosted milestone; this PR does not prove a
  workload was applied, observed, recovered, destroyed, or independently
  verified absent.
