# ticket850: a static website's own domain, validated through public DNS

PR: https://github.com/Bepoadewale/davdeploy/pull/850
Branch: `feat/static-site-custom-domain`

## Problem / goal
A static website served only on CloudFront's own domain. Customers need their own hostname (`www.example.com`) with HTTPS, set up without a DavDeploy operator and with any DNS provider. DavDeploy must never write to the customer's DNS.

## Current repo state
- The static-site blueprint has a private bucket, one distribution with the default CloudFront certificate, no aliases, and an origin access control.
- Plan policy, apply access and teardown cover only those resources.

## Research / references used
- AWS: an ACM certificate used by CloudFront must be in us-east-1 (the blueprint's only region). DNS validation uses one CNAME per name, and issuance waits for that record to resolve. Public ACM certificates are free.
- Terraform AWS provider 5.100.0 schema: `aws_acm_certificate` (no `export` option in 5.x) and `aws_acm_certificate_validation`.
- Two local replays of the full plan pipeline (Terraform 1.14.7 against the account), one per phase.

## Work planned for the PR
- **Two phases, self-serve:**
  1. `custom_domain` on the plan's constraints. The first deploy requests a DNS-validated RSA_2048 certificate and keeps serving on CloudFront's domain.
  2. `GET /customer-plan-revisions/{id}/custom-domain` reads the deployment's stored Terraform state and returns the validation CNAME and the hostname's CNAME target. Each is checked in public DNS (DNS-over-HTTPS), and the response carries a stage: `DEPLOY_TO_REQUEST_CERTIFICATE`, `AWAITING_DNS`, `READY_TO_ATTACH` or `ATTACHED`.
  3. Once the validation record resolves, the next plan adds `aws_acm_certificate_validation` and serves the hostname: one alias, an SNI certificate, and `TLSv1.2_2021`.
- **Plan policy:**
  - The certificate is public, non-exportable, DNS-validated RSA for exactly the approved hostname.
  - The validation waits on the plan's own certificate.
  - The alias equals the hostname, and the distribution depends on the validation.
  - The proposal and plan agree on the hostname and on whether it is attached.
- **Ownership and pricing:**
  - The validation is owned only through its one certificate.
  - The certificate and its validation are zero direct charge; exportable or private-CA certificates stay unpriced.
- **Apply access** (scope v16, role profile v21):
  - The tenant's certificates are changed only with an exact tag match, and requested only with the tenant tag.
  - The certificate reads are unconditioned, so teardown can confirm deletion.
  - The ceiling uses patterns that match exactly the certificate actions (never import, export, renew or revoke).
  - Probes, and the inline deny exemption for `acm:*`.
- **Plan reads:** plan role profile v8 adds `acm:DescribeCertificate` and `acm:ListTagsForCertificate`, on this account and region's certificates.
- **Teardown:** records the tagged certificate by ARN and confirms it is gone.
- **Trusted scope:** `static_site_domain` comes from the trusted proposal's resource types, on both the runner and control-plane sides.
- Retain the live apply (367c23e5…) and discovery (975a2a67…) template keys.

## Acceptance criteria
- Both phases plan with only review findings, complete pricing and a READY v16 apply scope.
- A hostname other than the approved one, an alias without a validated certificate, or an attached plan for a request-only approval is denied.
- Session policies fit STS's 2,048 bytes; ceilings fit IAM's 6,144.

## Acceptance status
Met locally. Both replays give review findings only, pricing COMPLETE (0–898), and apply scope v16. The hosted test with `calc.davdeploy.tech` follows the merge.

## Tests / validation performed
- `tests/test_static_site_custom_domain.py` (34 tests): hostname normalization, both blueprint phases, policy denials, apply sessions and probes, the ceiling pattern set against every ACM action, plan reads, state records, DNS checks, the attach decision, the constraint, and teardown.
- Full suite: 3103 passed.
- `make lint`, `pyright`, `make openapi-check` and `scripts/terraform-validate.sh`: clean.

## Evidence files produced
- `tests/fixtures/static-website-domain/{request,attach}-{plan,proposal}.json`, from the local replays.

## Boundaries
- DavDeploy never writes DNS; the customer adds two CNAMEs.
- At a zone apex, the customer uses their provider's CNAME flattening or ALIAS record.
- One hostname per site, with no wildcards.

## Follow-up work
- Frontend: the custom-domain field and the DNS records panel.
- Hosted test with `calc.davdeploy.tech`, with its records added through Cloudflare.
