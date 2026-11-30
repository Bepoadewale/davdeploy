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
- AWS rejects `PutResourcePolicy` updates to secrets managed by another service;
  RDS-managed master secrets must be controlled through RDS. See [AWS
  `PutResourcePolicy`](https://docs.aws.amazon.com/secretsmanager/latest/apireference/API_PutResourcePolicy.html)
  and the [RDS-managed secrets guide](https://docs.aws.amazon.com/secretsmanager/latest/userguide/service-linked-secrets.html).
- AWS documents `GetSecretValue` authorization and its customer-managed KMS
  `kms:Decrypt` requirement in the [API reference](https://docs.aws.amazon.com/secretsmanager/latest/apireference/API_GetSecretValue.html).
- AWS documents the RDS secret ownership and cluster identity tags in its
  [Secrets Manager CLI examples](https://docs.aws.amazon.com/cli/latest/userguide/cli_secrets-manager_code_examples.html)
  and tag-based IAM conditions in the [IAM user guide](https://docs.aws.amazon.com/IAM/latest/UserGuide/access_tags.html).
- Terraform's [JSON expression format](https://developer.hashicorp.com/terraform/internals/json-format#expression-representation)
  includes implied traversal prefixes in each multi-step reference; the plan
  binding check matches that documented representation.

## Work planned for the PR

- [x] Use a strict typed representation compiled by trusted code into an
      identity policy on the declared Lambda execution role. No resource policy
      is created for the RDS-managed secret.
- [x] Scope `secretsmanager:GetSecretValue` to the RDS-managed cluster-secret
      ARN family and require exact RDS owning-service and cluster-ARN resource
      tags. Require a newly created dedicated Lambda role and reject managed
      policy attachments or customer-managed KMS keys on that role.
- [x] Enforce the representation in proposal validation, provider validation,
      and saved-plan policy; the existing plan permission profile remains
      read-only and unchanged.
- [x] Keep secret-value reads denied for arbitrary principals, resources,
      actions, and secret outputs; fail closed on unknown or mismatched links.
- [x] Permit only the correctly typed new Lambda role ARN and matching RDS
      master-secret ARN to remain unknown in a first-deployment plan; reject
      unrelated unknown values and mismatched configuration references.
- [x] Require the bound new execution role to trust only Lambda, including
      when its ARN is unknown in the first plan.
- [x] Match Terraform's complete references and implied prefixes, and preserve
      provider-generated names for ordinary inline role policies.
- [x] Add positive and negative regression tests, including unbound grants,
      extra actions, wrong recipients, shared roles, managed-policy attachments,
      pre-existing roles, customer-managed keys, and missing trusted context.
- [x] Bump Nova guidance to v63 after the deterministic contract was added.
- [ ] Record the next fresh same-digest plan-only run after deployment; do not
      approve or apply a customer workload.

## Acceptance criteria

- [x] A valid supported database-secret grant is typed, exact, and tied to the
      same declared RDS secret and Lambda execution role.
- [x] Forged, broad, cross-project, unknown, or resource-mismatched grants fail
      before credentialed execution or are denied by saved-plan policy.
- [x] No secret value, raw proposal, Terraform state, or plan bytes are exposed
      by this source change or its regression coverage.
- [ ] Focused and full checks, required CI, review, protected release, and one
      fresh hosted plan-only result are recorded.

## Acceptance status

- [x] Implementation and regression tests pass locally.
- [x] Required CI passes and automated review has no unresolved findings.
- [ ] PR merges through GitHub.
- [ ] Exact merged release is protected-plan/apply verified.
- [ ] One fresh hosted plan-only result is recorded; customer approval and apply
      remain unperformed.

## Tests / validation performed

- Focused tests: 942 passed across generated contract, provider validation,
  saved-plan policy, generation, plan-run, and customer-review suites.
- Full `make verify`: 2,214 passed; Ruff, Actions configuration, OpenAPI, and
  Compose syntax passed. Documentation conventions and `git diff --check`
  passed. Automated review found P1 issues in role-name compilation and
  saved-plan recipient/configuration binding, plus P2 issues in dependency
  merging and typed-reference provider validation. Fixes and regression
  coverage are pushed. Required PR CI, follow-up review, protected release, and one fresh v63
  hosted plan-only result remain pending.
- Follow-up review found that first-deployment plans cannot resolve a new role
  ARN or RDS-managed secret ARN before apply. The Lambda saved-plan gate now
  allows those two unknown values only when Terraform configuration references
  match the proposal's exact typed bindings. Full-evaluator regression tests
  reject a wrong role reference, wrong secret reference, and unrelated unknown
  environment value. The focused selection passed 5 tests. Full `make verify`
  passed 2,218 tests plus lint, Actions configuration, OpenAPI, and Compose
  syntax; docs conventions and `git diff --check` passed. Fresh PR CI/review,
  protected release, and the hosted v63 plan-only result remain pending.
- The exact-head follow-up review found that the bound-role path also needed
  the Lambda-only trust check. That check is now applied to the bound planned
  role, with a full-evaluator test proving an added EC2 trust principal is
  denied. The focused selection passed 6 tests. Final full `make verify`
  passed 2,219 tests, Ruff, Actions configuration, OpenAPI, Compose syntax,
  documentation conventions, and diff checks. Fresh-head CI/review, protected
  release, and the hosted v63 plan-only result remain pending.
- The next review confirmed that Terraform includes implied prefixes in JSON
  references and that ordinary `aws_iam_role_policy.name` can be provider
  generated. The binding check now requires the exact Terraform traversal set
  for role and RDS secret references; the unknown-name policy rule is scoped
  back to role and policy. Regression tests cover both behaviors. The focused
  selection passed 11 tests; full `make verify` passed 2,220 tests, Ruff,
  Actions configuration, OpenAPI, and Compose syntax. At that point, fresh-head
  CI and review were pending.
- Exact-head automated review on source commit `632f3c0764677ac46f3841d7f4cb3cb7c40811b1`
  reported no major issues. All eight historical inline threads are resolved.
  CI run `46495526492` passed all seven checks, including hosted `local-e2e`.
  A final evidence-only commit will need its own required CI run. Protected
  release and the fresh v63 hosted plan-only result remain pending.

## Evidence files produced

- `docs/test/test607.md` records the sanitized v62 failure and will record the implementation,
  release identity, and any new plan-only result.
- The Lambda plan gate accepts unknown role/environment values only when
  configuration references prove the declared role and its one typed RDS
  secret binding; full-evaluator tests reject mismatches and extra unknowns.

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
