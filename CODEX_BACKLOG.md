# Backlog

Open work only, as of 27 December 2026. Read this with `CODEX_WEEKLY_GOAL.md` and `CODEX_DAILY_TASK.md`.

- Current state: [implementation status](docs/IMPLEMENTATION_STATUS.md) (dated summaries; check the date against the newest ticket in `docs/tickets/`).
- History: [Nova status snapshot, 2026-11-27](docs/status/nova-status-2026-11-27.md) and [completed backlog items](docs/status/completed-backlog.md).
- Hosted Nova generation success and cost per prompt version: `python3 scripts/nova_run_corpus.py --report` (runs without installing dependencies).
- Working rules for AI and agent work: [AI engineering practices](docs/architecture/ai-engineering-practices.md).
- Customer AWS permissions always change inside the one customer stack ([ADR-016](docs/decisions/ADR-016-single-customer-stack.md)).

Done on 26–27 December 2026: hosted plan → approve → apply → health → update → teardown for every blueprint, in DavDeploy's account and a second customer account (GPU only in DavDeploy's account); one-stack connect; spend alerts by AWS Budgets; snapshot keep or discard. See the implementation status.

## P1 — Customers running real applications

- [ ] **Application configuration and secrets.** Let customers supply environment variables and secrets for their service. Store secrets in the customer's own Secrets Manager or SSM, bind them by typed reference, and keep values out of Nova prompts, plans and Terraform state. Today only the database's managed secret is wired in.
- [ ] **Deploy on push.** Use a GitHub App push webhook to package the new head, plan it, and either queue it for approval or apply it under an administrator-approved standing policy for metadata-only and image-only changes.
- [ ] **Operating a live service.** Surface the service's logs, request and error metrics, and health history in the UI. Add CloudWatch alarms to each blueprint that email the same spend-alert recipients. Offer a one-click rollback to the previous healthy revision.
- [ ] **Spend enforcement (phase 2).** As an opt-in, act at the limit: scale services to zero, stop the VM, or tear down, after confirmation.
- [ ] **GPU in a new account.** Make `ACCOUNT_QUOTA` self-serve: link to the Service Quotas request for G/VT on-demand vCPUs, or request it from the customer's stack with their consent, and poll until it is granted.
- [ ] **More regions.** Every blueprint refuses regions other than `us-east-1`. Add regional pricing, image and AMI lookups, and certificate handling (CloudFront needs ACM in `us-east-1`), then certify each blueprint in at least one more region (for example `eu-west-1`).
- [ ] **Connection migration.** Move connections created with three separate stacks (Discovery, Plan, NovaApply) to the one connect stack, without changing the ExternalId.

## P1 — Clients and evidence

- [ ] Certify the browser, CLI and MCP clients across the full lifecycle (composed goal gates 8 and 11). The certification runs used the REST API.
- [ ] Write `docs/test/testN.md` for every live workload run again; PRs #806–#898 have their evidence only in PR verification reports.
- [ ] Adversarial checks (composed goal gate 10): tenant isolation, artifact tampering, revoked or edited roles, duplicate and concurrent applies, worker restart, callback authenticity, redaction.

## P2 — Product depth

- [ ] More blueprints, chosen by customer demand: scheduled jobs, a private API behind a VPC, OpenSearch-backed retrieval for Bedrock applications, multi-service containers.
- [ ] Custom domains for container, VM and EKS services (static sites have them).
- [ ] Customer billing, plans and usage metering; a support workflow.
- [ ] Enterprise identity (OIDC/SAML federation) and organisation lifecycle.
- [ ] GitOps/Argo delivery for the EKS blueprint.
- [ ] Other clouds, only after the provider enablement gate in the [provider model](docs/architecture/provider-model.md#provider-enablement-gate).
