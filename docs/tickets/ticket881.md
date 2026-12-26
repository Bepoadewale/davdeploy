# ticket881: a failed apply names its cause and the customer's fix

PR: #881
Branch: feat/apply-failure-guidance

## Problem / goal

A failed apply reached the customer only as "The apply did not complete
successfully". The apply build already reduces Terraform's output to safe,
fixed-vocabulary facts such as `EKS CreateCluster 403 AccessDeniedException`,
but they went only to the CodeBuild log. First runs in a fresh account (the
coming cross-account tests, and every new customer) mostly fail on account
limits or account setup: an EC2 GPU vCPU quota of 0, CloudFront not yet enabled,
a region not opted in. The customer can fix those, but only if told.

## Current repo state

`terraform_failure_diagnostics` produced the lines; `main()` wrote them to stderr.

## Research / references used

- Hosted Kubernetes failures today: `EKS CreateCluster 403 AccessDeniedException`
  was visible only in the CodeBuild log.
- The build role may write only its own `apply-builds/<build ARN>/result.json`,
  and the API may read only that key. A failed build writes no success result,
  so that object is free to hold a failure record. No IAM or infrastructure
  change is needed.

## Work planned for the PR

- The build writes `davdeploy.nova-apply-failure.v1` (run ID, build ID,
  diagnostics) to its result object when Terraform apply fails with diagnostics.
- `read_failure` accepts only that exact shape, with every line matching the
  fixed vocabulary and at most 8 lines. Anything else reads as none.
- The reconciler stores the lines as `failure_diagnostics`. Run detail shows
  them, plus `failure_guidance` for known codes: quota, capacity, account setup
  and permission.

## Acceptance criteria

- A failed build's diagnostics reach the run detail with guidance. A tampered or
  free-text record is ignored. A missing record changes nothing.

## Acceptance status

Met by `tests/test_nova_apply_failures.py` (12 tests, including reconcile to
detail).

## Tests / validation performed

- `pytest` (3243 passed), `make lint` (ratchet unchanged), `make openapi-check`
  and the doc conventions check.

## Evidence files produced

None.

## Boundaries

- No AWS error messages, ARNs or names reach the record: only the existing fixed vocabulary.
- Guidance is advice, not an automatic retry.

## Follow-up work

- A plan-time EC2 quota check for GPU plans (Service Quotas read in the plan role).
