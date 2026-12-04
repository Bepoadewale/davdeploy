## What changed

## Evidence

- [ ] Tests/lint pass.
- [ ] Claims are labelled executed, simulated or planned.
- [ ] No secret, customer or private strategy data was added.
- [ ] Focused tests and required GitHub Actions checks, including fresh-runner `local-e2e`, pass.

## Verification report

### Commands and outcomes

<!-- List each validation command and its result. -->

### Relevant logs

<!-- Link CI jobs, logs, or artifacts. Write "None; all checks passed" when there are no failure logs. -->

### Unverified behavior

<!-- List behavior that was not checked and why. Write "None" when all relevant behavior was verified. -->

## Cloud evidence (only if a cloud pilot was authorised)

- [ ] Terraform plan, apply, smoke, security/failure proof, observability, Cost Explorer query, destroy and absence evidence are linked.
- [ ] The AWS account, region, tags and exact Terraform state scope are recorded.
- [ ] This PR does not call planned/static cloud work “executed.”

## Security review

- [ ] No raw LLM output gains execution authority.
- [ ] Tenant, policy, approval and audit effects were considered.
