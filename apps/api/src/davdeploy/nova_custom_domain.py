"""A customer's own domain for the static website, validated through public DNS.

The customer names a hostname (``www.example.com``). The first deploy requests
an ACM certificate for it with DNS validation and serves the site on
CloudFront's own domain. DavDeploy reads the certificate's validation record
and the distribution's domain from the deployment's Terraform state, which it
stores, and shows both records for the customer to add at any DNS provider.

Once the validation record resolves in public DNS, the next plan attaches the
domain: it waits for ACM to issue the certificate, then serves the site on the
hostname with it. Nothing needs a DavDeploy operator, and DavDeploy never
writes to the customer's DNS.
"""

from __future__ import annotations

import json
import re
import socket
import ssl
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

# Lower-case labels of letters, digits and inner hyphens; at least one dot.
_HOSTNAME = re.compile(r"(?=.{4,253}\Z)(?:(?!-)[a-z0-9-]{1,63}(?<!-)\.)+[a-z]{2,63}")
# Hostnames that belong to AWS itself, or that could never carry the site.
_RESERVED_SUFFIXES = (".amazonaws.com", ".cloudfront.net", ".aws", ".localhost", ".internal", ".local")
_DOH_URL = "https://cloudflare-dns.com/dns-query"
_DNS_TIMEOUT_SECONDS = 4


class CustomDomainError(ValueError):
    """The hostname cannot be a custom domain for a DavDeploy site."""


def normalize_custom_domain(value: object) -> str:
    """The hostname in canonical form, or CustomDomainError."""
    if not isinstance(value, str):
        raise CustomDomainError("the custom domain must be a hostname such as www.example.com")
    hostname = value.strip().lower().rstrip(".")
    if hostname.startswith(("http://", "https://")) or "/" in hostname or "*" in hostname:
        raise CustomDomainError("give the custom domain as a bare hostname, such as www.example.com")
    if _HOSTNAME.fullmatch(hostname) is None or hostname.endswith(_RESERVED_SUFFIXES):
        raise CustomDomainError("the custom domain must be a public hostname such as www.example.com")
    return hostname


def custom_domain_of(revision_content: object) -> str | None:
    """The approved revision's custom domain, or None; an invalid one fails."""
    target = revision_content.get("target") if isinstance(revision_content, dict) else None
    value = target.get("custom_domain") if isinstance(target, dict) else None
    return None if value in (None, "") else normalize_custom_domain(value)


@dataclass(frozen=True)
class CustomDomainBinding:
    """The approved hostname, and whether its validation record is published (attach now)."""

    hostname: str
    attach: bool = False

    def __post_init__(self) -> None:
        if normalize_custom_domain(self.hostname) != self.hostname or type(self.attach) is not bool:
            raise CustomDomainError("custom domain binding is invalid")


def bound_custom_domain(request_document: object) -> CustomDomainBinding | None:
    """The custom-domain decision a plan request recorded, or None; a malformed one fails."""
    value = request_document.get("custom_domain") if isinstance(request_document, dict) else None
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {"hostname", "attach"}:
        raise CustomDomainError("custom domain binding is invalid")
    return CustomDomainBinding(value["hostname"], attach=value["attach"])


@dataclass(frozen=True)
class DnsRecord:
    name: str
    type: str
    value: str
    purpose: str

    def as_dict(self) -> dict[str, str]:
        return {"name": self.name, "type": self.type, "value": self.value, "purpose": self.purpose}


@dataclass(frozen=True)
class CustomDomainState:
    """What the deployment's stored state says about the hostname."""

    hostname: str
    certificate_status: str | None
    validation: DnsRecord | None
    distribution_domain: str | None
    attached: bool

    def records(self) -> list[DnsRecord]:
        found = [self.validation] if self.validation else []
        if self.distribution_domain:
            found.append(DnsRecord(self.hostname, "CNAME", self.distribution_domain,
                                   "Points the hostname at the site. At the zone apex, use your DNS "
                                   "provider's CNAME flattening or ALIAS record."))
        return found


