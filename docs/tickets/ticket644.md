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

- [x] Add `docs/DEVELOPMENT_WORKFLOW.md` with batching, read-only preflight,
  watcher, and safe independent preparation steps.
- [x] Link the guidance from root `AGENTS.md` and `docs/README.md`.
- [x] Record the owner's no-local-testing preference for this hosted Nova goal
  and direct agents to required GitHub CI instead.

## Acceptance criteria

- The three owner-requested principles are explicit and actionable. — Met
- Instructions preserve one hosted request per candidate release, no overlapping
  Terraform mutations, and no direct model probes. — Met
- The shared document is linked for AI agents and human contributors. — Met
- Documentation conventions and required GitHub CI pass. — Pending final-head CI

## Acceptance status

- Documentation implementation complete; awaiting final-head GitHub CI.

## Tests / validation performed

- No local test suite run, per the owner's instruction. GitHub CI is the
  validation gate. `git diff --check` passed before commit.

## Evidence files produced

- `docs/DEVELOPMENT_WORKFLOW.md`

## Boundaries

- Documentation only; no AWS, customer workload, or model invocation.
- Follow the owner instruction not to run local testing for this project.

## Follow-up work

- Use this workflow on subsequent hosted Nova acceptance candidates.
