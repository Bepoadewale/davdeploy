# Agent Guide

## Mission

Build and maintain **davdeploy**, the private commercial product. Use plain English first. Explain technical terms when they matter to a customer, operator or reviewer.

## Product rules

- AI proposes; typed validation, policy and approved deterministic systems authorize and execute.
- Start every recommendation with the cheapest, simplest option that meets hard requirements. EKS, GPUs, containers and multi-cloud are never defaults.
- Mark fixture inventory and fixture pricing as simulated. Never call an estimate an AWS bill.
- Never give an LLM, customer browser, developer, or agent unrestricted shell, Terraform, Kubernetes, cloud-admin or secret access.
- Keep customer workloads, cloud accounts and data in the customer cloud where possible.
- Preserve public repositories as technical evidence; do not copy private strategy, pricing, buyer research or proprietary ranking logic into them.
- Never commit secrets, private keys, customer data or long-lived cloud credentials.
- Every privileged change needs an attributable actor, immutable plan hash, policy result and audit event.
- Claims must say whether they are executed locally, simulated, planned or roadmap-only.
- **One customer stack** ([ADR-016](docs/decisions/ADR-016-single-customer-stack.md)). Put every new customer-account permission into the existing connection templates, never a side stack or opt-in role. Bump `NOVA_APPLY_ROLE_PROFILE_VERSION`, and rely on the role-update message that tells customers which stack to update.
- **Deploy role changes:** a new managed policy must grant `iam:GetPolicy` and `iam:GetPolicyVersion` on itself and be listed in the inspection policy. A new service must be in the inline `Deny NotAction` ceiling. Retain every previously published template key in `retained_template_keys`. Test new broker session names cross-account. See [customer AWS connection](docs/architecture/customer-aws-connection.md).
- **Customer notifications that AWS can send, AWS sends.** For example, spend alerts are AWS Budgets emails in the customer's account, not DavDeploy mail.

## Development rules

- Prefer a modular monolith until a real execution need justifies more services.
- Use deterministic fixtures when credentials are unavailable. Label them clearly.
- Keep interfaces provider-neutral, but implement AWS first.
- Use bounded readiness checks, useful failures and project-scoped cleanup.
- Do not push directly to `main`; use a focused branch and reviewable PR.
- **PR-only workflow:** every repository change, including documentation, configuration, tests, and cleanup, must be made on a focused branch and merged through a GitHub pull request. `main` is updated only by merging a reviewed PR after its required checks pass.
- Open a draft PR before substantive implementation whenever GitHub permits it. If GitHub requires an initial commit before it can create the PR, make that smallest possible bootstrap commit, open the draft PR immediately, then add the required PR-numbered ticket before further substantive work.
- Treat a direct commit or push to `main` as a process incident: stop, disclose it in the PR/ticket or appropriate audit record, and do not repeat it. Do not rewrite shared history unless the repository owner explicitly directs it.
- Before merging, confirm the PR has a focused scope, current ticket and evidence, required validation, no unresolved review feedback, and a clean merge state. After merge, delete the branch unless there is a documented operational reason to retain it.

## Customer workload evidence

- Every PR that performs a customer workload test run must have a PR-numbered evidence file under `docs/test/`.
- Use the GitHub PR number as the filename: PR #42 uses `test42.md`, PR #43 uses `test43.md`, and so on.
- If one PR performs multiple customer workload cycles, record all cycles in that one PR-numbered file.
- Do not overwrite, rename, or renumber older test evidence.
- Each file must state whether the run was local, simulated, statically validated, or real AWS execution.
- For real AWS workload runs, record the exact repository, commit, account, region, commands, resources created, observed readiness result, teardown command, absence check, retained resources, and limitations.
- `docs/VALIDATION.md` may summarize multiple runs, but `docs/test/test<PR_NUMBER>.md` is the per-PR customer workload evidence source of truth.
- When the evidence records a hosted Nova generation run, name it as run `<id>` with its full prompt version (`terraform-nova2-contract-vN`), then run `python scripts/nova_run_corpus.py --update` so the replay corpus stays current. CI fails if it is out of date.

## PR tickets

- Every PR must have a PR-numbered ticket file under `docs/tickets/`. The only exception is a Dependabot dependency-update PR, which CI identifies by its `dependabot[bot]` author; it still needs green checks and owner review before merge.
- Use the GitHub PR number as the filename: PR #42 uses `ticket42.md`, PR #43 uses `ticket43.md`, and so on.
- Create the ticket file before implementation work starts whenever the PR number is already known. If the PR does not exist yet, create the branch, open a draft PR early to get the number, then add the matching ticket before substantive implementation.
- Do not overwrite, rename, or renumber older tickets.
- Each ticket must include the PR goal, current repo state relevant to the PR, research/references, work to be done, acceptance criteria, whether each criterion was met, validation performed, evidence files, boundaries, and follow-up work.
- Keep the ticket updated as implementation changes. Before marking the PR review-ready, update the acceptance status truthfully.

## Validation gate

- Run focused local tests for every runnable change and record the exact commands and results.
- **PR verification report:** every pull request must list exact validation commands and outcomes, relevant logs or artifacts, and any unverified behavior. CI checks these fields; see [quality gates](docs/QUALITY_GATES.md).
- **Nova hosted acceptance owner preference:** for the active Nova customer workload goal, do not run local test suites. Use the required GitHub Actions checks and hosted acceptance gates instead, unless the owner changes this instruction. See [development workflow](docs/DEVELOPMENT_WORKFLOW.md).
- Required GitHub CI is the merge gate for every PR and performs the clean integration proof on a
  fresh GitHub-hosted runner. The `local-e2e` job owns its Compose stack and cleanup.
- Do not start a separate local Compose stack or run `make local-proof` to satisfy a PR integration
  gate. Those targets remain optional developer tools for local troubleshooting.
- If a change needs integration coverage beyond the existing `local-e2e` job, add or extend a
  GitHub Actions job on a fresh runner and make its result part of the PR checks. Satisfy reviewer
  requests for additional integration evidence through GitHub Actions or the relevant hosted
  environment, not by starting a clean-room stack on the developer's machine.

## Nova release-candidate workflow

- Batch related Nova changes into one release candidate (RC); do not open a PR for each isolated
  validator failure. Keep one evidence log for the RC and update it with the final CI run and any
  hosted run that becomes possible.
- Draft PRs skip the full CI matrix. Mark a candidate ready only after its implementation is
  complete, then let one CI run validate that candidate.
- Before a protected plan or hosted request, run a read-only environment canary for the required
  AWS services. If a failure occurs without a repository change, record the evidence and stop; do
  not create a code PR for an account or provider failure.
- After three PRs without a hosted request advancing to a new acceptance gate, stop and reassess
  the approach before opening another PR.
- Report the furthest hosted workload gate reached: proposal valid, plan saved, plan approved,
  apply succeeded, health check passed, or lifecycle observed. Never imply a later gate from an
  earlier one.
