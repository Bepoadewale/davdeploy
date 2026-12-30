# Cost estimates and AWS charge evidence

DavDeploy keeps a workload estimate separate from charges AWS reports for a deployed project.
Neither the estimate nor AWS Budget notifications stop resources or cap a customer's AWS bill.

## Modeled workload estimates

The initial AWS architecture planner uses the deterministic `aws-v1-fixture-2026-10-minimum-infrastructure`
catalog. Its low/high monthly ranges use a small set of planning bands, not a live AWS Price List
quote. The accompanying assumptions identify the fixture catalog, an `us-east-1`-like list-price
basis and that the result is not actual billing. Component ranges explain the main modeled parts
of the selected architecture.

The exact Terraform-plan pricing path records its own catalog, resource lines, usage assumptions,
pricing context digests and coverage. Approval requires complete pricing evidence under the current
policy. A line item or resource type without a supported price/usage calculation is not treated as
free. The estimate can still omit customer-specific discounts, taxes, data transfer or workload
usage when the declared assumptions do not cover them. Read the plan's listed assumptions and
limitations before approval.

## AWS Budget actuals and forecasts

The project's AWS Budget filters resources by DavDeploy project cost-allocation tag. The spend API
labels its `actual_usd` and `forecast_usd` values as AWS Budgets calculated spend, identifies the
window as `current_month`, and records when DavDeploy retrieved the values. `actual_usd` is the
project's current-month amount AWS has calculated so far; `forecast_usd` is AWS's forecast for that
same budget window. Billing records can arrive late. Missing values mean unavailable, never zero.

This is project-level spend, not an exact ledger for one approved revision: tagged resources from
earlier revisions or deployments can remain in the same project budget. Cost-allocation tags may
also take time to appear in billing. A current-month amount is not directly equivalent to a modeled
full-month range. The UI shows both with their labels and explains this period mismatch.

## What a comparison can prove

A live estimate-to-charge comparison needs the same workload scope, customer account, cost tags and
billing period, plus a retrieval timestamp and the planner's pricing evidence. A current-month
project actual next to a full-month estimate is useful operational context, but it is not a
representative per-revision reconciliation. DavDeploy must not claim a validated estimate accuracy
or a final bill from that display alone.

AWS Budget limits only send email notifications. They do not pause, stop or tear down the project.
See [`spend-limits.md`](spend-limits.md) for the alert behavior and customer-account permissions.
