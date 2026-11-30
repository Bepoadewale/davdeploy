# test590 — Nova empty-resource repair guidance

Date: 2026-11-30

Execution type: Local regression coverage for bounded Nova validation feedback;
hosted v49 verification is pending. No customer workload resources were
created.

Repository: `Bepoadewale/davdeploy`

Customer repository: Synthetic Nova validation workspace; source contents were
not retrieved.

Deployed baseline: PR #589 merge
`34f1f69146922017624c802ce439e0c34a9bb9bc`.

Commit: `ae879e1d` — `fix(nova): explain empty resource-list failures`.

AWS account: `654654474502`

AWS region: `us-east-1`

## Resources created

None. The hosted v48 run failed before CodeBuild or Terraform planning.

## Triggering hosted evidence

Fresh revision `88484012-9be4-499b-9360-4531203105a6` was submitted with the
existing fixed digest, decision null, and execution
`UNEXECUTED_APPROVAL_ONLY`. v48 run
`ddeec950-c547-478e-8a37-f3f29104ccc0` failed before CodeBuild/Terraform with
safe feedback `too_short` / `resources` / `resource_count`. It used two
attempts/one repair, 18,197 input tokens and 1,449 output tokens; the API did
not return estimated cost or duration in the bounded detail. No plan artifact,
approval, apply, destroy, or customer resource resulted.

## Observed result

The v48 response did not satisfy the typed proposal contract. The validator
returned the bounded `resources` count-zero diagnostic. This PR improves only
the fixed repair guidance for that diagnostic; it does not claim Nova will
produce a valid plan until the hosted v49 request is observed.

## Work performed

- Added separate fixed guidance for an empty `resources` list. It requires a
  real supported resource that contributes to the requested behavior, while
  prohibiting empty output, placeholders, and dropped hard requirements.
- The repair task repeats this correction only when the sanitized feedback is
  `too_short` at `resources`.
- The exception sanitizer accepts this text only with the matching
  `resources` / `resource_count` context; unrelated fields and error codes
  continue to fail closed.

## Commands executed

- Authenticated read-only CLI check of the workspace administrator, source
  revision state/digest, and generated-plan run history; queued one v48
  plan-only request from a fresh submitted, unapproved revision.
- Read only sanitized run diagnostics; no raw proposal or plan was retrieved.
- Focused generation test and full `make verify`: completed; results recorded
  in `ticket590.md` after final validation.
- Docs conventions and `git diff --check`: pending final evidence update.

## Validation

- `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest tests/test_terraform_generation.py -q`: 103 passed.
- `GITHUB_PR_NUMBER=590 make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399`: 2,147 passed; Ruff, Actions configuration, OpenAPI, and Compose syntax passed.
- `GITHUB_PR_NUMBER=590 /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python scripts/check_doc_conventions.py` and `git diff --check`: passed.
- Current-head GitHub CI and review: pending.
- Protected deployment and one fresh v49 plan-only run: pending.

## Teardown

No teardown is required. The v48 request failed before planning. This test does
not establish a valid costed plan, workload deployment, health, lifecycle,
recovery, destroy, or GPU certification.

## Final boundary

Never include raw proposals, saved plans/state values, credentials, or signed
URLs.
