# ticket1022: cap build spending

PR: #1022
Branch: build-spending-caps

## Problem / goal
One person can open many free trials, and nothing limits how much DavDeploy spends on builds. This PR adds:
- a global daily cap on build minutes;
- an AWS Budgets action that pauses builds automatically;
- a per-workspace limit on concurrent builds;
- at most 2 free trials per GitHub account, as the owner asked.

## Current repo state
- Trials last 14 days per workspace (`WorkspaceSubscription.state == "TRIAL"`), with per-metric usage admissions.
- There is a monthly AWS budget but no action on it.
- Customer container and site builds run in the customer's own account since #1020. DavDeploy's account still runs the plan, apply and Lambda packaging builds: 178 minutes so far today, 102 yesterday.

## Research / references used
- CloudWatch `AWS/CodeBuild Duration`, account-level (no dimensions). Verified live: 178.3 minutes today.
- AWS Budgets actions: `APPLY_IAM_POLICY` with automatic approval at 100% of actual spend.
- Cost Explorer service name `CodeBuild`, verified with `ce get-dimension-values`.

## Work planned for the PR
- `build_capacity.py`:
  - at most 2 queued or running builds (cloud execution, plan or apply) per workspace;
  - at most 2 other free-trial workspaces may use one GitHub account. An account is used when it authorized, or owns, an installation bound to the workspace, or owns a public repository the workspace built from;
  - the daily minute cap (300 by default) and the Budgets pause, both read at most once a minute. A failed read keeps the last known state.
- Teardowns (destroy plans, destroy applies, cleanup) are exempt: they stop spending.
- Customer-account builds count only against the workspace limits.
- GitHub connection: an installation that would be a third trial's is not bound, and the user is told why.
- Terraform:
  - `davdeploy-codebuild-daily`, a daily cost budget on CodeBuild ($5);
  - a budget action that attaches `davdeploy-runtime-codebuild-pause` (deny StartBuild, StartBuildBatch, RetryBuild and RetryBuildBatch) to davdeploy-api, through a Budgets role limited to attaching that one policy;
  - the API may read its own attached policies and CodeBuild metrics;
  - the settings go in the runtime config.
- Bootstrap: the control-plane apply may manage actions on `davdeploy-*` budgets.

## Acceptance criteria
- Unit tests cover each limit, the teardown exemption and the Terraform wiring.
- After release:
  - the budget and its action exist;
  - the API reports the pause when the policy is attached;
  - a third trial workspace cannot connect the same GitHub account.

## Acceptance status
Met. Evidence is in docs/test/test1022.md.

## Tests / validation performed
- tests/test_build_capacity.py and the full suite.
- A local plan: 9 to add, 14 to change, 0 to destroy. It passes the size gate.

## Evidence files produced
- docs/test/test1022.md.

## Boundaries
- The Budgets pause is not reversed automatically. An operator reverses the action in the Budgets console. The daily minute cap clears at 00:00 UTC.

## Follow-up work
- None planned.
