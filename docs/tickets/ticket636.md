# ticket636 — name unconsumed secret-consumer bindings in Nova feedback

Branch: `fix/nova-v88-secret-binding-feedback`
PR: #636 — replacement for #634 (CI did not start on #634)

## Problem / goal

Hosted v87 plan-only run `622d8c40-f053-450f-8c5a-d60145230198` failed after five attempts with `proposal_invalid`. Its feedback labelled the failure as an unclassified extra `proposal` field, which pointed the model at the wrong part of the response.

## Current repo state

- Backend `main` is at `b0a97e3b617052ceaabf14f0938a4bea7a998aa1` (PR #633 merged, protected control-plane apply verified).
- Replaying the recorded v87 outputs through the same normalizers and typed validation showed the real cause. The typed `managed_rds_secret_consumers` binding was never compiled. The normalizer returns the response unchanged when a precondition fails, and the canonicalizer then labels the leftover root key as `proposal`.
- Attempt 1 failed because the role policy's `policy` was an authored IAM document string, which the normalizer correctly refuses. Attempt 2 failed because the Lambda `environment` was one object instead of a one-item list.

## Research / references used

- Recorded v87 model outputs, replayed locally. Only key names, types and error paths were inspected; raw output was not stored in the repository.
- `apps/api/src/davdeploy/terraform_generation.py`, `_normalize_nova_managed_rds_secret_consumers`, `_canonical_field_path`, `_sanitize_pydantic_feedback`.

## Work planned for the PR

- Accept a Lambda `environment` object whose only key is `variables` as one block.
- Report an unconsumed binding as `secret_consumer_binding_not_compiled` with fixed, value-free guidance.
- Keep refusing model-authored IAM policy text. No validator is relaxed.

## Acceptance criteria

- `tests/test_terraform_generation.py` passes, including two new tests.
- `ruff check` passes on changed Python files.
- Replayed v87 attempt 1 names the binding; attempt 2 shows only missing rationales.

## Acceptance status

- Local tests and lint: met (152 passed; ruff passed).
- Replay: met (see table below).
- Hosted plan-only result: not yet run. Requires merge, protected plan and apply, and one fresh plan-only request.

| Attempt | Before | After |
| --- | --- | --- |
| 1 | `proposal_field_extra_unclassified` + missing rationale + invalid Lambda reference | `secret_consumer_binding_not_compiled` + missing rationale + invalid Lambda reference |
| 2 | `proposal_field_extra_unclassified` + three missing rationales | three missing rationales only |

## Tests / validation performed

- `.venv/bin/python -m pytest -q tests/test_terraform_generation.py`: 152 passed.
- `.venv/bin/python -m ruff check apps/api/src/davdeploy/terraform_generation.py tests/test_terraform_generation.py`: passed.
- `GITHUB_PR_NUMBER=636 python scripts/check_doc_conventions.py`: see the PR's docs-conventions check.

## Evidence files produced

- `docs/test/test636.md`.

## Boundaries

- No approval, apply, or customer workload execution is part of this change.
- The admin customer-revision listing 500 (database result over 1 MB) is a separate bug.
- The protected apply for any merged SHA needs its own approval.

## Follow-up work

- After merge: protected control-plane plan and apply for the merge SHA, verify the Lambdas and `/healthz`, then one fresh plan-only v88 request. Do not retry run `622d8c40`.
- Investigate why CI did not start on PR #634. The replacement PR started CI normally.
