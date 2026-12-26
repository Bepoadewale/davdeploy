"""Verify and publish one static website archive.

The archive comes from an untrusted customer build. Every entry is checked
(regular files only, safe relative paths, bounded counts and sizes) and hashed
before its manifest digest is trusted. Publishing verifies the archive again
against the approved digest, uploads exactly its files to the site bucket and
removes anything else, so the bucket serves the approved site and nothing more.
"""

from __future__ import annotations

import hashlib
import json
import re
import tarfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any

MAX_SITE_ARCHIVE_BYTES = 250 * 1024 * 1024
MAX_SITE_FILES = 10_000
MAX_SITE_FILE_BYTES = 50 * 1024 * 1024
INDEX_DOCUMENT = "index.html"
NOT_FOUND_DOCUMENT = "404.html"
_PATH_RE = re.compile(r"[A-Za-z0-9._~@+=,()\[\]!$&' -]+(?:/[A-Za-z0-9._~@+=,()\[\]!$&' -]+)*\Z")
_DIGEST_RE = re.compile(r"sha256:[a-f0-9]{64}\Z")
# Types the browser must not guess; anything unknown is served as bytes.
_CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8", ".htm": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8", ".json": "application/json",
    ".map": "application/json", ".webmanifest": "application/manifest+json",
    ".txt": "text/plain; charset=utf-8", ".xml": "application/xml", ".svg": "image/svg+xml",
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
    ".webp": "image/webp", ".avif": "image/avif", ".ico": "image/x-icon",
    ".woff": "font/woff", ".woff2": "font/woff2", ".ttf": "font/ttf", ".otf": "font/otf",
    ".wasm": "application/wasm", ".pdf": "application/pdf", ".mp4": "video/mp4", ".webm": "video/webm",
    ".mp3": "audio/mpeg",
}


class StaticSiteArchiveError(ValueError):
    """The site archive is malformed, oversized or does not match its digest."""


@dataclass(frozen=True)
class SiteFile:
    path: str
    sha256: str
    size: int


@dataclass(frozen=True)
class VerifiedStaticSite:
    manifest_digest: str
    archive_sha256: str
    archive_bytes: int
    files: tuple[SiteFile, ...]
    index_sha256: str
    has_not_found_page: bool

    @property
    def site_bytes(self) -> int:
        return sum(item.size for item in self.files)


def _fail(message: str) -> StaticSiteArchiveError:
    return StaticSiteArchiveError(message)


class _HashingReader:
    """Count and hash the raw archive bytes while tarfile streams through them."""

    def __init__(self, stream: IO[bytes], limit: int) -> None:
        self._stream, self._limit = stream, limit
        self.sha256, self.count = hashlib.sha256(), 0

    def read(self, size: int = -1) -> bytes:
        data = self._stream.read(size)
        self.count += len(data)
        if self.count > self._limit:
            raise _fail("site archive exceeds the size limit")
        self.sha256.update(data)
        return data


def site_path(name: str) -> str:
    """A safe object key, relative to the site root, or an error."""
    path = name.removeprefix("./")
    parts = path.split("/")
    if (not path or len(path) > 512 or not _PATH_RE.fullmatch(path)
            or any(part in {".", ".."} or part.startswith(".") and part != ".well-known" for part in parts)):
        raise _fail("site archive contains an unsafe path")
    return path


def _members(archive: tarfile.TarFile) -> Iterator[tuple[str, tarfile.TarInfo]]:
    seen: set[str] = set()
    for member in archive:
        if member.isdir():
            continue
        if not member.isfile():
            raise _fail("site archive may hold only regular files")
        path = site_path(member.name)
        if path in seen:
            raise _fail("site archive contains a duplicate file")
        if member.size > MAX_SITE_FILE_BYTES:
            raise _fail("a site file exceeds the size limit")
        seen.add(path)
        if len(seen) > MAX_SITE_FILES:
            raise _fail("site archive holds too many files")
        yield path, member


