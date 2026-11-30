# test603 — Nova RDS security-group reference feedback

Date: 2026-11-30

Execution type: Authenticated hosted Nova plan-only generation; source/proposal
validation failed before CodeBuild and Terraform.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic Nova validation input; source contents were not
retrieved.

Commit: `d1ea53f416938b0183b102a7b92c692c10ba0c1e`

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

The hosted generation run failed before CodeBuild/Terraform. No plan artifact,
Terraform plan, or customer workload resource was created.

## Commands executed

- Signed in through the DavDeploy CLI using the existing human workspace
  account and its required TOTP.
- Read the workspace profile, source plan, prior revision, and new review state.
- Created and submitted review revision
  `38a9e049-cffb-4dba-b669-b4e685d76a53` for source plan
  `17caa57d-a5f1-4ab9-9f30-9eb1179789cb`.
- Submitted exactly one generated-plan run
  `10b05dbd-5484-4b15-a6a5-eb01599d581c` with the matching content digest and a
  fresh idempotency key.
- Read only the run status and fixed allowlisted generation diagnostics.

## Observed result

- Revision state is `SUBMITTED`, its content digest is
  `fd5fe3df754750cbb62ab06c4d41c125d0aa3c12bb7304917f5ed3905f272d14`,
  `decision=null`, and execution is `UNEXECUTED_APPROVAL_ONLY`.
- Run `10b05dbd-5484-4b15-a6a5-eb01599d581c` failed terminally with
  `NOVA_GENERATION_FAILED`, prompt `terraform-nova2-contract-v59`, two attempts,
  one repair, 19,387 input tokens, 7,203 output tokens, 57,951 ms, and unknown
  cost.
- Safe validator feedback: `unknown_reference_output`; target type
  `aws_security_group`, consumer type `aws_rds_cluster`, categories network and
  database, and reference field category `other`. The security-group target did
  not declare the referenced output.
- Locked AWS provider schema `hashicorp/aws` 5.100.0 confirms the exact repair:
  `aws_security_group.id` is a computed string and
  `aws_rds_cluster.vpc_security_group_ids` accepts a set of strings. The typed
  contract represents the identifier as a `resource_name` reference.
- PR #603 implementation commit `d1ea53f416938b0183b102a7b92c692c10ba0c1e`
  adds prompt v60 guidance for this exact pair and field, plus regression tests
  that reject feedback leakage and keep other RDS fields on generic guidance.
- Focused suites passed (195 tests). Full `make verify` passed (2,206 tests),
  Ruff, Actions configuration, OpenAPI and Compose syntax; the Compose check did
  not start local containers. Documentation conventions and diff checks passed.
- PR CI run `46429473451` passed all seven checks on head `37652cdc`, including
  `local-e2e` on GitHub Actions. Codex review on that implementation head
  completed with no findings.
- PR #603 merged as `e7d1cfb011bf161f9f07988d844391890ccd2bea`, was deployed
  through its protected saved-plan workflow, and received its fresh v60 result;
  see the release follow-up below.
- No Nova proposal, raw model output, plan artifact, saved plan, or state was
  retrieved. No Terraform build or workload execution occurred.

## Teardown

No cloud workload resources were created; no teardown was needed. Preserve the
failed run and submitted unapproved review as audit evidence.

## Final boundary

This failed plan-only generation does not prove a valid saved plan, customer
deployment, GPU readiness, or lifecycle certification.

## PR #603 release and v60 hosted follow-up

- PR #603 merged as `e7d1cfb011bf161f9f07988d844391890ccd2bea`; merged-main
  CI run `46431505699` passed all seven checks.
- Protected Terraform plan `46432464366` succeeded for the exact merge SHA.
  Its bounded summary showed eight in-place updates, no creates/deletes, and
  one drift item on the Nova plan-only role's `inline_policy`. The reviewed
  runner permissions remained scoped to plan artifacts/bootstrap endpoints;
  the hosted certification flag remained false.
- Protected exact-saved-plan apply `46433609133` succeeded after the required
  `terraform-apply` environment reviewer gate was approved under standing
  control-plane release authorization. Database migration verification
  succeeded. `/healthz` returned HTTP 200.
