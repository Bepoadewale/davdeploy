# Project spend limits

*Current as of 27 December 2026 (PRs #891–#898, frontend #121–#122).* Executed in the hosted product and verified live in account `654654474502`.

## What the customer gets

A workspace administrator sets a whole-dollar monthly limit and 1 to 10 alert email addresses for a project (`PUT /api/v1/projects/{project_id}/spend-limit`). Anyone with access to the project can read it (`GET`). The new-plan form sets it from the plan's budget, with the signed-in user's email as the default recipient.

**AWS Budgets in the customer's account sends every alert. DavDeploy sends none.** The owner's rule: "davdeploy shouldnt be the one sending the mail".

## The budget

`spend_limits.budget_document` builds one AWS Budget per project:

- name `davdeploy-<project_id>`, `MONTHLY`, `COST`;
- `CostFilters` `TagKeyValue` set to `user:DavDeployProject$sha256:<sha256(project_id)>`, the cost allocation tag that every deployed resource carries;
- notifications at `ACTUAL` 50, 75, 90 and 100 %, and at `FORECASTED` 100 %. All are `GREATER_THAN`, `PERCENTAGE`, with `EMAIL` subscribers.

`sync_budget` changes only what differs, so a repeated sync never re-arms an alert that has already fired. `activate_cost_tag` turns on the cost allocation tag. Its states:

- `WAITING_FOR_FIRST_USE`: until AWS has seen the tag;
- `ACTIVE`;
- `NEEDS_MANAGEMENT_ACCOUNT`: in an AWS Organization member account, where only the management account can activate the tag.

## When it syncs

The budget follows the project's latest finished deployment:

| Deployment | Budget state |
| --- | --- |
| No apply yet | `WAITING_FOR_DEPLOYMENT` (no AWS calls) |
| `APPLIED_HEALTHY` or `APPLIED_UNHEALTHY` | `ACTIVE`: created or updated |
| `DESTROYED_VERIFIED` | `REMOVED`: budget deleted |
| Deploy role stack too old | `ROLE_UPDATE_REQUIRED`, with `role_update` naming the stack and template |
| Any other AWS error | `FAILED`, with `last_error` |

The apply reconcile calls `sync_spend_limit_after_apply(run_id, state)` after it commits. It passes the final state along, because the reconcile writes run state with a bulk `UPDATE` and the session's copy is stale (`expire_on_commit=False`). A failing budget never fails the apply it follows.

Reading a limit re-syncs it when the last sync is at least ten minutes old. That retry is what recovers a `ROLE_UPDATE_REQUIRED` or `FAILED` budget after the customer acts. When the budget is active, the response's `spend` values come from `AWS Budgets calculated spend`; `period` is `current_month`, and `retrieved_at` records when DavDeploy read the budget. AWS billing data can be delayed, so a missing amount is unavailable evidence, not zero. The retrieval timestamp is not a guarantee that AWS's underlying charge data is current.

## Access

DavDeploy assumes the customer's deploy role `davdeployNovaApply-<connection>`:

- with session name `davdeploy-spend-<first 8 characters of the connection ID>`, the connection's ExternalId, and a 900-second duration;
- with a session policy (`spend_session_policy`) that allows only `budgets:ModifyBudget` and `budgets:ViewBudget` on `budget/davdeploy-*`, plus `ce:ListCostAllocationTags` and `ce:UpdateCostAllocationTagsStatus`.

The role's allow is the managed policy `davdeployNovaApplySpend-<connection>` in the same stack. The inline ceiling admits `budgets:*` and `ce:*`; neither service has resource-based policies. On DavDeploy's side, `davdeploy-api-spend-alerts` (bootstrap) allows the assume only with the spend session name.

## Not built

Acting at the limit: pausing or stopping resources, or tearing down. The limit only alerts.
