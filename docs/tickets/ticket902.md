# ticket902: render the deploy role template without YAML aliases

PR: #902
Branch: deploy-role-no-yaml-aliases

## Problem / goal
#900 gave the ECS task execution role and the EC2 instance role the same `davdeployAppSecretRead` policy object. PyYAML wrote it once with an anchor (`&id001`) and once as an alias (`*id001`). CloudFormation refused the update of the owner's deploy-role stack: "YAML aliases are not allowed in CloudFormation templates".

## Current repo state
- `scripts/render_customer_nova_apply_role.py` used `yaml.safe_dump`, which writes aliases for repeated objects.
- Template `customer-nova-apply-role-78261745….yaml` is published but unusable. No stack used it; the update was refused and the stack is unchanged.

## Research / references used
- The refused `UpdateStack` in account 654654474502.
- PyYAML `Dumper.ignore_aliases`.

## Work planned for the PR
- Render with a `SafeDumper` that never writes aliases, and re-render the template. Its content is otherwise the same.
- Retain the unusable key, since published keys are append-only.
- Test that no customer template contains an anchor or alias.

## Acceptance criteria
- `aws cloudformation validate-template` accepts the template, and the owner's stack update succeeds.

## Acceptance status
`validate-template` passes. The stack update runs after publishing.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3333 passed. `make lint`: passed.
- `aws cloudformation validate-template`: accepted (`CAPABILITY_NAMED_IAM`).

## Evidence files produced
- `tests/test_app_settings.py::test_customer_templates_have_no_yaml_aliases_which_cloudformation_refuses`

## Boundaries
- No permission changes.

## Follow-up work
- Publish, set `NOVA_APPLY_ROLE_TEMPLATE_URL`, update the owner's stack, deploy, certify (ticket900).
