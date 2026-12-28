"""A failed apply tells the customer what failed and what they can do about it."""

from __future__ import annotations

import base64
import hashlib
import io
import json
from types import SimpleNamespace

import pytest
from davdeploy import nova_apply_codebuild as worker
from davdeploy.nova_apply_dispatch import NovaApplyDispatchError, NovaExactPlanApplyDispatcher
from davdeploy.nova_apply_failures import apply_failure_view
from davdeploy.service import ProductService

RUN_ID = "9c48edf8-70e9-4c82-b586-0dcefdbb762b"
BUILD_ID = "fixed-apply:dffbec13-4781-4a17-ab4a-1963b39d8a46"
BUILD_ARN = f"arn:aws:codebuild:us-east-1:111111111111:build/{BUILD_ID}"
KMS = "arn:aws:kms:us-east-1:111111111111:key/00000000-0000-0000-0000-000000000000"


class _Bucket:
    def __init__(self):
        self.objects: dict[str, bytes] = {}

    def put_object(self, **kwargs):
        assert kwargs["IfNoneMatch"] == "*" and kwargs["SSEKMSKeyId"] == KMS
        self.objects[kwargs["Key"]] = kwargs["Body"]
        checksum = base64.b64encode(hashlib.sha256(kwargs["Body"]).digest()).decode("ascii")
        return {"VersionId": "v1", "ChecksumSHA256": checksum}

    def get_object(self, **kwargs):
        return {"Body": io.BytesIO(self.objects[kwargs["Key"]])}


def _dispatcher(bucket):
    return NovaExactPlanApplyDispatcher(
        project_name="fixed-apply", codebuild_client=object(), s3_client=bucket,
        artifact_bucket="plans", expected_bucket_owner="111111111111", kms_key_arn=KMS,
    )


def test_a_failed_build_leaves_its_diagnostics_for_the_control_plane():
    bucket = _Bucket()
    lines = ("EC2 RunInstances 400 VcpuLimitExceeded", "Failed to save state")
    worker._record_failure(bucket, SimpleNamespace(run_id=RUN_ID), BUILD_ARN, lines,
                           bucket="plans", owner="111111111111", kms_key=KMS)
    key = f"plans/nova-generated/apply-builds/{BUILD_ARN}/result.json"
    assert json.loads(bucket.objects[key]) == {
        "contract": "davdeploy.nova-apply-failure.v1", "run_id": RUN_ID, "codebuild_build_id": BUILD_ID,
        "diagnostics": list(lines),
    }
    assert _dispatcher(bucket).read_failure(RUN_ID, BUILD_ID, BUILD_ARN) == lines


@pytest.mark.parametrize("change", [
    {"run_id": "00000000-0000-0000-0000-000000000000"},
    {"codebuild_build_id": "fixed-apply:other"},
    {"contract": "davdeploy.nova-apply-result.v1"},
    {"diagnostics": ["EC2 RunInstances 400 arn:aws:iam::111111111111:role/secret"]},
    {"diagnostics": ["a message that could echo customer data"]},
    {"diagnostics": ["Terraform aws_lb.edge waiting for (davdeploy-secret)"]},
    {"diagnostics": ["EC2 RunInstances 400 VcpuLimitExceeded"] * 9},
    {"extra": "field"},
])
def test_only_an_exact_fixed_vocabulary_failure_record_is_read(change):
    bucket = _Bucket()
    document = {"contract": "davdeploy.nova-apply-failure.v1", "run_id": RUN_ID, "codebuild_build_id": BUILD_ID,
                "diagnostics": ["EC2 RunInstances 400 VcpuLimitExceeded"], **change}
    bucket.objects[f"plans/nova-generated/apply-builds/{BUILD_ARN}/result.json"] = json.dumps(document).encode()
    assert _dispatcher(bucket).read_failure(RUN_ID, BUILD_ID, BUILD_ARN) == ()


def test_a_missing_failure_record_reads_as_none():
    assert _dispatcher(_Bucket()).read_failure(RUN_ID, BUILD_ID, BUILD_ARN) == ()
    with pytest.raises(NovaApplyDispatchError):
        _dispatcher(_Bucket()).read_failure(RUN_ID, BUILD_ID, "arn:aws:codebuild:us-east-1:1:build/x")


def test_the_reconciler_never_fails_on_a_failure_record():
    build = SimpleNamespace(run_id=RUN_ID, build_id=BUILD_ID, build_arn=BUILD_ARN)

    class Broken:
        def read_failure(self, *_args):
            raise NovaApplyDispatchError("Nova apply CodeBuild ARN is invalid")

    assert ProductService._apply_failure_diagnostics(Broken(), build) == ()
    assert ProductService._apply_failure_diagnostics(object(), build) == ()
    bucket = _Bucket()
    worker._record_failure(bucket, SimpleNamespace(run_id=RUN_ID), BUILD_ARN, ("EKS CreateCluster 403 AccessDeniedException",),
                           bucket="plans", owner="111111111111", kms_key=KMS)
    assert ProductService._apply_failure_diagnostics(_dispatcher(bucket), build) == (
        "EKS CreateCluster 403 AccessDeniedException",)


