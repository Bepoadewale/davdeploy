# ticket715

PR: https://github.com/Bepoadewale/davdeploy/pull/715  
Branch: `fix/cognito-refresh-token-30-days`

## Problem / goal

The hosted DavDeploy CLI currently receives Cognito refresh tokens with a one-day
validity. This forces a full password and authenticator-code sign-in at least
once per day. Increase the refresh-token validity to 30 days.

## Current repo state

`infrastructure/terraform/serverless-control-plane/main.tf` configures the
frontend Cognito app client's access and ID tokens for 15 minutes and its refresh
token for one day. The CLI already refreshes its short-lived identity token from
the saved refresh token; no CLI authentication-flow change is needed.

## Research / references used

- AWS Cognito documents refresh-token validity as an app-client setting and says
  the default is 30 days when not otherwise configured:
  https://docs.aws.amazon.com/cognito/latest/developerguide/amazon-cognito-user-pools-using-the-refresh-token.html
- AWS `UserPoolClientType` reference documents the refresh-token validity and
  its configured time unit:
  https://docs.aws.amazon.com/cognito-user-identity-pools/latest/APIReference/API_UserPoolClientType.html
- Repository implementation: `apps/api/src/davdeploy/cli_auth.py` refreshes
  identity tokens automatically; `docs/CLI_AUTHENTICATION.md` describes when a
  user must sign in again.

## Work planned for the PR

- Set the Cognito app client's refresh-token validity to 30 days.
- Preserve the existing 15-minute access-token and ID-token lifetimes and the
  current MFA flow.
- Add a regression test for the three token lifetimes and update the CLI auth
  documentation.
- Deploy through the reviewed GitHub Terraform plan/apply workflow and verify
  the live app-client configuration.

## Acceptance criteria

- [x] Terraform configures a 30-day refresh-token validity using days.
- [x] Access and ID tokens remain 15 minutes.
- [x] The CLI auth documentation states the 30-day refresh period.
- [x] A regression test checks the configured token lifetimes.
- [x] Required GitHub Actions checks pass.
- [ ] Protected Terraform apply updates the production Cognito app client.
- [ ] A read-only Cognito API check confirms 30 days in the deployed app client.

## Acceptance status

Implementation and hosted CI are complete. The first hosted run found that the
ticket headings did not meet the required format; they are corrected, and all
eight jobs passed on run `51513830648`. Protected deployment and live Cognito
verification remain open.

## Tests / validation performed

- No local test suite run; validation will use the required GitHub Actions checks.
- `git diff --check` — passed.
- Hosted CI run `51512857038` caught a ticket heading mismatch in documentation,
  Python, and local-e2e checks. The required headings were corrected.
- Hosted CI run `51513830648` — all eight jobs passed, including Python tests,
  local-e2e, cloud contracts, policy, supply-chain, Terraform security, secrets,
  and documentation conventions.
- No customer workload was run; this PR changes authentication-session
  configuration only.

## Evidence files produced

- No customer workload evidence applies to this authentication configuration
  change.

## Boundaries

The app client remains public, token revocation remains enabled, MFA is
unchanged, and access and ID tokens remain short-lived at 15 minutes. The 30-day
refresh window is fixed from sign-in and is not extended when the CLI refreshes
the short-lived identity token. Existing sessions may need one fresh sign-in
after deployment to receive a refresh token issued with the new validity.

## Follow-up work

After merge, run a successful same-commit hosted environment canary, then use
the protected plan and exact saved-plan apply workflows. Verify the app client's
`RefreshTokenValidity` is 30 with the `days` unit. Record plan/apply and
read-only verification outcomes here.
