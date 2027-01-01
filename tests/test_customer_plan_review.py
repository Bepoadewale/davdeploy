from __future__ import annotations

import pytest
from davdeploy.contracts import EvidenceKind, EvidenceRef, ModelResponse, ModelUsage
from davdeploy.domain import (
    InfrastructurePlanDecision,
    InfrastructurePlanState,
    LifecycleState,
)
from davdeploy.integrations import DesiredStatePullRequest
from davdeploy.models import (
    DesiredStatePublication,
    Environment,
    ExecutionJob,
    GitHubAppInstallationState,
    Project,
    RepositoryConnection,
    UsageRecord,
)
from davdeploy.terraform_generation import (
    NovaTerraformGenerationFailed,
    NovaTerraformGenerator,
)
from sqlalchemy import select
from test_product import complete_prompt, founder, make_service, operator


def test_verified_repository_commit_keeps_reviewed_pin_except_trusted_push_path():
    service, _ = make_service()
    analysis = {"source_commit": "a" * 40}

    with pytest.raises(ValueError, match="differs from the approved repository analysis"):
        service._verified_repository_commit(
            analysis,
            "https://github.com/example/app",
            "main",
            "b" * 40,
        )

    assert (
        service._verified_repository_commit(
            analysis,
            "https://github.com/example/app",
            "main",
            "b" * 40,
            allow_new_commit=True,
        )
        == "b" * 40
    )


def test_product_service_allows_five_bounded_nova_semantic_attempts():
    service, _ = make_service()

    assert service.terraform_generator.max_semantic_attempts == 5
    assert service.terraform_generator.total_timeout_seconds == 120


class LivePublishingGitHubFixture:
    def installations(self):
        return [type("Installation", (), {"id": "live-installation"})()]

    def publish_reviewed_desired_state(self, installation_id, repository, path, content):
        assert installation_id == "live-installation"
        assert repository == "https://github.com/example/review-dry-run"
        assert path.startswith("davdeploy/")
        assert "approved_digest" in content
        return DesiredStatePullRequest(
            pull_request_url="https://github.com/example/review-dry-run/pull/42",
            branch="davdeploy/desired-state-live",
            required_checks=("davdeploy/desired-state-review",),
            status="EXECUTED_GITHUB_PR_CREATED",
        )


class StaticTerraformGateway:
    provider = "bedrock"

    def complete(self, request, document):
        raise AssertionError("structured output is required")

    def generate_structured(self, request, document, output_schema=None):
        return ModelResponse(
            request=request,
            output={
                "contract_version": "1.1",
                "source_revision": document["trusted_generation_context"]["source_revision"],
                "context_digest": document["trusted_generation_context"]["context_digest"],
                "resources": [
                    {
                        "resource_id": "workload",
                        "resource_type": "aws_eks_cluster",
                        "name": "workload",
                        "arguments": {
                            "name": "customer-workload",
                            "role_arn": "arn:aws:iam::123456789012:role/test",
                            "tags": {"ManagedBy": "davdeploy"},
                        },
                        "rationale": "The approved architecture requires Kubernetes scheduling.",
                    }
                ],
                "requirements": {
                    "region": document["trusted_generation_context"]["region"]
                },
                "assumptions": ["Reviewed inputs provide the IAM role ARN."],
                "limitations": ["Plan-only generated graph."],
            },
            usage=ModelUsage(input_tokens=10, output_tokens=10, latency_ms=1),
        )

    def estimate_cost(self, request):
        return 0.0

    def validate_output(self, output):
        return True


def test_simple_fastapi_customer_review_selects_one_non_eks_aws_plan_with_monitoring():
    service, _ = make_service()
    project = service.create_project(
        founder(),
        "review-fastapi",
        "https://github.com/example/fastapi-ai-api",
        "main",
    )
    service.repository_discovery(founder(), project.id)
    connection = service.create_cloud_connection(
        founder(), "Local AWS fixture", "aws", "byoc_role_contract"
    )
    # A selected connection is treated as customer evidence, even in this
    # deterministic test. Populate the same verified snapshot boundary the
    # browser workflow requires instead of bypassing tenancy/verification.
    connection.setup_state = "VERIFIED"
    service.db.commit()
    snapshot = service.cloud_discovery.inventory("local-aws-fixture", "us-east-1")
    service.record_cloud_inventory_snapshot(
        founder(),
        connection.id,
        "us-east-1",
        snapshot.provenance,
        snapshot.discovered_at,
        snapshot.model_dump(mode="json"),
    )
    intent = service.create_intent(
        founder(),
        project.id,
        complete_prompt(500),
        project.repository_url,
        connection.id,
        "customer-review-fastapi-001",
    )
    deployment = service.plan_intent(founder(), intent.id)
    review = service.create_customer_plan_review(founder(), deployment.id)
    content = review.content

    assert review.state == InfrastructurePlanState.DRAFT
    assert content["summary"]["selected_profile"] != "aws-eks-governed"
    assert content["application_analysis"]["branch"] == "main"
    assert content["application_analysis"]["repository_analysis"]["framework_hints"] == ["fastapi"]
    assert content["target"]["connection_id"] == connection.id
    # The review names only what is deployed: nothing builds Prometheus or Grafana.
    assert content["observability"]["metrics_backend"] == "Amazon CloudWatch metrics, logs and alarms"
    assert content["observability"]["dashboard"] == "DavDeploy operations view"
    services = {item["service"] for item in content["architecture"]["components"]}
    assert not {"Amazon Managed Service for Prometheus", "Amazon Managed Grafana", "App Runner"} & services
    assert any(item["category"] == "monitoring" for item in content["cost_estimate"]["components"])
    assert content["inventory_snapshot"]["pricing_evidence"] == {}
    assert content["evidence"]["pricing"] == {}
    assert content["deployment_strategy"]["boundary"].startswith("Submission and approval")
    assert service.create_customer_plan_review(founder(), deployment.id).id == review.id

    # Remote Terraform state is scoped by environment: the target binds one
    # stable project environment, reused by later revisions, and queues no work.
    environment = service.db.get(Environment, content["target"]["environment_id"])
    assert environment is not None
    assert environment.project_id == project.id
    assert environment.state == "PLANNED"
    assert environment.desired_state == {
        "state_binding": {
            "kind": "customer-plan-target",
            "connection_id": connection.id,
            "region": content["target"]["region"],
        }
    }
    assert not service.db.scalars(
        select(ExecutionJob).where(ExecutionJob.environment_id == environment.id)
    ).all()
    second_intent = service.create_intent(
        founder(),
        project.id,
        complete_prompt(500),
        project.repository_url,
        connection.id,
        "customer-review-fastapi-002",
    )
    second = service.create_customer_plan_review(
        founder(), service.plan_intent(founder(), second_intent.id).id
    )
    assert second.content["target"]["environment_id"] == environment.id


