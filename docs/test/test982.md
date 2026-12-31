# test982 — Polly intent normalization follow-up

Date: 2026-12-31
Execution type: Regression fix; full GitHub Actions CI; no local test suite or AWS/customer request.
Customer repository: `fitness-backend` is an unexecuted hosted-certification target.
Commit: PR #982 final candidate `e9e9f01b`.
AWS account: Not applicable; no AWS call was made.
AWS region: Not applicable.

## Resources created

None. No customer plan, build, approval, workload, or AWS resource was created.

## Commands executed

- Reviewed CI run [52915704096](https://github.com/Bepoadewale/davdeploy/actions/runs/52915704096).
- Python and local integration checks both found the list/set normalization
  error; local integration checks also found the stale add-on expectation.
- `git diff --check` — passed.
- Full GitHub Actions CI run [52916841903](https://github.com/Bepoadewale/davdeploy/actions/runs/52916841903) — all eight checks passed, including Python and local integration suites.
- No local test suite or hosted customer request was run.

## Observed result

The failing full CI run proved the earlier Nova-contract-only check was
insufficient for this change. The code candidate converts model capabilities
to a set before narrowing generic media, and the existing contract test now
includes speech synthesis as a container add-on. The final candidate passed
all eight required checks, including Python and local integration suites. A
regression test also checks that a generic video request keeps the
unsupported `media` capability instead of being classified as Polly speech.

## Teardown

None required.

## Final boundary

This PR addresses code-test failures only. It does not prove a hosted plan,
customer build, AWS deployment, or the full fitness-backend capability
combination.
