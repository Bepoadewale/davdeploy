# ticket608 — refocus the queued platform engineering goal

PR: #608
Branch: `docs/unified-platform-goal-608`

## Problem / goal

Revise `docs/product/AI_INFRASTRUCTURE_PLATFORM_GOAL.md` in place. The current
queued goal emphasizes AI infrastructure, GPU execution, Kubernetes, and
distributed training more heavily than DavDeploy's unified general-purpose
product requires. Preserve the original cloud platform identity and workload
catalogue while integrating AI platform engineering, governance, FinOps,
release evaluation, developer self-service, observability, and operations into
one composable lifecycle. The revised goal must remain queued behind genuine,
formally documented completion of the existing Nova goal.

## Current repo state

- At PR start, the branch was based on `main` at
  `219bd57e968a7e46019947bc408d62ac801fa55e` (PR #606). This is the dated
  repository snapshot used for the audit, not a claim about the current backend.
- The active Nova handoff is `docs/product/COMPOSED_EXECUTION_GOAL.md`; it is
  authoritative and is not changed by this PR.
- Source and repository evidence include the Nova capability matrix, adapter
  catalogue, execution profiles, planning and policy code, approval contracts,
  model gateway, agent interfaces, and dated execution-readiness records.
  They show useful implemented foundations and narrow validation, while the
  generic hosted customer workload lifecycle remains unproven.
- Open Nova PR #607 and other open PRs are not part of this branch and are not
  modified.

## Research / references used

- Repository source and docs at base commit `219bd57e`: local evidence only;
  readiness records carry their own dates and limits.
- `docs/product/COMPOSED_EXECUTION_GOAL.md`: active-goal dependency and scope.
- `docs/product/NOVA_CAPABILITY_EVIDENCE_MATRIX.md`,
  `docs/product/EXECUTION_READINESS_MATRIX.md`,
  `docs/architecture/adapter-catalogue.md`, and
  `apps/api/src/davdeploy/execution_profiles.py`: capability and maturity
  boundaries.
- `docs/architecture/nova-2-lite.md`, `model_gateway.py`, policy, pricing,
  approval, worker, audit, and REST/CLI/MCP interfaces: reusable foundations.
- No external research or AWS access is required for this documentation-only
  change.

## Work planned for the PR

- [x] Replace the queued goal's title, vision, roadmap, and acceptance criteria
      with the unified cloud platform engineering, governance, and operations
      framing requested by the user.
- [x] Add an evidence-aware current-state baseline without promoting source,
      fixtures, plans, or narrow direct tests into hosted customer capability.
- [x] Define the eight integrated future phases and their acceptance criteria;
      make advanced distributed GPU specialization conditional rather than a
      universal completion gate.
- [x] Preserve existing workload categories, security, authorization,
      financial, lifecycle, evidence, and commercial requirements.
- [x] Preserve Nova as sole active priority and add a transition contract,
      capability ledger, separate L4 project boundary, and learning/reporting
      requirements.
- [x] Validate docs conventions, references, scope, and diff; submit the focused
      PR for required CI and review.

## Acceptance criteria

- [x] Existing file path and inbound references remain valid; requested title
      and exact queued status appear in the document.
- [x] DavDeploy remains one general-purpose composed platform, with AI as a
      native optional workload capability.
- [x] Eight revised phases include specific, evidence-based acceptance criteria.
- [x] Existing architecture/service coverage and useful technical requirements
      remain preserved; advanced distributed GPU requirements are conditional.
- [x] Nova scope, handoff, code, branches, pull requests, workers, and operations
      are untouched by this documentation change.
- [x] Only the queued goal and this PR's documentation ticket change; no
      application, infrastructure, frontend, hosted, or customer resources are
      changed.
- [x] Documentation validation and all seven required GitHub Actions checks
      passed on the original documentation revision. Automated Codex review
      found no issues; no unresolved review feedback is recorded.

## Acceptance status

- [x] Documentation revision and evidence-aware capability audit complete.
- [x] The original documentation revision passed the required GitHub CI; the
      automated review found no issues.
- [x] PR #608 is ready to merge after the current branch checks pass. The
      project owner has directed completion of this PR.

## Tests / validation performed

- GitHub Actions run `46475781020` passed all seven checks on the original
  documentation revision: `docs-conventions`, `python`, `secrets`, `policy`,
  `cloud-contracts`, `supply-chain`, and `local-e2e`.
- After merging current `main` into the PR branch, run `50629925645` passed the
  Python, secrets, policy, cloud-contracts, supply-chain, Terraform security,
  and local end-to-end jobs. Its `docs-conventions` job correctly rejected the
  PR because the description lacked the new verification-report section.
- The PR description now includes the required commands/outcomes, CI log links,
  and unverified-behavior sections. The next PR commit reruns the report check.
- The Codex review comment records no findings for the documentation revision.
- No local test suite, application behavior, Terraform apply, AWS calls, or
  customer workload was run for this docs-only change.

## Evidence files produced

- `docs/product/AI_INFRASTRUCTURE_PLATFORM_GOAL.md` — revised queued future
  goal; no runtime or cloud evidence is produced by this PR.

## Boundaries

- Do not implement any phase of the revised goal.
- Do not modify the active Nova handoff, Nova implementation, active branches or
  PRs, workers, Terraform operations, hosted control plane, customer resources,
  frontend application, or separate L4 project.
- Do not create or alter AWS resources, incur cloud workload costs, or claim any
  customer deployment, GPU capability, or production readiness.
- Keep the revised goal queued until all existing Nova acceptance criteria are
  genuinely met and Nova is formally closed.

## Follow-up work

After Nova is genuinely complete and formally closed, a future session must
re-audit current backend/frontend source, pull requests, deployments, evidence,
resources, costs, permissions, and the standalone L4 project before selecting a
dependency-ready package. No revised-goal implementation starts in this PR.
