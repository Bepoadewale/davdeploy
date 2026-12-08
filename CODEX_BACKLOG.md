# Backlog

Open work only. Read this with `CODEX_WEEKLY_GOAL.md` and `CODEX_DAILY_TASK.md`.

- Current Nova status: the newest Nova file in `docs/test/`, the follow-up section of the newest Nova ticket in `docs/tickets/`, and `python3 scripts/nova_run_corpus.py --report` (runs without installing dependencies) for hosted generation success and cost per prompt version.
- `PROJECT_STATUS.md` and `docs/IMPLEMENTATION_STATUS.md` are dated summaries; check their dates against the newest ticket before relying on them.
- History: [Nova status snapshot, 2026-11-27](docs/status/nova-status-2026-11-27.md) and [completed backlog items](docs/status/completed-backlog.md).
- Working rules for AI and agent work: [AI engineering practices](docs/architecture/ai-engineering-practices.md).

## P1 — Customer-cloud execution
- [ ] Complete the first hosted Nova plan. The deployed plan runner, plan review, credential broker, and state API need an authenticated workspace administrator, verified customer connection/role, and durable plan evidence. As of 2026-11-26, the latest DavDeploy TOTP attempt for the selected account was rejected and no authenticated session or hosted plan exists. Continue independent source work; preserve MFA/tenant authorization and do not issue customer execution credentials or enable generic apply before their exact-plan gates pass. PRs #371/#372 add RDS planner metadata access and PR #379 adds bounded VPC/subnet/security-group metadata reads. PRs #437 and #517 provide direct lifecycle evidence for ECS and private Batch shapes, but do not prove Nova dispatch or cross-account trust.
- [ ] Extend the deployed regional pricing evaluator and usage contracts to cover all material supported resources and supporting costs. PRs #407–#416 add bounded evidence for selected families; PR #424 adds source-only pricing for one Aurora PostgreSQL Serverless v2 writer shape and is merged but not deployed. Unsupported or unpriced material resources continue to block approval. PR #318 remains closed and is not used as current pricing evidence.
- [ ] Define and implement tenant-scoped secret references: bind customer-approved secret identifiers to the trusted deployment context, keep secret values out of Nova prompts and Terraform state, scope runtime reads, and cover rotation/revocation. PRs #365/#367 constrain generated literals and a narrow RDS ARN-reference path; PR #374 denies runtime secret-value grants until policy permissions can be bound to a verified typed reference. Runtime reads remain unavailable.
- [ ] Prove worker restart/reconciliation, bounded retries, partial-failure recovery, typed output binding, and reverse graph cleanup in the hosted worker. PR #399 supplies source tests for the fixed apply worker, but no hosted customer build has exercised it.
- [ ] Dispatch compatible approved module graphs through checked-in renderers with typed outputs, dependency ordering and reverse cleanup. CodeBuild remains single-module and fail-closed until this complete path is validated.
- [ ] Certify each hosted renderer and composed workload through the customer execution runner, including health, update/recovery, destroy and independent absence verification.
- [ ] Ingest real App Runner Terraform outputs and AWS resource observations through the product UI/API execution path.
- [ ] Real GitOps/Argo observer and customer-cloud workload agent.
- [ ] Enterprise OIDC/JWKS adapter and organisation lifecycle.
- [ ] Replace the fixture inventory and pricing catalogue with customer-approved AWS discovery and timestamped pricing sources.
- [ ] Replace deterministic Day-2 telemetry and the fixed change endpoint with tenant-authorised telemetry, policy-bounded execution and independently observed customer-cloud changes.
- [ ] Execute an authenticated Terraform plan-only review for the selected App Runner contract after a real operator enables `ALLOW_CLOUD_PLAN=true`. Do not add apply until separately authorised.

## P1 — First cloud pilot prerequisites
- [ ] Configure and test the planned GitHub App desired-state publisher and Argo observer.
- [ ] Configure and test the planned AWS Load Balancer Controller, External Secrets Operator and exact browser redirect/CORS origins.
- [ ] Run an explicitly authorised AWS create → validate → destroy pilot, including the failure, recovery, load and cost-evidence drills.

## P2 — Product depth
- [ ] Live pricing catalogue provider and actual billing evidence.
- [ ] Model release, inference controls and AI telemetry as separately approved slices.
- [ ] Commercial packaging, billing and support workflows after market validation.
