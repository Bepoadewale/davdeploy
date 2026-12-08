# Engineering quality gates

This repository uses automated checks for rules that CI can verify and short
agent instructions only for context and judgment. This page describes the
current checks and the next gaps; it does not claim that a check exists before
CI runs it.

## Current gates

| Area | Enforced today | Remaining work |
| --- | --- | --- |
| Infrastructure | `terraform fmt`, backend-free Terraform and OpenTofu init/validate for listed roots, recursive TFLint with pinned Terraform rules, selected high-risk Checkov checks on deployable Terraform roots, Kubernetes render, OPA tests, and Terraform plan policy tests | Full-default Checkov produced 225 findings in 865 passing checks on CI run `47321758465`; it flags a broad operations policy (`CKV_AWS_111`/`CKV_AWS_356`) plus cost/resilience choices. The full scan stays out of the merge gate until those policy findings are reviewed; the current gate uses an explicit positive set of public-access and IAM exposure checks. |
| Python | Ruff, a complexity ratchet (`scripts/check_complexity.py`, run by `make lint`), the full pytest suite, dependency audit, and Pyright basic-mode check in GitHub Actions for the lifecycle transition core, runner credential contracts and routes, blog service and audit helper (`pyrightconfig.json`) | Expand Pyright coverage to the backend in manageable slices; full unit and fresh-runner integration suites already run in CI. The ratchet fails a new function over McCabe complexity 15, or any growth in the 86 baselined functions above it; lower those first where code is already being changed, then run `--update` |
| Control-plane state | Existing tests cover immutable generated-plan records, lease recovery, lock claims, and reclaim/acquisition races | Keep these tests grouped and easy to review when state code changes |
| PR evidence | A PR template and pull-request CI check require commands/outcomes, relevant logs, and unverified behavior | Keep the report accurate as checks finish; CI rejects missing sections, placeholders, and a commandless report |
| Frontend | This repository enforces the separation boundary; the user interface lives in a separate private repository | Frontend PRs should attach browser evidence, screenshots, and accessibility results in that repository |
| Reusable workflows | Make targets and focused scripts cover local demos, Terraform validation, API contracts, plan workflows, and PR report validation | Add scripts/skills when they replace a repeated manual procedure; keep the automated script authoritative |

## Change verification record

Every PR must state:

- exact validation commands and their outcomes (including required CI checks);
- links to relevant logs or artifacts when a check fails or produces evidence;
- behavior that was not verified and why.

For frontend changes, include the tested browser and route, a screenshot or recording, and the accessibility check result. A skipped or unavailable check must be marked unverified rather than implied to have passed.

Infrastructure CI uses pinned OpenTofu, TFLint, and Checkov versions and performs
static checks only. TFLint disables only `terraform_required_version` and
`terraform_required_providers` because those are owned by root modules and are
intentionally inherited by reusable child modules. It scans
`infrastructure/terraform`, excluding documentation fixtures by scope. Checkov
skips `infrastructure/terraform/module-validation`, which contains test
fixtures rather than deployable roots; its positive rule set checks S3 public
ACL/read/write access, S3 encryption/versioning, open SSH/RDP, and high-risk IAM
policy exposure. Checkov's default scan is not treated as clean: run
`47321758465` reported a broad operations policy at
`terraform-operations-bootstrap/main.tf:563-835` as `CKV_AWS_111` and
`CKV_AWS_356`; those permissions need a separate policy review before adopting
the full Checkov default set. Pyright initially checks the small lifecycle
transition core; it does not yet establish type safety for the whole backend.

## Safe rollout

Add a new automated gate only when it is reproducible on a clean GitHub-hosted runner, has a pinned or controlled tool version, and has a clear owner for failures. Keep infrastructure checks static and backend-free in ordinary PR CI. No quality gate may apply or destroy customer infrastructure. Existing immutability, approval, claim, lease, and transition tests remain part of the Python verification suite.
