# ticket1011: a Cloudflare Turnstile check on self sign-up

PR: #1011
Branch: signup-turnstile

## Problem / goal
Anyone can sign up and run build jobs in the operator's AWS account, and one person can script many free workspaces. Self sign-up needs a human check.

## Current repo state
- The Cognito pre-sign-up trigger (`lambda_cognito_link`) handled only `PreSignUp_ExternalProvider` (Google linking). Native sign-ups were not checked.

## Research / references used
- Cloudflare Turnstile server-side validation: POST `secret` and `response` to `https://challenges.cloudflare.com/turnstile/v0/siteverify`; the reply's `success` is true only for a valid, unused token.
- Cognito `SignUp` passes `ValidationData` to the pre-sign-up trigger as `request.validationData`.

## Work planned for the PR
- On `PreSignUp_SignUp`, when `DAVDEPLOY_TURNSTILE_SECRET_PARAMETER` names an SSM SecureString, the trigger requires `validationData.turnstile_token` and verifies it with Cloudflare, failing closed on network errors.
- Admin-created users and Google linking are unchanged.
- Terraform: `turnstile_secret_parameter_name` (empty = off), the Lambda environment, and `ssm:GetParameter` on that parameter only. Actions variable `TURNSTILE_SECRET_PARAMETER_NAME`.

## Acceptance criteria
- With a secret configured, a sign-up without a valid token is refused, and a valid one continues.
- Without one, sign-up is unchanged.

## Acceptance status
Met in tests. Enforcement starts when the widget's secret is stored and the variable is set.

## Tests / validation performed
- tests/test_signup_turnstile.py (9 cases). Full suite: 3817 passed. `make lint` passed.

## Evidence files produced
- docs/test/test1011.md.

## Boundaries
- Creating the Turnstile widget requires Cloudflare dashboard access or a token with Turnstile permission; the current zone token has neither.

## Follow-up work
- Frontend widget on the create-account form (davdeploy-frontend).
