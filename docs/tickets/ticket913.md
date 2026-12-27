# ticket913: alarm a live service's errors and health to the spend-alert recipients

PR: #913
Branch: operations-alarms

## Problem / goal
A customer learns that the service is failing only when they look. The goal is to email them from their own AWS account when it fails, as AWS Budgets does for spend.

## Current repo state
- #911 reads logs and metrics. Profile v36 already allows the alarm and topic actions on DavDeploy's names.

## Research / references used
- CloudWatch `PutMetricAlarm` on `AWS/ApplicationELB` `HTTPCode_Target_5XX_Count` and `HealthyHostCount`, and on `AWS/Lambda` `Errors`. SNS email subscriptions, which need the recipient's confirmation.

## Work planned for the PR
- `operations.sync_alarms` / `remove_alarms` / `read_alarms`: per-project alarms and one alert topic, named `davdeploy-ops-<hash>`.
- They sync after each finished deploy and on each spend-limit save. A teardown removes them.
- An alarm session policy scoped to `alarm:davdeploy-ops-*` and `sns:…:davdeploy-ops-*` in the deployment's region.
- The operations view lists the alarms and their recipients.

## Acceptance criteria
- A healthy container gets error and health alarms, and a function gets an errors alarm. Each emails the spend recipients through SNS.
- Removed recipients are unsubscribed. A teardown deletes the alarms and the topic.
- A failed sync never fails the apply.

## Acceptance status
Met in unit tests. Live verification after the v36 stack update.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3379 passed.
- `make lint`, `make openapi-check`: passed.

## Evidence files produced
- `tests/test_operations.py` (7 new tests)
- `docs/architecture/operations.md` (Alarms)

## Boundaries
- Virtual machines, Kubernetes and static sites get no alarms yet.

## Follow-up work
- One-click rollback. Alarm states in the web panel.