def test_customer_review_preserves_composed_module_resource_and_policy_contracts():
    service, _ = make_service()
    project = service.create_project(
        founder(),
        "review-composed-api",
        "https://github.com/example/composed-api",
        "main",
    )
    prompt = (
        "Deploy a Python API with private object storage for uploaded files, a relational "
        "database for customer records, and asynchronous background jobs processed by a worker. "
        "Support 10 requests per second on average and peak 20 requests per second. Keep the "
        "monthly infrastructure budget below $900. Create staging and production."
    )
    intent = service.create_intent(
        founder(),
        project.id,
        prompt,
        project.repository_url,
        None,
        "customer-review-composed-api-001",
    )
    deployment = service.plan_intent(founder(), intent.id)
    deployment.payload["spec"]["capability_requirements"].append("untrusted_capability")
    service.db.commit()
    review = service.create_customer_plan_review(founder(), deployment.id)

    architecture = review.content["architecture"]
    assert {
        "file_storage",
        "jobs",
        "relational_data",
    }.issubset(architecture["required_capabilities"])
    assert "untrusted_capability" not in architecture["required_capabilities"]
    contracts = {item["module_id"]: item for item in architecture["module_contracts"]}
    assert "aws-file-storage" in contracts
    assert "aws-relational-data" in contracts
    assert "aws-jobs-events" in contracts
    assert "aws_s3_bucket" in contracts["aws-file-storage"]["resources"]
    assert "aws_rds_cluster" in contracts["aws-relational-data"]["resources"]
    assert "aws_sqs_queue" in contracts["aws-jobs-events"]["resources"]
    assert "private_objects" in contracts["aws-file-storage"]["policy_controls"]
    assert review.state == InfrastructurePlanState.DRAFT
    assert review.content["evidence"]["execution"] == "unexecuted customer plan review"


def test_customer_review_is_tenant_scoped_and_never_marks_deployment_executed():
    service, _ = make_service()
    project = service.create_project(founder(), "review-boundary", "https://github.com/example/api")
    intent = service.create_intent(
        founder(), project.id, complete_prompt(500), project.repository_url, None, "review-boundary-001"
    )
    deployment = service.plan_intent(founder(), intent.id)
    review = service.create_customer_plan_review(founder(), deployment.id)
    assert review.content["evidence"]["execution"] == "unexecuted customer plan review"
    assert deployment.state != "READY"


def test_customer_review_submits_then_administrator_approves_without_deploying():
    service, _ = make_service()
    project = service.create_project(
        founder(), "review-submit", "https://github.com/example/review-submit", "main"
    )
    intent = service.create_intent(
        founder(), project.id, complete_prompt(500), project.repository_url, None, "review-submit-001"
    )
    deployment = service.plan_intent(founder(), intent.id)
    review = service.create_customer_plan_review(founder(), deployment.id)

    submitted = service.submit_infrastructure_plan(founder(), review.id)
    detail = service.infrastructure_plan_revision_detail(founder(), submitted.id)
    assert detail["state"] == InfrastructurePlanState.SUBMITTED
    assert detail["project_id"] == project.id
    assert detail["execution"] == "UNEXECUTED_APPROVAL_ONLY"

    approved = service.decide_infrastructure_plan(
        operator(), review.id, InfrastructurePlanDecision.APPROVED, review.content_digest
    )
    decision = service.infrastructure_plan_revision_detail(founder(), approved.id)["decision"]
    assert approved.state == InfrastructurePlanState.APPROVED
    assert decision["is_self_approval"] is False
    assert deployment.state != "READY"


def approved_customer_review(service, prompt: str | None = None):
    project = service.create_project(
        founder(), "review-dry-run", "https://github.com/example/review-dry-run", "main"
    )
    intent = service.create_intent(
        founder(),
        project.id,
        prompt or complete_prompt(500),
        project.repository_url,
        None,
        "review-dry-run-001",
    )
    deployment = service.plan_intent(founder(), intent.id)
    review = service.create_customer_plan_review(founder(), deployment.id)
    service.submit_infrastructure_plan(founder(), review.id)
    return service.decide_infrastructure_plan(
        operator(), review.id, InfrastructurePlanDecision.APPROVED, review.content_digest
    )


def approved_app_runner_customer_review(service):
    return approved_customer_review(
        service,
        (
            "Deploy this small FastAPI AI application in AWS. It receives about 2 requests per "
            "second and may peak at 10 requests per second. Use normal CPU web serving. Keep it "
            "private where practical. Keep infrastructure below $700/month. Create staging and "
            "production. Enable monitoring."
        ),
    )


