# ADR-014: Package layout and deployment entrypoints

- Status: Accepted
- Date: 2026-12-08
- Related: PR #685

## Context

The backend is one flat package, `apps/api/src/davdeploy`, with 82 modules (after removing `capabilities.py`). Related code is grouped only by filename prefix: `generated_plan_*`, `nova_plan_*`, `nova_apply_*`, `lambda_*`, `customer_*` and `module_*`. Several modules are very large. `service.py` holds `ProductService` (212 methods, about 12,000 lines), and `generated_plan_policy.py` and `generated_plan_pricing.py` are about 9,000 and 4,000 lines.

Moving modules into subpackages would make ownership clearer. But 15 module paths are named by string in deployment configuration, not by Python imports:

| Referenced from | Module paths |
| --- | --- |
| Terraform Lambda `handler` | `lambda_api`, `lambda_worker`, `lambda_migrate`, `lambda_policy`, `lambda_cognito_link`, `lambda_cognito_email_sender` |
| CodeBuild buildspecs (`python -m`) | `nova_plan_codebuild`, `nova_apply_codebuild` |
| Dockerfile and Compose | `main:app`, `fixture_executor:app`, `worker` |
| `pyproject.toml` console scripts | `cli:main`, `mcp:main` |

Renaming one of these breaks a deployed Lambda, runner or container without failing any import or test. Deployed infrastructure keeps the old string until Terraform is next applied.

`capabilities.py` defined provider protocols (`ComputeProvider`, `ExecutionProvider`, `PricingProvider` and others). Nothing has imported it since it was added, and the live extension seams are `module_ports.py`, `module_contracts.py` and `boundaries.py`.

## Decision

1. Keep the existing flat modules where they are. Do not run a bulk reorganisation: it would touch most imports and tests, and conflict with every open branch, without changing behaviour.
2. Treat the entrypoint module paths above as deployment contracts. `tests/test_entrypoints.py` reads every reference in Terraform, the Dockerfile, Compose and `pyproject.toml` and fails if a module or attribute no longer exists. Moving an entrypoint needs a compatibility module at the old path until the new path is deployed everywhere.
3. Put new code by domain, not in the root package. When a large module is split, such as a slice of `ProductService`, the extracted code goes in a domain module or subpackage named for what it owns, for example `runner_credentials.py` (PR #683). The old module re-exports only what other modules still import.
4. Delete code that nothing imports. `capabilities.py` is removed.

## Consequences

- No behaviour or deployment change now, and open branches are unaffected.
- The flat package shrinks gradually as large modules are split, without a big-bang move.
- A rename that would break a deployment fails CI instead of failing in AWS.
