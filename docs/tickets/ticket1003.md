# ticket1003: let a container composition be planned again over its own deployed resources

PR: #1003
Branch: container-refreshed-plan

## Problem / goal
The live full fitness-backend deploy failed part-way (project 5e8d6fbc; fixed in #1002). Planning it again over the 41 resources it had created was refused (PLAN_POLICY_DENIED) by six container checks. The same refusal would meet every later deploy of this composition, a push included.

## Current repo state
- After a refresh, AWS reports some settings in another form:
  - A role lists its inline policies (the plan's own role policies).
  - A bucket reports disabled versioning.
  - The encryption rule carries an empty KMS key ID.
  - A pool reports its unset email settings as empty strings.
- The checks accepted only the create-time form. Only the worker role accepted a refreshed queue grant, and only while it was the role's sole policy.

## Research / references used
- A local reproduction: the 12 free resources (IAM, S3, Cognito) were applied from the real configuration, then the full composition was planned over them. It gave the same six denials.

## Work planned for the PR
- A refreshed role may report exactly the plan's own role policies for it; each is still checked for its exact grant.
- Accept disabled versioning, an empty KMS key ID with AES-256, and the pool's refreshed email settings, each in its exact form.

## Acceptance criteria
- A plan over the deployed composition passes policy.
- A refreshed role reporting any grant the plan does not make is refused, and so is enabled versioning.

## Acceptance status
Met: the local plan over real resources gives REVIEW_REQUIRED and its apply scope builds.

## Tests / validation performed
- 3 new tests; the first fails on main. Full suite: 3796 passed. make lint and the doc check passed.

## Evidence files produced
- None.

## Boundaries
- Plan policy only.

## Follow-up work
- A replan request retried while its first attempt is still running gets a 409 instead of that attempt's result; the replan itself goes ahead.
