# PR #619: Bound Nova-generated Terraform resource names

- Goal: keep a safe, invalid model-generated local resource label from blocking an otherwise valid hosted plan proposal.
- Acceptance: every invalid string label is replaced deterministically using its validated resource ID; graph references remain unchanged; focused and full validation pass; hosted follow-up is recorded without customer approval or execution.
- Status: in progress.
