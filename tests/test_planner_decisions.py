from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from davdeploy.domain import CloudInventorySnapshot, EnvironmentName, WorkloadSpec
from davdeploy.planner import AwsV1Planner


def spec(**overrides) -> WorkloadSpec:
    baseline = {
        "workload_type": "ai_api",
        "source_repository": "https://github.com/example/workload",
        "data_classification": "internal",
        "average_rps": 2,
        "peak_rps": 10,
        "monthly_budget_usd": 1000,
        "environments": [EnvironmentName.STAGING],
        "confidence": 1,
        "containerized": True,
    }
    baseline.update(overrides)
    return WorkloadSpec(**baseline)


def plan(**overrides):
    return AwsV1Planner().plan(spec(**overrides))


def selected(**overrides):
    return plan(**overrides).selected_candidate_id


def test_tiny_stateless_api_is_not_eks():
    assert selected() == "aws-app-runner"


def test_small_container_api_prefers_managed_application():
    assert selected(peak_rps=20) == "aws-app-runner"


def test_event_driven_processor_prefers_serverless():
    assert (
        selected(workload_type="document_processor", event_driven=True, containerized=False)
        == "aws-lambda-api"
    )


def test_kubernetes_requirement_justifies_eks():
    assert (
        selected(
            requires_kubernetes=True,
            multi_service=True,
            peak_rps=500,
            monthly_budget_usd=1500,
        )
        == "aws-eks-governed"
    )


def test_gpu_requirement_selects_accelerator_profile():
    assert (
        selected(
            requires_gpu=True,
            model_requirements={"allow_managed_model": False},
            peak_rps=100,
            monthly_budget_usd=2000,
        )
        == "aws-gpu-inference"
    )


def test_required_kubernetes_selects_the_eks_profile():
    result = plan(requires_kubernetes=True, monthly_budget_usd=500)
    assert result.profile == "aws-eks-governed"
    assert "EKS Auto Mode" in {component.service for component in result.components}


def test_gpu_on_kubernetes_is_not_offered_until_clusters_run_gpu_nodes():
    with pytest.raises(ValueError, match="run no GPU nodes"):
        plan(requires_gpu=True, requires_kubernetes=True, multi_service=True, peak_rps=100,
             monthly_budget_usd=1500, model_requirements={"allow_managed_model": False})


def test_no_gpu_requirement_does_not_select_gpu_profile():
    assert selected(requires_gpu=False) != "aws-gpu-inference"


def test_existing_approved_resource_is_reused_before_duplicate_creation():
    inventory = CloudInventorySnapshot(
        approved_resources=["ecs_express"], discovered_at=datetime.now(UTC)
    )
    result = AwsV1Planner().plan(spec(), inventory)
    assert result.profile == "aws-app-runner"
    assert result.existing_resources_reused == ["ECS Express Mode"]


def test_hard_budget_rejects_all_profiles_when_no_candidate_fits():
    with pytest.raises(ValueError, match="hard monthly budget"):
        plan(monthly_budget_usd=10)


def test_unapproved_region_is_rejected():
    with pytest.raises(ValueError, match="region is not approved"):
        plan(region_constraints=["ap-south-1"])


def test_cheapest_viable_band_prefers_simpler_candidate():
    result = plan(model_requirements={"allow_managed_model": True}, peak_rps=10)
    assert result.profile == "aws-app-runner"
    assert result.complexity_score == 1


def test_reliability_constraint_rejects_low_complexity_profiles():
    assert (
        selected(
            availability_target="99.99%",
            requires_kubernetes=True,
            multi_service=True,
            peak_rps=500,
            monthly_budget_usd=1500,
        )
        == "aws-eks-governed"
    )


def test_single_cloud_beats_unnecessary_multicloud_complexity():
    result = plan()
    assert result.cloud == "aws"
    assert all(candidate.provider == "aws" for candidate in result.candidates)


def test_kubernetes_requested_for_status_is_not_selected_without_need():
    result = plan()
    assert result.profile != "aws-eks-governed"
    eks = next(
        candidate for candidate in result.candidates if candidate.candidate_id == "aws-eks-governed"
    )
    assert "Kubernetes-specific capability is not required" in eks.rejected_reasons


def test_plan_explains_why_it_selected_the_simplest_viable_option():
    result = plan()
    assert "lowest-complexity" in (result.recommendation_reason or "")
    assert "band.$" not in (result.recommendation_reason or "")
    assert result.candidates


