# ticket960 — Release 7: positioning, trust and customer documentation

PR: #960
Branch: `codex/paid-readiness-release-7`

## Problem / goal

Complete backend Release 7 task BD2 from
[`docs/PAID_CUSTOMER_READINESS.md`](../PAID_CUSTOMER_READINESS.md), coordinated with frontend
tasks F1, F11, F12, FD5–FD8 and FD11–FD13. Explain source handling and build boundaries in plain
language without overstating security controls, privacy guarantees or current availability.

## Current repo state

- The implementation guide describes private GitHub access, short-lived repository tokens,
  immutable commits and supported build inputs.
- The trust overview still says privacy and terms must be configured by a deploying organization,
  which does not explain the hosted product's actual pilot boundary.
- Hosted export/deletion endpoints record requests; they do not prove automatic deletion.

## Research / references used

- [`docs/PAID_CUSTOMER_READINESS.md`](../PAID_CUSTOMER_READINESS.md) — canonical release and task.
- [`docs/architecture/private-repository-builds.md`](../architecture/private-repository-builds.md)
  — implementation details for GitHub source access and builds.
- [`docs/api-and-trust.md`](../api-and-trust.md) — authenticated API and lifecycle boundaries.
- [`docs/customer-aws-connection.md`](../customer-aws-connection.md) — AWS customer role setup.
- [`docs/DEVELOPMENT_WORKFLOW.md`](../DEVELOPMENT_WORKFLOW.md) — PR evidence requirements.

## Work planned for the PR

- Add a customer-readable explanation of repository data, model input, short-lived GitHub access,
  pinned commits, build isolation and AWS approval boundaries.
- Clarify which data is stored by the control plane and that export/deletion requests need an
  auditable operator completion; do not claim an automatic purge.
- Require paid pilot scope, price, privacy handling and applicable terms to be supplied in writing
  before a paid pilot begins.

## Acceptance criteria

| Task | Acceptance criterion                                                                                                       | Status                                            |
| ---- | -------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------- |
| BD2  | Source access, data processing, build limitations and cloud authority are documented from current implementation evidence. | Implemented; hosted documentation checks pending. |

## Acceptance status

The source and build boundary guide and trust overview are updated. Hosted CI passed on run
[52660083521](https://github.com/Bepoadewale/davdeploy/actions/runs/52660083521). The live customer
workload and paid-pilot behavior are outside this documentation task.

## Tests / validation performed

- No local test suite is required for this documentation-only backend change.
- Hosted PR checks must validate references and document conventions.

## Evidence files produced

- [`docs/test/test960.md`](../test/test960.md) records the hosted check result.

## Boundaries

- This PR creates no AWS resources and makes no customer privacy, deletion, compliance or service-level guarantee beyond the cited implementation.
- The paired frontend pages describe pilot scope and do not replace a customer-specific written agreement.

## Follow-up work

- Keep any legal or data-processing terms required for a paid pilot in the written customer agreement; do not infer those terms from these implementation notes.
