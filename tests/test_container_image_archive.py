from __future__ import annotations

import gzip
import hashlib
import io
import json
import tarfile
from pathlib import Path

import pytest
from davdeploy.container_image_archive import (
    OCI_CONFIG,
    OCI_MANIFEST,
    ContainerImageArchiveError,
    push_image_archive,
    verify_image_archive,
)

LAYER = "application/vnd.oci.image.layer.v1.tar+gzip"


def _digest(data: bytes) -> str:
    return f"sha256:{hashlib.sha256(data).hexdigest()}"


def _archive(*, platform=None, config=None, extra=(), tamper=False, manifests=1, layer_type=LAYER):
    layer = gzip.compress(b"layer-contents")
    config_bytes = json.dumps(config or {"architecture": "amd64", "os": "linux",
                                         "config": {"ExposedPorts": {"8000/tcp": {}}}}).encode()
    manifest = json.dumps({
        "schemaVersion": 2, "mediaType": OCI_MANIFEST,
        "config": {"mediaType": OCI_CONFIG, "digest": _digest(config_bytes), "size": len(config_bytes)},
        "layers": [{"mediaType": layer_type, "digest": _digest(layer), "size": len(layer)}],
    }).encode()
    descriptor = {"mediaType": OCI_MANIFEST, "digest": _digest(manifest), "size": len(manifest),
                  "platform": platform or {"architecture": "amd64", "os": "linux"}}
    index = json.dumps({"schemaVersion": 2, "mediaType": "application/vnd.oci.image.index.v1+json",
                        "manifests": [descriptor] * manifests}).encode()
    entries = [("oci-layout", b'{"imageLayoutVersion":"1.0.0"}'), ("index.json", index)]
    for blob in (config_bytes, manifest, layer):
        name = f"blobs/sha256/{hashlib.sha256(blob).hexdigest()}"
        entries.append((name, b"tampered" if tamper and blob is layer else blob))
    entries.extend(extra)
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name, data in entries:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue(), _digest(manifest), _digest(layer), _digest(config_bytes)


def test_a_well_formed_single_platform_archive_is_verified():
    data, manifest, layer, config = _archive()
    verified = verify_image_archive(io.BytesIO(data))
    assert verified.manifest_digest == manifest
    assert verified.layer_digests == (layer,)
    assert verified.config_digest == config
    assert verified.archive_sha256 == hashlib.sha256(data).hexdigest()
    assert verified.archive_bytes == len(data)


def test_runtime_capabilities_come_only_from_the_allowlisted_image_label():
    data, *_ = _archive(config={
        "architecture": "amd64", "os": "linux",
        "config": {
            "ExposedPorts": {"8000/tcp": {}},
            "Labels": {"tech.davdeploy.runtime-capabilities": '["polly-synthesize-speech"]'},
        },
    })

    assert verify_image_archive(io.BytesIO(data)).runtime_capabilities == ("polly-synthesize-speech",)


@pytest.mark.parametrize("value", ["not-json", "[]", '["s3-read"]', '["polly-synthesize-speech","polly-synthesize-speech"]'])
def test_unknown_or_malformed_runtime_capabilities_are_refused(value):
    data, *_ = _archive(config={
        "architecture": "amd64", "os": "linux",
        "config": {"ExposedPorts": {"8000/tcp": {}},
                   "Labels": {"tech.davdeploy.runtime-capabilities": value}},
    })

    with pytest.raises(ContainerImageArchiveError, match="runtime-capabilities"):
        verify_image_archive(io.BytesIO(data))


@pytest.mark.parametrize("kwargs", [
    {"tamper": True},
    {"platform": {"architecture": "arm64", "os": "linux"}},
    {"config": {"architecture": "arm64", "os": "linux"}},
    {"manifests": 2},
    {"layer_type": "application/vnd.docker.image.rootfs.foreign.diff.tar.gzip"},
    {"extra": [("../escape", b"x")]},
    {"extra": [("blobs/sha256/notadigest", b"x")]},
])
def test_a_malformed_or_foreign_archive_is_refused(kwargs):
    data, *_ = _archive(**kwargs)
    with pytest.raises(ContainerImageArchiveError):
        verify_image_archive(io.BytesIO(data))


