# ticket852: probe certificate requests the way IAM evaluates them

PR: https://github.com/Bepoadewale/davdeploy/pull/852
Branch: `fix/custom-domain-probes`

## Problem / goal
The hosted custom-domain deploy for `calc.davdeploy.tech` planned 10 creates, but its permission preflight was `UNVERIFIABLE`: "IAM permission simulation response is invalid". Two of #850's ACM probes did not match how IAM evaluates them:
- `acm:RequestCertificate` on `"*"` comes back with IAM's resource template `arn:${Partition}:acm:$region:${Account}:certificate/*`, so the response check rejected it. On a concrete certificate ARN the simulator never allows it.
- The certificate reads probed on `"*"` hit the session's own deny. ACM authorizes them against a certificate ARN.

## Current repo state
- `static_site_simulation_targets` probed RequestCertificate and the reads on `"*"`.
- `_record_simulation_result` required `EvalResourceName` to equal the probe resource.

## Research / references used
- `iam simulate-custom-policy` and `simulate-principal-policy` against the live v21 role. RequestCertificate is allowed only for `"*"` (reported as the template), and implicitly denied for any concrete ARN, even under `Resource: "*"`.

## Work planned for the PR
- Probe the certificate actions on a tagged probe ARN, the reads on an untagged probe ARN (like a deleted certificate), and RequestCertificate with ListCertificates on `"*"` with the tenant request tag.
- Accept, for a `"*"` probe only, IAM's own resource-template name.

## Acceptance criteria
- The preflight simulation verifies every pair for both custom-domain phases against the live role.

## Acceptance status
Met. `_simulate_plan_permissions` against the live role verified 44 pairs for each phase.

## Tests / validation performed
- `tests/test_static_site_custom_domain.py`: template acceptance only for `"*"`, and the RequestCertificate probe shape.
- Full suite: 3107 passed. `make lint` and `pyright` are clean.

## Evidence files produced
None.

## Boundaries
No session or ceiling change. The template rule applies only to `"*"` probes and IAM's `${Partition}`/`$region`/`${Account}` template.

## Follow-up work
Re-run the hosted custom-domain deploy.
