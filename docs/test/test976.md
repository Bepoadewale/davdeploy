# test976 — safe hosted Nova plan-policy denial diagnostics

Date: 2026-12-31
Execution type: hosted DavDeploy request, read-only AWS CodeBuild log inspection, and hosted GitHub Actions CI; no local test suite or customer infrastructure mutation.
Customer repository: `fitness-backend-hosted-container`
Commit: DavDeploy control-plane `cdd47423fc8fd4af0ceb02313b9cca04e6f5c049`; submitted revision `29d2f698-bbf7-476f-a045-8c0b43b0867b`.
AWS account: redacted from this public evidence file; account boundary was verified by the hosted plan runner.
AWS region: `us-east-1`

## Resources created

None. The customer plan did not produce a reviewable saved-plan artifact. No customer plan was approved or applied.

## Commands executed

- `uv run davdeploy-hosted-plan-smoke --revision-id 29d2f698-bbf7-476f-a045-8c0b43b0867b --idempotency-key paidreadiness-r1-cdd47423-20261231 --confirmation PLAN_ONLY_HOSTED_SMOKE --timeout-seconds 1200 --poll-seconds 60` — the CLI reused the existing failed run record and started a new CodeBuild attempt; this was contrary to the prior ticket's no-retry instruction and will not be repeated for this revision.
- Read-only hosted API inspection of run `94f1f995-0250-45d7-be0b-8570e567a874`.
- Read-only CodeBuild and CloudWatch inspection of build `davdeploy-nova-plan-only:a10b752a-809e-4744-8dac-5dc9ed5fe061`.
- `git diff --check` — passed. Local test suites were not run; the active Nova goal uses hosted GitHub CI.
- Hosted GitHub Actions CI run [52889014993](https://github.com/Bepoadewale/davdeploy/actions/runs/52889014993) passed all required checks on implementation commit `be57d75a`, including Python, local end-to-end, cloud contracts, policy, documentation, supply chain, secrets, and Terraform security.

## Observed result

- The API run remained `FAILED` and returned `CODEBUILD_FAILED`.
- The exact CodeBuild attempt failed closed with `PLAN_POLICY_DENIED` before writing a saved plan or a result artifact.
- The hosted input described the composed container workload, including PostgreSQL, Valkey, Cognito, private S3 uploads, an SQS queue, a worker and Polly. The exact policy finding was not persisted or exposed by the current runner, so the specific denial cause remains unverified.
- PR #976 adds an encrypted, versioned and run-bound denial result containing only bounded policy finding codes. Hosted CI passed; production deployment and a fresh review-only request remain pending.
- The first hosted PR check on an earlier head found outdated assertions, missing diagnostic-code allowlist entries, a missing type import, and a lint issue. These were corrected before the passing CI run above.
- Hosted CI run `52886868368` passed the policy check but failed the PR-description convention because the report lacked required subsections. The PR report was corrected, and run `52889014993` passed all required checks.
- Hosted CI run `52887215396` passed policy, docs conventions, supply-chain, Terraform security, and cloud contracts. Python and local end-to-end checks failed on a Ruff string-concatenation style error in the new failure helper; the string was explicitly parenthesized before the passing run.

## Teardown

None required. No customer infrastructure was created or changed.

## Final boundary

The failed run remains unapproved and has no artifact that can be approved. Do not retry submitted revision `29d2f698-bbf7-476f-a045-8c0b43b0867b`; use a fresh revision only after the denial diagnostics are deployed and the policy result is understood.