def test_approved_customer_review_executes_bounded_local_dry_run_and_observes_ready():
    service, _ = make_service()
    approved = approved_customer_review(service)
    detail = service.infrastructure_plan_revision_detail(founder(), approved.id)
    assert detail["local_executions"] == []
    assert detail["execution"] == "UNEXECUTED_APPROVAL_ONLY"

    environments = service.execute_customer_plan_dry_run(founder(), approved.id)
    assert {environment.state for environment in environments} == {LifecycleState.QUEUED}
    assert all(
        environment.desired_state["customer_plan_revision_id"] == approved.id
        for environment in environments
    )
    assert all(environment.desired_state["execution_mode"] == "LOCAL_DRY_RUN" for environment in environments)

    while service.run_next_job():
        pass

    refreshed = service.infrastructure_plan_revision_detail(founder(), approved.id)
    states = {environment["state"] for environment in refreshed["local_executions"]}
    assert states == {LifecycleState.READY}
    assert all(environment["cost_estimate"] for environment in refreshed["local_executions"])
    assert all(environment["outputs"] for environment in refreshed["local_executions"])
    assert all(environment["resources"] for environment in refreshed["local_executions"])
    production = next(
        environment
        for environment in refreshed["local_executions"]
        if environment["type"] == "production"
    )
    assert any(output["name"] == "application_url" for output in production["outputs"])
    assert any(resource["type"] == "apprunner_service" for resource in production["resources"])
    assert any(
        event.action == "customer_plan.local_dry_run_queued"
        for event in service.audits(founder())
    )


def test_customer_review_cannot_execute_before_approval_and_can_observe_failure():
    service, _ = make_service()
    project = service.create_project(
        founder(), "review-failure", "https://github.com/example/review-failure", "main"
    )
    intent = service.create_intent(
        founder(),
        project.id,
        f"{complete_prompt(500)} Force failure local readiness evidence.",
        project.repository_url,
        None,
        "review-failure-001",
    )
    deployment = service.plan_intent(founder(), intent.id)
    review = service.create_customer_plan_review(founder(), deployment.id)
    with pytest.raises(ValueError, match="must be approved"):
        service.execute_customer_plan_dry_run(founder(), review.id)

    service.submit_infrastructure_plan(founder(), review.id)
    approved = service.decide_infrastructure_plan(
        operator(), review.id, InfrastructurePlanDecision.APPROVED, review.content_digest
    )
    service.execute_customer_plan_dry_run(founder(), approved.id)
    while service.run_next_job():
        pass
    refreshed = service.infrastructure_plan_revision_detail(founder(), approved.id)
    assert {environment["state"] for environment in refreshed["local_executions"]} == {
        LifecycleState.FAILED
    }


def test_customer_review_local_destroy_is_tied_to_revision_and_observed():
    service, _ = make_service()
    approved = approved_customer_review(service)
    environments = service.execute_customer_plan_dry_run(founder(), approved.id)
    while service.run_next_job():
        pass
    production = next(
        environment
        for environment in environments
        if environment.environment_type == "production"
    )

    destroy = service.customer_plan_destroy_plan(founder(), approved.id, production.id)
    assert destroy.state == LifecycleState.DESTROY_APPROVAL_REQUIRED
    assert destroy.payload["customer_plan_revision_id"] == approved.id
    with pytest.raises(PermissionError):
        service.approve(founder(), destroy.id, destroy.plan_hash)

    service.approve(operator(), destroy.id, destroy.plan_hash)
    service.execute(operator(), destroy.id)
    while service.run_next_job():
        pass
    refreshed = service.infrastructure_plan_revision_detail(founder(), approved.id)
    production_execution = next(
        environment
        for environment in refreshed["local_executions"]
        if environment["id"] == production.id
    )
    assert production_execution["state"] == LifecycleState.DESTROYED
    assert any(
        output["name"] == "application_url" and output["status"] == "DESTROYED"
        for output in production_execution["outputs"]
    )
    assert any(
        resource["type"] == "apprunner_service" and resource["status"] == "DESTROYED"
        for resource in production_execution["resources"]
    )
    assert any(event.action == "customer_plan.local_destroy_requested" for event in service.audits(founder()))


def test_approved_customer_review_publishes_fixture_desired_state_pr_contract():
    service, _ = make_service()
    approved = approved_customer_review(service)

    publication = service.create_desired_state_publication_for_revision(
        founder(), approved.id, approved.content_digest
    )
    detail = service.infrastructure_plan_revision_detail(founder(), approved.id)

    assert publication["state"] == "PUBLISHED"
    assert publication["publication_url"].startswith("fixture-pr://")
    assert publication["required_checks"] == ["davdeploy-plan", "davdeploy-policy"]
    assert publication["package"]["kind"] == "davdeploy.desired-state-package.v1"
    assert publication["package"]["profile"] == "aws-ecs-fargate"
    assert "infrastructure/aws-ecs-fargate/contract.json" in [
        file["path"] for file in publication["package"]["files"]
    ]
    assert publication["merge_boundary"] == "davdeploy never merges the desired-state PR itself."
    assert detail["desired_state_publications"][0]["id"] == publication["id"]
    assert any(
        event.action == "desired_state.fixture_pr_published"
        for event in service.audits(founder())
    )


