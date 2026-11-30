# test606 — Nova plan-access resource repair

Date: 2026-11-30

Execution type: Hosted control-plane release and Nova plan-only verification;
no customer plan approval or apply.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic validation plan; source contents were not
retrieved.

Commit: Implementation commit pending; based on
`026baeae3225a81d88ab1b8cad1acf55125fbebe` (merged PR #605).

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

PR #605's protected control-plane saved plan and exact release were applied.
No customer workload resource was created. Hosted v61 failed before CodeBuild
and Terraform planning.

## Commands executed

- Protected plan `46457494443` and exact saved-plan apply `46458955981`.
- Read-only AWS account, release ZIP hash, six Lambda hash, and `/healthz`
  verification.
- Authenticated CLI created and submitted one same-digest review revision;
  one plan-only run `3e22c0cb-5f2c-4564-8d60-7804002f029e` was requested.
- Focused tests: 230 passed across generation, access-profile, review, and run
  suites.
- Full `make verify`: 2,207 passed; Ruff, Actions configuration, OpenAPI, and
  Compose syntax checks passed.
- Documentation conventions and `git diff --check`: pending.
- Required GitHub CI, PR review, and post-release v62 run: pending.

## Observed result

PR #605 merged as `026baeae3225a81d88ab1b8cad1acf55125fbebe`; merged-main CI
`46456554162` passed all seven checks. Protected plan was applyable/complete
with 0 additions, 8 in-place updates, 0 destroys/replacements, one known
runner-role inline-policy drift item, eight no-op outputs, and hosted
certification disabled. Exact saved-plan apply succeeded and migrations passed.
`/healthz` returned HTTP 200. The versioned exact-commit ZIP SHA-256 matches all
six deployed control-plane Lambda functions.

The fresh revision `fb631aab-e878-4139-8fc7-2ac65e06e50f` is `SUBMITTED`, has
digest `fd5fe3df754750cbb62ab06c4d41c125d0aa3c12bb7304917f5ed3905f272d14`,
`decision=null`, and execution boundary `UNEXECUTED_APPROVAL_ONLY`. Its one
v61 run failed before CodeBuild/Terraform with `plan_access_profile_mismatch`;
the safe validator labels were `aws_aps_workspace`, `aws_grafana_workspace`,
and `aws_secretsmanager_secret`. The run used two attempts/one repair, 20,854
input tokens, 5,471 output tokens, and 25,079 ms; cost was unavailable. No
artifact or workload was produced. Preserve the failed run; do not retry it.

## Teardown

No customer resources were created; no teardown was required. Do not remove
control-plane state, artifacts, or audit evidence.

## Final boundary

The control-plane deployment and v61 validation failure do not establish a
valid hosted saved plan, customer workload deployment, lifecycle certification,
or GPU readiness. The submitted customer review remains unapproved.