def test_composed_plan_selects_internal_modules_without_customer_service_choices():
    result = plan(
        stateful=True,
        event_driven=True,
        capability_requirements=["identity", "file_storage", "payments", "realtime"],
        environments=[EnvironmentName.PRODUCTION],
    )

    modules = {module.identifier: module for module in result.modules}
    assert {
        "aws-serverless-api",
        "aws-identity",
        "aws-file-storage",
        "aws-relational-data",
        "aws-jobs-events",
        "aws-payments-webhooks",
        "aws-realtime",
        "aws-observability",
        "aws-backup-recovery",
    } <= modules.keys()
    assert modules["aws-serverless-api"].execution_supported is False
    assert modules["aws-relational-data"].execution_supported is False
    assert "aws-identity" in modules["aws-realtime"].depends_on


def test_private_ai_plan_composes_private_and_ai_modules():
    result = plan(
        requires_private_connectivity=True,
        capability_requirements=["ai", "analytics"],
    )

    assert {"aws-ai-retrieval", "aws-data-analytics", "aws-private-connectivity"} <= {
        module.identifier for module in result.modules
    }


def test_universal_modules_have_typed_resource_and_policy_contracts():
    result = plan(capability_requirements=["identity", "file_storage"])
    contracts = {contract.module_id: contract for contract in result.module_contracts}

    assert "aws_cognito_user_pool" in contracts["aws-identity"].resources
    assert "mfa_policy" in contracts["aws-identity"].policy_controls
    assert "aws_s3_bucket" in contracts["aws-file-storage"].resources
    assert "aws_s3_bucket_ownership_controls" in contracts["aws-file-storage"].resources
    assert contracts["aws-file-storage"].destroy_supported is True
    assert {
        "block_public_access",
        "tls_only",
        "versioning",
        "bucket_owner_enforced",
    } <= set(
        contracts["aws-file-storage"].policy_controls
    )
    artifacts_module = (
        Path(__file__).resolve().parents[1]
        / "infrastructure/terraform/modules/artifacts/main.tf"
    ).read_text()
    assert 'resource "aws_s3_bucket_ownership_controls" "this"' in artifacts_module
    assert 'object_ownership = "BucketOwnerEnforced"' in artifacts_module
    assert contracts["aws-managed-application"].destroy_supported is True


def test_composed_core_module_contracts_expose_typed_ports():
    result = plan(
        workload_type="document_processor",
        event_driven=True,
        containerized=False,
        capability_requirements=["file_storage", "nosql_data"],
    )
    contracts = {contract.module_id: contract for contract in result.module_contracts}

    assert {item.name: item.value_type for item in contracts["aws-file-storage"].outputs} == {
        "bucket_name": "resource_name",
        "bucket_arn": "aws_arn",
    }
    assert {item.name: item.value_type for item in contracts["aws-nosql-data"].outputs} == {
        "table_name": "resource_name",
        "table_arn": "aws_arn",
    }
    assert {item.name: item.value_type for item in contracts["aws-jobs-events"].outputs} == {
        "queue_url": "aws_queue_url",
        "queue_arn": "aws_arn",
    }
    assert {item.name: item.value_type for item in contracts["aws-serverless-api"].inputs} == {
        "uploads_bucket_name": "resource_name",
        "table_name": "resource_name",
        "work_queue_url": "aws_queue_url",
        "api_secret_reference": "secret_reference",
    }
    assert contracts["aws-secrets-config"].outputs[0].secret_reference_only is True


def test_data_and_asynchronous_modules_have_safe_contracts():
    result = plan(
        stateful=True,
        event_driven=True,
        capability_requirements=["nosql_data", "payments", "realtime"],
    )
    contracts = {contract.module_id: contract for contract in result.module_contracts}

    assert "aws_rds_cluster" in contracts["aws-relational-data"].resources
    assert "aws_dynamodb_table" in contracts["aws-nosql-data"].resources
    assert "dead_letter_queue" in contracts["aws-jobs-events"].policy_controls
    assert "signature_validation" in contracts["aws-payments-webhooks"].policy_controls


def test_execution_contracts_do_not_claim_unimplemented_module_execution():
    result = plan(capability_requirements=["identity"])
    execution = {entry.module_id: entry for entry in result.module_execution}

    assert execution["aws-managed-application"].execution_state == "PILOT_ELIGIBLE"
    assert execution["aws-identity"].execution_state == "IMPLEMENTATION_REQUIRED"
    assert "exact approved plan digest" in execution["aws-identity"].prerequisites


