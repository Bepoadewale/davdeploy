# ticket610 — expose composed requirements to Nova generation

PR: #610
Branch: `fix/nova-tool-output-610`

## Problem / goal

The v64 hosted plan-only run again failed before CodeBuild and Terraform because
Nova returned an empty `resources` list. This is a recurrence of the v48 failure
after prompt-only guidance had temporarily moved the run to later validation
errors. The immutable source architecture plan also selected the serverless API
base profile while retaining required relational-data, file-storage, and job
modules separately. The customer-review document currently omits the selected
module contracts that enumerate their resource and policy requirements. The
generation prompt therefore receives an incomplete composition view and has to
infer the concrete resource graph from prose and module labels.

This PR will make the selected composition contracts available to the generator
and add deterministic regression coverage. It must preserve customer hard
requirements, avoid adding resources or weakening policy in trusted code, and
keep local schema, provider, security, pricing, and execution gates unchanged.

## Current repo state

- Main is `50350791a5ffdfe48c3dd569eeee0adb0b48c09d` (PR #609).
- Hosted run `6802f0ab-6a9a-466c-b66a-718cbc034075` used prompt v64 and failed
  after two Nova calls (one semantic repair), before an artifact, CodeBuild, or
  Terraform plan. Safe feedback was `too_short` for `resources` /
  `resource_count`; no raw model output was retrieved.
- The associated synthetic customer revision remains submitted, undecided, and
  `UNEXECUTED_APPROVAL_ONLY`. It has not been approved or applied.
- Source plan `17caa57d-a5f1-4ab9-9f30-9eb1179789cb` is a previously reviewed
  synthetic plan. Its selected `aws-lambda-api` profile omits required private
  storage, relational data, and asynchronous-work resources from its component
  breakdown; its source estimate uses fixture pricing. Those source-plan and
  pricing limitations remain open even if generation succeeds.
- The PR branch is based on current origin/main. No Terraform mutation or
  customer workload action is active.

## Research / references used

- `service.py:create_customer_plan_review` copies the composition module list
  into immutable review content but does not copy `architecture.module_contracts`
  or their resource/policy declarations.
- `module_contracts.py` defines resource and policy requirements for selected
  modules; these contracts are source evidence and must not be interpreted as
  blanket permission to provision every listed resource.
- `terraform_generation.py` validates Nova output locally. The prompt version
  and bounded repair do not deterministically ensure a complete proposal.
- [Amazon Nova 2 Lite model card](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-nova-2-lite.html)
  lists client-side tool calling as supported and structured outputs as not
  supported. Any tool-call formatting remains untrusted model output and must
  pass current deterministic validators.
- [Amazon Nova 2 prompting guidance](https://docs.aws.amazon.com/nova/latest/nova2-userguide/advanced-prompting-techniques.html)
  recommends tool schemas for complex output formats while noting prompt-based
  schema examples are not deterministic.

## Work planned for the PR

- [x] Preserve selected module contracts and allowlisted workload-spec
      capability requirements in immutable customer-review content.
- [x] Ensure Nova receives the composed requirements explicitly, separated
      from optional architecture suggestions; prompt instructions forbid
      blindly adding every module resource.
- [x] Keep source-revision/context binding intact and avoid embedding secret or
      raw state values in generation context or diagnostics.
- [x] Add focused regressions for contract propagation and preserve the
      existing empty-proposal fail-closed regression before staging.
- [x] No canned resource graph is added, no customer resources are auto-inserted,
      the non-empty proposal contract is not weakened, and supported execution
      is not widened.
- [ ] Do not make another hosted Nova request until this corrective change is
      merged and deployed.
- [ ] Preserve the source plan's fixture-price and architecture omissions as
      unmet evidence; do not treat module labels or plan validity as a costed
      saved-plan result.

## Acceptance criteria

- [x] Customer-review content preserves the selected internal module contracts
      and identifies which requirements came from explicit workload capabilities.
- [x] Generation input distinguishes hard customer requirements from optional
      planner suggestions without deleting or rewriting the source request.
- [ ] Empty or incomplete model proposals still fail closed before artifact
      staging, CodeBuild, or Terraform.
- [ ] Strict schema, provider, ownership, security, cost, approval, and execution
      behavior is not weakened or bypassed.
- [x] Focused tests, `make verify`, documentation conventions, and required
      final-head CI pass.
- [ ] After release, at most one fresh, unapproved hosted plan-only attempt is
      used to evaluate the changed generation contract; any result is reported
      with safe diagnostics and actual pricing evidence.

## Acceptance status

Implementation, focused tests, full verification, documentation checks, and
final-head CI are verified. Automated code review completed with no findings.
Protected release and post-release hosted verification are pending. No valid
saved plan is currently evidenced.

## Tests / validation performed

Focused tests: 2 passed. Full `make verify` passed 2,221 tests, Ruff,
Actions configuration, OpenAPI snapshot, and `docker compose config --quiet`.
The initial full run found one stale task-prefix assertion after composition
context was prepended; the assertion now verifies that the repair rule remains
present, and the complete rerun passed. The pre-existing
`StarletteDeprecationWarning` from `httpx` remains. Documentation conventions
and `git diff --check` pass. PR #610 final-head CI run `46519226462` passed all
seven checks. Automated code review found no issues. No cloud operations ran.

## Evidence files produced

- `docs/test/test610.md`

## Boundaries

- No customer approval, apply, destroy, or resource cleanup is in scope.
- No control-plane or customer AWS resource mutation is part of source
  implementation.
- No model response, repository contents, credentials, saved-plan values, or
  raw state are to be recorded.
- Preserve source plan `17caa57d-a5f1-4ab9-9f30-9eb1179789cb` and its failed
  run as audit evidence.

## Follow-up work

- Review source-plan composition and real regional pricing as distinct gates.
- After merge and protected release, create a fresh review-only revision that
  includes the corrected generation context and run one plan-only attempt.
- If a valid costed plan is produced, stop before the user's customer-plan
  decision gate. Continue the remaining hosted apply, health, recovery, update,
  destroy, and independent absence requirements only after authorization.
