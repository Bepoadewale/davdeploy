# ticket679

PR: https://github.com/Bepoadewale/davdeploy/pull/679
Branch: `fix/aurora-idle-session-679`

## Problem / goal

Allow the production Aurora Serverless v2 control-plane cluster to reach zero capacity after eligible idle database sessions are closed. Configure PostgreSQL `idle_session_timeout` to 15 minutes at the cluster level.

## Current repo state

`infrastructure/terraform/serverless-control-plane/main.tf` defines the control-plane Aurora PostgreSQL cluster and enables auto-pause when `aurora_min_capacity` is zero. It did not define a custom cluster parameter group or an idle-session timeout. The engine version variable defaults to Aurora PostgreSQL 16.15.

## Research / references used

- Repository Terraform source and variables under `infrastructure/terraform/serverless-control-plane/`.
- AWS Aurora PostgreSQL parameter reference: https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/AuroraPostgreSQL.Reference.ParameterGroups.html
- AWS docs describe `idle_session_timeout` as terminating sessions waiting for a client query, excluding sessions inside an open transaction. Its configured duration is in milliseconds.

## Work planned for the PR

- Add an Aurora PostgreSQL cluster parameter group whose family follows the configured engine major version.
- Set `idle_session_timeout` to `900000` milliseconds with immediate parameter application.
- Attach the parameter group to the serverless control-plane cluster.
- Grant the GitHub Terraform apply role only the create and modify actions for DavDeploy Aurora cluster parameter groups.
- Apply the cluster parameter-group association immediately so RDS reboots the writer and the setting takes effect without waiting for the maintenance window.
- Record exact GitHub CI validation and any unverified deployment behavior.

## Acceptance criteria

- [x] The parameter group family follows the configured Aurora PostgreSQL major version.
- [x] The cluster parameter group sets `idle_session_timeout` to 900000 ms.
- [x] The auto-pausing control-plane cluster is associated with that parameter group.
- [x] The Terraform apply role receives no parameter-group delete permission and is scoped to `cluster-pg:davdeploy-aurora-postgresql*`.
- [x] The cluster applies the association immediately; AWS requires a writer reboot before a new cluster parameter group takes effect.
- [x] GitHub CI validates the updated Terraform and permission scope.
- [ ] The operations-bootstrap IAM policy is deployed before the serverless control-plane apply.
- [ ] The protected serverless plan/apply completes and the effective database parameter is verified.

## Acceptance status

Implementation and hosted CI are complete. Deployment and runtime verification remain open.

## Tests / validation performed

- No local tests run, per the project owner's instruction to use hosted CI instead.
- `git diff --check` — passed.
- GitHub Actions run [50604830175](https://github.com/Bepoadewale/davdeploy/actions/runs/50604830175) — all eight jobs passed for implementation commit `c4a961e7`, including repository tests, Terraform/OpenTofu validation and formatting, TFLint, Checkov, and documentation conventions.

## Evidence files produced

- No customer workload evidence; this PR does not execute a workload.

## Boundaries

Associating the new parameter group requires an RDS writer reboot and may briefly interrupt API requests. The timeout applies to idle sessions outside an open transaction; it does not by itself prove that all connection sources stop activity or that the cluster reaches zero capacity.

## Follow-up work

After merge, apply the operations-bootstrap policy first, then deploy through the protected Terraform plan/apply workflow. Confirm the cluster members are in sync, read the effective database parameter, and observe serverless capacity and connection counts for auto-pause behavior.
