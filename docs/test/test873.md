# test873 — feat(nova): GPU inference on one NVIDIA T4 (aws-gpu-inference)

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `494bd57d4d38d91c31d04ff5b43a2723fe9246f2` (merge of `feat/gpu-inference` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #873's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q`: 3201 passed. `make lint` is clean, and `make openapi-check` matches.
- Local GPU plan: policy findings `ecr_force_delete_pilot_review`, `vm_origin_http_review` and `vm_public_address_review` only.

## Observed result

- The first local plan failed validation with `expected length of description to be in the range (0 - 255)` for a suffix marker, so the marker moved to the prefix.

## Teardown

- Local GPU plan: policy findings `ecr_force_delete_pilot_review`, `vm_origin_http_review` and `vm_public_address_review` only.

## Final boundary

- The hosted GPU deploy (instance boot with the NVIDIA runtime) follows this PR.
