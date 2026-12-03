# ticket644 — document faster hosted acceptance workflow

Branch: `docs/hosted-acceptance-workflow-644`
PR: bootstrap draft

## Problem / goal

Document one repeatable workflow for AI agents, engineers, and developers
working on hosted Nova acceptance: batch related fixes, preflight read-only
provider access, and use one watcher per CI/deployment run while preparing safe
independent work.

## Current repo state

- Backend main is `bdc897b5c8ff401e5cb753bfbd1b41e5ca54c07f` (PR #643).
- Recent hosted retries required several separate PR/release cycles; v93 failed
  before proposal validation because the provider failure category was not
  retained. PR #643 added fixed safe categories.
- The repository has root `AGENTS.md` and a documentation index, but no concise
  shared hosted-acceptance workflow for both agents and human contributors.

## Research / references used

- Owner's requested workflow principles in this session.
- Root `AGENTS.md` PR, validation, CI-watcher, and Terraform-mutation rules.
- `DAVDEPLOY_NOVA_SESSION_PROMPT.md` hosted acceptance and cost boundaries.

## Work planned for the PR

- Add `docs/DEVELOPMENT_WORKFLOW.md` with batching, read-only preflight, watcher,
  and safe parallel preparation steps.
- Link the guidance from root `AGENTS.md` and `docs/README.md`.
- Record the owner's no-local-testing preference for this hosted Nova goal and
  direct agents to required GitHub CI instead.

## Acceptance criteria

- The three owner-requested principles are explicit and actionable. — Pending
- Instructions preserve one hosted request per candidate release, no overlapping
  Terraform mutations, and no direct model probes. — Pending
- The shared document is linked for AI agents and human contributors. — Pending
- Documentation conventions and required GitHub CI pass. — Pending

## Acceptance status

- Pending implementation and CI.

## Tests / validation performed

- Bootstrap commit only. Per the owner's instruction, no local test suite will
  be run; GitHub CI is the validation gate.

## Evidence files produced

- `docs/DEVELOPMENT_WORKFLOW.md` (to be added)

## Boundaries

- Documentation only; no AWS, customer workload, or model invocation.
- Follow the owner instruction not to run local testing for this project.

## Follow-up work

- Use this workflow on subsequent hosted Nova acceptance candidates.