def _state_instances(raw: bytes | str | None, resource_type: str) -> list[dict[str, Any]]:
    try:
        document = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        return []
    found = []
    for resource in document.get("resources") or [] if isinstance(document, dict) else []:
        if isinstance(resource, dict) and resource.get("mode") == "managed" and resource.get("type") == resource_type:
            for instance in resource.get("instances") or []:
                attributes = instance.get("attributes") if isinstance(instance, dict) else None
                if isinstance(attributes, dict):
                    found.append(attributes)
    return found


def _fqdn(value: object) -> str | None:
    return value.strip().lower().rstrip(".") if isinstance(value, str) and value.strip() else None


def custom_domain_state(raw_state: bytes | str | None, hostname: str) -> CustomDomainState:
    """Read the hostname's certificate and the site distribution from raw Terraform state."""
    certificate = next((item for item in _state_instances(raw_state, "aws_acm_certificate")
                        if item.get("domain_name") == hostname), None)
    validation = None
    for option in (certificate or {}).get("domain_validation_options") or []:
        if isinstance(option, dict) and option.get("domain_name") == hostname:
            name, value = _fqdn(option.get("resource_record_name")), _fqdn(option.get("resource_record_value"))
            if name and value and option.get("resource_record_type") == "CNAME":
                validation = DnsRecord(name, "CNAME", value, "Lets AWS Certificate Manager issue the certificate.")
    distribution = next(iter(_state_instances(raw_state, "aws_cloudfront_distribution")), None) or {}
    aliases = distribution.get("aliases") or []
    return CustomDomainState(
        hostname=hostname,
        certificate_status=(certificate or {}).get("status") if certificate else None,
        validation=validation,
        distribution_domain=_fqdn(distribution.get("domain_name")),
        attached=hostname in aliases if isinstance(aliases, list) else False,
    )


def _doh_cname(name: str) -> list[str]:
    """CNAME answers for ``name`` from a public DNS-over-HTTPS resolver."""
    query = urllib.parse.urlencode({"name": name, "type": "CNAME"})
    request = urllib.request.Request(f"{_DOH_URL}?{query}", headers={"accept": "application/dns-json"})
    with urllib.request.urlopen(request, timeout=_DNS_TIMEOUT_SECONDS) as response:
        document = json.loads(response.read(64 * 1024))
    return [str(item.get("data")) for item in document.get("Answer") or []
            if isinstance(item, dict) and item.get("type") == 5]


def _https_names(hostname: str) -> list[str]:
    """The DNS names on the certificate ``hostname`` serves over HTTPS (verified chain)."""
    context = ssl.create_default_context()
    with socket.create_connection((hostname, 443), timeout=_DNS_TIMEOUT_SECONDS) as raw, \
            context.wrap_socket(raw, server_hostname=hostname) as tls:
        certificate = tls.getpeercert() or {}
    return [str(value) for kind, value in certificate.get("subjectAltName", ()) if kind == "DNS"]


def serves_https(hostname: str, names: Callable[[str], list[str]] = _https_names) -> bool:
    """True when the hostname answers HTTPS with a trusted certificate naming it; False on any error."""
    try:
        return hostname in names(hostname)
    except (OSError, ValueError):
        return False


def custom_domain_stage(
    status: CustomDomainState, validation_published: bool | None, serves: Callable[[str], bool] = serves_https
) -> str:
    """The customer-facing stage. A failed apply can leave the hostname in the
    deployment's state, so ATTACHED also needs it to serve HTTPS with its certificate."""
    if status.attached:
        return "ATTACHED" if serves(status.hostname) else "ATTACHING"
    if validation_published:
        return "READY_TO_ATTACH"
    return "AWAITING_DNS" if validation_published is not None else "DEPLOY_TO_REQUEST_CERTIFICATE"


def reported_certificate_status(status: CustomDomainState, stage: str) -> str | None:
    """The certificate status to show. State records it when the certificate was requested, before
    validation; serving the hostname over HTTPS with its own certificate (ATTACHED) proves it issued."""
    return "ISSUED" if stage == "ATTACHED" else status.certificate_status


def record_published(record: DnsRecord, resolve: Callable[[str], list[str]] = _doh_cname) -> bool:
    """True when public DNS answers the CNAME with exactly its value; False on any error."""
    try:
        answers = resolve(record.name)
    except (OSError, ValueError):
        return False
    return any(_fqdn(answer) == record.value for answer in answers)
