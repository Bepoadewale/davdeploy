# ticket829: let customers' Nova plan and apply builds run side by side

PR: https://github.com/Bepoadewale/davdeploy/pull/829
Branch: `fix/codebuild-concurrency`

## Problem / goal
The Nova plan-only and exact-plan apply CodeBuild projects each allowed one concurrent build. When one customer's apply was running, StartBuild for any other apply was refused, and the service recorded that run as `RECONCILIATION_REQUIRED` / `APPLY_BUILD_OUTCOME_UNCERTAIN`. This happened live: a PostgreSQL update apply was refused three seconds after approval while a static site apply was running. It recovered only through `retry-dispatch` after the other build finished. With many customers, collisions like this become routine.

## Current repo state
`concurrent_build_limit = 1` on `aws_codebuild_project.nova_plan_only` and `aws_codebuild_project.nova_exact_plan_apply`.

## Research / references used
- The live apply run `bad7d837-…`, which failed three seconds after approval while build `davdeploy-nova-saved-plan-apply:b631e2a2-…` was `IN_PROGRESS`.
- `aws codebuild batch-get-projects`: `concurrentBuildLimit: 1`, compute `BUILD_GENERAL1_SMALL`.
- Service Quotas: 15 concurrently running Linux/Small builds in the account.
- `retry_generated_plan_apply_dispatch`: the existing customer recovery for an apply whose dispatch recorded no build.

## Work planned for the PR
Set both limits to a shared local `nova_runner_concurrent_builds = 5`. That leaves account headroom for the site and artifact builds.

## Acceptance criteria
- Both projects allow 5 concurrent builds.
- One deployment's applies still serialize: the Terraform state lock is unchanged.
- Terraform validates.

## Acceptance status
Met.

## Tests / validation performed
- `scripts/terraform-validate.sh`: valid.
- `terraform fmt -check`: clean.
- `pytest -q`: 2954 passed.

## Evidence files produced
None.

## Boundaries
- A sixth simultaneous build is still refused, and its run still needs `retry-dispatch`. Treating a definite CodeBuild limit refusal as retryable, instead of uncertain, is separate work.
- No IAM or runner image change.

## Follow-up work
Classify a CodeBuild concurrency refusal at StartBuild as a definite no-build outcome and re-queue it automatically.
