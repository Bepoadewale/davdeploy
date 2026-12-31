"""The container worker blueprint (container-worker-queue-v1).

The plan fixture is a real ``terraform show -json`` of the compiled blueprint
(AWS provider 6.75.0), so policy, pricing and apply access are checked against
what Terraform actually plans.
"""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest
from davdeploy.container_image_archive import valid_worker_command
from davdeploy.generated_deployment_contract import (
    GeneratedDeploymentProposal,
    WorkloadRequirements,
)
from davdeploy.generated_plan_container_policy import (
    WORKER_ADDRESS,
    check_container_blueprint,
)
from davdeploy.nova_apply_access import (
    BlueprintApplyScope,
    NovaApplyAccessPolicyError,
    build_nova_apply_access_policy,
    build_nova_apply_container_policy,
    container_simulation_targets,
)
from davdeploy.nova_blueprint_selection import required_blueprint
from davdeploy.nova_blueprints import BlueprintContext, BlueprintSelection, compile_blueprint
from davdeploy.nova_container_blueprint import ContainerImageBinding
from davdeploy.nova_container_image_push import container_image_push_block

FIXTURES = Path(__file__).parent / "fixtures" / "container-worker"
ACCOUNT = "654654474502"
SUFFIX = "c17534630b5dfcafebe9"
NAME = f"davdeploy-{SUFFIX}"
DIGEST = "sha256:5109d629cc3514d8f76c678344bc5b5c77b18a32cb5be7bb73ed2f15a456a60b"
ROLE = f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-3964addb-9f00-4c87-b829-2c3cd3b0b48c"
COMMAND = ("python", "worker.py")
SELECTION = BlueprintSelection(
    blueprint="container-worker-queue-v1",
    memory_mb=512,
    rationale="A web app with background jobs.",
)


def plan() -> dict:
    return json.loads((FIXTURES / "plan.json").read_text())


def proposal() -> GeneratedDeploymentProposal:
    return GeneratedDeploymentProposal.model_validate_json((FIXTURES / "proposal.json").read_text())


def resources(document: dict) -> tuple[dict, ...]:
    return tuple(document["planned_values"]["root_module"]["resources"])


def tag(document: dict) -> str:
    vpc = next(item for item in resources(document) if item["address"] == "aws_vpc.service_vpc")
    return vpc["values"]["tags"]["DavDeployProject"]


def context(**overrides) -> BlueprintContext:
    values = {
        "account_id": "123456789012",
        "region": "us-east-1",
        "project_id": "project-one",
        "revision_id": "revision-1",
        "context_sha256": "a" * 64,
        "artifact_sha256": "b" * 64,
        "requirements": WorkloadRequirements(region="us-east-1", monthly_budget_minor=8000),
        "required_capabilities": ("jobs",),
        "organization_id": "org",
        "environment_id": None,
        "connection_id": "3964addb-9f00-4c87-b829-2c3cd3b0b48c",
        "container_image": ContainerImageBinding(DIGEST, 8000, "/healthz", COMMAND),
        "plan_run_id": "run-1",
    }
    values.update(overrides)
    return BlueprintContext(**values)


def _by_type(value: GeneratedDeploymentProposal) -> dict[str, list]:
    found: dict[str, list] = {}
    for item in value.resources:
        found.setdefault(item.resource_type, []).append(item)
    return found


def test_an_image_with_a_worker_command_and_jobs_selects_the_worker_blueprint():
    assert required_blueprint(context()) == "container-worker-queue-v1"
    plain = ContainerImageBinding(DIGEST, 8000, "/healthz")
    assert required_blueprint(context(required_capabilities=(), container_image=plain)) == (
        "container-web-service-v1"
    )


def test_the_worker_blueprint_needs_a_worker_command():
    with pytest.raises(ValueError):
        compile_blueprint(
            SELECTION, context(container_image=ContainerImageBinding(DIGEST, 8000, "/healthz"))
        )


@pytest.mark.parametrize(
    "command,valid",
    [
        (["python", "worker.py"], True),
        ([], False),
        (["python", "${secret}"], False),
        (["x"] * 17, False),
        (["a" * 257], False),
        ("python worker.py", False),
    ],
)
def test_the_worker_command_label_is_bounded(command, valid):
    assert valid_worker_command(command) is valid


