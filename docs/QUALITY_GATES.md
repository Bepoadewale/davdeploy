# Engineering quality gates

This repository uses automated checks for rules that CI can verify and short
agent instructions only for context and judgment. This page describes the
current checks and the next gaps; it does not claim that a check exists before
CI runs it.

## Current gates

| Area | Enforced today | Remaining work |
| --- | --- | --- |
| Infrastructure | `terraform fmt`, backend-free init/validate for listed roots, Kubernetes render, OPA tests, and Terraform plan policy tests | Add TFLint and Checkov coverage; run OpenTofu validation in CI |
| Python | Ruff, the full pytest suite, and dependency audit in GitHub Actions | Add an explicit type-checking gate; keep unit and integration outcomes traceable |
| Control-plane state | Existing tests cover immutable generated-plan records, lease recovery, lock claims, and reclaim/acquisition races | Keep these tests grouped and easy to review when state code changes |
| PR evidence | A PR template asks for tests and CI results | Require actual commands, outcomes, log links, and unverified behavior in the PR body |
| Frontend | This repository enforces the separation boundary; the user interface lives in a separate private repository | Frontend PRs should attach browser evidence, screenshots, and accessibility results in that repository |
| Reusable workflows | Make targets and focused scripts cover local demos, Terraform validation, API contracts, and plan workflows | Prefer small reusable scripts/skills when the same procedure is repeated; avoid duplicating gate logic in prose |

## Change verification record

Every PR must state:

- exact validation commands and their outcomes (including required CI checks);
- links to relevant logs or artifacts when a check fails or produces evidence;
- behavior that was not verified and why.

For frontend changes, include the tested browser and route, a screenshot or recording, and the accessibility check result. A skipped or unavailable check must be marked unverified rather than implied to have passed.

## Safe rollout

Add a new automated gate only when it is reproducible on a clean GitHub-hosted runner, has a pinned or controlled tool version, and has a clear owner for failures. Keep infrastructure checks static and backend-free in ordinary PR CI. No quality gate may apply or destroy customer infrastructure. Existing immutability, approval, claim, lease, and transition tests remain part of the Python verification suite.
