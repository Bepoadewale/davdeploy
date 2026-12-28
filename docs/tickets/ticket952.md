# ticket952: custom domains for container services

PR: #952
Branch: container-custom-domain

## Problem / goal
A container service (ECS Express) could not use the customer's own hostname: unlike the static website, virtual
machine and Kubernetes blueprints, it has no CloudFront distribution to carry one (#943's follow-up).

## Current repo state
- `served_custom_domain` passed a hostname only to the static website, the VM and Kubernetes.
- The Express service's endpoint, `ingress_paths[0].endpoint`, is a full `https://` URL; a CloudFront origin needs a host.
- A typed reference compiled only to the referenced attribute itself.

## Research / references used
- Real `terraform plan` / `show -json` (AWS provider 6.75.0) of the container blueprint with `app.davdeploy.tech`:
  web at request and attach (us-east-1), and PostgreSQL with a cache at attach (eu-west-1).
- Provider 6.x computes `aws_acm_certificate.options.export` unless it is set; 5.x has no such field.

## Work planned for the PR
- **Blueprint:** with a hostname, `aws_cloudfront_distribution.service_edge` in front of the service (HTTPS only,
  uncached, every viewer header but Host), and the shared certificate and validation; `export = "DISABLED"`.
- **Compiler:** an `https_host` reference renders as `trimprefix(<url>, "https://")`.
- **Plan policy:** the inventory, the distribution's exact shape and origin expression, the shared custom-domain check.
- **Pricing:** the distribution, at CloudFront's price class 100 rates over the static website's bounds.
- **Deploy session (scope v26):** CloudFront and the certificate, by the tenant tag. A domain is not offered with
  user sign-in or background jobs (over 2,048 bytes).
- **Permission check:** a container session is recognised by recomputing it for each sign-in and domain choice;
  distribution and certificate probes.
- **Plan session, teardown:** the container distribution is recognised by its shape and comment.
- **Ownership (all regions):** outside us-east-1 the certificate validation carries CloudFront's certificate
  provider; ownership refused it, so no hostname could attach outside us-east-1 for any blueprint.

## Acceptance criteria
- Real plans pass the plan policy with reviews only and are fully priced; the session fits STS and is probed.
- A different origin, alias, hostname, caching or protocol is refused.

## Acceptance status
Met in tests with real plans. No customer stack change: the container managed policy already allows CloudFront and ACM.

## Tests / validation performed
- `tests/test_container_custom_domain.py`: 40 tests.
- Full suite and `make lint`.

## Evidence files produced
- `tests/fixtures/container-domain/`
- `docs/architecture/custom-domains.md`

## Boundaries
- Not applied live with a real hostname.

## Follow-up work
- A hostname with sign-in or background jobs, if their sessions can be made smaller.
