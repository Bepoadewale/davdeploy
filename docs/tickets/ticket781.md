# ticket781: change a deployed plan, plan it again after expiry or teardown, list API credentials

PR: https://github.com/Bepoadewale/davdeploy/pull/781
Branch: `feat/lifecycle-redeploy-update`

## Problem / goal

The customer UI now runs the whole deploy and teardown flow, but three things
the customer needs to do still end at a backend refusal:

1. **Change a deployed plan.** A revision can be made only from a draft or
   rejected revision, so an approved, deployed plan can never change.
2. **Deploy again.** After a verified teardown, or once a plan expires
   unapplied, a new plan request for the same revision returns the earlier
   request and its unusable plan.
3. **Find and revoke an older API credential.** There is no list endpoint.

## Current repo state

`main` after PR #780: plan and apply runs report `plan_mode`; a teardown
plan binds the newest successful apply *of the same revision*; four checks
(plan request, worker preparation, result persistence, approval) and the
apply credential broker treat only the newest revision as current.

## Research / references used

- Terraform state is scoped per organization, project, environment, account
  and region, not per revision, so a newer revision of the same plan plans
  against the same state: its apply is an in-place update.
- `GeneratedPlanApplyRun.artifact_id` and the artifact's runner id are
  unique, so a fresh runner attempt yields a fresh saved plan that is
  reviewed, preflighted and approved on its own.

## Work planned for the PR

- An **approved** revision can be revised (as draft or rejected ones already
  can). A new revision is a draft, so the usual submit and approval apply.
- `revision_is_current`: the newest revision governs, and so does the newest
  approved one until a newer revision is approved. All five staleness checks
  and the apply credential broker use it. While a change waits, the live
  deployment can still be planned, for example for a teardown; once the
  change is approved, the old revision is stale.
- A teardown plan binds the newest successful apply **of the whole customer
  plan**, so the teardown of an updated deployment reverses it, whichever
  revision applied it.
- `POST /api/v1/generated-plan-runs/{run_id}/replan` (creator or admin,
  `Idempotency-Key`): gives a ready request a new runner attempt only when
  its plan expired unapplied, or when it is a deploy whose deployment has
  since been torn down and verified gone. Otherwise it is refused, because
  the plan still applies. It uses the requeue path shared with retry and is
  audited as `generated_plan_run.replan_requested` with the reason. The limit
  is 20 per request.
- Plan-run views add `updated_at`, so a re-planned request shows when it
  last changed.
- `GET /api/v1/api-credentials` (admin): id, name, scopes, created and
  revoked time; never the token or its digest.

## Acceptance criteria

- [x] An approved revision can be revised; a submitted one still cannot.
- [x] A pending change does not stop a teardown of the live deployment; an
      approved change makes the earlier revision stale.
- [x] A teardown after an update reverses the newest deployment.
- [x] An expired plan, or a deploy whose deployment was torn down, can be
      planned again under the same request; a plan that still applies cannot;
      an unfinished teardown does not unlock a re-plan; replaying a key does
      not start another attempt.
- [x] Credentials are listed without secret material, admin only.
- [x] Full suite, lint, pyright and the OpenAPI contract pass.

## Acceptance status

All criteria met in unit tests. Hosted certification of an update and a
redeploy follows on the deployed release.

## Tests / validation performed

- `tests/test_nova_lifecycle_updates.py` (7 tests): expiry re-plan with
  idempotent replay, refusal while the plan applies, re-plan after a verified
  teardown (and not after `TEARDOWN_INCOMPLETE`), teardown plans never
  re-planned, an approved plan revised while its deployment stays
  tear-down-able, submitted revisions still locked, and the credential list.
- Updated: the revision-rule message and the exact plan-run fields.
- `pytest`: 2738 passed. `ruff`, complexity, `pyright` (0 errors) and
  `scripts/export_openapi.py` pass.

## Evidence files produced

`contracts/openapi-v1.json` regenerated with the two new routes.

## Boundaries

- A re-plan never reuses an earlier saved plan; each attempt needs its own
  review, preflight and approval.
- No change to apply, destroy or credential issuance beyond the
  current-revision rule.

## Follow-up work

- Frontend: offer "Change requirements" on approved plans, "Plan again" for
  expired or torn-down plans, and the credential list.
- Hosted: certify an update and a redeploy end to end.
