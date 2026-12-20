# test667

Date: 2026-12-05
Execution type: Hosted Nova acceptance correction; v115 control-plane release and one hosted plan-only request completed
Customer repository: `Bepoadewale/fitness-backend`
Candidate: v115 duplicate Terraform address repair
Commit: `0c7bc3b7a6d300ec0ef92f0b4e6867f18a4503c9`
AWS account: `654654474502`
AWS region: `us-east-1`

## Resources created

The prior v114 request failed before artifact or plan creation. No customer workload resources were created. The v115 control-plane release and hosted request are pending.

## Commands executed

- Authenticated read-only API preflight used the repository `ProductApiClient` and existing Keychain session; no token was printed.
- Protected v114 Terraform plan/apply workflow runs `47462826134` / `47463434488` completed for merge SHA `f4de5d0ea5f656757f05dfee8dc6ea3c6a55a543`; exact saved plan was applied.
- Local test suites are intentionally not run for this hosted acceptance goal.
- Bootstrap CI run `47464962450` found the required `Commit:` marker missing from this evidence file; added the implementation SHA in commit `6627b75a`.
- CI runs `47465249245` and `47465379730` failed Python and local E2E on two stale v112 test expectations after the prompt version bump. Both test expectations were updated to v113.
- Final PR-head CI run `47466138307` passed all eight jobs on `fd36bd5b12f84de6828f0cba1a940a43c03f8052`: Python 2,350 passed with one Starlette deprecation warning; pip-audit found no known vulnerabilities (private package unavailable on PyPI); local E2E and cloud contracts passed.

## Observed result

The single v114 run `907bde2a-d477-4cb3-89f0-9492c31f4a39` failed as `NOVA_GENERATION_FAILED` / `proposal_invalid`, prompt `terraform-nova2-contract-v112`, after five attempts and four retries. Sanitized feedback reported `duplicate_terraform_address`. It used 72,862 input tokens, 9,482 output tokens, and 56,610 ms; estimated cost was unavailable. No artifact, proposal hash, plan, cost estimate, or policy result was produced. The revision decision remains null and execution remains `UNEXECUTED_APPROVAL_ONLY`. Do not replay the run.

The CI failure was in repository tests, not the hosted Nova request: two checks still expected `terraform-nova2-contract-v112` after v115 intentionally bumped the contract to v113. The checks now expect v113.

The v115 protected plan/apply runs `47468389054` / `47468922526` completed on merge SHA `fce9b575dd61d5506f87294484c7eaef91da1ee3`: 0 add, 8 change, 0 destroy/replace; exact saved plan integrity passed and migrations completed after one Aurora resume retry. All six Lambdas were Active/Successful with a common package hash, the release object used SSE-KMS, and public `/healthz` returned `ok`. Post-release preflight found the Nova profile ACTIVE, both Bedrock invoke actions allowed by API-role simulation, the verified connection and unchanged approval-required source plan; all 113 prior generated runs were terminal.

The single v115 run `44810fe6-ecfa-4c8f-9454-d74370329306` failed as `NOVA_GENERATION_FAILED` / `proposal_invalid`, prompt `terraform-nova2-contract-v113`, after five attempts and four retries. Sanitized feedback reported secret-like credential fields in both Lambda and role-policy arguments and `lambda_bound_environment_variable_conflict` in the RDS secret binding. Usage was 72,877 input tokens, 10,573 output tokens, and 62,013 ms; estimated cost was unavailable. No artifact, proposal hash, plan, cost estimate, or policy result was produced. No raw proposal or customer payload was retrieved. PR #668 tracks the combined repair.

## Teardown

None required; no customer workload resources were created.

## Final boundary

Review-only hosted plan acceptance remains pending. The next candidate is PR #668 and will use a fresh revision and exactly one v116 hosted request. No customer decision, approval, workload execution, apply, or destroy has occurred.
