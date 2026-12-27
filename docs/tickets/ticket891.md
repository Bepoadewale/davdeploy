# ticket891: project spend limits, alerted by AWS Budgets

PR: #891
Branch: feat/spend-limits

## Problem / goal
A customer wants to set a monthly spend limit for each project and be told by email as spend reaches 50%, 75% and 90% of it. DavDeploy must not send these emails: AWS sends them, to the addresses the customer gives, from a budget in the customer's own account. This PR is phase one: limits and alerts. Pausing resources at the limit is later work.

## Current repo state
- Every generated resource carries the `DavDeployProject` tag, whose value is `sha256:` plus the project id's SHA-256.
- The customer connect stack installs the discovery, plan and apply roles. The apply role's policy is verified by exact match, so a new permission there would block every existing customer until they update their stack.
- No component created budgets or read spend.

## Research / references used
- AWS Budgets: `CreateBudget` with `NotificationsWithSubscribers`, and EMAIL subscribers (at most 10 per notification). The `TagKeyValue` cost filter takes the form `user:<key>$<value>`.
- The IAM actions `budgets:ModifyBudget` and `budgets:ViewBudget` are scoped to `arn:aws:budgets::<account>:budget/<name>`.
- Cost Explorer `UpdateCostAllocationTagsStatus`: a user tag can be activated only after it appears in billing data, and only from an organization's management account.
- #888: a cross-account role assumption needs the broker's own policy to allow the session name.

## Work planned for the PR
- New role template `customer-spend-role.yaml` (`davdeploySpend-<connection>`). It is trusted by the discovery broker with the connection's ExternalId, may manage only `davdeploy-*` budgets, and may turn on the cost tag.
- `customer-connect.yaml` nests it, so new customers get it from the same single link. Existing connections get a standalone quick-create link (`access_mode: spend-alerts`) that uses their own ExternalId.
- `ProjectSpendLimit` model and migration 39.
- `GET` and `PUT /api/v1/projects/{id}/spend-limit`; only an administrator may PUT.
- One budget per project: monthly, filtered to the project's tag, with alerts at actual 50/75/90/100% and forecast 100%, emailed by AWS to 1 to 10 customer addresses.
- The budget follows the deployment. It is created after the first successful apply, updated when the limit changes, and deleted after a verified teardown. A budget failure is recorded and retried; it never fails an apply.
- The broker policy may assume `davdeploySpend-*` only with the session name `davdeploy-spend-*`.
- Template hosting, the Terraform variable, runtime config, the workflow check and the actions configuration.

## Acceptance criteria
- Setting a limit before any deployment stores it as WAITING_FOR_DEPLOYMENT.
- After an apply, the budget exists with five alerts, each emailing exactly the customer's addresses.
- Changing the limit or the emails updates the same budget and replaces its alerts.
- A verified teardown deletes the budget.
- A missing role shows ROLE_MISSING with a reason, and is retried.
- Only an administrator sets a limit.
- The spend role can do nothing beyond `davdeploy-*` budgets and the cost tag.

## Acceptance status
Met in unit tests. A live check in the owner account follows deployment.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3286 passed, including 16 new test cases in `tests/test_spend_limits.py` and a new connect-link test.
- `make lint`: passed, complexity at the 92 baseline.
- `make openapi-check`: matched.
- `aws cloudformation validate-template` on both templates: valid.

## Evidence files produced
None; the test output is in the PR body.

## Boundaries
- DavDeploy sends no alert email and stores no AWS credentials.
- Spend is read from the budget's `CalculatedSpend`, as AWS reports it, so it can be up to a day old.
- The budget counts only tagged resources, once the tag is active in billing. Untagged charges, such as data transfer billed to the account, are not included.
- Nothing pauses at the limit yet.

## Follow-up work
- Frontend: a limit and an email field when creating a plan, and a spend panel.
- Pause at the limit (budget actions, or a scale-to-zero flow).
- Activating the cost tag in organizations, from the management account.
