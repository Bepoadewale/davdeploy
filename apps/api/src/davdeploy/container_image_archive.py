"""Verify and push one single-platform OCI image archive.

The archive comes from an untrusted customer build. Every entry, size and
digest is checked before its manifest digest is trusted, and the push uploads
the verified manifest bytes unchanged, so the customer's registry records the
exact digest the approved plan names.
"""

from __future__ import annotations

import hashlib
import json
import re
import tarfile
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any

# Room for a self-hosted CPU model: a runtime such as PyTorch and its weights.
MAX_IMAGE_ARCHIVE_BYTES = 2 * 1024 * 1024 * 1024
MAX_IMAGE_LAYERS = 64
_MAX_METADATA_BYTES = 256 * 1024
_BLOB_RE = re.compile(r"blobs/sha256/([a-f0-9]{64})\Z")
DIGEST_RE = re.compile(r"sha256:[a-f0-9]{64}\Z")
OCI_INDEX = "application/vnd.oci.image.index.v1+json"
OCI_MANIFEST = "application/vnd.oci.image.manifest.v1+json"
OCI_CONFIG = "application/vnd.oci.image.config.v1+json"
LAYER_MEDIA_TYPES = frozenset({
    "application/vnd.oci.image.layer.v1.tar",
    "application/vnd.oci.image.layer.v1.tar+gzip",
    "application/vnd.oci.image.layer.v1.tar+zstd",
})
# A customer names the health path with this label; otherwise DavDeploy probes /healthz.
HEALTH_PATH_LABEL = "tech.davdeploy.health-path"
DEFAULT_HEALTH_PATH = "/healthz"
_HEALTH_PATH_RE = re.compile(r"/[A-Za-z0-9._~/-]{0,127}\Z")
# A JSON array naming the command a background worker runs from the same image.
WORKER_COMMAND_LABEL = "tech.davdeploy.worker-command"
RUNTIME_CAPABILITIES_LABEL = "tech.davdeploy.runtime-capabilities"
RUNTIME_CAPABILITIES = frozenset({"polly-synthesize-speech"})
MAX_WORKER_COMMAND_ARGS = 16
_WORKER_ARG_RE = re.compile(r"[\x20-\x7e]{1,256}\Z")
_UPLOAD_PART_BYTES = 8 * 1024 * 1024
_UPLOAD_ATTEMPTS = 4


class ContainerImageArchiveError(ValueError):
    """The image archive is malformed, oversized or does not match its digests."""


@dataclass(frozen=True)
class VerifiedContainerImage:
    manifest_digest: str
    config_digest: str
    layer_digests: tuple[str, ...]
    archive_sha256: str
    archive_bytes: int
    image_bytes: int
    # What the service runs on, read from the image config.
    container_port: int
    health_path: str
    # The worker's command, when the image names one.
    worker_command: tuple[str, ...] | None = None
    # AWS actions the verified image asks its task role to use.
    runtime_capabilities: tuple[str, ...] = ()


def valid_worker_command(value: object) -> bool:
    """A short list of printable arguments, with no Terraform or shell interpolation markers."""
    return (isinstance(value, (list, tuple)) and 0 < len(value) <= MAX_WORKER_COMMAND_ARGS
            and all(isinstance(item, str) and _WORKER_ARG_RE.fullmatch(item) and "${" not in item
                    and "%{" not in item for item in value))


def _fail(message: str) -> ContainerImageArchiveError:
    return ContainerImageArchiveError(message)


def _json(data: bytes, what: str) -> dict[str, Any]:
    try:
        value = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise _fail(f"image {what} is not valid JSON") from None
    if not isinstance(value, dict):
        raise _fail(f"image {what} is not a JSON object")
    return value


def _descriptor(value: Any, media_types: frozenset[str] | set[str], what: str) -> tuple[str, int]:
    if (not isinstance(value, dict) or value.get("mediaType") not in media_types
            or not isinstance(value.get("digest"), str) or not DIGEST_RE.fullmatch(value["digest"])
            or not isinstance(value.get("size"), int) or isinstance(value.get("size"), bool)
            or value["size"] < 0):
        raise _fail(f"image {what} descriptor is invalid")
    return value["digest"], value["size"]


class _HashingReader:
    """Count and hash the raw archive bytes while tarfile streams through them."""

    def __init__(self, stream: IO[bytes], limit: int) -> None:
        self._stream, self._limit = stream, limit
        self.sha256, self.count = hashlib.sha256(), 0

    def read(self, size: int = -1) -> bytes:
        data = self._stream.read(size)
        self.count += len(data)
        if self.count > self._limit:
            raise _fail("image archive exceeds the size limit")
        self.sha256.update(data)
        return data


