# test817 — fix: bind each plan request to the source package it plans

Date: 2026-12-25

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `a48e652a943489bc1a431f69810ece44044de77a` (merge of `fix/plan-binds-source-build` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #817's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 2868 passed.
- New tests:
  - a new package gives a new run, while the same package with a new key gives the same run;
  - the runner refuses a non-canonical build id.
- `make lint` (ratchet: `_bind_source_build` extracted), `pyright` 0 errors, `make openapi-check`: pass.

## Observed result

Hosted container update before this fix:
```
update package ARTIFACT_READY {'manifest_digest': 'sha256:d182c9dd…', 'container_port': 8000, 'health_path': '/healthz'}
update artifact apply {'create_count': 5, ...} blockers ['ALREADY_APPROVED']
```

## Teardown

No teardown recorded in the PR.

## Final boundary

The hosted in-place update runs after deploy.
