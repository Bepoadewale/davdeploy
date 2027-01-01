# Paid customer readiness

DavDeploy will group paid-customer readiness work into eight coordinated releases across the API and browser repositories. A task appears once below. The paired frontend document uses the same release names and task IDs.

## Releases

## Release 1 — Hosted reliability and release verification

**Backend:** B1, B3, B5, BD1, BD11. **Frontend:** F9.

- B1 — Resolve the hosted release failure and verify a current hosted plan can be created.
- B3 — Add a post-release hosted smoke gate for an authenticated, representative plan request. Keep workload mutation out of this gate.
- B5 — Reduce customer permission retries through complete, plan-scoped permission preflight and clear role-update instructions.
- F9 — Show every plan-scoped permission gap and a safe, accurate repair path before approval.
- BD1 — Maintain this eight-release roadmap with dependencies and evidence.
- BD11 — Reconcile README, beta, implementation-status and readiness claims with current hosted evidence.

**Exit evidence:** current source is released; the hosted smoke reaches its documented safe terminal state; permission failures identify the action and repair; docs match verified behavior.

## Release 2 — Private repositories and compatibility

**Backend:** B2, B7, BD7. **Frontend:** F3, F4, FD3, FD4.

- B2 — Package private repositories using narrowly scoped, short-lived GitHub installation access, pinned to an immutable commit.
- B7 — Check supported repository structure and runtime requirements before paid cloud planning.
- BD7, FD3, FD4 — Explain private repository access, compatibility and supported application boundaries.
- F3, F4 — Let a customer select a private repository and see clear compatibility results and fixes.

**Exit evidence:** hosted build reads only an approved repository and pinned commit; unsupported apps fail before cloud work with a useful reason.

## Release 3 — Customer isolation and abuse prevention

**Backend:** B4, B6, BD3, BD4, BD10. **Frontend:** F14.

- B4 — Extend tenant checks to hosted workspaces, artifact access, builds, logs, secrets and concurrent operations.
- B6 — Enforce organization-scoped limits on expensive operations using shared durable state.
- BD3, BD4, BD10 — Document isolation evidence, customer AWS permissions and rate-limit behavior.
- F14 — Explain usage limits, throttling and safe retry timing.

**Exit evidence:** cross-tenant hosted requests are denied without leaking record existence; one organization cannot consume another's expensive-operation allowance; customer permissions are auditable.

## Release 4 — Recovery, monitoring and offboarding

**Backend:** B8, B9, B10, B11, B12, BD5, BD6, BD9. **Frontend:** F10, F15.

- B8 — Recover safely from interrupted builds and partial cloud changes.
- B9 — Perform an isolated control-plane database restore drill and record measured results.
- B10 — Complete customer data export and deletion processing.
- B11 — Revoke customer cloud and source-control access through a supported offboarding path.
- B12 — Route actionable alarms to an operator and correlate incidents without exposing customer secrets.
- BD5, BD6, BD9 — Document recovery, data lifecycle and customer offboarding.
- F10, F15 — Show verified teardown survivors, retained snapshots, access removal and data-request status.

**Exit evidence:** a restore and interrupted-run recovery are demonstrated; customer-requested deletion/offboarding has an auditable completion record; operators can identify and communicate an incident.

## Release 5 — Onboarding and deployment experience

**Backend:** none. **Frontend:** F2, F5, F7, F8, F17, FD1, FD2, FD9, FD10.

- F2 — Guide a first-time customer through account, repository and AWS setup.
- F5, F7, F8 — Clarify plan approval, progress and failures.
- F17 — Validate core journeys for keyboard access, assistive technology, mobile layouts and supported browsers.
- FD1, FD2, FD9, FD10 — Publish setup, AWS connection, deployment, update and troubleshooting guides.

**Exit evidence:** an unfamiliar developer completes the supported journey, understands every approval, and can recover from common setup and deployment errors.

## Release 6 — Cost visibility and usage management

**Backend:** B13, B15, BD8. **Frontend:** F6, F16.

- B13 — Compare modeled prices with actual AWS charges for representative workloads.
- B15 — Enforce the existing subscription/trial entitlements in operation admission.
- BD8 — Document estimate inputs, uncertainty, exclusions and the boundary between alerts and spend enforcement.
- F6, F16 — Explain price evidence and show actual spending alongside estimates where data is available.

