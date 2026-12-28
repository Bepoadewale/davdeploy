"""Plan policy for a customer's own hostname on a blueprint's CloudFront distribution.

The static website, virtual machine and Kubernetes blueprints serve the hostname
the same way: a public, DNS-validated ACM certificate for exactly that hostname,
and, once its validation record is published, the distribution's one alias with
that certificate, after ACM has issued it. Each blueprint checks its own
addresses with this.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from davdeploy.generated_deployment_contract import GeneratedDeploymentProposal
from davdeploy.nova_static_site_blueprint import CUSTOM_DOMAIN_TLS_POLICY

_ISSUED_ELSEWHERE = ("certificate_authority_arn", "private_key", "certificate_body", "certificate_chain",
                     "early_renewal_duration", "validation_option")


def _empty(value: Any) -> bool:
    return value in (None, [], "", {})


def _one(values: Any) -> dict[str, Any]:
    return values[0] if isinstance(values, list) and len(values) == 1 and isinstance(values[0], dict) else {}


def proposal_custom_domain(proposal: GeneratedDeploymentProposal) -> tuple[str | None, bool]:
    """The hostname the trusted proposal certifies, and whether it attaches it."""
    hostname = next((item.arguments.get("domain_name") for item in proposal.resources
                     if item.resource_type == "aws_acm_certificate"), None)
    attach = any(item.resource_type == "aws_acm_certificate_validation" for item in proposal.resources)
    return (hostname if isinstance(hostname, str) else None), attach


class CustomDomainCheck:
    """One blueprint's certificate, its wait and its distribution, by address."""

    def __init__(self, document: dict[str, Any], by_address: dict[Any, dict[str, Any]], *,
                 certificate_address: str, distribution_address: str) -> None:
        self.document, self.by_address = document, by_address
        self.certificate_address = certificate_address
        self.validation_address = certificate_address.replace("aws_acm_certificate.", "aws_acm_certificate_validation.",
                                                              1) + "_ready"
        self.distribution_address = distribution_address
        hostname = self._values(certificate_address).get("domain_name")
        # The plan's own custom domain; policy compares it with the proposal's.
        self.hostname = hostname if isinstance(hostname, str) else None
        self.attach = self.validation_address in by_address

    def _values(self, address: str) -> dict[str, Any]:
        values = (self.by_address.get(address) or {}).get("values")
        return values if isinstance(values, dict) else {}

    def _configured(self, address: str) -> dict[str, Any]:
        root = (self.document.get("configuration") or {}).get("root_module")
        resources = root.get("resources") if isinstance(root, dict) else None
        return next((item for item in resources or [] if isinstance(item, dict) and item.get("address") == address),
                    {})

    def addresses(self) -> set[str]:
        """The certificate and its wait, as far as the plan has them (with no certificate, neither)."""
        if self.certificate_address not in self.by_address:
            return set()
        return {self.certificate_address, *([self.validation_address] if self.attach else [])}

    def check_certificate(self, deny: Callable[[str, str, str], None], code: str, served: str) -> None:
        """A public, non-exportable, DNS-validated RSA certificate for exactly the hostname."""
        if self.hostname is None:
            return
        values = self._values(self.certificate_address)
        options = values.get("options")
        options_ok = isinstance(options, list) and len(options) == 1 and isinstance(options[0], dict) and (
            options[0].get("certificate_transparency_logging_preference") == "ENABLED"
            and options[0].get("export") in (None, "DISABLED"))
        if (values.get("validation_method") != "DNS" or values.get("key_algorithm") != "RSA_2048"
                or values.get("subject_alternative_names") not in (None, [], [self.hostname])
                or not all(_empty(values.get(field)) for field in _ISSUED_ELSEWHERE)
                or not options_ok):
            deny(f"{code}_certificate_invalid", self.certificate_address,
                 "The custom domain's certificate is a public, DNS-validated certificate for exactly "
                 "that hostname.")
        if not self.attach:
            return
        validation = self._configured(self.validation_address).get("expressions") or {}
        references = set((validation.get("certificate_arn") or {}).get("references") or [])
        if references != {f"{self.certificate_address}.arn", self.certificate_address} or not _empty(
                self._values(self.validation_address).get("validation_record_fqdns")):
            deny(f"{code}_certificate_validation_invalid", self.validation_address,
                 f"The {served} waits for ACM to issue the plan's own certificate.")

    def viewer_certificate_ok(self, certificate: dict[str, Any]) -> bool:
        """CloudFront's own certificate until the hostname attaches; then the plan's, once issued."""
        if not self.attach:
            return (certificate.get("cloudfront_default_certificate") is True
                    and _empty(certificate.get("acm_certificate_arn")) and _empty(certificate.get("iam_certificate_id")))
        configured = self._configured(self.distribution_address)
        viewer = _one((configured.get("expressions") or {}).get("viewer_certificate"))
        references = set((viewer.get("acm_certificate_arn") or {}).get("references") or [])
        waits = self.validation_address in (configured.get("depends_on") or [])
        return (certificate.get("cloudfront_default_certificate") in (None, False)
                and _empty(certificate.get("iam_certificate_id"))
                and certificate.get("ssl_support_method") == "sni-only"
                and certificate.get("minimum_protocol_version") == CUSTOM_DOMAIN_TLS_POLICY
                and references == {f"{self.certificate_address}.arn", self.certificate_address} and waits)

    def aliases_ok(self, aliases: Any) -> bool:
        """The one alias is the hostname, only once attached."""
        return aliases == [self.hostname] if self.attach else _empty(aliases)

    def matches(self, proposal: GeneratedDeploymentProposal) -> bool:
        """The plan's hostname and attachment are exactly the approved proposal's."""
        return proposal_custom_domain(proposal) == (self.hostname, self.attach and self.hostname is not None)
