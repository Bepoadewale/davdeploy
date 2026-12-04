# test100: Nova health assertion operation normalization

Date: 2026-12-04
Execution type: Hosted production generation diagnostic; review-only request
Customer workload mutation: None
Implementation: `d2fdfb53`
Regression tests: `549ed17e`

## Finding

Hosted run `03c244dc-cb45-4515-88fc-821789ffa05d` for revision
`73193ab4-e9b0-43ae-9eaf-d2ab965e61a4` failed with `NOVA_GENERATION_FAILED` after five
attempts. Sanitized validation feedback reported two `extra_forbidden` fields at
`health_assertions[*].operation`. The run produced no plan artifact or proposal digest. The
customer revision remains decision-null and `UNEXECUTED_APPROVAL_ONLY`.

## Change

The typed contract allows `operation` only for `database_roundtrip`. Normalize the model response
by dropping that field from other health assertion kinds before strict validation. Keep the
database operation untouched so its allowed value remains validated and invalid values continue to
fail closed. Regression coverage checks mixed assertion kinds, input immutability, the valid
database value, and rejection of an invalid database operation.

## Verification

- No local test suite was run.
- `git diff --check` passed after the implementation and regression tests were added.
- GitHub pull request checks are pending; record their run and results here before merge.
- No new hosted model request has been sent. Send at most one after this fix passes CI, merges,
  deploys through the protected control-plane workflow, and the read-only preflight passes.

## Safety boundary

This failure and candidate fix do not authorize a customer decision, approval, Terraform apply, or
destroy. Stop at a valid, inspectable, policy-checked, costed review-only plan.
