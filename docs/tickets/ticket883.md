# ticket883: apply diagnostics name the failing Terraform block

PR: #883
Branch: feat/apply-diagnostics-address

## Problem / goal

The first cross-account container apply (account 381491967415) failed after
creating 12 of 13 resources. It left no diagnostics: the build keeps only
`operation error <service>: <operation>, ... api error <code>` lines, and this
failure had none. A local-exec step failure, or a waiter's timeout, gave the
customer nothing to act on.

## Current repo state

#881 shows a failed apply's diagnostics and guidance in the run detail.

## Research / references used

- Apply run bb74cf52: `failure_diagnostics: null`. The teardown plan deleted 12 resources.

## Work planned for the PR

- For an error with no AWS operation, record `Terraform <block address>
  <heading>`. The address comes from the `with <address>,` line, which
  DavDeploy's blueprints generate. The heading is the text before the first
  name, colon or quote, at most eight words.
- The failure-record reader accepts the new line shape, and still rejects free text.

## Acceptance criteria

- A local-exec failure and a waiter timeout are named by block and heading,
  with no tenant names or command output.

## Acceptance status

Met by the new codebuild and failure-record tests.

## Tests / validation performed

- `pytest` (3247 passed) and `make lint`.

## Evidence files produced

None.

## Boundaries

- Command output (`Output: ...`) is never recorded.

## Follow-up work

- Rerun the cross-account container apply to read its cause.
