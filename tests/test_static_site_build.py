"""The static website: archive verification, publishing, the isolated builder and its receipt."""

from __future__ import annotations

import hashlib
import io
import tarfile
from pathlib import Path

import pytest
from customer_build_fakes import ACCOUNT, FakeBuildSession
from davdeploy.cloud_execution import CodeBuildCloudExecutionAdapter
from davdeploy.nova_source_artifact import (
    ArtifactBuildBinding,
    check_bound_static_site,
    is_static_site_receipt,
    read_bound_source_artifact,
    source_artifact_evidence,
    static_site_binding,
)
from davdeploy.nova_static_site_blueprint import StaticSiteBinding, is_static_site_revision
from davdeploy.nova_static_site_build import (
    StaticSiteBuildError,
    site_artifact_key,
    site_build_overrides,
    start_site_build,
    verify_built_site,
)
from davdeploy.static_site_archive import (
    StaticSiteArchiveError,
    cache_control,
    content_type,
    publish_site_archive,
    verify_site_archive,
)

DIGEST = "a" * 64
KEY = site_artifact_key("conn-1", "project-1", DIGEST, "run-1")
REPOSITORY = "https://github.com/example/site"
COMMIT = "b" * 40
SITE = {"index.html": b"<h1>hello</h1>", "assets/app.js": b"console.log(1)", "404.html": b"missing"}


def _archive(files=None, *, extra=None) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.GNU_FORMAT) as archive:
        for name, data in (SITE if files is None else files).items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
        if extra is not None:
            extra(archive)
    return buffer.getvalue()


def test_a_site_archive_is_hashed_file_by_file():
    site = verify_site_archive(io.BytesIO(_archive()))

    assert [item.path for item in site.files] == ["404.html", "assets/app.js", "index.html"]
    assert site.index_sha256 == hashlib.sha256(SITE["index.html"]).hexdigest()
    assert site.has_not_found_page and site.site_bytes == sum(map(len, SITE.values()))
    assert site.manifest_digest.startswith("sha256:")
    # The identity is the files, not the tar framing.
    reordered = verify_site_archive(io.BytesIO(_archive(dict(reversed(list(SITE.items()))))))
    assert reordered.manifest_digest == site.manifest_digest


def _symlink(archive):
    info = tarfile.TarInfo("link.html")
    info.type, info.linkname = tarfile.SYMTYPE, "/etc/passwd"
    archive.addfile(info)


@pytest.mark.parametrize("data", [
    _archive({"about.html": b"x"}),  # no index.html at the root
    _archive({"index.html": b"x", "../escape.html": b"x"}),
    _archive({"index.html": b"x", "/abs.html": b"x"}),
    _archive({"index.html": b"x", ".env": b"SECRET=1"}),
    _archive({"index.html": b"x", "a/.git/config": b"x"}),
    _archive({"index.html": b"x"}, extra=_symlink),
    _archive({"index.html": b"x", "./index.html": b"y"}),
    b"not a tar archive" * 64,
])
def test_an_unsafe_or_unservable_archive_is_refused(data):
    with pytest.raises(StaticSiteArchiveError):
        verify_site_archive(io.BytesIO(data))


def test_well_known_files_are_kept():
    site = verify_site_archive(io.BytesIO(_archive({"index.html": b"x", ".well-known/security.txt": b"x"})))
    assert ".well-known/security.txt" in {item.path for item in site.files}


def test_an_archive_over_its_limit_is_refused():
    with pytest.raises(StaticSiteArchiveError, match="size limit"):
        verify_site_archive(io.BytesIO(_archive()), max_bytes=1024)


class FakeBucket:
    def __init__(self, existing=()):
        self.objects = {key: {"Body": b"old"} for key in existing}
        self.deleted: list[str] = []

    def put_object(self, **request):
        self.objects[request["Key"]] = request

    def delete_object(self, Bucket, Key):
        self.deleted.append(Key)
        self.objects.pop(Key, None)

    def get_paginator(self, name):
        bucket = self

        class Paginator:
            def paginate(self, Bucket):
                return [{"Contents": [{"Key": key} for key in sorted(bucket.objects)]}]

        return Paginator()


