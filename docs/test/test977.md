# test977 — post-release hosted entitlement gate

Date: 2026-12-31
Execution type: hosted GitHub Actions deployment, authenticated hosted API, read-only billing-status check; no local test suite or customer infrastructure mutation.
Customer repository: `fitness-backend`
Commit: DavDeploy control-plane `a9896d0df0f3ad25a74d6172cb2c18c96480651c`; customer source `05fa2e356f707203b9242b1e809627c8006d08d7`.
AWS account: redacted from this public evidence file.
AWS region: `us-east-1`

## Resources created

No customer workload resources. The protected control-plane apply updated the
control-plane Lambda package and scoped runner configuration. Customer review
records were created; the hosted smoke was rejected before a generated-plan run
or CodeBuild build was created.

## Commands executed

- Main CI run [52890815151](https://github.com/Bepoadewale/davdeploy/actions/runs/52890815151) — passed.
- Hosted canary before release [52891122385](https://github.com/Bepoadewale/davdeploy/actions/runs/52891122385) — passed.
- Protected Terraform plan [52891661191](https://github.com/Bepoadewale/davdeploy/actions/runs/52891661191) — passed; 10 updates, 0 additions, 0 destroys.
- Protected Terraform apply [52892170534](https://github.com/Bepoadewale/davdeploy/actions/runs/52892170534) — passed against the exact saved plan.
- Post-deploy hosted canary [52894830050](https://github.com/Bepoadewale/davdeploy/actions/runs/52894830050) — passed.
- Submitted fresh revision `8836ca48-ba78-4f5b-809a-42cec952afb3` for the existing fitness-backend source and estimated workload cost.
- An earlier unsubmitted draft `1e7d8167-6be2-4a5b-adfa-3ada3817d0a0` was left in `DRAFT`; it omits the explicit Polly requirement and was not used.
- Hosted plan smoke with idempotency key `paid-readiness-r1-976-8836ca48-20261231` — HTTP 403 `subscription_entitlement_denied`, metric `plans_created`.
- Read-only `GET /api/v1/billing/subscription` — plan `beta`, state `TRIAL`, trial end `2026-11-15T15:30:22.928Z`.
- A separate full-composition architecture request returned HTTP 409 because the available deployment profiles do not support all requested integrations together; no deployment plan was created.
- Initial CI runs while PR #977 was a draft skipped all jobs. This evidence update is being pushed after marking the PR ready so required hosted checks run.
- Hosted CI run [52896628750](https://github.com/Bepoadewale/davdeploy/actions/runs/52896628750) — all required checks passed on the evidence commit.

## Observed result

- Entitlement admission stopped the hosted smoke before a generated-plan run
  was created. No model-backed Terraform plan or CodeBuild attempt occurred for
  revision `8836ca48-ba78-4f5b-809a-42cec952afb3`.
- The expired trial is therefore a billing gate, not a failure in the new
  policy-denial diagnostic path.
- The alternate architecture request exposed a separate unsupported-profile
  limitation for the full requested composition, including Polly.
- The submitted review revision remains unapproved; the unused draft remains
  unsubmitted. Neither has a generated-plan run.
- No customer plan artifact was produced, approved, or applied.

## Teardown

None required. No customer AWS resources were created.

## Final boundary

Do not retry the submitted revision until the workspace has an active
entitlement. Do not change subscription state or bypass the entitlement check.
After billing is active, create one fresh revision, then make one review-only
hosted request and inspect its verified result.