def _members(archive: tarfile.TarFile) -> Iterator[tuple[str, tarfile.TarInfo]]:
    seen: set[str] = set()
    for member in archive:
        name = member.name.removeprefix("./")
        if member.isdir() and name.rstrip("/") in {"", "blobs", "blobs/sha256"}:
            continue
        if not member.isfile() or name in seen:
            raise _fail("image archive contains an unsupported or duplicate entry")
        if name not in {"oci-layout", "index.json"} and not _BLOB_RE.fullmatch(name):
            raise _fail("image archive contains an unexpected entry")
        seen.add(name)
        yield name, member


@dataclass
class _ArchiveScan:
    blobs: dict[str, int]
    small: dict[str, bytes]
    layout: bytes | None = None
    index: bytes | None = None


def _hash_blob(handle: IO[bytes], name: str) -> tuple[str, bytes | None]:
    digest, kept = hashlib.sha256(), bytearray()
    while chunk := handle.read(1024 * 1024):
        digest.update(chunk)
        if len(kept) <= _MAX_METADATA_BYTES:
            kept.extend(chunk)
    match = _BLOB_RE.fullmatch(name)
    if match is None or digest.hexdigest() != match[1]:
        raise _fail("image archive blob does not match its digest")
    return f"sha256:{match[1]}", bytes(kept) if len(kept) <= _MAX_METADATA_BYTES else None


def _scan_archive(reader: _HashingReader) -> _ArchiveScan:
    scan = _ArchiveScan(blobs={}, small={})
    try:
        with tarfile.open(fileobj=reader, mode="r|") as archive:  # type: ignore[arg-type]
            for name, member in _members(archive):
                handle = archive.extractfile(member)
                if handle is None:
                    raise _fail("image archive entry is unreadable")
                if name in {"oci-layout", "index.json"}:
                    data = handle.read(_MAX_METADATA_BYTES + 1)
                    if len(data) > _MAX_METADATA_BYTES:
                        raise _fail("image archive metadata is too large")
                    if name == "oci-layout":
                        scan.layout = data
                    else:
                        scan.index = data
                    continue
                digest, kept = _hash_blob(handle, name)
                scan.blobs[digest] = member.size
                if kept is not None:
                    scan.small[digest] = kept
            # Drain the end-of-archive padding into the archive hash.
            while reader.read(1024 * 1024):
                pass
    except tarfile.TarError:
        raise _fail("image archive is not a valid tar archive") from None
    return scan


def _image_manifest(scan: _ArchiveScan) -> tuple[str, dict[str, Any]]:
    if scan.layout is None or scan.index is None:
        raise _fail("image archive is missing its OCI layout or index")
    if _json(scan.layout, "layout").get("imageLayoutVersion") != "1.0.0":
        raise _fail("image archive layout version is unsupported")
    index_document = _json(scan.index, "index")
    manifests = index_document.get("manifests")
    if index_document.get("schemaVersion") != 2 or not isinstance(manifests, list) or len(manifests) != 1:
        raise _fail("image archive must hold exactly one image manifest")
    manifest_digest, manifest_size = _descriptor(manifests[0], {OCI_MANIFEST}, "manifest")
    platform = manifests[0].get("platform")
    if platform is not None and platform != {"architecture": "amd64", "os": "linux"}:
        raise _fail("image must be built for linux/amd64")
    manifest_bytes = scan.small.get(manifest_digest)
    if manifest_bytes is None or len(manifest_bytes) != manifest_size:
        raise _fail("image manifest is missing or has the wrong size")
    manifest = _json(manifest_bytes, "manifest")
    if manifest.get("schemaVersion") != 2 or manifest.get("mediaType") != OCI_MANIFEST:
        raise _fail("image manifest is not an OCI image manifest")
    return manifest_digest, manifest


def _worker_command(labels: dict[str, Any]) -> tuple[str, ...] | None:
    raw = labels.get(WORKER_COMMAND_LABEL)
    if raw is None:
        return None
    try:
        command = json.loads(raw) if isinstance(raw, str) else None
    except ValueError:
        command = None
    if not valid_worker_command(command):
        raise _fail("image worker-command label must be a JSON array of 1 to 16 printable arguments")
    return tuple(command)


def _runtime_capabilities(labels: dict[str, Any]) -> tuple[str, ...]:
    raw = labels.get(RUNTIME_CAPABILITIES_LABEL)
    if raw is None:
        return ()
    try:
        values = json.loads(raw) if isinstance(raw, str) else None
    except ValueError:
        values = None
    if (not isinstance(values, list) or not values or len(values) > len(RUNTIME_CAPABILITIES)
            or any(not isinstance(item, str) or item not in RUNTIME_CAPABILITIES for item in values)
            or len(set(values)) != len(values)):
        raise _fail("image runtime-capabilities label must be a JSON array of unique supported capabilities")
    return tuple(sorted(values))