def test_approved_customer_review_can_publish_live_github_pr_record():
    service, _ = make_service()
    approved = approved_customer_review(service)
    service.github = LivePublishingGitHubFixture()

    publication = service.create_desired_state_publication_for_revision(
        founder(), approved.id, approved.content_digest
    )

    assert publication["state"] == "PUBLISHED"
    assert publication["publication_url"] == "https://github.com/example/review-dry-run/pull/42"
    assert publication["branch"] == "main"
    assert publication["required_checks"] == ["davdeploy/desired-state-review"]
    assert publication["execution"] == "EXECUTED_GITHUB_PR_CREATED"
    assert publication["merge_boundary"] == "davdeploy never merges the desired-state PR itself."
    assert service.create_desired_state_publication_for_revision(
        founder(), approved.id, approved.content_digest
    )["id"] == publication["id"]
    assert any(
        event.action == "desired_state.fixture_pr_published"
        and "cannot merge or deploy" in event.detail["boundary"]
        for event in service.audits(founder())
    )


def test_administrator_can_record_fixture_pr_checks_passed_for_approved_revision():
    service, _ = make_service()
    approved = approved_customer_review(service)
    publication = service.create_desired_state_publication_for_revision(
        founder(), approved.id, approved.content_digest
    )

    with pytest.raises(PermissionError, match="workspace administrator"):
        service.update_desired_state_publication_state(
            founder(),
            approved.id,
            publication["id"],
            content_digest=approved.content_digest,
            state="CHECKS_PASSED",
        )

    updated = service.update_desired_state_publication_state(
        operator(),
        approved.id,
        publication["id"],
        content_digest=approved.content_digest,
        state="CHECKS_PASSED",
    )

    assert updated["state"] == "CHECKS_PASSED"
    assert updated["merge_boundary"] == "davdeploy never merges the desired-state PR itself."
    assert any(
        event.action == "desired_state.fixture_pr_state_recorded"
        for event in service.audits(operator())
    )


def test_fixture_pr_state_update_rejects_stale_digest_and_invalid_transition():
    service, _ = make_service()
    approved = approved_customer_review(service)
    publication = service.create_desired_state_publication_for_revision(
        founder(), approved.id, approved.content_digest
    )

    with pytest.raises(ValueError, match="stale desired-state state update"):
        service.update_desired_state_publication_state(
            operator(),
            approved.id,
            publication["id"],
            content_digest="0" * 64,
            state="CHECKS_PASSED",
        )

    service.update_desired_state_publication_state(
        operator(),
        approved.id,
        publication["id"],
        content_digest=approved.content_digest,
        state="CHECKS_PASSED",
    )
    with pytest.raises(ValueError, match="cannot change fixture PR state"):
        service.update_desired_state_publication_state(
            operator(),
            approved.id,
            publication["id"],
            content_digest=approved.content_digest,
            state="CHECKS_PENDING",
        )


def test_desired_state_publication_requires_exact_approved_digest():
    service, _ = make_service()
    approved = approved_customer_review(service)

    with pytest.raises(ValueError, match="stale desired-state publication"):
        service.create_desired_state_publication_for_revision(founder(), approved.id, "0" * 64)


def test_desired_state_publication_rejects_changed_repository_branch():
    service, db = make_service()
    approved = approved_customer_review(service)
    plan = service._infrastructure_plan(founder(), approved.infrastructure_plan_id)
    connection = db.scalar(
        select(RepositoryConnection).where(RepositoryConnection.project_id == plan.project_id)
    )
    connection.selected_branch = "release"
    db.commit()

    with pytest.raises(ValueError, match="branch changed"):
        service.create_desired_state_publication_for_revision(
            founder(), approved.id, approved.content_digest
        )


def test_desired_state_publication_rejects_revoked_github_installation():
    service, db = make_service()
    approved = approved_customer_review(service)
    db.add(
        GitHubAppInstallationState(
            organization_id=founder().organization_id,
            installation_id="fixture-installation",
            account_login="demo-ai-startup",
            state="REVOKED",
        )
    )
    db.commit()

    with pytest.raises(PermissionError, match="REVOKED"):
        service.create_desired_state_publication_for_revision(
            founder(), approved.id, approved.content_digest
        )


def test_eks_desired_state_package_contains_gitops_contract_only_when_profile_requires_it():
    service, _ = make_service()
    approved = approved_customer_review(
        service,
        "Deploy this multi-service API in AWS. Kubernetes is required for scheduling, isolation and controlled rollouts. Support 20 requests per second and peak at 100 requests per second. Keep monthly infrastructure under $1500. Create staging and production.",
    )

    publication = service.create_desired_state_publication_for_revision(
        founder(), approved.id, approved.content_digest
    )
    contract_file = next(
        file for file in publication["package"]["files"] if file["path"].endswith("/contract.json")
    )

    assert publication["package"]["profile"] == "aws-eks-governed"
    assert contract_file["content"]["kubernetes_required"] is True
    assert "argocd_application" in contract_file["content"]["resources"]


def test_simple_fastapi_approved_plan_renders_app_runner_terraform_contract_not_eks():
    service, _ = make_service()
    approved = approved_app_runner_customer_review(service)

    render = service.create_terraform_plan_render_for_revision(
        founder(), approved.id, approved.content_digest
    )
    detail = service.infrastructure_plan_revision_detail(founder(), approved.id)

    assert approved.content["summary"]["selected_profile"] == "aws-app-runner"
    assert render["profile"] == "aws-app-runner"
    assert render["state"] == "PLAN_ONLY_NOT_APPLIED"
    assert render["render"]["module_path"] == "infrastructure/terraform/modules/app-runner-plan-contract"
    assert render["render"]["module_inputs"]["profile"] == "aws-app-runner"
    assert render["render"]["module_inputs"]["service_name"] != "aws-eks-governed"
    assert render["render"]["apply_command_available"] is False
    assert all("apply" not in command for command in render["render"]["commands"])
    assert detail["terraform_plan_renders"][0]["id"] == render["id"]


