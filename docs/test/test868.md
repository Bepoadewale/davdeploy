# test868 — fix(nova): a VM launch is authorized by its template's own tags

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `2cc137dbbb405d3c1e22632d21cc0973e8c52119` (merge of `fix/vm-runinstances-template-deny` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #868's verification report; the PR is the primary record.

## Resources created

- CloudTrail 16:29:18: `ec2:RunInstances on resource: ...launch-template/lt-03e22f93fb15629d8 with an explicit deny in an identity-based policy: ...davdeployNovaApplyVms-...`. The template was created at 15:56:08.

## Commands executed

- `.venv/bin/python -m pytest -q`: 3180 passed. `make lint` is clean.
- Simulator: `new denials []`, and `live(old) denials [('ec2:RunInstances', 'launch-template/lt-probe-launch')]`.

## Observed result

- CloudTrail 16:29:18: `ec2:RunInstances on resource: ...launch-template/lt-03e22f93fb15629d8 with an explicit deny in an identity-based policy: ...davdeployNovaApplyVms-...`. The template was created at 15:56:08.

## Teardown

No teardown recorded in the PR.

## Final boundary

- The hosted re-apply follows publish.
