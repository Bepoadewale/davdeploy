# test813 — feat: plan and apply container revisions with their verified image

Date: 2026-12-25

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: `Bepoadewale/fitness-backend`

Commit: `f3abb829ff037f274dde8f67fc328cd910a29546` (merge of `feat/container-nova-plan` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #813's verification report; the PR is the primary record.

## Resources created

- **Live packaging (PR #811 deployed):** fitness-backend a777df3 as an `aws-app-runner` revision with no capabilities.

## Commands executed

- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 2848 passed.
- `make lint`, `pyright` (0 errors), `make openapi-check`, `scripts/terraform-validate.sh`: all pass.
- **Live packaging (PR #811 deployed):** fitness-backend a777df3 as an `aws-app-runner` revision with no capabilities.
  - Builder: `SUCCEEDED` in 20 seconds.
  - Run 38876cdb reached `ARTIFACT_READY`, size 60,198,400, manifest `sha256:012de195…`, port 8000, `/healthz`.

## Observed result

```
22:59:11 profile aws-app-runner caps [] env daf7aad2-…
23:00:26 artifact ARTIFACT_READY … "container_image": {"manifest_digest": "sha256:012de195063358bef9595887c0363698994e4910778643a71398f0db3dc8b13f", "container_port": 8000, "health_path": "/healthz"}
```

## Teardown

- **Apply:** restores that version as `customer-image.tar` and re-verifies its bytes and OCI manifest before Terraform's trusted push runs. Teardowns skip it. New IAM: the apply runner may read `.../image.tar` in the state bucket.

## Final boundary

- The hosted plan, apply and push are not run yet; they follow this deploy.
- Run 38876cdb's receipt predates `source_repository` and will be re-packaged.
