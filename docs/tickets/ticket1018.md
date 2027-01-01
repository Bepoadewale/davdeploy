# ticket1018: keep the API under IAM and Lambda size limits

PR: #1018
Branch: aws-size-limits

## Problem / goal
On 1 January 2027 there were two size-limit failures:
- davdeploy-api's inline policies reached 10,133 of IAM's 10,240-byte aggregate limit, and an apply that overflowed them took the API down (#1015).
- The Lambda environment was 4,032 bytes, over the 4,000-byte precondition, and blocked plans until #1012.

This PR does three things:
- moves inline grants into managed policies;
- moves static settings out of the Lambda environment into SSM;
- refuses, at plan time, any saved plan that would hit either limit.

## Current repo state
- davdeploy-api had six inline policies.
- Both Lambdas carried about 60 settings in their environment.
- `runtime_config.py` already loaded a few settings from the `/davdeploy/runtime-config` SSM parameter at cold start.
- #1017 let the control-plane apply create `davdeploy-runtime-*` managed policies.

## Research / references used
- IAM quotas: 10,240 bytes of inline policy per role in total; 6,144 characters per managed policy.
- Lambda: 4 KB of environment variables per function.
- SSM: 4 KB per Standard parameter, 8 KB per Advanced parameter.

## Work planned for the PR
- Turn `nova-plan-only-codebuild` and `nova-plan-only-artifacts` into managed policies (`davdeploy-runtime-api-nova-plan-only-*`) attached to davdeploy-api. This frees about 4,000 inline bytes.
- Move every static setting into the runtime config parameter, now on the Advanced tier with a 7 KB precondition. The Lambda environment keeps only five keys:
  - `DAVDEPLOY_HOSTED_MODE`;
  - `ALLOW_CLOUD_PLAN` and `ALLOW_CLOUD_APPLY`, which the loader does not accept because they aren't `DAVDEPLOY_*`;
  - the parameter name;
  - `DAVDEPLOY_RUNTIME_CONFIG_SHA256`, the fingerprint of the parameter's JSON. A settings change still changes the environment, so instances restart. The loader refuses a parameter that doesn't match.
- `scripts/check_aws_size_limits.py` reads `terraform show -json` and fails if any of these is true:
  - a role's inline policies exceed 9,216 bytes (1 KB of headroom);
  - a managed policy exceeds 6,144 characters;
  - a Lambda environment exceeds 4,000 bytes.

  The plan workflow runs it before it saves a plan, so an oversized plan can never be applied.

## Acceptance criteria
- The full test suite passes.
- A plan of the branch passes the gate and destroys only the two replaced inline policies.
- After apply:
  - the API and worker start and serve;
  - the Lambda environment is five keys;
  - davdeploy-api's inline total is well under the limit.

## Acceptance status
Met. Evidence is in docs/test/test1018.md.

## Tests / validation performed
- pytest over the full suite, plus new tests in tests/test_aws_size_limits.py and tests/test_runtime_config.py.
- A local read-only plan run through the gate.

## Evidence files produced
- docs/test/test1018.md.

## Boundaries
- No permission is added or widened. The two managed policies have the same statements as the inline ones.

## Follow-up work
- Container and static-site build grants leave this role when builds move to customer accounts.
