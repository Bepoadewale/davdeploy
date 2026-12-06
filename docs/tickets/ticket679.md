# ticket679

PR: https://github.com/Bepoadewale/davdeploy/pull/679
Branch: `fix/aurora-idle-session-679`

## Problem / goal

Allow the production Aurora Serverless v2 control-plane cluster to reach zero capacity when any client leaves a database session idle. Configure PostgreSQL `idle_session_timeout` to 15 minutes at the cluster level.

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
- Record exact GitHub CI validation and any unverified deployment behavior.

## Acceptance criteria

- [x] The parameter group family follows the configured Aurora PostgreSQL major version.
- [x] The cluster parameter group sets `idle_session_timeout` to 900000 ms.
- [x] The auto-pausing control-plane cluster is associated with that parameter group.
- [x] GitHub CI validates the Terraform change.
- [x] No AWS apply or customer workload run occurs in this PR.

## Acceptance status

Met. All acceptance criteria are satisfied. The Terraform implementation is complete, and the required GitHub CI run passed.

## Tests / validation performed

- No local tests run, per the project owner's instruction to use hosted CI instead.
- `git diff --check` — passed.
- GitHub Actions run [47656978677](https://github.com/Bepoadewale/davdeploy/actions/runs/47656978677) — all eight jobs passed, including Terraform/OpenTofu validation and formatting, TFLint, Checkov, repository tests, and documentation conventions.

## Evidence files produced

- No customer workload evidence; this PR does not execute a workload.

## Boundaries

The timeout only applies to idle sessions that are not inside an open transaction. This PR changes Terraform source only and does not deploy the parameter group or prove live scale-to-zero behavior.

## Follow-up work

After merge, deploy through the protected Terraform plan/apply workflow and confirm the effective cluster parameter and serverless auto-pause behavior.
