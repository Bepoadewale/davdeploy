"""Plan policy for the static website blueprint (S3 behind CloudFront).

Every value is checked against the blueprint's one shape: a private,
encrypted bucket only CloudFront in the customer's own account may read, one
S3 signing control, and one HTTPS distribution with AWS's managed caching and
security-header policies. The trusted publish step is checked against what
the plan runner must have written.

Findings are returned as plain tuples so the main policy module can wrap them
without an import cycle.
"""

from __future__ import annotations

import json
import re
from typing import Any

from davdeploy.generated_deployment_contract import GeneratedDeploymentProposal
from davdeploy.nova_static_site_blueprint import (
    CACHING_OPTIMIZED_POLICY_ID,
    CUSTOM_DOMAIN_TLS_POLICY,
    SECURITY_HEADERS_POLICY_ID,
    comment_digest,
    site_bucket_policy,
    static_site_digest,
    static_site_publish_block,
)

DISTRIBUTION_ADDRESS = "aws_cloudfront_distribution.site"
ACCESS_CONTROL_ADDRESS = "aws_cloudfront_origin_access_control.site_access"
BUCKET_ADDRESS = "aws_s3_bucket.site_bucket"
PUBLISH_ADDRESS = "terraform_data.static_site_publish"
CERTIFICATE_ADDRESS = "aws_acm_certificate.site_certificate"
VALIDATION_ADDRESS = "aws_acm_certificate_validation.site_certificate_ready"
Finding = tuple[str, str, str | None, str]
_GUARD_ADDRESS = "terraform_data.account_guard"
_EXPECTED_ADDRESSES = {
    DISTRIBUTION_ADDRESS, ACCESS_CONTROL_ADDRESS, BUCKET_ADDRESS,
    "aws_s3_bucket_ownership_controls.site_owner", "aws_s3_bucket_public_access_block.site_block",
    "aws_s3_bucket_server_side_encryption_configuration.site_encryption", "aws_s3_bucket_policy.site_policy",
}
_SUFFIX_RE = r"[a-f0-9]{20}"
_ERROR_RESPONSES = (
    {"error_code": 404, "response_code": 404, "response_page_path": "/404.html", "error_caching_min_ttl": 10},
    {"error_code": 404, "response_code": 200, "response_page_path": "/index.html", "error_caching_min_ttl": 10},
)


# Bounds for a small public site when the customer has set none. The estimate
# applies no CloudFront free allowance, so its maximum is not optimistic.
DEFAULT_STATIC_SITE_CLOUDFRONT_USAGE = {
    "monthly_transfer_gb": {"minimum": 0, "maximum": 50},
    "monthly_https_requests": {"minimum": 0, "maximum": 2_000_000},
}
# The bucket stores the site and serves only CloudFront's cache misses; S3 to
# CloudFront transfer is free.
DEFAULT_STATIC_SITE_S3_USAGE = {
    "monthly_storage_gb": {"minimum": 0, "maximum": 1},
    "monthly_put_copy_post_list_requests": {"minimum": 0, "maximum": 50_000},
    "monthly_get_requests": {"minimum": 0, "maximum": 2_000_000},
    "monthly_internet_egress_gb": {"minimum": 0, "maximum": 0},
}


def is_static_site_plan(resources: tuple[dict[str, Any], ...]) -> bool:
    """The blueprint's plan: its signing control, or a distribution naming a DavDeploy site."""
    return any(
        item.get("address") == ACCESS_CONTROL_ADDRESS
        or (item.get("type") == "aws_cloudfront_distribution"
            and str((item.get("values") or {}).get("comment") or "").startswith("DavDeploy static site"))
        for item in resources if isinstance(item, dict)
    )


def publishes_static_site(proposal: GeneratedDeploymentProposal) -> bool:
    """The proposal is the blueprint's: one distribution naming its site, so the runner adds the publish."""
    try:
        return static_site_digest(proposal) is not None
    except ValueError:
        return False


