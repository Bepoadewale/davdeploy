# ticket970 — keep composed plan sessions within the STS policy limit

PR: https://github.com/Bepoadewale/davdeploy/pull/970
Branch: `fix/composed-plan-session-policy-limit`

## Problem / goal

The first hosted plan request for the container workload with PostgreSQL,
Valkey, Cognito sign-in, private uploads, a background worker, and Polly reached
the deterministic plan permission preflight, then failed because the generated
read-only AWS Security Token Service (STS) session policy was 2,254 bytes. STS
limits the combined session policy to 2,048 bytes. Keep the request within the
limit without granting write actions, data reads, or access outside the
customer's planned resources.

## Current repo state

- Main is `731a0dee1249b0f0576e94fe4a0505583b18a56f` (PR #968).
- `build_nova_plan_access_policy` has size-reduction fallbacks, but the exact
  hosted composed workload still exceeds the STS limit by 206 bytes.
- Hosted generated-plan run `90118f08-aeaf-4ac2-ab65-6e9bbbf2905b` failed with
  `PLAN_PERMISSION_PROFILE_DENIED`; its underlying deterministic error was the
  oversized session policy.
- No customer workload resources have been created. The plan request remains
  unapproved and has not been applied.

## Research / references used

- Repository policy builder: `apps/api/src/davdeploy/nova_plan_access.py`.
- Existing regressions: `tests/test_nova_plan_access.py` and
  `tests/test_container_identity_blueprint.py`.
- Hosted CodeBuild and CloudWatch evidence for run
  `90118f08-aeaf-4ac2-ab65-6e9bbbf2905b`.
- AWS STS session-policy size limit: 2,048 bytes.

## Work planned for the PR

- Reduce redundant read-only policy representation for large composed
  container proposals while preserving the fixed role ceiling, customer
  account and region boundaries, planned-resource scope, and all explicit
  write and workload-data-read denials. Size-triggered API-family patterns
  remain guarded by the independent resource-scope deny.
- Advance the versioned Nova plan session policy so hosted runs record the
  changed permission-document behavior.
- Add a regression for the composed workload shape and assert the serialized
  session policy stays within 2,048 bytes and continues to deny writes and
  workload data reads.
- Run hosted CI, release the backend through the protected workflow, then
  retry the existing hosted plan request.

## Acceptance criteria

| Criterion | Status |
|---|---|
| The composed customer workload produces a policy no larger than 2,048 bytes. | Passed in the hosted regression on `22faa3f0`. |
| Session permissions remain read-only and bounded to the customer's planned resources and region. | Passed in the hosted regression on `22faa3f0`; the fixed customer role profile is unchanged. |
| Regression checks reject write actions and workload-data reads. | Passed in the hosted regression on `22faa3f0`. |
| Hosted CI passes on the final PR head. | Run `52829108705` passed on `22faa3f0`; documentation is being updated and requires final-head CI. |
| The protected backend release succeeds and the hosted plan request advances beyond permission preflight. | Pending. |

## Acceptance status

The size-triggered compaction and composed-workload regression are implemented.
The composed-policy regression now passes. The fixed customer role profile is
unchanged; only the temporary session policy omits the exact S3 read that is
already covered by a broader, equivalent read-only pattern. Hosted CI passed on
code head `22faa3f0`; the documentation-only acceptance update requires a final
head run. The protected release and post-release hosted plan request remain
pending.

## Tests / validation performed

- Reviewed the exact hosted failure evidence and current size-fallback logic.
- `git diff --check` — passed.
- Hosted CI run 52828044190: 3,676 tests passed, including the new composed
  session-policy size and denial regression; two fixed-role profile checks
  caught an unrelated removal of an action from the immutable role profile.
  That action has been restored and is omitted only from the session document,
  where an existing broader read-only pattern already covers it.
- Hosted CI run 52829108705 passed all required checks on code head
  `22faa3f08e026e183648d1392177b8ec754a2c72`.
- No local test suite run; hosted CI is the validation path for this workload.

## Evidence files produced

- `docs/tickets/ticket970.md` — this change record.
- Hosted failure evidence is linked from the run record above; no customer
  Terraform plan or apply has been approved.

## Boundaries

- Do not weaken the fixed customer role's permissions.
- Do not admit IAM writes, infrastructure changes, secret-value reads, object
  contents, database contents, queue messages, or Lambda invocation.
- Keep the session policy bound to the verified target account, region, and
  proposal resources.
- Do not approve or apply the customer's unreviewed plan.

## Follow-up work

- After policy preflight passes, inspect the complete exact Terraform plan,
  price, security findings, runtime configuration, and customer-role
  permissions before any approval or apply.