def manifest_digest(files: tuple[SiteFile, ...] | list[SiteFile]) -> str:
    """The site's identity: every path, digest and size, in path order."""
    document = [[item.path, item.sha256, item.size] for item in sorted(files, key=lambda item: item.path)]
    encoded = json.dumps(document, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def _hash(handle: IO[bytes]) -> tuple[str, int]:
    digest, size = hashlib.sha256(), 0
    while chunk := handle.read(1024 * 1024):
        digest.update(chunk)
        size += len(chunk)
    return digest.hexdigest(), size


def verify_site_archive(stream: IO[bytes], *, max_bytes: int = MAX_SITE_ARCHIVE_BYTES) -> VerifiedStaticSite:
    """Stream the archive once, hashing every file, then check it is a servable site."""
    reader = _HashingReader(stream, max_bytes)
    files: list[SiteFile] = []
    try:
        with tarfile.open(fileobj=reader, mode="r|") as archive:  # type: ignore[call-overload]
            for path, member in _members(archive):
                handle = archive.extractfile(member)
                if handle is None:
                    raise _fail("site archive file could not be read")
                sha256, size = _hash(handle)
                if size != member.size:
                    raise _fail("site archive file is truncated")
                files.append(SiteFile(path, sha256, size))
            while reader.read(1024 * 1024):
                pass  # trailing padding still counts toward the archive digest
    except tarfile.TarError:
        raise _fail("site archive is not a valid tar archive") from None
    index = next((item for item in files if item.path == INDEX_DOCUMENT), None)
    if index is None:
        raise _fail("site archive has no index.html at its root")
    return VerifiedStaticSite(
        manifest_digest=manifest_digest(files),
        archive_sha256=reader.sha256.hexdigest(),
        archive_bytes=reader.count,
        files=tuple(sorted(files, key=lambda item: item.path)),
        index_sha256=index.sha256,
        has_not_found_page=any(item.path == NOT_FOUND_DOCUMENT for item in files),
    )


def content_type(path: str) -> str:
    suffix = Path(path).suffix.lower()
    return _CONTENT_TYPES.get(suffix) or "application/octet-stream"


def cache_control(path: str) -> str:
    """Pages revalidate on every visit; other files may be cached briefly."""
    return "no-cache" if path.endswith((".html", ".htm")) else "public, max-age=300"


def _bucket_keys(s3: Any, bucket: str) -> set[str]:
    keys: set[str] = set()
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket):
        keys.update(str(item["Key"]) for item in page.get("Contents") or [])
    return keys


def publish_site_archive(
    path: Path, *, s3: Any, bucket: str, expected_manifest_digest: str,
    cloudfront: Any = None, distribution_id: str | None = None,
) -> VerifiedStaticSite:
    """Verify the staged archive, upload exactly its files and remove all others."""
    if not _DIGEST_RE.fullmatch(expected_manifest_digest or ""):
        raise _fail("approved site digest is invalid")
    with path.open("rb") as handle:
        site = verify_site_archive(handle)
    if site.manifest_digest != expected_manifest_digest:
        raise _fail("staged site does not match the approved digest")
    wanted = {item.path: item for item in site.files}
    with tarfile.open(path, mode="r:") as archive:
        for member in archive:
            if not member.isfile():
                continue
            key = site_path(member.name)
            handle = archive.extractfile(member)
            body = handle.read() if handle is not None else b""
            if hashlib.sha256(body).hexdigest() != wanted[key].sha256:
                raise _fail("staged site changed while it was published")
            s3.put_object(Bucket=bucket, Key=key, Body=body, ContentType=content_type(key),
                          CacheControl=cache_control(key))
    for stale in sorted(_bucket_keys(s3, bucket) - set(wanted)):
        s3.delete_object(Bucket=bucket, Key=stale)
    if cloudfront is not None and distribution_id:
        cloudfront.create_invalidation(DistributionId=distribution_id, InvalidationBatch={
            "Paths": {"Quantity": 1, "Items": ["/*"]}, "CallerReference": site.manifest_digest,
        })
    return site


def main(argv: list[str]) -> int:
    """Entry point for the plan's site-publish step: archive, bucket, digest, distribution."""
    import boto3
    from botocore.config import Config

    archive, bucket, digest, distribution_id = argv
    config = Config(retries={"max_attempts": 8, "mode": "adaptive"})
    publish_site_archive(
        Path(archive), s3=boto3.client("s3", config=config), bucket=bucket, expected_manifest_digest=digest,
        cloudfront=boto3.client("cloudfront", config=config), distribution_id=distribution_id,
    )
    return 0


if __name__ == "__main__":
    import sys

    raise SystemExit(main(sys.argv[1:]))
