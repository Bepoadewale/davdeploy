"""Bounded model selection for deterministic blueprints, not execution authority.

Callers must establish artifact provenance and all context values before use.
The hosted plan worker supplies those bindings and remains responsible for
the exact saved-plan approval and apply boundaries.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from davdeploy.contracts import ModelPurpose, ModelRequest, ModelResponse, TenantScope
from davdeploy.generated_deployment_contract import GeneratedDeploymentProposal
from davdeploy.model_gateway import (
    FallbackModelGateway,
    ModelCallPolicy,
    ModelGateway,
    ModelGatewayUnavailable,
    guarded_generate_structured,
    model_input_digest,
)
from davdeploy.nova_blueprints import (
    BlueprintContext,
    BlueprintSelection,
    compile_blueprint,
    validate_blueprint_context,
)
from davdeploy.terraform_generation import _generation_failure, generation_context_digest

NOVA_BLUEPRINT_SELECTION_PROMPT_VERSION = "nova-blueprint-selection-v11"
_RATIONALE_MAX = 500
_NOSQL_BLUEPRINT = "serverless-api-data-async-v1"
_POSTGRES_BLUEPRINT = "serverless-api-postgres-async-v1"
_CONTAINER_BLUEPRINT = "container-web-service-v1"
_CONTAINER_POSTGRES_BLUEPRINT = "container-postgres-v1"
_CONTAINER_WORKER_BLUEPRINT = "container-worker-queue-v1"
_STATIC_SITE_BLUEPRINT = "static-website-v1"
_VM_BLUEPRINT = "vm-web-service-v1"
_EKS_BLUEPRINT = "eks-web-service-v1"


def required_blueprint(context: BlueprintContext) -> str:
    """The packaged artifact and trusted capabilities fix the blueprint, never the model."""
    if context.virtual_machine:
        return _VM_BLUEPRINT
    if context.kubernetes:
        return _EKS_BLUEPRINT
    if context.container_image is not None:
        if "relational_data" in context.required_capabilities:
            return _CONTAINER_POSTGRES_BLUEPRINT
        return _CONTAINER_WORKER_BLUEPRINT if "jobs" in context.required_capabilities else _CONTAINER_BLUEPRINT
    if context.static_site is not None:
        return _STATIC_SITE_BLUEPRINT
    return _POSTGRES_BLUEPRINT if "relational_data" in context.required_capabilities else _NOSQL_BLUEPRINT


_GPU_SELECTION_TASK = (
    "Decide whether the one blueprint offered fits the workload, and size it. It runs the "
    "repository's own container image, built from its Dockerfile, with every GPU attached on one "
    "EC2 g4dn.xlarge (an NVIDIA T4 with 16 GB of GPU memory) behind a CloudFront HTTPS endpoint, "
    "and nothing else. Choose it only if the application is one web service that serves a model "
    "on the GPU and needs no managed database, storage or queue; otherwise choose unsupported. "
    "The approved plan's module list names every candidate the planner considered, not the "
    "modules to build. Set memory_mb to 512 (the instance size is fixed), and timeout_seconds to "
    "the longest one HTTP request should take, a whole number from 1 to 60. Keep rationale to "
    "one or two sentences, under 300 characters.")


def _add_on_note(context: BlueprintContext) -> str:
    """The container add-ons the trusted capabilities include, which the blueprint also builds."""
    if context.container_image is None or context.virtual_machine or context.kubernetes:
        return ""
    added = [text for capability, text in (
        ("cache", "a private Valkey (Redis-compatible) cache"),
        ("identity", "a Cognito user pool for the app's users to sign up and sign in"),
        ("file_storage", "a private S3 bucket for authenticated uploads"),
        ("jobs", "an SQS queue and a worker task running the image's declared command"),
    ) if capability in context.required_capabilities]
    return (" The blueprint also provides " + " and ".join(added)
            + "; these are part of the offer, not reasons to choose unsupported.") if added else ""


def _selection_task(expected: str, with_table: bool = False) -> str:
    if expected == _STATIC_SITE_BLUEPRINT:
        return ("Decide whether the one blueprint offered fits the workload. It serves the "
                "repository's built static files (HTML, CSS, JavaScript, images) from a private "
                "S3 bucket through one CloudFront distribution on its own HTTPS domain, and "
                "nothing else: no server code, database, queue or login. Choose it only if the "
                "application is a static website or single-page app; otherwise choose "
                "unsupported. The approved plan's module list names every candidate the planner "
                "considered, not the modules to build. Nothing runs, so set memory_mb to 128 and "
                "timeout_seconds to 30. Keep rationale to one or two sentences, under 300 characters.")
    if expected == _CONTAINER_POSTGRES_BLUEPRINT:
        return ("Decide whether the one blueprint offered fits the workload, and size it. "
                "It runs the repository's own container image, built from its Dockerfile, as one "
                "ECS Express service with a public HTTPS endpoint, plus one private Aurora "
                "PostgreSQL database reachable only from that service. Choose it only if the "
                "application is one web service whose data lives in PostgreSQL; trusted capabilities "
                "may add private uploads, sign-in, cache and a worker as described below. Otherwise "
                "choose unsupported. The approved plan's "
                "module list names every candidate the planner considered, not the modules to "
                "build. Set memory_mb to 512 or 1024 for the container, and timeout_seconds to "
                "the longest one HTTP request should take, a whole number from 1 to 120. "
                "Keep rationale to one or two sentences, under 300 characters.")
    if expected == _CONTAINER_WORKER_BLUEPRINT:
        return ("Decide whether the one blueprint offered fits the workload, and size it. "
                "It runs the repository's own container image, built from its Dockerfile, as one "
                "ECS Express web service with a public HTTPS endpoint, plus one SQS job queue and "
                "one background worker task that runs the image's declared worker command. Choose "
                "it only if the application is one web service that hands work to a background "
                "worker through a queue and needs no database or other managed storage; otherwise "
                "choose unsupported. The approved plan's module list names every candidate the "
                "planner considered, not the modules to build. Set memory_mb to 512 or 1024 for the "
                "web container, and timeout_seconds to the longest one HTTP request should take, a "
                "whole number from 1 to 120. Keep rationale to one or two sentences, under 300 characters.")
    if expected == _EKS_BLUEPRINT:
        return ("Decide whether the one blueprint offered fits the workload. It runs the repository's own "
                "container image, built from its Dockerfile, as one Kubernetes Deployment on an EKS Auto Mode "
                "cluster behind a load balancer and a CloudFront HTTPS endpoint, and nothing else. Choose it "
                "only if the application is one web service that needs Kubernetes and no managed database, "
                "storage or queue; otherwise choose unsupported. The approved plan's module list names every "
                "candidate the planner considered, not the modules to build. Set memory_mb to 512, and "
                "timeout_seconds to the longest one HTTP request should take, a whole number from 1 to 60. "
                "Keep rationale to one or two sentences, under 300 characters.")
    if expected == _VM_BLUEPRINT:
        return ("Decide whether the one blueprint offered fits the workload, and size it. "
                "It runs the repository's own container image, built from its Dockerfile, with "
                "Docker on one EC2 virtual machine behind a CloudFront HTTPS endpoint, and nothing "
                "else. Choose it only if the application is one web service that needs a whole "
                "host or long-running processes and no managed database, storage or queue; "
                "otherwise choose unsupported. The approved plan's module list names every "
                "candidate the planner considered, not the modules to build. Set memory_mb to 512 "
                "or 1024 for the machine, and timeout_seconds to the longest one HTTP request "
                "should take, a whole number from 1 to 60. Keep rationale to one or two "
                "sentences, under 300 characters.")
    if expected == _CONTAINER_BLUEPRINT:
        return ("Decide whether the one blueprint offered fits the workload, and size it. "
                "It runs the repository's own container image, built from its Dockerfile, as one "
                "ECS Express service with a public HTTPS endpoint, and nothing else. Choose it "
                "only if the application is one stateless web service that needs no managed "
                "database, storage or queue; otherwise choose unsupported. The approved plan's "
                "module list names every candidate the planner considered, not the modules to "
                "build. Set memory_mb to 512 or 1024 for the container, and timeout_seconds to "
                "the longest one HTTP request should take, a whole number from 1 to 120. "
                "Keep rationale to one or two sentences, under 300 characters.")
    return ("Decide whether the one blueprint offered fits the workload, and size it. "
            "It provides a serverless HTTP API, object storage, an SQS queue and "
            + ("PostgreSQL through the Aurora Data API" + (" and a DynamoDB table" if with_table else "")
               if expected == _POSTGRES_BLUEPRINT else "a DynamoDB table")
            + ". Choose it only if one Python handler serves HTTP and SQS events; "
            "otherwise choose unsupported. The approved plan's module list names every "
            "candidate the planner considered, not the modules to build. "
            "Set memory_mb to one of 128, 256, 512 or 1024, and timeout_seconds to the "
            "Lambda timeout for one request, a whole number from 1 to 120 (the plan's "
            "usage durations are in milliseconds and are not timeouts). "
            "Keep rationale to one or two sentences, under 300 characters.")


class SelectionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    blueprint: Literal["serverless-api-data-async-v1", "serverless-api-postgres-async-v1",
                       "container-web-service-v1", "container-postgres-v1", "container-worker-queue-v1",
                       "static-website-v1", "vm-web-service-v1", "eks-web-service-v1", "unsupported"]
    memory_mb: Literal[128, 256, 512, 1024]
    timeout_seconds: int = Field(ge=1, le=120)
    rationale: str = Field(min_length=1, max_length=500)


@dataclass(frozen=True)
class BlueprintGenerationResult:
    proposal: GeneratedDeploymentProposal
    response: ModelResponse


def _validate_selection_binding(
    approved_plan: dict[str, Any], tenant: TenantScope, context: BlueprintContext,
) -> None:
    validate_blueprint_context(context)
    if tenant.project_id != context.project_id or tenant.organization_id != context.organization_id:
        raise ValueError("blueprint project does not match the tenant scope")
    target = approved_plan.get("target")
    if not isinstance(target, dict):
        raise TypeError("blueprint target does not match the source revision")
    if context.context_sha256 != generation_context_digest(approved_plan, context.revision_id):
        raise ValueError("blueprint context does not match the source revision")
    architecture = approved_plan.get("architecture")
    capabilities = architecture.get("required_capabilities") if isinstance(architecture, dict) else None
    if (not isinstance(capabilities, list) or not all(isinstance(value, str) for value in capabilities)
            or set(capabilities) != set(context.required_capabilities)):
        raise ValueError("blueprint capabilities do not match the source revision")
    if (target.get("account_id") != context.account_id or target.get("region") != context.region
            or target.get("environment_id") != context.environment_id):
        raise ValueError("blueprint target does not match the source revision")


def _bounded_rationale(output: Any) -> Any:
    """Shorten only the free-text audit note; every other field stays strict.

    Nova 2 Lite chose the right blueprint in hosted run 68809ec9 but wrote a
    rationale past the schema's 500 characters, which rejected the whole
    answer. The rationale carries no authority.
    """
    if isinstance(output, dict) and isinstance(output.get("rationale"), str):
        text = " ".join(output["rationale"].split())
        if len(text) > _RATIONALE_MAX:
            return {**output, "rationale": text[: _RATIONALE_MAX - 3].rstrip() + "..."}
    return output


def select_blueprint(
    *, gateway: ModelGateway, model_id: str, approved_plan: dict[str, Any],
    tenant: TenantScope, context: BlueprintContext, timeout_seconds: int = 60,
) -> BlueprintGenerationResult:
    """Ask the model only for bounded parameters and compile using trusted context."""
    _validate_selection_binding(approved_plan, tenant, context)
    expected = required_blueprint(context)
    document = {
        "task": _GPU_SELECTION_TASK if context.gpu else _selection_task(
            expected, with_table="nosql_data" in context.required_capabilities) + _add_on_note(context),
        "offered_blueprint": expected,
        "approved_plan": approved_plan,
    }
    request = ModelRequest(
        tenant=tenant, purpose=ModelPurpose.TERRAFORM_GENERATION, provider="bedrock",
        model=model_id, prompt_version=NOVA_BLUEPRINT_SELECTION_PROMPT_VERSION,
        input_digest=model_input_digest(document), timeout_seconds=timeout_seconds,
        max_output_tokens=512, data_policy="bedrock-no-training",
    )
    schema = SelectionResponse.model_json_schema()
    schema["properties"]["blueprint"] = {
        **schema["properties"]["blueprint"], "enum": [expected, "unsupported"],
    }
    active_gateway = gateway.primary if isinstance(gateway, FallbackModelGateway) else gateway
    try:
        response = guarded_generate_structured(
            active_gateway, request, document, schema,
            ModelCallPolicy(max_output_tokens=512, max_timeout_seconds=timeout_seconds,
                            allowed_providers=frozenset({"bedrock"}),
                            allowed_data_policies=frozenset({"bedrock-no-training"})),
        )
    except ModelGatewayUnavailable as error:
        raise _generation_failure(
            "Blueprint selection could not reach its configured provider.", [],
            additional_usage=error.usage, additional_evidence=error.evidence,
            attempt_count=1, failure_code=error.failure_code or "model_gateway_unavailable",
            outcome_uncertain=error.outcome_uncertain,
            provider_error_category=error.provider_error_category,
            structured_response_category=error.structured_response_category,
        ) from None
    if response.request != request:
        raise _generation_failure("Blueprint response did not match its bound request.", [response],
                                  failure_code="request_binding_mismatch") from None
    try:
        selected = SelectionResponse.model_validate(_bounded_rationale(response.output))
    except ValidationError:
        raise _generation_failure("Blueprint selection did not match its bounded schema.", [response]) from None
    if selected.blueprint == "unsupported":
        raise _generation_failure("Workload is not supported by the available blueprint.", [response]) from None
    if selected.blueprint != expected:
        raise _generation_failure(
            "Blueprint selection chose a blueprint the workload did not request.", [response],
        ) from None
    proposal = compile_blueprint(BlueprintSelection.model_validate(selected.model_dump()), context)
    return BlueprintGenerationResult(proposal=proposal, response=response)