def _runtime_settings(config: dict[str, Any]) -> tuple[int, str]:
    """The one TCP port the image exposes and the path its health check probes."""
    runtime = config.get("config") if isinstance(config.get("config"), dict) else {}
    ports = runtime.get("ExposedPorts")
    names = list(ports) if isinstance(ports, dict) else []
    match = re.fullmatch(r"([0-9]{1,5})/tcp", names[0]) if len(names) == 1 else None
    if match is None or not 1 <= int(match[1]) <= 65535:
        raise _fail("image must EXPOSE exactly one TCP port")
    labels = runtime.get("Labels") if isinstance(runtime.get("Labels"), dict) else {}
    path = labels.get(HEALTH_PATH_LABEL, DEFAULT_HEALTH_PATH)
    if not isinstance(path, str) or not _HEALTH_PATH_RE.fullmatch(path):
        raise _fail("image health-path label is invalid")
    return int(match[1]), path


def verify_image_archive(stream: IO[bytes], *, max_bytes: int = MAX_IMAGE_ARCHIVE_BYTES) -> VerifiedContainerImage:
    """Stream the archive once, hashing every blob, then check the one image it holds."""
    reader = _HashingReader(stream, max_bytes)
    scan = _scan_archive(reader)
    manifest_digest, manifest = _image_manifest(scan)
    config_digest, config_size = _descriptor(manifest.get("config"), {OCI_CONFIG}, "config")
    layers = manifest.get("layers")
    if not isinstance(layers, list) or not 0 < len(layers) <= MAX_IMAGE_LAYERS:
        raise _fail("image layer count is unsupported")
    layer_descriptors = [_descriptor(layer, LAYER_MEDIA_TYPES, "layer") for layer in layers]
    for digest, size in ((config_digest, config_size), *layer_descriptors):
        if scan.blobs.get(digest) != size:
            raise _fail("image archive is missing a blob or a blob has the wrong size")
    config_bytes = scan.small.get(config_digest)
    config = _json(config_bytes, "config") if config_bytes is not None else {}
    if config.get("architecture") != "amd64" or config.get("os") != "linux":
        raise _fail("image must be built for linux/amd64")
    port, health_path = _runtime_settings(config)
    runtime = config.get("config") if isinstance(config.get("config"), dict) else {}
    labels = runtime.get("Labels") if isinstance(runtime.get("Labels"), dict) else {}
    worker_command = _worker_command(labels)
    runtime_capabilities = _runtime_capabilities(labels)
    return VerifiedContainerImage(
        manifest_digest=manifest_digest,
        config_digest=config_digest,
        layer_digests=tuple(digest for digest, _size in layer_descriptors),
        archive_sha256=reader.sha256.hexdigest(),
        archive_bytes=reader.count,
        image_bytes=config_size + sum(size for _digest, size in layer_descriptors),
        container_port=port,
        health_path=health_path,
        worker_command=worker_command,
        runtime_capabilities=runtime_capabilities,
    )


def _blob(archive: tarfile.TarFile, digest: str) -> bytes:
    try:
        handle = archive.extractfile(f"blobs/sha256/{digest.removeprefix('sha256:')}")
    except KeyError:
        handle = None
    data = handle.read() if handle is not None else b""
    if f"sha256:{hashlib.sha256(data).hexdigest()}" != digest:
        raise _fail("image archive blob does not match its digest")
    return data


def _upload_blob(archive: tarfile.TarFile, digest: str, ecr: Any, repository: str, upload_id: str) -> None:
    """Stream one blob in parts (a model layer can be over a gigabyte), then check its digest
    before the upload is completed: a mismatched layer is never stored."""
    try:
        handle = archive.extractfile(f"blobs/sha256/{digest.removeprefix('sha256:')}")
    except KeyError:
        handle = None
    if handle is None:
        raise _fail("image archive blob does not match its digest")
    hasher, start = hashlib.sha256(), 0
    while part := handle.read(_UPLOAD_PART_BYTES):
        hasher.update(part)
        _upload_part(ecr, repository, upload_id, start, part)
        start += len(part)
    if f"sha256:{hasher.hexdigest()}" != digest:
        raise _fail("image archive blob does not match its digest")