def test_advanced_modules_have_bounded_ai_data_media_and_streaming_contracts():
    result = plan(capability_requirements=["ai", "search", "analytics", "streaming", "media"])
    contracts = {contract.module_id: contract for contract in result.module_contracts}

    assert "guardrails" in contracts["aws-ai-retrieval"].policy_controls
    assert "aws_opensearch_domain" in contracts["aws-search"].resources
    assert "query_budget" in contracts["aws-data-analytics"].policy_controls
    assert "iterator_age" in contracts["aws-stream-processing"].observation
    assert "signed_delivery" in contracts["aws-media"].policy_controls


def test_specialised_scale_modules_require_explicit_controls():
    result = plan(
        requires_kubernetes=True,
        multi_service=True,
        peak_rps=100,
        monthly_budget_usd=2_000,
        capability_requirements=["private_connectivity"],
    )
    contracts = {contract.module_id: contract for contract in result.module_contracts}
    assert "gitops_review" in contracts["aws-kubernetes-platform"].policy_controls
    assert "private_routing" in contracts["aws-private-connectivity"].policy_controls

    gpu_result = plan(
        requires_gpu=True,
        peak_rps=100,
        monthly_budget_usd=2_000,
        model_requirements={"allow_managed_model": False},
    )
    gpu_contracts = {contract.module_id: contract for contract in gpu_result.module_contracts}
    assert "quota_check" in gpu_contracts["aws-gpu-inference"].policy_controls


def test_plan_exposes_operational_readiness_before_execution():
    result = plan(stateful=True)
    assert result.operational_readiness is not None
    assert result.operational_readiness.quota_evidence_state == "REQUIRED_BEFORE_EXECUTION"
    assert "database point-in-time recovery" in result.operational_readiness.recovery_controls


def test_plan_exposes_commercial_readiness_without_claiming_payment_collection():
    result = plan()
    assert result.commercial_readiness is not None
    assert (
        result.commercial_readiness.entitlement_state
        == "WORKSPACE_SUBSCRIPTION_AND_USAGE_LIMITS_REQUIRED"
    )
    assert "requires a configured provider" in result.commercial_readiness.billing_boundary


@pytest.mark.parametrize("workload_type", ["static_site", "static_website", "Static Website", "static-web-app"])
def test_a_small_static_website_is_static_hosting_however_it_is_worded(workload_type):
    """A 50 USD site was refused: ``static_website`` was not static, and 35 + 50 USD of monitoring exceeded 50."""
    assert selected(
        workload_type=workload_type, containerized=False, data_classification="public",
        average_rps=1, peak_rps=5, monthly_budget_usd=50,
    ) == "aws-s3-cloudfront-static"


def test_a_runtime_workload_is_never_static_hosting():
    from davdeploy.planner import is_static_workload

    assert not is_static_workload("statistics_api") and not is_static_workload(None)
    assert selected(workload_type="web_api", containerized=False, peak_rps=5) != "aws-s3-cloudfront-static"


@pytest.mark.parametrize(
    "workload_type", ["web_frontend", "frontend", "single-page app", "React SPA", "vite_spa", "jamstack_site"]
)
def test_a_browser_only_frontend_is_static_hosting(workload_type):
    """A Vite React SPA was refused at 50 USD: the model called it ``web_frontend``, not ``static_*``."""
    assert selected(
        workload_type=workload_type, containerized=False, data_classification="public",
        average_rps=1, peak_rps=5, monthly_budget_usd=50,
    ) == "aws-s3-cloudfront-static"


@pytest.mark.parametrize("signal", ["containerized", "stateful", "event_driven", "multi_service"])
def test_a_frontend_with_a_runtime_signal_is_not_static_hosting(signal):
    from davdeploy.planner import is_client_frontend_workload

    assert is_client_frontend_workload("web_frontend")
    assert not is_client_frontend_workload("frontend_api") and not is_client_frontend_workload("web_app")
    assert not is_client_frontend_workload("page_server") and not is_client_frontend_workload(None)
    overrides = {"containerized": False, signal: True}
    choice = selected(workload_type="web_frontend", peak_rps=5, monthly_budget_usd=500, **overrides)
    assert choice != "aws-s3-cloudfront-static"


