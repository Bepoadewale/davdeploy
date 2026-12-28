# ticket950: name where a refused plan result failed; fail a push whose plan was refused

PR: #950
Branch: plan-refusal-detail

## Problem / goal
The live deploy-on-push check's second push (go-app, eu-west-1) stayed in PLANNING. Its plan run
(edbf5657) had finished as RECONCILIATION_REQUIRED, "Failed check: unclassified", within a minute.
- The push never noticed: it waited for a plan that could not come, up to its three-hour limit.
- "unclassified" said nothing about which step refused the result, so it could not be diagnosed without the
  control plane's logs.

## Current repo state
- `_safe_plan_result_check` names only DavDeploy's own ValueError-type messages; any other error (TypeError,
  KeyError, an AWS client error, a parser error) is just "unclassified".
- The push's plan step failed only on FAILED or BLOCKED runs.

## Research / references used
- Hosted run edbf5657: `error_code` PLAN_RESULT_RECONCILIATION_REQUIRED, `error_summary` "... Failed check: unclassified."
  The project's first plan, 18a4b9f1, was verified; this was its first plan with remote state.

## Work planned for the PR
- An unclassified error also names its class, the DavDeploy function and line that raised it, and for an AWS client
  error its operation and error code: fixed identifiers only, never the message.
- A push whose plan run is RECONCILIATION_REQUIRED fails at once: "the new build's plan could not be verified".

## Acceptance criteria
- A TypeError, KeyError or ClientError is reported as `unclassified (<class>[, <operation>, <code>][, in <function> line <n>])`,
  and no message text appears.
- The push fails as soon as its plan is refused.

## Acceptance status
Met in tests. After the deploy, re-planning the live project names the failing step.

## Tests / validation performed
- `tests/test_plan_result_check_detail.py`, `tests/test_push_deploy.py` (the new test fails without the fix).
- Full suite and `make lint`.

## Evidence files produced
- None.

## Boundaries
- The cause of run edbf5657's refusal is fixed separately, once this names it.

## Follow-up work
- Fix the refused check.
