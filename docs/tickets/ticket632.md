# ticket632 — repair Nova RDS output and resource-shape feedback

Branch: `fix/nova-v86-output-shape-632`  
PR: #632 — improve Nova RDS secret output and resource completeness feedback

## Problem / goal

Use the safe v85 hosted failure to make one complete repair more actionable when
the proposal has an unsupported RDS secret output, missing resource rationales,
and an extra `proposal` field. Preserve the strict typed schema, full workload
requirements, and plan-only execution boundary. Bump the prompt contract to v86.

## Current repo state

- PR #631 merged as `ed778264c3c43813540cd79f41f9df298ff778d9`; exact control-plane
  release and migrations succeeded, all six Lambda package hashes matched the
  immutable release object, and `/healthz` returned `status=ok`.
- Hosted v85 request `6a2ad7d8-d611-4d06-af41-a86c7d384516` failed terminally
  before artifact creation. It used 5 attempts / 4 retries; estimated cost is
  unavailable. Safe feedback reported `unsupported_secret_output` at
  `resources[*]`, two missing `resources[*].rationale` fields, and
  `extra_forbidden` at `proposal` classified as `proposal_field_extra_unclassified`.
- No artifact, CodeBuild, Terraform plan, price/policy evidence, customer
  approval, apply, or destroy was created. The revision remains submitted,
  decision null, and `UNEXECUTED_APPROVAL_ONLY`.
- The result is recorded in `docs/test/test631.md` by the bootstrap commit.

## Research / references used

- `docs/test/test631.md`: sanitized hosted v85 result.
- `apps/api/src/davdeploy/terraform_generation.py`: prompt contract, fixed
  feedback allowlists, RDS secret-consumer normalizer, and validation feedback.
- `apps/api/src/davdeploy/generated_deployment_contract.py`: strict
  `GeneratedResource`, `GeneratedOutput`, and RDS-managed secret output rules.
- `tests/test_terraform_generation.py`: existing prompt and value-free feedback
  regression coverage.

## Work planned for the PR

- [x] Under the exact typed `managed_rds_secret_consumers` relationship, have
  trusted normalization supply only the canonical RDS-managed secret output
  and enable managed credentials only when the field is absent. Preserve
  explicit false, malformed bindings, ambiguous outputs, and unrelated outputs
  for strict rejection.
- [x] Add precise fixed guidance for the one supported RDS-managed secret
  output, including the exact output name, `secret_reference` value type,
  `sensitive=true`, and `manage_master_user_password=true` requirement.
- [x] Make combined repair guidance cover the exact proposal envelope, the
  canonical RDS output, `managed_rds_secret_consumers`, and complete resource
  objects with concise rationales in one response.
- [x] Keep unsupported secret outputs, arbitrary policy documents, mismatched
  references, and malformed wrappers fail-closed; do not infer or drop
  requirements or resources.
- [x] Bump prompt identity to v86 and add regression coverage for the combined
  feedback and the rejected unsupported shapes.
- [x] Run focused tests, Ruff, documentation conventions, and `git diff --check`.
- [ ] After merge and exact-SHA control-plane deployment, preflight and make at
  most one fresh same-digest plan-only request. Record only safe diagnostics or
  exact artifact metadata.

## Acceptance criteria

- [x] Combined repair feedback gives a schema-compatible canonical RDS secret
  output and asks for every required resource field, including rationale.
- [x] Model output remains subject to the unchanged typed validator and policy.
- [x] Unsupported/mismatched secret links and non-RDS secret outputs remain
  invalid; no broadening, silent deletion, or architecture change is permitted.
- [x] Prompt v86, regression checks, and documentation describe the change.
- [ ] Hosted v86 creates a valid inspectable, costed, policy-checked saved plan,
  or fails before artifact creation with safe traceable evidence and no workload
  execution.

## Acceptance status

Draft PR #632 records the v85 failure and adds v86 prompt guidance, exact-binding
normalization for the canonical RDS output, combined repair feedback, and
fail-closed regression coverage. Local validation is green. Hosted v86 has not
been requested.

## Tests / validation performed

- Bootstrap: documentation convention check and `git diff --check` passed.
- `pytest -q tests/test_terraform_generation.py tests/test_customer_plan_review.py
  tests/test_nova_plan_runs.py` — 234 passed; one existing Starlette/httpx deprecation warning.
- Ruff on the four changed Python files — passed.
- `python3 scripts/check_doc_conventions.py` — passed.
- `git diff --check` — passed.
- Implementation head `6bb64cdde96d7bd683291ccfa627c5211897adcc` passed all
  seven required checks in run `46750505246`. The bootstrap-only run
  `46748314769` failed because the PR-numbered ticket had not yet been added;
  ticket632 was committed before substantive implementation.
- Ticket-only head `72207121e90a8e7df0a338bad793e2a0e0199653` passed all seven
  checks in run `46751468322`; the following evidence commit will have its own
  exact-head CI run.

## Evidence files produced

- `docs/test/test631.md`: sanitized hosted v85 failure.
- `docs/test/test632.md`: reserved for hosted v86 result.

## Boundaries

- Do not access or record raw Nova responses, raw plan bytes, Terraform state,
  customer credentials, or secrets.
- Never replay accepted runs. Never approve, apply, or destroy the synthetic
  customer workload as part of this plan-only gate.
- Keep any control-plane change to the exact reviewed saved plan for the
  deployed merge SHA.

## Follow-up work

- `docs/test/test631.md` records the terminal hosted v85 failure.
- `docs/test/test632.md` is reserved for the single hosted v86 result if a plan-only
  request is made after exact deployment.
- If v86 fails, use its safe evidence to choose one bounded follow-up package;
  do not retry it unless the product explicitly offers and authorizes a bounded
  retry for that terminal run.
