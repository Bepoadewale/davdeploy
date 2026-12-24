# ticket757: allow the AWS provider's direct read of the DynamoDB managed key (role profile v6)

PR: https://github.com/Bepoadewale/davdeploy/pull/757
Branch: `fix/apply-ceiling-direct-dynamodb-key-read`

## Problem / goal

In hosted apply run e23c6ec0, DynamoDB's own call to the managed key passed (`kms DescribeKey alias/aws/dynamodb`, invoked by `dynamodb.amazonaws.com`), and the table was created. Then the AWS provider itself called `kms:DescribeKey` on `key/6e276361…` (`alias/aws/dynamodb`) to read the table's encryption settings. CloudTrail: `AccessDenied … because no identity-based policy allows the kms:DescribeKey action`. The ceiling (profile v5) allowed key actions only via DynamoDB.

## Current repo state

- `main` at `c8283cc` (after #756).

## Research / references used

- CloudTrail `DescribeKey` events for the session: one via DynamoDB that was allowed, and one direct call from the Terraform user agent that was denied.
- The IAM simulator with a `ForAnyValue:StringEquals kms:ResourceAliases` condition: `alias/aws/dynamodb` is allowed and `alias/other` is an implicit deny.

## Work planned for the PR

- Role ceiling, **profile v6**: allow `kms:DescribeKey` on `*` only when `kms:ResourceAliases` includes `alias/aws/dynamodb`. This read-only grant covers just the managed key's metadata. The template is re-rendered, and the previous key is retained.
- The session scope is unchanged (v6 already lists `kms:DescribeKey` in its `"*"` statement, and the regional deny confines it).
- Verifier: a separate key probe for the direct read, with a `stringList` alias context and no calling service.

## Acceptance criteria

- [x] Tests pin the alias-bound statement and the two key probes (via DynamoDB, and direct) with their contexts.
- [ ] PR-head CI passes.
- [ ] Template `54118c2e12a05b3442ca84c39575933b1f8da32f7552756016ba2912aa90040c` published, the stack updated, and the live role verified.
- [ ] Hosted apply completes.

## Acceptance status

- Met locally.

## Tests / validation performed

- `pytest -q` (2,647 passed), `make lint`, `pyright` and `terraform-validate.sh`.

## Evidence files produced

- `docs/tickets/ticket757.md`

## Boundaries

- Read-only and limited to one AWS managed key. No other KMS action changes.

## Follow-up work

- The observed-permission contract (preflight PR), so provider-side calls like this one are captured by certification rather than found during a hosted apply.
