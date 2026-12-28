# test872 — fix(nova): a VM's destroy session names its tenant

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `b0c6086bf71680db5b1dd5f1650d4e170f5d967d` (merge of `fix/vm-teardown-suffix` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #872's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q`: all pass. `make lint` is clean.

## Observed result

- Apply build for run dd70287a: `DavDeploy exact-plan apply did not complete (approved destroy plan has no tenant-scoped apply session)`.

## Teardown

- The hosted VM teardown planned 14 deletes and passed preflight, then the apply runner refused it before Terraform ran: "approved destroy plan has no tenant-scoped apply session".
- `_teardown_suffix` finds the tenant in the approved session from the data blueprints' bucket or the container blueprint's ECS service. The VM session names neither, only its image repository and log group.
- [ ] Hosted VM teardown
- Apply build for run dd70287a: `DavDeploy exact-plan apply did not complete (approved destroy plan has no tenant-scoped apply session)`.
- The hosted teardown follows this deploy.

## Final boundary

- The hosted teardown follows this deploy.