def _configured(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    root = (document.get("configuration") or {}).get("root_module")
    resources = root.get("resources") if isinstance(root, dict) else None
    return {item["address"]: item for item in resources or [] if isinstance(item, dict) and "address" in item}


def _origin_references(document: dict[str, Any], address: str) -> list[dict[str, set[str]]]:
    origins = _configured(document).get(address, {}).get("expressions", {}).get("origin")
    if not isinstance(origins, list):
        return []
    return [
        {field: set((origin.get(field) or {}).get("references") or []) for field in origin}
        for origin in origins if isinstance(origin, dict)
    ]


def access_controlled_s3_origin(document: dict[str, Any], address: Any) -> bool:
    """An origin with neither S3 nor custom config is safe only when it signs with this plan's control."""
    origins = _origin_references(document, address) if isinstance(address, str) else []
    return len(origins) == 1 and origins[0].get("origin_access_control_id") == {
        f"{ACCESS_CONTROL_ADDRESS}.id", ACCESS_CONTROL_ADDRESS,
    } and origins[0].get("domain_name") == {f"{BUCKET_ADDRESS}.bucket_regional_domain_name", BUCKET_ADDRESS}


def _one(values: Any) -> dict[str, Any]:
    return values[0] if isinstance(values, list) and len(values) == 1 and isinstance(values[0], dict) else {}


def _empty(value: Any) -> bool:
    return value in (None, [], "", {})


def proposal_custom_domain(proposal: GeneratedDeploymentProposal) -> tuple[str | None, bool]:
    """The hostname the trusted proposal certifies, and whether it attaches it."""
    hostname = next((item.arguments.get("domain_name") for item in proposal.resources
                     if item.resource_type == "aws_acm_certificate"), None)
    attach = any(item.resource_type == "aws_acm_certificate_validation" for item in proposal.resources)
    return (hostname if isinstance(hostname, str) else None), attach


class _Checker:
    def __init__(self, document: dict[str, Any], resources: tuple[dict[str, Any], ...], account_id: str) -> None:
        self.document, self.account_id = document, account_id
        self.by_address = {item.get("address"): item for item in resources}
        self.findings: list[Finding] = []
        hostname = self.values(CERTIFICATE_ADDRESS).get("domain_name")
        # The plan's own custom domain; policy compares it with the proposal's.
        self.hostname = hostname if isinstance(hostname, str) else None
        self.attach = VALIDATION_ADDRESS in self.by_address

    def deny(self, code: str, address: str | None, message: str) -> None:
        self.findings.append(("deny", code, address, message))

    def values(self, address: str) -> dict[str, Any]:
        values = (self.by_address.get(address) or {}).get("values")
        return values if isinstance(values, dict) else {}

    def inventory(self, *, require_publish: bool = True) -> bool:
        addresses = set(self.by_address)
        data = {address for address in addresses if str(address).startswith("terraform_data.")}
        allowed = {_GUARD_ADDRESS, PUBLISH_ADDRESS}
        expected = _EXPECTED_ADDRESSES | ({CERTIFICATE_ADDRESS} if CERTIFICATE_ADDRESS in addresses else set()) | (
            {VALIDATION_ADDRESS} if self.attach and CERTIFICATE_ADDRESS in addresses else set())
        if addresses - data != expected or not (data == allowed if require_publish else data <= allowed):
            self.deny("static_site_inventory_unsupported", DISTRIBUTION_ADDRESS,
                      "The static website blueprint supports only its exact bucket and distribution inventory.")
            return False
        return True

    def bucket(self) -> str | None:
        bucket = self.values(BUCKET_ADDRESS)
        name = bucket.get("bucket")
        if (not isinstance(name, str) or re.fullmatch(rf"davdeploy-{self.account_id}-{_SUFFIX_RE}", name) is None
                or bucket.get("force_destroy") is not False or bucket.get("object_lock_enabled") is not False):
            self.deny("static_site_bucket_invalid", BUCKET_ADDRESS,
                      "The site bucket is the plan's own tenant bucket, emptied at teardown, without object lock.")
            return None
        owner = _one(self.values("aws_s3_bucket_ownership_controls.site_owner").get("rule"))
        encryption = _one(_one(self.values(
            "aws_s3_bucket_server_side_encryption_configuration.site_encryption").get("rule")
        ).get("apply_server_side_encryption_by_default"))
        if owner.get("object_ownership") != "BucketOwnerEnforced" or encryption.get("sse_algorithm") != "AES256" \
                or not _empty(encryption.get("kms_master_key_id")):
            self.deny("static_site_bucket_settings_invalid", BUCKET_ADDRESS,
                      "The site bucket disables ACLs and encrypts with S3-managed keys.")
        policy = self.values("aws_s3_bucket_policy.site_policy").get("policy")
        try:
            matches = json.loads(policy) == json.loads(site_bucket_policy(self.account_id, name))
        except (TypeError, ValueError):
            matches = False
        if not matches:
            self.deny("static_site_bucket_policy_invalid", "aws_s3_bucket_policy.site_policy",
                      "Only CloudFront in this account may read the site bucket, and only over TLS.")
        return name

    def access_control(self, name: str) -> None:
        values = self.values(ACCESS_CONTROL_ADDRESS)
        suffix = name.rsplit("-", 1)[-1]
        if values != {**values, "name": f"davdeploy-{suffix}", "origin_access_control_origin_type": "s3",
                      "signing_behavior": "always", "signing_protocol": "sigv4"}:
            self.deny("static_site_access_control_invalid", ACCESS_CONTROL_ADDRESS,
                      "CloudFront must sign every request to the bucket with SigV4.")

    def certificate(self) -> None:
        """A public, non-exportable, DNS-validated RSA certificate for exactly the hostname."""
        if self.hostname is None:
            return
        values = self.values(CERTIFICATE_ADDRESS)
        options = values.get("options")
        options_ok = isinstance(options, list) and len(options) == 1 and isinstance(options[0], dict) and (
            options[0].get("certificate_transparency_logging_preference") == "ENABLED"
            and options[0].get("export") in (None, "DISABLED"))
        if (values.get("validation_method") != "DNS" or values.get("key_algorithm") != "RSA_2048"
                or values.get("subject_alternative_names") not in (None, [], [self.hostname])
                or not all(_empty(values.get(field)) for field in (
                    "certificate_authority_arn", "private_key", "certificate_body", "certificate_chain",
                    "early_renewal_duration", "validation_option"))
                or not options_ok):
            self.deny("static_site_certificate_invalid", CERTIFICATE_ADDRESS,
                      "The custom domain's certificate is a public, DNS-validated certificate for exactly "
                      "that hostname.")
        if not self.attach:
            return
        validation = _configured(self.document).get(VALIDATION_ADDRESS, {}).get("expressions", {})
        references = set((validation.get("certificate_arn") or {}).get("references") or [])
        if references != {f"{CERTIFICATE_ADDRESS}.arn", CERTIFICATE_ADDRESS} or not _empty(
                self.values(VALIDATION_ADDRESS).get("validation_record_fqdns")):
            self.deny("static_site_certificate_validation_invalid", VALIDATION_ADDRESS,
                      "The site waits for ACM to issue the plan's own certificate.")

    def _viewer_certificate_ok(self, certificate: dict[str, Any]) -> bool:
        if not self.attach:
            return (certificate.get("cloudfront_default_certificate") is True
                    and _empty(certificate.get("acm_certificate_arn")) and _empty(certificate.get("iam_certificate_id")))
        configured = _configured(self.document).get(DISTRIBUTION_ADDRESS, {})
        viewer = _one((configured.get("expressions") or {}).get("viewer_certificate"))
        references = set((viewer.get("acm_certificate_arn") or {}).get("references") or [])
        waits = VALIDATION_ADDRESS in (configured.get("depends_on") or [])
        return (certificate.get("cloudfront_default_certificate") in (None, False)
                and _empty(certificate.get("iam_certificate_id"))
                and certificate.get("ssl_support_method") == "sni-only"
                and certificate.get("minimum_protocol_version") == CUSTOM_DOMAIN_TLS_POLICY
                and references == {f"{CERTIFICATE_ADDRESS}.arn", CERTIFICATE_ADDRESS} and waits)

    def distribution(self) -> str | None:
        values = self.values(DISTRIBUTION_ADDRESS)
        digest = comment_digest(values.get("comment"))
        origin = _one(values.get("origin"))
        behavior = _one(values.get("default_cache_behavior"))
        certificate = _one(values.get("viewer_certificate"))
        expected_behavior = {
            "target_origin_id": "site", "viewer_protocol_policy": "redirect-to-https",
            "allowed_methods": ["GET", "HEAD"], "cached_methods": ["GET", "HEAD"],
            "cache_policy_id": CACHING_OPTIMIZED_POLICY_ID,
            "response_headers_policy_id": SECURITY_HEADERS_POLICY_ID, "compress": True,
        }
        settings_ok = (
            digest is not None and values.get("enabled") is True and values.get("default_root_object") == "index.html"
            and values.get("price_class") == "PriceClass_100" and values.get("wait_for_deployment") is True
            and values.get("retain_on_delete") is False and values.get("staging") in (None, False)
            and (values.get("aliases") == [self.hostname] if self.attach else _empty(values.get("aliases")))
            and _empty(values.get("web_acl_id"))
            and _empty(values.get("logging_config")) and _empty(values.get("origin_group"))
            and _empty(values.get("ordered_cache_behavior")) and _empty(values.get("continuous_deployment_policy_id"))
        )
        origin_ok = (
            origin.get("origin_id") == "site" and _empty(origin.get("origin_path"))
            and all(_empty(origin.get(field)) for field in ("custom_origin_config", "s3_origin_config",
                                                            "custom_header", "origin_shield", "vpc_origin_config"))
            and access_controlled_s3_origin(self.document, DISTRIBUTION_ADDRESS)
        )
        behavior_ok = behavior == {**behavior, **expected_behavior} and all(
            _empty(behavior.get(field)) for field in ("function_association", "lambda_function_association",
                                                      "origin_request_policy_id", "field_level_encryption_id",
                                                      "forwarded_values", "trusted_signers", "trusted_key_groups",
                                                      "realtime_log_config_arn"))
        edge_ok = (
            values.get("custom_error_response") in ([response] for response in _ERROR_RESPONSES)
            and _one(_one(values.get("restrictions")).get("geo_restriction")).get("restriction_type") == "none"
            and self._viewer_certificate_ok(certificate)
        )
        if not settings_ok:
            self.deny("static_site_distribution_invalid", DISTRIBUTION_ADDRESS,
                      "The distribution must name its approved site and serve it from CloudFront's own domain, "
                      "with no aliases, logging, WAF or extra behaviours.")
        if not origin_ok:
            self.deny("static_site_origin_invalid", DISTRIBUTION_ADDRESS,
                      "The only origin is the plan's bucket, signed by the plan's own access control.")
        if not behavior_ok:
            self.deny("static_site_cache_behavior_invalid", DISTRIBUTION_ADDRESS,
                      "The site is served read-only over HTTPS with AWS's managed caching and security headers, "
                      "and runs no edge code.")
        if not edge_ok:
            self.deny("static_site_edge_settings_invalid", DISTRIBUTION_ADDRESS,
                      "Missing pages use the site's 404 page or its index, with CloudFront's own certificate "
                      "and no geographic restriction.")
        return digest


def _check(document: dict[str, Any], resources: tuple[dict[str, Any], ...], account_id: str,
           *, require_publish: bool) -> tuple[_Checker, str | None]:
    checker = _Checker(document, resources, account_id)
    if not checker.inventory(require_publish=require_publish):
        return checker, None
    name = checker.bucket()
    if name is not None:
        checker.access_control(name)
    checker.certificate()
    return checker, checker.distribution()


def static_site_shape_valid(document: dict[str, Any], resources: tuple[dict[str, Any], ...]) -> bool:
    """For pricing: the plan is exactly the blueprint's shape (the publish step is policy's to check)."""
    bucket = next((item for item in resources if item.get("address") == BUCKET_ADDRESS), None)
    name = ((bucket or {}).get("values") or {}).get("bucket") if isinstance(bucket, dict) else None
    match = re.fullmatch(rf"davdeploy-(\d{{12}})-{_SUFFIX_RE}", name) if isinstance(name, str) else None
    if match is None:
        return False
    checker, digest = _check(document, resources, match[1], require_publish=False)
    return digest is not None and not any(severity == "deny" for severity, *_rest in checker.findings)


def check_static_site_blueprint(
    document: dict[str, Any], resources: tuple[dict[str, Any], ...], *, account_id: str,
    proposal: GeneratedDeploymentProposal, trusted_configuration: dict[str, Any] | None,
) -> list[Finding]:
    """Return the static website's policy findings."""
    checker, digest = _check(document, resources, account_id, require_publish=True)
    try:
        approved = static_site_digest(proposal)
        expected_publish = static_site_publish_block(proposal)
    except ValueError:
        approved, expected_publish = None, None
    if proposal_custom_domain(proposal) != (checker.hostname, checker.attach and checker.hostname is not None):
        checker.deny("static_site_custom_domain_invalid", CERTIFICATE_ADDRESS,
                     "The plan's custom domain is exactly the approved hostname, attached only when approved.")
    configured = ((trusted_configuration or {}).get("resource") or {}).get("terraform_data", {})
    if expected_publish is None or approved != digest or configured.get("static_site_publish") != expected_publish:
        checker.deny("static_site_publish_invalid", PUBLISH_ADDRESS,
                     "The site publish must be the runner's own fixed step for the approved site.")
    checker.findings.extend([
        ("review", "static_site_public_review", DISTRIBUTION_ADDRESS,
         "The site is public on CloudFront's own HTTPS domain; every published file can be read by anyone."),
        ("review", "static_site_bucket_reader_review", "aws_s3_bucket_policy.site_policy",
         "Any CloudFront distribution in this AWS account may read the site bucket's public files."),
    ])
    return checker.findings