**Exit evidence:** estimates expose coverage and exclusions; actual-vs-estimate comparisons have traceable AWS billing inputs; entitlement limits are enforced by the backend.

## Release 7 — Positioning, trust and customer documentation

**Backend:** BD2. **Frontend:** F1, F11, F12, FD5, FD6, FD7, FD8, FD11, FD12, FD13.

- BD2 — Document repository access, source handling and build boundaries.
- F1 — State the AWS-specific outcome and supported customer clearly.
- F11, F12 — Publish accurate security, trust, pricing and pilot information.
- FD5–FD8, FD11–FD13 — Publish ownership/security, privacy, terms, pricing, disconnect, FAQ and support expectations.

**Exit evidence:** public claims match released behavior; customers can find accurate security, privacy, pricing and support terms before connecting an account.

## Release 8 — Paid pilot operations

**Backend:** B14, B16. **Frontend:** F13, FD14.

- B14 — Measure onboarding, first healthy deployment, repeat use and support load with privacy-conscious events.
- B16 — Attach safe deployment references to support reports.
- F13 — Make contextual support reporting easy.
- FD14 — Publish a real end-to-end deployment walkthrough.

**Exit evidence:** a small paid pilot can be onboarded, supported, measured and closed out using the documented process.

## Task register

| ID | Repository | Release | Task |
|---|---|---:|---|
| B1 | Backend | 1 | Resolve hosted release failure and verify plan creation |
| B2 | Backend | 2 | Private GitHub source packaging |
| B3 | Backend | 1 | Post-release hosted plan smoke gate |
| B4 | Backend | 3 | Hosted tenant-isolation checks |
| B5 | Backend | 1 | Complete permission preflight and role repair path |
| B6 | Backend | 3 | Organization-level limits for expensive operations |
| B7 | Backend | 2 | Repository compatibility check before planning |
| B8 | Backend | 4 | Interrupted and partial deployment recovery |
| B9 | Backend | 4 | Control-plane database restore drill |
| B10 | Backend | 4 | Customer data export and deletion processing |
| B11 | Backend | 4 | Customer offboarding and access revocation |
| B12 | Backend | 4 | Actionable alarms and incident correlation |
| B13 | Backend | 6 | Estimated vs actual AWS cost comparison |
| B14 | Backend | 8 | Customer onboarding and deployment measurements |
| B15 | Backend | 6 | Subscription and trial entitlement enforcement |
| B16 | Backend | 8 | Safe deployment references in support workflow |
| BD1 | Backend docs | 1 | Maintain coordinated readiness roadmap |
| BD2 | Backend docs | 7 | Document source access and build isolation |
| BD3 | Backend docs | 3 | Document tenant-isolation evidence |
| BD4 | Backend docs | 3 | Document AWS permissions and updates |
| BD5 | Backend docs | 4 | Recovery and incident procedures |
| BD6 | Backend docs | 4 | Data retention, export and deletion |
| BD7 | Backend docs | 2 | Supported application requirements |
| BD8 | Backend docs | 6 | Cost estimate scope and limits |
| BD9 | Backend docs | 4 | Customer onboarding/offboarding procedure |
| BD10 | Backend docs | 3 | Rate limits and abuse prevention |
| BD11 | Backend docs | 1 | Reconcile product and readiness docs |
| F1 | Frontend | 7 | AWS-specific landing page positioning |
| F2 | Frontend | 5 | Guided first-time onboarding |
| F3 | Frontend | 2 | Private repository selection and deployment |
| F4 | Frontend | 2 | Pre-plan compatibility results |
| F5 | Frontend | 5 | Clear infrastructure plan and approval |
| F6 | Frontend | 6 | Cost evidence and assumptions display |
| F7 | Frontend | 5 | Deployment progress and next steps |
| F8 | Frontend | 5 | Actionable failure and recovery messages |
| F9 | Frontend | 1 | Plan-scoped permission failure and repair guidance |
| F10 | Frontend | 4 | Teardown survivor and retained-resource reporting |
| F11 | Frontend | 7 | Security and trust pages |
| F12 | Frontend | 7 | Pricing and pilot signup |
| F13 | Frontend | 8 | Contextual support submission |
| F14 | Frontend | 3 | Usage limits and retry guidance |
| F15 | Frontend | 4 | Cancellation, export and deletion requests |
| F16 | Frontend | 6 | Estimated vs actual AWS spending |
| F17 | Frontend | 5 | Mobile, accessibility and browser checks |
| FD1 | Frontend docs | 5 | Getting started |
| FD2 | Frontend docs | 5 | AWS account connection |
| FD3 | Frontend docs | 2 | Private GitHub connection |
| FD4 | Frontend docs | 2 | Supported apps and requirements |
| FD5 | Frontend docs | 7 | Security and ownership |
| FD6 | Frontend docs | 7 | Privacy policy |
| FD7 | Frontend docs | 7 | Terms of service |
| FD8 | Frontend docs | 7 | Pricing and AWS billing |
| FD9 | Frontend docs | 5 | Deploy, update and rollback |
| FD10 | Frontend docs | 5 | Troubleshooting |
| FD11 | Frontend docs | 7 | Teardown and disconnect |
| FD12 | Frontend docs | 7 | FAQ |
| FD13 | Frontend docs | 7 | Support contact and expectations |
| FD14 | Frontend docs | 8 | Real deployment walkthrough |

