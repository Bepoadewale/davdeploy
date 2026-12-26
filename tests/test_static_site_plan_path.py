"""A verified static site, from its build receipt to the approved plan and apply workspace."""

from __future__ import annotations

import hashlib
import io
from dataclasses import replace

import pytest
from davdeploy.generated_plan_artifacts import (
    GeneratedPlanArtifactError,
    generated_plan_manifest_version,
    validate_static_site_evidence,
)
from davdeploy.generated_plan_static_site_policy import publishes_static_site
from davdeploy.nova_apply_contract import NovaApplyContractError, _validate_manifest_static_site
from davdeploy.nova_apply_workspace import NovaApplyWorkspaceError, _restore_static_site
from davdeploy.nova_blueprint_selection import _selection_task, required_blueprint
from davdeploy.nova_source_artifact import (
    ArtifactBuildBinding,
    check_bound_static_site,
    read_bound_source_artifact,
    static_site_binding,
    static_site_evidence,
)
from davdeploy.static_site_archive import verify_site_archive
from test_static_site_build import _archive
from test_static_website_blueprint import context, proposal

REVISION_SHA = "d" * 64
DATA = _archive()
VERIFIED = verify_site_archive(io.BytesIO(DATA))
ARCHIVE_SHA = hashlib.sha256(DATA).hexdigest()
KEY = f"davdeploy/customer/conn-1/projects/project-1/artifacts/{REVISION_SHA}/run-1/site.tar"


def binding(**overrides) -> ArtifactBuildBinding:
    values = {
        "organization_id": "org-1", "project_id": "project-1", "connection_id": "conn-1",
        "revision_id": "revision-1", "revision_sha256": REVISION_SHA, "run_id": "run-1",
        "repository": "https://github.com/example/site", "source_commit": "c" * 40,
        "bucket": "state-bucket", "bucket_owner": "654654474502", "version_id": "v1",
        "artifact_sha256": ARCHIVE_SHA,
    }
    values.update(overrides)
    return ArtifactBuildBinding(**values)


