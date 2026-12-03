# ticket643 — retain safe provider error categories for Nova failures

Branch: `fix/nova-provider-error-categories-643`
PR: #643 (draft)

## Problem / goal

Preserve a fixed, non-sensitive provider error category from the AWS SDK through
Nova generation failure and hosted plan-run diagnostics. Keep raw AWS messages,
request payloads, and credentials out of customer-visible records.

## Current repo state

- Backend main is `5b1d796260c01197f79c7a836ba46b839e1177a4` (PR #642).
- Hosted v93 plan-only run `5aeb529d-5eee-4a3c-8412-5b6bb45971f4` failed before
  proposal hash, CodeBuild, artifact, pricing, policy, or Terraform plan. Safe
  diagnostics reported `provider_unavailable`, one attempt, and zero tokens.
- Bedrock inference profile is ACTIVE and worker-role permission simulation
  allows `bedrock:InvokeModel`; no underlying provider error category was
  persisted. Raw model output was not read and no customer resource was created.

## Research / references used

- Safe hosted v93 run detail and read-only CloudWatch / Bedrock metrics.
- `model_gateway.py` AWS SDK exception handling and structured failure path.
- `terraform_generation.py` and `service.py` safe failure persistence.

## Work planned for the PR

- Map known SDK error codes and transport exception classes to a fixed category
  enum; map unknowns to one safe fallback.
- Propagate only that category through generation diagnostics.
- Add tests that verify safe categories survive persistence while raw messages,
  account data, and request values do not.
- Update ticket642/test642 with the hosted v93 outcome and add test643 evidence.

## Acceptance criteria

- Known access, quota, availability, timeout, request, and transport errors map
  to fixed categories. — Met; code and transport exceptions use fixed mappings.
- Unknown provider errors map to a safe fallback; raw messages never persist. — Met; constructor and endpoint tests reject unknown categories.
- Focused and full validation pass. — Met; 258 focused and 2,289 full tests, Ruff, Actions configuration, OpenAPI, and Compose passed.
- Final-head PR CI passes and PR merges. — Pending
- One fresh same-digest hosted request reaches an inspectable, costed,
  policy-checked saved plan. — Pending

## Acceptance status

- Fixed categories and safe fallback implemented. — Met.
- Focused and full validation — Met; 258 focused tests and 2,289 full tests passed. Documentation conventions and `git diff --check` passed.

## Tests / validation performed

- `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest -q tests/test_queue_and_model_gateway.py tests/test_terraform_generation.py tests/test_nova_plan_runs.py` — 258 passed.
- `make verify VENV=/Users/adewale/Projects/davdeploy/.venv-pr399` — 2,289 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose config passed. One existing Starlette/httpx deprecation warning.
- `GITHUB_PR_NUMBER=643 /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python scripts/check_doc_conventions.py` — passed.
- PR CI `47208458078` — all 7 jobs passed for implementation head `b99a46c4896979ecffe64a620e1f97514a9ff5f9`.
- Final-head PR CI `47209310305` — all 7 jobs passed for `b842966bd98e2df9a9a1f74ab572974a875f083e`.

## Evidence files produced

- `docs/test/test643.md`
- Updated `docs/tickets/ticket642.md` and `docs/test/test642.md`

## Boundaries

- Do not retry hosted run `5aeb529d-5eee-4a3c-8412-5b6bb45971f4`.
- Do not invoke Bedrock directly outside the hosted workflow.
- Keep the customer revision unapproved. No customer apply or destroy.
- Never persist raw provider error text, request data, credentials, or model output.

## Follow-up work

- After release, make one fresh same-digest plan-only request and stop at the
  customer decision boundary if a valid artifact is produced.
