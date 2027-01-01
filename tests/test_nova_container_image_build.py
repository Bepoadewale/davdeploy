"""The isolated container image build: its inputs, dispatch and trusted verification."""

from __future__ import annotations

import io

import pytest
from customer_build_fakes import ACCOUNT, REGION, FakeBuildSession
from davdeploy.cloud_execution import CodeBuildCloudExecutionAdapter
from davdeploy.nova_container_image_build import (
    ContainerImageBuildError,
    image_artifact_key,
    image_build_overrides,
    start_image_build,
    verify_built_image,
)
from test_container_image_archive import _archive

DIGEST = "a" * 64
KEY = image_artifact_key("conn-1", "project-1", DIGEST, "run-1")
REPOSITORY = "https://github.com/example/service"
COMMIT = "b" * 40


class FakeS3:
    def __init__(self, data: bytes, versions=("v1",), markers=()):
        self.data, self.versions, self.markers = data, versions, markers
        self.presigned: list[dict] = []

    def generate_presigned_url(self, operation, Params, ExpiresIn):
        self.presigned.append({"operation": operation, **Params, "expires": ExpiresIn})
        return f"https://{Params['Bucket']}.s3.amazonaws.com/{Params['Key']}?X-Amz-Signature=abc"

    def list_object_versions(self, Bucket, Prefix, MaxKeys):
        return {
            "Versions": [{"Key": Prefix, "VersionId": version} for version in self.versions],
            "DeleteMarkers": [{"Key": Prefix} for _ in self.markers],
        }

    def get_object(self, Bucket, Key, VersionId):
        return {"VersionId": VersionId, "ContentLength": len(self.data), "Body": io.BytesIO(self.data)}


def environment(**overrides) -> dict:
    values = {
        "TF_STATE_BUCKET": "state-bucket",
        "DAVDEPLOY_SERVERLESS_ARTIFACT_S3_URI": f"s3://state-bucket/{KEY}",
        "DAVDEPLOY_CUSTOMER_CONNECTION_ID": "conn-1",
        "DAVDEPLOY_CUSTOMER_PROJECT_ID": "project-1",
        "DAVDEPLOY_CUSTOMER_PLAN_DIGEST": DIGEST,
        "DAVDEPLOY_EXECUTION_RUN_ID": "run-1",
        "DAVDEPLOY_CUSTOMER_SOURCE_REPOSITORY": REPOSITORY,
        "DAVDEPLOY_CUSTOMER_SOURCE_COMMIT": COMMIT,
        "DAVDEPLOY_EXECUTION_OPERATION": "build-artifact",
        "DAVDEPLOY_ARTIFACT_KIND": "container-image",
    }
    values.update(overrides)
    return values


def test_the_builder_gets_only_its_source_and_one_upload_url_for_its_own_key():
    s3 = FakeS3(b"")
    overrides = image_build_overrides(s3, bucket="state-bucket", key=KEY, repository=REPOSITORY, commit=COMMIT)

    names = {item["name"] for item in overrides}
    assert names == {"DAVDEPLOY_SOURCE_REPOSITORY", "DAVDEPLOY_SOURCE_COMMIT", "DAVDEPLOY_IMAGE_UPLOAD_URL",
                     "DAVDEPLOY_SOURCE_PROVIDER", "DAVDEPLOY_IMAGE_MAX_BYTES"}
    assert s3.presigned == [{"operation": "put_object", "Bucket": "state-bucket", "Key": KEY, "expires": 7200}]
    assert KEY.endswith(f"/artifacts/{DIGEST}/run-1/image.tar")


def test_a_private_build_receives_only_a_scoped_token_and_requires_it():
    overrides = image_build_overrides(
        FakeS3(b""),
        bucket="state-bucket",
        key=KEY,
        repository=REPOSITORY,
        commit=COMMIT,
        source_provider="github_app",
        source_access_token="short-lived-token",
    )
    token = next(item for item in overrides if item["name"] == "DAVDEPLOY_GITHUB_INSTALLATION_TOKEN")
    assert token["value"] == "short-lived-token"
    assert token["type"] == "PLAINTEXT"
    with pytest.raises(ContainerImageBuildError, match="private GitHub source access"):
        image_build_overrides(
            FakeS3(b""), bucket="state-bucket", key=KEY, repository=REPOSITORY,
            commit=COMMIT, source_provider="github_app",
        )


@pytest.mark.parametrize("repository,commit", [
    ("https://gitlab.com/example/service", COMMIT),
    (REPOSITORY, "main"),
    (REPOSITORY + "/../other", COMMIT),
])
def test_the_builder_refuses_any_other_source(repository, commit):
    with pytest.raises(ContainerImageBuildError):
        image_build_overrides(FakeS3(b""), bucket="b", key=KEY, repository=repository, commit=commit)


def test_a_build_outside_its_run_scope_does_not_start():
    other = image_artifact_key("conn-1", "project-1", DIGEST, "run-2")
    with pytest.raises(ContainerImageBuildError, match="outside its run scope"):
        start_image_build(object(), FakeS3(b""), environment(DAVDEPLOY_SERVERLESS_ARTIFACT_S3_URI=f"s3://state-bucket/{other}"),
                          project="davdeploy-image-build-conn-1")


def _customer_environment(**overrides) -> dict:
    return environment(EXPECTED_AWS_ACCOUNT_ID=ACCOUNT, AWS_REGION="us-east-1", **overrides)


