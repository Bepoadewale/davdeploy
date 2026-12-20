# ticket609 — repair repeated empty Nova resource proposals

PR: #609
Branch: `fix/nova-generation-feedback-609`

## Problem / goal

The v63 hosted Nova plan-only request failed before CodeBuild and Terraform
after two Nova attempts returned an empty `resources` list. The hosted run
already exposes bounded, sanitized validation feedback. The existing prompt
contains a generic rule to rebuild a non-empty graph, but that guidance did not
correct the second proposal. Improve the repair instruction with a concise,
concrete resource-shape example and explicit requirement-preservation checks.

## Current repo state

- Main is `38d7d41abbaa1cdfb924d3a76e91761d36591572` (PR #607).
- v63 hosted run `d1073952-cf33-4a42-a03c-153e179998fb` failed as
  `NOVA_GENERATION_FAILED` before CodeBuild. Safe diagnostics show prompt
  `terraform-nova2-contract-v63`, two attempts/one repair, and final
  `too_short` on `resources` (`resource_count`); estimated call cost is
  unavailable. It consumed 21,337 input and 3,277 output tokens over 15,937 ms.
  No artifact, plan, or customer resources were created.
- The associated review remains `SUBMITTED`, `decision=null`, and
  `UNEXECUTED_APPROVAL_ONLY`. No customer plan was approved or applied.

## Research / references used

- `terraform_generation.py` already provides the fixed empty-resource repair
  guidance and value-free validation metadata.
- `NOVA_TERRAFORM_GENERATION_TASK` already tells Nova to rebuild all required
  resources and not repeat an empty list; the hosted v63 result shows this was
  not enough. Add one compact positive shape example, not another generic
  warning or a larger retry count.
- The [pinned AWS provider 5.100.0 `aws_sqs_queue` documentation](https://registry.terraform.io/providers/hashicorp/aws/5.100.0/docs/resources/sqs_queue.html)
  documents the queue `name` argument used in the conditional example.
- Preserve the validation boundary: no prompt or proposal text, resource values,
  repository content, or plan data may be added to diagnostics.

## Work planned for the PR

- [x] Add a concise positive resource example to the targeted empty-list repair
      guidance without making example resources mandatory.
- [x] Require the repair to preserve the full approved workload graph and every
      hard requirement; do not substitute a placeholder or silently omit an
      unsupported component.
- [x] Add regression coverage for the repair prompt and its value-free,
      bounded feedback.
- [x] Keep the two-attempt limit; do not add automatic model retries.
- [x] Bump the generation prompt version to v64 so the hosted run records the
      exact guidance used.
- [x] Focused regression selection, full `make verify`, docs conventions, and
      diff checks pass.
- [ ] Required GitHub CI and automated review pass.
- [x] Update the v63 test record with the safe outcome; do not retry the failed
      run or approve/apply the customer workload.

## Acceptance criteria

- [x] Empty-resource feedback provides an unambiguous valid shape for the model
      to follow while preserving all required components.
- [x] No example resource is inserted by deterministic code and no hard
      requirement can be weakened to make a proposal pass.
- [x] The existing validation diagnostics remain allowlisted and value-free.
- [x] The failed hosted run remains unmodified; no customer approval or apply
      occurs.

## Acceptance status

- [x] Implementation and regression tests pass locally; full verification
      passes.
- [ ] Required CI passes and automated review has no unresolved findings.
- [ ] PR merges through GitHub.
- [ ] Exact merged release is protected-plan/apply verified.
- [ ] One fresh same-digest hosted v64 plan-only result is recorded; customer
      approval and apply remain separate user decision gates.

## Tests / validation performed

Focused command: `PYTHONPATH=apps/api/src python -m pytest -q
tests/test_terraform_generation.py -k top_level_resources_count_feedback` — 2
passed. Full `make verify`: 2,220 tests passed; Ruff, Actions configuration,
OpenAPI, and Compose syntax passed. One existing Starlette/httpx deprecation
warning remains. Documentation convention and diff checks passed. GitHub CI and
automated review are pending.

## Evidence files produced

- `docs/test/test609.md` will record source, CI, deployment, and v64 plan-only
  evidence without exposing raw proposal or plan data.

## Boundaries

- Do not inspect raw Nova response text, customer repository contents, saved
  plan bytes, Terraform state, credentials, or signed artifact URLs.
- Do not retry v63 run `d1073952-cf33-4a42-a03c-153e179998fb`.
- Do not approve, apply, or destroy the customer workload.
- Preserve existing failed runs, review revisions, protected local files, and
  retained worktrees.

## Follow-up work

After this release, run exactly one new same-digest v64 hosted plan-only
attempt. Use its safe feedback to select the next dependency-ready repair.
Complete the shared hosted apply, health, update, recovery, destroy, and
independent-absence gates before making any customer deployment or GPU-readiness
claim.
