# ticket637 — combine Nova secret-binding and rationale repair feedback

Branch: `fix/nova-secret-binding-rationale-637`
PR: #637

## Problem / goal

Advance the first hosted acceptance gate by making the bounded Nova repair actionable when a typed managed RDS secret-consumer binding remains uncompiled and required resource rationales are missing.

## Current repo state

- Backend `main` is `27d7806d73710192c669b982baef0a6f6f1c2097` after PR #637 merged.
- PR #637 final head `e967eecdb4ca6c467e700f418084dea3add9f25e` passed all seven checks in run `47153818207`; merged-main CI `47154844034` passed. Protected control-plane plan `47155609225` and exact saved-plan apply `47157167109` succeeded; the Lambdas are healthy on the v88 prompt package.
- The first post-release v88 plan-only run, `4560c750-46d4-4546-9616-3f784cd1cbf7`, failed before CodeBuild with `NOVA_GENERATION_FAILED`. Safe feedback identified two extra `health_assertions[*].operation` fields. It produced no proposal hash, artifact, Terraform plan, price/policy result, or workload execution. This run will not be replayed.

## Research / references used

- `apps/api/src/davdeploy/terraform_generation.py`: `_normalize_nova_managed_rds_secret_consumers`, `_SECRET_CONSUMER_BINDING_NOT_COMPILED_GUIDANCE`, `_apply_combined_repair_guidance`, and `NOVA_TERRAFORM_PROMPT_VERSION`.
- PR #636 correctly reports the binding failure, but its standalone guidance still tells the model to set a policy value. The normalizer already supports omitting the designated `aws_iam_role_policy.arguments.policy`, allowing trusted code to compile the fixed grant.
- Sanitized hosted feedback also reported missing rationales, but no combined instruction joined that requirement to the secret-binding repair.

## Work planned for the PR

- Give the model one fixed combined instruction for an uncompiled binding plus missing resource rationales.
- Tell it to omit the designated role policy's `arguments.policy`, preserve the exact typed binding and existing graph, and add a concise rationale to every resource.
- Identify the changed generator prompt as v88.
- Add regression coverage for combined feedback and update current-version assertions.

## Acceptance criteria


## Acceptance status

- Combined feedback attaches only fixed, value-free guidance to the secret-binding diagnostic. — Met; the regression checks the fixed combined instruction and confirms the trusted context digest is not exposed.
- The guidance requires omission of model-authored IAM policy and a rationale on every resource. — Met; the designated policy field must be omitted, and every resource must have a concise rationale.
- Focused tests and Ruff pass. — Met; 238 focused tests pass and Ruff passes.
- Required GitHub checks and review pass before merge. — Met; final head `e967eecdb4ca6c467e700f418084dea3add9f25e` passed all seven checks in run `47153818207`; PR #637 merged as `27d7806d73710192c669b982baef0a6f6f1c2097` with no unresolved review feedback.
- The protected release passed, and a fresh hosted run used prompt v88. — Met; exact plan/apply runs `47155609225`/`47157167109` succeeded, six Lambdas share the exact release hash, and `/healthz` returned 200. Hosted plan-only run `4560c750-46d4-4546-9616-3f784cd1cbf7` used v88 but failed on two extra health assertion fields before any Terraform plan.
- Produce an inspectable, valid, costed, policy-checked saved plan. — Pending; the first hosted acceptance gate remains unmet.

## Tests / validation performed

`make verify VENV=/Users/adewale/Projects/davdeploy/.venv-pr399` passed: 2,265 tests, Ruff, Actions configuration, OpenAPI snapshot, and Docker Compose configuration. Focused Nova suites passed 238 tests. `GITHUB_PR_NUMBER=637 .../python scripts/check_doc_conventions.py` passed. Final-head PR CI run `47153818207` passed all seven checks. One existing Starlette/httpx deprecation warning remains.

## Evidence files produced

- `docs/test/test637.md`.

## Boundaries

- Do not replay the failed run or create a replacement request before this change is reviewed, merged, protectedly released, and verified live.
- Keep the customer revision unapproved. Do not approve, apply, or destroy a customer workload.
- No AWS resources are created or modified by this source change.

## Follow-up work

PR #638 addresses the next hosted blocker, missing typed guidance for health assertion extra fields. After its merge, release and health checks, make at most one new same-digest unapproved plan-only request. Stop at the plan review boundary; do not approve or apply the customer workload.
