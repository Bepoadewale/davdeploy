"""The static website blueprint: one customer site on S3 behind CloudFront.

The site is built from the customer's pinned commit, verified by DavDeploy,
and published during apply into a private bucket in the customer's own
account. CloudFront serves it over HTTPS and is the only reader of the bucket.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

STATIC_SITE_BLUEPRINT = "static-website-v1"
SITE_ARCHIVE_FILENAME = "customer-site.tar"
# Revisions DavDeploy deploys as the static website blueprint.
STATIC_SITE_PROFILES = frozenset({"aws-s3-cloudfront-static"})
STATIC_SITE_FIELDS = frozenset({"manifest_digest", "file_count", "site_bytes", "index_sha256", "not_found_page"})


def is_static_site_revision(revision_content: object) -> bool:
    summary = revision_content.get("summary") if isinstance(revision_content, dict) else None
    return isinstance(summary, dict) and summary.get("selected_profile") in STATIC_SITE_PROFILES


@dataclass(frozen=True)
class StaticSiteBinding:
    """Verified facts about the customer's site, read from its own archive."""

    manifest_digest: str
    file_count: int
    site_bytes: int
    index_sha256: str
    not_found_page: bool

    def __post_init__(self) -> None:
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", self.manifest_digest or ""):
            raise ValueError("static site digest is invalid")
        for value in (self.file_count, self.site_bytes):
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ValueError("static site size is invalid")
        if not isinstance(self.index_sha256, str) or not re.fullmatch(r"[a-f0-9]{64}", self.index_sha256):
            raise ValueError("static site index digest is invalid")
        if type(self.not_found_page) is not bool:
            raise ValueError("static site error page flag is invalid")

    @classmethod
    def from_receipt(cls, value: object) -> StaticSiteBinding:
        if not isinstance(value, dict) or set(value) != STATIC_SITE_FIELDS:
            raise ValueError("static site receipt is invalid")
        return cls(**value)


# AWS managed CloudFront policies: CachingOptimized and SecurityHeadersPolicy.
CACHING_OPTIMIZED_POLICY_ID = "658327ea-f89d-4fab-a63d-7e88639e58f6"
SECURITY_HEADERS_POLICY_ID = "67f7725c-6f97-4210-82d7-5512b31e9d03"
_COMMENT_PREFIX = "DavDeploy static site "
_COMMENT_RE = re.compile(re.escape(_COMMENT_PREFIX) + r"(sha256:[a-f0-9]{64})\Z")
PUBLISH_COMMAND_PREFIX = "python3.12 -m davdeploy.static_site_archive"


def site_bucket_name(account_id: str, suffix: str) -> str:
    return f"davdeploy-{account_id}-{suffix}"


def site_comment(manifest_digest: str) -> str:
    return _COMMENT_PREFIX + manifest_digest


def comment_digest(comment: object) -> str | None:
    """The approved site digest a distribution names in its comment, or None."""
    match = _COMMENT_RE.fullmatch(comment) if isinstance(comment, str) else None
    return match[1] if match else None


def _ref(resource_id: str, output_name: str, value_type: str) -> dict[str, str]:
    return {"kind": "resource_reference", "resource_id": resource_id,
            "output_name": output_name, "value_type": value_type}


def _resource(resource_id: str, kind: str, arguments: dict, *, depends_on=(), outputs=()) -> dict:
    return {
        "resource_id": resource_id, "resource_type": kind,
        "name": resource_id.replace("-", "_"), "arguments": arguments,
        "depends_on": list(depends_on), "outputs": list(outputs),
        "rationale": "Implements the selected static website.",
    }


def _output(name: str, value_type: str) -> dict:
    return {"name": name, "value_type": value_type}


