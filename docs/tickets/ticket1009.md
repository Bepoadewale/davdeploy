# ticket1009: accept a teardown survivor of every kind the verifier reports

PR: #1009
Branch: teardown-record-every-kind

## Problem / goal
The dispatcher validates a teardown's record before accepting the build result, and its list of survivor kinds had fallen behind the verifier. A surviving cache, SSM parameter, CloudFront distribution or origin access control, certificate, VM instance or launch template, Kubernetes cluster, load balancer, target group, user pool, or VM log group made the record invalid. The dispatcher then rejected the whole result as "did not match its approved run", with an uncertain outcome. The customer got no list of what was left.

## Current repo state
- `_TEARDOWN_NAMED_KINDS`, `_TEARDOWN_ID_PREFIXES` and a log-group special case in nova_apply_dispatch.py.

## Research / references used
- nova_teardown.py: the form in which each kind is recorded (tenant name, AWS ID or ARN).
- nova_apply_dispatch.py:200: an invalid record raises an uncertain-outcome error.

## Work planned for the PR
- One table, `_TEARDOWN_ITEM_NAMES`, with each reportable kind and its exact name form.

## Acceptance criteria
- A survivor of every kind the verifier checks gives a valid record, shown to the customer.
- Names outside the tenant forms, and unknown kinds, are still refused.

## Acceptance status
Met.

## Tests / validation performed
- tests/test_teardown_record_kinds.py (3 cases):
  - the test covers every BlueprintResources field;
  - the verifier's own output with every kind surviving validates, both UNVERIFIED and STILL_PRESENT;
  - foreign names are refused.
- The survivor case fails on main.
- Full suite: 3808 passed. make lint and the doc check passed.

## Evidence files produced
None.

## Boundaries
- Validation only. The verifier and the apply session are unchanged.

## Follow-up work
None.
