# Ticket 954 — Coordinate eight paid-customer readiness releases

## Goal

Consolidate the previously identified 58 backend, frontend and documentation tasks into eight coordinated releases, then implement each release as a coherent customer outcome.

## Current repo state

- Backend main at start: a380d0b5. Hosted plan and four newly merged capability live certifications were still recorded as incomplete.
- The hosted-environment canary passed on the prior commit, while the Terraform plan workflow failed because the configured customer-discovery template URL did not serve the current checked-in template.
- Current task register is in docs/PAID_CUSTOMER_READINESS.md and mirrors the frontend register by task ID.

## Research and references

- README.md
- docs/IMPLEMENTATION_STATUS.md
- docs/CUSTOMER_BETA.md
- docs/OPERATIONS_READINESS.md
- .github/workflows/terraform-plan.yml
- https://github.com/Bepoadewale/davdeploy/actions/runs/52374718884

## Planned work

- Map all 58 listed tasks exactly once to eight releases.
- Verify each item against current code and evidence, then update status instead of assuming every prior recommendation remains unbuilt.
- Complete Release 1 hosted release reliability, hosted plan verification, permission readiness, and documentation reconciliation.
- Continue with releases 2–8, coordinating paired frontend work under the same release and task identifiers.

## Acceptance criteria

- [x] Eight releases have customer outcomes, task IDs, owners and exit evidence.
- [x] All 58 task IDs appear once in the register.
- [ ] Release 1 blocker is resolved or recorded with its exact external dependency.
- [ ] Release 1 hosted safety gate and permission handling have verifiable acceptance evidence.
- [ ] Documentation claims match latest released code and hosted evidence.
- [ ] Remaining releases are completed and their task status verified.

## Validation

Documentation mapping is reviewed statically. Runtime verification will be recorded for the executable Release 1 changes. No test evidence file is required for the documentation bootstrap alone.

## Boundaries

This roadmap excludes the four capabilities previously identified as merged and awaiting live certification. They remain governed by existing evidence records. It does not authorize customer AWS mutation or change customer infrastructure.

## Follow-up

Keep this ticket current through the eight release sequence. Close only after all task rows are verified complete.
