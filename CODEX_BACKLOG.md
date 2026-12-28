# Backlog

Open work only, as of 28 December 2026. Read this with `CODEX_WEEKLY_GOAL.md` and `CODEX_DAILY_TASK.md`.

- Current state: [implementation status](docs/IMPLEMENTATION_STATUS.md) (dated summaries; check the date against the newest ticket in `docs/tickets/`).
- History: [Nova status snapshot, 2026-11-27](docs/status/nova-status-2026-11-27.md) and [completed backlog items](docs/status/completed-backlog.md).
- Hosted Nova generation success and cost per prompt version: `python3 scripts/nova_run_corpus.py --report` (runs without installing dependencies).
- Working rules for AI and agent work: [AI engineering practices](docs/architecture/ai-engineering-practices.md).
- Customer AWS permissions always change inside the one customer stack ([ADR-016](docs/decisions/ADR-016-single-customer-stack.md)).

Done on 26–28 December 2026, recorded in the implementation status:
- **Deployments:** hosted plan → approve → apply → health → update → teardown for every blueprint, in DavDeploy's account and a second customer account (GPU only in DavDeploy's account), and in `eu-west-1`.
- **Connecting and spend:** one-stack connect and migration to it; spend alerts by AWS Budgets; snapshot keep or discard.
- **Running an app:** app settings and secrets; operations, alarms and rollback.
- **Clients:** the browser, CLI and MCP certified across the lifecycle.
- **Failures and planning:** failed deploys and packaging runs say why; plans offer only what a blueprint builds; the permission check runs as a worker job.

## P1 — Customers running real applications

- [ ] **Deploy on push.** Use a GitHub App push webhook to package the new head, plan it, and either queue it for approval or apply it under an administrator-approved standing policy for metadata-only and image-only changes.
- [ ] **Spend enforcement (phase 2).** As an opt-in, act at the limit: scale services to zero, stop the VM, or tear down, after confirmation.
- [ ] **GPU in a new account.** Make `ACCOUNT_QUOTA` self-serve: link to the Service Quotas request for G/VT on-demand vCPUs, or request it from the customer's stack with their consent, and poll until it is granted.
- [ ] **More regions.** Blueprints deploy to `us-east-1` and `eu-west-1` (`regions.py`). Add another region's facts there and certify each blueprint in it.
- [ ] **User sign-in and a second database.** No blueprint builds user sign-in (a Cognito user pool for the customer's app) or two databases in one service, so the planner refuses such requests. Add them to a blueprint when customers ask.
- [ ] **Fewer IAM calls per permission check.** Batch the simulations that share a context.

## P1 — Clients and evidence

- [ ] Write `docs/test/testN.md` for every live workload run again; PRs #806–#898 have their evidence only in PR verification reports.
- [ ] Adversarial checks (composed goal gate 10): tenant isolation, artifact tampering, revoked or edited roles, duplicate and concurrent applies, worker restart, callback authenticity, redaction.

## P2 — Product depth

- [ ] More blueprints, chosen by customer demand: scheduled jobs, a private API behind a VPC, OpenSearch-backed retrieval for Bedrock applications, multi-service containers.
- [ ] Custom domains for container, VM and EKS services (static sites have them).
- [ ] Customer billing, plans and usage metering; a support workflow.
- [ ] Enterprise identity (OIDC/SAML federation) and organisation lifecycle.
- [ ] GitOps/Argo delivery for the EKS blueprint.
- [ ] Other clouds, only after the provider enablement gate in the [provider model](docs/architecture/provider-model.md#provider-enablement-gate).