def _upload_part(ecr: Any, repository: str, upload_id: str, start: int, part: bytes) -> None:
    """Retry one part: a dropped connection must not fail the whole apply."""
    for attempt in range(_UPLOAD_ATTEMPTS):
        try:
            ecr.upload_layer_part(repositoryName=repository, uploadId=upload_id, partFirstByte=start,
                                  partLastByte=start + len(part) - 1, layerPartBlob=part)
            return
        except Exception as error:
            if attempt == _UPLOAD_ATTEMPTS - 1 or not _retryable(error):
                raise


def _retryable(error: Exception) -> bool:
    from botocore.exceptions import ClientError, HTTPClientError
    from botocore.exceptions import ConnectionError as BotoConnectionError

    if isinstance(error, (BotoConnectionError, HTTPClientError)):
        return True
    return isinstance(error, ClientError) and error.response.get("Error", {}).get("Code") in {
        "ThrottlingException", "ServiceUnavailableException", "InternalServerError",
    }


def push_image_archive(path: Path, *, ecr: Any, repository: str, expected_manifest_digest: str) -> str:
    """Upload the verified image to one ECR repository through the layer APIs."""
    with path.open("rb") as stream:
        verified = verify_image_archive(stream)
    if verified.manifest_digest != expected_manifest_digest:
        raise _fail("image archive is not the approved image")
    with tarfile.open(path) as archive:
        manifest_bytes = _blob(archive, verified.manifest_digest)
        blobs = [verified.config_digest, *verified.layer_digests]
        present = ecr.batch_check_layer_availability(repositoryName=repository, layerDigests=blobs)
        available = {item.get("layerDigest") for item in present.get("layers", [])
                     if item.get("layerAvailability") == "AVAILABLE"}
        for digest in dict.fromkeys(blobs):
            if digest in available:
                continue
            upload_id = ecr.initiate_layer_upload(repositoryName=repository)["uploadId"]
            _upload_blob(archive, digest, ecr, repository, upload_id)
            completed = ecr.complete_layer_upload(repositoryName=repository, uploadId=upload_id,
                                                  layerDigests=[digest])
            if completed.get("layerDigest") != digest:
                raise _fail("the registry stored a layer under a different digest")
    try:
        stored = ecr.put_image(repositoryName=repository, imageManifest=manifest_bytes.decode("utf-8"),
                               imageManifestMediaType=OCI_MANIFEST,
                               imageDigest=verified.manifest_digest)["image"]["imageId"]["imageDigest"]
    except ecr.exceptions.ImageAlreadyExistsException:
        stored = verified.manifest_digest
    if stored != verified.manifest_digest:
        raise _fail("the registry stored the image under a different digest")
    return stored


_LAUNCH_TEMPLATE_ID = re.compile(r"lt-[0-9a-f]{8,17}")
# EC2 authorizes a launch from a template by the template's tags, which become
# visible to authorization a little after the template is created.
LAUNCH_SETTLE_SECONDS, LAUNCH_SETTLE_INTERVAL = 180, 5


def wait_until_launch_is_authorized(
    ec2: Any, template_id: str, *, sleep: Any = time.sleep, monotonic: Any = time.monotonic,
) -> bool:
    """Dry-run a launch from the template until EC2 authorizes it; True once it does."""
    if _LAUNCH_TEMPLATE_ID.fullmatch(template_id) is None:
        raise _fail("the launch template ID is invalid")
    deadline = monotonic() + LAUNCH_SETTLE_SECONDS
    while True:
        try:
            ec2.run_instances(DryRun=True, MinCount=1, MaxCount=1,
                              LaunchTemplate={"LaunchTemplateId": template_id, "Version": "$Latest"})
        except Exception as error:  # noqa: BLE001 - botocore ClientError carries the code
            code = str(getattr(error, "response", {}).get("Error", {}).get("Code", ""))
            if code == "DryRunOperation":
                return True
            if code not in {"UnauthorizedOperation", "Client.UnauthorizedOperation"} or monotonic() >= deadline:
                return False  # The real launch reports anything else.
        sleep(LAUNCH_SETTLE_INTERVAL)


def main(argv: list[str]) -> int:
    """Entry point for the plan's image-push step: archive, repository, digest[, launch template ID]."""
    import boto3
    from botocore.config import Config

    archive, repository, digest, *template = argv
    if len(template) > 1:
        raise _fail("the image push takes at most one launch template")
    ecr = boto3.client("ecr", config=Config(retries={"max_attempts": 8, "mode": "adaptive"}))
    push_image_archive(Path(archive), ecr=ecr, repository=repository, expected_manifest_digest=digest)
    if template:
        # The virtual machine launches from its template right after this step.
        wait_until_launch_is_authorized(boto3.client("ec2"), template[0])
    return 0


if __name__ == "__main__":
    import sys

    raise SystemExit(main(sys.argv[1:]))
