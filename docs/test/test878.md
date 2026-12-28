# test878 — Health-check Kubernetes stacks through their CloudFront edge

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `228a81615494865e0c6e61f78a028fcd8430e93b` (merge of `fix/eks-health` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #878's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q`: 3229 passed. `make lint` is clean. pyright reports the same 3 errors in `nova_apply_codebuild.py` on main.

## Observed result

- Run c84f0d0a: `"state": "APPLIED_UNHEALTHY"`, `"endpoint": null`. `curl https://d8b0bms5ya1f4.cloudfront.net/healthz` returned 200.

## Teardown

No teardown recorded in the PR.

## Final boundary

- The hosted health gate on a fresh apply.
