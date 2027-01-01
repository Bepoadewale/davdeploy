# Terraform operations bootstrap

This root creates only the low-cost prerequisites used by the manually dispatched Terraform plan
and apply workflows:

- encrypted saved-plan and immutable release buckets;
- dedicated KMS keys;
- separate GitHub OIDC roles for planning and applying;
- fixed CodeBuild StartBuild policies for the Nova plan and exact-plan apply
  projects, including explicit override-field denies;
- `davdeploy-api-spend-alerts`, a managed policy the control plane attaches to
  `davdeploy-api`. It allows `sts:AssumeRole` on customers'
  `davdeployNovaApply-*` roles only with the session name `davdeploy-spend-*`.
  It lives here because `davdeploy-api`'s inline policies are at AWS's
  10,240-byte aggregate limit; put new API grants in managed policies here too.
  Its description is immutable in IAM (changing it replaces the policy), so it
  keeps its original wording.
- `davdeploy-terraform-apply-runtime-managed-policies`, attached to the apply role: lets the
  control-plane root create and version its own managed policies named `davdeploy-runtime-*`,
  so new runtime grants no longer need this root. It adds no power the apply role lacked (it can
  already put inline policies on `davdeploy-*` roles).
- `davdeploy-api-packaging-logs`, also attached to `davdeploy-api`: read-only
  `logs:FilterLogEvents` on the three packaging builds' log groups, to explain
  a failed packaging run.

The Nova exact-plan apply policies authorize only the fixed
`davdeploy-nova-saved-plan-apply` project and a server-generated durable run
ID. The apply project is provisioned separately by the control-plane root.
These policies do not grant Terraform or customer-account resource
permissions; the customer's deploy role does, through short-lived sessions.

This root is applied locally from a reviewed saved plan
(`terraform plan -out=…`, then `terraform apply` of that file), not by the
GitHub workflows.

The apply role can create only the AWS service-linked roles required by the managed RDS and
Cognito-email integrations. It cannot create general-purpose IAM roles outside the named
DavDeploy runtime roles.

It adopts the existing davdeploy state bucket, lock table, and GitHub OIDC provider as data
sources. It does not create or apply the serverless control plane.

The OIDC trust uses GitHub's configured immutable subject form with owner and repository IDs. If
the repository is transferred or recreated, update `github_oidc_repository_subject` through a
reviewed PR before running either workflow.

Initialize this root against the existing remote backend:

```bash
terraform init -reconfigure \
  -backend-config="bucket=davdeploy-tfstate-654654474502" \
  -backend-config="key=terraform-operations-bootstrap/terraform.tfstate" \
  -backend-config="region=us-east-1" \
  -backend-config="dynamodb_table=davdeploy-terraform-locks" \
  -backend-config="encrypt=true"
```

Always review a saved plan before applying this bootstrap. Configure GitHub environments only from
the verified Terraform outputs.