- Exact versioned release ZIP
  `releases/serverless-control-plane/e7d1cfb011bf161f9f07988d844391890ccd2bea/davdeploy-control-plane.zip`
  (version `Ck9XzoSDpKGNkw67Rtt5.AVqWkB7eI08`) has base64 SHA-256
  `chFBz9chL7flZlhjEuchM8H8SNHBryzhNDPZJC5nTHw=`. All six control-plane
  Lambda functions are Active/Successful and report that same code hash.
- Authenticated workspace-admin CLI created and submitted fresh revision
  `a0b450de-e904-4d09-ac12-3547b3f63953` from the same source plan. It has the
  expected content digest
  `fd5fe3df754750cbb62ab06c4d41c125d0aa3c12bb7304917f5ed3905f272d14`, state
  `SUBMITTED`, no decision, and `UNEXECUTED_APPROVAL_ONLY` execution boundary.
- Exactly one new hosted v60 plan-only run,
  `a0b481ae-d8d8-4667-b7ca-61639d27d429`, failed during proposal validation
  before CodeBuild/Terraform. It used two attempts/one repair, 20,554 input
  tokens, 5,837 output tokens, 27,604 ms; model-cost estimate is unavailable.
  Safe feedback reports `invalid_secret_reference_location` for a Lambda
  `secret_reference` outside its allowed environment-variable location and an
  `extra_forbidden` resource-object field. Fixed guidance directs the existing
  typed reference to `environment[0].variables.DATABASE_SECRET_ARN`. The exact
  rejected argument/object key was not exposed and is not inferred here.
- No raw proposal, model response, plan artifact, Terraform plan, state,
  CodeBuild build, or customer workload was retrieved or created. Preserve the
  failed run and submitted unapproved revision as audit evidence. This result
  does not demonstrate a valid saved plan, customer deployment, GPU readiness,
  or lifecycle certification.

## PR #604 deployment and v61 hosted follow-up

- PR #604 merged as `23debef0706f683bb5a31caa95943b4edb85cebe`; merged-main CI
  `46448222383` passed all seven checks. PR-head CI `46447125308` also passed
  all seven checks. Automated code review on implementation head `6b41ad4`
  completed with no findings.
- Protected plan `46449293402` for the exact merge SHA was applyable and
  complete: 0 adds, 8 in-place changes, 0 destroys/replacements, one drift item
  on the Nova plan-only role's `inline_policy`, no output changes, and the
  hosted certification flag remained false. The reviewed IAM action/resource
  scope was unchanged apart from the exact release object reference.
- Protected exact-saved-plan apply `46450480336` succeeded after the required
  `terraform-apply` environment reviewer gate was approved under standing
  control-plane release authorization. Database migrations passed. The AWS
  account is `654654474502`; `/healthz` returned HTTP 200.
- Exact versioned release ZIP
  `releases/serverless-control-plane/23debef0706f683bb5a31caa95943b4edb85cebe/davdeploy-control-plane.zip`
  (version `iCGmSMbKAys0Y215kwk5FnZlFV0fep6Y`) has base64 SHA-256
  `34cwQUK6Xveq8Pvr4D0kGO7Hf8GwHgHSIRlBRvqRjgw=`. All six control-plane
  Lambdas are Active/Successful and report the same package hash.
- Fresh review revision `2a1e1d42-314b-4f26-9eab-0b120ebc2dd7` is
  `SUBMITTED`, preserves digest
  `fd5fe3df754750cbb62ab06c4d41c125d0aa3c12bb7304917f5ed3905f272d14`, has
  `decision=null`, and remains `UNEXECUTED_APPROVAL_ONLY`.
- Exactly one fresh v61 hosted plan-only run,
  `e55ab3aa-8c95-4280-88ac-2870fb18be77`, failed during proposal validation
  before CodeBuild/Terraform. Diagnostics: two attempts/one repair, 20,651
  input tokens, 5,875 output tokens, 42,127 ms, unknown cost. Fixed safe
  feedback reports `incompatible_health_target`, assertion kind
  `http_response`, observed target type `aws_apigatewayv2_route`; the assertion
  target must be the compatible declared stage that exposes the route. The
  exact model output and proposal were not retrieved. No plan artifact, build,
  or customer workload was created. Preserve the failed run; do not retry.
- No customer revision was approved or applied. This result does not establish
  a valid saved plan, customer deployment, GPU readiness, or lifecycle
  certification.