def test_app_runner_terraform_contract_embeds_exact_approved_hash_and_tags():
    service, _ = make_service()
    approved = approved_app_runner_customer_review(service)

    render = service.create_terraform_plan_render_for_revision(
        founder(), approved.id, approved.content_digest
    )
    inputs = render["render"]["module_inputs"]
    files = render["render"]["files"]

    assert inputs["plan_digest"] == approved.content_digest
    assert inputs["environment_variables"]["DAVDEPLOY_PLAN_DIGEST"] == approved.content_digest
    assert inputs["tags"]["davdeployPlanDigest"] == approved.content_digest
    assert approved.content_digest in str(files)


def test_eks_plan_uses_nova_generated_plan_only_renderer_not_an_app_runner_module():
    service, _ = make_service(
        terraform_generator=NovaTerraformGenerator(gateway=StaticTerraformGateway())
    )
    approved = approved_customer_review(
        service,
        "Deploy this multi-service API in AWS. Kubernetes is required for scheduling, isolation and controlled rollouts. Support 20 requests per second and peak at 100 requests per second. Keep monthly infrastructure under $1500. Create staging and production.",
    )

    assert approved.content["summary"]["selected_profile"] == "aws-eks-governed"
    render = service.create_terraform_plan_render_for_revision(
        founder(), approved.id, approved.content_digest
    )
    assert render["profile"] == "aws-eks-governed"
    assert render["render"]["kind"] == "davdeploy.terraform.nova-generated-plan-only-render.v1"
    assert render["render"]["module_path"] == "generated-by-nova-no-preexisting-module"
    assert render["render"]["apply_command_available"] is False
    assert render["render"]["generation"]["resource_addresses"] == ["aws_eks_cluster.workload"]


def test_failed_nova_generation_persists_only_aggregated_usage_and_safe_evidence():
    class InvalidProposalGateway:
        provider = "bedrock"

        def __init__(self):
            self.calls = 0

        def complete(self, request, document):
            raise AssertionError("structured output is required")

        def generate_structured(self, request, document, output_schema=None):
            self.calls += 1
            return ModelResponse(
                request=request,
                output={"credential_value_must_not_persist": "private-value"},
                usage=ModelUsage(
                    input_tokens=12,
                    output_tokens=6,
                    estimated_cost_usd=0.001,
                    latency_ms=5,
                    retry_count=1,
                ),
                evidence=(
                    EvidenceRef(
                        tenant=request.tenant,
                        kind=EvidenceKind.MODEL_INFERENCE,
                        source="fixture-invalid-response",
                        content_digest=f"{self.calls:064x}",
                        location=f"bedrock-request-{self.calls}",
                    ),
                ),
            )

        def estimate_cost(self, request):
            return 0.0

        def validate_output(self, output):
            return False

    gateway = InvalidProposalGateway()
    service, db = make_service(
        terraform_generator=NovaTerraformGenerator(gateway=gateway)
    )
    approved = approved_customer_review(
        service,
        "Deploy this multi-service AI inference API in AWS. Kubernetes is required for scheduling. "
        "Support 20 requests per second and peak at 100 requests per second. Keep monthly "
        "infrastructure under $1500. Create staging and production.",
    )

    with pytest.raises(NovaTerraformGenerationFailed) as failure:
        service.create_terraform_plan_render_for_revision(
            founder(), approved.id, approved.content_digest
        )

    assert gateway.calls == 2
    assert failure.value.usage.input_tokens == 24
    assert failure.value.usage.output_tokens == 12
    assert failure.value.usage.estimated_cost_usd == 0.002
    assert failure.value.usage.retry_count == 3
    assert len(failure.value.evidence) == 2
    assert "private-value" not in str(failure.value)
    records = db.scalars(select(UsageRecord)).all()
    model_records = [
        record
        for record in records
        if record.detail.get("prompt_version") == "terraform-nova2-contract-v114"
    ]
    by_metric = {record.metric: record for record in model_records}
    assert by_metric["model_calls"].quantity == 1
    assert by_metric["model_input_tokens"].quantity == 24
    assert by_metric["model_output_tokens"].quantity == 12
    detail = by_metric["model_calls"].detail
    assert detail["failure"] == "generation_failed"
    assert detail["attempt_count"] == 2
    assert detail["retry_count"] == 3
    assert detail["estimated_cost_usd"] == 0.002
    assert detail["latency_ms"] == 10
    assert detail["measured_at"]
    assert len(detail["evidence"]) == 2
    assert "credential_value_must_not_persist" not in str(detail)
    assert "private-value" not in str(detail)


def test_terraform_renderer_fails_closed_for_stale_digest_and_unapproved_revision():
    service, _ = make_service()
    approved = approved_app_runner_customer_review(service)

    with pytest.raises(ValueError, match="stale Terraform render"):
        service.create_terraform_plan_render_for_revision(founder(), approved.id, "0" * 64)

    project = service.create_project(
        founder(), "unapproved-render", "https://github.com/example/unapproved-render", "main"
    )
    intent = service.create_intent(
        founder(),
        project.id,
        "Deploy this small FastAPI AI application in AWS. It receives about 2 requests per second and may peak at 10. Keep infrastructure below $700/month. Create staging and production. Enable monitoring.",
        project.repository_url,
        None,
        "unapproved-render-001",
    )
    deployment = service.plan_intent(founder(), intent.id)
    draft = service.create_customer_plan_review(founder(), deployment.id)
    with pytest.raises(ValueError, match="must be approved"):
        service.create_terraform_plan_render_for_revision(founder(), draft.id, draft.content_digest)


