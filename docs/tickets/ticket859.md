# ticket859: Let a plan granted no apply scope be planned again

PR: #859
Branch: fix/replan-blocked-scope

## Problem / goal

A ready plan whose runner could grant it no apply scope is never approvable:
its planning boundary says `approval_allowed: false` and the artifact shows
`PLANNING_BOUNDARY_BLOCKED`. Replanning was refused with "this plan still
applies", so the customer was stuck.

In practice this happens when a resource in the customer's account changes
outside DavDeploy so that it no longer matches the tenant's scope. Here, a
CloudFront distribution's comment was edited by hand. Once the customer puts it
right, only a fresh plan can apply.

## Current repo state

`_replan_reason` allows planning again only for an expired plan, a failed apply
or a torn-down deployment.

## Research / references used

- Hosted attach plan 34932810: the runner manifest's `customer_apply_access`
  was `UNAVAILABLE`. A local replay of the saved plan raised "saved plan changes
  a resource outside its tenant prefix" (the distribution's comment had drifted).

## Work planned for the PR

- New replan reason `APPLY_SCOPE_UNAVAILABLE`: an unapplied plan made with
  tenant-isolated state whose planning boundary refuses approval.

## Acceptance criteria

- Such a plan can be planned again.
- An approvable plan, or a first plan without remote state, still cannot.

## Acceptance status

Met.

## Tests / validation performed

- `pytest` (3129 passed), including three new parametrized cases.
- `make lint`, `scripts/check_doc_conventions.py`.

## Evidence files produced

None.

## Boundaries

- No change to what a plan may do; planning only reads the customer's account.

## Follow-up work

- Frontend: offer "Plan again" for this blocker and describe it truthfully.
