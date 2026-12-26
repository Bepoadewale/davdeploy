"""The static website blueprint: one customer site on S3 behind CloudFront.

The site is built from the customer's pinned commit, verified by DavDeploy,
and published during apply into a private bucket in the customer's own
account. CloudFront serves it over HTTPS and is the only reader of the bucket.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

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
