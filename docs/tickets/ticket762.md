# ticket762: allow Lambda's environment-variable encryption with its managed key (scope v7, role profile v7)

PR: https://github.com/Bepoadewale/davdeploy/pull/762
Branch: `fix/apply-lambda-environment-key`

## Problem / goal

Hosted apply run 6dfbcb9a got further than any run before it. Preflight passed, state saved (serial 3, 15 resources), and the DynamoDB key calls succeeded. It then failed at `Lambda CreateFunction 403 AccessDeniedException`. CloudTrail shows `kms Encrypt AccessDenied` (invokedBy `lambda.amazonaws.com`) on `key/d672fed8…` (`alias/aws/lambda`), `with an explicit deny in an identity-based policy`. Lambda encrypts environment variables with its AWS managed key as the caller, and decrypts them on reads. The ceiling's `NotAction` deny blocked both.

Simulation-based preflight could not see this indirect call. The control-plane contract recorded the same Lambda calls (`kms:Encrypt`, `kms:Decrypt` via Lambda) in DavDeploy's own applies.

## Current repo state

- `main` at `2cff716` (after #761).

## Research / references used

- CloudTrail for session `davdeploy-nova-apply-6dfbcb9a…`.
- A temporary probe-role reproduction: v6 creates a function without environment variables; v7 creates one with them and reads them back. The probe function and role were deleted.

## Work planned for the PR

- Role ceiling, **profile v7**: `kms:Encrypt` and `kms:Decrypt` on `*`, only when `kms:ViaService` is like `lambda.*.amazonaws.com` **and** `kms:ResourceAliases` includes `alias/aws/lambda`. The template is re-rendered, and the previous key retained.
- Session scope, **v7**: the `"*"` statement lists `kms:*`, bounded by the ceiling's per-key statements and the session's regional deny. This is 2,014 bytes at most.
- Verifier: a third key probe for Lambda's calls, with both conditions as context.

## Acceptance criteria

- [x] Tests pin the Lambda key statement, the three key probes and their contexts, and the regression contract (now including Lambda's calls).
- [x] Probe-role proof: a function with environment variables and a custom log group is created and read under v7.
- [ ] PR-head CI passes.
- [ ] Template `87da7374ba45440dad7517ebc33885b8397a0b03ea88672f1b984ece65627004` published, the stack updated, and the live role verified.
- [ ] Hosted apply completes.

## Acceptance status

- Met locally and in the probe proof.

## Tests / validation performed

- `pytest -q` (2,676 passed), `make lint`, `pyright` and `terraform-validate.sh`.

## Evidence files produced

- `docs/tickets/ticket762.md`

## Boundaries

- No KMS administration, and no use of any key other than the two AWS managed keys through their own services.

## Follow-up work

- Record the `dynamodb-http-api` contract from the successful run.