def test_cloud_readiness_preflight_blocks_until_runtime_identity_is_configured():
    service, db = make_service()
    approved = approved_app_runner_customer_review(service)
    service.create_terraform_plan_render_for_revision(founder(), approved.id, approved.content_digest)
    service.create_desired_state_publication_for_revision(founder(), approved.id, approved.content_digest)
    publication = db.scalar(
        select(DesiredStatePublication).where(DesiredStatePublication.revision_id == approved.id)
    )
    publication.state = "CHECKS_PASSED"
    db.commit()

    with pytest.raises(PermissionError, match="workspace administrator"):
        service.create_cloud_readiness_preflight(
            founder(),
            approved.id,
            content_digest=approved.content_digest,
            expected_account_id=None,
            allowed_regions=["us-east-1"],
            required_tags={"ManagedBy": "davdeploy"},
            budget_ceiling_usd=1000,
            execution_mode="DRY_RUN_ONLY",
            require_reviewed_pr=True,
            runtime_identity_configured=False,
        )

    preflight = service.create_cloud_readiness_preflight(
        operator(),
        approved.id,
        content_digest=approved.content_digest,
        expected_account_id=None,
        allowed_regions=["us-east-1"],
        required_tags={"ManagedBy": "davdeploy"},
        budget_ceiling_usd=1000,
        execution_mode="DRY_RUN_ONLY",
        require_reviewed_pr=True,
        runtime_identity_configured=False,
    )

    assert preflight["state"] == "BLOCKED_CLOUD_RUNTIME_NOT_CONFIGURED"
    failures = [item["id"] for item in preflight["checklist"] if item["status"] == "FAIL"]
    assert failures == ["runtime_identity"]
    assert preflight["would_deploy"]["not_deployed"] is True
    assert "Preflight only" in preflight["would_deploy"]["boundary"]


def test_cloud_readiness_preflight_can_be_ready_for_future_authorized_plan():
    service, db = make_service()
    approved = approved_app_runner_customer_review(service)
    service.create_terraform_plan_render_for_revision(founder(), approved.id, approved.content_digest)
    service.create_desired_state_publication_for_revision(founder(), approved.id, approved.content_digest)
    publication = db.scalar(
        select(DesiredStatePublication).where(DesiredStatePublication.revision_id == approved.id)
    )
    publication.state = "CHECKS_PASSED"
    db.commit()

    preflight = service.create_cloud_readiness_preflight(
        operator(),
        approved.id,
        content_digest=approved.content_digest,
        expected_account_id=None,
        allowed_regions=["us-east-1"],
        required_tags={"ManagedBy": "davdeploy"},
        budget_ceiling_usd=1000,
        execution_mode="DRY_RUN_ONLY",
        require_reviewed_pr=True,
        runtime_identity_configured=True,
    )

    assert preflight["state"] == "READY_FOR_AUTHORIZED_CLOUD_PLAN"
    assert {item["status"] for item in preflight["checklist"]} == {"PASS"}
    assert preflight["would_deploy"]["terraform_root"] == "infrastructure/terraform/renderers/app-runner-plan"


def test_cloud_readiness_preflight_records_guardrail_failures_without_cloud_action():
    service, _ = make_service()
    approved = approved_app_runner_customer_review(service)
    service.create_terraform_plan_render_for_revision(founder(), approved.id, approved.content_digest)

    preflight = service.create_cloud_readiness_preflight(
        operator(),
        approved.id,
        content_digest=approved.content_digest,
        expected_account_id="123456789012",
        allowed_regions=["eu-west-1"],
        required_tags={"MissingTag": "required"},
        budget_ceiling_usd=1,
        execution_mode="DRY_RUN_ONLY",
        require_reviewed_pr=True,
        runtime_identity_configured=False,
    )

    failed = {item["id"] for item in preflight["checklist"] if item["status"] == "FAIL"}
    assert preflight["state"] == "BLOCKED_GUARDRAIL_FAILURE"
    assert {
        "expected_account",
        "allowed_region",
        "required_tags",
        "budget_ceiling",
        "reviewed_pr",
        "runtime_identity",
    }.issubset(failed)
    assert preflight["execution"] == "LOCAL_PREFLIGHT_ONLY"


def test_cloud_readiness_preflight_rejects_stale_digest():
    service, _ = make_service()
    approved = approved_app_runner_customer_review(service)
    service.create_terraform_plan_render_for_revision(founder(), approved.id, approved.content_digest)

    with pytest.raises(ValueError, match="stale cloud preflight"):
        service.create_cloud_readiness_preflight(
            operator(),
            approved.id,
            content_digest="0" * 64,
            expected_account_id=None,
            allowed_regions=["us-east-1"],
            required_tags={},
            budget_ceiling_usd=None,
            execution_mode="DRY_RUN_ONLY",
            require_reviewed_pr=False,
            runtime_identity_configured=False,
        )


def ready_app_runner_preflight(service, db, approved):
    service.create_terraform_plan_render_for_revision(operator(), approved.id, approved.content_digest)
    publication = service.create_desired_state_publication_for_revision(
        operator(), approved.id, approved.content_digest
    )
    service.update_desired_state_publication_state(
        operator(),
        approved.id,
        publication["id"],
        content_digest=approved.content_digest,
        state="CHECKS_PASSED",
    )
    return service.create_cloud_readiness_preflight(
        operator(),
        approved.id,
        content_digest=approved.content_digest,
        expected_account_id=None,
        allowed_regions=["us-east-1"],
        required_tags={"ManagedBy": "davdeploy"},
        budget_ceiling_usd=1000,
        execution_mode="PLAN_ONLY",
        require_reviewed_pr=True,
        runtime_identity_configured=True,
    )


