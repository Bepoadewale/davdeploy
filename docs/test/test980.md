# test980 — Polly speech planning capability

Date: 2026-12-31
Execution type: Code and documentation change; GitHub Actions CI pending; no local test suite or AWS/customer request.
Customer repository: `fitness-backend` (pinned commit to be recorded with a future hosted request).
Commit: PR #980 candidate; final SHA pending.
AWS account: Not applicable; no AWS call was made.
AWS region: Not applicable.

## Resources created

None. No AWS resources, customer plan, build, approval, or workload were created.

## Commands executed

- Repository source review confirmed the existing image archive contract accepts
  `polly-synthesize-speech` and the blueprint policy grants only
  `polly:SynthesizeSpeech` for that verified capability.
- Added CI tests for exact capability routing, profile restriction, intent
  narrowing and refusal when the image lacks its verified label.
- Local test suite not run, per repository workflow.
- `git diff --check` — pending on final candidate.

## Observed result

The code candidate routes explicit Polly text-to-speech to the bounded ECS
capability, rejects unsupported profiles, and retains the verified-image guard.
CI has not yet validated the candidate. No fresh hosted customer request has
been made; the last recorded request was blocked by expired subscription
entitlement.

## Teardown

None required.

## Final boundary

This record describes candidate code and planned CI evidence only. It does not
claim that a hosted plan was created or that fitness-backend can currently be
deployed. Polly runtime charges remain outside the infrastructure estimate.
