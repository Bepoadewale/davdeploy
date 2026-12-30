# ticket969 — refresh CLI sessions without AWS credentials

PR: https://github.com/Bepoadewale/davdeploy/pull/969
Branch: `fix/cognito-refresh-without-aws-credentials`

## Problem / goal

The CLI's 30-day Cognito refresh token was still valid, but refresh failed on a
machine whose default AWS profile uses a credential provider requiring
`botocore[crt]`. Cognito's `InitiateAuth` refresh call does not require AWS IAM
credentials, yet the default Boto3 client tried to resolve them first. Keep the
existing 30-day sign-in behavior usable regardless of the operator's AWS
credential-provider configuration.

## Current repo state

- DavDeploy `main`: `731a0dee1249b0f0576e94fe4a0505583b18a56f`.
- Cognito app client `davdeploy-frontend` is configured for 30-day refresh
  tokens, verified in AWS on 2026-12-30.
- `cli_auth._refresh_session` creates a default Boto3 Cognito client. On this
  Mac the AWS SSO credential provider fails with `MissingDependencyException`
  before Cognito receives the refresh request.
- An unsigned Cognito refresh using the same Keychain refresh token succeeded;
  no new password or authenticator code was needed. The CLI's `connections`
  command then succeeded with the refreshed Keychain session.

## Research / references used

- AWS Cognito refresh-token documentation: refresh tokens obtain new ID and
  access tokens through `InitiateAuth` when rotation is disabled.
- `infrastructure/terraform/serverless-control-plane/main.tf` configures
  `refresh_token_validity = 30` with units in days.
- `apps/api/src/davdeploy/cli_auth.py` implements the CLI refresh path.
- `tests/test_cli_auth.py` covers refresh-token handling.

## Work planned for the PR

- Mark Cognito refresh requests unsigned so Boto3 does not load unrelated AWS
  credentials.
- Add a regression assertion that the Cognito client uses unsigned signing.
- Run the required hosted CI; do not run local test suites for the active Nova
  workload goal.

## Acceptance criteria

| Criterion | Status |
|---|---|
| A valid 30-day refresh token renews the CLI identity token without resolving AWS credentials. | Implemented; CI pending. |
| The refresh request remains bound to the stored Cognito region and client ID. | Implemented; CI pending. |
| The saved refresh token is retained and new identity token is saved only after successful refresh. | Implemented; CI pending. |
| Required hosted CI passes on the final PR head. | Pending. |

## Acceptance status

Implementation and live refresh behavior are complete. Hosted CI is pending; the
final acceptance gate is a green required check suite on the final PR head.

## Tests / validation performed

- Reproduced the failure with the default Boto3 credential chain; it raised
  `MissingDependencyException` because the AWS SSO provider needs CRT before
  Cognito received a request. Cognito's live app-client configuration is 30 days,
  and the saved token's authentication time was only six days old.
- Refreshed the same session successfully with an unsigned Cognito client and
  saved the renewed token in macOS Keychain.
- Verified authenticated access to the existing cloud connections after
  refresh; no new password or authenticator code was needed.
- Local test suites were not run.
- Hosted run 52825894221 passed Python, local end-to-end, Terraform, policy,
  secret, supply-chain, and cloud-contract checks. Its documentation check used
  the earlier PR description, which did not yet contain the required
  verification report. The PR description now has that report; a new full run
  is required to certify the final head.

## Evidence files produced

- `docs/tickets/ticket969.md` — this change record.
- `tests/test_cli_auth.py` — regression coverage to be added.

## Boundaries

- Preserve the 30-day Cognito token lifetime and MFA requirement for new
  password sign-ins.
- Never print or expose the Keychain refresh token or identity token.
- Do not alter AWS credentials or their profile configuration.

## Follow-up work

- Merge after required hosted CI passes. This is CLI refresh-path behavior; it
  does not change hosted Cognito token policy.
