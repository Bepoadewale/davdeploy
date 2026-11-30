# ticket606 — repair unsupported Nova plan profile resources

PR: #606
Branch: `fix/nova-plan-access-repair-606`

## Problem / goal

After PR #605 deployment, the fresh hosted v61 generation failed the fixed
plan-access profile after one bounded repair. Sanitized diagnostics identify
unsupported optional monitoring resources and a standalone Secrets Manager
resource. Clarify how Nova should keep the minimum required application graph,
secure database credentials, and preserve explicit requirements when the fixed
profile cannot meet them.

## Current repo state

- Main is `026baeae3225a81d88ab1b8cad1acf55125fbebe`; PR #605 merged and its
  protected deployment is verified.
- One fresh revision remains submitted and unapproved at digest
  `fd5fe3df754750cbb62ab06c4d41c125d0aa3c12bb7304917f5ed3905f272d14`.
- Its sole post-PR #605 run, `3e22c0cb-5f2c-4564-8d60-7804002f029e`, failed
  before CodeBuild/Terraform with `plan_access_profile_mismatch` and safe
  `unsupported_resource_type` feedback for `aws_aps_workspace`,
  `aws_grafana_workspace`, and `aws_secretsmanager_secret`.
- No customer artifact, Terraform plan, or workload resulted. Do not retry the
  failed run.

## Research / references used

- `NOVA_TERRAFORM_GENERATION_TASK` already treats planner monitoring choices
  as optional unless the request requires them and retains deterministic
  health assertions.
- The unsupported-resource feedback is allowlisted and may carry up to eight
  validated Terraform resource-type labels. Keep that boundary and do not
  expose rejected arguments, IDs, or values.
- The fixed plan-access profile supports RDS-managed master-user secrets through
  typed outputs when configured. It does not authorize arbitrary secret
  resources or hard-coded credentials.
- AWS's [RDS and Secrets Manager integration documentation](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-secrets-manager.html)
  confirms RDS can generate/manage the master password and expose its managed
  secret; this does not justify creating an independent secret resource.

## Work planned for the PR

- [x] Give explicit fail-closed handling for unsupported Prometheus/Grafana
      recommendations and standalone Secrets Manager resource types.
- [x] Permit RDS-managed credentials only when the declared supported database
      shape and application requirement justify them; otherwise preserve the
      requirement and report the limitation.
- [x] Keep all API, private-storage, relational-data, asynchronous-processing,
      and health requirements intact; add regression tests for minimal repair
      and secret handling.
- [x] Bump the proposal prompt version to v62 and update durable evidence.
- [x] Focused tests (230), full `make verify` (2,207), Ruff, Actions
      configuration, OpenAPI, and Compose syntax pass. Docs/review/CI remain.
- [ ] Record one fresh same-digest v62 plan-only result. Do not approve or apply
      a customer plan.

## Acceptance criteria

- [ ] Optional unsupported monitoring resources can be removed without removing
      required application behavior or health checks.
- [ ] No standalone secret is invented or hard-coded to satisfy validation.
- [ ] Explicit unsupported customer requirements remain explicit limitations.
- [ ] v62 is deployed and one fresh hosted plan-only attempt has exact safe
      evidence; customer approval and apply remain unperformed.

## Acceptance status

- [x] Implementation and focused regression tests pass locally.
- [ ] Required CI passes and automated review has no unresolved findings.
- [ ] PR merges through GitHub.
- [ ] Exact merged release is protected-plan/apply verified.
- [ ] One v62 hosted result is recorded without customer plan approval.

## Tests / validation performed

- Focused tests: 230 passed across generation, access-profile, review, and run
  suites.
- Full `make verify`: 2,207 passed; Ruff, Actions configuration, OpenAPI, and
  Compose syntax checks passed.
- Documentation conventions and `git diff --check`: pending.
- Required GitHub CI and automated review: pending.

## Evidence files produced

- `docs/test/test606.md` records the sanitized v61 trigger, implementation,
  release evidence, and one v62 plan-only outcome.
- `docs/test/test605.md` records PR #605 deployment and hosted follow-up.

## Boundaries

- Do not retrieve raw model responses/proposals, customer repository contents,
  saved-plan bytes, Terraform state, credentials, or signed artifact URLs.
- Do not broaden the fixed plan-access allowlist, weaken authentication or
  tenant boundaries, remove customer requirements, or approve/apply/destroy a
  customer workload.
- Preserve audit records, the submitted unapproved revision, and the terminal
  failed run. Do not claim customer deployment, lifecycle certification, or GPU
  readiness.

## Follow-up work

If v62 produces a saved plan, inspect only safe plan/cost evidence and ask the
user before customer-plan approval. Application behavior, update/recovery,
destroy/absence, GPU, and full finite-matrix gates remain incomplete.
