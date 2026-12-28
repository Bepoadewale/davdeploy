# test849 — fix(nova): accept ECS's own role on a created worker service

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `dbe88cd0146d4c9ed9e8e465929db4d20dc5811d` (merge of `fix/worker-service-linked-role` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #849's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- Local replay of hosted update plan e9d1997a…. Before: `container_worker_service_invalid`, pricing INCOMPLETE. After: review findings only, pricing COMPLETE (5496–16124).
- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 3068 passed. `make lint` exit 0; `pyright` 0 errors.

## Observed result

- Planned `aws_ecs_service.worker.iam_role`: `/aws-service-role/ecs.amazonaws.com/AWSServiceRoleForECS`.

## Teardown

No teardown recorded in the PR.

## Final boundary

- The hosted update re-run follows the deploy.