@pytest.mark.parametrize("budget", [1000, 300, 200])
def test_a_request_for_a_virtual_machine_selects_one(budget):
    # A single small instance behind CloudFront fits an ordinary staging budget.
    assert selected(requires_host_control=True, monthly_budget_usd=budget) == "aws-ec2-managed"


@pytest.mark.parametrize(("prompt", "asks"), [
    ("Run my Flask app on a virtual machine I control", True),
    ("Deploy this container to EC2", True),
    ("I need root access on my own server", True),
    ("Host the docs for my llvm toolchain", False),  # "vm" inside a word
    ("A web API for my environment variables", False),
])
def test_the_prompt_names_a_virtual_machine_outright(prompt, asks):
    from davdeploy.intent import asks_for_virtual_machine

    assert asks_for_virtual_machine(prompt) is asks


SELF_HOSTED = {"runtime": "containerized", "self_hosted_model": True, "allow_managed_model": False}


@pytest.mark.parametrize("budget", [1000, 300, 200])
def test_a_self_hosted_cpu_model_selects_cpu_inference(budget):
    assert selected(workload_type="ai_api", model_requirements=SELF_HOSTED, monthly_budget_usd=budget) \
        == "aws-cpu-inference"


def test_an_ordinary_ai_api_is_not_self_hosted():
    assert selected(workload_type="ai_api") != "aws-cpu-inference"


def test_a_self_hosted_model_on_a_virtual_machine_it_asked_for_runs_there():
    assert selected(model_requirements=SELF_HOSTED, requires_host_control=True) == "aws-ec2-managed"


def test_a_self_hosted_gpu_model_is_not_cpu_inference():
    assert selected(model_requirements=SELF_HOSTED, requires_gpu=True, monthly_budget_usd=3000) != "aws-cpu-inference"


@pytest.mark.parametrize(("prompt", "hosted"), [
    ("Self-host a sentence-transformers embedding model behind an API", True),
    ("Serve my own ONNX model on CPU", True),
    ("Run our own fine-tuned model, not a managed endpoint", True),
    ("A chatbot that calls Amazon Bedrock", False),
])
def test_the_prompt_asks_to_self_host_a_model(prompt, hosted):
    from davdeploy.intent import _self_hosted_model

    assert bool(_self_hosted_model(prompt)) is hosted


@pytest.mark.parametrize("budget", [1000, 600])
def test_a_self_hosted_gpu_model_selects_gpu_inference(budget):
    # One g4dn.xlarge with its disk, address, CloudFront and logs is about $390-480 a month,
    # and the planner keeps $50 for monitoring.
    assert selected(workload_type="ai_api", model_requirements=SELF_HOSTED, requires_gpu=True,
                    monthly_budget_usd=budget) == "aws-gpu-inference"


def test_a_gpu_is_not_chosen_without_a_gpu_requirement():
    assert selected(workload_type="ai_api", model_requirements=SELF_HOSTED, monthly_budget_usd=3000) \
        != "aws-gpu-inference"


def test_a_repository_without_index_py_is_not_planned_serverless():
    from davdeploy.domain import NO_LAMBDA_HANDLER_HINT

    serverless = {"workload_type": "document_processor", "event_driven": True, "containerized": False}
    assert selected(**serverless, repository_analysis={"deployment_hints": []}) == "aws-lambda-api"
    result = plan(**serverless, repository_analysis={"deployment_hints": [NO_LAMBDA_HANDLER_HINT]})
    assert result.selected_candidate_id != "aws-lambda-api"
    lambda_candidate = next(item for item in result.candidates if item.candidate_id == "aws-lambda-api")
    assert "the repository has no root index.py handler for a serverless function" in lambda_candidate.rejected_reasons


def test_the_review_lists_every_add_on_the_plan_will_build():
    """The fitness-backend review listed only the app, secrets and monitoring, although the plan
    would build its database, cache, sign-in, uploads and worker queue."""
    result = AwsV1Planner(blueprints_only=True).plan(spec(
        capability_requirements=["relational_data", "cache", "identity", "file_storage", "jobs"]))
    assert result.selected_candidate_id == "aws-app-runner"
    services = {component.service for component in result.components}
    assert {"Aurora PostgreSQL", "ElastiCache Serverless for Valkey", "Amazon Cognito", "Amazon S3",
            "Amazon SQS"} <= services


def test_a_plan_without_add_ons_lists_none():
    services = {component.service for component in plan().components}
    assert not services & {"Aurora PostgreSQL", "Amazon Cognito", "Amazon SQS"}