def test_publishing_uploads_exactly_the_approved_files_and_removes_the_rest(tmp_path: Path):
    path = tmp_path / "customer-site.tar"
    path.write_bytes(_archive())
    digest = verify_site_archive(io.BytesIO(path.read_bytes())).manifest_digest
    bucket, invalidations = FakeBucket(existing=("old.html", "index.html")), []

    class FakeCloudFront:
        def create_invalidation(self, **request):
            invalidations.append(request)

    publish_site_archive(path, s3=bucket, bucket="site", expected_manifest_digest=digest,
                         cloudfront=FakeCloudFront(), distribution_id="E123")

    assert set(bucket.objects) == set(SITE)
    assert bucket.deleted == ["old.html"]
    assert bucket.objects["index.html"]["ContentType"] == "text/html; charset=utf-8"
    assert bucket.objects["index.html"]["CacheControl"] == "no-cache"
    assert bucket.objects["assets/app.js"]["ContentType"] == "text/javascript; charset=utf-8"
    assert invalidations[0]["DistributionId"] == "E123"
    assert invalidations[0]["InvalidationBatch"]["Paths"]["Items"] == ["/*"]


def test_publishing_refuses_a_site_other_than_the_approved_one(tmp_path: Path):
    path = tmp_path / "customer-site.tar"
    path.write_bytes(_archive())
    bucket = FakeBucket()
    with pytest.raises(StaticSiteArchiveError, match="approved digest"):
        publish_site_archive(path, s3=bucket, bucket="site", expected_manifest_digest="sha256:" + "0" * 64)
    assert bucket.objects == {}


def test_content_types_and_caching_are_fixed_by_extension():
    assert content_type("a/b.CSS") == "text/css; charset=utf-8"
    assert content_type("data.bin") == "application/octet-stream"
    assert cache_control("docs/index.htm") == "no-cache"
    assert cache_control("logo.svg") == "public, max-age=300"


class FakeS3:
    def __init__(self, data: bytes, versions=("v1",)):
        self.data, self.versions = data, versions
        self.presigned: list[dict] = []

    def generate_presigned_url(self, operation, Params, ExpiresIn):
        self.presigned.append({"operation": operation, **Params, "expires": ExpiresIn})
        return f"https://{Params['Bucket']}.s3.amazonaws.com/{Params['Key']}?X-Amz-Signature=abc"

    def list_object_versions(self, Bucket, Prefix, MaxKeys):
        return {"Versions": [{"Key": Prefix, "VersionId": version} for version in self.versions]}

    def get_object(self, Bucket, Key, VersionId):
        return {"VersionId": VersionId, "ContentLength": len(self.data), "Body": io.BytesIO(self.data)}

    def head_object(self, Bucket, Key, VersionId, ExpectedBucketOwner):
        self.headed = Key
        return {"VersionId": VersionId, "ContentLength": len(self.data)}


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
        "DAVDEPLOY_ARTIFACT_KIND": "static-site",
    }
    values.update(overrides)
    return values


def test_the_site_builder_gets_only_its_source_and_one_upload_url():
    s3 = FakeS3(b"")
    overrides = site_build_overrides(s3, bucket="state-bucket", key=KEY, repository=REPOSITORY, commit=COMMIT)

    assert {item["name"] for item in overrides} == {
        "DAVDEPLOY_SOURCE_REPOSITORY", "DAVDEPLOY_SOURCE_COMMIT", "DAVDEPLOY_SOURCE_PROVIDER",
        "DAVDEPLOY_SITE_UPLOAD_URL", "DAVDEPLOY_SITE_MAX_BYTES",
    }
    assert s3.presigned == [{"operation": "put_object", "Bucket": "state-bucket", "Key": KEY, "expires": 7200}]
    assert KEY.endswith(f"/artifacts/{DIGEST}/run-1/site.tar")
    with pytest.raises(StaticSiteBuildError):
        site_build_overrides(s3, bucket="b", key=KEY, repository="https://gitlab.com/x/y", commit=COMMIT)


