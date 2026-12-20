# test607 — typed RDS-managed secret access

Date: 2026-11-30

Execution type: Source implementation and hosted plan-only verification; no
customer plan approval or apply.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic Nova validation scenario; source contents were
not retrieved.

Commit: `46793cf5d3d3dea82b9781ca0baf76f5c65a2ae9` (latest policy fix); prior
Lambda trust fix `705a2a16be65a7a3f4ad24a509f854d83abbe95d`, binding fix
`e1fc42b3ab02a55d3a0ca659ade268c6155b4ca1`, and implementation
`959ce626c977747bcc755f27fe65c6e6a43fc553`; based on
`219bd57e968a7e46019947bc408d62ac801fa55e` (merged PR #606).

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

No customer resources are authorized by this package. A future result will
record whether any plan-only build/artifact was created; no apply or destroy is
part of this test.

## Commands executed

- Focused generated contract/provider/policy/generation/plan-run/review suites:
  942 passed; one existing Starlette deprecation warning.
- Contract tests verify one declared Lambda role, one RDS cluster secret,
  default AWS-managed key use, and exact resource-tag-bound IAM compilation.
- Provider validation tests verify the grant compiles only with trusted account
  and region context, and compiles the inline policy's `role` field to the
  provider-required role name. Ordinary typed numeric references remain typed
  during schema validation.
- Saved-plan policy tests verify only the exact compiled policy bypasses the
  generic secret-read denial; changed actions, uninspected managed-policy
  attachments, and pre-existing role updates are denied.
- The saved plan must show the newly created role as the policy recipient;
  both a wrong resolved recipient and a mismatched Terraform configuration
  expression are denied.
- Explicit resource dependencies are merged with the grant's role/database
  dependencies, so none can be overwritten.
- Full-evaluator regression tests cover a first deployment where the Lambda
  role ARN and matching RDS secret ARN are unknown until apply. The gate accepts
  them only when configuration references match the exact typed proposal;
  wrong role references, wrong secret references, and unrelated unknown
  environment values remain denied.
- The same evaluator requires that bound role to trust only Lambda; an extra
  EC2 trust principal is rejected.
- Terraform reference fixtures include the full role/secret traversals and
  their implied prefixes. An ordinary inline role policy may have an unknown
  provider-generated name while its role and permission document remain known.
- Focused latest-review regression selection: 11 passed.
- Full `make verify`: 2,220 passed; Ruff, Actions configuration, OpenAPI, and
  Compose syntax passed. Documentation conventions and diff checks passed.
  Automated review on source head `632f3c0764677ac46f3841d7f4cb3cb7c40811b1`
  found no major issues; all eight historical review threads are resolved.
  CI run `46495526492` passed all seven checks. The final evidence-only commit
  still requires its own CI run; protected release and the next hosted plan-only
  run remain pending.

## Observed result

The fresh v62 hosted run `ed27ae30-9964-4e7b-a9ba-8d5c2b8e0767` failed before
CodeBuild/Terraform as `NOVA_GENERATION_FAILED` / `proposal_invalid`. Its safe
feedback identified `invalid_secret_reference_location` on
`aws_iam_policy`. The run produced no artifact, plan, or customer resources.
Do not retry this terminal run.

## Teardown

No customer resources were created; no teardown is required.

## Final boundary

This source change and any plan-only result do not establish customer workload
deployment, lifecycle certification, or GPU readiness. The customer review
remains unapproved unless separately authorized at the actual plan gate.

The grant uses the AWS-managed RDS master secret and allows the Lambda role to
retrieve that master credential. IAM resource and tag conditions are bound to
the declared cluster, but the credential retains RDS master-user privileges.
That is an explicit limitation, not database-level least privilege.
Customer-managed master-secret KMS keys are rejected by this implementation.