def test_the_worker_reads_the_queue_through_its_own_boundary_limited_role():
    kinds = _by_type(compile_blueprint(SELECTION, context()))
    queues = {item.arguments["name"] for item in kinds["aws_sqs_queue"]}
    assert all(name.startswith("davdeploy-") for name in queues) and len(queues) == 2
    role = kinds["aws_iam_role"][0].arguments
    assert role["permissions_boundary"].endswith(
        "davdeployNovaWorkloadBoundary-3964addb-9f00-4c87-b829-2c3cd3b0b48c"
    )
    service = kinds["aws_ecs_service"][0].arguments
    assert service["desired_count"] == 1 and service["launch_type"] == "FARGATE"
    assert service["propagate_tags"] == "SERVICE" and service["enable_ecs_managed_tags"] is True


def test_worker_queue_grants_compose_with_the_verified_polly_capability():
    image = ContainerImageBinding(
        DIGEST, 8000, "/healthz", COMMAND, runtime_capabilities=("polly-synthesize-speech",)
    )
    resources_by_id = {
        item.resource_id: item
        for item in compile_blueprint(SELECTION, context(container_image=image)).resources
    }

    queue_policy = json.loads(resources_by_id["task-queue-access"].arguments["policy"])
    polly_policy = json.loads(resources_by_id["task-polly-access"].arguments["policy"])
    role = resources_by_id["task-role"].arguments

    queue_name = resources_by_id["jobs"].arguments["name"]
    assert queue_policy["Statement"][0]["Resource"] == (
        f"arn:aws:sqs:us-east-1:123456789012:{queue_name}"
    )
    assert queue_policy["Statement"][0]["Action"] == [
        "sqs:DeleteMessage", "sqs:GetQueueAttributes", "sqs:ReceiveMessage", "sqs:SendMessage",
    ]
    assert polly_policy["Statement"] == [{
        "Effect": "Allow", "Action": "polly:SynthesizeSpeech", "Resource": "*",
    }]
    assert role["tags"] == {"DavDeployRuntimeCapability": "polly-synthesize-speech"}


def _configuration(value: GeneratedDeploymentProposal) -> dict:
    block = container_image_push_block(value)
    assert block is not None
    return {"resource": {"terraform_data": {"container_image_push": block[0]}}}


def _findings(document: dict) -> set[tuple[str, str]]:
    value = proposal()
    findings, _ = check_container_blueprint(
        document,
        resources(document),
        account_id=ACCOUNT,
        region="us-east-1",
        proposal=value,
        trusted_configuration=_configuration(value),
    )
    return {(severity, code) for severity, code, *_ in findings}


def test_policy_leaves_only_reviews_for_the_real_plan():
    assert {severity for severity, _code in _findings(plan())} == {"review"}


def _planned(document: dict, address: str) -> dict:
    return next(item for item in resources(document) if item["address"] == address)["values"]


def test_policy_denies_a_worker_outside_the_blueprint_shape():
    document = plan()
    _planned(document, WORKER_ADDRESS)["desired_count"] = 20
    assert any(severity == "deny" for severity, _ in _findings(document))


def test_policy_denies_a_worker_that_does_not_propagate_its_tags():
    document = plan()
    _planned(document, WORKER_ADDRESS)["propagate_tags"] = "NONE"
    assert any(severity == "deny" for severity, _ in _findings(document))


def _apply_policy(document: dict):
    return build_nova_apply_access_policy(
        document,
        account_id=ACCOUNT,
        region="us-east-1",
        blueprint_scope=BlueprintApplyScope(name_suffix=SUFFIX, project_tag=tag(document)),
    )


def test_apply_access_adds_only_the_tenants_queue_and_role_within_the_sts_limit():
    policy = _apply_policy(plan())
    encoded = json.dumps(policy.document, sort_keys=True, separators=(",", ":"))
    assert len(encoded) <= 2048
    assert f"arn:aws:*:us-east-1:{ACCOUNT}:*{NAME}*" in encoded and "sqs:*" in encoded
    assert f"arn:aws:iam::{ACCOUNT}:role/{NAME}-*" in encoded
    assert "rds:" not in encoded and "lambda:" not in encoded


def test_apply_access_probes_cover_the_queue_role_and_worker_service():
    targets = container_simulation_targets(_apply_policy(plan()).document, role_arn=ROLE)
    assert targets is not None
    probed = {resource for resource, _actions, _context in targets}
    assert f"arn:aws:sqs:us-east-1:{ACCOUNT}:{NAME}-jobs" in probed
    assert f"arn:aws:iam::{ACCOUNT}:role/{NAME}-tasks" in probed
    assert f"arn:aws:ecs:us-east-1:{ACCOUNT}:service/default/{NAME}-worker" in probed


