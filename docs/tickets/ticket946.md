# ticket946: adversarial checks

PR: #946
Branch: adversarial-checks

## Problem / goal
Attack the control plane in the following ways, in tests and, where safe, live:
- tenant isolation
- plan tampering
- revoked or changed roles
- two deploys at once
- worker restart
- forged callbacks
- secrets in logs

Fix what breaks.

## Current repo state
- Isolation, tampering, lease and state-lock checks existed per module. No test swept every route as another workspace.
- A request the API rejected (422) echoed its input. A secret's value that failed validation came back in the response.
- Nothing in the control plane stopped a second deploy of a project while one was running. Only Terraform's state lock and the saved plan's serial did, inside the runner.

## Research / references used
- FastAPI `RequestValidationError` responses include `input`.
- Existing tests: `test_security_identity.py`, `test_terraform_state.py`, `test_cloud_execution.py`, `test_nova_apply_dispatch.py`, `test_push_deploy.py`.

## Work planned for the PR
- `tests/test_adversarial_api.py`, against the real HTTP app:
  - **Another workspace:** every id-bearing route as another workspace's administrator, with the victim's real ids. Nothing succeeds, no answer contains an id, and the answers match those for random ids.
  - **Approval:** a developer cannot approve. A wrong digest records no approval.
  - **Two deploys at once:** one deploy per project at a time; another project's deploy does not block.
  - **Forged webhook:** a forged signature records nothing, and the webhook secret never reaches a log.
  - **Secrets:** a secret's value reaches no log and no response.
- A global 422 handler returns each error's type, location and message, never its input.
- `create_generated_plan_apply_run` locks the project row and refuses a deploy while another is queued, dispatching or running.
- `docs/security/security-model.md`: the checks, and the tests that cover each attack.

## Acceptance criteria
- The sweep covers at least 75 route-method pairs and finds nothing.
- A rejected request never echoes its input, in tests and live.

## Acceptance status
Met in tests. The live 422 check runs again after this deploys.

## Tests / validation performed
- Full suite and `make lint`.
- Live, against `api.davdeploy.tech`; none of these calls creates or changes anything:
  - no token, and a forged token;
  - unknown project and artifact ids;
  - a forged webhook;
  - two secret bodies the API rejects.

## Evidence files produced
- `tests/test_adversarial_api.py`

## Boundaries
- The live checks use only requests the API refuses.

## Follow-up work
- None.
