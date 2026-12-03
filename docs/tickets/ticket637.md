# ticket637 — combine Nova secret-binding and rationale repair feedback

Branch: `fix/nova-secret-binding-rationale-637`  
PR: #637

## Problem / goal

Advance the first hosted acceptance gate by making the bounded Nova repair actionable when a typed managed RDS secret-consumer binding remains uncompiled and required resource rationales are missing.

## Current repo state

- Backend `main` is `fe6aec39191a08af66edb4822498db6001c9952e` (PR #636 merged).
- The protected release built from that source is healthy. Its hosted generator diagnostics identify prompt version `terraform-nova2-contract-v87`; the prior handoff called the release v88, but the source constant confirms the generator prompt was still v87.
- One fresh plan-only run, `0d05f8d9-cf45-404a-b256-69b07243bf40`, failed before CodeBuild with `NOVA_GENERATION_FAILED`. Sanitized feedback contained an uncompiled `managed_rds_secret_consumers` binding and missing `resources[*].rationale` fields. It produced no proposal artifact, Terraform plan, price/policy result, or workload execution. This run will not be replayed.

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
- Required GitHub checks and review pass before merge. — The implementation/evidence head passed all seven required checks in run `47152651367`; source diff was reviewed locally and GitHub shows no review requests, comments, or unresolved findings. A docs-only ticket update will create a new head, so its checks are still pending.
- A later protected release and one fresh plan-only hosted run produce an inspectable, valid, costed, policy-checked saved plan. — Pending; this PR alone cannot establish it.

## Tests / validation performed

`make verify VENV=/Users/adewale/Projects/davdeploy/.venv-pr399` passed: 2,265 tests, Ruff, Actions configuration, OpenAPI snapshot, and Docker Compose configuration. Focused Nova suites passed 238 tests. `GITHUB_PR_NUMBER=637 .../python scripts/check_doc_conventions.py` passed. All seven required GitHub checks passed in run `47152651367` for head `0e2769bccab8989071b30ee8253985bc9765c12b`. One existing Starlette/httpx deprecation warning remains.

## Evidence files produced

- `docs/test/test637.md`.

## Boundaries

- Do not replay the failed run or create a replacement request before this change is reviewed, merged, protectedly released, and verified live.
- Keep the customer revision unapproved. Do not approve, apply, or destroy a customer workload.
- No AWS resources are created or modified by this source change.

## Follow-up work

After merge, complete the protected control-plane plan/apply and health checks, verify the deployed package and prompt version, then submit at most one fresh plan-only request for the same unapproved content. Stop at the first valid costed plan review boundary and record its artifact, cost and policy evidence without exposing raw plan/state data.