def test_a_worker_session_is_not_mistaken_for_a_plain_container():
    policy = deepcopy(_apply_policy(plan()).document)
    policy["Statement"][0]["Action"].remove("sqs:*")
    assert container_simulation_targets(policy, role_arn=ROLE) is None


def test_apply_access_refuses_a_worker_service_outside_the_tenant():
    document = plan()
    change = next(
        item for item in document["resource_changes"] if item["address"] == WORKER_ADDRESS
    )
    change["change"]["after"]["name"] = "davdeploy-ffffffffffffffffffff-worker"
    with pytest.raises(NovaApplyAccessPolicyError):
        _apply_policy(document)


def test_the_ceiling_passes_tenant_roles_only_to_ecs():
    """An Express service passes its task role as ECS itself; a task definition, as ECS tasks."""
    document = build_nova_apply_container_policy(ROLE)
    passes = [
        item
        for item in document["Statement"]
        if item.get("Action") == "iam:PassRole" and f"arn:aws:iam::{ACCOUNT}:role/davdeploy-*" in item["Resource"]
    ]
    assert len(passes) == 1
    assert passes[0]["Condition"] == {
        "StringEquals": {"iam:PassedToService": ["ecs-tasks.amazonaws.com", "ecs.amazonaws.com"]}
    }
    assert all(arn.startswith(f"arn:aws:iam::{ACCOUNT}:role/davdeploy") for arn in passes[0]["Resource"])


def _revision() -> dict:
    return {
        "target": {"provider": "aws", "region": "us-east-1"},
        "summary": {"selected_profile": "aws-app-runner"},
        "architecture": {"required_capabilities": ["jobs"]},
        "application_analysis": {"workload_spec": {"monthly_budget_usd": 300}},
    }


def test_the_default_bounds_price_the_service_worker_and_queue_completely():
    from datetime import timedelta

    from davdeploy.generated_plan_pricing import (
        AwsPriceListCatalog,
        TrustedPlanPricingContext,
        _canonical_digest,
        evaluate_generated_plan_pricing,
        pricing_evidence_is_approval_eligible,
    )
    from test_generated_plan_pricing import CAPTURED_AT, FakeBatchPriceList
    from test_sqs_plan_pricing import SqsPriceList

    class PriceList:
        """The container prices from the batch fake; the queue's from the SQS fake."""

        def __init__(self):
            self.container, self.queue = FakeBatchPriceList(), SqsPriceList()

        def get_products(self, **kwargs):
            return (
                self.queue if kwargs["ServiceCode"] == "AWSQueueService" else self.container
            ).get_products(**kwargs)

    revision = _revision()
    trusted = TrustedPlanPricingContext.from_persisted_revision(
        revision, expected_sha256=_canonical_digest(revision)
    )
    evidence = evaluate_generated_plan_pricing(
        plan(),
        trusted_context=trusted,
        catalog=AwsPriceListCatalog(PriceList(), cache_ttl_seconds=0),
        captured_at=CAPTURED_AT,
    )
    assert evidence.status.value == "COMPLETE", [item.code for item in evidence.findings]
    lines = json.dumps(evidence.as_manifest_document())
    assert "AWS Fargate worker" in lines
    assert pricing_evidence_is_approval_eligible(
        evidence.as_manifest_document(),
        trusted_context=trusted,
        now=CAPTURED_AT + timedelta(minutes=1),
    )


def test_a_containerized_app_with_background_jobs_is_planned_as_a_container_service():
    from davdeploy.planner import AwsV1Planner
    from test_planner_decisions import spec

    assert (
        AwsV1Planner()
        .plan(spec(containerized=True, event_driven=True, capability_requirements=["jobs"]))
        .selected_candidate_id
        == "aws-app-runner"
    )
    assert (
        AwsV1Planner()
        .plan(spec(containerized=False, event_driven=True, capability_requirements=["jobs"]))
        .selected_candidate_id
        == "aws-lambda-api"
    )


def test_a_containerized_web_app_with_its_worker_and_cache_is_not_multi_service():
    from davdeploy.planner import AwsV1Planner
    from test_planner_decisions import spec

    # The model may call a web service and its worker "multiple services".
    assert (
        AwsV1Planner()
        .plan(spec(containerized=True, event_driven=True, multi_service=True,
                   capability_requirements=["cache", "jobs"]))
        .selected_candidate_id
        == "aws-app-runner"
    )


def test_add_on_capabilities_do_not_make_a_service_multi_service():
    from davdeploy.intent import SINGLE_SERVICE_ADD_ONS

    assert {"cache", "jobs", "relational_data", "speech_synthesis"} == SINGLE_SERVICE_ADD_ONS
