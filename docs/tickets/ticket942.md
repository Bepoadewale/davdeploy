# ticket942: share IAM simulations between resources with the same context

PR: #942
Branch: batch-iam-simulations

## Problem / goal
The permission check simulated each plan resource in its own `SimulatePrincipalPolicy` call. A container plan made 16 calls and a serverless plan 17. IAM throttles these calls per account, and two checks at once could hit the limit.

## Current repo state
- `_simulate_plan_permissions` made one call per resource, six at a time.

## Research / references used
- Live `SimulatePrincipalPolicy` responses in account 654654474502:
  - With several `ResourceArns`, each action's result lists `ResourceSpecificResults`, one decision per resource.
  - The action-level `MissingContextValues` joins every resource's list.
  - IAM refuses some action mixes: "require different authorization information", for example API Gateway's path actions with its tagging.

## Work planned for the PR
- **Grouping:** resources with the same context share a call, up to 20 per call; `*` is always simulated alone. IAM evaluates every action against every resource, and only the pairs the plan needs count.
- **Per-resource results:** a shared call reads each resource's own decision and missing context.
- **Refused mixes:** when IAM refuses to mix actions, those resources are simulated again in groups with the same actions.
- **Fails closed:** a shared call that names a resource twice, omits one or adds one fails the check, as do other errors.

## Acceptance criteria
- Same verified pairs and gaps as before, with fewer calls.

## Acceptance status
Met.
- **Live**, against the deploy role of connection `3964addb`, the old and new code returned byte-identical results:

  | Plan | Calls before | Calls after |
  | --- | --- | --- |
  | Container | 16 | 6 |
  | Serverless | 17 | 12 |
  | Four DynamoDB tables | 4 | 1 |
  | Three tables in another account | 3 | 1 |

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3465 passed.
- `make lint`: passed.
- A live old-against-new comparison with the production retry settings (adaptive, 10 attempts).

## Evidence files produced
- `tests/test_nova_apply_role_profile.py`

## Boundaries
- Read-only IAM simulations; nothing was created.

## Follow-up work
- None.
