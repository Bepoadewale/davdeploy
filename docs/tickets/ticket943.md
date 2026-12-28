# ticket943: custom domains for virtual machine and Kubernetes services

PR: #943
Branch: custom-domains-vm-eks

## Problem / goal
Only the static website could serve a custom domain. The virtual machine and Kubernetes blueprints already serve through CloudFront, so they can use the same flow: an ACM certificate validated through public DNS, attached once its validation record resolves.

## Current repo state
- The static-site blueprint and its plan policy carried the certificate, the validation wait and the alias checks on their own.
- `service.py` passed the hostname to the blueprint only for static websites.
- The VM and Kubernetes apply sessions already used 1,968 and 1,984 of the 2,048 characters STS allows a session policy.

## Research / references used
- Live `SimulatePrincipalPolicy` against the deploy role of connection `3964addb` in account 654654474502.
- Real Terraform plans (terraform 1.14.0, `-refresh=false`) of the VM and Kubernetes blueprints with `app.davdeploy.tech`, at the request and attach stages.

## Work planned for the PR
- **Blueprints:** the certificate, its validation wait and the distribution's alias and SNI certificate are shared helpers (`custom_domain_resources`, `custom_domain_edge`). The VM and Kubernetes blueprints add them when a hostname is bound and attach it only once validated.
- **Plan policy:** `CustomDomainCheck` checks the certificate (one name, DNS validation, us-east-1), its wait, the alias and the TLS policy for all three blueprints. A hostname other than the approved one, an early attach or extra names are denied.
- **Apply session:** the certificate statements are folded into the VM and Kubernetes sessions. Certificates are requested and changed only with the tenant's tag. To fit the STS limit, statements with the same condition are merged; each merged statement grants exactly what its parts did. With a domain the sessions are 1,986 (VM) and 1,975 (Kubernetes) characters.
- **Permission check:** probes for certificates and ACM's key. A resource probed under two contexts is now simulated under each. This fixes a latent gap: the Kubernetes node role is passed to EKS and to EC2, and only the EC2 context was checked. In us-east-1 the ACM key probe also shared the volume key's ARN, which the live check caught.
- **Service:** the hostname reaches the static website, the virtual machine and Kubernetes; not container or serverless services.
- **Plan access:** the plan role's ACM ARN uses the certificate region, not the deploy region (a latent eu-west-1 bug).

## Acceptance criteria
- A VM or Kubernetes plan with a hostname requests the certificate, then attaches it once validated.
- The apply session can request and use only the tenant's certificates and fits the STS limit.
- The permission check verifies the new sessions against the live deploy role.

## Acceptance status
Met.
- **Live** simulations, against the deploy role, of the VM and Kubernetes sessions with and without a domain, in us-east-1 and eu-west-1: all verified (VM 112 and 125 pairs; Kubernetes 104 and 117).
- No customer stack update: the role's ceiling already allows ACM and CloudFront.

## Tests / validation performed
- `.venv/bin/python -m pytest -q tests -p no:cacheprovider`: 3496 passed.
- `make lint`: passed.

## Evidence files produced
- `tests/test_host_custom_domain.py`
- `tests/fixtures/vm-web-service-domain/`, `tests/fixtures/eks-domain/`: real plans at both stages.
- `tests/test_nova_apply_role_profile.py`: a resource probed under two contexts.

## Boundaries
- Read-only IAM simulations and Terraform plans with `-refresh=false`; nothing was created.
- Not applied live with a real hostname: the static website's flow, which this shares, was certified end to end in #850–#860.

## Follow-up work
- Container services (ECS Express) have no CloudFront distribution of their own; a custom domain for them needs one in front of the Express endpoint.
