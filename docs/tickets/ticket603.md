# ticket603 — Repair typed security-group outputs for RDS references

PR: #603
Branch: `fix/nova-rds-security-group-reference-feedback-603`

## Problem / goal

Continue the hosted Nova plan-only acceptance path after prompt v59. One fresh
same-digest request failed during proposal validation because Nova connected an
`aws_rds_cluster` to an `aws_security_group` output that the target did not
declare. Give Nova exact provider-backed guidance for this network-to-database
reference pair and preserve fail-closed validation.

## Current repo state

- Backend main and deployed control plane are at PR #602 merge
  `ec13eb78278ff683e11ffa2f2982fd0566905423`; merged-main CI
  `46420092975` passed all seven checks.
- PR #601's v59 prompt is deployed and its exact Lambda package was verified.
- The locked provider is `hashicorp/aws` 5.100.0. A schema extraction from the
  exact provider binary confirms `aws_security_group.id` is a computed string
  and `aws_rds_cluster.vpc_security_group_ids` is a set of strings.
- Fresh revision `38a9e049-cffb-4dba-b669-b4e685d76a53` is `SUBMITTED`,
  has digest `fd5fe3df754750cbb62ab06c4d41c125d0aa3c12bb7304917f5ed3905f272d14`,
  `decision=null`, and is `UNEXECUTED_APPROVAL_ONLY`.
- Hosted plan-only run `10b05dbd-5484-4b15-a6a5-eb01599d581c` failed before
  CodeBuild/Terraform with prompt `terraform-nova2-contract-v59`, two attempts,
  one repair, 19,387 input tokens, 7,203 output tokens, 57,951 ms, and unknown
  cost. Safe feedback is `unknown_reference_output`: target
  `aws_security_group` (network), consumer `aws_rds_cluster` (database),
  reference field category `other`. No artifact, Terraform plan, or workload
  resulted. Preserve the failed run; do not retry it.
- The current hosted workspace identity is an authenticated administrator.
  AWS account `654654474502` is the existing control-plane account. This PR
  must not approve or apply the customer revision.

## Research / references used

- The initialized AWS provider schema shipped with the repository lockfile
  confirmed `aws_security_group.id` and the RDS cluster security-group argument
  shape before adding Nova instructions.
- `apps/api/src/davdeploy/terraform_generation.py` contains the current generic
  and API Gateway-specific unknown-reference feedback. Keep deterministic
  output declaration checks and typed reference checks unchanged.
- Official locked-version references: [security group resource schema](https://registry.terraform.io/providers/hashicorp/aws/5.100.0/docs/resources/security_group)
  and [RDS cluster resource schema](https://registry.terraform.io/providers/hashicorp/aws/5.100.0/docs/resources/rds_cluster).
- `docs/product/NOVA_CAPABILITY_EVIDENCE_MATRIX.md` is the capability coverage
  ledger; this plan-only retry is not hosted workload certification.

## Work planned for the PR

- [x] Confirm provider schema and fixed proposal contract for security-group
      IDs used by an RDS cluster.
- [x] Add bounded, pair-specific initial-prompt and repair guidance that
      declares the provider-confirmed security-group identifier output and
      connects it to the cluster's typed security-group reference.
- [x] Add focused regression tests proving the guidance is emitted only for the
      matching target/consumer/reference categories and does not weaken
      validation or allow guessed outputs.
- [x] Bump the prompt contract version and update the ticket/evidence.
- After merge and exact protected deployment verification, request exactly one
  fresh same-digest, submitted, unapproved plan-only run and record safe
  diagnostics. Preserve customer approval/apply as a separate gate.

## Acceptance criteria

- [x] Provider schema confirms the exact target output and consumer argument.
- [x] Pair-specific guidance is emitted only for the matching typed reference;
      mismatched consumer fields retain generic fail-closed guidance.
- [x] Focused suites (195 tests), full `make verify` (2,206 tests), Ruff,
      Actions configuration, OpenAPI, Compose syntax, docs conventions, and diff
      checks pass. Compose syntax validation did not start containers.
- [x] Required GitHub CI run `46429473451` passes all seven checks and Codex
      review on implementation head `37652cdc` reports no findings.
- [ ] PR merges through GitHub.
- [ ] Exact merged release is protected-plan/apply verified and the deployed
      API package identity matches the merged commit.
- [ ] One fresh same-digest v60 plan-only result is recorded; no customer
      approval or workload apply is inferred.

## Tests / validation performed

Implementation commit `d1ea53f416938b0183b102a7b92c692c10ba0c1e` adds typed
pair feedback and prompt v60. Commands passed:

- `PYTHONPATH=apps/api/src python -m pytest -q tests/test_terraform_generation.py tests/test_nova_plan_runs.py tests/test_customer_plan_review.py` — 195 passed.
- `make verify` — 2,206 passed; Ruff, Actions configuration, OpenAPI, and
  `docker compose config --quiet` passed. No local containers were started.
- `python3 scripts/check_doc_conventions.py` and `git diff --check` passed.
- Exact provider schema extraction from locked `hashicorp/aws` 5.100.0:
  security-group `id` is computed `string`; RDS cluster
  `vpc_security_group_ids` is `set(string)`.

Do not retrieve the Nova proposal, saved-plan bytes, state, or signed artifacts.

## Acceptance status

- [x] Provider-backed reference shape is confirmed and prompt guidance/tests
      are implemented.
- [x] Focused and full local checks pass.
- [x] Required GitHub CI run `46429473451` and review on implementation head
      `37652cdc` pass with no findings.
- [ ] PR merges through GitHub.
- [ ] Exact merged release is deployed and one fresh v60 hosted plan-only
      result is recorded.

## Evidence files produced

- `docs/test/test603.md` records the v59 failure and will record implementation,
  deployment, and the next hosted plan-only result.

## Follow-up work

Continue toward the first valid, inspectable hosted saved plan and then the
complete hosted application lifecycle. GPU support and certification remain
unproven until the shared workflow and GPU-specific lifecycle gates pass.

## Boundaries

- No model approval, customer-plan approval, apply, destroy, or workload cleanup.
- Do not broaden the accepted resource set or execution IAM policy.
- Do not retrieve raw model output, saved-plan/state contents, credentials, or
  signed artifact URLs.
- Keep the full implementation handoff and credential map local-only.