def test_a_private_site_build_requires_and_scopes_its_short_lived_token():
    overrides = site_build_overrides(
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
    with pytest.raises(StaticSiteBuildError, match="private GitHub source access"):
        site_build_overrides(
            FakeS3(b""), bucket="state-bucket", key=KEY, repository=REPOSITORY,
            commit=COMMIT, source_provider="github_app",
        )


def test_the_executor_builds_a_site_in_the_customers_own_account(monkeypatch):
    session, polls = FakeBuildSession(builder_region="us-east-1"), []
    monkeypatch.setattr("davdeploy.cloud_execution.enqueue_poll",
                        lambda build_id, region: polls.append((build_id, region)) or True)
    monkeypatch.setattr("davdeploy.cloud_execution.boto3.client", lambda name: FakeS3(b""))
    adapter = CodeBuildCloudExecutionAdapter(project_name="davdeploy-customer-executor", client=object(),
                                             customer_session_factory=lambda env: session)
    environment_ = environment(EXPECTED_AWS_ACCOUNT_ID=ACCOUNT, AWS_REGION="us-east-1")
    adapter._start(environment_, overrides=[{"name": "DAVDEPLOY_CUSTOMER_EXECUTION_ROLE_ARN", "value": "x"}])

    assert session.started[0]["projectName"] == "davdeploy-site-build-conn-1"
    assert session.started[0]["region"] == "us-east-1"
    assert polls == [("davdeploy-site-build-conn-1:1", "us-east-1")]
    assert "DAVDEPLOY_CUSTOMER_EXECUTION_ROLE_ARN" not in {i["name"] for i in session.started[0]["environmentVariablesOverride"]}
    with pytest.raises(ValueError, match="only packaging"):
        adapter._start({**environment_, "DAVDEPLOY_EXECUTION_OPERATION": "plan"}, overrides=[])
    other = site_artifact_key("conn-1", "project-1", DIGEST, "run-2")
    with pytest.raises(StaticSiteBuildError, match="outside its run scope"):
        start_site_build(object(), FakeS3(b""), environment(DAVDEPLOY_SERVERLESS_ARTIFACT_S3_URI=f"s3://state-bucket/{other}"),
                         project="davdeploy-site-build-conn-1")


def test_the_uploaded_site_is_verified_and_its_identity_recorded():
    data = _archive()
    receipt = verify_built_site(FakeS3(data), bucket="state-bucket", key=KEY)

    assert receipt["artifact_size_bytes"] == len(data)
    assert receipt["artifact_sha256"] == hashlib.sha256(data).hexdigest()
    assert receipt["static_site"]["file_count"] == 3 and receipt["static_site"]["not_found_page"] is True
    with pytest.raises(StaticSiteBuildError):
        verify_built_site(FakeS3(data, versions=("v1", "v2")), bucket="state-bucket", key=KEY)
    with pytest.raises(StaticSiteBuildError):
        verify_built_site(FakeS3(_archive({"page.html": b"x"})), bucket="state-bucket", key=KEY)


def test_the_completion_writes_a_site_result_from_its_own_verification(monkeypatch):
    from types import SimpleNamespace

    from davdeploy.service import _execution_result

    data = _archive()
    monkeypatch.setattr("davdeploy.service.boto3.client", lambda name: FakeS3(data))
    result = _execution_result(SimpleNamespace(id="run-1", content_digest=DIGEST),
                               {"execution_environment": environment()}, "s3://state-bucket/ignored.json")

    assert result["status"] == "SUCCEEDED" and result["detail"]["source_commit"] == COMMIT
    assert result["detail"]["artifact_s3_uri"] == f"s3://state-bucket/{KEY}"
    assert set(result["detail"]["static_site"]) == {"manifest_digest", "file_count", "site_bytes", "index_sha256",
                                                    "not_found_page"}


def _binding_and_receipt(data: bytes):
    detail = verify_built_site(FakeS3(data), bucket="state-bucket", key=KEY)
    binding = ArtifactBuildBinding(
        organization_id="org-1", project_id="project-1", connection_id="conn-1", revision_id="rev-1",
        revision_sha256=DIGEST, run_id="run-1", repository=REPOSITORY, source_commit=COMMIT,
        bucket="state-bucket", bucket_owner="123456789012", version_id="v1", artifact_sha256=detail["artifact_sha256"],
    )
    receipt = {
        "schema_version": "davdeploy.customer_execution_result.v1", "run_id": "run-1", "status": "SUCCEEDED",
        "phase": "artifact-build", "plan_digest": DIGEST, "connection_id": "conn-1", "project_id": "project-1",
        "detail": {**detail, "source_repository": REPOSITORY, "source_commit": COMMIT},
    }
    return binding, receipt


def test_a_site_receipt_binds_its_site_and_is_never_a_lambda_package():
    data = _archive()
    binding, receipt = _binding_and_receipt(data)

    assert is_static_site_receipt(receipt)
    site = static_site_binding(binding, receipt)
    assert isinstance(site, StaticSiteBinding) and site.file_count == 3
    s3 = FakeS3(data)
    check_bound_static_site(s3, binding, receipt)
    assert s3.headed == KEY
    for reader in (lambda: read_bound_source_artifact(s3, binding, receipt),
                   lambda: source_artifact_evidence(binding, receipt)):
        with pytest.raises(ValueError, match="static site is not a Lambda"):
            reader()
    tampered = {**receipt, "detail": {**receipt["detail"], "static_site": {**receipt["detail"]["static_site"],
                                                                           "file_count": 0}}}
    with pytest.raises(ValueError):
        static_site_binding(binding, tampered)


def test_a_static_profile_is_a_static_site_revision():
    assert is_static_site_revision({"summary": {"selected_profile": "aws-s3-cloudfront-static"}})
    assert not is_static_site_revision({"summary": {"selected_profile": "aws-lambda-api"}})
