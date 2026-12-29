# ticket958: paid-customer readiness release 4 — recovery, monitoring and offboarding

## Goal

Deliver backend Release 4 from `docs/PAID_CUSTOMER_READINESS.md` as one coordinated release. The scope is B8–B12 and BD5, BD6, BD9: recover interrupted work safely, prove control-plane backup restoration, process tenant data lifecycle requests, revoke customer connections, route and correlate actionable incidents, and publish accurate operator/customer procedures.

## Current state

Release 4 is not yet certified. Existing code and operations documentation provide partial foundations; the PR will document which behaviors are implemented and add missing behavior and evidence.

## References

- `docs/PAID_CUSTOMER_READINESS.md` — Release 4 acceptance requirements.
- `docs/OPERATIONS_READINESS.md` — current operator procedures and restore-drill boundary.
- Frontend paired Release 4 PR will cover F10 and F15.

## Planned work

- Audit the existing recovery, lifecycle, offboarding, alarms, and incident paths before changing them.
- Implement missing backend behavior with tenant isolation, idempotency, audit evidence, and explicit state transitions.
- Add a repeatable isolated control-plane restore drill and record measured results only after it is run.
- Update the operations, recovery, data lifecycle, and onboarding/offboarding documentation.
- Pair this PR with frontend Release 4 for teardown survivor and customer lifecycle request/status surfaces.

## Acceptance criteria

- [ ] Interrupted/partial operations can be resumed or safely reported without duplicate execution or false success.
- [ ] A control-plane restore drill has integrity checks and recorded observed recovery time; no customer data or production service is exposed.
- [ ] Tenant export and deletion requests have durable, auditable status and truthful completion semantics.
- [ ] Customer AWS and source-control access revocation is supported and verified independently of metadata disconnection.
- [ ] Actionable alarms include enough redacted correlation data for operators to identify impact and next steps.
- [ ] Customer and operator documentation matches the implemented behavior and limitations.
- [ ] Backend CI, security, PR ticket, and evidence checks pass; hosted evidence is recorded where required.

## Validation

- CI-first per repository owner instruction; do not run local test suites.
- Required GitHub Actions and hosted verification will be linked in `docs/test/test958.md`.

## Boundaries

- This PR does not deploy customer workloads or approve customer plans.
- Do not claim a restore drill or deletion/offboarding completion until observed evidence exists.
- Any temporary recovery target must be isolated, cost-bounded, and cleaned up only under explicit authorization for the exact target.

## Status

- [x] Bootstrap ticket created for draft PR.
- [ ] Implementation and verification in progress.
