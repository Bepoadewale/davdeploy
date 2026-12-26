# ticket857: say a custom domain is attached only when it serves HTTPS

PR: https://github.com/Bepoadewale/davdeploy/pull/857
Branch: `fix/custom-domain-attached-truthful`

## Problem / goal
After the failed attach apply a69c4a50 (`InvalidViewerCertificate`, fixed in #854), the custom-domain endpoint reported `stage: ATTACHED` for `calc.davdeploy.tech`. The stored Terraform state named the hostname in the distribution's aliases, but CloudFront never served it. That stage is untruthful.

## Current repo state
`custom_domain_detail` reports `ATTACHED` whenever the state's aliases contain the hostname.

## Research / references used
- Hosted `GET /customer-plan-revisions/af7d0cc2…/custom-domain` after the failed apply: `"stage": "ATTACHED"`, `"certificate_status": "PENDING_VALIDATION"`.

## Work planned for the PR
- `custom_domain_stage` (pure): `ATTACHED` needs the hostname to answer HTTPS with a trusted certificate naming it (`serves_https`, a TLS handshake from DavDeploy). Otherwise the stage is the new `ATTACHING`.
- The other stages are unchanged. The attach decision for the next plan is unchanged too, so a re-plan still attaches.

## Acceptance criteria
- A failed attach shows `ATTACHING`. A served hostname shows `ATTACHED`.

## Acceptance status
Met.

## Tests / validation performed
- `tests/test_static_site_custom_domain.py`: five stage cases and the `serves_https` cases.
- Full suite: 3125 passed. `make lint`, `pyright` and `make openapi-check` are clean.

## Evidence files produced
None.

## Boundaries
A public TLS handshake to the customer's own hostname: no AWS calls and no credentials.

## Follow-up work
Show `ATTACHING` in the frontend panel.
