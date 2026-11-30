# ticket594 — Normalize safe Terraform local resource names

PR: #594
Branch: `fix/nova-safe-resource-names-594`

## Problem / goal

The hosted v51 Nova plan-only request failed before Terraform with three
`string_pattern_mismatch` errors at `resources[*].name`. PR #537 already added
the exact local-name pattern and safe examples to the trusted prompt, yet the
same failure recurred after multiple deployed prompt versions. Add a
deterministic normalization for safe case/hyphen spelling of Terraform local
names. Keep the contract strict for sensitive, malformed, or ambiguous names;
never change stable resource IDs or customer requirements.

## Current repo state

- Main and deployed source is PR #593 merge
  `d839738f084b15c67530d378daf6a69d453702f0`. Protected apply `46344343485`
  succeeded; migrations passed, `/healthz` is healthy, and all six Lambda
  packages match the exact merged-SHA artifact.
- Hosted v51 run `59886877-3ae3-430f-a7b5-1dca2af35dbf` failed before
  CodeBuild/Terraform with `proposal_invalid`, prompt v51, two attempts/one
  repair, three `string_pattern_mismatch` issues on `resources[*].name`,
  18,325 input tokens, 3,697 output tokens, 26,683 ms, and unavailable cost.
  It produced no artifact, build, plan, or workload resources.
- Earlier PR #537 already added matching prompt guidance for the same field;
  this hosted failure shows prompt-only instructions did not reliably resolve
  the invalid local names.
- The submitted review is still unapproved. Its architecture omits required
  private storage, relational data, and asynchronous work and uses fixture
  pricing; those remain independent blockers to a valid customer plan.

## Research / references used

- `generated_deployment_contract.py` requires Terraform local labels to match
  `^[a-z][a-z0-9_]{0,62}$`; stable `resource_id` has its own pattern and is the
  identity used by typed references and dependencies.
- `normalize_generated_resource_ids` in `nova_contract_generation.py` provides
  a deterministic, fail-closed precedent for spelling repair and collisions.
- Terraform addresses are generated from resource type and local name;
  resource references remain bound to stable `resource_id` values.

## Work planned for the PR

- Normalize only safe source labels composed of ASCII letters, digits,
  underscore, and hyphen into lowercase underscore-separated local names.
- Preserve already valid names where unique. Resolve collisions among repaired
  names deterministically using a short suffix derived from the stable resource
  ID, within Terraform's 63-character limit.
- Leave malformed types, duplicate/ambiguous IDs, sensitive-like names, and
  values containing account numbers untouched so strict validation rejects
  them. Do not rewrite IDs, references, resource types, or arguments.
- Bump prompt telemetry to v52 and add unit, collision, fail-closed, and
  generation integration tests.
- After merge/deployment, make one fresh unapproved plan-only request and
  record its safe result; do not approve/apply customer resources.

## Acceptance criteria

- [x] Safe case and hyphen variants normalize to deterministic valid names.
- [x] Existing valid unique names, resource IDs, typed references, dependency
  edges, outputs, and arguments remain unchanged.
- [x] Normalized name collisions are unique and deterministic independent of
  resource-list ordering.
- [x] Secret-like, account-number, malformed, or ambiguous inputs remain
  untouched and fail the existing strict contract.
- [x] Provider-schema, policy, approval, and execution checks remain unchanged.
- [x] Prompt version and tests identify v52.
- [x] Focused tests, full `make verify`, documentation conventions, and diff
  checks pass.
- [ ] Final-head CI/review pass; exact merged-SHA protected deployment is
  verified; a fresh unapproved hosted v52 plan-only result is recorded.

## Acceptance status

- [x] Implementation and local validation complete.
- [ ] Final-head CI and review pass.
- [ ] Protected deployment and exact release identity verified.
- [ ] Fresh hosted v52 plan-only result recorded.

## Tests / validation performed

- Focused normalization, generation, run, and review suites:
  `PYTHONPATH=apps/api/src /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python -m pytest tests/test_nova_resource_name_normalization.py tests/test_terraform_generation.py tests/test_nova_plan_runs.py tests/test_customer_plan_review.py -q`
  — 201 passed, one existing Starlette deprecation warning.
- Full verification:
  `GITHUB_PR_NUMBER=594 make verify PYTHON=/Users/adewale/Projects/davdeploy/.venv-pr399/bin/python VENV=/Users/adewale/Projects/davdeploy/.venv-pr399`
  — 2,170 passed; Ruff, Actions configuration, OpenAPI snapshot, and Compose
  configuration passed.
- Documentation conventions:
  `GITHUB_PR_NUMBER=594 /Users/adewale/Projects/davdeploy/.venv-pr399/bin/python scripts/check_doc_conventions.py`
  — passed.
- `git diff --check` — passed.

## Evidence files produced

- `docs/test/test594.md`

## Boundaries

- Do not retry terminal run `59886877-3ae3-430f-a7b5-1dca2af35dbf`.
- Do not approve/apply/destroy a customer workload, enable hosted
  certification, or claim customer deployment/GPU readiness.
- Keep unrelated open draft PR #519 unchanged and preserve protected local
  files and retained worktrees.

## Follow-up work

- Reconcile the fresh v52 plan-only result. A successful artifact must still
  cover private storage, relational write/read, asynchronous processing, live
  regional pricing, ownership, and security policy before customer review.
- Continue the first hosted lifecycle milestone only after those independent
  gaps are resolved and the exact plan is presented for user approval.