def test_terraform_plan_review_is_administrator_only():
    service, db = make_service()
    approved = approved_app_runner_customer_review(service)
    preflight = ready_app_runner_preflight(service, db, approved)

    with pytest.raises(PermissionError, match="workspace administrator"):
        service.create_terraform_plan_review_for_revision(
            founder(),
            approved.id,
            content_digest=approved.content_digest,
            preflight_id=preflight["id"],
            expected_account_id=None,
            expected_region="us-east-1",
            mode="LOCAL_CONTRACT_ONLY",
            allow_cloud_plan=False,
        )


def test_terraform_plan_review_blocks_without_preflight_or_render():
    service, _ = make_service()
    approved = approved_app_runner_customer_review(service)

    review = service.create_terraform_plan_review_for_revision(
        operator(),
        approved.id,
        content_digest=approved.content_digest,
        preflight_id=None,
        expected_account_id=None,
        expected_region="us-east-1",
        mode="LOCAL_CONTRACT_ONLY",
        allow_cloud_plan=False,
    )

    assert review["state"] == "BLOCKED_PREFLIGHT_REQUIRED"
    assert review["apply_available"] is False
    assert any("Generate an App Runner Terraform contract" in blocker for blocker in review["evidence"]["blockers"])
    assert any("Run a cloud-readiness preflight" in blocker for blocker in review["evidence"]["blockers"])


def test_terraform_plan_review_blocks_failed_cloud_preflight():
    service, _ = make_service()
    approved = approved_app_runner_customer_review(service)
    service.create_terraform_plan_render_for_revision(operator(), approved.id, approved.content_digest)
    preflight = service.create_cloud_readiness_preflight(
        operator(),
        approved.id,
        content_digest=approved.content_digest,
        expected_account_id="123456789012",
        allowed_regions=["eu-west-1"],
        required_tags={"ManagedBy": "davdeploy"},
        budget_ceiling_usd=1,
        execution_mode="PLAN_ONLY",
        require_reviewed_pr=True,
        runtime_identity_configured=False,
    )

    review = service.create_terraform_plan_review_for_revision(
        operator(),
        approved.id,
        content_digest=approved.content_digest,
        preflight_id=preflight["id"],
        expected_account_id=None,
        expected_region="us-east-1",
        mode="LOCAL_CONTRACT_ONLY",
        allow_cloud_plan=False,
    )

    assert review["state"] == "BLOCKED_PREFLIGHT"
    assert "Cloud-readiness preflight is BLOCKED_GUARDRAIL_FAILURE." in review["evidence"]["blockers"]
    assert all("apply" not in command for command in review["command"]["commands"])


def test_terraform_plan_review_records_local_plan_only_evidence_after_ready_preflight():
    service, db = make_service()
    approved = approved_app_runner_customer_review(service)
    preflight = ready_app_runner_preflight(service, db, approved)

    review = service.create_terraform_plan_review_for_revision(
        operator(),
        approved.id,
        content_digest=approved.content_digest,
        preflight_id=preflight["id"],
        expected_account_id=None,
        expected_region="us-east-1",
        mode="LOCAL_CONTRACT_ONLY",
        allow_cloud_plan=False,
    )
    detail = service.infrastructure_plan_revision_detail(operator(), approved.id)

    assert review["state"] == "LOCAL_CONTRACT_PLAN_REVIEWED"
    assert review["execution"] == "PLAN_ONLY_REVIEW_NO_APPLY"
    assert review["apply_available"] is False
    assert review["evidence"]["plan_digest_embedded"] is True
    assert any("terraform -chdir=" in command for command in review["command"]["commands"])
    assert all(" apply" not in command for command in review["command"]["commands"])
    assert detail["terraform_plan_reviews"][0]["id"] == review["id"]
    assert any(
        event.action == "terraform.plan_only_review_recorded"
        for event in service.audits(operator())
    )


def test_cloud_execution_run_is_admin_only_and_blocked_by_default():
    service, db = make_service()
    approved = approved_app_runner_customer_review(service)
    preflight = ready_app_runner_preflight(service, db, approved)
    review = service.create_terraform_plan_review_for_revision(
        operator(),
        approved.id,
        content_digest=approved.content_digest,
        preflight_id=preflight["id"],
        expected_account_id=None,
        expected_region="us-east-1",
        mode="LOCAL_CONTRACT_ONLY",
        allow_cloud_plan=False,
    )

    with pytest.raises(PermissionError, match="workspace administrator"):
        service.create_cloud_execution_run_for_revision(
            founder(),
            approved.id,
            content_digest=approved.content_digest,
            terraform_render_id=review["terraform_render_id"],
            preflight_id=preflight["id"],
            terraform_plan_review_id=review["id"],
            expected_account_id=None,
            expected_region="us-east-1",
            mode="GUARDED_CLOUD_EXECUTION",
            confirmation=None,
        )

    run = service.create_cloud_execution_run_for_revision(
        operator(),
        approved.id,
        content_digest=approved.content_digest,
        terraform_render_id=review["terraform_render_id"],
        preflight_id=preflight["id"],
        terraform_plan_review_id=review["id"],
        expected_account_id=None,
        expected_region="us-east-1",
        mode="GUARDED_CLOUD_EXECUTION",
        confirmation=None,
    )
    detail = service.infrastructure_plan_revision_detail(operator(), approved.id)

    assert run["state"] == "BLOCKED_CLOUD_EXECUTION_NOT_ENABLED"
    assert run["command"]["apply_command_available"] is False
    assert run["outputs"]["status"] == "not_executed"
    assert run["content_digest"] == approved.content_digest
    graph = run["evidence"]["universal_execution"]
    assert graph["plan_digest"] == approved.content_digest
    assert graph["modules"]
    assert all(item["resource_tags"]["DavDeployPlan"] == approved.content_digest for item in graph["modules"])
    assert detail["cloud_execution_runs"][0]["id"] == run["id"]
    assert any(
        event.action == "cloud_execution.run_requested"
        for event in service.audits(operator())
    )

    history = service.cloud_execution_runs(operator())
    assert history[0]["id"] == run["id"]
    evidence = service.cloud_execution_run_evidence(operator(), run["id"])
    assert evidence["kind"] == "davdeploy.cloud_execution_evidence.v1"
    assert evidence["run"]["attempt"] == 1
    assert evidence["approved_plan"]["digest"] == approved.content_digest
    assert evidence["source"]["repository"] == "https://github.com/example/review-dry-run"
    assert evidence["source"]["branch"] == "main"
    assert evidence["source"]["commit"] == "unresolved-local-fixture"
    assert evidence["target"]["provider"] == "aws"
    assert evidence["terraform"]["state"] == "BLOCKED_CLOUD_EXECUTION_NOT_ENABLED"
    assert evidence["observed"]["destroy_proof"] == "not_executed_no_destroy_proof"
    assert "Local/default mode" in evidence["observed"]["failure_reason"]

    other_org = operator().__class__(
        subject=operator().subject,
        organization_id="org-other",
        role=operator().role,
    )
    with pytest.raises(PermissionError, match="not found in this organization"):
        service.cloud_execution_run_evidence(other_org, run["id"])


