# test862 — fix(planner): price the virtual machine profile as its blueprint

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `7e66636adb3ea1bb90a29b9f980df6316de376cd` (merge of `fix/vm-planner-estimate` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #862's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q`: 3157 passed. `make lint` is clean.

## Observed result

- Hosted 409: "no viable architecture: ... estimated upper cost including required Prometheus/Grafana monitoring exceeds the hard monthly budget; ... the workload asks for a virtual machine it controls ...".

## Teardown

No teardown recorded in the PR.

## Final boundary

- The hosted VM deploy follows this deploy.