## Coordination rules

- Treat a release as one customer outcome. Batch backend, frontend, tests and documentation under that release before calling it done.
- Keep code changes in focused repository PRs, with the same release and task IDs in both PR descriptions.
- Mark tasks complete only with current code, hosted evidence or published customer documentation as appropriate.
- Use the canonical PR ticket and evidence requirements in each repository's AGENTS.md.
- The four capabilities already awaiting live certification remain tracked by their existing evidence records and are excluded from these 58 tasks.

## Current hosted gate snapshot — 2027-01-01

This supersedes the 2026-12-31 snapshots below. Evidence: [test1004](test/test1004.md) and [test993](test/test993.md).

- **Release 1 — accepted.** #994–#1003 each passed the protected canary, plan and exact apply.
- **Release 2 — accepted.**
  - The full pinned fitness-backend composition deployed healthy in us-east-1 and was destroyed: PostgreSQL, Valkey, sign-in, private S3 uploads, an SQS worker and Polly, 43 resources.
  - Its estimate ($55.00–$343.21 a month) exceeds a $250 budget, which DavDeploy refuses.
- **Release 3 — accepted** (test993).
- **Release 4 — accepted.**
  - B8: a graceful stop recovers (test993). Tagged resources left outside the state by an abrupt stop are adopted by a fresh plan, then deployed and torn down with no manual cleanup.
  - B10, B11 and B12 as in test993.
