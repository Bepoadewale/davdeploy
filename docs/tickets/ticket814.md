# ticket814: HTTPS health gate and verified teardown for container services

PR: https://github.com/Bepoadewale/davdeploy/pull/814
Branch: `feat/container-health-teardown`

## Problem / goal
After an apply, the container web service needs gate 5 (health) through its own
public endpoint. A teardown needs gate 6 to prove every resource it created is
gone. Both checks handled only the serverless API blueprints.

## Current repo state
- Health probes sign execute-api requests with a session scoped to one API.
- Teardown verification knows tables, buckets, queues, functions, roles, RDS
  resources, VPCs, subnets and security groups.

## Research / references used
The ECS Express spike state: `ingress_paths: [{access_type: PUBLIC, endpoint:
https://da-….ecs.us-east-1.on.aws}]`, service in cluster `default`, and a
log group at `/aws/ecs/<name>`.

## Work planned for the PR
- **Health.** A plan whose manifest has `container_image` is probed at the one
  public ECS Express endpoint in its region. Each check is an unsigned HTTPS GET
  that never follows redirects. Only `http_response` assertions are offered.
  Each probe retries for up to 10 minutes while the first task starts.
- **Teardown.** It records the service (named exactly the tenant name, in
  cluster `default`), the ECR repository, the `/aws/ecs/<name>` log group,
  the internet gateway and the route table. Gateways and route tables must carry
  the DavDeploy tag. It then proves each one absent; an INACTIVE service counts
  as absent.
- **Results.** The worker accepts the new teardown kinds.

## Acceptance criteria
- A healthy container passes gate 5.
- A service still answering errors after 10 minutes fails gate 5.
- A draining service, or a kept log group, is a teardown survivor.

## Acceptance status
Met in tests; the hosted cycle follows.

## Tests / validation performed
Full suite, lint, pyright; new `tests/test_container_health_teardown.py`
(13 tests).

## Evidence files produced
None.

## Boundaries
No IAM changes: the apply session already holds these reads.

## Follow-up work
- Hosted container certification.
- Frontend support.
