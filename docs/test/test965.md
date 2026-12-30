# PR #965 verification evidence

## Scope

This PR moves the existing customer CloudFormation template-hash check into the read-only hosted environment canary. A mismatch stops the canary before it queries AWS services. It does not execute Terraform or create customer resources.

## Baseline failure

- Hosted environment canary passed at merged `main` commit `af43b21b9827ccededc501781c62c31346398425` in run [52720776261](https://github.com/Bepoadewale/davdeploy/actions/runs/52720776261).
- The following protected plan, run [52721217287](https://github.com/Bepoadewale/davdeploy/actions/runs/52721217287), passed the same-commit canary check and then failed in `Validate required configuration and AWS identity`.
- The failure identified a stale `NOVA_APPLY_ROLE_TEMPLATE_URL`: its content-hash key did not match `infrastructure/cloudformation/customer-nova-apply-role.yaml` at that commit.
- The repository-level `NOVA_APPLY_ROLE_TEMPLATE_URL` variable was corrected to the current checked-in content-hash URL for the next release candidate. Publishing that immutable S3 object remains part of the protected Terraform apply.
- Terraform initialization and planning did not start. No saved plan, apply, migration, or AWS resource mutation was produced.

## Candidate checks

- No local test suite was run, per the active workflow preference.
- The candidate adds `test_hosted_canary_preflights_customer_template_hashes` to `tests/test_terraform_workflows.py`.
- Record the final commit and hosted check result here before merging.

## Limits

The canary checks URL-to-source hash consistency. The protected Terraform plan retains its existing independent check. A passing canary does not prove customer stack role trust, customer workload permission preflight, or workload execution.
