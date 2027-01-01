# Recovering an interrupted apply

An apply build can stop partway: someone stops it, it times out, or its host fails. DavDeploy then records the
apply as `RECONCILIATION_REQUIRED` / `APPLY_BUILD_FAILED` and the customer deploys again. Three things make that
next deploy work.

## The state lock is released

The build holds its project's Terraform lock. The lock is released once CodeBuild reports that the lock's own build and
every apply build of that plan have ended, and no apply is still being dispatched. It doesn't wait for the lock to
expire, and a plan run retried in place doesn't strand it.

## A stopping build saves what it created

CodeBuild reports `STOPPED` at once, while Terraform is still writing the state and releasing its lock. The build's own
credential (the exact build, role and run; unexpired and not revoked) is accepted for state requests while CodeBuild
reports it `STOPPED`. It stays accepted for 5 minutes after the failure is recorded. The lock is not released early inside
that window.

## What was never recorded is adopted

A build ended without a shutdown window can leave resources it created outside the state. The next plan would try to
create them again: S3, DynamoDB, IAM, CloudWatch Logs, Lambda and ECR refuse a second resource with the same name, and
API Gateway makes a duplicate.

So every apply plan looks up each resource it would create, by its exact planned identity, with the customer's read-only
plan session:

| Resource | Looked up by | Imported as |
| --- | --- | --- |
| S3 bucket | bucket name, with the expected owner | bucket name |
| DynamoDB table | table name | table name |
| IAM role | role name | role name |
| CloudWatch log group | log group name | log group name |
| Lambda function | function name | function name |
| SQS queue | queue name, in the account | queue URL |
| HTTP API | API name (exactly one) | API ID |
| ECR repository | repository name, in the account | repository name |

A resource that exists and carries this deployment's `DavDeployProject` tag gets a Terraform `import` block, and the
plan is made again, so it adopts the resource instead of creating it. The plan policy checks every adopted
resource's current tags, as it checks every resource the state already manages. The plan stops if a planned name is
held by a resource without that tag, or if two APIs share the planned name. DavDeploy never adopts what it doesn't own.

Only literal planned names are looked up. A lookup that can't be answered, for example because access is denied, adopts
nothing, and that deploy fails as it would have without this step. Settings resources, such as a bucket's encryption or a
role's inline policy, are written again in place and need no adoption.
