# test581 — Minimum Nova proposal preserves required behavior

Date: 2026-11-29
Execution type: Synthetic proposal/repair tests; hosted Nova plan-only verification after release
Customer repository: `Bepoadewale/davdeploy`
Commit: `474f0856b667c75fff7073030e90300034da7aca` (implementation; evidence commit pending)
AWS account: `654654474502` (same-account customer isolation)
AWS region: `us-east-1`

## Resources created

None. This PR covers deterministic prompt guidance and local tests. The hosted
run will be plan-only; no customer workload apply is authorized here.

## Commands executed

- Pending focused tests, full verification, documentation conventions, and
  final-head GitHub Actions checks.
- Read-only hosted v39 diagnostics were retrieved for run
  `dc549efe-24c9-4e59-b4c3-7e4bb4410e4a`; no AWS resource or Terraform plan was
  created.

## Observed result

The v39 run `dc549efe-24c9-4e59-b4c3-7e4bb4410e4a` failed before CodeBuild with
`plan_access_profile_mismatch`; safe feedback listed unsupported
`aws_amp_workspace` and `aws_grafana_workspace`. It used two attempts/one
repair, 16,125 input tokens, 6,424 output tokens, and 30,525 ms; the model
reported no cost estimate. It created no proposal artifact or Terraform plan.
The source revision remains submitted and unapproved.

Focused tests passed (93) at implementation commit
`474f0856b667c75fff7073030e90300034da7aca`. The first full run found two
expected test assertions still pinned to prompt v39; those were updated to
v40. Final full `make verify` passed (2,133 tests, Ruff,
Actions configuration, OpenAPI snapshot, Compose syntax). Documentation
conventions and diff checks passed. These are synthetic prompt/repair tests;
they do not prove an actual Nova call, deterministic semantic completeness,
or AWS workload behavior. Implementation-head GitHub CI run `46233987204`
passed all seven checks, including GitHub-hosted `local-e2e`; automated code
review found no issues on code head `ae1a0ef`. A final CI run is pending for
the evidence-head commit. A fresh v40 hosted plan-only run remains pending.

## Teardown

Not applicable. No AWS workload resources were created.

## Final boundary

The PR must retain all explicit customer behaviors and deterministic health
assertions, omit only non-required services, and leave approval and execution
gates unchanged. No deployment or lifecycle certification is claimed.
