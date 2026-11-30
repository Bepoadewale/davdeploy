# test605 — exact API Gateway route health target

Date: 2026-11-30

Execution type: Deterministic proposal tests, protected control-plane release,
and hosted Nova plan-only verification. No customer plan approval or apply.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic source plan; source contents were not retrieved.

Commit: Merged PR #605
`026baeae3225a81d88ab1b8cad1acf55125fbebe`; based on
`23debef0706f683bb5a31caa95943b4edb85cebe` (merged PR #604).

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

Only the protected control-plane saved plan was applied. Hosted v61 run
`3e22c0cb-5f2c-4564-8d60-7804002f029e` failed before CodeBuild/Terraform and
created no plan artifact or customer workload.

## Commands executed

- Focused tests: 175 passed across `test_terraform_generation.py` and
  `test_generated_deployment_contract.py`.
- Full `make verify`: 2,207 passed; Ruff, Actions configuration, OpenAPI, and
  Compose syntax checks passed.
- Documentation conventions and `git diff --check`: passed.
- PR-head CI `46455349240` and merged-main CI `46456554162` passed all seven
  checks. Automated review initially caught duplicate exact API routes being
  filtered before uniqueness checking; the fix and regression passed a second
  full verification, and refreshed review on `a4a89b64` completed with no
  findings.
- Protected exact-SHA plan `46457494443`: applyable/complete, 0 additions,
  8 in-place updates, 0 destroys/replacements, one previously reviewed
  runner-role inline-policy drift, eight no-op outputs, and certification
  disabled. Exact saved-plan apply `46458955981` succeeded and migrations
  passed.
- `/healthz` returned HTTP 200. Exact versioned release ZIP
  `releases/serverless-control-plane/026baeae3225a81d88ab1b8cad1acf55125fbebe/davdeploy-control-plane.zip`
  has base64 SHA-256
  `RMgB1r3lhYaiQjHGkvcPW1o966ijp21coASnoLouWLE=`; all six Lambda hashes match.
- Automated review found that a second resource with the same API route key
  could be filtered before uniqueness checking. The normalizer now counts all
  matching routes on that API first; the duplicate-route regression and full
  `make verify` passed after the fix.
- One fresh review-only revision was created and submitted with the same digest.
  Its v61 run failed at the next gate, `plan_access_profile_mismatch`, with
  safe rejected type labels `aws_aps_workspace`, `aws_grafana_workspace`, and
  `aws_secretsmanager_secret`. It used 2 attempts/1 repair, 20,854 input
  tokens, 5,471 output tokens, 25,079 ms; cost was unavailable. No artifact or
  workload resulted. Preserve the run and do not retry it.
- PR #606's local validation, CI/review, protected release, and fresh v62
  plan-only result: pending.

## Observed result

The triggering v61 failure
`e55ab3aa-8c95-4280-88ac-2870fb18be77` reported an `http_response` assertion
targeting an `aws_apigatewayv2_route`. PR #605 deterministically maps only a
unique exact API/route/integration/stage graph; duplicate matching route keys
fail closed. After deployment, the next v61 run passed that validation and
failed at the fixed plan-access profile on the three listed resource types.
The proposal, model response, target resource IDs, and source text were not
retrieved.

## Teardown

No customer workload resources or local containers were created. Preserve the
review revision and failed run as audit evidence.

## Final boundary

The control-plane deployment and failed plan-only run do not prove that a valid
hosted customer saved plan exists, that a workload was deployed, or that
GPU/lifecycle acceptance has passed.
