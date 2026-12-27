# ticket889: an attached custom domain reports its certificate as issued

PR: #889
Branch: fix/attached-certificate-status

## Problem / goal

In the customer account 381491967415, `https://calc.davdeploy.tech` served the
site over TLS 1.3 with Amazon's certificate for the hostname. The domain detail
still said `certificate_status: PENDING_VALIDATION`, so a customer would think
the certificate was still pending.

## Current repo state

`certificate_status` is read from Terraform state, written when the
certificate was requested and before ACM validated it.

## Research / references used

- Cross-account run: stage `ATTACHED`, `certificate_status: PENDING_VALIDATION`, and `https 200 … tls TLSv1.3 cert names ['calc.davdeploy.tech'] issuer Amazon`.

## Work planned for the PR

- `reported_certificate_status`: ATTACHED already requires the hostname to
  serve HTTPS with its own certificate, so report `ISSUED` then. Otherwise
  report the state value.

## Acceptance criteria

- An attached hostname shows ISSUED; earlier stages show the recorded status.

## Acceptance status

Met by test_an_attached_hostname_reports_its_certificate_issued.

## Tests / validation performed

- `pytest` (3256 passed), `make lint`, `make openapi-check`.

## Evidence files produced

None.

## Boundaries

- Stages and the HTTPS check are unchanged.

## Follow-up work

None.