def test_known_codes_name_what_the_customer_can_do():
    view = apply_failure_view({"failure_diagnostics": [
        "EC2 RunInstances 400 VcpuLimitExceeded", "EC2 RunInstances 400 VcpuLimitExceeded",
        "EKS CreateCluster 403 AccessDeniedException", "S3 PutObject 500 unknown",
    ]})
    assert [item["code"] for item in view["failure_guidance"]] == ["VcpuLimitExceeded", "AccessDeniedException"]
    assert view["failure_guidance"][0]["category"] == "ACCOUNT_QUOTA"
    assert "Service Quotas" in view["failure_guidance"][0]["action"]
    assert view["failure_diagnostics"][-1] == "S3 PutObject 500 unknown"
    assert apply_failure_view({"codebuild_status": "FAILED"}) == {}
    assert apply_failure_view(None) == {}


def test_reconciling_a_failed_build_shows_the_customer_its_guidance(monkeypatch):
    from datetime import UTC, datetime

    from davdeploy.models import GeneratedPlanApplyRun
    from davdeploy.nova_apply_dispatch import NovaApplyBuild
    from test_generated_plan_review import make_submitted_revision
    from test_nova_plan_runs import _apply_history_run, service_with_dispatcher
    from test_product import founder

    service, db, _, _ = service_with_dispatcher()
    project, _, revision = make_submitted_revision(service)
    run = _apply_history_run(project_id=project.id, revision_id=revision.id,
                             organization_id=founder().organization_id, requester_subject=founder().subject,
                             created_at=datetime.now(UTC), index=21)
    run.state, run.error_code, run.result_metadata = "BUILD_STARTED", None, None
    db.add(run)
    db.commit()
    build_id = f"private-apply-project:{run.runner_run_id}"
    build_arn = f"arn:aws:codebuild:us-east-1:111111111111:build/{build_id}"

    class FailedBuild:
        project_name = "private-apply-project"

        def describe_build(self, _build_id):
            return NovaApplyBuild(build_id=build_id, project_name="private-apply-project", status="FAILED",
                                  run_id=run.runner_run_id, build_arn=build_arn)

        def read_failure(self, run_id, requested_build_id, requested_build_arn):
            assert (run_id, requested_build_id, requested_build_arn) == (run.runner_run_id, build_id, build_arn)
            return ("EC2 RunInstances 400 VcpuLimitExceeded",)

    monkeypatch.setenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_PROJECT", "private-apply-project")
    service.nova_apply_dispatcher = FailedBuild()
    assert service.reconcile_generated_plan_apply_build(build_arn) is True
    db.expire_all()
    stored = db.get(GeneratedPlanApplyRun, run.id)
    assert stored.error_code == "APPLY_BUILD_FAILED"
    assert stored.result_metadata["failure_diagnostics"] == ["EC2 RunInstances 400 VcpuLimitExceeded"]
    view = service.generated_plan_apply_run_detail(founder(), run.id)
    assert view["failure_guidance"][0]["code"] == "VcpuLimitExceeded"


def test_terraform_block_lines_are_accepted_by_the_reader():
    bucket = _Bucket()
    lines = ("Terraform terraform_data.container_image_push local-exec provisioner error",
             "Terraform waiting for ECS Express Gateway Service")
    worker._record_failure(bucket, SimpleNamespace(run_id=RUN_ID), BUILD_ARN, lines,
                           bucket="plans", owner="111111111111", kms_key=KMS)
    assert _dispatcher(bucket).read_failure(RUN_ID, BUILD_ID, BUILD_ARN) == lines


def test_a_health_check_failure_names_the_path_the_port_and_the_fix():
    view = apply_failure_view({"failure_diagnostics": [
        "ECS service tasks failed health checks path=/healthz port=8080 codes=404",
        "Terraform aws_ecs_express_gateway_service.service creating ECS",
    ]})
    [guidance] = view["failure_guidance"]
    assert guidance["code"] == "APP_HEALTH_CHECK_FAILED"
    assert "GET /healthz on port 8080" in guidance["action"] and "HTTP 404" in guidance["action"]
    assert "davdeploy set-health-path" in guidance["action"]


def test_a_service_that_never_became_healthy_still_says_what_to_check():
    [guidance] = apply_failure_view({"failure_diagnostics": [
        "Terraform aws_ecs_express_gateway_service.service creating ECS"]})["failure_guidance"]
    assert guidance["code"] == "APP_NOT_HEALTHY" and "/healthz" in guidance["action"]
    [start] = apply_failure_view({"failure_diagnostics": ["ECS service tasks failed to start"]})["failure_guidance"]
    assert start["code"] == "APP_FAILED_TO_START"


@pytest.mark.parametrize("line", [
    "ECS service tasks failed health checks path=/healthz port=8080 codes=404",
    "ECS service tasks failed health checks path=unknown port=unknown container",
    "ECS service tasks failed to start",
])
def test_the_control_plane_reads_the_service_facts(line):
    bucket = _Bucket()
    worker._record_failure(bucket, SimpleNamespace(run_id=RUN_ID), BUILD_ARN, (line,),
                           bucket="plans", owner="111111111111", kms_key=KMS)
    assert _dispatcher(bucket).read_failure(RUN_ID, BUILD_ID, BUILD_ARN) == (line,)


def test_the_run_summary_says_why_it_failed():
    run = SimpleNamespace(
        id="r", project_id="p", revision_id="v", source_plan_run_id="s", artifact_id="a", state="RECONCILIATION_REQUIRED",
        created_at=None, started_at=None, finished_at=None, error_code="APPLY_BUILD_FAILED",
        result_metadata={"failure_diagnostics": ["ECS service tasks failed to start"]},
    )
    payload = ProductService._generated_plan_apply_run_payload(run, "Plan", 1)
    assert payload["error_summary"].startswith("Your app's container stopped before it could serve")
