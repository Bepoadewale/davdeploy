# test848 — fix(nova): let the worker reach the cache

Date: 2026-12-26

Execution type: real AWS execution, as recorded in the PR's verification report

Customer repository: none (a control-plane change)

Commit: `0986a69d518161407469c441b99d26bc6aa058c7` (merge of `fix/worker-cache-egress` into `main`)

AWS account: the control-plane account

AWS region: `us-east-1`

This report was written after the merge from PR #848's verification report; the PR is the primary record.

## Resources created

Recorded in the commands below.

## Commands executed

- `.venv/bin/python -m pytest -q -p no:cacheprovider`: 3068 passed.
- `make lint` exit 0; `pyright` 0 errors.
- Local worker + cache replay: review findings only; pricing COMPLETE (5496–16124). The fixture diff is the worker group's egress only.

## Observed result

- Worker: `redis.exceptions.TimeoutError: Timeout connecting to server`. Worker group egress: `tcp 443 0.0.0.0/0` only. Cache group ingress: `6379-6380 from 10.206.0.0/16`.

## Teardown

No teardown recorded in the PR.

## Final boundary

- The hosted update and job round trip run after deploy.
