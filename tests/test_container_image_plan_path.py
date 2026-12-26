"""A verified container image, from its build receipt to the approved plan and apply workspace."""

from __future__ import annotations

import io
from dataclasses import replace

import pytest
from davdeploy.generated_plan_artifacts import (
    GeneratedPlanArtifactError,
    generated_plan_manifest_version,
    validate_container_image_evidence,
)
from davdeploy.nova_apply_workspace import NovaApplyWorkspaceError, _restore_container_image
from davdeploy.nova_blueprint_selection import _selection_task, required_blueprint
from davdeploy.nova_source_artifact import (
    ArtifactBuildBinding,
    check_bound_container_image,
    container_image_binding,
    container_image_evidence,
    is_container_receipt,
    read_bound_source_artifact,
    source_artifact_evidence,
)
from test_container_image_archive import _archive
from test_container_web_service_blueprint import context

REVISION_SHA = "d" * 64
DATA, MANIFEST, _LAYER, _CONFIG = _archive()
ARCHIVE_SHA = __import__("hashlib").sha256(DATA).hexdigest()
KEY = f"davdeploy/customer/conn-1/projects/project-1/artifacts/{REVISION_SHA}/run-1/image.tar"


def binding(**overrides) -> ArtifactBuildBinding:
    values = {
        "organization_id": "org-1", "project_id": "project-1", "connection_id": "conn-1",
        "revision_id": "revision-1", "revision_sha256": REVISION_SHA, "run_id": "run-1",
        "repository": "https://github.com/example/service", "source_commit": "c" * 40,
        "bucket": "state-bucket", "bucket_owner": "654654474502", "version_id": "v1",
        "artifact_sha256": ARCHIVE_SHA,
    }
    values.update(overrides)
    return ArtifactBuildBinding(**values)


def receipt(**detail) -> dict:
    values = {
        "artifact_s3_uri": f"s3://state-bucket/{KEY}", "artifact_version_id": "v1",
        "artifact_sha256": ARCHIVE_SHA, "artifact_size_bytes": len(DATA),
        "source_repository": "https://github.com/example/service", "source_commit": "c" * 40,
        "container_image": {"manifest_digest": MANIFEST, "container_port": 8000, "health_path": "/healthz"},
    }
    values.update(detail)
    return {
        "schema_version": "davdeploy.customer_execution_result.v1", "run_id": "run-1",
        "phase": "artifact-build", "status": "SUCCEEDED", "connection_id": "conn-1",
        "project_id": "project-1", "plan_digest": REVISION_SHA, "detail": values,
    }


class FakeS3:
    def __init__(self, data: bytes = DATA, version: str = "v1"):
        self.data, self.version = data, version

    def head_object(self, **request):
        return {"VersionId": self.version, "ContentLength": len(self.data)}

    def get_object(self, **request):
        return {"VersionId": self.version, "ContentLength": len(self.data), "Body": io.BytesIO(self.data)}


def test_an_image_receipt_binds_the_runtime_and_the_exact_archive():
    assert is_container_receipt(receipt())
    image = container_image_binding(binding(), receipt())
    assert (image.manifest_digest, image.container_port, image.health_path) == (MANIFEST, 8000, "/healthz")

    evidence = container_image_evidence(binding(), receipt())
    assert evidence["key"] == KEY and evidence["version_id"] == "v1"
    assert validate_container_image_evidence(evidence, "revision-1", REVISION_SHA, MANIFEST) == evidence
    check_bound_container_image(FakeS3(), binding(), receipt())


@pytest.mark.parametrize("change", [
    {"artifact_s3_uri": "s3://state-bucket/other/image.tar"},
    {"source_commit": "e" * 40},
    {"container_image": {"manifest_digest": MANIFEST, "container_port": 0, "health_path": "/healthz"}},
    {"container_image": {"manifest_digest": MANIFEST, "container_port": 8000, "health_path": "/a/../b"}},
    {"container_image": {"manifest_digest": MANIFEST, "container_port": 8000, "health_path": "/", "x": 1}},
])
def test_an_image_receipt_that_differs_from_its_build_is_refused(change):
    with pytest.raises(ValueError):
        container_image_evidence(binding(), receipt(**change))


def test_an_image_is_never_read_as_a_lambda_artifact():
    with pytest.raises(ValueError, match="not a Lambda source artifact"):
        read_bound_source_artifact(FakeS3(), binding(), receipt())
    with pytest.raises(ValueError, match="not a Lambda source artifact"):
        source_artifact_evidence(binding(), receipt())


def test_a_replaced_image_version_stops_planning():
    with pytest.raises(ValueError, match="no longer matches"):
        check_bound_container_image(FakeS3(version="v2"), binding(), receipt())


def test_the_image_fixes_the_blueprint_and_the_model_is_told_what_it_runs():
    image = container_image_binding(binding(), receipt())
    assert required_blueprint(context(container_image=image)) == "container-web-service-v1"
    assert required_blueprint(replace(context(container_image=image), container_image=None,
                                      required_capabilities=("relational_data",))) == "serverless-api-postgres-async-v1"
    assert "Dockerfile" in _selection_task("container-web-service-v1")


def test_a_container_plan_has_its_own_manifest_version():
    assert generated_plan_manifest_version(has_source_artifact=False, has_untagged_resources=False,
                                           has_remote_state=True, has_pricing=True, has_container_image=True) == 24
    assert generated_plan_manifest_version(has_source_artifact=True, has_untagged_resources=False,
                                           has_remote_state=True, has_pricing=True) == 23


@pytest.mark.parametrize("field,value", [
    ("manifest_digest", "sha256:" + "f" * 64),
    ("revision_sha256", "e" * 64),
    ("key", KEY.replace("run-1", "run-2")),
    ("version_id", "null"),
    ("artifact_size_bytes", 2 * 1024 * 1024 * 1024 + 1),
])
def test_approved_image_evidence_is_bound_to_its_revision_and_plan_digest(field, value):
    evidence = {**container_image_evidence(binding(), receipt()), field: value}
    with pytest.raises(GeneratedPlanArtifactError):
        validate_container_image_evidence(evidence, "revision-1", REVISION_SHA, MANIFEST)


def test_apply_restores_the_exact_approved_archive(tmp_path):
    manifest = {"container_image": container_image_evidence(binding(), receipt())}
    _restore_container_image(FakeS3(), tmp_path, manifest)
    assert (tmp_path / "customer-image.tar").read_bytes() == DATA

    _restore_container_image(FakeS3(), tmp_path / "none", {})


@pytest.mark.parametrize("s3", [FakeS3(_archive(tamper=True)[0]), FakeS3(version="v2")])
def test_apply_refuses_an_archive_that_is_not_the_approved_one(tmp_path, s3):
    manifest = {"container_image": container_image_evidence(binding(), receipt())}
    with pytest.raises(Exception) as error:
        _restore_container_image(s3, tmp_path, manifest)
    assert isinstance(error.value, NovaApplyWorkspaceError | ValueError)
    assert not (tmp_path / "customer-image.tar").exists()


def test_only_an_image_receipt_binds_a_container_image_into_the_plan_context():
    from davdeploy.service import _bound_container_image

    document = {"binding": binding().__dict__, "receipt": receipt()}
    assert _bound_container_image(document).manifest_digest == MANIFEST
    assert _bound_container_image(None) is None
    assert _bound_container_image({"binding": {}, "receipt": {"detail": {}}}) is None
