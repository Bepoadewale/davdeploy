# test972 — Lambda runtime configuration capacity

Date: 2026-12-30
Execution type: Read-only AWS configuration inspection and protected Terraform plan; no apply. Code validation uses hosted GitHub CI only.
Customer repository: `fitness-backend-hosted-container` (configured customer plan remained unapproved)
Commit: `218e594127eeec45c5df5101e7fd186194f05443` (failed protected plan candidate); repair is in PR #972.
AWS account: `654654474502`
AWS region: `us-east-1`

## Resources created

No customer resources. Protected plan run `52846585908` uploaded immutable control-plane Lambda release packages to the existing versioned S3 release bucket before Terraform planning failed. It did not publish a saved Terraform plan or apply changes.

## Commands executed

- Read-only `aws lambda get-function-configuration` for `davdeploy-api` to measure the environment JSON size and check for the export settings.
- Read-only `aws ssm get-parameter` to measure the existing runtime config JSON size without printing its values.
- Read-only GitHub Actions variable comparison for configuration values used in the runtime environment.
- Protected plan workflow run `52846585908` with successful same-commit canary `52846172880`.

## Observed result

- Current API Lambda environment: 3,944 compact JSON bytes; both customer-export settings were absent.
- Current runtime config: 1,337 bytes.
- Terraform source adds `DAVDEPLOY_CUSTOMER_DATA_EXPORT_BUCKET` and `DAVDEPLOY_CUSTOMER_DATA_EXPORT_BUCKET_OWNER` to API/worker environments. The bucket name is derived from `davdeploy-customer-exports-654654474502-us-east-1` (49 characters); owner is the 12-digit AWS account ID.
- With those two entries, the Terraform-encoded environment is estimated at 4,107 bytes, exceeding the 4,000-byte precondition. Moving them to runtime config is estimated at 1,490 bytes, below the SSM Standard 4,096-byte limit.
- Plan run `52846585908` failed at Terraform planning with the safe summary `terraform_plan_unknown_failure; terraform_resource_types=aws_lambda_function`. It did not save a plan or apply infrastructure.
- The runtime config loader is called by the API and worker entrypoints before application imports. The Terraform configuration now places both export settings in that runtime config; a regression asserts they are absent from the Lambda environment. The first hosted CI run `52849570219` reported 3,698 passed and 1 failed because the test selected both Terraform maps while checking the environment. The test boundary has been corrected; replacement hosted CI `52850735167` passed all jobs on code head `eef0e35d`; final-head CI runs `52851859958` and `52852965374` passed all eight jobs on `2bf1cc21`; latest head `8e6cc73d341ed7ec9966ca1ccf53afd2006799de` passed all eight jobs in run `52854044535`.

## Resolution deployment

PR #972 was included in descendant control-plane commit `a9896d0df0f3ad25a74d6172cb2c18c96480651c`. That exact commit passed protected plan run [52891661191](https://github.com/Bepoadewale/davdeploy/actions/runs/52891661191) with 10 updates, zero additions, and zero destroys; exact saved-plan apply [52892170534](https://github.com/Bepoadewale/davdeploy/actions/runs/52892170534); and post-deploy canary [52894830050](https://github.com/Bepoadewale/davdeploy/actions/runs/52894830050). The runtime configuration change is deployed, so the Lambda environment-cap failure is resolved. A later fresh customer request was blocked before plan generation by the expired workspace trial; see [test977](test977.md).

## Teardown

No customer infrastructure was created or changed. No teardown was required. The two versioned control-plane package objects are retained; no cleanup was authorized.

## Final boundary

No customer plan was approved or applied by this capacity fix. The later protected apply deployed only the reviewed control-plane plan; no customer workload resources were created.
