# test867 — feat(nova): self-hosted CPU model inference (aws-cpu-inference)

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `ebbe6f7054791cd3b6aeeafbd5939b2297a41bd6` (merge of `feat/cpu-inference` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #867's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q`: 3179 passed. `make lint` is clean, and `make openapi-check` matches.

## Observed result

- None: this is new capability.

## Teardown

No teardown recorded in the PR.

## Final boundary

- The hosted deploy of a self-hosted CPU model.
