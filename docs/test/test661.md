# test661

Date: 2026-12-04
Execution type: Hosted production generation diagnostic; review-only request
Customer repository: None; DavDeploy control plane only
Commit: `d2fdfb53` implementation, `38a1d209` test correction, `a21228ed` final checked head
AWS account: 654654474502
AWS region: us-east-1

## Resources created

- No customer AWS workload resources.
- Review-only customer revision `73193ab4-e9b0-43ae-9eaf-d2ab965e61a4` was submitted with no
  decision and `UNEXECUTED_APPROVAL_ONLY` execution state.
- One hosted Nova generation run, `03c244dc-cb45-4515-88fc-821789ffa05d`, failed before artifact
  creation.

## Commands executed

- Authenticated submission of exactly one review-only generated-plan request.
- Read-only generated-plan run history and detail queries.
- `git diff --check` for the implementation and regression tests.
- GitHub pull request run `47406071848`: Ruff passed; 2,343 tests passed and the two new tests
  failed because their test resources were incompatible with the assertion kinds. Local end-to-end
  verification failed on the same tests. The docs check required the PR-numbered ticket file. No
  local test suite was run.
- Follow-up run `47408133338`: the PR-numbered ticket existed, but documentation checks found three
  required sections missing. Python and local end-to-end checks also failed; Python identified one
  remaining assertion-target mismatch for the TLS test. The ticket sections and target type have
  since been corrected. That run ended before the current head's checks completed.
- Run `47409294343` includes the corrected resource target and its Python job passed. Its docs check
  still received the older PR event body, before the required verification-report section was
  added. The PR description now includes all three required report subsections; a synchronize run
  must verify the corrected report.
- Final corrected implementation check `47410741561` on `e6aec1b0` passed all eight required CI
  jobs: docs conventions, Python, policy, secrets, cloud contracts, local end-to-end, supply chain,
  and Terraform security. Python reported 2,345 passed with one Starlette deprecation warning;
  `pip-audit` found no known vulnerabilities. See the linked GitHub run for the exact logs.
- Evidence-complete exact head `a21228ed` passed all eight checks in run `47411839050`, including
  the PR verification-report check and the same Python, local end-to-end, cloud-contract, and
  security gates. No local test suite was run.

## Observed result

- The run failed after five attempts with `NOVA_GENERATION_FAILED` / `proposal_invalid`.
- Sanitized validation feedback contained two `extra_forbidden` entries at
  `health_assertions[*].operation`.
- No plan artifact or proposal digest was created; no decision, approval, workload apply, or destroy
  occurred.
- The candidate normalizes away the database-only `operation` field from other assertion kinds and
  preserves strict validation for database assertions. Hosted CI remains the acceptance check.

## Teardown

- No customer workload resources were created, so no infrastructure teardown was needed.
- The review revision and terminal run record are retained as audit evidence.

## Final boundary

This is a review-only generation diagnostic. It does not authorize a customer decision, approval,
Terraform apply, or destroy. The target is a valid, inspectable, costed, policy-checked review-only
plan.
