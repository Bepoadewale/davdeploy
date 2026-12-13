# test678 — Nova blueprint release candidate evidence

Date: 2026-12-05
Execution type: GitHub CI fixture validation only; no customer workload run
Customer repository: None; representative synthetic workload cases
Commit: Bootstrap documentation commit; final RC commit pending
AWS account: Not used
AWS region: us-east-1 is the configured target; no AWS API was called by this evidence log

## Resources created

None. No AWS resource was created by this release candidate so far.

## Commands executed

- `git diff --check` — passed through commit `ce350a0f`; no local test suites were run
- GitHub PR CI — pending the completed release candidate; this draft skips the matrix
- Blueprint fixture Terraform validation — pending blueprint implementation
- Hosted AWS environment canary workflow added but not run; deferred until AWS Support restores account services
- Protected Terraform plan now requires a successful canary run for the same commit
- Protected Terraform plan rejects reruns and a second plan run for the same candidate commit
- Added regression coverage for batched independent plan-access findings and one-attempt model feedback; not run locally, awaiting the final RC GitHub CI run
- Merged `origin/main` at `7a18e562` into the draft branch and reconciled the protected-plan workflow with SHA-pinned actions.
- Tightened the protected-plan canary check to require an actually successful canary job, so a skipped workflow job cannot count as a passing canary. Regression coverage is pending GitHub CI.
- Draft PR checks were skipped; they do not count as passing validation.
- GitHub Actions draft-contract run [48595115989](https://github.com/Bepoadewale/davdeploy/actions/runs/48595115989) passed 286 focused tests, Ruff and the complexity ratchet on commit `3c1baddb`. The full PR matrix remains pending the complete candidate.
- Draft-contract run [48595779599](https://github.com/Bepoadewale/davdeploy/actions/runs/48595779599) passed 295 focused tests, Ruff and the complexity ratchet on commit `0b64f620`. The Lambda source builder now records an immutable S3 version and rejects unversioned artifacts; the hosted Nova worker does not yet consume it.
- Draft-contract run [48728553926](https://github.com/Bepoadewale/davdeploy/actions/runs/48728553926) passed the focused tests and all five synthetic provider-schema and Terraform validation cases on commit `ef4591d1`. It failed the complexity ratchet for the resource renderer. The Linux provider checksum was added after the previous fixture run exposed an incomplete cross-platform lock.
- Draft-contract run [48729939352](https://github.com/Bepoadewale/davdeploy/actions/runs/48729939352) passed its focused tests, five Terraform fixture validations, Ruff and the complexity ratchet on commit `cdc55d8a`. These checks use synthetic plans and do not establish hosted readiness.
- Draft-contract run [48730321994](https://github.com/Bepoadewale/davdeploy/actions/runs/48730321994) passed those checks on commit `485dec66`, including tenant/environment-specific blueprint names.
- Draft-contract run [49154329273](https://github.com/Bepoadewale/davdeploy/actions/runs/49154329273) passed 1,154 focused tests, five Terraform and provider-schema fixtures, Ruff and the complexity ratchet on commit `f3d3cb9b`. The composed relational blueprint has not yet produced a real saved plan; source-artifact integration, log-group support and hosted verification remain open.
- Draft-contract run [49155768009](https://github.com/Bepoadewale/davdeploy/actions/runs/49155768009) passed all five provider-schema, ownership and Terraform validation fixtures and the API contract on `bc64e2c5`. It failed two prompt-description tests and the complexity ratchet; follow-up changes are pending CI.
- Draft-contract run [49156161258](https://github.com/Bepoadewale/davdeploy/actions/runs/49156161258) passed on `a2e09c0f`, including the corrected guidance and complexity checks. The full PR matrix remains pending.
- Read-only GitHub inspection of `Bepoadewale/fitness-backend` at `319008b2a4f2a62d0cff34e57194725a37a3f3b5` found a Flask `app.py` and no root `index.py`; the inspected application uses in-memory data. It is not evidence that the blueprint's required Lambda, relational, storage and queue behavior exists. The new static artifact-entrypoint check awaits CI and cannot prove application behavior.

## Observed result

No customer workload was submitted or deployed. The blueprint compiler passes five synthetic Terraform validation cases, but historical failure replay and hosted integration remain unfinished. The plan runner now has source code for staging a supplied ZIP, checking its digest against the proposal, and preserving it in the approved workspace bundle. The hosted worker does not yet supply that ZIP or independently establish its source provenance. Those integrations and final GitHub CI remain required. Live Bedrock benchmarking, protected planning, and customer workload execution remain unverified while the account-level AWS service restriction is active.

## Teardown

Not applicable. No resources were created.

## Final boundary

This is one release-candidate evidence log, not evidence of a real AWS customer workload. No approval, apply, or destroy was performed. Preserve the protected control-plane state and all existing test/audit evidence.