def receipt(**detail) -> dict:
    values = {
        "artifact_s3_uri": f"s3://state-bucket/{KEY}", "artifact_version_id": "v1",
        "artifact_sha256": ARCHIVE_SHA, "artifact_size_bytes": len(DATA),
        "source_repository": "https://github.com/example/site", "source_commit": "c" * 40,
        "static_site": {
            "manifest_digest": VERIFIED.manifest_digest, "file_count": len(VERIFIED.files),
            "site_bytes": VERIFIED.site_bytes, "index_sha256": VERIFIED.index_sha256,
            "not_found_page": VERIFIED.has_not_found_page,
        },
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


def test_a_site_receipt_binds_the_exact_archive_and_its_index():
    evidence = static_site_evidence(binding(), receipt())

    assert evidence["key"] == KEY and evidence["index_sha256"] == VERIFIED.index_sha256
    assert validate_static_site_evidence(evidence, "revision-1", REVISION_SHA, VERIFIED.manifest_digest) == evidence
    check_bound_static_site(FakeS3(), binding(), receipt())
    with pytest.raises(ValueError, match="no longer matches"):
        check_bound_static_site(FakeS3(version="v2"), binding(), receipt())
    with pytest.raises(ValueError, match="not a Lambda source artifact"):
        read_bound_source_artifact(FakeS3(), binding(), receipt())


@pytest.mark.parametrize("field,value", [
    ("manifest_digest", "sha256:" + "f" * 64),
    ("index_sha256", "f" * 63),
    ("revision_sha256", "e" * 64),
    ("key", KEY.replace("site.tar", "image.tar")),
    ("version_id", "null"),
    ("artifact_size_bytes", 251 * 1024 * 1024),
])
def test_approved_site_evidence_is_bound_to_its_revision_and_plan_digest(field, value):
    evidence = {**static_site_evidence(binding(), receipt()), field: value}
    with pytest.raises(GeneratedPlanArtifactError):
        validate_static_site_evidence(evidence, "revision-1", REVISION_SHA, VERIFIED.manifest_digest)


def test_the_site_fixes_the_blueprint_and_the_model_is_told_what_it_serves():
    site = static_site_binding(binding(), receipt())
    assert required_blueprint(context(static_site=site)) == "static-website-v1"
    assert required_blueprint(replace(context(static_site=site), static_site=None,
                                      required_capabilities=("relational_data",))) == "serverless-api-postgres-async-v1"
    assert "CloudFront" in _selection_task("static-website-v1")


def test_a_static_site_plan_has_its_own_manifest_version_and_apply_requires_its_evidence():
    assert generated_plan_manifest_version(has_source_artifact=False, has_untagged_resources=True,
                                           has_remote_state=True, has_pricing=True, has_static_site=True) == 25
    evidence = static_site_evidence(binding(), receipt())
    digests = {"customer_revision_sha256": REVISION_SHA}
    _validate_manifest_static_site({"manifest_version": 25, "static_site": evidence}, "revision-1", digests)
    _validate_manifest_static_site({"manifest_version": 24}, "revision-1", digests)
    for manifest in ({"manifest_version": 25}, {"manifest_version": 24, "static_site": evidence},
                     {"manifest_version": 25, "static_site": {**evidence, "version_id": ""}}):
        with pytest.raises(NovaApplyContractError):
            _validate_manifest_static_site(manifest, "revision-1", digests)


def test_only_the_blueprints_own_distribution_carries_a_publish():
    value = proposal()
    assert publishes_static_site(value)
    other = value.model_copy(update={"resources": [
        item if item.resource_type != "aws_cloudfront_distribution"
        else item.model_copy(update={"arguments": {**item.arguments, "comment": "a plain CDN"}})
        for item in value.resources
    ]})
    assert not publishes_static_site(other)


def test_apply_restores_the_exact_approved_site(tmp_path):
    _restore_static_site(FakeS3(), tmp_path, {"static_site": static_site_evidence(binding(), receipt())})
    assert (tmp_path / "customer-site.tar").read_bytes() == DATA

    _restore_static_site(FakeS3(), tmp_path / "none", {})


@pytest.mark.parametrize("s3", [
    FakeS3(_archive({"index.html": b"<h1>changed</h1>"})), FakeS3(version="v2"),
])
def test_apply_refuses_a_site_that_is_not_the_approved_one(tmp_path, s3):
    with pytest.raises(NovaApplyWorkspaceError):
        _restore_static_site(s3, tmp_path, {"static_site": static_site_evidence(binding(), receipt())})
    assert not (tmp_path / "customer-site.tar").exists()


def test_only_a_site_receipt_binds_a_site_into_the_plan_context():
    from davdeploy.service import _bound_static_site

    document = {"binding": binding().__dict__, "receipt": receipt()}
    assert _bound_static_site(document).manifest_digest == VERIFIED.manifest_digest
    assert _bound_static_site(None) is None
    assert _bound_static_site({"binding": {}, "receipt": {"detail": {}}}) is None


def test_a_site_plan_without_its_archive_evidence_is_not_an_artifact():
    from types import SimpleNamespace

    from davdeploy.generated_plan_artifacts import _validated_static_site_for_proposal
    from davdeploy.nova_static_site_blueprint import static_site_digest

    value = proposal()
    evidence = {**static_site_evidence(binding(), receipt()), "manifest_digest": static_site_digest(value)}
    assert _validated_static_site_for_proposal(
        value, SimpleNamespace(static_site=evidence), "revision-1", REVISION_SHA) == evidence
    with pytest.raises(GeneratedPlanArtifactError, match="incomplete"):
        _validated_static_site_for_proposal(value, SimpleNamespace(static_site=None), "revision-1", REVISION_SHA)
