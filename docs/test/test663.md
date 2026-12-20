# test663

Date: 2026-12-04
Execution type: Hosted DavDeploy review-only proposal generation; failed before proposal or plan creation. No customer workload execution.
Customer repository: Customer-connected workload repository; private identifier omitted.
Commit: `1430179dfd1a047608b57275b0b8731c379f8043` (control-plane release under test)
AWS account: `654654474502`
AWS region: `us-east-1`

## Resources created

None. The hosted request was rejected during proposal validation before an artifact, Terraform plan, cost estimate, or policy result was created.

## Commands executed

A single authenticated DavDeploy review-only plan request was submitted for revision `04a790d7-5595-42d4-acbf-0a8f25c8e983`, with idempotency key `nova-v110-1430179d-04a790d7-5595-42d4-acbf-0a8f25c8e983`. The terminal request was not replayed.

## Observed result

Run `e705cece-9ad6-46ca-ab64-b75a61414fc9` terminated `FAILED` / `NOVA_GENERATION_FAILED` / `proposal_invalid`, prompt `terraform-nova2-contract-v108`, five attempts and four retries, 73,388 input tokens, 9,194 output tokens, 48,822 ms; estimated cost unavailable. Sanitized validation findings: Lambda secret reference at an unsupported argument location (`lambda_other_argument`) and managed-RDS binding failure (`role_policy_resource_type_mismatch`). No raw model output or customer values are included.

## Teardown

Not applicable; no workload resources or plan were created. No teardown command was run.

## Final boundary

No proposal artifact, Terraform plan, cost/policy result, customer decision, approval, workload apply, or destroy occurred. The first unmet hosted acceptance gate remains one valid, inspectable, costed, policy-checked review-only plan.
