"""The AWS regions DavDeploy's blueprints deploy to, and the per-region facts they need.

Adding a region means adding it to each table here, then certifying each blueprint in it.
"""

from __future__ import annotations

SUPPORTED_REGIONS = ("us-east-1", "eu-west-1")

# CloudFront accepts an ACM certificate only from us-east-1. A blueprint in another region
# requests its certificate there, through a second, aliased provider.
CLOUDFRONT_CERTIFICATE_REGION = "us-east-1"
CERTIFICATE_PROVIDER_ALIAS = "cloudfront_certificates"
CERTIFICATE_RESOURCE_TYPES = ("aws_acm_certificate", "aws_acm_certificate_validation")

# The AWS-managed prefix list com.amazonaws.global.cloudfront.origin-facing, whose ID differs per region.
# A load balancer or instance that only CloudFront may reach allows exactly this list.
CLOUDFRONT_ORIGIN_PREFIX_LISTS = {"us-east-1": "pl-3b927c52", "eu-west-1": "pl-4fa04526"}

# The AWS Price List names a usage type with a regional prefix: "EU-" in eu-west-1. In us-east-1
# most usage types have none, but a few (for example the Aurora Data API and Valkey) carry "USE1-".
_USAGE_TYPE_PREFIXES = {"eu-west-1": "EU-"}


def require_supported(region: str, blueprint: str) -> None:
    if region not in SUPPORTED_REGIONS:
        raise ValueError(f"the {blueprint} blueprint supports {' and '.join(SUPPORTED_REGIONS)}; not {region}")


def regional_usage_type(region: str, usage_type: str) -> str:
    """The Price List usage type in ``region``, given its us-east-1 name."""
    if region == "us-east-1":
        return usage_type
    if region not in _USAGE_TYPE_PREFIXES:
        raise ValueError(f"AWS prices are not mapped for {region}")
    return _USAGE_TYPE_PREFIXES[region] + usage_type.removeprefix("USE1-")
