# ticket609 — preserve safe Nova validation feedback on bounded failure

PR: #609
Branch: `fix/nova-generation-feedback-609`

## Problem / goal

The v63 hosted Nova plan-only request failed before CodeBuild and Terraform,
but the run detail exposed only a generic summary. The generator had bounded,
sanitized validation feedback for its repair attempts, but discarded that
feedback when all attempts failed. Preserve only the final allowlisted error
codes and canonical field paths so the next repair package can be evidence-led.

## Current repo state

- Main is `38d7d41abbaa1cdfb924d3a76e91761d36591572` (PR #607).
- v63 hosted run `d1073952-cf33-4a42-a03c-153e179998fb` failed as
  `NOVA_GENERATION_FAILED` before CodeBuild; its safe run detail contains no
  actionable validation feedback. No artifact, plan, or customer resources
  were created.
- The associated review remains `SUBMITTED`, `decision=null`, and
  `UNEXECUTED_APPROVAL_ONLY`. No customer plan was approved or applied.

## Research / references used

- `terraform_generation.py` builds bounded feedback from Pydantic schema and
  trusted-context validation. Its failure exception currently carries usage
  and evidence metadata but not the sanitized feedback from the final attempt.
- `service.py` stores a generic public run error summary after that exception.
- The API returns that summary as safe generated-plan run status. The change
  must never include model text, repository content, rejected values, or plan
  data.

## Work planned for the PR

- [ ] Carry only allowlisted validation codes and canonical field paths on
      terminal generation failure.
- [ ] Persist a bounded, deterministic human-readable summary with the failed
      generated-plan run.
- [ ] Add regression coverage proving valid feedback survives and unsafe values
      or paths are never exposed.
- [ ] Run focused and full verification, docs conventions, and required CI.
- [ ] Update the v63 test record with the safe outcome; do not retry the failed
      run or approve/apply the customer workload.

## Acceptance criteria

- [ ] A terminal schema/context validation failure includes only allowlisted
      codes and canonical proposal paths.
- [ ] Provider failures with no validator feedback retain the existing generic
      summary.
- [ ] No raw proposal, model response, customer repository contents, secret,
      plan values, or Terraform state can enter the returned error summary.
- [ ] The failed hosted run remains unmodified; no customer approval or apply
      occurs.

## Acceptance status

- [ ] Implementation and regression tests pass locally.
- [ ] Required CI passes and automated review has no unresolved findings.
- [ ] PR merges through GitHub.
- [ ] Exact merged release is protected-plan/apply verified.
- [ ] One fresh same-digest hosted v64 plan-only result is recorded; customer
      approval and apply remain separate user decision gates.

## Tests / validation performed

Pending implementation.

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

Use the newly visible safe feedback to choose the next dependency-ready Nova
generation repair. Complete the shared hosted apply, health, update, recovery,
destroy, and independent-absence gates before making any customer deployment or
GPU-readiness claim.