def test_cloud_execution_run_blocks_stale_digest_and_missing_plan_review():
    service, db = make_service()
    approved = approved_app_runner_customer_review(service)
    preflight = ready_app_runner_preflight(service, db, approved)

    with pytest.raises(ValueError, match="stale cloud execution"):
        service.create_cloud_execution_run_for_revision(
            operator(),
            approved.id,
            content_digest="0" * 64,
            terraform_render_id=None,
            preflight_id=preflight["id"],
            terraform_plan_review_id=None,
            expected_account_id=None,
            expected_region="us-east-1",
            mode="GUARDED_CLOUD_EXECUTION",
            confirmation=None,
        )

    run = service.create_cloud_execution_run_for_revision(
        operator(),
        approved.id,
        content_digest=approved.content_digest,
        terraform_render_id=None,
        preflight_id=preflight["id"],
        terraform_plan_review_id=None,
        expected_account_id=None,
        expected_region="us-east-1",
        mode="GUARDED_CLOUD_EXECUTION",
        confirmation=None,
    )

    assert run["state"] == "BLOCKED_TERRAFORM_PLAN_REVIEW_REQUIRED"
    assert any(
        "Record Terraform plan-only review first" in blocker
        for blocker in run["evidence"]["blockers"]
    )


def test_authenticated_terraform_plan_review_requires_explicit_operator_flag(monkeypatch):
    service, db = make_service()
    approved = approved_app_runner_customer_review(service)
    preflight = ready_app_runner_preflight(service, db, approved)
    monkeypatch.delenv("ALLOW_CLOUD_PLAN", raising=False)

    review = service.create_terraform_plan_review_for_revision(
        operator(),
        approved.id,
        content_digest=approved.content_digest,
        preflight_id=preflight["id"],
        expected_account_id=None,
        expected_region="us-east-1",
        mode="AUTHENTICATED_TERRAFORM_PLAN",
        allow_cloud_plan=False,
    )

    assert review["state"] == "BLOCKED_CLOUD_PLAN_NOT_ALLOWED"
    assert review["command"]["executor"] == "authenticated-terraform-plan-gated"
    assert review["evidence"]["allow_cloud_plan_env"] is False
    assert review["apply_available"] is False


def test_authenticated_destroy_plan_review_requires_the_same_explicit_plan_gate(monkeypatch):
    service, db = make_service()
    approved = approved_app_runner_customer_review(service)
    preflight = ready_app_runner_preflight(service, db, approved)
    monkeypatch.delenv("ALLOW_CLOUD_PLAN", raising=False)

    review = service.create_terraform_plan_review_for_revision(
        operator(),
        approved.id,
        content_digest=approved.content_digest,
        preflight_id=preflight["id"],
        expected_account_id=None,
        expected_region="us-east-1",
        mode="AUTHENTICATED_TERRAFORM_DESTROY_PLAN",
        allow_cloud_plan=False,
    )

    assert review["state"] == "BLOCKED_CLOUD_PLAN_NOT_ALLOWED"
    assert review["evidence"]["requested_destroy_plan"] is True


def test_terraform_plan_review_rejects_stale_digest():
    service, db = make_service()
    approved = approved_app_runner_customer_review(service)
    preflight = ready_app_runner_preflight(service, db, approved)

    with pytest.raises(ValueError, match="stale Terraform plan review"):
        service.create_terraform_plan_review_for_revision(
            operator(),
            approved.id,
            content_digest="0" * 64,
            preflight_id=preflight["id"],
            expected_account_id=None,
            expected_region="us-east-1",
            mode="LOCAL_CONTRACT_ONLY",
            allow_cloud_plan=False,
        )


def test_a_duplicate_project_name_is_a_conflict_not_a_server_error():
    service, _ = make_service()
    first = service.create_project(founder(), "same-name", "https://github.com/example/api")

    with pytest.raises(ValueError, match="already exists"):
        service.create_project(founder(), "same-name", None)
    # The session stays usable, and the first project is untouched.
    assert service.create_project(founder(), "another-name", None).id != first.id
    names = set(service.db.scalars(select(Project.name).where(Project.organization_id == founder().organization_id)))
    assert names >= {"same-name", "another-name"}
