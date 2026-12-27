# ticket900: application settings, with secrets kept in the customer's AWS account

PR: #900
Branch: app-settings-secrets

## Problem / goal
Customers could not give their service any configuration. The only secret wired into a workload was the RDS-managed database secret. Customers need environment variables and secrets. Secret values must live in the customer's own AWS account and stay out of Nova prompts, plans, artifacts and Terraform state. The customer should not have to create anything in AWS by hand.

## Current repo state
- No settings model or API.
- The container blueprint injects only the database's managed secret (`master_user_secret`) through ECS `secret`.
- The serverless, VM and Kubernetes blueprints set only DavDeploy's own variables.
- The proposal contract refused any secret-looking field that was not a typed resource reference.

## Research / references used
- The plan-request binding pattern of the static site's custom domain (#851): `_bind_custom_domain`, `bound_custom_domain`, `_bound_custom_domain` in `nova_plan_codebuild.py`.
- The spend alerts session (#896): deploy role, narrow session policy, `davdeploy-<purpose>-*` session names granted by the bootstrap policy.
- AWS: ECS `secrets` with `valueFrom` (resolved by the task execution role at task start); Lambda environment variables (4 KB, visible in configuration, so secrets are read with the SDK); Secrets Manager `CreateSecret` / `PutSecretValue`.

## Work planned for the PR
- `app_settings.py` validates names, values and secret ARNs, and defines the plan binding.
- `app_settings_service.py` holds variables. It writes secrets to Secrets Manager through the deploy role, in a `davdeploy-secrets-*` session limited to `davdeploy-<workload>/app/*`, and stores only the ARN and version. It deletes secrets and binds settings into plan requests.
- Model `ProjectAppSettings` (migration 40). Routes:
  - `GET /api/v1/projects/{id}/app-settings`
  - `PUT .../app-settings/variables`
  - `PUT .../app-settings/secrets/{name}`
  - `DELETE .../app-settings/secrets/{name}`
- Plan request: `app_settings` holds `{variables, secrets: [{name, secret_arn}]}`, bound and checked again by the runner. A teardown never waits on settings.
- Blueprints:
  - **Container service, PostgreSQL and worker:** environment entries, plus ECS secrets by ARN.
  - **Serverless:** variables, plus `NAME_SECRET_ARN` with an exact `GetSecretValue` grant.
  - **VM:** the boot script exports the variables and reads each secret with the instance role.
  - **EKS:** the deploy step copies secrets into the `app-settings` Kubernetes Secret.
- The proposal gets an optional `app_settings`. It is left out of the document when absent, so earlier proposals keep their digests. VM and EKS plans compile from it.
- Plan checks: the container, VM and EKS policies accept exactly the proposal's settings, and only the workload's own secrets.
- Customer stack (profile v35):
  - a new managed policy `davdeployNovaApplySecrets-<connection>`;
  - an `davdeployAppSecretRead` policy on the ECS task execution role and the EC2 instance role;
  - the boundary allows `davdeploy-*/app/*`;
  - the inline ceiling uses `secretsmanager:*` (10,030 of 10,240 bytes).
- The bootstrap broker grant allows `davdeploy-secrets-*` and `davdeploy-ops-*` sessions.
- `docs/architecture/app-settings.md`.

## Acceptance criteria
- A secret value goes only to Secrets Manager in the customer's account. It is never stored, audited, returned, put in a plan request or proposal, or written into a boot script.
- Each blueprint receives the variables, and each secret by reference, as documented.
- A plan for another account, region or environment refuses a secret saved elsewhere.
- Plan checks deny a changed value, a setting the proposal does not have, and a secret the workload does not own.
- A stack before v35 gets the one stack update, as `role_update_required`.
- Proposals without settings are unchanged, byte for byte.

## Acceptance status
Implemented and tested locally. Live certification follows after merge, deploy, template publish and stack update (see Follow-up work).

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3329 passed.
- `make lint`, `make openapi-check`, `scripts/check_doc_conventions.py`: passed.
- `tests/test_app_settings.py` (35 tests): validation, binding, every blueprint, the real container-worker and VM plan fixtures through their plan checks, the Kubernetes step against a fake cluster API, the template, the ceiling, the session policy and the service.

## Evidence files produced
- `tests/test_app_settings.py`
- `docs/architecture/app-settings.md`

## Boundaries
- DavDeploy creates the secret. Referencing a secret the customer already has is not built.
- No rotation, and no build-time settings for static sites.
- The old three-stack connections get the same deploy-role update. Moving them to one stack is a separate change.

## Follow-up work
- Deploy the control plane, apply the bootstrap root (broker session names), publish the templates and update the owner's deploy-role stack.
- Certify live: the container blueprint with a variable and a secret, then the VM and serverless blueprints.
- Frontend settings page.
