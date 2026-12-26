# ticket831: container + PostgreSQL blueprint (container-postgres-v1)

PR: https://github.com/Bepoadewale/davdeploy/pull/831
Branch: `feat/container-postgres-blueprint`

## Problem / goal
A customer whose container web app needs a relational database could not deploy it: the container blueprint refused any required capability, and the PostgreSQL blueprint only runs Lambda. This adds the first combined workload type: the customer's container image plus one private Aurora PostgreSQL database, and teardown keeps a final snapshot.

## Current repo state
- `validate_blueprint_context` rejected a container image with `relational_data`.
- The container plan policy required an empty container `environment` and `secret`.
- The apply session builder refused a plan that mixed ECS and RDS.
- The ECS task execution role could not read any secret.

## Research / references used
- AWS provider 6.75.0 schema for `aws_ecs_express_gateway_service`: `primary_container` takes `environment` and `secret` (`value_from` names a Secrets Manager ARN), injected at task start by the execution role.
- RDS-managed master secrets are named `rds!cluster-*` and tagged `aws:secretsmanager:owningService=rds` and `aws:rds:primaryDBClusterArn`.
- A local replay compiled the blueprint and ran the real plan pipeline (Terraform 1.14.7, provider 6.75.0) against account 654654474502. The plan created 19 resources. Policy and pricing first refused it (inventory, unknown container values, `publicly_accessible` unknown, Aurora auto-pause pricing, missing bounds, apply scope). Each refusal is fixed here. The plan is the test fixture.

## Work planned for the PR
- `nova_container_blueprint`: `container-postgres-v1` adds:
  - two private database subnets on the VPC's local-only main route table;
  - a security group that admits only PostgreSQL from the VPC and has no egress;
  - a subnet group;
  - an Aurora PostgreSQL Serverless v2 cluster (0–2 ACU, auto-pause), with a managed password, encryption, deletion protection, no Data API, not public, and a per-run final snapshot;
  - a writer instance.

  The service gets `DATABASE_HOST/PORT/NAME/USER`, plus `DATABASE_SECRET` from the managed secret.
- Selection: a container image with `relational_data` requires this blueprint. The prompt version is now v7.
- Contract: a typed `secret_reference` list on the ECS service's `primary_container.secret` is allowed. A plain value is still refused.
- Plan policy: the database inventory and every network and database setting are checked exactly. Only the host and secret, proven to reference this plan's own cluster, may be unknown.
- Pricing:
  - DavDeploy's Aurora bounds apply to an unsized container revision with `relational_data`;
  - Aurora auto-pause to zero is priced with or without the Data API.
- Apply access: a `container_database` scope adds `rds:*` on the tenant prefix, the RDS service-linked role, and the managed-secret and managed-key calls the role ceiling binds to RDS (1,648 of 2,048 bytes). Simulation probes cover RDS, the security group and the service-linked role.
- Customer template: the task execution role gets `secretsmanager:GetSecretValue` only on RDS-managed secrets of `davdeploy-*` clusters. The role profile is now v15.

## Acceptance criteria
- A container image with a PostgreSQL requirement compiles to this blueprint, plans, passes policy with reviews only, prices completely, and gets a tenant-scoped apply session.
- A public or Data-API database, a foreign snapshot name, a public database subnet, open ingress, extra container environment, or a secret reference to anything but the plan's own cluster is denied.
- The plain container blueprint is unchanged.

## Acceptance status
Met in tests and the local plan replay. The hosted deploy, update and teardown follow this deploy.

## Tests / validation performed
- `pytest -q`: 2995 passed, including the new `tests/test_container_postgres_blueprint.py` (20).
- `make lint` and `pyright`: passed with 0 errors.
- `make openapi-check`: matches.
- `scripts/terraform-validate.sh`: valid.
- `aws cloudformation validate-template` on the re-rendered customer template: valid.
- Local plan replay: policy reviews only; pricing COMPLETE at 36.66–244.05 USD a month; apply scope v13 built.

## Evidence files produced
`tests/fixtures/container-postgres/plan.json` and `proposal.json`.

## Boundaries
- One task and one writer. No read replicas, no custom domain and no migrations: the app creates its own schema.
- Final snapshots stay in the customer's account; DavDeploy does not delete them.

## Follow-up work
Publish the v15 template and update the customer stacks. Then run the hosted cycle with fitness-backend, which reads the injected settings (feat/nova-workload-adapter bf262f3).
