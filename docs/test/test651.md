# test651 — Nova managed RDS secret environment repair

Date: 2026-12-04 UTC

Execution type: Hosted Nova plan-only acceptance; no customer AWS workload apply

Customer repository: `Bepoadewale/fitness-backend` synthetic acceptance project

Commit: v99 deployed control-plane merge SHA `8ccdcb3f7ee9ac9a02a260c5c59faf9be4dcd2e3`; v100 candidate follows

AWS account: `654654474502`

AWS region: `us-east-1`

## Commands executed

- Protected control-plane plan/apply workflow for the merged v99 candidate.
- Read-only Lambda, release object, Bedrock inference profile, IAM simulation, quotas, CloudWatch, connection, source plan, revision, and generated-run history checks.
- Authenticated read-only DavDeploy API calls using the existing macOS Keychain CLI session.
- One v99 hosted generated-plan request after clean preflight.
- No local test suite, raw model output, customer payload, saved-plan/state bytes, credentials, or signed URLs were accessed.
- No direct Bedrock probe was made.

## v99 deployment evidence

- Main CI run `47271102411` passed all seven checks for `8ccdcb3f7ee9ac9a02a260c5c59faf9be4dcd2e3`.
- Protected plan `47272009327` was complete/applyable with 0 adds, 8 in-place changes, 0 destroys/replacements; one existing inline-policy drift; hosted certification false. Manifest matched merge SHA, run, attempt, and Terraform root. Plan and manifest were KMS-encrypted.
- Apply `47272815492` verified `tfplan: OK`, applied 8 changes with no adds/destroys, and confirmed database migrations. All six Lambdas are Active/Successful with a shared CodeSha matching the exact versioned, KMS-encrypted release ZIP. `/healthz` returned `{"status":"ok","product":"davdeploy"}`.

## v99 read-only preflight

- Runtime configuration enabled Nova (`us.amazon.nova-2-lite-v1:0`), runner, reviews, role verification, credential broker, and Terraform state; hosted certification was false. Authenticated `/api/v1/me` returned HTTP 200.
- The inference profile was ACTIVE; IAM simulation allowed `InvokeModel` and `InvokeModelWithResponseStream`. Nova 2 Lite quotas were 2,000 requests/minute and 8,000,000 tokens/minute. Sampled API Lambda Errors and Throttles were zero.
- Connection `3964addb-9f00-4c87-b829-2c3cd3b0b48c` was VERIFIED / PROFILE_VERIFIED for account `654654474502`; credentials were not stored and deployment permission was not granted.
- Source plan `17caa57d-a5f1-4ab9-9f30-9eb1179789cb` remained `APPROVAL_REQUIRED` with the expected digest. All 97 listed generated-plan runs were terminal; none were active.

## Observed result — v99

- Review revision `f04518fa-6ad7-4613-a64d-b389147c36c3` was submitted with no decision (`UNEXECUTED_APPROVAL_ONLY`).
- Exactly one plan-only request was accepted: `2feb0058-a08e-452b-b0a6-666aa3441346`; idempotency key `nova-v99-c7325e22-ada5-4534-88fa-fc4ad7905812`.
- Terminal state was `FAILED`, error `NOVA_GENERATION_FAILED`, failure `structured_response_invalid`, response category `tool_use_shape_invalid`, prompt `terraform-nova2-contract-v99`. Usage: 3 attempts, 2 retries, 28,000 input tokens, 4,440 output tokens, 51,642 ms; cost unavailable.
- Safe validation feedback identified a credential value and `lambda_environment_conflict`. No proposal hash, artifact, or Terraform plan was produced. Do not replay the run.

## v100 CI evidence

- Initial PR CI run `47280170993` had 3 failures (docs-conventions, Python, and GitHub Docker end-to-end) and 4 passes. It found a missing required `PR:` marker and two regression assertions that expected phrases different from the fixed guidance. The same two assertion failures appeared in Python and Docker end-to-end; the marker and assertions were corrected in the follow-up commit.
- Follow-up CI run `47280825828` passed six checks; docs-conventions required the exact `## Research / references used` heading in ticket651. The heading was corrected before the final-head run.
- GitHub CI run `47281923507` passed all seven checks on code revision `090a1d72b7caae423890636d2ccd94b0cbe65acc`; the docs/evidence follow-up `57c06feb` passed all seven checks in run `47282729279`. No local tests were run.

## Resources created

No customer workload resources were created. No teardown was required. The customer revision remains undecided and unexecuted.

## Teardown

No teardown was needed because the v99 hosted run produced no artifact and created no customer workload resources.

## Final boundary

No customer approval, apply, or destroy occurred. The v99 run is terminal. The v100 candidate adds precise repair guidance and bounded diagnostics; it must pass CI, protected release, and fresh read-only preflight before one new hosted request.