def site_bucket_policy(account_id: str, bucket: str) -> str:
    """CloudFront in the customer's own account may read; nothing may use cleartext."""
    service = {"Service": "cloudfront.amazonaws.com"}
    source = {"StringEquals": {"AWS:SourceAccount": account_id},
              "ArnLike": {"AWS:SourceArn": f"arn:aws:cloudfront::{account_id}:distribution/*"}}
    return json.dumps({"Version": "2012-10-17", "Statement": [
        {"Sid": "CloudFrontReadsObjects", "Effect": "Allow", "Principal": service, "Action": "s3:GetObject",
         "Resource": f"arn:aws:s3:::{bucket}/*", "Condition": source},
        # Listing lets CloudFront answer a missing page with 404 rather than 403.
        {"Sid": "CloudFrontListsObjects", "Effect": "Allow", "Principal": service, "Action": "s3:ListBucket",
         "Resource": f"arn:aws:s3:::{bucket}", "Condition": source},
        {"Sid": "DenyInsecureTransport", "Effect": "Deny", "Principal": "*", "Action": "s3:*",
         "Resource": [f"arn:aws:s3:::{bucket}", f"arn:aws:s3:::{bucket}/*"],
         "Condition": {"Bool": {"aws:SecureTransport": "false", "aws:PrincipalIsAWSService": "false"}}},
    ]}, sort_keys=True, separators=(",", ":"))


# The customer's own hostname: TLS 1.2 or later, served by SNI.
CUSTOM_DOMAIN_TLS_POLICY = "TLSv1.2_2021"


def custom_domain_resources(domain: Any, certificate_id: str = "site-certificate", *,
                            rationale: str = "Implements the selected static website.",
                            provider_v6: bool = False) -> list[dict]:
    """The hostname's DNS-validated certificate; once attached, the wait for ACM to issue it.

    Every blueprint behind CloudFront uses these, under its own resource id.
    """
    if domain is None:
        return []
    resources = [{**_resource(certificate_id, "aws_acm_certificate", {
        "domain_name": domain.hostname, "validation_method": "DNS", "key_algorithm": "RSA_2048",
        # Provider 5.x cannot request an exportable certificate; 6.x computes the choice unless it is set.
        "options": [{"certificate_transparency_logging_preference": "ENABLED",
                     **({"export": "DISABLED"} if provider_v6 else {})}],
    }, outputs=[_output("arn", "resource_name")]), "rationale": rationale}]
    if domain.attach:
        resources.append({**_resource(f"{certificate_id}-ready", "aws_acm_certificate_validation", {
            "certificate_arn": _ref(certificate_id, "arn", "resource_name"),
        }), "rationale": rationale})
    return resources


def viewer_certificate(domain: Any, certificate_id: str = "site-certificate") -> dict:
    """CloudFront's own certificate, or the hostname's once it is attached."""
    if domain is None or not domain.attach:
        return {"cloudfront_default_certificate": True}
    return {
        # The distribution depends on the validation, so it waits for the issued certificate.
        "acm_certificate_arn": _ref(certificate_id, "arn", "resource_name"),
        "ssl_support_method": "sni-only", "minimum_protocol_version": CUSTOM_DOMAIN_TLS_POLICY,
    }


def custom_domain_edge(domain: Any, certificate_id: str) -> tuple[dict, tuple[str, ...]]:
    """A distribution's alias and certificate arguments, and what it must wait for."""
    attached = domain is not None and domain.attach
    arguments = {"viewer_certificate": [viewer_certificate(domain, certificate_id)],
                 **({"aliases": [domain.hostname]} if attached else {})}
    return arguments, ((f"{certificate_id}-ready",) if attached else ())


