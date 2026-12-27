# ticket915: allow DescribeAlarms as a resource-less read (profile v37)

PR: #915
Branch: describe-alarms-read

## Problem / goal
The live alarm sync for the redeployed go-app created its four alarms and its topic, then failed: `AccessDenied … cloudwatch:DescribeAlarms on resource: arn:aws:cloudwatch:us-east-1:654654474502:alarm:*`. So stale alarms could not be removed, and the live service panel could not show alarm states.

## Current repo state
- #911 and #913 allowed `cloudwatch:DescribeAlarms` on `alarm:davdeploy-ops-*` in both the deploy role's spend policy and the operations session.

## Research / references used
- The live denial: CloudWatch evaluates `DescribeAlarms` against `alarm:*`, whatever prefix the call lists.

## Work planned for the PR
- `DescribeAlarms` joins the resource-less reads (`OPS_METRIC_ACTIONS`). It returns alarm settings, never data. Writes stay on `alarm:davdeploy-ops-*`.
- Profile v37, and retain the v36 template key.

## Acceptance criteria
- Both session policies and the spend policy grant `DescribeAlarms` only on `*`, and no write widens.

## Acceptance status
Met in unit tests. Live after the v37 stack update.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3387 passed.
- `make lint`, `make openapi-check`: passed.

## Evidence files produced
- `tests/test_operations.py::test_describe_alarms_is_a_resource_less_read_because_aws_checks_it_against_every_alarm`

## Boundaries
- None.

## Follow-up work
- None.
