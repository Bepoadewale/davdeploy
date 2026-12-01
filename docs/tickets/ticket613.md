# ticket613 — make Nova's conditional proposal shapes explicit

PR: #613
Branch: `fix/nova-conditional-proposal-contract-613`

## Problem / goal

The deployed v67 plan-only run reached bounded Pydantic validation but failed
before producing an artifact. Safe diagnostics reported a missing
`source_resource_id` on `event_processing` assertions, `fixture_case_id` on two
assertion kinds that do not accept it, and misplaced typed secret references on
Lambda and IAM role policy resources. PR #612 improved the broad proposal
schema, but left these conditional shapes implicit inside generic arrays/maps.

This PR gives assertion kinds with conditional required fields dedicated tool
arrays and keeps other checks in the existing shared array. It makes the
secret-reference locations explicit in the resource-argument schema and prompt.
The existing Pydantic contract, provider schema checks, ownership validation,
security policy, and plan policy remain the final authority.

## Current repo state

- `main` is at `0d191414ee51af69d98e4566511fd00034d8accb` (PR #612).
- PR #612 is deployed and verified; the v67 attempt failed before artifact
  staging, CodeBuild, or Terraform.
- The v67 run remains audit evidence and will not be retried.
- No valid customer saved plan exists. The customer review remains undecided
  and unexecuted. No workload approval, apply, or destroy has occurred.

## Research / references used

- [Amazon Nova tool use](https://docs.aws.amazon.com/nova/latest/nova2-userguide/using-tools.html): recommends using schema constraints and limiting nesting for performance.
- [Amazon Nova tool schema definition](https://docs.aws.amazon.com/nova/latest/userguide/tool-use-definition.html): documents the constrained ToolInputSchema subset and top-level fields.
- Repository contract: `generated_deployment_contract.py` defines the typed
  health assertion discriminators and the only accepted RDS-managed secret
  reference placements.

## Work planned for the PR

- Separate event-processing, retrieval, inference, and network health assertions
  into arrays whose schemas expose their kind-specific required fields.
- Keep other assertion kinds in the existing `health_assertions` array, with a
  restricted discriminator and no fixture/source fields.
- Normalize the tool-facing arrays into the unchanged typed
  `health_assertions` contract before Pydantic validation.
- Make exact Lambda and `aws_iam_role_policy` secret-reference locations
  explicit in the tool schema and generation instructions.
- Add offline schema and adapter regressions. Do not issue a hosted model call
  until this exact change has passed review, merge, protected deployment, and
  package-identity verification.

## Acceptance criteria

- [x] Event processing requires `source_resource_id` in its tool schema.
- [x] Retrieval and inference assertions use their matching fixed
  `fixture_case_id`; unrelated assertion arrays reject extra fields.
- [x] Network connectivity requires `port` in its tool schema.
- [x] The adapter maps dedicated arrays into the shared typed contract, and the
  existing strict contract rejects incompatible fields.
- [x] The typed `managed_rds_secret_consumers` input names the declared database,
  Lambda, role policy, and `_SECRET_ARN` variable; trusted code inserts only the
  fixed typed reference and policy grant at approved locations. Only an
  `aws_rds_cluster` is accepted, matching the existing strict contract.
- [x] Safely normalized resource IDs in the binding resolve to the same
  canonical IDs in the inserted typed references.
- [x] No Terraform, provider, IAM, tenant, approval, policy, or execution gate
  was weakened.
- [x] Focused and full repository validation and documentation checks pass.
- [ ] Review, final-head CI, merged-main CI, protected exact-plan deployment,
  and release identity checks pass.
- [ ] After deployment, at most one fresh hosted v68 plan-only attempt is run;
  no customer approval, apply, or destroy occurs in this package.

## Acceptance status

The v68 tool contract now separates health assertion kinds with conditional
fields and uses a typed secret-consumer binding instead of asking the model to
place secret references in dynamic resource arguments. The adapter compiles the
binding to the one Lambda environment location and one fixed RDS role grant;
the unchanged strict Pydantic/provider/security/policy checks still validate the
result. Focused tests pass (119); full verification passes (2,230 tests, Ruff,
configuration, OpenAPI, and Compose syntax); docs conventions and diff checks
pass. PR review, hosted CI, protected deployment, and one v68 hosted plan-only
run remain pending.

## Tests / validation performed

- Focused: `python -m pytest tests/test_terraform_generation.py -q` — 119 passed.
- Full: `GITHUB_PR_NUMBER=613 make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399` — 2,230 tests passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose syntax passed (one pre-existing Starlette/httpx deprecation warning).
- `GITHUB_PR_NUMBER=613 python3 scripts/check_doc_conventions.py` — passed.
- `git diff --check` — passed.
- PR CI and review: pending.

## Evidence files produced

- `docs/test/test613.md`

## Boundaries

- Preserve v67 failure run `ae3c5290-b28f-4412-95c9-60e8ec6401ba` and review
  revisions as audit evidence.
- Keep the customer plan decision unset. Do not approve, apply, or destroy a
  customer workload.
- Never inspect or persist raw Nova output, customer repository contents,
  credentials, saved-plan bytes, or Terraform state.
- Do not modify or destroy existing control-plane resources beyond the exact
  protected control-plane release process required after merge.

## Follow-up work

After protected deployment and exact package identity verification, make at
most one new review-only v68 plan attempt. Inspect safe diagnostics and
value-free plan/cost evidence. If there is no valid saved plan, use that full
structured feedback to design the next complete offline-tested contract change
before spending another hosted attempt. Stop at the user's plan-decision boundary
only if a valid, costed, policy-checked saved plan exists.