def test_an_oversized_archive_is_refused_while_streaming():
    data, *_ = _archive()
    with pytest.raises(ContainerImageArchiveError, match="size limit"):
        verify_image_archive(io.BytesIO(data), max_bytes=len(data) // 2)


class FakeEcr:
    class exceptions:
        class ImageAlreadyExistsException(Exception):
            pass

    def __init__(self, present=()):
        self.present, self.layers, self.calls = set(present), {}, []

    def batch_check_layer_availability(self, repositoryName, layerDigests):
        return {"layers": [{"layerDigest": d, "layerAvailability": "AVAILABLE"} for d in layerDigests if d in self.present]}

    def initiate_layer_upload(self, repositoryName):
        self.calls.append("initiate")
        upload = f"upload-{len(self.layers)}"
        self.layers[upload] = b""
        return {"uploadId": upload}

    def upload_layer_part(self, repositoryName, uploadId, partFirstByte, partLastByte, layerPartBlob):
        assert partFirstByte == len(self.layers[uploadId])
        assert partLastByte == partFirstByte + len(layerPartBlob) - 1
        self.layers[uploadId] += layerPartBlob

    def complete_layer_upload(self, repositoryName, uploadId, layerDigests):
        stored = _digest(self.layers[uploadId])
        self.present.add(stored)
        return {"layerDigest": stored}

    def put_image(self, repositoryName, imageManifest, imageManifestMediaType, imageDigest):
        assert imageManifestMediaType == OCI_MANIFEST
        return {"image": {"imageId": {"imageDigest": _digest(imageManifest.encode())}}}


def test_push_uploads_missing_blobs_and_keeps_the_manifest_digest(tmp_path: Path):
    data, manifest, layer, config = _archive()
    path = tmp_path / "image.tar"
    path.write_bytes(data)
    ecr = FakeEcr(present={config})
    assert push_image_archive(path, ecr=ecr, repository="repo", expected_manifest_digest=manifest) == manifest
    assert ecr.calls == ["initiate"]
    assert layer in ecr.present


def test_push_refuses_an_archive_that_is_not_the_approved_image(tmp_path: Path):
    data, *_ = _archive()
    path = tmp_path / "image.tar"
    path.write_bytes(data)
    with pytest.raises(ContainerImageArchiveError, match="approved image"):
        push_image_archive(path, ecr=FakeEcr(), repository="repo", expected_manifest_digest="sha256:" + "0" * 64)


def test_the_image_config_names_the_port_and_health_path():
    verified = verify_image_archive(io.BytesIO(_archive()[0]))
    assert (verified.container_port, verified.health_path) == (8000, "/healthz")

    labelled = _archive(config={"architecture": "amd64", "os": "linux", "config": {
        "ExposedPorts": {"3000/tcp": {}}, "Labels": {"tech.davdeploy.health-path": "/status/ready"}}})
    verified = verify_image_archive(io.BytesIO(labelled[0]))
    assert (verified.container_port, verified.health_path) == (3000, "/status/ready")


@pytest.mark.parametrize("runtime", [
    {},
    {"ExposedPorts": {"8000/tcp": {}, "9000/tcp": {}}},
    {"ExposedPorts": {"53/udp": {}}},
    {"ExposedPorts": {"8000/tcp": {}}, "Labels": {"tech.davdeploy.health-path": "healthz; rm -rf /"}},
])
def test_an_image_without_one_tcp_port_or_with_a_bad_health_path_is_refused(runtime):
    archive = _archive(config={"architecture": "amd64", "os": "linux", "config": runtime})
    with pytest.raises(ContainerImageArchiveError):
        verify_image_archive(io.BytesIO(archive[0]))
