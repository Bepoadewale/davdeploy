# test846 — chore: retain the v19 apply role template key

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `88c57d3056e5f61d39fe52de2edb491737d22770` (merge of `chore/retain-apply-template-v19` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #846's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `scripts/check_doc_conventions.py`: passed.

## Observed result

- The live `NOVA_APPLY_ROLE_TEMPLATE_URL` names key e30465d8….

## Teardown

No teardown recorded in the PR.

## Final boundary

- The template host apply runs after merge.
