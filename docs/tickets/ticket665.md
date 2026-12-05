# ticket665

PR: https://github.com/Bepoadewale/davdeploy/pull/665
Branch: `fix/nova-v113-event-source-mapping-secret-ref`

## Problem / goal

The v112 hosted request failed after five attempts because Nova put a typed secret reference inside an `aws_lambda_event_source_mapping` argument. The v113 correction gives this exact resource a fixed, safe repair instruction so the model preserves its existing graph and reports a limitation if the event source genuinely requires unsupported secret-backed authentication.

## Current repo state

PR #664 is merged at `ba185334f784022f5b1476cbb07b7214b974da35`. The v112 request is terminally failed and has no artifact or plan. Full sanitized run evidence is in `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md`.

## Research / references used

- Hosted run `e85bc7d6-5b5a-4118-a1c7-a44f40ceda8b`; prompt v110, five attempts, four retries, terminal `NOVA_GENERATION_FAILED`.
- Sanitized validator feedback: `invalid_secret_reference_location`, field `resources[*].arguments`, observed resource `aws_lambda_event_source_mapping`, category `non_lambda_resource`.
- Existing secret-reference compiler contract and event-source binding requirements in `apps/api/src/davdeploy/terraform_generation.py`.

## Work planned for the PR

- Add fixed feedback guidance specific to typed secret references on `aws_lambda_event_source_mapping`.
- Preserve the mapping, function/source bindings, resource IDs, and all required settings; reject copying, moving, fabricating, or substituting secret values.
- Tell Nova to report unsupported secret-backed source-auth requirements instead of weakening them or inventing resources.
- Bump the prompt version to v111 and add an exact resource-specific regression case.

## Acceptance criteria

- The exact observed resource/category pair receives the new fixed guidance.
- Guidance is in the validation allowlist and never includes generated IDs or values.
- Other non-Lambda and Lambda secret-reference locations retain their existing guidance.
- Final PR-head CI passes; validation outcomes and relevant logs are reported in the PR body.
- The protected control-plane release and read-only preflight complete before exactly one hosted request.
- Hosted acceptance reaches an inspectable, costed, policy-checked review-only plan, with no customer decision, approval, workload execution, apply, or destroy.

## Acceptance status

Implementation is complete. Initial CI run `47453766578` found Ruff import ordering in the regression test; that issue is corrected. The final-head CI result and hosted acceptance are tracked in the PR verification report and remain pending.

## Tests / validation performed

- `git diff --check` — passed before the initial commit; passed again after correcting the import order.
- Local test suites — not run for this hosted acceptance goal.
- GitHub CI run `47453766578` — six jobs passed; `python` and `local-e2e` failed on the same Ruff import-order finding. Correction is committed; final-head CI is pending.

## Evidence files produced

- `docs/tickets/ticket665.md`
- `docs/test/test665.md`
- Private sanitized run ledger: `/Users/adewale/Projects/DAVDEPLOY_NOVA_GOAL_STATUS.md`

## Boundaries

This work stops at a valid review-only plan. No customer decision, approval, workload execution, apply, or destroy is authorized by this ticket.

## Follow-up work

After final CI, merge the correction, release through the protected control-plane workflow, repeat read-only preflight, then send one fresh hosted request. Preserve terminal failure evidence without replaying any failed request.