def static_site_resources(*, account_id: str, suffix: str, site: StaticSiteBinding,
                          custom_domain: Any = None) -> list[dict]:
    name = f"davdeploy-{suffix}"
    attached = custom_domain is not None and custom_domain.attach
    bucket = site_bucket_name(account_id, suffix)
    bucket_ref = _ref("site-bucket", "id", "resource_name")
    # A site with its own 404 page shows it; otherwise every unknown path is
    # the app's index, which is how single-page applications route.
    not_found = ({"error_code": 404, "response_code": 404, "response_page_path": "/404.html"} if site.not_found_page
                 else {"error_code": 404, "response_code": 200, "response_page_path": "/index.html"})
    return [*custom_domain_resources(custom_domain),
        _resource("site-bucket", "aws_s3_bucket", {
            # The bucket holds only what DavDeploy published; teardown empties it before deleting it.
            "bucket": bucket, "force_destroy": False, "object_lock_enabled": False,
        }, outputs=[_output("id", "resource_name"), _output("bucket_regional_domain_name", "resource_name")]),
        _resource("site-owner", "aws_s3_bucket_ownership_controls", {
            "bucket": bucket_ref, "rule": [{"object_ownership": "BucketOwnerEnforced"}],
        }),
        _resource("site-block", "aws_s3_bucket_public_access_block", {
            "bucket": bucket_ref, "block_public_acls": True, "block_public_policy": True,
            "ignore_public_acls": True, "restrict_public_buckets": True,
        }),
        _resource("site-encryption", "aws_s3_bucket_server_side_encryption_configuration", {
            "bucket": bucket_ref,
            "rule": [{"apply_server_side_encryption_by_default": [{"sse_algorithm": "AES256"}]}],
        }),
        _resource("site-policy", "aws_s3_bucket_policy", {
            "bucket": bucket_ref, "policy": site_bucket_policy(account_id, bucket),
        }, depends_on=("site-block",)),
        _resource("site-access", "aws_cloudfront_origin_access_control", {
            "name": name, "description": "CloudFront signs every request to the private site bucket.",
            "origin_access_control_origin_type": "s3", "signing_behavior": "always", "signing_protocol": "sigv4",
        }, outputs=[_output("id", "resource_name")]),
        _resource("site", "aws_cloudfront_distribution", {
            "enabled": True, "is_ipv6_enabled": True, "comment": site_comment(site.manifest_digest),
            "default_root_object": "index.html", "price_class": "PriceClass_100", "http_version": "http2and3",
            "wait_for_deployment": True, "retain_on_delete": False,
            "origin": [{
                "origin_id": "site", "domain_name": _ref("site-bucket", "bucket_regional_domain_name", "resource_name"),
                "origin_access_control_id": _ref("site-access", "id", "resource_name"),
                "connection_attempts": 3, "connection_timeout": 10,
            }],
            "default_cache_behavior": [{
                "target_origin_id": "site", "viewer_protocol_policy": "redirect-to-https",
                "allowed_methods": ["GET", "HEAD"], "cached_methods": ["GET", "HEAD"],
                "cache_policy_id": CACHING_OPTIMIZED_POLICY_ID,
                "response_headers_policy_id": SECURITY_HEADERS_POLICY_ID, "compress": True,
            }],
            "custom_error_response": [{**not_found, "error_caching_min_ttl": 10}],
            "restrictions": [{"geo_restriction": [{"restriction_type": "none", "locations": []}]}],
            "viewer_certificate": [viewer_certificate(custom_domain)],
            **({"aliases": [custom_domain.hostname]} if attached else {}),
        }, depends_on=("site-policy", *(("site-certificate-ready",) if attached else ())),
            outputs=[_output("id", "resource_name"), _output("domain_name", "resource_name")]),
    ]


DISTRIBUTION = "aws_cloudfront_distribution"
PUBLISH_RESOURCE = "static_site_publish"


def static_site_digest(proposal: Any) -> str | None:
    """The one approved site a static website proposal publishes, or None without a distribution."""
    distributions = [r for r in proposal.resources if r.resource_type == DISTRIBUTION]
    if not distributions:
        return None
    buckets = [r for r in proposal.resources if r.resource_type == "aws_s3_bucket"]
    digest = comment_digest(distributions[0].arguments.get("comment")) if len(distributions) == 1 else None
    if digest is None or len(buckets) != 1:
        raise ValueError("a static website proposal must hold one distribution naming its site, and one bucket")
    return digest


def static_site_publish_block(proposal: Any) -> dict[str, Any] | None:
    """The trusted step that publishes the approved site once its bucket and distribution exist."""
    digest = static_site_digest(proposal)
    if digest is None:
        return None
    bucket = next(r for r in proposal.resources if r.resource_type == "aws_s3_bucket")
    distribution = next(r for r in proposal.resources if r.resource_type == DISTRIBUTION)
    bucket_ref = f"aws_s3_bucket.{bucket.name}"
    distribution_ref = f"{DISTRIBUTION}.{distribution.name}"
    policies = sorted(f"aws_s3_bucket_policy.{r.name}" for r in proposal.resources
                      if r.resource_type == "aws_s3_bucket_policy")
    return {
        # A new site digest replaces this resource, which publishes the new site.
        "triggers_replace": [digest, f"${{{bucket_ref}.bucket}}", f"${{{distribution_ref}.id}}"],
        "depends_on": sorted({bucket_ref, distribution_ref, *policies}),
        "provisioner": [{"local-exec": {
            "command": (f"{PUBLISH_COMMAND_PREFIX} {SITE_ARCHIVE_FILENAME} ${{{bucket_ref}.bucket}} {digest} "
                        f"${{{distribution_ref}.id}}"),
        }}],
    }
