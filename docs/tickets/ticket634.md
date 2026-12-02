# ticket634 — name unconsumed secret-consumer bindings in Nova feedback

Branch: `fix/nova-v88-secret-binding-feedback`
PR: #634 — name unconsumed secret-consumer bindings and accept one-block environments

## Problem / goal

Hosted v87 plan-only run `622d8c40-f053-450f-8c5a-d60145230198` failed after five
attempts with `proposal_invalid`. Its safe feedback reported an unclassified extra
`proposal` field, which pointed the model at the wrong part of the response.

Replaying the recorded v87 outputs through the same normalizers and typed validation
located the real failure:

- The `managed_rds_secret_consumers` binding was never compiled. The normalizer returns
  the response unchanged when any precondition fails, so the root-level binding stayed
  in place.
- The canonicalizer labels any field outside its allowlist as `proposal`, so the
  leftover binding was reported as a wrapper problem.
- Attempt 1 failed because the role policy's `policy` was an authored IAM document
  string. The normalizer correctly refuses to rewrite model-authored policy text.
- Attempt 2 failed because the Lambda `environment` was one object instead of a
  one-item list. It is the same Terraform block.

## Change

- Accept a Lambda `environment` object whose only key is `variables` as one block.
- Report an unconsumed binding as `secret_consumer_binding_not_compiled` with fixed,
  value-free guidance. Guidance names the typed reference or placeholder and forbids
  IAM policy text.
- Keep the policy-text refusal unchanged. No validator is relaxed.
- Prompt identity stays `terraform-nova2-contract-v87`, because the prompt text did not
  change. The hosted run is recorded as the v88 classifier package.

## Evidence before the change

Recorded v87 attempts, replayed through the same chain:

| Attempt | Before | After |
| --- | --- | --- |
| 1 | `proposal_field_extra_unclassified` + missing rationale + invalid Lambda reference | `secret_consumer_binding_not_compiled` + missing rationale + invalid Lambda reference |
| 2 | `proposal_field_extra_unclassified` + three missing rationales | three missing rationales only |

## Out of scope

- Other secret-reference placements in Lambda arguments, and the rationale requirement, are unchanged.
- The admin customer-revision listing 500 (database result over 1 MB) is a separate bug.
- No approval, apply, or customer workload execution is in this change.
