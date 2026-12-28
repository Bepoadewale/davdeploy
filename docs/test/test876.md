# test876 — Let EKS tag a new cluster and EC2 take the node role

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `5792ad17b318d3d37a5b9a3ad08ef020f1565640` (merge of `fix/eks-create` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #876's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q`: 3227 passed. `make lint` is clean.

## Observed result

- Apply build: `DavDeploy terraform failure: EKS CreateCluster 403 AccessDeniedException`.
- `simulate-principal-policy`: `eks:TagResource * explicitDeny`; PassRole of the node role to ec2.amazonaws.com was `implicitDeny`.

## Teardown

No teardown recorded in the PR.

## Final boundary

- The hosted cluster creation follows this PR's deploy and the stack update.
