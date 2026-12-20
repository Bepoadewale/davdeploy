# test666

Date: 2026-12-05
Execution type: Hosted Nova acceptance correction; control-plane release and one hosted plan-only request completed.
Customer repository: `Bepoadewale/davdeploy`
Commit: `89caa28d539ee744a52a4351f6493181923a3a80` (base)
AWS account: `654654474502`
AWS region: `us-east-1`

## Resources created

No customer workload resources were created. The v113 and v114 requests failed before artifact or plan creation. The v114 control-plane release completed; its hosted request did not produce a plan.

## Commands executed

- Read-only inspection of the v113 safe diagnostics, managed-secret binding compiler, feedback guidance, and schema regression locations.
- `git diff --check` — passed before commit and after the schema-size correction.
- Local test suites — intentionally not run for this hosted acceptance goal.
- GitHub Actions run `47459764297` — six jobs passed; `python` and `local-e2e` failed on the same schema-size assertion (7,552 bytes vs. 7,500).
- GitHub Actions run `47460560893` — all eight jobs passed on implementation commit `192ef640`; Python reported 2,349 passed and one Starlette deprecation warning. Dependency audit found no known vulnerabilities; private `davdeploy` is not published on PyPI and could not be audited there.
- Merged-main CI `47462052222` passed all eight jobs on `f4de5d0ea5f656757f05dfee8dc6ea3c6a55a543`.
- Protected v114 Terraform plan/apply runs `47462826134` / `47463434488`: 0 add, 8 change, 0 destroy/replace; exact saved plan `tfplan: OK`; migrations completed after one Aurora-resume retry.
- Read-only deployed checks confirmed all six Lambdas Active/Successful with matching code hashes, the exact release ZIP version SSE-KMS encrypted, and public `/healthz` returned `ok`.
- Post-release preflight confirmed the Nova inference profile ACTIVE, API role simulation allowed both Bedrock invoke actions, quotas 2,000 requests/minute and 8,000,000 tokens/minute, connection VERIFIED / PROFILE_VERIFIED, source plan APPROVAL_REQUIRED, and 112 previous generated runs terminal. CloudWatch had no datapoints for Invocations, ServerErrors, or Throttles in the last 20 minutes; this is not evidence of zero errors.

## Observed result

Hosted v113 run `07927d76-f055-4929-b314-fd529563460e` terminated as `NOVA_GENERATION_FAILED` / `proposal_invalid` after five attempts and four retries. Safe feedback identified `role_policy_resource_type_mismatch` in the managed RDS secret binding. No artifact, Terraform plan, cost estimate, policy result, or customer decision was produced. The v114 implementation passed all eight CI jobs; final PR-head CI is tracked in the PR verification report. The next hosted request has not been issued.

The single v114 run `907bde2a-d477-4cb3-89f0-9492c31f4a39` terminated as `NOVA_GENERATION_FAILED` / `proposal_invalid`, prompt `terraform-nova2-contract-v112`, after five attempts and four retries. Safe feedback reported `duplicate_terraform_address`. Usage was 72,862 input tokens, 9,482 output tokens, and 56,610 ms; estimated cost was unavailable. No artifact, proposal hash, plan, cost estimate, or policy result was produced. No raw proposal or customer payload was retrieved.

## Teardown

None required; no customer workload resources were created.

## Final boundary

Review-only hosted plan acceptance remains pending. The next candidate is PR #667 and will use a fresh revision and exactly one v115 hosted request. No customer decision, approval, workload execution, apply, or destroy has occurred.
