# ticket607 — safely bind Lambda access to an RDS-managed secret

PR: #607
Branch: `fix/nova-secret-reference-feedback-607`

## Problem / goal

The fresh v62 hosted generation failed before CodeBuild and Terraform. Sanitized
validator feedback says a `secret_reference` appeared in an `aws_iam_policy`
resource. The current contract permits this typed value only in a Lambda
`*_SECRET_ARN` environment variable. Generation guidance now recommends an RDS
managed secret for database credentials but does not define a safe supported
way for the Lambda role to retrieve it. Resolve that contract gap without
weakening plan policy or inventing secret values.

## Current repo state

- Main is `219bd57e968a7e46019947bc408d62ac801fa55e` (PR #606).
- One v62 run failed as `NOVA_GENERATION_FAILED` / `proposal_invalid` before
  CodeBuild, a Terraform plan, or a saved-plan artifact.
- Its fixed safe validator feedback was `invalid_secret_reference_location`
  for `aws_iam_policy`; raw model output and proposal values were not retrieved.
- The customer review remains unapproved. No customer workload operation is
  authorized or claimed.

## Research / references used

- `generated_deployment_contract.py` currently allows secret references only
  in Lambda secret-ARN environment variables.
- `generated_plan_policy.py` denies secret-value reads in IAM identity policies.
- [AWS Secrets Manager resource-based policies](https://docs.aws.amazon.com/secretsmanager/latest/userguide/auth-and-access_resource-policies.html)
  support granting a specific role access to a specific secret.
- [Terraform AWS provider `aws_secretsmanager_secret_policy`](https://registry.terraform.io/providers/hashicorp/aws/5.100.0/docs/resources/secretsmanager_secret_policy)
  documents the managed secret policy resource and its `secret_arn`, `policy`,
  and `block_public_policy` arguments.

## Work planned for the PR

- [ ] Decide and document a typed, deterministic secret-grant representation
      that binds one RDS-managed master secret to only its declared Lambda role.
- [ ] Enforce that representation in proposal validation, provider validation,
      saved-plan policy, and any access profile it needs.
- [ ] Keep secret-value reads denied for arbitrary principals, resources,
      actions, and secret outputs; fail closed on unknown or mismatched links.
- [ ] Add positive and negative regression tests, including unbound grants,
      extra statements/actions, cross-resource references, and unknown policy
      bindings.
- [ ] Bump Nova guidance only after the deterministic contract is implemented.
- [ ] Record the next fresh same-digest plan-only run after deployment; do not
      approve or apply a customer workload.

## Acceptance criteria

- [ ] A valid supported database-secret grant is typed, exact, and tied to the
      same declared RDS secret and Lambda execution role.
- [ ] Forged, broad, cross-project, unknown, or resource-mismatched grants fail
      before credentialed execution or are denied by saved-plan policy.
- [ ] No secret value, raw proposal, Terraform state, or plan bytes are exposed.
- [ ] Focused and full checks, required CI, review, protected release, and one
      fresh hosted plan-only result are recorded.

## Acceptance status

- [ ] Implementation and regression tests pass.
- [ ] Required CI passes and automated review has no unresolved findings.
- [ ] PR merges through GitHub.
- [ ] Exact merged release is protected-plan/apply verified.
- [ ] One fresh hosted plan-only result is recorded; customer approval and apply
      remain unperformed.

## Tests / validation performed

- No implementation tests run yet; scope and acceptance evidence are pending.

## Evidence files produced

- `docs/test/test607.md` will record the sanitized v62 failure, implementation,
  release identity, and any new plan-only result.

## Boundaries

- Do not read raw model output, customer repository contents, saved-plan bytes,
  Terraform state, credentials, or signed artifact URLs.
- Do not widen AWS access beyond the exact managed secret and declared Lambda
  role, weaken tenant/approval policy, or approve/apply/destroy a customer
  workload.
- Preserve the failed run, submitted unapproved revision, existing evidence,
  protected untracked files, and retained worktrees.
- Do not claim customer deployment, lifecycle certification, or GPU readiness.

## Follow-up work

After a safe inspectable plan exists, review exact plan and cost evidence with
the user before any customer-plan approval. Application behavior, update,
recovery, destroy/absence, GPU, and finite capability-matrix gates remain open.
