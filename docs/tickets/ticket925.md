# ticket925: tear down a container service tainted by a failed create

PR: #925
Branch: teardown-tainted-service

## Problem / goal
Found in the eu-west-1 certification. Two container deploys failed while creating their ECS Express service (tasks failed the health check, and the create timed out). Each teardown then failed with "blueprint teardown could not be prepared", which leaves the customer's resources, including an Aurora cluster, running with no way to remove them through DavDeploy.

## Current repo state
- A create that times out leaves `aws_ecs_express_gateway_service` tainted in state with only `service_arn`; `service_name` and `cluster` are null.
- `_container_item` matched `service_name` only, so it saw the service as outside the tenant scope.

## Research / references used
- The two live Terraform states, replayed locally through `blueprint_resources`.

## Work planned for the PR
- With no `service_name`, the name comes from `service_arn`. The ARN must name `service/default/<tenant service>`, and any other ARN is still refused.

## Acceptance criteria
- A tainted service with its tenant ARN is torn down.
- A foreign name, another cluster, or a missing ARN is still refused.

## Acceptance status
Met. Both live states now resolve to their tenant service (and, for the PostgreSQL project, its cluster and final snapshot).

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3405 passed.
- `make lint`: passed.

## Evidence files produced
- `tests/test_container_health_teardown.py::test_a_service_tainted_by_a_failed_create_is_torn_down_by_its_recorded_arn`

## Boundaries
- None.

## Follow-up work
- A failed create should tell the customer that the tasks failed their health checks.