- **Release 5 — open.** Needs an unfamiliar first-time user.
- **Release 6 — accepted for one workload.** The container service's alarms are now in the estimate (#997).
- **Release 7:** the full fitness-backend workload, container custom domains and recovery from resources outside the state may now be claimed. Polly usage is in estimates (#1006), and teardown removes or reports resources its state never recorded (#1007). Do not claim Prometheus metrics: monitoring is CloudWatch.
- **Release 8 — open.** Needs a paying pilot customer.

## Earlier hosted gate snapshot — 2026-12-31 (evening)

This superseded the morning snapshot below. Evidence: [test993](test/test993.md).

- **Entitlement:** with the owner's approval, the owner workspace's subscription is ACTIVE (`pilot-operator`). This unblocked hosted planning.
- **Release 1 — accepted.**
  - Fresh hosted plans were created, priced, permission-checked, applied and destroyed in eu-west-1.
  - Every deploy of #984–#992 passed the protected canary, plan and exact apply.
- **Release 2 — partly accepted.**
  - A fitness-backend fixture with PostgreSQL and DynamoDB deployed healthy and was destroyed.
  - The full pinned composition (sign-in, PostgreSQL, Valkey, S3, SQS worker) is refused at plan generation by 12 policy checks. It is **not** certified.
- **Release 3 — accepted.**
  - Isolation: 92 ID routes and 22 list routes, 0 cross-tenant differences.
  - Shared limits: 15 admitted and 5 refused with 429 at the workspace limit; the other workspace was unaffected.
- **Release 4 — B10, B11 and B12 accepted; B8 open.**
  - B10 export and deletion. B11 revocation: the stack and role are removed, and since #985 the ExternalId too. B12: 4 real alarms delivered, plus request-ID correlation.
  - B8: interruption is detected and reported correctly. #989–#992 fixed the stranded lock and the refused final state write. A build ended without a shutdown window still leaves resources outside the state, which a person must delete before recovery succeeds.
- **Release 5 — open.** Needs an unfamiliar first-time user.
- **Release 6 — accepted for one workload.**
  - A container service's billed usage matched its estimate line by line for two days.
  - vCPU was 2.4% high, fixed in #988. About $0.30 a month of alarms is unestimated.
- **Release 7:** claims are limited to the results above. Do not claim the full fitness-backend workload, recovery from every interruption, or container custom domains.
- **Release 8 — open.** Needs a paying pilot customer.

## Earlier hosted gate snapshot — 2026-12-31 (morning)

- The coordinated implementation/documentation PRs for Releases 1–8 are merged
  across the API and frontend repositories. This means the planned code and
  customer-facing documentation have shipped; it does **not** mean the eight
  customer acceptance gates are complete. The release-specific evidence below
  distinguishes merged implementation from live certification.
- Release 1 diagnostics are merged in #976. Main CI, the protected Terraform
  apply, and the post-deploy read-only canary passed.
- The Lambda environment capacity issue found after #971 was fixed by #972 and
  deployed in descendant commit `a9896d0d`; its protected plan, exact apply, and
  post-deploy canary all passed. A new customer request remains blocked by the
  separate expired-trial entitlement described below.
- The first fresh post-deploy customer smoke was blocked before plan generation
  by `subscription_entitlement_denied` for `plans_created`. Read-only billing
  status shows the owner workspace trial ended on 2026-11-15. Release 1 remains
  unaccepted until an active entitlement permits one fresh review-only request.
- A read-only hosted environment canary passed on main in run
  [52920701453](https://github.com/Bepoadewale/davdeploy/actions/runs/52920701453).
  A fresh read-only billing query still reports the beta trial as expired; no
  customer planning request was retried.
- No customer plan artifact, CodeBuild build, approval, apply, or customer AWS
  resource was created by that smoke attempt.
- Release 2 implementation is merged in backend #956 and #968 and frontend
  #137. #980 adds Polly text-to-speech to the verified ECS capability, and
  #982 fixes its full-suite intent regression. The
  earlier full-composition request was rejected before #980; no fresh hosted
  request has established that the pinned fitness-backend revision now plans
  and builds successfully. Do not claim the full workload is certified.
- Release 3 implementation is merged in backend #957 and frontend #144. The
  hosted cross-tenant isolation and shared organization-limit evidence remains
  outstanding.
- Release 4 implementation is merged in backend #958 and frontend #139. B8
  interrupted-run recovery, B10 export/deletion, B11 offboarding procedures,
  and B12 incident correlation have code or documented procedures, but their
  live customer/operator demonstrations remain open. B9's isolated
  control-plane Aurora restore passed integrity
  verification. The observed restore and verification time was 1,409 seconds,
  and the selected recovery point lagged the request by 193 seconds. The exact
  tagged restore cluster and instance were cleaned up after the owner authorized
  cleanup; independent AWS checks found no cluster, instance, snapshots,
  automated backups or tagged restore-drill secret. See [test983](test/test983.md).
  No customer export/deletion, access revocation or incident-routing drill has
  been run.
- Release 5 frontend implementation and browser/accessibility checks passed in
  #140. A first-time user has not yet completed a live supported deployment
  journey.
- Release 6 implementation is merged in backend #959 and frontend #141. B15
  entitlement admission correctly blocked the expired trial. Actual-versus-
  estimated cost evidence from a representative live workload remains open.
- Release 7 documentation and positioning are merged in backend #960 and
  frontend #142. Continue to keep public claims within the verified support
  boundary above.
- Release 8 support workflow and pilot documentation are merged in backend
  #961 and frontend #143. No paid customer pilot, measured customer onboarding,
  or real end-to-end walkthrough has occurred.
- The owner workspace's expired trial and the absence of a participating
  customer prevent the remaining customer-facing hosted gates. Do not retry
  plan generation until entitlement is active; do not present code/CI evidence
  as a customer deployment.

See [test977](test/test977.md) for the hosted entitlement denial,
[test978](test/test978.md) for measured restore evidence, and
[test981](test/test981.md) for the cross-release status reconciliation, and
[test983](test/test983.md) for restore-target cleanup and the current canary.