def test_the_executor_builds_a_container_in_the_customers_own_account(monkeypatch):
    session, polls = FakeBuildSession(builder_region=REGION), []
    monkeypatch.setattr("davdeploy.cloud_execution.enqueue_poll",
                        lambda build_id, region: polls.append((build_id, region)) or True)
    monkeypatch.setattr("davdeploy.cloud_execution.boto3.client", lambda name: FakeS3(b""))
    davdeploy_codebuild = object()  # DavDeploy's own CodeBuild must not be used
    adapter = CodeBuildCloudExecutionAdapter(project_name="davdeploy-customer-executor", client=davdeploy_codebuild,
                                             customer_session_factory=lambda env: session)

    build = adapter._start(_customer_environment(),
                           overrides=[{"name": "DAVDEPLOY_CUSTOMER_EXECUTION_ROLE_ARN", "value": "x"}])

    # The stack is in eu-north-1, not the deploy region: the builder is found there.
    assert [item["region"] for item in session.started] == [REGION]
    assert session.started[0]["projectName"] == "davdeploy-image-build-conn-1"
    assert build["arn"].startswith(f"arn:aws:codebuild:{REGION}:{ACCOUNT}:build/davdeploy-image-build-conn-1:")
    assert polls == [("davdeploy-image-build-conn-1:1", REGION)]
    names = {item["name"] for item in session.started[0]["environmentVariablesOverride"]}
    assert "DAVDEPLOY_CUSTOMER_EXECUTION_ROLE_ARN" not in names

    with pytest.raises(ValueError, match="only packaging"):
        adapter._start(_customer_environment(DAVDEPLOY_EXECUTION_OPERATION="plan"), overrides=[])


def test_a_build_whose_status_checks_cannot_be_scheduled_is_stopped(monkeypatch):
    session = FakeBuildSession(builder_region="us-east-1")
    monkeypatch.setattr("davdeploy.cloud_execution.enqueue_poll", lambda build_id, region: False)
    monkeypatch.setattr("davdeploy.cloud_execution.boto3.client", lambda name: FakeS3(b""))
    adapter = CodeBuildCloudExecutionAdapter(project_name="x", client=object(), customer_session_factory=lambda env: session)
    with pytest.raises(ValueError, match="status checks"):
        adapter._start(_customer_environment(), overrides=[])
    assert session.stopped == ["davdeploy-image-build-conn-1:1"]


def test_a_stack_without_a_builder_asks_for_a_stack_update(monkeypatch):
    session = FakeBuildSession(builder_region="nowhere-1")
    monkeypatch.setattr("davdeploy.customer_builds.boto3.Session",
                        lambda: type("S", (), {"get_available_regions": lambda self, name: ["us-east-1", "eu-north-1"]})())
    adapter = CodeBuildCloudExecutionAdapter(project_name="x", client=object(), customer_session_factory=lambda env: session)
    with pytest.raises(ValueError, match="Update the stack"):
        adapter._start(_customer_environment(), overrides=[])
    assert session.started == []


def test_the_uploaded_image_is_verified_and_its_runtime_recorded():
    data, manifest, _layer, _config = _archive()
    receipt = verify_built_image(FakeS3(data), bucket="state-bucket", key=KEY)

    assert receipt["artifact_version_id"] == "v1"
    assert receipt["artifact_size_bytes"] == len(data)
    assert receipt["container_image"] == {"manifest_digest": manifest, "container_port": 8000, "health_path": "/healthz"}


def test_the_build_receipt_carries_only_the_image_verified_runtime_capabilities():
    data, *_ = _archive(config={
        "architecture": "amd64", "os": "linux",
        "config": {"ExposedPorts": {"8000/tcp": {}},
                   "Labels": {"tech.davdeploy.runtime-capabilities": '["polly-synthesize-speech"]'}},
    })

    receipt = verify_built_image(FakeS3(data), bucket="state-bucket", key=KEY)

    assert receipt["container_image"]["runtime_capabilities"] == ["polly-synthesize-speech"]


@pytest.mark.parametrize("s3", [
    FakeS3(_archive()[0], versions=("v1", "v2")),
    FakeS3(_archive()[0], versions=()),
    FakeS3(_archive()[0], markers=("m",)),
    FakeS3(_archive()[0], versions=("null",)),
    FakeS3(_archive(tamper=True)[0]),
    FakeS3(b""),
])
def test_an_ambiguous_replaced_or_malformed_upload_is_refused(s3):
    with pytest.raises(ContainerImageBuildError):
        verify_built_image(s3, bucket="state-bucket", key=KEY)


def test_the_completion_writes_the_result_from_its_own_verification(monkeypatch):
    from types import SimpleNamespace

    from davdeploy.service import _execution_result

    data, manifest, _layer, _config = _archive()
    monkeypatch.setattr("davdeploy.service.boto3.client", lambda name: FakeS3(data))
    run = SimpleNamespace(id="run-1", content_digest=DIGEST)
    result = _execution_result(run, {"execution_environment": environment()}, "s3://state-bucket/ignored.json")

    assert result["phase"] == "artifact-build" and result["status"] == "SUCCEEDED"
    assert result["detail"]["artifact_s3_uri"] == f"s3://state-bucket/{KEY}"
    assert result["detail"]["source_commit"] == COMMIT
    assert result["detail"]["container_image"]["manifest_digest"] == manifest
