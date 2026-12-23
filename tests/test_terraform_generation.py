from __future__ import annotations

import json
import re
from copy import deepcopy

import pytest
from davdeploy.contracts import EvidenceKind, EvidenceRef, ModelResponse, ModelUsage, TenantScope
from davdeploy.generated_deployment_contract import (
    DatabaseRoundTripAssertion,
    EventProcessingAssertion,
    GeneratedDeploymentProposal,
    QueueRoundTripAssertion,
    StorageRoundTripAssertion,
)
from davdeploy.model_gateway import (
    BedrockNovaGateway,
    FallbackModelGateway,
    ModelGatewayUnavailable,
    NovaGatewayConfig,
    model_input_digest,
)
from davdeploy.nova_contract_generation import (
    normalize_generated_resource_ids,
    normalize_iam_role_lambda_arn_reference,
    normalize_iam_role_policy_name_reference,
    normalize_lambda_apigatewayv2_invoke_arn_reference,
)
from davdeploy.nova_plan_access import SUPPORTED_PLAN_RESOURCE_TYPES
from davdeploy.terraform_generation import (
    _API_GATEWAY_ROUTE_HTTP_RESPONSE_GUIDANCE,
    _API_GATEWAY_ROUTE_TARGET_GUIDANCE,
    _API_GATEWAY_STAGE_DEPLOYMENT_GUIDANCE,
    _API_GATEWAY_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE,
    _API_GATEWAY_UNKNOWN_REFERENCE_OUTPUT_PRIORITY,
    _COMBINED_LAMBDA_SECRET_AND_ROLE_POLICY_BINDING_GUIDANCE,
    _COMBINED_LAMBDA_SECRET_VALUE_AND_BINDING_CONFLICT_GUIDANCE,
    _COMBINED_RDS_OUTPUT_AND_PROPOSAL_REPAIR_GUIDANCE,
    _COMBINED_RDS_PASSWORD_AND_RATIONALE_GUIDANCE,
    _COMBINED_RESOURCE_COMPLETENESS_AND_IDENTIFIERS_GUIDANCE,
    _COMBINED_SECRET_BINDING_AND_RATIONALE_GUIDANCE,
    _COMBINED_SECRET_RATIONALE_AND_PROPOSAL_REPAIR_GUIDANCE,
    _COMBINED_SECRET_RESOURCE_REPAIR_GUIDANCE,
    _CREDENTIAL_LOCATION_GUIDANCE,
    _DUPLICATE_RESOURCE_ID_GUIDANCE,
    _EMPTY_RESOURCE_LIST_GUIDANCE,
    _GRAPH_VALIDATION_FEEDBACK,
    _HEALTH_ASSERTION_OPERATION_GUIDANCE,
    _HEALTH_PAYLOAD_SIZE_GUIDANCE,
    _HEALTH_TARGET_COMPATIBILITY_GUIDANCE,
    _IAM_ROLE_LAMBDA_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE,
    _IAM_ROLE_POLICY_NAME_REFERENCE_PRIORITY,
    _IAM_ROLE_REFERENCE_GUIDANCE,
    _ID_PATTERN_GUIDANCE,
    _LAMBDA_API_GATEWAY_V2_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE,
    _LAMBDA_API_GATEWAY_V2_UNKNOWN_REFERENCE_OUTPUT_PRIORITY,
    _LAMBDA_CONTAINER_READINESS_GUIDANCE,
    _LAMBDA_EVENT_BINDING_GUIDANCE,
    _LAMBDA_EVENT_SOURCE_MAPPING_SECRET_REFERENCE_GUIDANCE,
    _LAMBDA_HEALTH_ASSERTION_EXAMPLES,
    _LAMBDA_HTTP_RESPONSE_GUIDANCE,
    _PLAN_ACCESS_FIELD_GUIDANCE,
    _PLAN_ACCESS_GUIDANCE,
    _PROPOSAL_EXTRA_CHILD_GUIDANCE,
    _RDS_SECRET_OUTPUT_AND_RESOURCE_COMPLETENESS_GUIDANCE,
    _RESOURCE_CREDENTIAL_CATEGORY_GUIDANCE,
    _RESOURCE_CREDENTIAL_GUIDANCE,
    _RESOURCE_GRAPH_GUIDANCE,
    _RESOURCE_LIST_GUIDANCE,
    _RESOURCE_NAME_GUIDANCE,
    _RESOURCE_OBJECT_SHAPE_GUIDANCE,
    _RESOURCE_OUTPUT_GUIDANCE,
    _RESOURCE_RATIONALE_TASK_GUIDANCE,
    _RESOURCE_REQUIRED_FIELD_GUIDANCE,
    _RESOURCE_TYPE_GUIDANCE,
    _SECRET_CONSUMER_BINDING_NOT_COMPILED_GUIDANCE,
    _SECRET_CONSUMER_ENVIRONMENT_REPAIR_GUIDANCE,
    _SECRET_CONSUMER_RESOURCE_TYPE_REPAIR_GUIDANCE,
    _SECRET_CONSUMER_ROLE_POLICY_TYPE_REPAIR_GUIDANCE,
    _SECRET_REFERENCE_LOCATION_GUIDANCE,
    _SECURITY_GROUP_RDS_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE,
    _TOP_LEVEL_PROPOSAL_WRAPPER_GUIDANCE,
    _UNCLASSIFIED_PROPOSAL_FIELD_GUIDANCE,
    _UNKNOWN_ARGUMENTS_FIELD_GUIDANCE,
    _UNKNOWN_REFERENCE_OUTPUT_NO_DECLARATIONS_GUIDANCE,
    NOVA_TERRAFORM_GENERATION_TASK,
    NOVA_TERRAFORM_PROMPT_VERSION,
    NovaTerraformGenerationFailed,
    NovaTerraformGenerator,
    ProposalValidationFeedback,
    _apply_combined_repair_guidance,
    _canonical_field_path,
    _duplicate_resource_id_repair_feedback,
    _is_canonical_feedback_path,
    _normalize_managed_rds_cluster_password,
    _normalize_nova_health_assertion_groups,
    _normalize_nova_health_assertion_operations,
    _normalize_nova_managed_rds_secret_consumers,
    _nova_terraform_tool_schema,
    _prioritize_secret_reference_location_feedback,
    _sanitize_pydantic_feedback,
    _unknown_reference_output_categories,
    _unwrap_nova_proposal_envelope,
    _validation_guidance,
    _validation_issue,
    generation_context_digest,
)
from pydantic import ValidationError


class RecordingGateway:
    provider = "bedrock"

    def __init__(self, output):
        self.output = output
        self.calls = []

    def complete(self, request, document):
        raise AssertionError("Terraform generation must use structured output")

    def generate_structured(self, request, document, output_schema=None):
        self.calls.append((request, document, output_schema))
        output = self.output(request, document) if callable(self.output) else self.output
        return ModelResponse(
            request=request,
            output=output,
            usage=ModelUsage(input_tokens=100, output_tokens=60, latency_ms=10),
        )

    def estimate_cost(self, request):
        return 0.0

    def validate_output(self, output):
        return True


def scope():
    return TenantScope(
        organization_id="org-demo",
        workspace_id="org-demo",
        project_id="project-demo",
        actor_id="user-founder",
    )


def proposal(request, document, *, arguments=None, source_revision="revision-123"):
    return {
        "contract_version": "1.1",
        "source_revision": source_revision,
        "context_digest": document["trusted_generation_context"]["context_digest"],
        "resources": [
            {
                "resource_id": "application",
                "resource_type": "aws_ecs_cluster",
                "name": "application",
                "arguments": arguments
                or {"name": "customer-application", "tags": {"ManagedBy": "davdeploy"}},
                "rationale": "Runs the proposed application workload.",
            }
        ],
        "requirements": {"region": document["trusted_generation_context"]["region"]},
        "assumptions": ["Application traffic is synthetic in the current plan."],
        "limitations": ["Provider schema and live plan checks are not yet connected."],
    }


def queue_lambda_event_proposal(_request, document, *, include_binding):
    output = proposal(None, document)
    resources = [
        {
            "resource_id": "work-queue",
            "resource_type": "aws_sqs_queue",
            "name": "work_queue",
            "arguments": {},
            "outputs": [{"name": "arn", "value_type": "aws_arn"}],
            "rationale": "Receives asynchronous application work.",
        },
        {
            "resource_id": "work-handler",
            "resource_type": "aws_lambda_function",
            "name": "work_processor",
            "arguments": {},
            "outputs": [{"name": "arn", "value_type": "aws_arn"}],
            "rationale": "Processes asynchronous application work.",
        },
    ]
    if include_binding:
        resources.append(
            {
                "resource_id": "queue-binding",
                "resource_type": "aws_lambda_event_source_mapping",
                "name": "queue_binding",
                "arguments": {
                    "event_source_arn": {
                        "kind": "resource_reference",
                        "resource_id": "work-queue",
                        "output_name": "arn",
                        "value_type": "aws_arn",
                    },
                    "function_name": {
                        "kind": "resource_reference",
                        "resource_id": "work-handler",
                        "output_name": "arn",
                        "value_type": "aws_arn",
                    },
                    "enabled": True,
                    "batch_size": 1,
                },
                "rationale": "Connects the declared work queue to its Lambda processor.",
            }
        )
    output["resources"] = resources
    output["health_assertions"] = [
        {
            "kind": "event_processing",
            "target_resource_id": "work-handler",
            "source_resource_id": "work-queue",
            "description": "A queued message is processed by the worker.",
        }
    ]
    return output


def generator(output):
    return NovaTerraformGenerator(
        gateway=RecordingGateway(output), max_output_tokens=800, timeout_seconds=30
    )


def test_nova_generation_uses_typed_contract_and_stays_plan_only():
    instance = generator(proposal)
    result = instance.generate(
        approved_plan={
            "summary": {"selected_profile": "aws-ecs-fargate"},
            "target": {"region": "us-east-1"},
        },
        tenant=scope(),
        source_revision="revision-123",
    )

    request, document, envelope_schema = instance.gateway.calls[0]
    assert set(envelope_schema) == {"type", "properties", "required", "additionalProperties"}
    assert envelope_schema["type"] == "object"
    assert envelope_schema["required"] == ["proposal"]
    assert set(envelope_schema["properties"]) == {"proposal"}
    assert envelope_schema["additionalProperties"] is False
    schema = envelope_schema["properties"]["proposal"]
    assert request.purpose.value == "terraform_generation"
    assert request.provider == "bedrock"
    assert request.prompt_version == NOVA_TERRAFORM_PROMPT_VERSION
    assert set(schema) == {"type", "properties", "required", "additionalProperties"}
    assert schema["type"] == "object"
    assert schema["additionalProperties"] is False
    assert {
        "contract_version",
        "source_revision",
        "context_digest",
        "resources",
        "requirements",
        "recovery",
        "cost_assumptions",
        "assumptions",
        "limitations",
    }.issubset(schema["required"])
    assert schema["properties"]["source_revision"]["enum"] == ["revision-123"]
    assert schema["properties"]["context_digest"]["enum"] == [
        document["trusted_generation_context"]["context_digest"]
    ]
    assert schema["properties"]["requirements"]["properties"]["region"]["enum"] == [
        "us-east-1"
    ]
    resource_properties = schema["properties"]["resources"]["items"]["properties"]
    assert next(iter(resource_properties)) == "rationale"
    assert resource_properties["rationale"]["type"] == "string"
    assert "minLength" not in resource_properties["rationale"]
    assert "maxLength" not in resource_properties["rationale"]
    assert schema["properties"]["resources"]["items"]["required"][0] == "rationale"
    assert "First field" in resource_properties["rationale"]["description"]
    assert "required capability" in resource_properties["rationale"]["description"]
    assert resource_properties["resource_id"]["pattern"] == r"^[a-z][a-z0-9-]{0,23}$"
    assert resource_properties["name"]["pattern"] == r"^[a-z][a-z0-9_]{0,62}$"
    assert resource_properties["resource_type"]["enum"] == sorted(
        SUPPORTED_PLAN_RESOURCE_TYPES
    )
    assert resource_properties["arguments"]["additionalProperties"] is True
    assert "Keep secret references" in resource_properties["arguments"]["description"]
    secret_binding = schema["properties"]["managed_rds_secret_consumers"]["items"]
    assert set(secret_binding["required"]) == {
        "database_resource_id",
        "lambda_resource_id",
        "role_policy_resource_id",
        "environment_variable_name",
    }
    assert (
        secret_binding["properties"]["role_policy_resource_id"]["description"]
        == (
            "ID of an existing inline aws_iam_role_policy, not a policy or attachment."
        )
    )
    assert secret_binding["properties"]["environment_variable_name"]["description"] == (
        "Existing Lambda `_SECRET_ARN` variable; omit from arguments."
    )
    assert "managed_rds_secret_consumers" not in schema["required"]
    assert "health_assertions" in schema["properties"]
    assert schema["properties"]["health_assertions"]["items"]["additionalProperties"] is False
    generic_kinds = {
        "http_response",
        "tls_certificate",
        "storage_roundtrip",
        "database_roundtrip",
        "queue_roundtrip",
        "container_readiness",
        "dns_resolution",
    }
    assert set(schema["properties"]["health_assertions"]["items"]["properties"]["kind"]["enum"]) == generic_kinds
    assert "cleanup_required" not in schema["properties"]["health_assertions"]["items"]["properties"]
    special_kinds = {
        "event_processing",
        "retrieval_groundedness",
        "inference_response",
        "network_connectivity",
    }
    assert all(f"{kind}_assertions" in schema["properties"] for kind in special_kinds)
    event_schema = schema["properties"]["event_processing_assertions"]["items"]
    assert "source_resource_id" in event_schema["required"]
    assert "fixture_case_id" not in event_schema["properties"]
    assert "fixture_case_id" in schema["properties"]["retrieval_groundedness_assertions"][
        "items"
    ]["required"]
    assert "fixture_case_id" in schema["properties"]["inference_response_assertions"][
        "items"
    ]["required"]
    assert schema["properties"]["event_processing_assertions"]["items"]["additionalProperties"] is False
    for kind in special_kinds:
        assert "cleanup_required" not in schema["properties"][f"{kind}_assertions"]["items"]["properties"]
    assert "synthetic-rag-smoke-v1" in document["task"]
    assert "synthetic-inference-smoke-v1" in document["task"]
    assert len(json.dumps(schema, separators=(",", ":"))) < 7_500
    assert "$defs" not in schema and "$ref" not in json.dumps(schema)
    assert document["task"].startswith(_TOP_LEVEL_PROPOSAL_WRAPPER_GUIDANCE)
    assert "omit `arguments.policy` entirely" in document["task"]
    assert "use its selected entry in architecture.module_contracts" in document["task"]
    assert "do not add every possible resource from a module contract" in document["task"]
    assert "never return an empty or partial graph as complete" in document["task"]
    assert "Highest-priority repair rule:" in document["task"]
    assert _COMBINED_SECRET_RESOURCE_REPAIR_GUIDANCE in document["task"]
    assert _RDS_SECRET_OUTPUT_AND_RESOURCE_COMPLETENESS_GUIDANCE in document["task"]
    assert document["task"].index("Highest-priority repair rule:") < document["task"].index(
        "Generate the smallest complete typed deployment proposal"
    )
    assert "^[a-z][a-z0-9_]{0,62}$" in document["task"]
    assert "Do not use hyphens, uppercase letters, spaces, or punctuation" in document["task"]
    assert "^[a-z][a-z0-9-]{0,23}$" in document["task"]
    assert "resource_id=db-primary with name=primary_database" in document["task"]
    assert "Never copy a hyphenated resource_id" in document["task"]
    assert "source_resource_id only for event_processing" in document["task"]
    assert "network_connectivity_assertions" in document["task"]
    assert "Do not mix fields between assertion kinds" in document["task"]
    assert "copy every reference exactly from its declared resource_id" in document["task"]
    assert "final graph consistency pass" in document["task"]
    assert "exact same value_type as that output" in document["task"]
    assert "Check the whole graph again after every repair" in document["task"]
    assert "Never use underscores, uppercase, spaces, dots, slashes" in document["task"]
    assert "managed_rds_secret_consumers" in document["task"]
    assert "Put every typed proposal field" in document["task"]
    assert "`resources`" in document["task"]
    assert "Do not put any of those fields beside it at the root" in document["task"]
    assert '"database_resource_id":"db-primary"' in document["task"]
    assert "do not author these nested reference objects in `arguments`" in document["task"]
    assert '"kind":"resource_reference","resource_id":"db"' not in document["task"]
    assert "Lambda `_SECRET_ARN` reference pattern" not in document["task"]
    assert "omit `cleanup_required`" in document["task"]
    assert "declared secret_reference output" in document["task"]
    assert '"manage_master_user_password":true' in document["task"]
    assert (
        "`aws_rds_cluster` database, `aws_lambda_function`, inline `aws_iam_role_policy`"
        in document["task"]
    )
    assert (
        "role_policy_resource_id` to the inline role policy (not `aws_iam_policy`)"
        in document["task"]
    )
    assert "payload_size_bytes only for storage_roundtrip or queue_roundtrip" in document["task"]
    assert "integer from 1 to 4096 inclusive" in document["task"]
    assert "http_response use max_response_bytes" in document["task"]
    assert "inference_response use minimum_response_bytes" in document["task"]
    assert "Treat resource IDs and references as short machine keys" in document["task"]
    assert "fixed vocabulary: api, web, app, db, files, bucket, table, queue" in document["task"]
    assert "append a numeric suffix such as -2 or -3" in document["task"]
    assert "stay within 24 characters" in document["task"]
    assert "without weakening customer requirements or inventing resource IDs" in document["task"]
    assert NOVA_TERRAFORM_PROMPT_VERSION == "terraform-nova2-contract-v114"
    assert "master_user_secret[0].secret_arn" in document["task"]
    assert _HEALTH_TARGET_COMPATIBILITY_GUIDANCE in document["task"]
    assert _LAMBDA_HEALTH_ASSERTION_EXAMPLES in document["task"]
    assert "arguments.event_source_arn" in document["task"]
    assert "arguments.function_name" in document["task"]
    assert '"value_type":"aws_arn"' in document["task"]
    assert "every `http_response` target is an `aws_apigatewayv2_stage`" in document["task"]
    assert _API_GATEWAY_ROUTE_TARGET_GUIDANCE in document["task"]
    assert _API_GATEWAY_STAGE_DEPLOYMENT_GUIDANCE in document["task"]
    assert "aws_security_group -> aws_rds_cluster" in document["task"]
    assert "rds_vpc_security_group_ids" in document["task"]
    assert "'name':'id','value_type':'resource_name'" in document["task"]
    assert "vpc_security_group_ids list" in document["task"]
    assert _IAM_ROLE_REFERENCE_GUIDANCE in document["task"]
    assert "the optional deployment resource and `deployment_id` may be omitted together" in document["task"]
    assert "compiler adds the fixed `integrations/` prefix" in document["task"]
    assert "database_roundtrip: aws_db_instance, aws_dynamodb_table, aws_rds_cluster" in document["task"]

    assert "target the declared aws_db_instance or aws_rds_cluster resource itself" in document["task"]
    assert _LAMBDA_CONTAINER_READINESS_GUIDANCE in document["task"]
    assert "credential-bearing connection string" in document["task"]
    assert "do not embed a username/password in `DATABASE_URL`" in document["task"]
    assert "fixed role-policy grant" in document["task"]
    assert "exact RDS ownership and cluster tags" in document["task"]
    assert "report the limitation instead of inventing a value" in document["task"]
    assert "secret_reference_location" in document["task"]
    assert "preserve its existing source and function bindings" in document["task"]
    assert "remove every `secret_reference` object from all resource `arguments`" in document["task"]
    assert "Preserve the declared database, Lambda, role-policy resources" in document["task"]
    assert "This typed binding is the only model-authored description of the link" in document["task"]
    assert "omit `arguments.policy` entirely" in document["task"]
    assert "credential_value_category" in document["task"]
    assert "do not repeat either" in document["task"]
    assert "SQS queue output arn/aws_arn" in document["task"]
    assert "do not create a model-authored secret_reference object" in document["task"]
    assert "RDS output master_user_secret[0].secret_arn/secret_reference" not in document["task"]
    assert "report the limitation instead of inventing a resource" in document["task"]
    assert document["trusted_generation_context"]["context_digest"] == generation_context_digest(
        {
            "summary": {"selected_profile": "aws-ecs-fargate"},
            "target": {"region": "us-east-1"},
        },
        "revision-123",
    )
    assert request.input_digest == model_input_digest(document)
    assert "provider, provisioner, connection, backend" in document["task"]
    assert "contract_version to 1.1" in document["task"]
    assert "not evidence that a check ran" in document["task"]
    assert schema["additionalProperties"] is False
    assert (
        schema["properties"]["resources"]["items"]["properties"]["arguments"][
            "additionalProperties"
        ]
        is True
    )
    assert result.proposal.source_revision == "revision-123"
    assert result.proposal.resources[0].resource_type == "aws_ecs_cluster"
    rendered = instance.terraform_json(result.proposal)
    assert rendered["resource"]["aws_ecs_cluster"]["application"]["name"] == "customer-application"


def test_nova_generation_accepts_only_bounded_exact_proposal_envelopes():
    def wrapped(_request, document):
        return {"proposal": proposal(_request, document, source_revision="wrapped-proposal")}

    instance = generator(wrapped)
    result = instance.generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="wrapped-proposal",
    )

    assert result.proposal.source_revision == "wrapped-proposal"
    sample = proposal(
        None,
        {"trusted_generation_context": {"context_digest": "a" * 64, "region": "us-east-1"}},
    )
    wrapped_sample = {"proposal": sample}
    assert _unwrap_nova_proposal_envelope(wrapped_sample) is sample
    duplicated_fields = {"proposal": sample, **sample}
    assert _unwrap_nova_proposal_envelope(duplicated_fields) is sample
    nested = sample
    for _ in range(5):
        nested = {"proposal": nested}
    assert _unwrap_nova_proposal_envelope(nested) is sample
    too_deep = {"proposal": nested}
    normalized_too_deep = _unwrap_nova_proposal_envelope(too_deep)
    assert normalized_too_deep == {"proposal": sample}
    with pytest.raises(ValidationError):
        GeneratedDeploymentProposal.model_validate(normalized_too_deep)
    extra = {"proposal": sample, "extra": True}
    assert _unwrap_nova_proposal_envelope(extra) is extra
    with pytest.raises(ValidationError):
        GeneratedDeploymentProposal.model_validate(_unwrap_nova_proposal_envelope(extra))
    mismatched_duplicate = {
        "proposal": sample,
        **sample,
        "source_revision": "untrusted-revision-value",
    }
    assert _unwrap_nova_proposal_envelope(mismatched_duplicate) is mismatched_duplicate
    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(
            _unwrap_nova_proposal_envelope(mismatched_duplicate)
        )
    feedback = _sanitize_pydantic_feedback(error.value, mismatched_duplicate)
    assert feedback[0]["issue"] == "proposal_wrapper_sibling_mismatch"
    assert "untrusted-revision-value" not in repr(feedback)
    assert _unwrap_nova_proposal_envelope(sample) is sample


def test_excessive_proposal_envelope_depth_gets_a_fixed_safe_issue():
    sample = proposal(
        None,
        {"trusted_generation_context": {"context_digest": "a" * 64, "region": "us-east-1"}},
    )
    nested = sample
    for _ in range(6):
        nested = {"proposal": nested}
    normalized = _unwrap_nova_proposal_envelope(nested)
    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(normalized)

    feedback = _sanitize_pydantic_feedback(error.value, normalized)
    wrapper_error = next(
        item for item in feedback if (item["code"], item["field"]) == ("extra_forbidden", "proposal")
    )
    assert wrapper_error["issue"] == "proposal_wrapper_depth_exceeded"
    assert wrapper_error["guidance"] == _TOP_LEVEL_PROPOSAL_WRAPPER_GUIDANCE
    assert "proposal_wrapper_depth_exceeded" in wrapper_error["guidance"]


def test_unrecognized_residual_proposal_wrapper_gets_a_fixed_safe_issue():
    sample = proposal(
        None,
        {"trusted_generation_context": {"context_digest": "a" * 64, "region": "us-east-1"}},
    )
    nested = sample
    for _ in range(7):
        nested = {"proposal": nested}
    normalized = _unwrap_nova_proposal_envelope(nested)
    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(normalized)

    feedback = _sanitize_pydantic_feedback(error.value, normalized)
    expected_feedback = [
        {
            "code": "extra_forbidden",
            "field": "proposal",
            "issue": "proposal_wrapper_inner_shape_unrecognized",
            "guidance": _TOP_LEVEL_PROPOSAL_WRAPPER_GUIDANCE,
        }
    ]
    assert feedback == expected_feedback
    failure = NovaTerraformGenerationFailed(
        "safe failure",
        attempt_count=1,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=tuple(feedback),
    )
    assert failure.validation_feedback == tuple(expected_feedback)


def test_top_level_proposal_wrapper_feedback_is_explicit():
    assert _validation_guidance("extra_forbidden", "proposal") == (
        _TOP_LEVEL_PROPOSAL_WRAPPER_GUIDANCE
    )


def test_unclassified_extra_proposal_field_gets_fixed_safe_feedback():
    private_marker = "private_unclassified_proposal_value"
    output = proposal(
        None,
        {"trusted_generation_context": {"context_digest": "a" * 64, "region": "us-east-1"}},
    )
    output["proposal"] = private_marker
    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(output)

    feedback = _sanitize_pydantic_feedback(error.value, normalized_output=None)
    extra = next(item for item in feedback if item["field"] == "proposal")
    assert extra == {
        "code": "extra_forbidden",
        "field": "proposal",
        "issue": "proposal_field_extra_unclassified",
        "guidance": _UNCLASSIFIED_PROPOSAL_FIELD_GUIDANCE,
    }
    assert private_marker not in repr(feedback)


def test_combined_rds_output_rationale_and_unclassified_wrapper_feedback_is_complete():
    private_marker = "private_proposal_payload_marker"
    output = proposal(
        None,
        {"trusted_generation_context": {"context_digest": "a" * 64, "region": "us-east-1"}},
    )
    output["resources"] = [
        {
            "resource_id": "db",
            "resource_type": "aws_rds_cluster",
            "name": "primary_database",
            "arguments": {"manage_master_user_password": True},
            "outputs": [{"name": "secret", "value_type": "secret_reference"}],
            "rationale": "Stores the workload's relational data.",
        },
        {
            "resource_id": "api",
            "resource_type": "aws_lambda_function",
            "name": "api",
            "arguments": {},
        },
        {
            "resource_id": "api-secret-access",
            "resource_type": "aws_iam_role_policy",
            "name": "api_secret_access",
            "arguments": {
                "role": {
                    "kind": "resource_reference",
                    "resource_id": "api-role",
                    "output_name": "arn",
                    "value_type": "aws_arn",
                }
            },
        },
    ]
    output["proposal"] = private_marker
    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(output)

    feedback = _sanitize_pydantic_feedback(error.value, normalized_output=None)
    unsupported = next(
        item for item in feedback if item.get("issue") == "unsupported_secret_output"
    )
    rationales = [
        item for item in feedback
        if item.get("code") == "missing" and item.get("field") == "resources[*].rationale"
    ]
    wrapper = next(item for item in feedback if item.get("field") == "proposal")
    assert unsupported["guidance"] == _RESOURCE_OUTPUT_GUIDANCE
    assert len(rationales) == 2
    assert wrapper["issue"] == "proposal_field_extra_unclassified"
    assert wrapper["guidance"] == _COMBINED_RDS_OUTPUT_AND_PROPOSAL_REPAIR_GUIDANCE
    assert '"name":"master_user_secret[0].secret_arn"' in wrapper["guidance"]
    assert "nonempty `rationale` to each resource" in wrapper["guidance"]
    assert private_marker not in repr(feedback)


@pytest.mark.parametrize(
    ("resource_type", "output_name", "managed_password", "expected_categories"),
    [
        (
            "aws_s3_bucket",
            "master_user_secret[0].secret_arn",
            True,
            ["secret_output_resource_type_unsupported"],
        ),
        (
            "aws_rds_cluster",
            "database_secret",
            True,
            ["secret_output_name_unsupported"],
        ),
        (
            "aws_rds_cluster",
            "master_user_secret[0].secret_arn",
            False,
            ["secret_output_managed_password_not_enabled"],
        ),
    ],
)
def test_unsupported_secret_output_feedback_has_bounded_cause(
    resource_type, output_name, managed_password, expected_categories
):
    output = proposal(
        None,
        {"trusted_generation_context": {"context_digest": "a" * 64, "region": "us-east-1"}},
    )
    output["resources"] = [
        {
            "resource_id": "private-resource-id",
            "resource_type": resource_type,
            "name": "primary_resource",
            "arguments": {"manage_master_user_password": managed_password},
            "outputs": [
                {"name": output_name, "value_type": "secret_reference", "sensitive": True}
            ],
            "rationale": "Supports the selected application requirement.",
        }
    ]
    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(output)

    feedback = _sanitize_pydantic_feedback(error.value, output)
    failure = NovaTerraformGenerationFailed(
        "safe failure",
        attempt_count=1,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=tuple(feedback),
    )
    unsupported = next(
        item
        for item in failure.validation_feedback
        if item.get("issue") == "unsupported_secret_output"
    )
    assert unsupported["secret_output_issue_categories"] == expected_categories
    assert "private-resource-id" not in repr(failure.validation_feedback)
    assert "database_secret" not in repr(failure.validation_feedback)


def test_combined_secret_rationale_and_unclassified_wrapper_feedback_is_complete():
    feedback = [
        {
            "code": "value_error",
            "field": "resources[*].arguments",
            "issue": "invalid_secret_reference_location",
            "secret_reference_location": "lambda_other_argument",
        },
        {
            "code": "value_error",
            "field": "resources[*].arguments",
            "issue": "invalid_secret_reference_location",
            "secret_reference_location": "non_lambda_resource",
        },
        {"code": "missing", "field": "resources[*].rationale"},
        {"code": "missing", "field": "resources[*].rationale"},
        {
            "code": "extra_forbidden",
            "field": "proposal",
            "issue": "proposal_field_extra_unclassified",
            "guidance": _UNCLASSIFIED_PROPOSAL_FIELD_GUIDANCE,
        },
    ]

    combined = _apply_combined_repair_guidance(feedback)
    wrapper = next(item for item in combined if item.get("field") == "proposal")
    assert wrapper["guidance"] == _COMBINED_SECRET_RATIONALE_AND_PROPOSAL_REPAIR_GUIDANCE
    assert '"name":"master_user_secret[0].secret_arn"' in wrapper["guidance"]
    assert "managed_rds_secret_consumers" in wrapper["guidance"]
    assert "nonempty `rationale` to every resource" in wrapper["guidance"]
    assert len(combined) == 5
    assert {item.get("secret_reference_location") for item in combined} == {
        "lambda_other_argument",
        "non_lambda_resource",
        None,
    }
    assert "private_proposal_payload_marker" not in repr(combined)
    failure = NovaTerraformGenerationFailed(
        "safe failure",
        attempt_count=2,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=tuple(combined),
    )
    persisted_wrapper = next(
        item for item in failure.validation_feedback if item.get("field") == "proposal"
    )
    assert persisted_wrapper["guidance"] == _COMBINED_SECRET_RATIONALE_AND_PROPOSAL_REPAIR_GUIDANCE


def test_lambda_secret_location_and_inline_policy_type_errors_share_one_repair():
    feedback = [
        {
            "code": "value_error",
            "field": "resources[*].arguments",
            "issue": "invalid_secret_reference_location",
            "secret_reference_location": "lambda_other_argument",
            "observed_resource_type": "aws_lambda_function",
            "guidance": _SECRET_REFERENCE_LOCATION_GUIDANCE["lambda_other_argument"],
        },
        {
            "code": "value_error",
            "field": "managed_rds_secret_consumers",
            "issue": "secret_consumer_binding_not_compiled",
            "secret_binding_issue_categories": ["role_policy_resource_type_mismatch"],
            "guidance": _SECRET_CONSUMER_RESOURCE_TYPE_REPAIR_GUIDANCE,
        },
    ]

    combined = _apply_combined_repair_guidance(feedback)

    assert len(combined) == 2
    assert all(
        item["guidance"] == _COMBINED_LAMBDA_SECRET_AND_ROLE_POLICY_BINDING_GUIDANCE
        for item in combined
    )
    guidance = combined[0]["guidance"]
    assert "every Lambda argument" in guidance
    assert "already-declared inline `aws_iam_role_policy`" in guidance
    assert "not an `aws_iam_policy`" in guidance
    assert "do not change or invent resource IDs" in guidance
    assert "preserve the graph" in guidance
    failure = NovaTerraformGenerationFailed(
        "safe failure",
        attempt_count=5,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=tuple(combined),
    )
    assert "resource-id" not in repr(failure.validation_feedback)
    assert len(failure.validation_feedback) == 2


def test_lambda_secret_value_and_bound_environment_conflict_share_one_repair():
    feedback = [
        {
            "code": "value_error",
            "field": "resources[*].arguments",
            "issue": "credential_value",
            "credential_value_category": "secret_field",
            "credential_location_category": "resource_argument",
            "observed_resource_type": "aws_lambda_function",
        },
        {
            "code": "value_error",
            "field": "resources[*].arguments",
            "issue": "credential_value",
            "credential_value_category": "secret_field",
            "credential_location_category": "resource_argument",
            "observed_resource_type": "aws_iam_role_policy",
        },
        {
            "code": "extra_forbidden",
            "field": "managed_rds_secret_consumers",
            "issue": "secret_consumer_binding_not_compiled",
            "secret_binding_issue_categories": [
                "lambda_bound_environment_variable_conflict"
            ],
        },
    ]

    combined = _apply_combined_repair_guidance(feedback)

    assert len(combined) == 3
    assert all(
        item["guidance"]
        == _COMBINED_LAMBDA_SECRET_VALUE_AND_BINDING_CONFLICT_GUIDANCE
        for item in combined
    )
    guidance = combined[0]["guidance"]
    assert "both Lambda and role-policy resource arguments" in guidance
    assert "do not copy, transform, or replace a secret with a placeholder" in guidance
    assert "Omit that binding-selected variable key entirely" in guidance
    assert "preserve unrelated environment variables" in guidance
    assert "omit `arguments.policy` entirely" in guidance
    assert "Do not add/remove resources" in guidance
    assert "private_secret_value_marker" not in guidance
    failure = NovaTerraformGenerationFailed(
        "safe failure",
        attempt_count=5,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=tuple(combined),
    )
    assert len(failure.validation_feedback) == 3


def test_combined_resource_rationale_and_identifier_guidance_is_complete_and_value_free():
    private_marker = "private_resource_label_marker"
    feedback = [
        {
            "code": "missing",
            "field": "resources[*].rationale",
            "guidance": _RESOURCE_REQUIRED_FIELD_GUIDANCE["rationale"],
        },
        {
            "code": "missing",
            "field": "resources[*].rationale",
            "guidance": _RESOURCE_REQUIRED_FIELD_GUIDANCE["rationale"],
        },
        {
            "code": "string_pattern_mismatch",
            "field": "resources[*].name",
            "guidance": _RESOURCE_NAME_GUIDANCE,
        },
        {
            "code": "string_pattern_mismatch",
            "field": "resources[*].resource_id",
            "guidance": _ID_PATTERN_GUIDANCE,
        },
        {
            "code": "extra_forbidden",
            "field": "health_assertions[*].operation",
            "guidance": _HEALTH_ASSERTION_OPERATION_GUIDANCE,
        },
    ]

    combined = _apply_combined_repair_guidance(feedback)
    resource_feedback = [
        item
        for item in combined
        if item.get("field") in {
            "resources[*].rationale",
            "resources[*].name",
            "resources[*].resource_id",
        }
    ]
    assert len(resource_feedback) == 4
    assert all(
        item["guidance"] == _COMBINED_RESOURCE_COMPLETENESS_AND_IDENTIFIERS_GUIDANCE
        for item in resource_feedback
    )
    health_feedback = next(item for item in combined if item.get("field", "").startswith("health_"))
    assert health_feedback["guidance"] == _HEALTH_ASSERTION_OPERATION_GUIDANCE
    assert "nonempty `rationale`" in _COMBINED_RESOURCE_COMPLETENESS_AND_IDENTIFIERS_GUIDANCE
    assert "unique `resource_id`" in _COMBINED_RESOURCE_COMPLETENESS_AND_IDENTIFIERS_GUIDANCE
    assert "separate Terraform `name`" in _COMBINED_RESOURCE_COMPLETENESS_AND_IDENTIFIERS_GUIDANCE
    failure = NovaTerraformGenerationFailed(
        "safe failure",
        attempt_count=5,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=tuple(combined),
    )
    assert len(failure.validation_feedback) == 5
    persisted_resource_feedback = [
        item
        for item in failure.validation_feedback
        if item.get("field") in {
            "resources[*].rationale",
            "resources[*].name",
            "resources[*].resource_id",
        }
    ]
    assert len(persisted_resource_feedback) == 4
    assert all(
        item["guidance"] == _COMBINED_RESOURCE_COMPLETENESS_AND_IDENTIFIERS_GUIDANCE
        for item in persisted_resource_feedback
    )
    assert private_marker not in repr(failure.validation_feedback)


def test_rds_password_and_missing_rationales_share_one_fixed_repair_instruction():
    feedback = [
        {
            "code": "value_error",
            "field": "resources[*].arguments",
            "issue": "credential_value",
            "guidance": _RESOURCE_CREDENTIAL_GUIDANCE,
            "credential_value_category": "password_field",
            "credential_location_category": "database_password_argument",
            "credential_location_guidance": _CREDENTIAL_LOCATION_GUIDANCE[
                "database_password_argument"
            ],
        },
        {"code": "missing", "field": "resources[*].rationale"},
        {"code": "missing", "field": "resources[*].rationale"},
        {
            "code": "value_error",
            "field": "managed_rds_secret_consumers",
            "issue": "secret_consumer_binding_not_compiled",
            "guidance": _SECRET_CONSUMER_BINDING_NOT_COMPILED_GUIDANCE,
        },
    ]

    combined = _apply_combined_repair_guidance(feedback)

    assert all(
        item["guidance"] == _COMBINED_RDS_PASSWORD_AND_RATIONALE_GUIDANCE
        for item in combined
    )
    assert combined[0]["credential_location_guidance"] == _CREDENTIAL_LOCATION_GUIDANCE[
        "database_password_argument"
    ]
    assert "master_password" in _COMBINED_RDS_PASSWORD_AND_RATIONALE_GUIDANCE
    assert "managed_rds_secret_consumers" in _COMBINED_RDS_PASSWORD_AND_RATIONALE_GUIDANCE


def test_unrelated_credential_and_missing_rationale_keep_separate_guidance():
    feedback = [
        {
            "code": "value_error",
            "field": "resources[*].arguments",
            "issue": "credential_value",
            "guidance": _RESOURCE_CREDENTIAL_GUIDANCE,
            "credential_location_category": "resource_argument",
        },
        {
            "code": "missing",
            "field": "resources[*].rationale",
            "guidance": _RESOURCE_REQUIRED_FIELD_GUIDANCE["rationale"],
        },
    ]

    combined = _apply_combined_repair_guidance(feedback)

    assert combined[0]["guidance"] == _RESOURCE_CREDENTIAL_GUIDANCE
    assert combined[1]["guidance"] == _RESOURCE_REQUIRED_FIELD_GUIDANCE["rationale"]


def test_secret_field_misplaced_reference_and_missing_rationales_share_binding_repair():
    feedback = [
        {
            "code": "value_error",
            "field": "resources[*].arguments",
            "issue": "credential_value",
            "guidance": _RESOURCE_CREDENTIAL_CATEGORY_GUIDANCE["secret_field"],
            "credential_value_category": "secret_field",
            "credential_location_category": "resource_argument",
        },
        {
            "code": "value_error",
            "field": "resources[*].arguments",
            "issue": "invalid_secret_reference_location",
            "secret_reference_location": "non_lambda_resource",
        },
        {"code": "missing", "field": "resources[*].rationale"},
        {"code": "missing", "field": "resources[*].rationale"},
    ]

    combined = _apply_combined_repair_guidance(feedback)

    assert all(
        item["guidance"] == _COMBINED_SECRET_BINDING_AND_RATIONALE_GUIDANCE
        for item in combined
    )
    assert "managed_rds_secret_consumers" in combined[0]["guidance"]
    assert "Omit `arguments.policy`" in combined[0]["guidance"]
    assert "nonempty `rationale`" in combined[0]["guidance"]


def test_unrelated_token_location_does_not_select_secret_binding_repair():
    feedback = [
        {
            "code": "value_error",
            "field": "resources[*].arguments",
            "issue": "credential_value",
            "guidance": _RESOURCE_CREDENTIAL_CATEGORY_GUIDANCE["token_field"],
            "credential_value_category": "token_field",
            "credential_location_category": "resource_argument",
        },
        {
            "code": "value_error",
            "field": "resources[*].arguments",
            "issue": "invalid_secret_reference_location",
            "secret_reference_location": "non_lambda_resource",
        },
        {"code": "missing", "field": "resources[*].rationale"},
    ]

    combined = _apply_combined_repair_guidance(feedback)

    assert combined[0]["guidance"] == _RESOURCE_CREDENTIAL_CATEGORY_GUIDANCE["token_field"]
    assert combined[1].get("guidance") != _COMBINED_SECRET_BINDING_AND_RATIONALE_GUIDANCE
    assert combined[2].get("guidance") != _COMBINED_SECRET_BINDING_AND_RATIONALE_GUIDANCE


def test_duplicate_resource_ids_get_fixed_guidance_without_source_values():
    private_marker = "private_duplicate_resource_id"
    feedback = [
        {
            "code": "string_pattern_mismatch",
            "field": "resources[*].resource_id",
            "guidance": _ID_PATTERN_GUIDANCE,
        },
        {"code": "missing", "field": "resources[*].rationale"},
    ]

    repaired = _duplicate_resource_id_repair_feedback(feedback)

    assert repaired == [
        {"code": "missing", "field": "resources[*].rationale"},
        {
            "code": "value_error",
            "field": "resources[*].resource_id",
            "guidance": _DUPLICATE_RESOURCE_ID_GUIDANCE,
        },
    ]
    assert "unique `resource_id`" in _DUPLICATE_RESOURCE_ID_GUIDANCE
    assert private_marker not in repr(repaired)


def test_rds_output_and_rationale_guidance_names_the_complete_supported_shape():
    assert '"name":"master_user_secret[0].secret_arn"' in _RESOURCE_OUTPUT_GUIDANCE
    assert '"value_type":"secret_reference"' in _RESOURCE_OUTPUT_GUIDANCE
    assert '"sensitive":true' in _RESOURCE_OUTPUT_GUIDANCE
    assert "arguments.manage_master_user_password=true" in _RESOURCE_OUTPUT_GUIDANCE
    assert "resources whose other fields were already valid" in (
        _RESOURCE_REQUIRED_FIELD_GUIDANCE["rationale"]
    )


def test_extra_proposal_child_next_to_typed_root_gets_fixed_safe_guidance():
    private_marker = "private_extra_proposal_child"
    output = proposal(
        None,
        {"trusted_generation_context": {"context_digest": "a" * 64, "region": "us-east-1"}},
    )
    output["proposal"] = {private_marker: "private-child-value"}
    normalized = _unwrap_nova_proposal_envelope(output)
    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(normalized)

    feedback = _sanitize_pydantic_feedback(error.value, normalized)
    extra = next(item for item in feedback if item["field"] == "proposal")
    assert extra == {
        "code": "extra_forbidden",
        "field": "proposal",
        "issue": "proposal_wrapper_extra_child_on_typed_root",
        "guidance": _PROPOSAL_EXTRA_CHILD_GUIDANCE,
    }
    assert "Remove the extra root-level `proposal` child" in extra["guidance"]
    assert "preserve the complete typed fields at the root" in extra["guidance"]
    assert private_marker not in repr(feedback)
    assert "private-child-value" not in repr(feedback)
    failure = NovaTerraformGenerationFailed(
        "safe failure",
        attempt_count=1,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=tuple(feedback),
    )
    assert failure.validation_feedback == tuple(feedback)


def test_scalar_proposal_wrapper_gets_fixed_value_free_feedback():
    private_marker = "private_scalar_proposal_marker"
    output = {"proposal": private_marker}
    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(output)

    feedback = _sanitize_pydantic_feedback(error.value, output)
    wrapper_feedback = next(item for item in feedback if item["field"] == "proposal")
    assert wrapper_feedback["issue"] == "proposal_wrapper_shape_unrecognized"
    assert wrapper_feedback["guidance"] == (
        "Return exactly one valid typed proposal object in the required tool envelope. Keep all "
        "typed proposal fields together at the same level; do not add a duplicate `proposal` "
        "property, merge unknown wrapper data, or discard valid fields. Correct every other "
        "reported issue in the same complete proposal."
    )
    assert any(item["field"] == "contract_version" for item in feedback)
    assert private_marker not in repr(feedback)
    failure = NovaTerraformGenerationFailed(
        "safe failure",
        attempt_count=1,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=tuple(feedback),
    )
    assert failure.validation_feedback == tuple(feedback)


def test_managed_cluster_password_is_removed_only_for_explicit_aws_managed_credentials():
    marker = "private-db-password-marker"
    output = {
        "resources": [
            {
                "resource_id": "database",
                "resource_type": "aws_rds_cluster",
                "arguments": {
                    "manage_master_user_password": True,
                    "master_password": marker,
                },
            },
            {
                "resource_id": "other-db",
                "resource_type": "aws_rds_cluster",
                "arguments": {
                    "manage_master_user_password": False,
                    "master_password": marker,
                },
            },
        ]
    }

    normalized = _normalize_managed_rds_cluster_password(output)

    assert normalized is not output
    assert "master_password" not in normalized["resources"][0]["arguments"]
    assert normalized["resources"][1]["arguments"]["master_password"] == marker
    assert marker not in repr(normalized["resources"][0])
    assert marker in repr(output["resources"][0])


def test_managed_cluster_password_normalizer_preserves_ambiguous_or_nonliteral_values():
    for arguments in (
        {"master_password": "private-marker"},
        {"manage_master_user_password": False, "master_password": "private-marker"},
        {"manage_master_user_password": True, "master_password": {"kind": "unknown"}},
    ):
        output = {
            "resources": [
                {
                    "resource_id": "database",
                    "resource_type": "aws_rds_cluster",
                    "arguments": arguments,
                }
            ]
        }
        assert _normalize_managed_rds_cluster_password(output) is output


def test_combined_secret_repair_guidance_covers_root_extra_and_policy_location():
    assert "an extra `proposal` field" in NOVA_TERRAFORM_GENERATION_TASK
    assert "lambda_other_argument" in NOVA_TERRAFORM_GENERATION_TASK
    assert "non_lambda_resource" in NOVA_TERRAFORM_GENERATION_TASK
    assert "managed_rds_secret_consumers" in NOVA_TERRAFORM_GENERATION_TASK
    assert (
        "omit the binding-selected `_SECRET_ARN` variable key from `arguments.environment.variables`"
        in NOVA_TERRAFORM_GENERATION_TASK
    )
    assert "omit `arguments.policy` entirely" in NOVA_TERRAFORM_GENERATION_TASK


def test_nova_health_assertion_groups_normalize_to_the_shared_typed_contract():
    raw = queue_lambda_event_proposal(None, {
        "trusted_generation_context": {"context_digest": "a" * 64, "region": "us-east-1"}
    }, include_binding=True)
    event = raw.pop("health_assertions")[0]
    event.pop("kind")
    raw["event_processing_assertions"] = [event]

    normalized = _normalize_nova_health_assertion_groups(raw)
    proposal_result = GeneratedDeploymentProposal.model_validate(normalized)

    assert proposal_result.health_assertions[0].kind == "event_processing"
    assert proposal_result.health_assertions[0].source_resource_id == "work-queue"
    assert "event_processing_assertions" not in normalized


def test_nova_health_assertion_normalizer_drops_database_operation_from_other_kinds():
    context = {
        "trusted_generation_context": {"context_digest": "a" * 64, "region": "us-east-1"}
    }
    output = proposal(None, context)
    output["resources"][0]["resource_type"] = "aws_route53_record"
    output["health_assertions"] = [
        {
            "kind": "tls_certificate",
            "target_resource_id": "application",
            "description": "The certificate remains valid.",
            "operation": "write_read_delete",
        },
    ]

    normalized = _normalize_nova_health_assertion_operations(output)
    proposal_result = GeneratedDeploymentProposal.model_validate(normalized)

    assert normalized is not output
    assert "operation" not in normalized["health_assertions"][0]
    assert proposal_result.health_assertions[0].kind == "tls_certificate"
    assert output["health_assertions"][0]["operation"] == "write_read_delete"


def test_nova_health_operation_normalizer_preserves_database_operation():
    context = {
        "trusted_generation_context": {"context_digest": "a" * 64, "region": "us-east-1"}
    }
    valid = proposal(None, context)
    valid["resources"][0]["resource_type"] = "aws_rds_cluster"
    valid["health_assertions"] = [
        {
            "kind": "database_roundtrip",
            "target_resource_id": "application",
            "description": "A bounded database write/read/delete check succeeds.",
            "operation": "write_read_delete",
        }
    ]
    assert _normalize_nova_health_assertion_operations(valid) is valid
    assert GeneratedDeploymentProposal.model_validate(valid).health_assertions[0].operation == (
        "write_read_delete"
    )

    invalid = {**valid, "health_assertions": [{
        **valid["health_assertions"][0],
        "operation": "delete_all",
    }]}
    assert _normalize_nova_health_assertion_operations(invalid) is invalid
    with pytest.raises(ValidationError):
        GeneratedDeploymentProposal.model_validate(invalid)


def test_health_cleanup_is_deterministic_and_defaults_to_true():
    assertions = (
        (StorageRoundTripAssertion, "storage_roundtrip"),
        (DatabaseRoundTripAssertion, "database_roundtrip"),
        (QueueRoundTripAssertion, "queue_roundtrip"),
        (EventProcessingAssertion, "event_processing"),
    )
    for assertion_type, kind in assertions:
        values = {
            "kind": kind,
            "target_resource_id": "resource",
            "description": "The bounded probe verifies the required behavior.",
        }
        if kind == "event_processing":
            values["source_resource_id"] = "queue"
        parsed = assertion_type.model_validate(values)
        assert parsed.cleanup_required is True


def test_nova_health_assertion_group_does_not_accept_foreign_fixture_field():
    context = {
        "trusted_generation_context": {"context_digest": "a" * 64, "region": "us-east-1"}
    }
    raw = queue_lambda_event_proposal(None, context, include_binding=True)
    event = raw.pop("health_assertions")[0]
    event.pop("kind")
    event["fixture_case_id"] = "synthetic-rag-smoke-v1"
    raw["event_processing_assertions"] = [event]
    normalized = _normalize_nova_health_assertion_groups(raw)

    with pytest.raises(ValidationError):
        GeneratedDeploymentProposal.model_validate(normalized)


def test_nova_managed_secret_consumer_compiles_to_only_fixed_argument_paths():
    secret_consumer = {
        "database_resource_id": "db",
        "lambda_resource_id": "api",
        "role_policy_resource_id": "api-secret-access",
        "environment_variable_name": "DATABASE_SECRET_ARN",
    }
    output = {
        "resources": [
            {"resource_id": "db", "resource_type": "aws_rds_cluster", "arguments": {}},
            {"resource_id": "api", "resource_type": "aws_lambda_function", "arguments": {}},
            {
                "resource_id": "api-secret-access",
                "resource_type": "aws_iam_role_policy",
                "arguments": {"role": "api-execution-role"},
            },
        ],
        "managed_rds_secret_consumers": [secret_consumer],
    }

    normalized = _normalize_nova_managed_rds_secret_consumers(output)

    assert "managed_rds_secret_consumers" not in normalized
    assert normalized["resources"][1]["arguments"]["environment"][0]["variables"][
        "DATABASE_SECRET_ARN"
    ] == {
        "kind": "resource_reference",
        "resource_id": "db",
        "output_name": "master_user_secret[0].secret_arn",
        "value_type": "secret_reference",
    }
    assert normalized["resources"][2]["arguments"]["policy"] == {
        "kind": "rds_managed_secret_access",
        "secret_reference": {
            "kind": "resource_reference",
            "resource_id": "db",
            "output_name": "master_user_secret[0].secret_arn",
            "value_type": "secret_reference",
        },
    }
    assert normalized["resources"][0]["arguments"]["manage_master_user_password"] is True
    assert normalized["resources"][0]["outputs"] == [
        {
            "name": "master_user_secret[0].secret_arn",
            "value_type": "secret_reference",
            "sensitive": True,
        }
    ]
    assert output["resources"][0]["arguments"] == {}
    assert "outputs" not in output["resources"][0]
    assert "environment" not in output["resources"][1]["arguments"]
    assert "policy" not in output["resources"][2]["arguments"]


def test_nova_managed_secret_binding_replaces_model_secret_references_at_fixed_paths():
    secret_reference = {
        "kind": "resource_reference",
        "resource_id": "db",
        "output_name": "master_user_secret[0].secret_arn",
        "value_type": "secret_reference",
    }
    output = {
        "resources": [
            {"resource_id": "db", "resource_type": "aws_rds_cluster", "arguments": {}},
            {
                "resource_id": "api",
                "resource_type": "aws_lambda_function",
                "arguments": {
                    "environment": [{"variables": {"MISPLACED_SECRET": secret_reference}}],
                    "dead_letter_config": secret_reference,
                },
            },
            {
                "resource_id": "api-secret-access",
                "resource_type": "aws_iam_role_policy",
                "arguments": {"role": "api-execution-role", "policy": secret_reference},
            },
        ],
        "managed_rds_secret_consumers": [
            {
                "database_resource_id": "db",
                "lambda_resource_id": "api",
                "role_policy_resource_id": "api-secret-access",
                "environment_variable_name": "DATABASE_SECRET_ARN",
            }
        ],
    }

    normalized = _normalize_nova_managed_rds_secret_consumers(output)

    assert normalized is not output
    assert "managed_rds_secret_consumers" not in normalized
    lambda_arguments = normalized["resources"][1]["arguments"]
    assert "dead_letter_config" not in lambda_arguments
    assert lambda_arguments["environment"][0]["variables"] == {
        "DATABASE_SECRET_ARN": secret_reference
    }
    assert normalized["resources"][2]["arguments"]["policy"] == {
        "kind": "rds_managed_secret_access",
        "secret_reference": secret_reference,
    }
    assert output["resources"][1]["arguments"]["dead_letter_config"] == secret_reference
    assert output["resources"][2]["arguments"]["policy"] == secret_reference


def test_nova_managed_secret_consumer_discards_policy_only_on_the_bound_role_policy():
    output = {
        "resources": [
            {"resource_id": "db", "resource_type": "aws_rds_cluster", "arguments": {}},
            {"resource_id": "api", "resource_type": "aws_lambda_function", "arguments": {}},
            {
                "resource_id": "api-secret-access",
                "resource_type": "aws_iam_role_policy",
                "arguments": {"policy": {"Version": "2012-10-17", "Statement": []}},
            },
            {
                "resource_id": "unbound-policy",
                "resource_type": "aws_iam_role_policy",
                "arguments": {"policy": {"Version": "2012-10-17", "Statement": ["keep"]}},
            },
        ],
        "managed_rds_secret_consumers": [
            {
                "database_resource_id": "db",
                "lambda_resource_id": "api",
                "role_policy_resource_id": "api-secret-access",
                "environment_variable_name": "DATABASE_SECRET_ARN",
            }
        ],
    }

    normalized = _normalize_nova_managed_rds_secret_consumers(output)
    assert normalized is not output
    assert normalized["resources"][2]["arguments"]["policy"] == {
        "kind": "rds_managed_secret_access",
        "secret_reference": {
            "kind": "resource_reference",
            "resource_id": "db",
            "output_name": "master_user_secret[0].secret_arn",
            "value_type": "secret_reference",
        },
    }
    assert normalized["resources"][3]["arguments"]["policy"] == {
        "Version": "2012-10-17",
        "Statement": ["keep"],
    }


@pytest.mark.parametrize(
    ("mutate", "expected_category"),
    [
        (lambda item: item["managed_rds_secret_consumers"][0].update(extra="private-value"), "binding_shape_invalid"),
        (lambda item: item["managed_rds_secret_consumers"][0].update(environment_variable_name="BAD"), "environment_variable_name_invalid"),
        (lambda item: item["managed_rds_secret_consumers"][0].update(database_resource_id="missing-resource-id"), "resource_id_unresolved"),
        (
            lambda item: item["resources"][0].update(resource_type="aws_db_instance"),
            "database_resource_type_mismatch",
        ),
        (
            lambda item: item["resources"][1].update(resource_type="aws_iam_role_policy"),
            "lambda_resource_type_mismatch",
        ),
        (
            lambda item: item["resources"][2].update(resource_type="aws_iam_policy"),
            "role_policy_resource_type_mismatch",
        ),
        (lambda item: item["managed_rds_secret_consumers"].append(deepcopy(item["managed_rds_secret_consumers"][0])), "duplicate_consumer_target"),
        (lambda item: item["resources"][0]["arguments"].update(manage_master_user_password=False), "database_secret_contract_invalid"),
        (lambda item: item["resources"][1].update(arguments=[]), "resource_arguments_invalid"),
        (
            lambda item: item["resources"][1]["arguments"].update(
                environment=[{"variables": {"DATABASE_SECRET_ARN": "conflicting-value"}}]
            ),
            "lambda_bound_environment_variable_conflict",
        ),
        (
            lambda item: item["resources"][1]["arguments"].update(
                environment=[{"variables": {}}, {"variables": {}}]
            ),
            "lambda_environment_block_count_invalid",
        ),
        (
            lambda item: item["resources"][1]["arguments"].update(environment=[None]),
            "lambda_environment_block_shape_invalid",
        ),
        (
            lambda item: item["resources"][1]["arguments"].update(
                environment=[{"variables": []}]
            ),
            "lambda_environment_variables_shape_invalid",
        ),
    ],
)
def test_nova_managed_secret_binding_rejections_have_bounded_categories(mutate, expected_category):
    output = {
        "resources": [
            {"resource_id": "db-private-id", "resource_type": "aws_rds_cluster", "arguments": {}},
            {"resource_id": "lambda-private-id", "resource_type": "aws_lambda_function", "arguments": {}},
            {"resource_id": "policy-private-id", "resource_type": "aws_iam_role_policy", "arguments": {}},
        ],
        "managed_rds_secret_consumers": [
            {
                "database_resource_id": "db-private-id",
                "lambda_resource_id": "lambda-private-id",
                "role_policy_resource_id": "policy-private-id",
                "environment_variable_name": "DATABASE_SECRET_ARN",
            }
        ],
    }
    mutate(output)
    categories: list[str] = []

    assert _normalize_nova_managed_rds_secret_consumers(output, categories) is output
    assert categories == [expected_category]


def test_nova_secret_binding_diagnostic_categories_survive_safe_failure_sanitization():
    sample = {
        **proposal(
            None,
            {"trusted_generation_context": {"context_digest": "a" * 64, "region": "us-east-1"}},
        ),
        "managed_rds_secret_consumers": [
            {
                "database_resource_id": "nonexistent-private-id",
                "lambda_resource_id": "lambda-private-id",
                "role_policy_resource_id": "policy-private-id",
                "environment_variable_name": "DATABASE_SECRET_ARN",
            }
        ],
    }
    categories: list[str] = []
    normalized = _normalize_nova_managed_rds_secret_consumers(sample, categories)
    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(normalized)

    feedback = _sanitize_pydantic_feedback(
        error.value, normalized, secret_binding_diagnostics=categories
    )
    failure = NovaTerraformGenerationFailed(
        "safe failure",
        attempt_count=1,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=tuple(feedback),
    )
    binding = next(
        item for item in failure.validation_feedback
        if item.get("field") == "managed_rds_secret_consumers"
    )
    assert binding["secret_binding_issue_categories"] == ["resource_id_unresolved"]
    assert "nonexistent-private-id" not in repr(failure.validation_feedback)
    assert "lambda-private-id" not in repr(failure.validation_feedback)
    assert _normalize_nova_managed_rds_secret_consumers(
        sample, ["untrusted-value", "resource_id_unresolved"]
    ) is sample
    assert "untrusted-value" not in repr(failure.validation_feedback)


def test_nova_secret_binding_reports_all_resource_type_mismatches_with_fixed_guidance():
    sample = {
        "resources": [
            {
                "resource_id": "db-private-id",
                "resource_type": "aws_db_instance",
                "arguments": {},
                "rationale": "Database resource for the test.",
            },
            {
                "resource_id": "lambda-private-id",
                "resource_type": "aws_iam_role_policy",
                "arguments": {},
                "rationale": "Lambda resource for the test.",
            },
            {
                "resource_id": "policy-private-id",
                "resource_type": "aws_iam_policy",
                "arguments": {},
                "rationale": "Policy resource for the test.",
            },
        ],
        "managed_rds_secret_consumers": [
            {
                "database_resource_id": "db-private-id",
                "lambda_resource_id": "lambda-private-id",
                "role_policy_resource_id": "policy-private-id",
                "environment_variable_name": "DATABASE_SECRET_ARN",
            }
        ],
    }
    categories: list[str] = []
    normalized = _normalize_nova_managed_rds_secret_consumers(sample, categories)
    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(normalized)

    feedback = _sanitize_pydantic_feedback(
        error.value, normalized, secret_binding_diagnostics=categories
    )
    failure = NovaTerraformGenerationFailed(
        "safe failure",
        attempt_count=1,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=tuple(feedback),
    )
    binding = next(
        item
        for item in failure.validation_feedback
        if item.get("field") == "managed_rds_secret_consumers"
    )
    assert binding["secret_binding_issue_categories"] == [
        "database_resource_type_mismatch",
        "lambda_resource_type_mismatch",
        "role_policy_resource_type_mismatch",
    ]
    assert binding["guidance"] == _SECRET_CONSUMER_RESOURCE_TYPE_REPAIR_GUIDANCE
    assert "not an `aws_iam_policy`" in binding["guidance"]
    assert "private-id" not in repr(failure.validation_feedback)


def test_nova_secret_binding_role_policy_mismatch_has_exact_existing_id_guidance():
    sample = {
        "resources": [
            {
                "resource_id": "db-private-id",
                "resource_type": "aws_rds_cluster",
                "arguments": {"manage_master_user_password": True},
                "outputs": [
                    {
                        "name": "master_user_secret[0].secret_arn",
                        "value_type": "secret_reference",
                        "sensitive": True,
                    }
                ],
                "rationale": "Database resource for the test.",
            },
            {
                "resource_id": "lambda-private-id",
                "resource_type": "aws_lambda_function",
                "arguments": {"environment": [{"variables": {}}]},
                "rationale": "Lambda resource for the test.",
            },
            {
                "resource_id": "policy-private-id",
                "resource_type": "aws_iam_policy",
                "arguments": {},
                "rationale": "Policy resource for the test.",
            },
        ],
        "managed_rds_secret_consumers": [
            {
                "database_resource_id": "db-private-id",
                "lambda_resource_id": "lambda-private-id",
                "role_policy_resource_id": "policy-private-id",
                "environment_variable_name": "DATABASE_SECRET_ARN",
            }
        ],
    }
    categories: list[str] = []
    normalized = _normalize_nova_managed_rds_secret_consumers(sample, categories)
    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(normalized)

    feedback = _sanitize_pydantic_feedback(
        error.value, normalized, secret_binding_diagnostics=categories
    )
    failure = NovaTerraformGenerationFailed(
        "safe failure",
        attempt_count=1,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=tuple(feedback),
    )
    binding = next(
        item
        for item in failure.validation_feedback
        if item.get("field") == "managed_rds_secret_consumers"
    )
    assert binding["secret_binding_issue_categories"] == [
        "role_policy_resource_type_mismatch"
    ]
    assert binding["guidance"] == _SECRET_CONSUMER_ROLE_POLICY_TYPE_REPAIR_GUIDANCE
    assert "Inspect the complete `resources` list" in binding["guidance"]
    assert "If no declared inline role policy exists" in binding["guidance"]
    assert "policy-private-id" not in repr(failure.validation_feedback)


def test_nova_managed_secret_binding_recompiles_only_its_exact_policy_placeholder():
    secret_reference = {
        "kind": "resource_reference",
        "resource_id": "db",
        "output_name": "master_user_secret[0].secret_arn",
        "value_type": "secret_reference",
    }
    expected_placeholder = {
        "kind": "rds_managed_secret_access",
        "secret_reference": secret_reference,
    }
    output = {
        "resources": [
            {"resource_id": "db", "resource_type": "aws_rds_cluster", "arguments": {}},
            {
                "resource_id": "api",
                "resource_type": "aws_lambda_function",
                "arguments": {
                    "environment": [
                        {"variables": {"DATABASE_SECRET_ARN": secret_reference}}
                    ]
                },
            },
            {
                "resource_id": "api-secret-access",
                "resource_type": "aws_iam_role_policy",
                "arguments": {"role": "api-execution-role", "policy": expected_placeholder},
            },
        ],
        "managed_rds_secret_consumers": [
            {
                "database_resource_id": "db",
                "lambda_resource_id": "api",
                "role_policy_resource_id": "api-secret-access",
                "environment_variable_name": "DATABASE_SECRET_ARN",
            }
        ],
    }

    normalized = _normalize_nova_managed_rds_secret_consumers(output)

    assert normalized is not output
    assert "managed_rds_secret_consumers" not in normalized
    assert normalized["resources"][1]["arguments"]["environment"][0]["variables"][
        "DATABASE_SECRET_ARN"
    ] == secret_reference
    assert normalized["resources"][2]["arguments"]["policy"] == expected_placeholder


def test_nova_managed_secret_binding_replaces_mismatched_policy_with_selected_binding():
    output = {
        "resources": [
            {"resource_id": "db", "resource_type": "aws_rds_cluster", "arguments": {}},
            {"resource_id": "api", "resource_type": "aws_lambda_function", "arguments": {}},
            {
                "resource_id": "api-secret-access",
                "resource_type": "aws_iam_role_policy",
                "arguments": {
                    "role": "api-execution-role",
                    "policy": {
                        "kind": "rds_managed_secret_access",
                        "secret_reference": {
                            "kind": "resource_reference",
                            "resource_id": "other-db",
                            "output_name": "master_user_secret[0].secret_arn",
                            "value_type": "secret_reference",
                        },
                    },
                },
            },
        ],
        "managed_rds_secret_consumers": [
            {
                "database_resource_id": "db",
                "lambda_resource_id": "api",
                "role_policy_resource_id": "api-secret-access",
                "environment_variable_name": "DATABASE_SECRET_ARN",
            }
        ],
    }

    normalized = _normalize_nova_managed_rds_secret_consumers(output)
    assert normalized is not output
    assert normalized["resources"][2]["arguments"]["policy"]["secret_reference"] == {
        "kind": "resource_reference",
        "resource_id": "db",
        "output_name": "master_user_secret[0].secret_arn",
        "value_type": "secret_reference",
    }


def test_nova_managed_secret_consumer_rejects_instance_secret_output():
    output = {
        "resources": [
            {"resource_id": "db", "resource_type": "aws_db_instance", "arguments": {}},
            {"resource_id": "api", "resource_type": "aws_lambda_function", "arguments": {}},
            {
                "resource_id": "api-secret-access",
                "resource_type": "aws_iam_role_policy",
                "arguments": {"role": "api-execution-role"},
            },
        ],
        "managed_rds_secret_consumers": [
            {
                "database_resource_id": "db",
                "lambda_resource_id": "api",
                "role_policy_resource_id": "api-secret-access",
                "environment_variable_name": "DATABASE_SECRET_ARN",
            }
        ],
    }

    assert _normalize_nova_managed_rds_secret_consumers(output) is output


def test_nova_managed_secret_consumer_canonicalizes_only_its_bound_rds_output():
    output = {
        "resources": [
            {
                "resource_id": "db",
                "resource_type": "aws_rds_cluster",
                "arguments": {"engine": "aurora-postgresql"},
                "outputs": [
                    {"name": "endpoint", "value_type": "url"},
                    {"name": "secret", "value_type": "secret_reference"},
                ],
            },
            {"resource_id": "api", "resource_type": "aws_lambda_function", "arguments": {}},
            {
                "resource_id": "api-secret-access",
                "resource_type": "aws_iam_role_policy",
                "arguments": {"role": "api-execution-role"},
            },
        ],
        "managed_rds_secret_consumers": [
            {
                "database_resource_id": "db",
                "lambda_resource_id": "api",
                "role_policy_resource_id": "api-secret-access",
                "environment_variable_name": "DATABASE_SECRET_ARN",
            }
        ],
    }

    normalized = _normalize_nova_managed_rds_secret_consumers(output)

    assert normalized is not output
    assert normalized["resources"][0]["arguments"] == {
        "engine": "aurora-postgresql",
        "manage_master_user_password": True,
    }
    assert normalized["resources"][0]["outputs"] == [
        {"name": "endpoint", "value_type": "url"},
        {
            "name": "master_user_secret[0].secret_arn",
            "value_type": "secret_reference",
            "sensitive": True,
        }
    ]
    assert output["resources"][0]["arguments"] == {"engine": "aurora-postgresql"}
    assert output["resources"][0]["outputs"] == [
        {"name": "endpoint", "value_type": "url"},
        {"name": "secret", "value_type": "secret_reference"}
    ]


def test_normalized_bound_rds_secret_output_passes_the_unchanged_typed_contract():
    context = {"trusted_generation_context": {"context_digest": "a" * 64, "region": "us-east-1"}}
    output = proposal(None, context)
    output["resources"] = [
        {
            "resource_id": "db",
            "resource_type": "aws_rds_cluster",
            "name": "primary_database",
            "arguments": {},
            "outputs": [{"name": "secret", "value_type": "secret_reference"}],
            "rationale": "Stores the workload's relational data.",
        },
        {
            "resource_id": "api",
            "resource_type": "aws_lambda_function",
            "name": "api",
            "arguments": {
                "role": {
                    "kind": "resource_reference",
                    "resource_id": "api-role",
                    "output_name": "arn",
                    "value_type": "aws_arn",
                }
            },
            "rationale": "Serves the workload API and consumes database credentials.",
        },
        {
            "resource_id": "api-role",
            "resource_type": "aws_iam_role",
            "name": "api_execution_role",
            "arguments": {"name": "api-execution-role"},
            "outputs": [{"name": "arn", "value_type": "aws_arn"}],
            "rationale": "Provides the workload API with its execution identity.",
        },
        {
            "resource_id": "api-secret-access",
            "resource_type": "aws_iam_role_policy",
            "name": "api_secret_access",
            "arguments": {
                "role": {
                    "kind": "resource_reference",
                    "resource_id": "api-role",
                    "output_name": "arn",
                    "value_type": "aws_arn",
                }
            },
            "rationale": "Grants the API access to its declared managed database secret.",
        },
    ]
    output["managed_rds_secret_consumers"] = [
        {
            "database_resource_id": "db",
            "lambda_resource_id": "api",
            "role_policy_resource_id": "api-secret-access",
            "environment_variable_name": "DATABASE_SECRET_ARN",
        }
    ]

    normalized = _normalize_nova_managed_rds_secret_consumers(output)
    validated = GeneratedDeploymentProposal.model_validate(normalized)

    assert validated.resources[0].arguments["manage_master_user_password"] is True
    assert validated.resources[0].outputs[0].name == "master_user_secret[0].secret_arn"
    assert validated.resources[0].outputs[0].sensitive is True


def test_nova_managed_secret_output_normalizer_fails_closed_on_explicit_password_opt_out():
    database_arguments = {"manage_master_user_password": False}
    database_outputs = []
    output = {
        "resources": [
            {
                "resource_id": "db",
                "resource_type": "aws_rds_cluster",
                "arguments": database_arguments,
                "outputs": database_outputs,
            },
            {"resource_id": "api", "resource_type": "aws_lambda_function", "arguments": {}},
            {
                "resource_id": "api-secret-access",
                "resource_type": "aws_iam_role_policy",
                "arguments": {"role": "api-execution-role"},
            },
        ],
        "managed_rds_secret_consumers": [
            {
                "database_resource_id": "db",
                "lambda_resource_id": "api",
                "role_policy_resource_id": "api-secret-access",
                "environment_variable_name": "DATABASE_SECRET_ARN",
            }
        ],
    }

    assert _normalize_nova_managed_rds_secret_consumers(output) is output


def test_nova_managed_secret_binding_canonicalizes_only_selected_secret_outputs():
    output = {
        "resources": [
            {
                "resource_id": "db",
                "resource_type": "aws_rds_cluster",
                "arguments": {},
                "outputs": [
                    {"name": "model-output", "value_type": "secret_reference", "value": "never-retain"},
                    {"name": "endpoint", "value_type": "url"},
                ],
            },
            {
                "resource_id": "api",
                "resource_type": "aws_lambda_function",
                "arguments": {},
                "outputs": [{"name": "unsupported-secret", "value_type": "secret_reference"}],
            },
            {
                "resource_id": "api-secret-access",
                "resource_type": "aws_iam_role_policy",
                "arguments": {"role": "api-execution-role"},
            },
        ],
        "managed_rds_secret_consumers": [
            {
                "database_resource_id": "db",
                "lambda_resource_id": "api",
                "role_policy_resource_id": "api-secret-access",
                "environment_variable_name": "DATABASE_SECRET_ARN",
            }
        ],
    }

    normalized = _normalize_nova_managed_rds_secret_consumers(output)

    assert normalized["resources"][0]["outputs"] == [
        {"name": "endpoint", "value_type": "url"},
        {
            "name": "master_user_secret[0].secret_arn",
            "value_type": "secret_reference",
            "sensitive": True,
        },
    ]
    assert normalized["resources"][1]["outputs"] == []
    assert "never-retain" not in repr(normalized)


def test_nova_secret_consumer_binding_survives_resource_id_canonicalization():
    output = {
        "resources": [
            {"resource_id": "DB Primary", "resource_type": "aws_rds_cluster", "arguments": {}},
            {"resource_id": "API Function", "resource_type": "aws_lambda_function", "arguments": {}},
            {
                "resource_id": "Policy Main",
                "resource_type": "aws_iam_role_policy",
                "arguments": {"role": "api-execution-role"},
            },
        ],
        "managed_rds_secret_consumers": [
            {
                "database_resource_id": "DB Primary",
                "lambda_resource_id": "API Function",
                "role_policy_resource_id": "Policy Main",
                "environment_variable_name": "DATABASE_SECRET_ARN",
            }
        ],
    }

    compiled = _normalize_nova_managed_rds_secret_consumers(output)
    normalized = normalize_generated_resource_ids(compiled)

    assert [resource["resource_id"] for resource in normalized["resources"]] == [
        "db-primary",
        "api-function",
        "policy-main",
    ]
    assert normalized["resources"][1]["arguments"]["environment"][0]["variables"][
        "DATABASE_SECRET_ARN"
    ]["resource_id"] == "db-primary"


def test_nova_generation_normalizes_a_bounded_resource_id_before_strict_validation():
    def malformed_id(request, document):
        output = proposal(request, document)
        output["resources"][0]["resource_id"] = "API Gateway"
        return output

    instance = generator(malformed_id)
    result = instance.generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="revision-123",
    )

    assert result.proposal.resources[0].resource_id == "api-gateway"
    assert len(instance.gateway.calls) == 1


def test_malformed_resource_type_reaches_bounded_validation_repair():
    def malformed_then_valid(request, document):
        if len(gateway.calls) == 1:
            output = proposal(request, document)
            output["resources"][0]["resource_type"] = ["aws_db_instance"]
            return output
        return proposal(request, document)

    gateway = RecordingGateway(malformed_then_valid)
    instance = NovaTerraformGenerator(
        gateway=gateway, max_output_tokens=800, timeout_seconds=30
    )
    result = instance.generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="revision-123",
    )

    assert result.proposal.resources[0].resource_type == "aws_ecs_cluster"
    assert len(gateway.calls) == 2


def test_nova_generation_binds_lambda_secret_arn_to_unique_managed_database_secret():
    def literal_secret_arn(request, document):
        output = proposal(request, document)
        output["resources"] = [
            {
                "resource_id": "db",
                "resource_type": "aws_db_instance",
                "name": "database",
                "arguments": {"manage_master_user_password": False},
                "outputs": [],
                "rationale": "Stores application records.",
            },
            {
                "resource_id": "api",
                "resource_type": "aws_lambda_function",
                "name": "api",
                "arguments": {
                    "environment": [
                        {"variables": {"DATABASE_SECRET_ARN": "literal-must-not-survive"}}
                    ]
                },
                "rationale": "Processes application requests.",
            },
        ]
        return output

    instance = generator(literal_secret_arn)
    result = instance.generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="revision-123",
    )

    database, lambda_resource = result.proposal.resources
    reference = lambda_resource.arguments["environment"][0]["variables"]["DATABASE_SECRET_ARN"]
    assert database.arguments["manage_master_user_password"] is True
    assert database.outputs[0].name == "master_user_secret[0].secret_arn"
    assert database.outputs[0].sensitive is True
    assert reference == {
        "kind": "resource_reference",
        "resource_id": "db",
        "output_name": "master_user_secret[0].secret_arn",
        "value_type": "secret_reference",
    }
    assert len(instance.gateway.calls) == 1


def test_incompatible_health_target_gets_exact_feedback_and_bounded_rds_repair():
    gateway = RecordingGateway(None)

    def incompatible_then_correct(request, document):
        output = proposal(request, document)
        output["resources"] = [
            {
                "resource_id": "db",
                "resource_type": "aws_rds_cluster",
                "name": "database",
                "arguments": {"manage_master_user_password": True},
                "rationale": "Stores relational application records.",
            },
            {
                "resource_id": "api-secret-key",
                "resource_type": "aws_ecs_service",
                "name": "api",
                "arguments": {},
                "rationale": "Serves application requests.",
            },
        ]
        output["health_assertions"] = [
            {
                "kind": "database_roundtrip",
                "target_resource_id": "api-secret-key" if len(gateway.calls) == 1 else "db",
                "description": "Write, read, and delete a synthetic relational record.",
            }
        ]
        return output

    gateway.output = incompatible_then_correct
    instance = NovaTerraformGenerator(
        gateway=gateway, max_output_tokens=800, timeout_seconds=30
    )
    result = instance.generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="revision-123",
    )

    repair_feedback = gateway.calls[1][1]["validation_feedback"]
    assert repair_feedback == [
        {
            "code": "value_error",
            "field": "health_assertions[*].target_resource_id",
            "issue": "incompatible_health_target",
            "guidance": _HEALTH_TARGET_COMPATIBILITY_GUIDANCE,
            "assertion_kind": "database_roundtrip",
            "observed_resource_type": "aws_ecs_service",
        }
    ]
    assert "api-secret-key" not in str(repair_feedback)
    assert result.proposal.health_assertions[0].target_resource_id == "db"
    assert len(gateway.calls) == 2


def test_lambda_container_readiness_feedback_preserves_http_health_requirement():
    gateway = RecordingGateway(None)

    def incompatible_then_correct(request, document):
        output = proposal(request, document)
        output["resources"] = [
            {
                "resource_id": "health-handler-7a1",
                "resource_type": "aws_lambda_function",
                "name": "function",
                "arguments": {},
                "outputs": [{"name": "function_arn", "value_type": "aws_arn"}],
                "rationale": "Handles application requests.",
            },
            {
                "resource_id": "http-api-4c2",
                "resource_type": "aws_apigatewayv2_api",
                "name": "http_api",
                "arguments": {},
                "outputs": [{"name": "api_id", "value_type": "resource_name"}],
                "rationale": "Exposes the declared application HTTP API.",
            },
            {
                "resource_id": "integration-x90",
                "resource_type": "aws_apigatewayv2_integration",
                "name": "http_integration",
                "arguments": {
                    "api_id": {
                        "kind": "resource_reference",
                        "resource_id": "http-api-4c2",
                        "output_name": "api_id",
                        "value_type": "resource_name",
                    },
                    "integration_uri": {
                        "kind": "resource_reference",
                        "resource_id": "health-handler-7a1",
                        "output_name": "function_arn",
                        "value_type": "aws_arn",
                    },
                },
                "outputs": [],
                "rationale": "Connects the API to the declared Lambda function.",
            },
            {
                "resource_id": "route-y90",
                "resource_type": "aws_apigatewayv2_route",
                "name": "http_route",
                "arguments": {
                    "api_id": {
                        "kind": "resource_reference",
                        "resource_id": "http-api-4c2",
                        "output_name": "api_id",
                        "value_type": "resource_name",
                    },
                    "target": {
                        "kind": "resource_reference",
                        "resource_id": "integration-x90",
                        "output_name": "integration_id",
                        "value_type": "resource_name",
                    },
                },
                "rationale": "Routes HTTP requests through the Lambda integration.",
            },
            {
                "resource_id": "gateway-stage-22",
                "resource_type": "aws_apigatewayv2_stage",
                "name": "gateway_stage",
                "arguments": {
                    "api_id": {
                        "kind": "resource_reference",
                        "resource_id": "http-api-4c2",
                        "output_name": "api_id",
                        "value_type": "resource_name",
                    }
                },
                "rationale": "Provides the API endpoint for HTTP health checks.",
            },
        ]
        output["health_assertions"] = [
            {
                "kind": "container_readiness",
                "target_resource_id": "health-handler-7a1" if len(gateway.calls) == 1 else "gateway-stage-22",
                "description": "The HTTP application responds successfully.",
            }
        ]
        if len(gateway.calls) > 1:
            output["health_assertions"][0] = {
                "kind": "http_response",
                "target_resource_id": "gateway-stage-22",
                "path": "/health",
                "method": "GET",
                "expected_status_code": 200,
                "description": "The HTTP application health endpoint responds successfully.",
            }
        return output

    gateway.output = incompatible_then_correct
    instance = NovaTerraformGenerator(
        gateway=gateway, max_output_tokens=800, timeout_seconds=30
    )
    result = instance.generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="revision-123",
    )

    repair_feedback = gateway.calls[1][1]["validation_feedback"]
    assert repair_feedback == [
        {
            "code": "value_error",
            "field": "health_assertions[*].target_resource_id",
            "issue": "incompatible_health_target",
            "guidance": _LAMBDA_CONTAINER_READINESS_GUIDANCE,
            "assertion_kind": "container_readiness",
            "observed_resource_type": "aws_lambda_function",
        }
    ]
    assert not any(
        resource_id in str(repair_feedback)
        for resource_id in (
            "health-handler-7a1",
            "http-api-4c2",
            "integration-x90",
            "route-y90",
            "gateway-stage-22",
        )
    )
    assert result.proposal.health_assertions[0].kind == "http_response"
    assert result.proposal.health_assertions[0].target_resource_id == "gateway-stage-22"
    assert "health endpoint responds successfully" in result.proposal.health_assertions[0].description
    assert len(gateway.calls) == 2


def test_lambda_http_response_feedback_targets_the_declared_api_gateway_stage():
    gateway = RecordingGateway(None)

    def incompatible_then_correct(request, document):
        output = proposal(request, document)
        output["resources"] = [
            {
                "resource_id": "health-handler-7a1",
                "resource_type": "aws_lambda_function",
                "name": "function",
                "arguments": {},
                "outputs": [{"name": "function_arn", "value_type": "aws_arn"}],
                "rationale": "Handles application requests.",
            },
            {
                "resource_id": "http-api-4c2",
                "resource_type": "aws_apigatewayv2_api",
                "name": "http_api",
                "arguments": {},
                "outputs": [{"name": "api_id", "value_type": "resource_name"}],
                "rationale": "Exposes the selected application HTTP API.",
            },
            {
                "resource_id": "integration-x90",
                "resource_type": "aws_apigatewayv2_integration",
                "name": "http_integration",
                "arguments": {
                    "api_id": {
                        "kind": "resource_reference",
                        "resource_id": "http-api-4c2",
                        "output_name": "api_id",
                        "value_type": "resource_name",
                    },
                    "integration_uri": {
                        "kind": "resource_reference",
                        "resource_id": "health-handler-7a1",
                        "output_name": "function_arn",
                        "value_type": "aws_arn",
                    },
                },
                "outputs": [{"name": "integration_id", "value_type": "resource_name"}],
                "rationale": "Connects the selected API to the Lambda function.",
            },
            {
                "resource_id": "route-y90",
                "resource_type": "aws_apigatewayv2_route",
                "name": "http_route",
                "arguments": {
                    "api_id": {
                        "kind": "resource_reference",
                        "resource_id": "http-api-4c2",
                        "output_name": "api_id",
                        "value_type": "resource_name",
                    },
                    "target": {
                        "kind": "resource_reference",
                        "resource_id": "integration-x90",
                        "output_name": "integration_id",
                        "value_type": "resource_name",
                    },
                },
                "rationale": "Routes HTTP requests through the Lambda integration.",
            },
            {
                "resource_id": "gateway-stage-22",
                "resource_type": "aws_apigatewayv2_stage",
                "name": "gateway_stage",
                "arguments": {
                    "api_id": {
                        "kind": "resource_reference",
                        "resource_id": "http-api-4c2",
                        "output_name": "api_id",
                        "value_type": "resource_name",
                    }
                },
                "rationale": "Exposes the HTTP API for the health check.",
            },
        ]
        output["health_assertions"] = [
            {
                "kind": "http_response",
                "target_resource_id": (
                    "health-handler-7a1" if len(gateway.calls) == 1 else "gateway-stage-22"
                ),
                "path": "/health",
                "method": "GET",
                "expected_status_code": 200,
                "description": "The HTTP application health endpoint responds successfully.",
            }
        ]
        return output

    gateway.output = incompatible_then_correct
    instance = NovaTerraformGenerator(
        gateway=gateway, max_output_tokens=800, timeout_seconds=30
    )
    approved_plan = {"summary": {"selected_profile": "aws-lambda-api"}, "target": {"region": "us-east-1"}}
    result = instance.generate(
        approved_plan=approved_plan,
        tenant=scope(),
        source_revision="revision-123",
    )

    repair_feedback = gateway.calls[1][1]["validation_feedback"]
    assert repair_feedback == [
        {
            "code": "value_error",
            "field": "health_assertions[*].target_resource_id",
            "issue": "incompatible_health_target",
            "guidance": _LAMBDA_HTTP_RESPONSE_GUIDANCE,
            "assertion_kind": "http_response",
            "observed_resource_type": "aws_lambda_function",
        }
    ]
    assert not any(
        resource_id in str(repair_feedback)
        for resource_id in ("health-handler-7a1", "http-api-4c2", "gateway-stage-22")
    )
    assert gateway.calls[0][1]["trusted_generation_context"] == gateway.calls[1][1][
        "trusted_generation_context"
    ]
    assert result.proposal.health_assertions[0].kind == "http_response"
    assert result.proposal.health_assertions[0].target_resource_id == "gateway-stage-22"
    assert len(gateway.calls) == 2


def test_api_gateway_route_http_response_target_is_normalized_from_one_exact_declared_graph():
    def graph_with_lambda_health_target(request, document, health_target="route"):
        output = proposal(request, document)
        output["resources"] = [
            {
                "resource_id": "function",
                "resource_type": "aws_lambda_function",
                "name": "function",
                "arguments": {},
                "outputs": [{"name": "arn", "value_type": "aws_arn"}],
                "rationale": "Handles application requests.",
            },
            {
                "resource_id": "api",
                "resource_type": "aws_apigatewayv2_api",
                "name": "api",
                "arguments": {},
                "outputs": [{"name": "id", "value_type": "resource_name"}],
                "rationale": "Exposes the application API.",
            },
            {
                "resource_id": "integration",
                "resource_type": "aws_apigatewayv2_integration",
                "name": "integration",
                "arguments": {
                    "api_id": {
                        "kind": "resource_reference",
                        "resource_id": "api",
                        "output_name": "id",
                        "value_type": "resource_name",
                    },
                    "integration_uri": {
                        "kind": "resource_reference",
                        "resource_id": "function",
                        "output_name": "arn",
                        "value_type": "aws_arn",
                    },
                },
                "outputs": [{"name": "integration_id", "value_type": "resource_name"}],
                "rationale": "Connects the API to the Lambda function.",
            },
            {
                "resource_id": "route",
                "resource_type": "aws_apigatewayv2_route",
                "name": "route",
                "arguments": {
                    "api_id": {
                        "kind": "resource_reference",
                        "resource_id": "api",
                        "output_name": "id",
                        "value_type": "resource_name",
                    },
                    "route_key": "GET /health",
                    "target": {
                        "kind": "resource_reference",
                        "resource_id": "integration",
                        "output_name": "integration_id",
                        "value_type": "resource_name",
                    },
                },
                "rationale": "Routes the health request to the integration.",
            },
            {
                "resource_id": "stage",
                "resource_type": "aws_apigatewayv2_stage",
                "name": "stage",
                "arguments": {
                    "api_id": {
                        "kind": "resource_reference",
                        "resource_id": "api",
                        "output_name": "id",
                        "value_type": "resource_name",
                    }
                },
                "rationale": "Publishes the declared API route.",
            },
        ]
        output["health_assertions"] = [
            {
                "kind": "http_response",
                "target_resource_id": health_target,
                "path": "/health",
                "method": "GET",
                "expected_status_code": 200,
                "description": "HTTP health endpoint responds successfully.",
            }
        ]
        return output

    gateway = RecordingGateway(graph_with_lambda_health_target)
    instance = NovaTerraformGenerator(gateway=gateway, max_output_tokens=800, timeout_seconds=30)
    result = instance.generate(
        approved_plan={
            "summary": {"selected_profile": "aws-lambda-api"},
            "target": {"region": "us-east-1"},
        },
        tenant=scope(),
        source_revision="revision-123",
    )

    assert result.proposal.health_assertions[0].kind == "http_response"
    assert result.proposal.health_assertions[0].target_resource_id == "stage"
    assert result.proposal.health_assertions[0].path == "/health"
    assert result.proposal.health_assertions[0].method == "GET"
    integration = next(
        item for item in result.proposal.resources if item.resource_type == "aws_apigatewayv2_integration"
    )
    route = next(
        item for item in result.proposal.resources if item.resource_type == "aws_apigatewayv2_route"
    )
    assert [item.name for item in integration.outputs] == ["integration_id", "id"]
    assert route.arguments["target"]["output_name"] == "id"
    from davdeploy.generated_deployment_contract import terraform_resource_blocks

    blocks = terraform_resource_blocks(result.proposal)
    assert blocks["aws_apigatewayv2_route"]["route"]["target"] == (
        "integrations/${aws_apigatewayv2_integration.integration.id}"
    )
    assert len(gateway.calls) == 1

    gateway.output = lambda request, document: graph_with_lambda_health_target(
        request, document, "function"
    )
    lambda_result = instance.generate(
        approved_plan={
            "summary": {"selected_profile": "aws-lambda-api"},
            "target": {"region": "us-east-1"},
        },
        tenant=scope(),
        source_revision="revision-123",
    )
    assert lambda_result.proposal.health_assertions[0].target_resource_id == "stage"

    def ambiguous_graph(request, document):
        output = graph_with_lambda_health_target(request, document)
        output["resources"].append(
            {
                "resource_id": "second-stage",
                "resource_type": "aws_apigatewayv2_stage",
                "name": "second_stage",
                "arguments": {
                    "api_id": {
                        "kind": "resource_reference",
                        "resource_id": "api",
                        "output_name": "id",
                        "value_type": "resource_name",
                    }
                },
                "rationale": "Adds an ambiguous second stage.",
            }
        )
        return output

    def duplicate_route_graph(request, document):
        output = graph_with_lambda_health_target(request, document)
        duplicate = next(
            resource
            for resource in output["resources"]
            if resource["resource_type"] == "aws_apigatewayv2_route"
        ).copy()
        duplicate["resource_id"] = "second-exact-route"
        duplicate["name"] = "second_exact_route"
        output["resources"].append(duplicate)
        return output

    def missing_stage(request, document):
        output = graph_with_lambda_health_target(request, document)
        output["resources"] = [
            resource for resource in output["resources"] if resource["resource_id"] != "stage"
        ]
        return output

    for output_factory in (ambiguous_graph, duplicate_route_graph, missing_stage):
        gateway.output = output_factory
        with pytest.raises(NovaTerraformGenerationFailed) as failure:
            instance.generate(
                approved_plan={
                    "summary": {"selected_profile": "aws-lambda-api"},
                    "target": {"region": "us-east-1"},
                },
                tenant=scope(),
                source_revision="revision-123",
            )
        feedback = failure.value.validation_feedback[0]
        assert feedback == {
            "code": "value_error",
            "field": "health_assertions[*].target_resource_id",
            "issue": "incompatible_health_target",
            "guidance": _API_GATEWAY_ROUTE_HTTP_RESPONSE_GUIDANCE,
            "assertion_kind": "http_response",
            "observed_resource_type": "aws_apigatewayv2_route",
        }
        assert not any(
            secret in str(feedback)
            for secret in ("second-stage", "second-exact-route", "GET /health")
        )


def test_lambda_http_response_without_declared_api_stage_fails_with_actionable_feedback():
    def unsupported_health_target(request, document):
        output = proposal(request, document)
        output["resources"] = [
            {
                "resource_id": "health-handler-7a1",
                "resource_type": "aws_lambda_function",
                "name": "health_handler",
                "arguments": {},
                "rationale": "Handles application requests.",
            }
        ]
        output["health_assertions"] = [
            {
                "kind": "http_response",
                "target_resource_id": "health-handler-7a1",
                "path": "/health",
                "method": "GET",
                "expected_status_code": 200,
                "description": "The HTTP application health endpoint responds successfully.",
            }
        ]
        return output

    gateway = RecordingGateway(unsupported_health_target)
    instance = NovaTerraformGenerator(
        gateway=gateway, max_output_tokens=800, timeout_seconds=30
    )
    with pytest.raises(NovaTerraformGenerationFailed) as failure:
        instance.generate(
            approved_plan={"summary": {"selected_profile": "aws-lambda-api"}, "target": {"region": "us-east-1"}},
            tenant=scope(),
            source_revision="revision-123",
        )

    assert failure.value.validation_feedback == (
        {
            "code": "value_error",
            "field": "health_assertions[*].target_resource_id",
            "issue": "incompatible_health_target",
            "guidance": _LAMBDA_HTTP_RESPONSE_GUIDANCE,
            "assertion_kind": "http_response",
            "observed_resource_type": "aws_lambda_function",
        },
    )
    assert len(gateway.calls) == 2


def test_missing_event_binding_feedback_repairs_with_typed_queue_and_lambda_references():
    gateway = RecordingGateway(None)

    def missing_then_correct(request, document):
        return queue_lambda_event_proposal(
            request, document, include_binding=len(gateway.calls) > 1
        )

    gateway.output = missing_then_correct
    instance = NovaTerraformGenerator(
        gateway=gateway, max_output_tokens=800, timeout_seconds=30
    )
    approved_plan = {
        "summary": {"selected_profile": "aws-lambda-api"},
        "target": {"region": "us-east-1"},
    }
    result = instance.generate(
        approved_plan=approved_plan,
        tenant=scope(),
        source_revision="revision-123",
    )

    repair_feedback = gateway.calls[1][1]["validation_feedback"]
    assert repair_feedback == [
        {
            "code": "value_error",
            "field": "proposal",
            "issue": "missing_event_binding",
            "guidance": _LAMBDA_EVENT_BINDING_GUIDANCE,
        }
    ]
    assert not any(
        value in str(repair_feedback)
        for value in ("work-queue", "work-handler", "queue-binding")
    )
    assert gateway.calls[0][1]["trusted_generation_context"] == gateway.calls[1][1][
        "trusted_generation_context"
    ]
    assertion = result.proposal.health_assertions[0]
    assert assertion.kind == "event_processing"
    assert assertion.target_resource_id == "work-handler"
    assert assertion.source_resource_id == "work-queue"
    mapping = next(
        item
        for item in result.proposal.resources
        if item.resource_type == "aws_lambda_event_source_mapping"
    )
    assert mapping.arguments["event_source_arn"] == {
        "kind": "resource_reference",
        "resource_id": "work-queue",
        "output_name": "arn",
        "value_type": "aws_arn",
    }
    assert mapping.arguments["function_name"] == {
        "kind": "resource_reference",
        "resource_id": "work-handler",
        "output_name": "arn",
        "value_type": "aws_arn",
    }
    assert len(gateway.calls) == 2


def test_missing_event_binding_without_valid_declared_resources_fails_closed():
    gateway = RecordingGateway(
        lambda request, document: queue_lambda_event_proposal(
            request, document, include_binding=False
        )
    )
    instance = NovaTerraformGenerator(
        gateway=gateway, max_output_tokens=800, timeout_seconds=30
    )

    with pytest.raises(NovaTerraformGenerationFailed) as failure:
        instance.generate(
            approved_plan={
                "summary": {"selected_profile": "aws-lambda-api"},
                "target": {"region": "us-east-1"},
            },
            tenant=scope(),
            source_revision="revision-123",
        )

    assert failure.value.attempt_count == 2
    assert failure.value.validation_feedback == (
        {
            "code": "value_error",
            "field": "proposal",
            "issue": "missing_event_binding",
            "guidance": _LAMBDA_EVENT_BINDING_GUIDANCE,
        },
    )
    assert len(gateway.calls) == 2


def test_lambda_container_readiness_without_declared_alternative_fails_closed():
    def unsupported_health_target(request, document):
        output = proposal(request, document)
        output["resources"] = [
            {
                "resource_id": "health-handler-7a1",
                "resource_type": "aws_lambda_function",
                "name": "health_handler",
                "arguments": {},
                "rationale": "Handles application requests.",
            }
        ]
        output["health_assertions"] = [
            {
                "kind": "container_readiness",
                "target_resource_id": "health-handler-7a1",
                "description": "The application must be ready to serve requests.",
            }
        ]
        return output

    instance = NovaTerraformGenerator(
        gateway=RecordingGateway(unsupported_health_target),
        max_output_tokens=800,
        timeout_seconds=30,
    )
    with pytest.raises(NovaTerraformGenerationFailed) as failure:
        instance.generate(
            approved_plan={"target": {"region": "us-east-1"}},
            tenant=scope(),
            source_revision="revision-123",
        )

    assert failure.value.attempt_count == 2
    assert failure.value.validation_feedback == (
        {
            "code": "value_error",
            "field": "health_assertions[*].target_resource_id",
            "issue": "incompatible_health_target",
            "guidance": _LAMBDA_CONTAINER_READINESS_GUIDANCE,
            "assertion_kind": "container_readiness",
            "observed_resource_type": "aws_lambda_function",
        },
    )
    assert "report that limitation" in failure.value.validation_feedback[0]["guidance"]
    assert "health-handler-7a1" not in str(failure.value.validation_feedback)
    assert len(instance.gateway.calls) == 2


def test_health_assertion_pattern_feedback_keeps_the_canonical_nested_field():
    invalid = {
        "contract_version": "1.1",
        "source_revision": "revision-123",
        "context_digest": "0" * 64,
        "resources": [
            {
                "resource_id": "api",
                "resource_type": "aws_s3_bucket",
                "name": "files",
                "arguments": {},
                "rationale": "Synthetic test resource.",
            }
        ],
        "requirements": {"region": "us-east-1"},
        "health_assertions": [
            {
                "kind": "storage_roundtrip",
                "target_resource_id": "bad_id",
                "description": "Synthetic storage check.",
            }
        ],
    }
    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(invalid)

    feedback = _sanitize_pydantic_feedback(error.value)
    assert feedback == [
        {
            "code": "string_pattern_mismatch",
            "field": "health_assertions[*].target_resource_id",
            "guidance": _ID_PATTERN_GUIDANCE,
        }
    ]


@pytest.mark.parametrize(("payload_size", "code"), [(0, "greater_than_equal"), (4097, "less_than_equal")])
def test_health_payload_bounds_return_fixed_safe_guidance(payload_size, code):
    invalid = {
        "contract_version": "1.1",
        "source_revision": "revision-123",
        "context_digest": "0" * 64,
        "resources": [
            {
                "resource_id": "files",
                "resource_type": "aws_s3_bucket",
                "name": "files",
                "arguments": {},
                "rationale": "Synthetic test resource.",
            }
        ],
        "requirements": {"region": "us-east-1"},
        "health_assertions": [
            {
                "kind": "storage_roundtrip",
                "target_resource_id": "files",
                "description": "Synthetic storage check.",
                "payload_size_bytes": payload_size,
            }
        ],
    }
    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(invalid)

    feedback = _sanitize_pydantic_feedback(error.value)
    item = next(entry for entry in feedback if entry["field"] == "health_assertions[*].payload_size_bytes")
    assert item == {
        "code": code,
        "field": "health_assertions[*].payload_size_bytes",
        "guidance": _HEALTH_PAYLOAD_SIZE_GUIDANCE,
    }
    assert set(item) == {"code", "field", "guidance"}


def test_health_payload_size_on_wrong_assertion_kind_is_rejected_with_guidance():
    invalid = {
        "contract_version": "1.1",
        "source_revision": "revision-123",
        "context_digest": "0" * 64,
        "resources": [
            {
                "resource_id": "api",
                "resource_type": "aws_s3_bucket",
                "name": "files",
                "arguments": {},
                "rationale": "Synthetic test resource.",
            }
        ],
        "requirements": {"region": "us-east-1"},
        "health_assertions": [
            {
                "kind": "http_response",
                "target_resource_id": "api",
                "description": "Synthetic HTTP check.",
                "payload_size_bytes": 128,
            }
        ],
    }
    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(invalid)

    feedback = _sanitize_pydantic_feedback(error.value)
    item = next(
        entry
        for entry in feedback
        if entry["field"] == "health_assertions[*].payload_size_bytes"
        and entry["code"] == "extra_forbidden"
    )
    assert item["guidance"] == _HEALTH_PAYLOAD_SIZE_GUIDANCE
    assert "128" not in repr(feedback)


def test_unknown_health_payload_error_uses_fixed_guidance_and_redacts_details():
    from pydantic_core import PydanticCustomError

    error = ValidationError.from_exception_data(
        "GeneratedDeploymentProposal",
        [
            {
                "type": PydanticCustomError(
                    "private_payload_validator",
                    "private value {secret}",
                    {"secret": "must-not-escape"},
                ),
                "loc": ("health_assertions", 0, "payload_size_bytes"),
                "input": 987654,
            }
        ],
    )

    feedback = _sanitize_pydantic_feedback(error)
    assert feedback == [
        {
            "code": "invalid",
            "field": "health_assertions[*].payload_size_bytes",
            "guidance": _HEALTH_PAYLOAD_SIZE_GUIDANCE,
        }
    ]
    rendered = repr(feedback)
    assert "private_payload_validator" not in rendered
    assert "must-not-escape" not in rendered
    assert "987654" not in rendered


def test_resource_name_pattern_feedback_distinguishes_name_from_resource_id():
    invalid = {
        "contract_version": "1.1",
        "source_revision": "revision-123",
        "context_digest": "0" * 64,
        "resources": [
            {
                "resource_id": "api-service",
                "resource_type": "aws_s3_bucket",
                "name": "api-service",
                "arguments": {},
                "rationale": "Synthetic test resource.",
            }
        ],
        "requirements": {"region": "us-east-1"},
    }
    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(invalid)

    feedback = _sanitize_pydantic_feedback(error.value)
    assert feedback[0] == {
        "code": "string_pattern_mismatch",
        "field": "resources[*].name",
        "guidance": _RESOURCE_NAME_GUIDANCE,
    }
    assert all(item["field"] != "resources[*].resource_id" for item in feedback)


def test_resource_type_pattern_feedback_is_actionable_and_redacts_invalid_value():
    invalid_type = "AWS_Private_Type_with-secret-marker"
    invalid = {
        "contract_version": "1.1",
        "source_revision": "revision-123",
        "context_digest": "0" * 64,
        "resources": [
            {
                "resource_id": "api",
                "resource_type": invalid_type,
                "name": "api",
                "arguments": {},
                "rationale": "Synthetic test resource.",
            }
        ],
        "requirements": {"region": "us-east-1"},
    }
    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(invalid)

    feedback = _sanitize_pydantic_feedback(error.value)
    type_feedback = next(
        item for item in feedback if item["field"] == "resources[*].resource_type"
    )
    assert type_feedback == {
        "code": "string_pattern_mismatch",
        "field": "resources[*].resource_type",
        "guidance": _RESOURCE_TYPE_GUIDANCE,
    }
    assert invalid_type not in repr(feedback)
    assert "aws_[a-z0-9_]{2,120}" in type_feedback["guidance"]
    assert _validation_guidance(
        "string_pattern_mismatch", "resources[*].resource_type"
    ) == _RESOURCE_TYPE_GUIDANCE

    def invalid_resource_type(request, document):
        result = _valid_proposal(request, document)
        result["resources"][0]["resource_type"] = invalid_type
        return result

    gateway = SequenceGateway([invalid_resource_type, _valid_proposal])
    NovaTerraformGenerator(
        gateway=gateway, max_output_tokens=800, timeout_seconds=30
    ).generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="resource-type-pattern-repair",
    )
    repair = gateway.calls[1][1]
    assert repair["validation_feedback"][0]["guidance"] == _RESOURCE_TYPE_GUIDANCE
    assert invalid_type not in str(repair)
    assert gateway.calls[0][1]["trusted_generation_context"] == repair[
        "trusted_generation_context"
    ]


def test_resource_id_pattern_feedback_is_actionable_and_redacts_invalid_value():
    invalid_id = "AWS_Resource_Identifier_Too_Long"
    invalid = {
        "contract_version": "1.1",
        "source_revision": "revision-123",
        "context_digest": "0" * 64,
        "resources": [
            {
                "resource_id": invalid_id,
                "resource_type": "aws_s3_bucket",
                "name": "files",
                "arguments": {},
                "rationale": "Synthetic test resource.",
            }
        ],
        "requirements": {"region": "us-east-1"},
    }
    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(invalid)

    feedback = _sanitize_pydantic_feedback(error.value)
    item = next(entry for entry in feedback if entry["field"] == "resources[*].resource_id")
    assert item == {
        "code": "string_pattern_mismatch",
        "field": "resources[*].resource_id",
        "guidance": _ID_PATTERN_GUIDANCE,
    }
    rendered = repr(feedback)
    assert invalid_id not in rendered
    assert "AWS_Resource" not in rendered


def test_unknown_validator_error_keeps_safe_path_and_uses_fixed_field_guidance():
    from pydantic_core import PydanticCustomError

    error = ValidationError.from_exception_data(
        "GeneratedDeploymentProposal",
        [
            {
                "type": PydanticCustomError(
                    "private_validator_code",
                    "private validator detail: {secret}",
                    {"secret": "must-not-escape"},
                ),
                "loc": ("resources", 0, "name"),
                "input": "private-invalid-value",
            }
        ],
    )

    feedback = _sanitize_pydantic_feedback(error)
    assert feedback == [
        {
            "code": "invalid",
            "field": "resources[*].name",
            "guidance": _RESOURCE_NAME_GUIDANCE,
        }
    ]
    failure = NovaTerraformGenerationFailed(
        "bounded failure",
        attempt_count=2,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=tuple(feedback),
    )
    assert failure.validation_feedback == tuple(feedback)
    assert "private_validator_code" not in repr(failure.validation_feedback)
    assert "must-not-escape" not in repr(failure.validation_feedback)
    assert "private-invalid-value" not in repr(failure.validation_feedback)


def test_unknown_nested_path_is_truncated_before_unrecognized_argument_name():
    from pydantic_core import PydanticCustomError

    error = ValidationError.from_exception_data(
        "GeneratedDeploymentProposal",
        [
            {
                "type": PydanticCustomError(
                    "private_nested_validator_code",
                    "private detail: {secret}",
                    {"secret": "do-not-expose"},
                ),
                "loc": ("resources", 0, "arguments", "untrusted_private_attribute"),
                "input": "private-input-value",
            }
        ],
    )

    feedback = _sanitize_pydantic_feedback(error)
    assert feedback == [
        {
            "code": "invalid",
            "field": "resources[*].arguments",
            "guidance": _UNKNOWN_ARGUMENTS_FIELD_GUIDANCE,
        }
    ]
    assert _is_canonical_feedback_path(feedback[0]["field"])
    rendered = repr(feedback)
    assert "private_nested_validator_code" not in rendered
    assert "untrusted_private_attribute" not in rendered
    assert "do-not-expose" not in rendered
    assert "private-input-value" not in rendered


@pytest.mark.parametrize(
    ("location", "expected"),
    [
        (("resources", 0, "name"), "resources[*].name"),
        (("resources", 0, "arguments", object()), "resources[*].arguments"),
        (("requirements", "region", object()), "requirements.region"),
        (("untrusted_top_level", "field"), "proposal"),
        (("resources", "not-an-index", "name"), "resources"),
        (123, "proposal"),
    ],
)
def test_unknown_error_paths_fail_closed_to_canonical_schema_prefix(location, expected):
    field = _canonical_field_path(location)
    assert field == expected
    assert _is_canonical_feedback_path(field)
    assert not _is_canonical_feedback_path("resources[*].untrusted_private_attribute")


def test_resource_graph_feedback_uses_fixed_guidance_for_unknown_dependency():
    invalid = {
        "contract_version": "1.1",
        "source_revision": "revision-123",
        "context_digest": "0" * 64,
        "resources": [
            {
                "resource_id": "api",
                "resource_type": "aws_s3_bucket",
                "name": "files",
                "arguments": {},
                "depends_on": ["missing"],
                "rationale": "Synthetic test resource.",
            }
        ],
        "requirements": {"region": "us-east-1"},
    }
    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(invalid)

    assert _sanitize_pydantic_feedback(error.value) == [
        {
            "code": "value_error",
            "field": "proposal",
            "issue": "unknown_dependency",
            "guidance": _GRAPH_VALIDATION_FEEDBACK[
                "dependencies must reference other declared resources"
            ][1],
        }
    ]


@pytest.mark.parametrize(
    ("cause", "issue"),
    [
        ("dependencies must reference other declared resources", "unknown_dependency"),
        ("resource dependency graph must be acyclic", "dependency_cycle"),
        ("resource IDs must be unique", "duplicate_resource_id"),
        ("Terraform resource addresses must be unique", "duplicate_terraform_address"),
        ("references must target a declared resource", "unknown_resource_reference"),
        ("references must name a declared output", "unknown_reference_output"),
        ("reference must match a declared output type", "reference_type_mismatch"),
        ("health assertions must target declared resources", "unknown_health_target"),
        ("proposal assumptions and limitations must be bounded text", "invalid_assumption_text"),
        (
            "secret_reference values may only populate a Lambda secret ARN environment variable or a validated RDS secret grant",
            "invalid_secret_reference_location",
        ),
        ("health assertion target resource type is incompatible", "incompatible_health_target"),
        ("event probes must reference a declared source queue", "unknown_event_source"),
        ("event probe source must be an SQS queue", "unsupported_event_source"),
        ("event probes require a declared SQS-to-Lambda event binding", "missing_event_binding"),
        ("cost assumptions must target declared resources", "unknown_cost_resource"),
    ],
)
def test_known_graph_validator_causes_map_to_distinct_fixed_feedback(cause, issue):
    error = ValueError(cause)

    assert _validation_issue("value_error", "proposal", error) == issue
    guidance = _validation_guidance("value_error", "proposal", error)
    assert guidance == _GRAPH_VALIDATION_FEEDBACK[cause][1]
    assert cause not in guidance
    failure = NovaTerraformGenerationFailed(
        "safe failure",
        attempt_count=1,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=(
            {"code": "value_error", "field": "proposal", "issue": issue, "guidance": guidance},
        ),
    )
    assert failure.validation_feedback == (
        {"code": "value_error", "field": "proposal", "issue": issue, "guidance": guidance},
    )


def test_duplicate_terraform_address_feedback_gives_safe_unique_name_repair():
    cause = "Terraform resource addresses must be unique"
    guidance = _validation_guidance("value_error", "proposal", ValueError(cause))

    assert guidance == _GRAPH_VALIDATION_FEEDBACK[cause][1]
    assert "Each (resource_type, name) pair must be unique" in guidance
    assert "suffix a later collision with _2, then _3" in guidance
    assert "worker and worker_2" in guidance
    assert "Do not change resource IDs, resource types, references, dependencies" in guidance
    assert "report the limitation" in guidance
    assert "db-primary" not in guidance

    failure = NovaTerraformGenerationFailed(
        "safe failure",
        attempt_count=1,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=(
            {
                "code": "value_error",
                "field": "proposal",
                "issue": "duplicate_terraform_address",
                "guidance": guidance,
            },
        ),
    )
    assert failure.validation_feedback[0]["guidance"] == guidance


@pytest.mark.parametrize(
    ("target_type", "target_arguments", "location"),
    [
        (
            "aws_ecs_task_definition",
            {"container_definitions": [{"secrets": [{"valueFrom": "placeholder"}]}]},
            "non_lambda_resource",
        ),
        (
            "aws_lambda_function",
            {"environment": [{"variables": {"DATABASE_PASSWORD": "placeholder"}}]},
            "lambda_environment_variable_name",
        ),
        (
            "aws_lambda_function",
            {"kms_key_arn": "placeholder"},
            "lambda_other_argument",
        ),
        (
            "aws_lambda_event_source_mapping",
            {"source_access_configuration": [{"type": "BASIC_AUTH", "uri": "placeholder"}]},
            "non_lambda_resource",
        ),
    ],
)
def test_secret_reference_location_feedback_is_safe_and_persisted(
    target_type, target_arguments, location
):
    reference = {
        "kind": "resource_reference",
        "resource_id": "database-secret",
        "output_name": "master_user_secret[0].secret_arn",
        "value_type": "secret_reference",
    }
    if target_type == "aws_ecs_task_definition":
        target_arguments["container_definitions"][0]["secrets"][0]["valueFrom"] = reference
    else:
        if "source_access_configuration" in target_arguments:
            target_arguments["source_access_configuration"][0]["uri"] = reference
        elif "environment" in target_arguments:
            target_arguments["environment"][0]["variables"]["DATABASE_PASSWORD"] = reference
        else:
            target_arguments["kms_key_arn"] = reference
    raw = {
        "contract_version": "1.1",
        "source_revision": "revision-123",
        "context_digest": "a" * 64,
        "resources": [
            {
                "resource_id": "database-secret",
                "resource_type": "aws_rds_cluster",
                "name": "database",
                "arguments": {"manage_master_user_password": True},
                "outputs": [
                    {
                        "name": "master_user_secret[0].secret_arn",
                        "value_type": "secret_reference",
                    }
                ],
                "rationale": "Uses the provider-managed database credential.",
            },
            {
                "resource_id": "worker-secret-target",
                "resource_type": target_type,
                "name": "application",
                "arguments": target_arguments,
                "rationale": "Receives the database credential.",
            },
        ],
        "requirements": {"region": "us-east-1"},
    }
    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(raw)

    feedback = _sanitize_pydantic_feedback(error.value)
    expected_guidance = (
        _LAMBDA_EVENT_SOURCE_MAPPING_SECRET_REFERENCE_GUIDANCE
        if target_type == "aws_lambda_event_source_mapping"
        else _SECRET_REFERENCE_LOCATION_GUIDANCE[location]
    )
    assert feedback == [
        {
            "code": "value_error",
            "field": "resources[*].arguments",
            "issue": "invalid_secret_reference_location",
            "guidance": expected_guidance,
            "observed_resource_type": target_type,
            "secret_reference_location": location,
        }
    ]
    assert "database-secret" not in str(feedback)
    assert "worker-secret-target" not in str(feedback)
    assert "DATABASE_PASSWORD" not in str(feedback)
    assert "kms_key_arn" not in str(feedback)
    if target_type == "aws_lambda_event_source_mapping":
        assert (
            "remove the model-authored `secret_reference` from the mapping"
            in feedback[0]["guidance"]
        )
        assert "report that limitation" in feedback[0]["guidance"]
        assert "worker-secret-target" not in feedback[0]["guidance"]

    failure = NovaTerraformGenerationFailed(
        "safe failure",
        attempt_count=2,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=tuple(feedback),
    )
    assert failure.validation_feedback == tuple(feedback)
    hostile = NovaTerraformGenerationFailed(
        "safe failure",
        attempt_count=2,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=(
            {
                **feedback[0],
                "observed_resource_type": "untrusted-resource-id",
                "secret_reference_location": "untrusted-location",
                "resource_id": "must-not-escape",
            },
        ),
    )
    assert hostile.validation_feedback == (
        {key: feedback[0][key] for key in ("code", "field", "issue", "guidance")},
    )
    assert "must-not-escape" not in str(hostile.validation_feedback)


def test_secret_location_feedback_precedes_expression_error_without_dropping_feedback():
    feedback = [
        {
            "code": "value_error",
            "field": "resources[*]",
            "issue": "terraform_expression",
            "guidance": "Use literal JSON only.",
        },
        {
            "code": "value_error",
            "field": "resources[*].arguments",
            "issue": "invalid_secret_reference_location",
            "secret_reference_location": "lambda_other_argument",
            "guidance": _SECRET_REFERENCE_LOCATION_GUIDANCE["lambda_other_argument"],
        },
        {"code": "value_error", "field": "proposal", "issue": "unknown_dependency"},
    ]

    ordered = _prioritize_secret_reference_location_feedback(feedback)

    assert ordered == [feedback[1], feedback[0], feedback[2]]
    assert len(ordered) == len(feedback)
    assert "correct every listed issue in the same regenerated proposal" in (
        NOVA_TERRAFORM_GENERATION_TASK
    )
    assert "remove every `secret_reference` object from all " in (
        NOVA_TERRAFORM_GENERATION_TASK
    )
    assert "resolve that exact issue before generic terraform_expression feedback" in (
        NOVA_TERRAFORM_GENERATION_TASK
    )
    assert "Check the whole graph again after every repair" in NOVA_TERRAFORM_GENERATION_TASK
    assert "keep every other argument a literal JSON value" in NOVA_TERRAFORM_GENERATION_TASK
    assert NOVA_TERRAFORM_PROMPT_VERSION == "terraform-nova2-contract-v114"


def test_top_level_resources_shape_feedback_is_actionable_and_value_free():
    document = {
        "trusted_generation_context": {
            "context_digest": "a" * 64,
            "region": "us-east-1",
        }
    }
    raw = proposal(None, document)
    raw["resources"] = {"private-wrapper-marker": "not-a-list"}

    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(raw)

    feedback = _sanitize_pydantic_feedback(error.value, raw)
    assert feedback == [
        {
            "code": "tuple_type",
            "field": "resources",
            "issue": "resource_list_shape",
            "guidance": _RESOURCE_LIST_GUIDANCE,
        }
    ]
    assert "private-wrapper-marker" not in str(feedback)
    failure = NovaTerraformGenerationFailed(
        "safe failure",
        attempt_count=1,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=tuple(feedback),
    )
    assert failure.validation_feedback == tuple(feedback)
    assert "1 to 200" in NOVA_TERRAFORM_GENERATION_TASK
    assert "private-wrapper-marker" not in str(failure.validation_feedback)
    assert _validation_issue("invalid", "resources") == "resource_list_shape"
    assert _validation_guidance("invalid", "resources") == _RESOURCE_LIST_GUIDANCE


@pytest.mark.parametrize(
    ("resource_count", "expected_code", "expected_guidance"),
    [
        (0, "too_short", _EMPTY_RESOURCE_LIST_GUIDANCE),
        (201, "too_long", _RESOURCE_LIST_GUIDANCE),
    ],
)
def test_top_level_resources_count_feedback_exposes_only_contract_bound(
    resource_count, expected_code, expected_guidance
):
    document = {
        "trusted_generation_context": {
            "context_digest": "a" * 64,
            "region": "us-east-1",
        }
    }
    raw = proposal(None, document)
    resource = raw["resources"][0]
    raw["resources"] = [resource.copy() for _ in range(resource_count)]

    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(raw)

    feedback = _sanitize_pydantic_feedback(error.value, raw)
    assert feedback == [
        {
            "code": expected_code,
            "field": "resources",
            "issue": "resource_count",
            "guidance": expected_guidance,
        }
    ]
    assert "1 to 200" in feedback[0]["guidance"]
    if resource_count == 0:
        assert "cannot be empty" in feedback[0]["guidance"]
        assert "placeholder resource" in feedback[0]["guidance"]
        assert "do not repeat an empty list" in NOVA_TERRAFORM_GENERATION_TASK
        assert '"resource_type":"aws_sqs_queue"' in feedback[0]["guidance"]
        assert "only when an asynchronous queue is an approved requirement" in feedback[0]["guidance"]
        assert "include every resource needed for the full behavior" in feedback[0]["guidance"]
    failure = NovaTerraformGenerationFailed(
        "safe failure",
        attempt_count=1,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=tuple(feedback),
    )
    assert failure.validation_feedback == tuple(feedback)
    wrong_field = NovaTerraformGenerationFailed(
        "safe failure",
        attempt_count=1,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=(
            {**feedback[0], "field": "assumptions"},
        ),
    )
    assert wrong_field.validation_feedback == ()
    wrong_guidance = NovaTerraformGenerationFailed(
        "safe failure",
        attempt_count=1,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=(
            {**feedback[0], "guidance": _RESOURCE_LIST_GUIDANCE},
        ),
    )
    if resource_count == 0:
        assert wrong_guidance.validation_feedback == ()


def test_pydantic_list_length_codes_stay_generic_outside_resources():
    document = {
        "trusted_generation_context": {
            "context_digest": "a" * 64,
            "region": "us-east-1",
        }
    }
    raw = proposal(None, document)
    raw["assumptions"] = ["safe assumption"] * 65

    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(raw)

    feedback = _sanitize_pydantic_feedback(error.value, raw)
    assert feedback[0]["code"] == "invalid"
    assert feedback[0]["field"] == "assumptions"
    assert "too_long" not in str(feedback)


def test_nova_repairs_lambda_secret_variable_name_with_bounded_feedback():
    gateway = RecordingGateway(None)

    def output(request, document):
        variable_name = "DATABASE_PASSWORD" if len(gateway.calls) == 1 else "DATABASE_SECRET_ARN"
        return {
            "contract_version": "1.1",
            "source_revision": "revision-123",
            "context_digest": document["trusted_generation_context"]["context_digest"],
            "resources": [
                {
                    "resource_id": "database",
                    "resource_type": "aws_rds_cluster",
                    "name": "database",
                    "arguments": {"manage_master_user_password": True},
                    "outputs": [
                        {
                            "name": "master_user_secret[0].secret_arn",
                            "value_type": "secret_reference",
                        }
                    ],
                    "rationale": "Uses a managed database credential.",
                },
                {
                    "resource_id": "api",
                    "resource_type": "aws_lambda_function",
                    "name": "api",
                    "arguments": {
                        "environment": [
                            {
                                "variables": {
                                    variable_name: {
                                        "kind": "resource_reference",
                                        "resource_id": "database",
                                        "output_name": "master_user_secret[0].secret_arn",
                                        "value_type": "secret_reference",
                                    }
                                }
                            }
                        ]
                    },
                    "rationale": "Connects the API to its database.",
                },
            ],
            "requirements": {
                "region": document["trusted_generation_context"]["region"]
            },
        }

    gateway.output = output
    instance = NovaTerraformGenerator(
        gateway=gateway, max_output_tokens=800, timeout_seconds=30
    )
    result = instance.generate(
        approved_plan={"summary": {}, "target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="revision-123",
    )

    assert len(gateway.calls) == 2
    feedback = gateway.calls[1][1]["validation_feedback"]
    assert feedback[0]["issue"] == "invalid_secret_reference_location"
    assert feedback[0]["observed_resource_type"] == "aws_lambda_function"
    assert feedback[0]["secret_reference_location"] == "lambda_environment_variable_name"
    assert "DATABASE_PASSWORD" not in str(feedback)
    assert "database" not in str(feedback)
    assert result.proposal.resources[1].arguments["environment"][0]["variables"].keys() == {
        "DATABASE_SECRET_ARN"
    }


def test_nova_moves_misplaced_secret_reference_to_lambda_environment():
    secret_reference = {
        "kind": "resource_reference",
        "resource_id": "database",
        "output_name": "master_user_secret[0].secret_arn",
        "value_type": "secret_reference",
    }

    def misplaced(request, document):
        result = _valid_proposal(request, document)
        result["resources"] = [
            {
                "resource_id": "database",
                "resource_type": "aws_rds_cluster",
                "name": "database",
                "arguments": {"manage_master_user_password": True},
                "outputs": [
                    {
                        "name": "master_user_secret[0].secret_arn",
                        "value_type": "secret_reference",
                        "sensitive": True,
                    }
                ],
                "rationale": "Uses the AWS-managed database master secret.",
            },
            {
                "resource_id": "api",
                "resource_type": "aws_lambda_function",
                "name": "api",
                "arguments": {"kms_key_arn": secret_reference},
                "rationale": "Connects the API to its database.",
            },
        ]
        return result

    def repaired(request, document):
        result = _valid_proposal(request, document)
        result["resources"] = [
            {
                "resource_id": "database",
                "resource_type": "aws_rds_cluster",
                "name": "database",
                "arguments": {"manage_master_user_password": True},
                "outputs": [
                    {
                        "name": "master_user_secret[0].secret_arn",
                        "value_type": "secret_reference",
                        "sensitive": True,
                    }
                ],
                "rationale": "Uses the AWS-managed database master secret.",
            },
            {
                "resource_id": "api",
                "resource_type": "aws_lambda_function",
                "name": "api",
                "arguments": {
                    "environment": [
                        {"variables": {"DATABASE_SECRET_ARN": secret_reference}}
                    ]
                },
                "rationale": "Reads the managed database secret by reference.",
            },
        ]
        return result

    gateway = SequenceGateway([misplaced, repaired])
    result = NovaTerraformGenerator(
        gateway=gateway, max_output_tokens=800, timeout_seconds=30
    ).generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="misplaced-secret-reference-1",
    )

    feedback = gateway.calls[1][1]["validation_feedback"][0]
    assert "Highest-priority repair rule:" in gateway.calls[1][1]["task"]
    assert feedback["issue"] == "invalid_secret_reference_location"
    assert feedback["secret_reference_location"] == "lambda_other_argument"
    assert "managed_rds_secret_consumers" in feedback["guidance"]
    assert "kms_key_arn" not in str(feedback)
    assert "master_user_secret[0].secret_arn" not in str(feedback)
    assert '"resource_id":"database"' not in str(feedback)
    assert result.proposal.resources[1].arguments == {
        "environment": [{"variables": {"DATABASE_SECRET_ARN": secret_reference}}]
    }
    assert NOVA_TERRAFORM_PROMPT_VERSION == "terraform-nova2-contract-v114"


def test_nova_repairs_secret_location_and_extra_resource_key_together():
    secret_reference = {
        "kind": "resource_reference",
        "resource_id": "database",
        "output_name": "master_user_secret[0].secret_arn",
        "value_type": "secret_reference",
    }

    def invalid(request, document):
        result = _valid_proposal(request, document)
        result["resources"] = [
            {
                "resource_id": "database",
                "resource_type": "aws_rds_cluster",
                "name": "database",
                "arguments": {"manage_master_user_password": True},
                "outputs": [
                    {
                        "name": "master_user_secret[0].secret_arn",
                        "value_type": "secret_reference",
                        "sensitive": True,
                    }
                ],
                "rationale": "Uses the AWS-managed database master secret.",
                "private_wrapper_key": "must-not-escape",
            },
            {
                "resource_id": "api",
                "resource_type": "aws_lambda_function",
                "name": "api",
                "arguments": {"kms_key_arn": secret_reference},
                "rationale": "Connects the API to its database.",
            },
        ]
        return result

    def repaired(request, document):
        result = _valid_proposal(request, document)
        result["resources"] = [
            {
                "resource_id": "database",
                "resource_type": "aws_rds_cluster",
                "name": "database",
                "arguments": {"manage_master_user_password": True},
                "outputs": [
                    {
                        "name": "master_user_secret[0].secret_arn",
                        "value_type": "secret_reference",
                        "sensitive": True,
                    }
                ],
                "rationale": "Uses the AWS-managed database master secret.",
            },
            {
                "resource_id": "api",
                "resource_type": "aws_lambda_function",
                "name": "api",
                "arguments": {
                    "environment": [
                        {"variables": {"DATABASE_SECRET_ARN": secret_reference}}
                    ]
                },
                "rationale": "Reads the managed secret by reference.",
            },
        ]
        return result

    gateway = SequenceGateway([invalid, repaired])
    result = NovaTerraformGenerator(
        gateway=gateway, max_output_tokens=800, timeout_seconds=30
    ).generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="combined-secret-resource-shape-feedback",
    )

    repair = gateway.calls[1][1]
    feedback = repair["validation_feedback"]
    issues = {item.get("issue") for item in feedback}
    assert "invalid_secret_reference_location" in issues
    assert any(
        item["code"] == "extra_forbidden" and item["field"] == "resources[*]"
        for item in feedback
    )
    assert _COMBINED_SECRET_RESOURCE_REPAIR_GUIDANCE in repair["task"]
    assert "private_wrapper_key" not in repr(repair)
    assert "must-not-escape" not in repr(repair)
    assert result.proposal.resources[1].arguments == {
        "environment": [{"variables": {"DATABASE_SECRET_ARN": secret_reference}}]
    }
    assert NOVA_TERRAFORM_PROMPT_VERSION == "terraform-nova2-contract-v114"


def test_nova_repairs_literal_credential_with_managed_database_secret_reference():
    secret_value = "never-print-this-test-value"

    def invalid(request, document):
        result = _valid_proposal(request, document)
        result["resources"] = [
            {
                "resource_id": "api",
                "resource_type": "aws_lambda_function",
                "name": "api",
                "arguments": {
                    "environment": [
                        {"variables": {"DATABASE_SECRET": secret_value}}
                    ]
                },
                "rationale": "The application connects to its database.",
            }
        ]
        return result

    def repaired(request, document):
        result = _valid_proposal(request, document)
        result["resources"] = [
            {
                "resource_id": "database",
                "resource_type": "aws_rds_cluster",
                "name": "database",
                "arguments": {"manage_master_user_password": True},
                "outputs": [
                    {
                        "name": "master_user_secret[0].secret_arn",
                        "value_type": "secret_reference",
                        "sensitive": True,
                    }
                ],
                "rationale": "Uses the AWS-managed database master secret.",
            },
            {
                "resource_id": "api",
                "resource_type": "aws_lambda_function",
                "name": "api",
                "arguments": {
                    "environment": [
                        {
                            "variables": {
                                "DATABASE_SECRET_ARN": {
                                    "kind": "resource_reference",
                                    "resource_id": "database",
                                    "output_name": "master_user_secret[0].secret_arn",
                                    "value_type": "secret_reference",
                                }
                            }
                        }
                    ]
                },
                "rationale": "Reads the managed database secret by reference.",
            },
        ]
        return result

    gateway = SequenceGateway([invalid, repaired])
    result = NovaTerraformGenerator(
        gateway=gateway, max_output_tokens=800, timeout_seconds=30
    ).generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="managed-secret-repair-1",
    )

    feedback = gateway.calls[1][1]["validation_feedback"]
    assert feedback[0]["issue"] == "credential_value"
    assert feedback[0]["credential_value_category"] == "secret_field"
    assert feedback[0]["credential_location_category"] == "lambda_environment_variable"
    location_guidance = feedback[0]["credential_location_guidance"]
    assert "Remove the literal" in location_guidance
    assert "keep the existing RDS output" in location_guidance
    assert "top-level `managed_rds_secret_consumers` binding" in location_guidance
    assert "do not author a typed reference there" in location_guidance
    assert "report the limitation" in location_guidance
    assert "managed_rds_secret_consumers" in feedback[0]["guidance"]
    assert "db_secret" not in str(feedback)
    assert secret_value not in str(gateway.calls[1][1])
    assert secret_value not in str(result.proposal)
    assert result.proposal.resources[1].arguments["environment"][0]["variables"][
        "DATABASE_SECRET_ARN"
    ]["value_type"] == "secret_reference"

    rejecting_gateway = SequenceGateway([invalid, invalid])
    with pytest.raises(NovaTerraformGenerationFailed) as failure:
        NovaTerraformGenerator(
            gateway=rejecting_gateway, max_output_tokens=800, timeout_seconds=30
        ).generate(
            approved_plan={"target": {"region": "us-east-1"}},
            tenant=scope(),
            source_revision="managed-secret-repair-2",
        )
    assert failure.value.failure_code == "proposal_invalid"
    assert failure.value.validation_feedback[0]["issue"] == "credential_value"
    assert failure.value.validation_feedback[0]["credential_value_category"] == "secret_field"
    assert (
        failure.value.validation_feedback[0]["credential_location_category"]
        == "lambda_environment_variable"
    )
    assert secret_value not in str(failure.value)


def test_unrecognized_proposal_validator_message_is_never_returned():
    private_cause = ValueError("untrusted secret-like value must-not-escape")

    assert _validation_issue("value_error", "proposal", private_cause) is None
    guidance = _validation_guidance("value_error", "proposal", private_cause)
    assert guidance == _RESOURCE_GRAPH_GUIDANCE
    assert "must-not-escape" not in guidance
    assert "untrusted secret-like value" not in guidance


@pytest.mark.parametrize(
    ("resource_update", "issue", "guidance"),
    [
        (
            {"arguments": {"provider": "aws"}},
            "forbidden_argument_key",
            (
                "Use only literal JSON values for AWS resource attributes. Remove provider, "
                "provisioner, connection, backend, required_providers, access_key, secret_key, "
                "session_token, private_key, password, and user_data fields."
            ),
        ),
        (
            {"arguments": {"bucket": "${var.bucket_name}"}},
            "terraform_expression",
            (
                "Use literal JSON values only; remove Terraform interpolation, directives, file reads, "
                "template functions, and other expressions. Use typed resource_reference objects for links."
            ),
        ),
        (
            {"arguments": {"db_secret": "private-value"}},
            "credential_value",
            _RESOURCE_CREDENTIAL_CATEGORY_GUIDANCE["secret_field"],
        ),
        (
            {"arguments": {"tags": {"DavDeployOwner": "model-value"}}},
            "reserved_ownership_tag",
            (
                "Remove every tag whose key starts with DavDeploy. Trusted execution code adds the "
                "required ownership tags."
            ),
        ),
        (
            {
                "outputs": [
                    {"name": "endpoint", "value_type": "url"},
                    {"name": "endpoint", "value_type": "url"},
                ]
            },
            "duplicate_output_name",
            _RESOURCE_OUTPUT_GUIDANCE,
        ),
        (
            {"outputs": [{"name": "secret", "value_type": "secret_reference"}]},
            "unsupported_secret_output",
            _RESOURCE_OUTPUT_GUIDANCE,
        ),
    ],
)
def test_resource_level_value_errors_receive_fixed_safe_guidance(resource_update, issue, guidance):
    resource = {
        "resource_id": "api",
        "resource_type": "aws_s3_bucket",
        "name": "files",
        "arguments": {},
        "rationale": "Synthetic test resource.",
    }
    resource.update(resource_update)
    invalid = {
        "contract_version": "1.1",
        "source_revision": "revision-123",
        "context_digest": "0" * 64,
        "resources": [resource],
        "requirements": {"region": "us-east-1"},
    }
    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(invalid)

    feedback = _sanitize_pydantic_feedback(error.value, invalid)
    if issue == "credential_value":
        assert feedback[0] == {
            "code": "value_error",
            "field": "resources[*].arguments",
            "issue": issue,
            "guidance": guidance,
            "observed_resource_type": "aws_s3_bucket",
            "credential_value_category": "secret_field",
            "credential_location_category": "resource_argument",
            "credential_location_guidance": _CREDENTIAL_LOCATION_GUIDANCE[
                "resource_argument"
            ],
        }
        assert "db_secret" not in str(feedback)
        assert "private-value" not in str(feedback)
    else:
        expected_feedback = {
            "code": "value_error",
            "field": "resources[*]",
            "issue": issue,
            "guidance": guidance,
        }
        if issue == "unsupported_secret_output":
            expected_feedback["secret_output_issue_categories"] = [
                "secret_output_managed_password_not_enabled",
                "secret_output_name_unsupported",
                "secret_output_resource_type_unsupported",
            ]
        assert feedback[0] == expected_feedback


@pytest.mark.parametrize(
    ("field_name", "category"),
    [
        ("db_password", "password_field"),
        ("db_secret", "secret_field"),
        ("api_token", "token_field"),
        ("db_credential", "credential_field"),
        ("authorization", "authorization_field"),
    ],
)
def test_credential_feedback_uses_fixed_category_and_redacts_field_and_value(field_name, category):
    raw_value = "private-synthetic-value"
    invalid = proposal(
        None,
        {
            "trusted_generation_context": {
                "context_digest": "a" * 64,
                "region": "us-east-1",
            }
        },
        arguments={field_name: raw_value},
    )
    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(invalid)

    feedback = _sanitize_pydantic_feedback(error.value, invalid)
    credential_feedback = next(item for item in feedback if item.get("issue") == "credential_value")
    assert credential_feedback == {
        "code": "value_error",
        "field": "resources[*].arguments",
        "issue": "credential_value",
        "guidance": _RESOURCE_CREDENTIAL_CATEGORY_GUIDANCE[category],
        "observed_resource_type": "aws_ecs_cluster",
        "credential_value_category": category,
        "credential_location_category": "resource_argument",
        "credential_location_guidance": _CREDENTIAL_LOCATION_GUIDANCE["resource_argument"],
    }
    assert f"'{field_name}':" not in repr(feedback)
    assert raw_value not in str(feedback)

    failure = NovaTerraformGenerationFailed(
        "safe failure",
        attempt_count=1,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=(credential_feedback,),
    )
    assert failure.validation_feedback == (credential_feedback,)
    hostile = NovaTerraformGenerationFailed(
        "safe failure",
        attempt_count=1,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=(
            {
                **credential_feedback,
                "credential_value_category": "untrusted-category",
                "credential_location_category": "private-field-name",
                "credential_location_guidance": "private generated field name leaked",
                "observed_resource_type": field_name,
                "field_name": field_name,
                "value": raw_value,
            },
        ),
    )
    assert hostile.validation_feedback == (
        {
            key: credential_feedback[key]
            for key in ("code", "field", "issue", "guidance")
        },
    )
    assert f"'{field_name}':" not in repr(hostile.validation_feedback)
    assert raw_value not in str(hostile.validation_feedback)
    assert "private generated field name leaked" not in str(hostile.validation_feedback)


def test_credential_location_feedback_uses_the_failing_resource_index():
    invalid = proposal(
        None,
        {
            "trusted_generation_context": {
                "context_digest": "a" * 64,
                "region": "us-east-1",
            }
        },
    )
    invalid["resources"] = [
        {
            "resource_id": "api-primary",
            "resource_type": "aws_lambda_function",
            "name": "api_primary",
            "arguments": {},
            "rationale": "Synthetic valid Lambda with no credentials.",
        },
        {
            "resource_id": "api-worker",
            "resource_type": "aws_lambda_function",
            "name": "api_worker",
            "arguments": {
                "environment": [
                    {"variables": {"PRIVATE_SECRET_FIELD": "private-value"}}
                ]
            },
            "rationale": "Synthetic Lambda with an invalid credential.",
        },
    ]

    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(invalid)

    feedback = _sanitize_pydantic_feedback(error.value, invalid)
    assert feedback[0]["observed_resource_type"] == "aws_lambda_function"
    assert feedback[0]["credential_location_category"] == "lambda_environment_variable"
    assert "PRIVATE_SECRET_FIELD" not in str(feedback)
    assert "private-value" not in str(feedback)


def test_api_gateway_integration_credential_feedback_guides_bounded_repair():
    private_key = "private_api_token_marker_xyz"
    private_value = "private-synthetic-token-value"

    def invalid_integration(request, document):
        result = _valid_proposal(request, document)
        result["resources"][0]["resource_type"] = "aws_apigatewayv2_integration"
        result["resources"][0]["arguments"] = {private_key: private_value}
        return result

    gateway = SequenceGateway([invalid_integration, _valid_proposal])
    NovaTerraformGenerator(
        gateway=gateway, max_output_tokens=800, timeout_seconds=30
    ).generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="api-integration-credential-repair",
    )

    repair = gateway.calls[1][1]
    feedback = repair["validation_feedback"]
    assert feedback[0]["issue"] == "credential_value"
    assert feedback[0]["credential_value_category"] == "token_field"
    assert feedback[0]["credential_location_category"] == "api_gateway_integration_argument"
    assert "authentication requirements" in feedback[0]["credential_location_guidance"]
    assert "aws_apigatewayv2_integration" == feedback[0]["observed_resource_type"]
    assert private_key not in str(repair)
    assert private_value not in str(repair)
    assert gateway.calls[0][0].prompt_version == "terraform-nova2-contract-v114"
    assert gateway.calls[1][0].prompt_version == "terraform-nova2-contract-v114"
    assert "api_gateway_integration_argument" in gateway.calls[1][1]["task"]


@pytest.mark.parametrize(
    ("code", "location", "guidance"),
    [
        ("missing", ("resources", 0), _RESOURCE_OBJECT_SHAPE_GUIDANCE["missing"]),
        (
            "extra_forbidden",
            ("resources", 0, "private_input_marker"),
            _RESOURCE_OBJECT_SHAPE_GUIDANCE["extra_forbidden"],
        ),
    ],
)
def test_root_resource_shape_feedback_is_fixed_and_redacts_untrusted_keys(
    code, location, guidance
):
    error = ValidationError.from_exception_data(
        "GeneratedDeploymentProposal",
        [
            {
                "type": code,
                "loc": location,
                "input": {"private_input_marker": "do-not-echo-this-value"},
            }
        ],
    )

    feedback = _sanitize_pydantic_feedback(error)

    assert feedback == [
        {"code": code, "field": "resources[*]", "guidance": guidance}
    ]
    assert "private_input_marker" not in repr(feedback)
    assert "do-not-echo-this-value" not in repr(feedback)


def test_missing_required_resource_fields_get_fixed_value_free_guidance():
    fields = ("resource_id", "resource_type", "name", "arguments", "rationale")
    error = ValidationError.from_exception_data(
        "GeneratedDeploymentProposal",
        [
            {
                "type": "missing",
                "loc": ("resources", 0, field),
                "input": {"private_model_value": "do-not-echo-this-value"},
            }
            for field in fields
        ],
    )

    feedback = _sanitize_pydantic_feedback(error)

    assert feedback == [
        {
            "code": "missing",
            "field": f"resources[*].{field}",
            "guidance": _RESOURCE_REQUIRED_FIELD_GUIDANCE[field],
        }
        for field in fields
    ]
    assert "private_model_value" not in repr(feedback)
    assert "do-not-echo-this-value" not in repr(feedback)


def test_resource_rationale_is_prominent_in_prompt_and_tool_schema():
    schema = _nova_terraform_tool_schema(
        {"region": "us-east-1", "source_revision": "trusted-revision"},
        "a" * 64,
    )
    resource_schema = schema["properties"]["proposal"]["properties"][
        "resources"
    ]["items"]

    assert NOVA_TERRAFORM_GENERATION_TASK.startswith(_TOP_LEVEL_PROPOSAL_WRAPPER_GUIDANCE)
    assert NOVA_TERRAFORM_GENERATION_TASK.index(_RESOURCE_RATIONALE_TASK_GUIDANCE) < (
        NOVA_TERRAFORM_GENERATION_TASK.index("The approved_plan.architecture.required_capabilities")
    )
    assert "required_capabilities" in _RESOURCE_RATIONALE_TASK_GUIDANCE
    assert "every resource" in _RESOURCE_REQUIRED_FIELD_GUIDANCE["rationale"]
    assert "rationale" in resource_schema["required"]
    assert resource_schema["required"][0] == "rationale"
    assert next(iter(resource_schema["properties"])) == "rationale"
    rationale_schema = resource_schema["properties"]["rationale"]
    assert "minLength" not in rationale_schema
    assert "maxLength" not in rationale_schema
    assert "first field" in rationale_schema["description"].lower()
    assert "required capability" in rationale_schema["description"].lower()


def test_extra_health_assertion_operation_gets_fixed_typed_field_guidance():
    private_marker = "private_operation_value_do_not_echo"
    error = ValidationError.from_exception_data(
        "GeneratedDeploymentProposal",
        [
            {
                "type": "extra_forbidden",
                "loc": ("health_assertions", index, "operation"),
                "input": private_marker,
            }
            for index in range(2)
        ],
    )

    feedback = _sanitize_pydantic_feedback(error)
    failure = NovaTerraformGenerationFailed(
        "safe generation failure",
        attempt_count=2,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=tuple(feedback),
    )

    assert len(feedback) == 2
    assert all(
        item == {
            "code": "extra_forbidden",
            "field": "health_assertions[*].operation",
            "guidance": _HEALTH_ASSERTION_OPERATION_GUIDANCE,
        }
        for item in feedback
    )
    assert failure.validation_feedback == tuple(feedback)
    assert "Only a `database_roundtrip`" in feedback[0]["guidance"]
    assert "write_read_delete" in feedback[0]["guidance"]
    assert private_marker not in repr(feedback)
    assert private_marker not in repr(failure.validation_feedback)


def test_repair_guidance_combines_proposal_wrapper_and_resource_shape_errors():
    private_marker = "private_nested_wrapper_marker"

    def wrapped_incomplete_proposal(request, document):
        typed = _valid_proposal(request, document)
        typed["resources"] = [{}, {}]
        return {"proposal": {**typed, "proposal": {private_marker: "private-value"}}}

    gateway = SequenceGateway([wrapped_incomplete_proposal, _valid_proposal])
    result = NovaTerraformGenerator(gateway=gateway).generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="trusted-combined-shape-repair",
    )

    assert result.proposal.source_revision == "trusted-combined-shape-repair"
    assert len(gateway.calls) == 2
    initial_context = gateway.calls[0][1]["trusted_generation_context"]
    repair_request, repair_document, _ = gateway.calls[1]
    assert repair_request.prompt_version == "terraform-nova2-contract-v114"
    assert repair_document["trusted_generation_context"] == initial_context
    feedback = repair_document["validation_feedback"]
    by_key = {(item["code"], item["field"]): item for item in feedback}
    assert by_key[("extra_forbidden", "proposal")]["guidance"] == (
        _PROPOSAL_EXTRA_CHILD_GUIDANCE
    )
    for field in ("resource_id", "resource_type", "name", "arguments", "rationale"):
        item_key = ("missing", f"resources[*].{field}")
        item = by_key[item_key]
        assert item["guidance"] == _RESOURCE_REQUIRED_FIELD_GUIDANCE[field]
        assert sum(
            1 for entry in feedback if (entry["code"], entry["field"]) == item_key
        ) == 2
    assert "complete object" in _TOP_LEVEL_PROPOSAL_WRAPPER_GUIDANCE
    assert private_marker not in repr(repair_document)
    assert "private-value" not in repr(repair_document)


def test_excessive_proposal_envelope_depth_gets_safe_repair_feedback():
    private_marker = "private_nested_wrapper_marker"

    def excessively_wrapped_proposal(request, document):
        nested = _valid_proposal(request, document)
        nested[private_marker] = "private-value"
        for _ in range(6):
            nested = {"proposal": nested}
        return nested

    gateway = SequenceGateway([excessively_wrapped_proposal, _valid_proposal])
    result = NovaTerraformGenerator(gateway=gateway).generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="trusted-wrapper-depth-repair",
    )

    assert result.proposal.source_revision == "trusted-wrapper-depth-repair"
    assert len(gateway.calls) == 2
    initial_context = gateway.calls[0][1]["trusted_generation_context"]
    repair_request, repair_document, _ = gateway.calls[1]
    assert repair_request.prompt_version == "terraform-nova2-contract-v114"
    assert repair_document["trusted_generation_context"] == initial_context
    assert repair_document["validation_feedback"] == [
        {
            "code": "extra_forbidden",
            "field": "proposal",
            "issue": "proposal_wrapper_depth_exceeded",
            "guidance": _TOP_LEVEL_PROPOSAL_WRAPPER_GUIDANCE,
        }
    ]
    assert private_marker not in repr(repair_document)
    assert "private-value" not in repr(repair_document)


def test_unrecognized_residual_proposal_wrapper_gets_safe_repair_feedback():
    private_marker = "private_nested_wrapper_marker"

    def excessively_wrapped_proposal(request, document):
        nested = _valid_proposal(request, document)
        nested[private_marker] = "private-value"
        for _ in range(7):
            nested = {"proposal": nested}
        return nested

    gateway = SequenceGateway([excessively_wrapped_proposal, _valid_proposal])
    result = NovaTerraformGenerator(gateway=gateway).generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="trusted-wrapper-inner-shape-repair",
    )

    assert result.proposal.source_revision == "trusted-wrapper-inner-shape-repair"
    assert len(gateway.calls) == 2
    initial_context = gateway.calls[0][1]["trusted_generation_context"]
    repair_request, repair_document, _ = gateway.calls[1]
    assert repair_request.prompt_version == "terraform-nova2-contract-v114"
    assert repair_document["trusted_generation_context"] == initial_context
    assert repair_document["validation_feedback"] == [
        {
            "code": "extra_forbidden",
            "field": "proposal",
            "issue": "proposal_wrapper_inner_shape_unrecognized",
            "guidance": _TOP_LEVEL_PROPOSAL_WRAPPER_GUIDANCE,
        }
    ]
    assert private_marker not in repr(repair_document)
    assert "private-value" not in repr(repair_document)


@pytest.mark.parametrize(
    "arguments",
    [
        {"password": "plaintext"},
        {"provisioner": {}},
        {"value": "file(secret)"},
        {"user_data": "unsafe"},
    ],
)
def test_nova_generation_rejects_unsafe_contract_content(arguments):
    def invalid(request, document):
        return proposal(request, document, arguments=arguments)

    with pytest.raises(ModelGatewayUnavailable, match="bounded 2-attempt"):
        generator(invalid).generate(
            approved_plan={"target": {"region": "us-east-1"}}, tenant=scope()
        )


def test_nova_generation_rejects_untrusted_revision_or_region():
    def invalid_revision(request, document):
        return proposal(request, document, source_revision="different-revision")

    with pytest.raises(ModelGatewayUnavailable, match="bounded 2-attempt"):
        generator(invalid_revision).generate(
            approved_plan={"target": {"region": "us-east-1"}},
            tenant=scope(),
            source_revision="trusted-revision",
        )

    with pytest.raises(ModelGatewayUnavailable, match="trusted AWS region"):
        generator(proposal).generate(approved_plan={}, tenant=scope())


class SequenceGateway(RecordingGateway):
    def __init__(self, outputs, usage=None):
        self.outputs = list(outputs)
        self.calls = []
        self.usages = list(usage or [])

    def generate_structured(self, request, document, output_schema=None):
        self.calls.append((request, document, output_schema))
        output = self.outputs.pop(0)
        if callable(output):
            output = output(request, document)
        usage = self.usages.pop(0) if self.usages else ModelUsage(
            input_tokens=100, output_tokens=60, latency_ms=10
        )
        return ModelResponse(
            request=request,
            output=output,
            usage=usage,
            evidence=(
                EvidenceRef(
                    tenant=request.tenant,
                    kind=EvidenceKind.MODEL_INFERENCE,
                    source=f"fixture-call-{len(self.calls)}",
                    content_digest=f"{len(self.calls):064x}",
                ),
            ),
        )


def _valid_proposal(request, document):
    trusted = document["trusted_generation_context"]
    return proposal(
        request,
        document,
        source_revision=trusted["source_revision"],
    )


def test_generation_normalizes_safe_local_name_before_strict_contract_validation():
    def hyphenated_name(request, document):
        output = _valid_proposal(request, document)
        output["resources"][0]["name"] = "Application-API"
        return output

    instance = generator(hyphenated_name)
    result = instance.generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="safe-resource-name-normalization-1",
    )

    assert result.proposal.resources[0].name == "application_api"
    assert result.proposal.resources[0].resource_id == "application"
    assert result.proposal.resources[0].arguments["name"] == "customer-application"
    assert instance.gateway.calls[0][0].prompt_version == "terraform-nova2-contract-v114"


def _invalid_with_untrusted_extra(request, document):
    result = _valid_proposal(request, document)
    result["private_api_key_leak_me"] = "do-not-echo-this-value"
    return result


def _invalid_with_resource_wrapper(request, document):
    result = _valid_proposal(request, document)
    result["resources"][0]["private_resource_wrapper"] = {
        "value": "do-not-echo-resource-wrapper"
    }
    return result


def _typed_reference_proposal(request, document, value_type):
    result = _valid_proposal(request, document)
    result["resources"] = [
        {
            "resource_id": "jobs-queue",
            "resource_type": "aws_sqs_queue",
            "name": "jobs_queue",
            "arguments": {},
            "outputs": [{"name": "queue_url", "value_type": "aws_queue_url", "sensitive": False}],
            "rationale": "Provides asynchronous work.",
        },
        {
            "resource_id": "jobs-worker",
            "resource_type": "aws_lambda_function",
            "name": "jobs_worker",
            "arguments": {
                "environment": [
                    {
                        "variables": {
                            "QUEUE_URL": {
                                "kind": "resource_reference",
                                "resource_id": "jobs-queue",
                                "output_name": "queue_url",
                                "value_type": value_type,
                            }
                        }
                    }
                ]
            },
            "rationale": "Processes queued work.",
        },
    ]
    return result


def _api_gateway_reference_proposal(request, document, *, repair):
    result = _valid_proposal(request, document)
    target_id = "private_api_target_xyz"
    output_name = "id" if repair else "private_api_output_xyz"
    output_type = "resource_name" if repair else "aws_arn"
    outputs = [
        {"name": "execution_arn", "value_type": "aws_arn", "sensitive": False},
        {"name": "api_endpoint", "value_type": "https_url", "sensitive": False},
    ]
    if repair:
        outputs.insert(0, {"name": "id", "value_type": "resource_name", "sensitive": False})
    result["resources"] = [
        {
            "resource_id": target_id,
            "resource_type": "aws_apigatewayv2_api",
            "name": "customer_api",
            "arguments": {"name": "customer-api", "protocol_type": "HTTP"},
            "outputs": outputs,
            "rationale": "Provides the required HTTP API.",
        },
        {
            "resource_id": "private_api_consumer_xyz",
            "resource_type": "aws_apigatewayv2_integration",
            "name": "api_integration",
            "arguments": {
                "api_id": {
                    "kind": "resource_reference",
                    "resource_id": target_id,
                    "output_name": output_name,
                    "value_type": output_type,
                }
            },
            "rationale": "Connects the selected API graph.",
        },
    ]
    return result


def _lambda_apigatewayv2_reference_proposal(
    request, document, *, repair, consumer_field="integration_uri"
):
    result = _valid_proposal(request, document)
    target_id = "lambda-target-xyz"
    output_name = "invoke_arn" if repair else "private_lambda_invoke_arn_xyz"
    outputs = (
        [{"name": "invoke_arn", "value_type": "aws_arn", "sensitive": False}]
        if repair
        else []
    )
    result["resources"] = [
        {
            "resource_id": target_id,
            "resource_type": "aws_lambda_function",
            "name": "customer_function",
            "arguments": {},
            "outputs": outputs,
            "rationale": "Runs the required application behavior.",
        },
        {
            "resource_id": "api-integration-xyz",
            "resource_type": "aws_apigatewayv2_integration",
            "name": "api_integration",
            "arguments": {
                consumer_field: {
                    "kind": "resource_reference",
                    "resource_id": target_id,
                    "output_name": output_name,
                    "value_type": "aws_arn",
                }
            },
            "rationale": "Connects the API to its existing Lambda target.",
        },
    ]
    return result


def _iam_role_lambda_reference_proposal(request, document, *, repair, value_type="aws_arn"):
    result = _valid_proposal(request, document)
    role_id = "execution-role"
    role_outputs = (
        [{"name": "arn", "value_type": "aws_arn", "sensitive": False}] if repair else []
    )
    result["resources"] = [
        {
            "resource_id": role_id,
            "resource_type": "aws_iam_role",
            "name": "execution_role",
            "arguments": {"name": "application-execution"},
            "outputs": role_outputs,
            "rationale": "Grants the application its scoped execution identity.",
        },
        {
            "resource_id": "application-function",
            "resource_type": "aws_lambda_function",
            "name": "application_function",
            "arguments": {
                "function_name": "application-function",
                "role": {
                    "kind": "resource_reference",
                    "resource_id": role_id,
                    "output_name": "arn" if repair else "private_role_arn_output",
                    "value_type": value_type,
                },
            },
            "rationale": "Runs the required application code.",
        },
    ]
    return result


def test_reference_type_mismatch_stays_strict_and_gets_actionable_bounded_repair():
    def invalid(request, document):
        output = _typed_reference_proposal(request, document, "resource_name")
        output["resources"][0]["outputs"][0]["name"] = "private_customer_output_xyz"
        output["resources"][1]["arguments"]["environment"][0]["variables"]["QUEUE_URL"][
            "output_name"
        ] = "private_customer_output_xyz"
        output["resources"][1]["arguments"]["environment"][0]["variables"][
            "private_customer_env_xyz"
        ] = output["resources"][1]["arguments"]["environment"][0]["variables"].pop(
            "QUEUE_URL"
        )
        return output

    repaired = lambda request, document: _typed_reference_proposal(
        request, document, "aws_queue_url"
    )
    gateway = SequenceGateway([invalid, repaired])

    result = NovaTerraformGenerator(
        gateway=gateway,
        max_output_tokens=800,
        timeout_seconds=30,
        total_timeout_seconds=60,
    ).generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="trusted-reference-type-1",
    )

    assert result.proposal.resources[1].arguments["environment"][0]["variables"]["QUEUE_URL"][
        "value_type"
    ] == "aws_queue_url"
    repair_document = gateway.calls[1][1]
    feedback = repair_document["validation_feedback"]
    assert feedback == [
        {
            "code": "value_error",
            "field": "proposal",
            "issue": "reference_type_mismatch",
            "guidance": _GRAPH_VALIDATION_FEEDBACK[
                "reference must match a declared output type"
            ][1],
            "target_resource_category": "queue",
            "consumer_resource_category": "function",
            "output_value_type_category": "aws_queue_url",
            "reference_value_type_category": "resource_name",
        }
    ]
    assert "jobs-queue" not in str(feedback)
    assert "private_customer_output_xyz" not in str(feedback)
    assert "private_customer_env_xyz" not in str(feedback)
    task = repair_document["task"]
    assert "value_type must exactly equal that output's value_type" in task
    assert "SQS output queue_url/aws_queue_url" in task
    assert "Lambda output arn/aws_arn" in task
    assert NOVA_TERRAFORM_PROMPT_VERSION == "terraform-nova2-contract-v114"

    rejecting_gateway = SequenceGateway([invalid, invalid])
    with pytest.raises(NovaTerraformGenerationFailed) as failure:
        NovaTerraformGenerator(
            gateway=rejecting_gateway, max_output_tokens=800, timeout_seconds=30
        ).generate(
            approved_plan={"target": {"region": "us-east-1"}},
            tenant=scope(),
            source_revision="mismatched-reference-2",
        )
    assert failure.value.failure_code == "proposal_invalid"
    assert failure.value.validation_feedback[0]["issue"] == "reference_type_mismatch"


def test_reference_type_feedback_maps_unrecognized_types_to_other_without_echoing_values():
    def unknown_type(request, document):
        output = _typed_reference_proposal(request, document, "private_customer_type_xyz")
        output["resources"][0]["outputs"][0]["value_type"] = "private_output_type_xyz"
        output["resources"][0]["outputs"][0]["name"] = "sensitive_output_xyz"
        output["resources"][1]["arguments"]["environment"][0]["variables"]["QUEUE_URL"][
            "output_name"
        ] = "sensitive_output_xyz"
        output["resources"][1]["arguments"]["environment"][0]["variables"][
            "private_customer_env_xyz"
        ] = output["resources"][1]["arguments"]["environment"][0]["variables"].pop(
            "QUEUE_URL"
        )
        return output

    gateway = SequenceGateway([unknown_type, unknown_type])
    with pytest.raises(NovaTerraformGenerationFailed) as failure:
        NovaTerraformGenerator(
            gateway=gateway, max_output_tokens=800, timeout_seconds=30
        ).generate(
            approved_plan={"target": {"region": "us-east-1"}},
            tenant=scope(),
            source_revision="unknown-reference-type-1",
        )

    feedback = failure.value.validation_feedback
    assert failure.value.failure_code == "proposal_invalid"
    assert feedback[0]["output_value_type_category"] == "other"
    assert feedback[0]["reference_value_type_category"] == "other"
    assert "private_customer_type_xyz" not in str(feedback)
    assert "private_output_type_xyz" not in str(feedback)
    assert "sensitive_output_xyz" not in str(feedback)


def test_unknown_reference_output_gets_specific_safe_feedback_and_stays_fail_closed():
    def unknown_output(request, document):
        result = _typed_reference_proposal(request, document, "aws_queue_url")
        target = result["resources"][0]
        target["resource_id"] = "private_target_id_xyz"
        reference = result["resources"][1]["arguments"]["environment"][0]["variables"].pop(
            "QUEUE_URL"
        )
        reference["resource_id"] = "private_target_id_xyz"
        reference["output_name"] = "private_output_name_xyz"
        result["resources"][1]["arguments"]["environment"][0]["variables"][
            "private_consumer_field_xyz"
        ] = reference
        return result

    gateway = SequenceGateway([unknown_output, unknown_output])
    with pytest.raises(NovaTerraformGenerationFailed) as failure:
        NovaTerraformGenerator(
            gateway=gateway, max_output_tokens=800, timeout_seconds=30
        ).generate(
            approved_plan={"target": {"region": "us-east-1"}},
            tenant=scope(),
            source_revision="unknown-output-reference-1",
        )

    feedback = failure.value.validation_feedback
    assert failure.value.failure_code == "proposal_invalid"
    assert feedback[0]["issue"] == "unknown_reference_output"
    assert feedback[0]["target_resource_category"] == "queue"
    assert feedback[0]["consumer_resource_category"] == "function"
    assert feedback[0]["reference_value_type_category"] == "aws_queue_url"
    assert feedback[0]["declared_output_type_categories"] == "aws_queue_url"
    assert "target does not declare" in feedback[0]["guidance"]
    assert "private_target_id_xyz" not in str(feedback)
    assert "private_output_name_xyz" not in str(feedback)
    assert "private_consumer_field_xyz" not in str(feedback)
    assert "jobs-queue" not in str(feedback)
    assert "private_target_id_xyz" not in str(gateway.calls[1][1])
    assert "private_output_name_xyz" not in str(gateway.calls[1][1])
    assert "private_consumer_field_xyz" not in str(gateway.calls[1][1])


def test_unknown_reference_output_with_omitted_outputs_gets_safe_categories_and_guidance():
    def unknown_output(request, document):
        result = _typed_reference_proposal(request, document, "aws_queue_url")
        target = result["resources"][0]
        target["resource_id"] = "private_target_id_xyz"
        target.pop("outputs")
        reference = result["resources"][1]["arguments"]["environment"][0]["variables"].pop(
            "QUEUE_URL"
        )
        reference["resource_id"] = "private_target_id_xyz"
        reference["output_name"] = "private_missing_output_xyz"
        result["resources"][1]["arguments"]["environment"][0]["variables"][
            "private_consumer_field_xyz"
        ] = reference
        return result

    gateway = SequenceGateway([unknown_output, unknown_output])
    with pytest.raises(NovaTerraformGenerationFailed) as failure:
        NovaTerraformGenerator(
            gateway=gateway, max_output_tokens=800, timeout_seconds=30
        ).generate(
            approved_plan={"target": {"region": "us-east-1"}},
            tenant=scope(),
            source_revision="unknown-output-omitted-outputs-1",
        )

    feedback = failure.value.validation_feedback
    assert feedback[0]["issue"] == "unknown_reference_output"
    assert feedback[0]["target_resource_category"] == "queue"
    assert feedback[0]["consumer_resource_category"] == "function"
    assert feedback[0]["reference_value_type_category"] == "aws_queue_url"
    assert "declared_output_type_categories" not in feedback[0]
    assert "target declares no outputs" in feedback[0]["guidance"]
    assert "provider schema" in feedback[0]["guidance"]
    for private_marker in (
        "private_target_id_xyz",
        "private_missing_output_xyz",
        "private_consumer_field_xyz",
    ):
        assert private_marker not in str(feedback)
        assert private_marker not in str(gateway.calls[1][1])


def test_iam_role_arn_output_is_normalized_before_retry():
    gateway = SequenceGateway(
        [
            lambda request, document: _iam_role_lambda_reference_proposal(
                request, document, repair=False
            ),
        ]
    )
    result = NovaTerraformGenerator(
        gateway=gateway, max_output_tokens=800, timeout_seconds=30
    ).generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="iam-role-lambda-arn-output-repair-1",
    )

    assert len(gateway.calls) == 1
    assert result.proposal.resources[0].outputs[0].name == "arn"
    assert result.proposal.resources[0].outputs[0].value_type == "aws_arn"
    reference = result.proposal.resources[1].arguments["role"]
    assert reference["resource_id"] == "execution-role"
    assert reference["output_name"] == "arn"
    assert reference["value_type"] == "aws_arn"
    assert NOVA_TERRAFORM_PROMPT_VERSION == "terraform-nova2-contract-v114"


@pytest.mark.parametrize(
    ("target_type", "reference_type", "field"),
    [
        ("aws_sqs_queue", "aws_arn", "lambda_execution_role"),
        ("aws_iam_role", "resource_name", "lambda_execution_role"),
    ],
)
def test_iam_role_arn_guidance_does_not_apply_to_other_pairs_or_types(
    target_type, reference_type, field
):
    def invalid(request, document):
        output = _iam_role_lambda_reference_proposal(
            request, document, repair=False, value_type=reference_type
        )
        output["resources"][0]["resource_type"] = target_type
        return output

    gateway = SequenceGateway([invalid, invalid])
    with pytest.raises(NovaTerraformGenerationFailed) as failure:
        NovaTerraformGenerator(
            gateway=gateway, max_output_tokens=800, timeout_seconds=30
        ).generate(
            approved_plan={"target": {"region": "us-east-1"}},
            tenant=scope(),
            source_revision="iam-role-lambda-arn-output-not-exact",
        )

    feedback = failure.value.validation_feedback[0]
    assert feedback["issue"] == "unknown_reference_output"
    assert feedback["reference_field_category"] == field
    assert feedback["guidance"] == _UNKNOWN_REFERENCE_OUTPUT_NO_DECLARATIONS_GUIDANCE
    assert feedback["guidance"] != _IAM_ROLE_LAMBDA_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE


def _security_group_rds_reference_proposal(request, document, *, repair, field="vpc_security_group_ids"):
    result = _valid_proposal(request, document)
    target_id = "db-security-group-603"
    reference = {
        "kind": "resource_reference",
        "resource_id": target_id,
        "output_name": "id" if repair else "private_missing_output_xyz",
        "value_type": "resource_name",
    }
    result["resources"] = [
        {
            "resource_id": target_id,
            "resource_type": "aws_security_group",
            "name": "database_security_group",
            "arguments": {"name": "database-security-group", "vpc_id": "vpc-12345678"},
            "outputs": (
                [{"name": "id", "value_type": "resource_name", "sensitive": False}]
                if repair
                else []
            ),
            "rationale": "Restricts access to the relational database.",
        },
        {
            "resource_id": "primary-database",
            "resource_type": "aws_rds_cluster",
            "name": "primary_database",
            "arguments": {field: [reference]},
            "rationale": "Stores required application records privately.",
        },
    ]
    return result


def test_security_group_to_rds_unknown_output_gets_exact_safe_guidance_and_repairs():
    gateway = SequenceGateway(
        [
            lambda request, document: _security_group_rds_reference_proposal(
                request, document, repair=False
            ),
            lambda request, document: _security_group_rds_reference_proposal(
                request, document, repair=True
            ),
        ]
    )
    instance = NovaTerraformGenerator(gateway=gateway, max_output_tokens=800, timeout_seconds=30)
    result = instance.generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="rds-security-group-reference-1",
    )

    feedback = gateway.calls[1][1]["validation_feedback"][0]
    assert feedback["issue"] == "unknown_reference_output"
    assert feedback["target_resource_type"] == "aws_security_group"
    assert feedback["consumer_resource_type"] == "aws_rds_cluster"
    assert feedback["reference_field_category"] == "rds_vpc_security_group_ids"
    assert feedback["guidance"] == _SECURITY_GROUP_RDS_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE
    assert "db-security-group-603" not in str(feedback)
    assert "private_missing_output_xyz" not in str(feedback)
    assert "db-security-group-603" not in str(gateway.calls[1][1])

    database = result.proposal.resources[1]
    assert database.arguments["vpc_security_group_ids"][0] == {
        "kind": "resource_reference",
        "resource_id": "db-security-group-603",
        "output_name": "id",
        "value_type": "resource_name",
    }
    assert result.proposal.resources[0].outputs[0].name == "id"
    rendered = instance.terraform_json(result.proposal)
    assert rendered["resource"]["aws_rds_cluster"]["primary_database"][
        "vpc_security_group_ids"
    ] == ["${aws_security_group.database_security_group.id}"]


def test_security_group_rds_guidance_does_not_apply_to_other_consumer_fields():
    def wrong_field(request, document):
        return _security_group_rds_reference_proposal(
            request, document, repair=False, field="kms_key_id"
        )

    gateway = SequenceGateway([wrong_field, wrong_field])
    with pytest.raises(NovaTerraformGenerationFailed) as failure:
        NovaTerraformGenerator(
            gateway=gateway, max_output_tokens=800, timeout_seconds=30
        ).generate(
            approved_plan={"target": {"region": "us-east-1"}},
            tenant=scope(),
            source_revision="rds-security-group-reference-wrong-field",
        )

    feedback = failure.value.validation_feedback[0]
    assert feedback["issue"] == "unknown_reference_output"
    assert feedback["reference_field_category"] == "other"
    assert feedback["guidance"] != _SECURITY_GROUP_RDS_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE
    assert "db-security-group-603" not in str(feedback)


def test_unknown_reference_output_categories_map_unrecognized_types_to_other():
    def unknown_output(request, document):
        result = _typed_reference_proposal(request, document, "private_reference_type_xyz")
        target = result["resources"][0]
        target["resource_id"] = "private_target_id_xyz"
        target["outputs"][0]["value_type"] = "private_output_type_xyz"
        reference = result["resources"][1]["arguments"]["environment"][0]["variables"].pop(
            "QUEUE_URL"
        )
        reference["resource_id"] = "private_target_id_xyz"
        reference["output_name"] = "private_missing_output_xyz"
        result["resources"][1]["arguments"]["environment"][0]["variables"][
            "private_consumer_field_xyz"
        ] = reference
        return result

    gateway = SequenceGateway([unknown_output, unknown_output])
    with pytest.raises(NovaTerraformGenerationFailed) as failure:
        NovaTerraformGenerator(
            gateway=gateway, max_output_tokens=800, timeout_seconds=30
        ).generate(
            approved_plan={"target": {"region": "us-east-1"}},
            tenant=scope(),
            source_revision="unknown-output-category-1",
        )

    feedback = failure.value.validation_feedback
    assert feedback[0]["issue"] == "unknown_reference_output"
    assert feedback[0]["reference_value_type_category"] == "other"
    assert feedback[0]["declared_output_type_categories"] == "other"
    for private_marker in (
        "private_reference_type_xyz",
        "private_output_type_xyz",
        "private_target_id_xyz",
        "private_missing_output_xyz",
        "private_consumer_field_xyz",
    ):
        assert private_marker not in str(feedback)
        assert private_marker not in str(gateway.calls[1][1])


def test_api_gateway_unknown_output_feedback_repairs_only_schema_bound_pairs():
    gateway = SequenceGateway(
        [
            lambda request, document: _api_gateway_reference_proposal(
                request, document, repair=False
            ),
            lambda request, document: _api_gateway_reference_proposal(
                request, document, repair=True
            ),
        ]
    )
    result = NovaTerraformGenerator(
        gateway=gateway, max_output_tokens=800, timeout_seconds=30
    ).generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="api-gateway-reference-repair-1",
    )

    reference = result.proposal.resources[1].arguments["api_id"]
    assert reference["output_name"] == "id"
    assert reference["value_type"] == "resource_name"
    feedback = gateway.calls[1][1]["validation_feedback"]
    assert feedback == [
        {
            "code": "value_error",
            "field": "proposal",
            "issue": "unknown_reference_output",
            "guidance": _API_GATEWAY_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE,
            "target_resource_category": "api",
            "consumer_resource_category": "api",
            "target_resource_type": "aws_apigatewayv2_api",
            "consumer_resource_type": "aws_apigatewayv2_integration",
            "reference_field_category": "api_id",
            "reference_value_type_category": "aws_arn",
            "declared_output_type_categories": "aws_arn,https_url",
        }
    ]
    guidance = feedback[0]["guidance"]
    assert "name: id" in guidance
    assert "value_type: resource_name" in guidance
    assert "{'name':'id','value_type':'resource_name'}" in guidance
    assert "'<existing API resource_id>'" in guidance
    assert "never the placeholder itself" in guidance
    assert "Keep `api_endpoint` as a separate URL output" in guidance
    assert "`execution_arn` and `arn` are `aws_arn`" in guidance
    task = gateway.calls[1][1]["task"]
    assert _API_GATEWAY_UNKNOWN_REFERENCE_OUTPUT_PRIORITY in task
    assert task.index(_API_GATEWAY_UNKNOWN_REFERENCE_OUTPUT_PRIORITY) < task.index(
        "Generate the smallest complete typed deployment proposal"
    )
    assert "keep the exact existing target `resource_id`" in task
    for private_marker in (
        "private_api_target_xyz",
        "private_api_consumer_xyz",
        "private_api_output_xyz",
    ):
        assert private_marker not in str(feedback)
        assert private_marker not in str(gateway.calls[1][1])
    assert NOVA_TERRAFORM_PROMPT_VERSION == "terraform-nova2-contract-v114"

    rejecting_gateway = SequenceGateway(
        [
            lambda request, document: _api_gateway_reference_proposal(
                request, document, repair=False
            ),
            lambda request, document: _api_gateway_reference_proposal(
                request, document, repair=False
            ),
        ]
    )
    with pytest.raises(NovaTerraformGenerationFailed) as failure:
        NovaTerraformGenerator(
            gateway=rejecting_gateway, max_output_tokens=800, timeout_seconds=30
        ).generate(
            approved_plan={"target": {"region": "us-east-1"}},
            tenant=scope(),
            source_revision="api-gateway-reference-repair-fail-closed",
        )
    assert failure.value.failure_code == "proposal_invalid"
    assert failure.value.validation_feedback[0]["issue"] == "unknown_reference_output"
    assert failure.value.validation_feedback[0]["guidance"] == (
        _API_GATEWAY_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE
    )


def test_lambda_invoke_arn_reference_is_repaired_before_model_retry():
    gateway = SequenceGateway(
        [
            lambda request, document: _lambda_apigatewayv2_reference_proposal(
                request, document, repair=False
            ),
        ]
    )
    result = NovaTerraformGenerator(
        gateway=gateway, max_output_tokens=800, timeout_seconds=30
    ).generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="lambda-invoke-arn-apigateway-v2-repair-1",
    )

    target, integration = result.proposal.resources
    assert target.outputs[0].name == "invoke_arn"
    assert target.outputs[0].value_type == "aws_arn"
    reference = integration.arguments["integration_uri"]
    assert reference["resource_id"] == "lambda-target-xyz"
    assert reference["output_name"] == "invoke_arn"
    assert reference["value_type"] == "aws_arn"
    assert len(gateway.calls) == 1
    task = gateway.calls[0][1]["task"]
    assert _LAMBDA_API_GATEWAY_V2_UNKNOWN_REFERENCE_OUTPUT_PRIORITY in task
    assert task.index(_LAMBDA_API_GATEWAY_V2_UNKNOWN_REFERENCE_OUTPUT_PRIORITY) < task.index(
        "Generate the smallest complete typed deployment proposal"
    )
    assert "`invoke_arn`" in task
    assert "ordinary `arn`" in task
    assert "private_lambda_invoke_arn_xyz" not in result.proposal.model_dump_json()
    assert NOVA_TERRAFORM_PROMPT_VERSION == "terraform-nova2-contract-v114"


def test_lambda_invoke_arn_guidance_does_not_apply_to_other_integration_fields():
    def wrong_field(request, document):
        return _lambda_apigatewayv2_reference_proposal(
            request, document, repair=False, consumer_field="connection_id"
        )

    gateway = SequenceGateway([wrong_field, wrong_field])
    with pytest.raises(NovaTerraformGenerationFailed) as failure:
        NovaTerraformGenerator(
            gateway=gateway, max_output_tokens=800, timeout_seconds=30
        ).generate(
            approved_plan={"target": {"region": "us-east-1"}},
            tenant=scope(),
            source_revision="lambda-invoke-arn-apigateway-wrong-field-1",
        )

    feedback = failure.value.validation_feedback[0]
    assert feedback["issue"] == "unknown_reference_output"
    assert feedback["target_resource_type"] == "aws_lambda_function"
    assert feedback["consumer_resource_type"] == "aws_apigatewayv2_integration"
    assert feedback["reference_field_category"] == "other"
    assert feedback["guidance"] != _LAMBDA_API_GATEWAY_V2_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE
    assert "private_lambda_invoke_arn_xyz" not in str(feedback)


def test_lambda_invoke_arn_normalizer_leaves_wrong_reference_value_type_unchanged():
    proposal = {
        "resources": [
            {
                "resource_id": "lambda-target",
                "resource_type": "aws_lambda_function",
                "outputs": [],
            },
            {
                "resource_id": "api-integration",
                "resource_type": "aws_apigatewayv2_integration",
                "arguments": {
                    "integration_uri": {
                        "kind": "resource_reference",
                        "resource_id": "lambda-target",
                        "output_name": "invoke_arn",
                        "value_type": "resource_name",
                    }
                },
            },
        ]
    }

    assert normalize_lambda_apigatewayv2_invoke_arn_reference(proposal) == proposal


def test_lambda_role_arn_reference_is_repaired_without_mutating_source():
    proposal = {
        "resources": [
            {"resource_id": "execution-role", "resource_type": "aws_iam_role", "outputs": []},
            {
                "resource_id": "worker-function",
                "resource_type": "aws_lambda_function",
                "arguments": {
                    "role": {
                        "kind": "resource_reference",
                        "resource_id": "execution-role",
                        "output_name": "unknown_role_output",
                        "value_type": "aws_arn",
                    }
                },
            },
        ]
    }
    original = deepcopy(proposal)

    normalized = normalize_iam_role_lambda_arn_reference(proposal)

    assert proposal == original
    assert normalized is not proposal
    role, function = normalized["resources"]
    assert role["outputs"] == [{"name": "arn", "value_type": "aws_arn"}]
    assert function["arguments"]["role"]["output_name"] == "arn"


@pytest.mark.parametrize(
    "target_type, field, value_type, duplicate_id, outputs",
    [
        ("aws_iam_policy", "role", "aws_arn", False, []),
        ("aws_iam_role", "policy_arn", "aws_arn", False, []),
        ("aws_iam_role", "role", "resource_name", False, []),
        ("aws_iam_role", "role", "aws_arn", True, []),
        ("aws_iam_role", "role", "aws_arn", False, [{"name": "arn", "value_type": "string"}]),
        (
            "aws_iam_role",
            "role",
            "aws_arn",
            False,
            [{"name": "arn", "value_type": "aws_arn", "sensitive": True}],
        ),
        (
            "aws_iam_role",
            "role",
            "aws_arn",
            False,
            [
                {"name": "arn", "value_type": "aws_arn"},
                {"name": "arn", "value_type": "aws_arn"},
            ],
        ),
    ],
)
def test_lambda_role_arn_normalizer_leaves_unsafe_graphs_unchanged(
    target_type, field, value_type, duplicate_id, outputs
):
    proposal = {
        "resources": [
            {
                "resource_id": "execution-role",
                "resource_type": target_type,
                "outputs": deepcopy(outputs),
            },
            {
                "resource_id": "worker-function",
                "resource_type": "aws_lambda_function",
                "arguments": {
                    field: {
                        "kind": "resource_reference",
                        "resource_id": "execution-role",
                        "output_name": "unknown_role_output",
                        "value_type": value_type,
                    }
                },
            },
        ]
    }
    if duplicate_id:
        proposal["resources"].append(
            {"resource_id": "execution-role", "resource_type": "aws_iam_role", "outputs": []}
        )
    original = deepcopy(proposal)

    assert normalize_iam_role_lambda_arn_reference(proposal) is proposal
    assert proposal == original


def test_iam_role_policy_name_reference_is_repaired_without_mutating_source():
    proposal = {
        "resources": [
            {
                "resource_id": "execution-role",
                "resource_type": "aws_iam_role",
                "arguments": {"name": "application-execution"},
                "outputs": [{"name": "arn", "value_type": "aws_arn"}],
            },
            {
                "resource_id": "execution-policy",
                "resource_type": "aws_iam_role_policy",
                "arguments": {
                    "role": {
                        "kind": "resource_reference",
                        "resource_id": "execution-role",
                        "output_name": "unknown_role_output",
                        "value_type": "resource_name",
                    }
                },
            },
        ]
    }
    original = deepcopy(proposal)

    normalized = normalize_iam_role_policy_name_reference(proposal)

    assert proposal == original
    assert normalized is not proposal
    role, policy = normalized["resources"]
    assert role["outputs"] == [
        {"name": "arn", "value_type": "aws_arn"},
        {"name": "name", "value_type": "resource_name"},
    ]
    assert policy["arguments"]["role"] == {
        "kind": "resource_reference",
        "resource_id": "execution-role",
        "output_name": "name",
        "value_type": "resource_name",
    }


def test_iam_role_policy_reference_is_normalized_before_strict_generation_validation():
    def role_policy_proposal(request, document):
        result = proposal(
            request,
            document,
            source_revision="iam-role-policy-name-reference-1",
        )
        result["resources"] = [
            {
                "resource_id": "execution-role",
                "resource_type": "aws_iam_role",
                "name": "execution_role",
                "arguments": {"name": "application-execution"},
                "outputs": [],
                "rationale": "Provides the application's execution identity.",
            },
            {
                "resource_id": "execution-policy",
                "resource_type": "aws_iam_role_policy",
                "name": "execution_policy",
                "arguments": {
                    "role": {
                        "kind": "resource_reference",
                        "resource_id": "execution-role",
                        "output_name": "unknown_role_output",
                        "value_type": "resource_name",
                    }
                },
                "rationale": "Grants the role its required application access.",
            },
        ]
        return result

    result = NovaTerraformGenerator(
        gateway=SequenceGateway([role_policy_proposal]),
        max_output_tokens=800,
        timeout_seconds=30,
    ).generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="iam-role-policy-name-reference-1",
    )

    role, policy = result.proposal.resources
    assert {item.name: item.value_type for item in role.outputs} == {
        "name": "resource_name",
    }
    assert policy.arguments["role"] == {
        "kind": "resource_reference",
        "resource_id": "execution-role",
        "output_name": "name",
        "value_type": "resource_name",
    }


def test_iam_role_policy_normalizer_reuses_existing_valid_name_output():
    proposal = {
        "resources": [
            {
                "resource_id": "execution-role",
                "resource_type": "aws_iam_role",
                "arguments": {"name": "application-execution"},
                "outputs": [
                    {"name": "name", "value_type": "resource_name"},
                ],
            },
            {
                "resource_id": "execution-policy",
                "resource_type": "aws_iam_role_policy",
                "arguments": {
                    "role": {
                        "kind": "resource_reference",
                        "resource_id": "execution-role",
                        "output_name": "unknown_role_output",
                        "value_type": "resource_name",
                    }
                },
            },
        ]
    }

    normalized = normalize_iam_role_policy_name_reference(proposal)

    assert normalized["resources"][0]["outputs"] == proposal["resources"][0]["outputs"]
    assert normalized["resources"][1]["arguments"]["role"]["output_name"] == "name"


@pytest.mark.parametrize(
    "target_type,consumer_type,field,value_type,duplicate_id,role_name,outputs",
    [
        (
            "aws_iam_policy",
            "aws_iam_role_policy",
            "role",
            "resource_name",
            False,
            "role",
            [{"name": "arn", "value_type": "aws_arn"}],
        ),
        (
            "aws_iam_role",
            "aws_iam_role_policy_attachment",
            "role",
            "resource_name",
            False,
            "role",
            [{"name": "arn", "value_type": "aws_arn"}],
        ),
        (
            "aws_iam_role",
            "aws_iam_role_policy",
            "policy",
            "resource_name",
            False,
            "role",
            [{"name": "arn", "value_type": "aws_arn"}],
        ),
        (
            "aws_iam_role",
            "aws_iam_role_policy",
            "role",
            "aws_arn",
            False,
            "role",
            [{"name": "arn", "value_type": "aws_arn"}],
        ),
        (
            "aws_iam_role",
            "aws_iam_role_policy",
            "role",
            "resource_name",
            True,
            "role",
            [{"name": "arn", "value_type": "aws_arn"}],
        ),
        (
            "aws_iam_role",
            "aws_iam_role_policy",
            "role",
            "resource_name",
            False,
            None,
            [{"name": "arn", "value_type": "aws_arn"}],
        ),
        (
            "aws_iam_role",
            "aws_iam_role_policy",
            "role",
            "resource_name",
            False,
            "role",
            None,
        ),
        (
            "aws_iam_role",
            "aws_iam_role_policy",
            "role",
            "resource_name",
            False,
            "role",
            [
                {"name": "arn", "value_type": "aws_arn"},
                {"name": "name", "value_type": "aws_arn"},
            ],
        ),
    ],
)
def test_iam_role_policy_normalizer_leaves_unrelated_or_ambiguous_graphs_unchanged(
    target_type, consumer_type, field, value_type, duplicate_id, role_name, outputs
):
    proposal = {
        "resources": [
            {
                "resource_id": "execution-role",
                "resource_type": target_type,
                "arguments": {"name": role_name} if role_name is not None else {},
                "outputs": deepcopy(outputs),
            },
            {
                "resource_id": "execution-policy",
                "resource_type": consumer_type,
                "arguments": {
                    field: {
                        "kind": "resource_reference",
                        "resource_id": "execution-role",
                        "output_name": "unknown_role_output",
                        "value_type": value_type,
                    }
                },
            },
        ]
    }
    if duplicate_id:
        proposal["resources"].append(
            {"resource_id": "execution-role", "resource_type": "aws_iam_role"}
        )
    original = deepcopy(proposal)

    assert normalize_iam_role_policy_name_reference(proposal) is proposal
    assert proposal == original


def test_iam_role_policy_normalizer_adds_provider_confirmed_name_without_arn_output():
    proposal = {
        "resources": [
            {
                "resource_id": "execution-role",
                "resource_type": "aws_iam_role",
                "arguments": {"name": "application-execution"},
                "outputs": [],
            },
            {
                "resource_id": "execution-policy",
                "resource_type": "aws_iam_role_policy",
                "arguments": {
                    "role": {
                        "kind": "resource_reference",
                        "resource_id": "execution-role",
                        "output_name": "unknown_role_output",
                        "value_type": "resource_name",
                    }
                },
            },
        ]
    }

    normalized = normalize_iam_role_policy_name_reference(proposal)

    role, policy = normalized["resources"]
    assert role["outputs"] == [{"name": "name", "value_type": "resource_name"}]
    assert policy["arguments"]["role"]["output_name"] == "name"


def test_unknown_iam_role_policy_output_feedback_uses_exact_safe_field_category():
    proposal = {
        "resources": [
            {
                "resource_id": "execution-role",
                "resource_type": "aws_iam_role",
                "arguments": {"name": "application-execution"},
                "outputs": [{"name": "arn", "value_type": "aws_arn"}],
            },
            {
                "resource_id": "execution-policy",
                "resource_type": "aws_iam_role_policy",
                "arguments": {
                    "role": {
                        "kind": "resource_reference",
                        "resource_id": "execution-role",
                        "output_name": "private_output_marker",
                        "value_type": "resource_name",
                    }
                },
            },
        ]
    }

    categories = _unknown_reference_output_categories(proposal)

    assert categories == {
        "target_resource_category": "identity",
        "consumer_resource_category": "identity",
        "reference_value_type_category": "resource_name",
        "target_resource_type": "aws_iam_role",
        "consumer_resource_type": "aws_iam_role_policy",
        "reference_field_category": "iam_role_policy_role",
        "declared_output_type_categories": "aws_arn",
        "iam_role_name_argument_category": "nonempty_string",
        "iam_role_name_output_category": "absent",
    }
    assert "private_output_marker" not in repr(categories)


def test_unknown_iam_role_policy_output_feedback_gets_exact_name_guidance():
    document = {
        "trusted_generation_context": {
            "context_digest": "a" * 64,
            "region": "us-east-1",
        }
    }
    output = proposal(None, document)
    output["resources"] = [
        {
            "resource_id": "execution-role",
            "resource_type": "aws_iam_role",
            "name": "execution_role",
            "arguments": {"name": "application-execution"},
            "outputs": [{"name": "arn", "value_type": "aws_arn"}],
            "rationale": "Provides the application's execution identity.",
        },
        {
            "resource_id": "execution-policy",
            "resource_type": "aws_iam_role_policy",
            "name": "execution_policy",
            "arguments": {
                "role": {
                    "kind": "resource_reference",
                    "resource_id": "execution-role",
                    "output_name": "private_output_marker",
                    "value_type": "resource_name",
                }
            },
            "rationale": "Grants the role its required application access.",
        },
    ]

    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(output)

    feedback = _sanitize_pydantic_feedback(error.value, output)

    assert feedback[0]["issue"] == "unknown_reference_output"
    assert feedback[0]["target_resource_type"] == "aws_iam_role"
    assert feedback[0]["consumer_resource_type"] == "aws_iam_role_policy"
    assert feedback[0]["reference_field_category"] == "iam_role_policy_role"
    assert feedback[0]["guidance"] == _IAM_ROLE_POLICY_NAME_REFERENCE_PRIORITY
    assert feedback[0]["iam_role_name_argument_category"] == "nonempty_string"
    assert feedback[0]["iam_role_name_output_category"] == "absent"
    assert "private_output_marker" not in repr(feedback)


def test_unknown_iam_role_policy_name_categories_survive_generation_failure_sanitizer():
    def invalid_role_name_output(request, document):
        output = proposal(request, document)
        output["resources"] = [
            {
                "resource_id": "private_execution_role_id",
                "resource_type": "aws_iam_role",
                "name": "execution_role",
                "arguments": {"name": "private_literal_role_name"},
                "outputs": [{"name": "name", "value_type": "aws_arn"}],
                "rationale": "Provides the application's execution identity.",
            },
            {
                "resource_id": "private_execution_policy_id",
                "resource_type": "aws_iam_role_policy",
                "name": "execution_policy",
                "arguments": {
                    "role": {
                        "kind": "resource_reference",
                        "resource_id": "private_execution_role_id",
                        "output_name": "private_role_output_name",
                        "value_type": "resource_name",
                    }
                },
                "rationale": "Grants the role its required application access.",
            },
        ]
        return output

    gateway = SequenceGateway([invalid_role_name_output, invalid_role_name_output])
    with pytest.raises(NovaTerraformGenerationFailed) as failure:
        NovaTerraformGenerator(
            gateway=gateway,
            max_output_tokens=800,
            timeout_seconds=30,
        ).generate(
            approved_plan={"target": {"region": "us-east-1"}},
            tenant=scope(),
            source_revision="iam-role-policy-invalid-name-output-1",
        )

    feedback = failure.value.validation_feedback[0]
    assert feedback["issue"] == "unknown_reference_output"
    assert feedback["reference_field_category"] == "iam_role_policy_role"
    assert feedback["iam_role_name_argument_category"] == "nonempty_string"
    assert feedback["iam_role_name_output_category"] == "invalid_or_ambiguous"
    assert gateway.calls[1][1]["validation_feedback"][0][
        "iam_role_name_output_category"
    ] == "invalid_or_ambiguous"
    for private_value in (
        "private_execution_role_id",
        "private_execution_policy_id",
        "private_literal_role_name",
        "private_role_output_name",
    ):
        assert private_value not in str(feedback)
        assert private_value not in str(gateway.calls[1][1]["validation_feedback"])


def test_api_to_api_unknown_output_feedback_does_not_guess_from_coarse_category():
    def unknown_stage_output(request, document):
        result = _api_gateway_reference_proposal(request, document, repair=False)
        result["resources"][0]["resource_type"] = "aws_apigatewayv2_stage"
        return result

    gateway = SequenceGateway([unknown_stage_output, unknown_stage_output])
    with pytest.raises(NovaTerraformGenerationFailed) as failure:
        NovaTerraformGenerator(
            gateway=gateway, max_output_tokens=800, timeout_seconds=30
        ).generate(
            approved_plan={"target": {"region": "us-east-1"}},
            tenant=scope(),
            source_revision="api-gateway-stage-unknown-output-1",
        )

    feedback = failure.value.validation_feedback[0]
    assert feedback["issue"] == "unknown_reference_output"
    assert feedback["target_resource_category"] == "api"
    assert feedback["consumer_resource_category"] == "api"
    assert feedback["target_resource_type"] == "aws_apigatewayv2_stage"
    assert feedback["consumer_resource_type"] == "aws_apigatewayv2_integration"
    assert feedback["reference_field_category"] == "api_id"
    assert feedback["guidance"] != _API_GATEWAY_UNKNOWN_REFERENCE_OUTPUT_GUIDANCE
    for private_marker in (
        "private_api_target_xyz",
        "private_api_consumer_xyz",
        "private_api_output_xyz",
    ):
        assert private_marker not in str(failure.value.validation_feedback)
        assert private_marker not in str(gateway.calls[1][1])


def test_api_gateway_id_output_is_bound_deterministically_before_contract_validation():
    def missing_id_output(request, document):
        result = _api_gateway_reference_proposal(request, document, repair=True)
        result["resources"][0]["outputs"] = [
            output
            for output in result["resources"][0]["outputs"]
            if output["name"] != "id"
        ]
        return result

    gateway = SequenceGateway([missing_id_output])
    result = NovaTerraformGenerator(
        gateway=gateway, max_output_tokens=800, timeout_seconds=30
    ).generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="api-gateway-id-output-normalization",
    )

    api = result.proposal.resources[0]
    integration = result.proposal.resources[1]
    assert {output.name: output.value_type for output in api.outputs}["id"] == "resource_name"
    assert integration.arguments["api_id"] == {
        "kind": "resource_reference",
        "resource_id": "private-api-target-xyz",
        "output_name": "id",
        "value_type": "resource_name",
    }
    assert len(gateway.calls) == 1


def test_semantic_repair_uses_only_sanitized_feedback_and_preserves_trusted_inputs():
    gateway = SequenceGateway(
        [_invalid_with_untrusted_extra, _valid_proposal],
        usage=[
            ModelUsage(
                input_tokens=11,
                output_tokens=4,
                estimated_cost_usd=0.001,
                latency_ms=7,
                retry_count=2,
            ),
            ModelUsage(
                input_tokens=13,
                output_tokens=5,
                estimated_cost_usd=0.002,
                latency_ms=9,
                retry_count=1,
            ),
        ],
    )
    approved_plan = {"target": {"region": "eu-west-1"}, "note": "synthetic fixture"}
    result = NovaTerraformGenerator(
        gateway=gateway,
        max_output_tokens=800,
        timeout_seconds=30,
        total_timeout_seconds=60,
    ).generate(
        approved_plan=approved_plan,
        tenant=scope(),
        source_revision="trusted-revision-44",
    )

    first_request, first_document, _ = gateway.calls[0]
    second_request, second_document, _ = gateway.calls[1]
    assert first_request.input_digest == model_input_digest(first_document)
    assert second_request.input_digest == model_input_digest(second_document)
    assert first_document["approved_plan"] == second_document["approved_plan"] == approved_plan
    assert (
        first_document["trusted_generation_context"]
        == second_document["trusted_generation_context"]
    )
    assert result.proposal.source_revision == "trusted-revision-44"
    assert result.proposal.context_digest == generation_context_digest(
        approved_plan, "trusted-revision-44"
    )
    feedback = second_document["validation_feedback"]
    assert feedback == [
        {
            "code": "extra_forbidden",
            "field": "proposal",
            "issue": "proposal_field_extra_unclassified",
            "guidance": _UNCLASSIFIED_PROPOSAL_FIELD_GUIDANCE,
        }
    ]
    assert "do-not-echo-this-value" not in repr(second_document)
    assert "private_api_key_leak_me" not in repr(second_document)
    assert set(feedback[0]) == {"code", "field", "issue", "guidance"}
    assert result.response.usage.input_tokens == 24
    assert result.response.usage.output_tokens == 9
    assert result.response.usage.estimated_cost_usd == 0.003
    assert result.response.usage.latency_ms == 16
    # One semantic correction plus both calls' provider-level JSON repairs.
    assert result.response.usage.retry_count == 4
    assert first_request.request_id != second_request.request_id
    assert [item.source for item in result.response.evidence] == [
        "fixture-call-1",
        "fixture-call-2",
    ]


def test_fixed_plan_access_profile_feedback_repairs_without_changing_trusted_inputs():
    gateway = SequenceGateway([_valid_proposal, _valid_proposal])
    approved_plan = {
        "target": {"account_id": "123456789012", "region": "us-east-1"},
        "required_behavior": "write records and process queued work",
    }
    validations = iter(
        [
            ProposalValidationFeedback(
                "unsafe_resource_scope",
                plan_access_resource_type="aws_s3_bucket",
                plan_access_argument_field="bucket",
            ),
            None,
        ]
    )

    result = NovaTerraformGenerator(
        gateway=gateway,
        max_output_tokens=800,
        timeout_seconds=30,
        total_timeout_seconds=60,
    ).generate(
        approved_plan=approved_plan,
        tenant=scope(),
        source_revision="trusted-access-profile-revision",
        proposal_validator=lambda _proposal: next(validations),
    )

    first_request, first_document, _ = gateway.calls[0]
    second_request, second_document, _ = gateway.calls[1]
    assert first_request.input_digest == model_input_digest(first_document)
    assert second_request.input_digest == model_input_digest(second_document)
    assert first_document["approved_plan"] == second_document["approved_plan"] == approved_plan
    assert (
        first_document["trusted_generation_context"]
        == second_document["trusted_generation_context"]
    )
    assert second_document["validation_feedback"] == [
        {
            "code": "invalid",
            "field": "resources",
            "issue": "plan_access_profile_mismatch",
            "plan_access_failure_category": "unsafe_resource_scope",
            "plan_access_resource_type": "aws_s3_bucket",
            "plan_access_argument_field": "bucket",
            "guidance": _PLAN_ACCESS_GUIDANCE["unsafe_resource_scope"],
        }
    ]
    assert "Runs the proposed application workload" not in str(second_document["validation_feedback"])
    assert result.proposal.source_revision == "trusted-access-profile-revision"


def test_multiple_plan_access_findings_are_sent_together_with_safe_labels():
    gateway = SequenceGateway([_valid_proposal, _valid_proposal])
    validations = iter(
        [
            (
                ProposalValidationFeedback(
                    "unsafe_resource_scope",
                    plan_access_resource_type="aws_s3_bucket",
                    plan_access_argument_field="bucket",
                ),
                ProposalValidationFeedback(
                    "unsafe_resource_reference",
                    plan_access_resource_type="aws_lambda_function",
                    plan_access_argument_field="function_name",
                ),
            ),
            None,
        ]
    )

    result = NovaTerraformGenerator(gateway=gateway).generate(
        approved_plan={"target": {"account_id": "123456789012", "region": "us-east-1"}},
        tenant=scope(),
        source_revision="trusted-batched-access-findings",
        proposal_validator=lambda _proposal: next(validations),
    )

    feedback = gateway.calls[1][1]["validation_feedback"]
    assert len(feedback) == 2
    assert [item["plan_access_resource_type"] for item in feedback] == [
        "aws_s3_bucket",
        "aws_lambda_function",
    ]
    assert [item["plan_access_argument_field"] for item in feedback] == [
        "bucket",
        "function_name",
    ]
    assert "trusted-batched-access-findings" not in str(feedback)
    assert result.proposal.source_revision == "trusted-batched-access-findings"


def test_iam_role_name_feedback_uses_exact_literal_guidance():
    gateway = SequenceGateway([_valid_proposal, _valid_proposal])
    validations = iter(
        [
            ProposalValidationFeedback(
                "unsafe_resource_scope",
                plan_access_resource_type="aws_iam_role",
                plan_access_argument_field="name",
            ),
            None,
        ]
    )

    result = NovaTerraformGenerator(gateway=gateway).generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="trusted-iam-name-feedback",
        proposal_validator=lambda _proposal: next(validations),
    )

    request, document, _ = gateway.calls[1]
    feedback = document["validation_feedback"][0]
    assert request.prompt_version == "terraform-nova2-contract-v114"
    assert feedback["plan_access_resource_type"] == "aws_iam_role"
    assert feedback["plan_access_argument_field"] == "name"
    assert "arguments.name" in feedback["guidance"]
    assert "application-execution" in feedback["guidance"]
    assert "never put a reference in the role's own name" in feedback["guidance"]
    assert "typed reference only in a dependent" in feedback["guidance"]
    assert "{'name':'name','value_type':'resource_name'}" in feedback["guidance"]
    assert "name_prefix" in feedback["guidance"]
    assert "wildcard" in feedback["guidance"]
    assert result.proposal.source_revision == "trusted-iam-name-feedback"


def test_lambda_function_name_feedback_uses_exact_literal_guidance():
    gateway = SequenceGateway([_valid_proposal, _valid_proposal])
    validations = iter(
        [
            ProposalValidationFeedback(
                "unsafe_resource_scope",
                plan_access_resource_type="aws_lambda_function",
                plan_access_argument_field="function_name",
            ),
            None,
        ]
    )

    result = NovaTerraformGenerator(gateway=gateway).generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="trusted-lambda-name-feedback",
        proposal_validator=lambda _proposal: next(validations),
    )

    request, document, _ = gateway.calls[1]
    feedback = document["validation_feedback"][0]
    assert request.prompt_version == "terraform-nova2-contract-v114"
    assert feedback["plan_access_resource_type"] == "aws_lambda_function"
    assert feedback["plan_access_argument_field"] == "function_name"
    assert "arguments.function_name" in feedback["guidance"]
    assert "application-handler" in feedback["guidance"]
    assert "must not be a resource_reference" in feedback["guidance"]
    assert "provider-supported computed Lambda output such as arn or invoke_arn" in feedback["guidance"]
    assert "never put a reference in the function's own name" in feedback["guidance"]
    assert result.proposal.source_revision == "trusted-lambda-name-feedback"


def test_iam_role_name_guidance_is_not_used_for_another_field():
    gateway = SequenceGateway([_valid_proposal, _valid_proposal])
    validations = iter(
        [
            ProposalValidationFeedback(
                "unsafe_resource_scope",
                plan_access_resource_type="aws_iam_role",
                plan_access_argument_field="path",
            ),
            None,
        ]
    )

    NovaTerraformGenerator(gateway=gateway).generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="trusted-iam-path-feedback",
        proposal_validator=lambda _proposal: next(validations),
    )

    feedback = gateway.calls[1][1]["validation_feedback"][0]
    assert feedback["plan_access_resource_type"] == "aws_iam_role"
    assert feedback["plan_access_argument_field"] == "path"
    assert feedback["guidance"] == _PLAN_ACCESS_GUIDANCE["unsafe_resource_scope"]
    assert "app-worker" not in feedback["guidance"]


def test_plan_access_feedback_drops_untrusted_resource_and_field_labels():
    gateway = SequenceGateway([_valid_proposal, _valid_proposal])
    validations = iter(
        [
            ProposalValidationFeedback(
                "unsafe_resource_scope",
                plan_access_resource_type="aws_untrusted_generated_type",
                plan_access_argument_field="private_generated_argument",
            ),
            None,
        ]
    )

    NovaTerraformGenerator(gateway=gateway).generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="trusted-access-feedback-allowlist",
        proposal_validator=lambda _proposal: next(validations),
    )

    feedback = gateway.calls[1][1]["validation_feedback"][0]
    assert feedback["plan_access_failure_category"] == "unsafe_resource_scope"
    assert "plan_access_resource_type" not in feedback
    assert "plan_access_argument_field" not in feedback
    assert "private_generated_argument" not in str(gateway.calls[1][1])


def test_unsupported_resource_type_feedback_identifies_only_bounded_type_labels():
    gateway = SequenceGateway([_valid_proposal, _valid_proposal])
    validations = iter(
        [
            ProposalValidationFeedback(
                "unsupported_resource_type",
                ("aws_sns_topic", "aws_cloudwatch_log_group", "aws_sns_topic"),
            ),
            None,
        ]
    )

    result = NovaTerraformGenerator(
        gateway=gateway,
        max_output_tokens=800,
        timeout_seconds=30,
        total_timeout_seconds=60,
    ).generate(
        approved_plan={"target": {"region": "us-east-1"}, "note": "synthetic"},
        tenant=scope(),
        source_revision="trusted-unsupported-types",
        proposal_validator=lambda _proposal: next(validations),
    )

    feedback = gateway.calls[1][1]["validation_feedback"][0]
    assert feedback["plan_access_failure_category"] == "unsupported_resource_type"
    assert feedback["unsupported_resource_types"] == [
        "aws_cloudwatch_log_group",
        "aws_sns_topic",
    ]
    assert "unsupported_resource_types" in gateway.calls[1][1]["task"]
    assert "private-generated-resource-id" not in str(gateway.calls[1][1])
    assert result.proposal.source_revision == "trusted-unsupported-types"


def test_plan_access_profile_repair_exhaustion_returns_only_fixed_feedback():
    gateway = SequenceGateway([_valid_proposal, _valid_proposal])

    with pytest.raises(NovaTerraformGenerationFailed) as failure:
        NovaTerraformGenerator(
            gateway=gateway,
            max_output_tokens=800,
            timeout_seconds=30,
            max_semantic_attempts=2,
            total_timeout_seconds=60,
        ).generate(
            approved_plan={"target": {"account_id": "123456789012", "region": "us-east-1"}},
            tenant=scope(),
            source_revision="trusted-access-profile-exhausted",
            proposal_validator=lambda _proposal: ProposalValidationFeedback(
                "unsupported_resource_type", ("aws_sns_topic",)
            ),
        )

    assert failure.value.failure_code == "plan_access_profile_mismatch"
    assert failure.value.attempt_count == 2
    assert len(gateway.calls) == 2
    assert failure.value.validation_feedback == (
        {
            "code": "invalid",
            "field": "resources",
            "issue": "plan_access_profile_mismatch",
            "plan_access_failure_category": "unsupported_resource_type",
            "unsupported_resource_types": ["aws_sns_topic"],
            "guidance": _PLAN_ACCESS_GUIDANCE["unsupported_resource_type"],
        },
    )
    assert "customer-application" not in str(failure.value.validation_feedback)
    assert "trusted-access-profile-exhausted" not in str(failure.value.validation_feedback)
    assert all(
        resource_type in _PLAN_ACCESS_GUIDANCE["unsupported_resource_type"]
        for resource_type in SUPPORTED_PLAN_RESOURCE_TYPES
    )


def test_terminal_plan_access_feedback_preserves_field_specific_static_guidance():
    gateway = SequenceGateway([_valid_proposal, _valid_proposal])
    private_marker = "private-generated-role-name-xyz"

    with pytest.raises(NovaTerraformGenerationFailed) as failure:
        NovaTerraformGenerator(
            gateway=gateway,
            max_output_tokens=800,
            timeout_seconds=30,
            max_semantic_attempts=2,
            total_timeout_seconds=60,
        ).generate(
            approved_plan={"target": {"region": "us-east-1"}},
            tenant=scope(),
            source_revision=private_marker,
            proposal_validator=lambda _proposal: ProposalValidationFeedback(
                "unsafe_resource_scope",
                plan_access_resource_type="aws_iam_role",
                plan_access_argument_field="name",
            ),
        )

    guidance = _PLAN_ACCESS_FIELD_GUIDANCE[("aws_iam_role", "name")]
    assert failure.value.failure_code == "plan_access_profile_mismatch"
    assert failure.value.attempt_count == 2
    assert failure.value.validation_feedback == (
        {
            "code": "invalid",
            "field": "resources",
            "issue": "plan_access_profile_mismatch",
            "plan_access_failure_category": "unsafe_resource_scope",
            "plan_access_resource_type": "aws_iam_role",
            "plan_access_argument_field": "name",
            "guidance": guidance,
        },
    )
    assert private_marker not in str(failure.value.validation_feedback)
    assert private_marker not in str(gateway.calls[1][1]["validation_feedback"])
    assert NOVA_TERRAFORM_PROMPT_VERSION == "terraform-nova2-contract-v114"


def test_optional_monitoring_repair_preserves_all_required_application_behaviors():
    approved_plan = {
        "application_analysis": {
            "request": (
                "Build the smallest reliable API with private file upload/download, relational "
                "write/read, asynchronous job completion, and deterministic health checks. "
                "Avoid unnecessary services."
            ),
            "workload_spec": {
                "capability_requirements": [
                    "API request and response",
                    "private file upload/download",
                    "relational database write/read",
                    "asynchronous job completion",
                ]
            },
        },
        "architecture": {
            "components": [
                {"service": "Amazon Managed Service for Prometheus"},
                {"service": "Amazon Managed Grafana"},
            ],
            "modules": [{"identifier": "aws-observability"}],
            "observability": {"dashboard": "baseline health and capacity"},
        },
        "cost_estimate": {"monthly_low": 50, "monthly_high": 170},
        "target": {"account_id": "123456789012", "region": "us-east-1"},
    }

    def minimum_application(request, document):
        output = _valid_proposal(request, document)
        output["resources"] = [
            {
                "resource_id": "api",
                "resource_type": "aws_apigatewayv2_stage",
                "name": "public_api",
                "arguments": {"name": "prod", "auto_deploy": True},
                "rationale": "Serves the required API request and response behavior.",
            },
            {
                "resource_id": "files",
                "resource_type": "aws_s3_bucket",
                "name": "private_files",
                "arguments": {"bucket": "nova-customer-private-files"},
                "rationale": "Stores required private uploads.",
            },
            {
                "resource_id": "database",
                "resource_type": "aws_rds_cluster",
                "name": "application_database",
                "arguments": {"cluster_identifier": "nova-customer-database"},
                "rationale": "Stores the required relational records.",
            },
            {
                "resource_id": "queue",
                "resource_type": "aws_sqs_queue",
                "name": "background_jobs",
                "arguments": {"name": "nova-customer-jobs"},
                "outputs": [{"name": "arn", "value_type": "aws_arn"}],
                "rationale": "Accepts required asynchronous jobs.",
            },
            {
                "resource_id": "worker",
                "resource_type": "aws_lambda_function",
                "name": "job_processor",
                "arguments": {"function_name": "nova-customer-worker"},
                "outputs": [{"name": "arn", "value_type": "aws_arn"}],
                "rationale": "Processes queued jobs.",
            },
            {
                "resource_id": "job_binding",
                "resource_type": "aws_lambda_event_source_mapping",
                "name": "job_queue_binding",
                "arguments": {
                    "event_source_arn": {
                        "kind": "resource_reference",
                        "resource_id": "queue",
                        "output_name": "arn",
                        "value_type": "aws_arn",
                    },
                    "function_name": {
                        "kind": "resource_reference",
                        "resource_id": "worker",
                        "output_name": "arn",
                        "value_type": "aws_arn",
                    },
                },
                "rationale": "Connects queued jobs to the worker.",
            },
        ]
        output["health_assertions"] = [
            {
                "kind": "http_response",
                "target_resource_id": "api",
                "description": "The API returns a successful application response.",
            },
            {
                "kind": "storage_roundtrip",
                "target_resource_id": "files",
                "description": "A private file can be uploaded and read back.",
            },
            {
                "kind": "database_roundtrip",
                "target_resource_id": "database",
                "description": "A relational record can be written, read, and deleted.",
            },
            {
                "kind": "event_processing",
                "target_resource_id": "worker",
                "source_resource_id": "queue",
                "description": "A queued job is processed by the worker.",
            },
        ]
        return output

    def with_optional_monitoring(request, document):
        output = minimum_application(request, document)
        output["resources"].extend(
            [
                {
                    "resource_id": "metrics",
                    "resource_type": "aws_aps_workspace",
                    "name": "metrics_workspace",
                    "arguments": {},
                    "rationale": "Adds planner-recommended metrics.",
                },
                {
                    "resource_id": "dashboard",
                    "resource_type": "aws_grafana_workspace",
                    "name": "operations_dashboard",
                    "arguments": {},
                    "rationale": "Adds planner-recommended dashboard.",
                },
                {
                    "resource_id": "database-secret",
                    "resource_type": "aws_secretsmanager_secret",
                    "name": "database_secret",
                    "arguments": {"name": "nova-recommended-database-secret"},
                    "rationale": "Adds a planner-recommended standalone secret.",
                },
            ]
        )
        return output

    gateway = SequenceGateway([with_optional_monitoring, minimum_application])
    validations = iter(
        [
            ProposalValidationFeedback(
                "unsupported_resource_type",
                (
                    "aws_aps_workspace",
                    "aws_grafana_workspace",
                    "aws_secretsmanager_secret",
                ),
            ),
            None,
        ]
    )
    result = NovaTerraformGenerator(
        gateway=gateway, max_output_tokens=1200, timeout_seconds=30
    ).generate(
        approved_plan=approved_plan,
        tenant=scope(),
        source_revision="trusted-minimum-application",
        proposal_validator=lambda _proposal: next(validations),
    )

    feedback = gateway.calls[1][1]["validation_feedback"][0]
    final_types = {item.resource_type for item in result.proposal.resources}
    assert final_types == {
        "aws_apigatewayv2_stage",
        "aws_s3_bucket",
        "aws_rds_cluster",
        "aws_sqs_queue",
        "aws_lambda_function",
        "aws_lambda_event_source_mapping",
    }
    assert [item.kind for item in result.proposal.health_assertions] == [
        "http_response",
        "storage_roundtrip",
        "database_roundtrip",
        "event_processing",
    ]
    assert gateway.calls[0][1]["approved_plan"] == gateway.calls[1][1]["approved_plan"] == approved_plan
    assert "recommendations, not additional customer requirements" in gateway.calls[0][1]["task"]
    assert "Do not provision a managed metrics backend or dashboard solely" in gateway.calls[0][1]["task"]
    assert "do not declare standalone secret resources or literal secret values" in gateway.calls[0][1]["task"]
    assert "If another explicit secret requirement has no trusted supported `secret_reference`" in feedback["guidance"]
    assert "optional unsupported monitoring resources" in feedback["guidance"]
    assert "If the customer explicitly requires the unsupported service" in feedback["guidance"]
    assert feedback["unsupported_resource_types"] == [
        "aws_aps_workspace",
        "aws_grafana_workspace",
        "aws_secretsmanager_secret",
    ]
    assert "nova-customer-private-files" not in str(feedback)
    assert result.proposal.source_revision == "trusted-minimum-application"


@pytest.mark.parametrize(
    "rejected_types",
    [
        ["aws_sns_topic"],
        ["aws_sns_topic", "aws_cloudwatch_log_group"],
        ["aws_sns_topic", "bad-value"],
        ["aws_sns_topic"] * 9,
        "aws_sns_topic",
    ],
)
def test_persisted_unsupported_types_are_strictly_bounded_and_sanitized(rejected_types):
    feedback = {
        "code": "invalid",
        "field": "resources",
        "issue": "plan_access_profile_mismatch",
        "guidance": _PLAN_ACCESS_GUIDANCE["unsupported_resource_type"],
        "plan_access_failure_category": "unsupported_resource_type",
        "unsupported_resource_types": rejected_types,
    }
    failure = NovaTerraformGenerationFailed(
        "safe failure",
        attempt_count=1,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=(feedback,),
    )
    if isinstance(rejected_types, list) and 1 <= len(rejected_types) <= 8 and all(
        isinstance(value, str) and re.fullmatch(r"aws_[a-z0-9_]{2,62}", value)
        for value in rejected_types
    ):
        assert failure.validation_feedback[0]["unsupported_resource_types"] == sorted(
            set(rejected_types)
        )
    else:
        assert "unsupported_resource_types" not in failure.validation_feedback[0]
    assert "bad-value" not in str(failure.validation_feedback)


def test_plan_access_failure_category_is_allowlisted_before_persistence():
    feedback = {
        "code": "invalid",
        "field": "resources",
        "issue": "plan_access_profile_mismatch",
        "guidance": _PLAN_ACCESS_GUIDANCE["unsafe_resource_scope"],
        "plan_access_failure_category": "unsafe_resource_scope",
        "plan_access_resource_type": "aws_s3_bucket",
        "plan_access_argument_field": "bucket",
    }
    failure = NovaTerraformGenerationFailed(
        "safe failure",
        attempt_count=1,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=(feedback,),
    )
    assert failure.validation_feedback == (feedback,)
    hostile = NovaTerraformGenerationFailed(
        "safe failure",
        attempt_count=1,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=(
            {
                **feedback,
                "plan_access_failure_category": "private-resource-name",
                "plan_access_resource_type": "aws_private_generated_type",
                "plan_access_argument_field": "private_generated_argument",
            },
        ),
    )
    assert hostile.validation_feedback == (
        {key: feedback[key] for key in ("code", "field", "issue", "guidance")},
    )
    assert "private-resource-name" not in str(hostile.validation_feedback)
    assert "aws_private_generated_type" not in str(hostile.validation_feedback)
    assert "private_generated_argument" not in str(hostile.validation_feedback)


def test_semantic_repair_gets_fixed_guidance_for_root_resource_wrapper():
    gateway = SequenceGateway([_invalid_with_resource_wrapper, _valid_proposal])
    approved_plan = {"target": {"region": "us-east-1"}, "note": "synthetic fixture"}

    result = NovaTerraformGenerator(
        gateway=gateway,
        max_output_tokens=800,
        timeout_seconds=30,
        total_timeout_seconds=60,
    ).generate(
        approved_plan=approved_plan,
        tenant=scope(),
        source_revision="trusted-revision-shape-1",
    )

    feedback = gateway.calls[1][1]["validation_feedback"]
    assert feedback[0] == {
        "code": "extra_forbidden",
        "field": "resources[*]",
        "guidance": _RESOURCE_OBJECT_SHAPE_GUIDANCE["extra_forbidden"],
    }
    assert all(set(item) <= {"code", "field", "guidance", "issue"} for item in feedback)
    assert "private_resource_wrapper" not in repr(gateway.calls[1][1])
    assert "do-not-echo-resource-wrapper" not in repr(gateway.calls[1][1])
    assert result.proposal.source_revision == "trusted-revision-shape-1"


def test_unknown_cost_stays_unknown_after_a_semantic_repair():
    gateway = SequenceGateway(
        [_invalid_with_untrusted_extra, _valid_proposal],
        usage=[
            ModelUsage(input_tokens=5, output_tokens=2, estimated_cost_usd=0.01),
            ModelUsage(input_tokens=7, output_tokens=3, estimated_cost_usd=None),
        ],
    )
    result = NovaTerraformGenerator(gateway=gateway).generate(
        approved_plan={"target": {"region": "us-east-1"}},
        tenant=scope(),
        source_revision="trusted-revision",
    )
    assert result.response.usage.input_tokens == 12
    assert result.response.usage.output_tokens == 5
    assert result.response.usage.estimated_cost_usd is None


def test_semantic_repair_stops_after_attempt_cap_with_safe_error():
    gateway = SequenceGateway(
        [_invalid_with_untrusted_extra, _invalid_with_untrusted_extra, _valid_proposal]
    )
    instance = NovaTerraformGenerator(
        gateway=gateway,
        max_semantic_attempts=2,
        total_timeout_seconds=60,
    )

    with pytest.raises(
        ModelGatewayUnavailable,
        match="bounded 2-attempt, 60-second limit",
    ) as error:
        instance.generate(
            approved_plan={"target": {"region": "us-east-1"}},
            tenant=scope(),
            source_revision="trusted-revision",
        )
    assert len(gateway.calls) == 2
    assert "do-not-echo-this-value" not in str(error.value)
    assert "private_api_key_leak_me" not in str(error.value)
    assert "ValidationError" not in str(error.value)
    assert error.value.usage.input_tokens == 200
    assert error.value.usage.output_tokens == 120
    assert error.value.usage.retry_count == 1
    assert error.value.attempt_count == 2
    assert error.value.failure_code == "proposal_invalid"
    assert error.value.validation_feedback == (
        {
            "code": "extra_forbidden",
            "field": "proposal",
            "issue": "proposal_field_extra_unclassified",
            "guidance": _UNCLASSIFIED_PROPOSAL_FIELD_GUIDANCE,
        },
    )


def test_semantic_repair_can_use_third_bounded_attempt():
    gateway = SequenceGateway(
        [_invalid_with_untrusted_extra, _invalid_with_untrusted_extra, _valid_proposal]
    )
    approved_plan = {"target": {"region": "us-east-1"}}

    result = NovaTerraformGenerator(
        gateway=gateway,
        max_semantic_attempts=3,
        total_timeout_seconds=60,
    ).generate(
        approved_plan=approved_plan,
        tenant=scope(),
        source_revision="trusted-third-repair",
    )

    assert result.proposal.source_revision == "trusted-third-repair"
    assert len(gateway.calls) == 3
    assert [request.prompt_version for request, _, _ in gateway.calls] == [
        "terraform-nova2-contract-v114"
    ] * 3
    assert gateway.calls[0][1]["trusted_generation_context"] == gateway.calls[2][1][
        "trusted_generation_context"
    ]
    for _, document, _ in gateway.calls[1:]:
        assert document["validation_feedback"] == [
            {
                "code": "extra_forbidden",
                "field": "proposal",
                "issue": "proposal_field_extra_unclassified",
                "guidance": _UNCLASSIFIED_PROPOSAL_FIELD_GUIDANCE,
            }
        ]
        assert "do-not-echo-this-value" not in repr(document)
        assert "private_api_key_leak_me" not in repr(document)


def test_semantic_repair_can_use_fourth_bounded_attempt():
    gateway = SequenceGateway(
        [
            _invalid_with_untrusted_extra,
            _invalid_with_untrusted_extra,
            _invalid_with_untrusted_extra,
            _valid_proposal,
        ]
    )
    approved_plan = {"target": {"region": "us-east-1"}}

    result = NovaTerraformGenerator(
        gateway=gateway,
        max_semantic_attempts=4,
        total_timeout_seconds=60,
    ).generate(
        approved_plan=approved_plan,
        tenant=scope(),
        source_revision="trusted-fourth-repair",
    )

    assert result.proposal.source_revision == "trusted-fourth-repair"
    assert len(gateway.calls) == 4
    assert [request.prompt_version for request, _, _ in gateway.calls] == [
        "terraform-nova2-contract-v114"
    ] * 4
    assert gateway.calls[0][1]["trusted_generation_context"] == gateway.calls[3][1][
        "trusted_generation_context"
    ]
    for _, document, _ in gateway.calls[1:]:
        assert document["validation_feedback"] == [
            {
                "code": "extra_forbidden",
                "field": "proposal",
                "issue": "proposal_field_extra_unclassified",
                "guidance": _UNCLASSIFIED_PROPOSAL_FIELD_GUIDANCE,
            }
        ]
        assert "do-not-echo-this-value" not in repr(document)
        assert "private_api_key_leak_me" not in repr(document)


def test_semantic_repair_can_use_fifth_bounded_attempt():
    gateway = SequenceGateway(
        [
            _invalid_with_untrusted_extra,
            _invalid_with_untrusted_extra,
            _invalid_with_untrusted_extra,
            _invalid_with_untrusted_extra,
            _valid_proposal,
        ]
    )
    approved_plan = {"target": {"region": "us-east-1"}}

    result = NovaTerraformGenerator(
        gateway=gateway,
        max_semantic_attempts=5,
        total_timeout_seconds=60,
    ).generate(
        approved_plan=approved_plan,
        tenant=scope(),
        source_revision="trusted-fifth-repair",
    )

    assert result.proposal.source_revision == "trusted-fifth-repair"
    assert len(gateway.calls) == 5
    assert [request.prompt_version for request, _, _ in gateway.calls] == [
        "terraform-nova2-contract-v114"
    ] * 5
    assert gateway.calls[0][1]["trusted_generation_context"] == gateway.calls[4][1][
        "trusted_generation_context"
    ]
    for _, document, _ in gateway.calls[1:]:
        assert document["validation_feedback"] == [
            {
                "code": "extra_forbidden",
                "field": "proposal",
                "issue": "proposal_field_extra_unclassified",
                "guidance": _UNCLASSIFIED_PROPOSAL_FIELD_GUIDANCE,
            }
        ]
        assert "do-not-echo-this-value" not in repr(document)
        assert "private_api_key_leak_me" not in repr(document)


@pytest.mark.parametrize("attempts", [0, 6])
def test_semantic_attempt_cap_only_allows_one_through_five(attempts):
    with pytest.raises(ValueError, match="semantic attempts must be between 1 and 5"):
        NovaTerraformGenerator(max_semantic_attempts=attempts)


@pytest.mark.parametrize(
    ("gateway_failure_code", "expected_failure_code"),
    [
        ("structured_response_invalid", "structured_response_invalid"),
        (None, "model_gateway_unavailable"),
    ],
)
def test_gateway_failure_preserves_truthful_code_and_usage_without_provider_text(
    gateway_failure_code, expected_failure_code
):
    class PartialGatewayFailure(SequenceGateway):
        def generate_structured(self, request, document, output_schema=None):
            if self.calls:
                raise ModelGatewayUnavailable(
                    "provider error included sensitive details",
                    usage=ModelUsage(
                        input_tokens=7,
                        output_tokens=3,
                        estimated_cost_usd=None,
                        latency_ms=4,
                    ),
                    evidence=(
                        EvidenceRef(
                            tenant=request.tenant,
                            kind=EvidenceKind.MODEL_INFERENCE,
                            source="amazon-bedrock:test-model",
                            content_digest="f" * 64,
                            location="bedrock-request:partial-failure",
                        ),
                    ),
                    attempt_count=1,
                    failure_code=gateway_failure_code,
                )
            return super().generate_structured(request, document, output_schema)

    gateway = PartialGatewayFailure(
        [_invalid_with_untrusted_extra],
        usage=[
            ModelUsage(
                input_tokens=5,
                output_tokens=2,
                estimated_cost_usd=0.01,
                latency_ms=3,
                retry_count=1,
            )
        ],
    )
    with pytest.raises(NovaTerraformGenerationFailed) as error:
        NovaTerraformGenerator(gateway=gateway).generate(
            approved_plan={"target": {"region": "us-east-1"}},
            tenant=scope(),
            source_revision="trusted-revision",
        )
    assert error.value.attempt_count == 2
    assert error.value.usage.input_tokens == 12
    assert error.value.usage.output_tokens == 5
    assert error.value.usage.estimated_cost_usd is None
    assert error.value.usage.retry_count == 2
    assert len(error.value.evidence) == 2
    assert error.value.failure_code == expected_failure_code
    assert error.value.validation_feedback == (
        {
            "code": "extra_forbidden",
            "field": "proposal",
            "issue": "proposal_field_extra_unclassified",
            "guidance": _UNCLASSIFIED_PROPOSAL_FIELD_GUIDANCE,
        },
    )
    assert "sensitive details" not in str(error.value)


def test_semantic_repair_can_correct_context_mismatch_without_changing_context():
    def wrong_context(request, document):
        return proposal(
            request,
            document,
            source_revision="attacker-selected-revision",
        )

    gateway = SequenceGateway([wrong_context, _valid_proposal])
    plan = {"target": {"region": "us-east-1"}}
    result = NovaTerraformGenerator(gateway=gateway).generate(
        approved_plan=plan,
        tenant=scope(),
        source_revision="trusted-revision",
    )

    assert gateway.calls[1][1]["trusted_generation_context"] == gateway.calls[0][1][
        "trusted_generation_context"
    ]
    assert gateway.calls[1][1]["validation_feedback"] == [
        {"code": "trusted_context_mismatch", "field": "source_revision"}
    ]
    assert result.proposal.source_revision == "trusted-revision"
    assert result.proposal.context_digest == generation_context_digest(
        plan, "trusted-revision"
    )


def test_fixture_fallback_is_rejected_without_semantic_retry():
    class FixtureFallbackGateway(SequenceGateway):
        def generate_structured(self, request, document, output_schema=None):
            response = super().generate_structured(request, document, output_schema)
            return response.model_copy(
                update={
                    "request": request.model_copy(
                        update={"provider": "fixture", "model": "deterministic-fixture"}
                    )
                }
            )

    gateway = FixtureFallbackGateway([_valid_proposal, _valid_proposal])
    with pytest.raises(ModelGatewayUnavailable, match="requires enabled Nova 2 Lite"):
        NovaTerraformGenerator(gateway=gateway).generate(
            approved_plan={"target": {"region": "us-east-1"}}, tenant=scope()
        )
    assert len(gateway.calls) == 1


def test_configured_fixture_fallback_is_not_invoked_for_terraform_generation():
    class FailingPrimary:
        provider = "bedrock"

        def __init__(self):
            self.calls = 0

        def complete(self, request, document):
            raise AssertionError("complete must not be used")

        def generate_structured(self, request, document, output_schema=None):
            self.calls += 1
            raise ModelGatewayUnavailable("primary response was lost", outcome_uncertain=True)

        def estimate_cost(self, request):
            return 0.0

        def validate_output(self, output):
            return False

    primary = FailingPrimary()
    fallback = RecordingGateway(lambda request, document: _valid_proposal(request, document))
    gateway = FallbackModelGateway(primary, fallback)
    with pytest.raises(ModelGatewayUnavailable, match="stopped before a valid response") as error:
        NovaTerraformGenerator(gateway=gateway).generate(
            approved_plan={"target": {"region": "us-east-1"}}, tenant=scope()
        )
    assert primary.calls == 1
    assert fallback.calls == []
    assert error.value.outcome_uncertain


def test_semantic_repair_stops_when_time_budget_expires(monkeypatch):
    gateway = SequenceGateway([_invalid_with_untrusted_extra, _valid_proposal])
    clock = {"now": 10.0}

    def fake_monotonic():
        return clock["now"]

    def expire_after_first_call(request, document):
        clock["now"] = 12.0
        return _invalid_with_untrusted_extra(request, document)

    gateway.outputs[0] = expire_after_first_call
    monkeypatch.setattr("davdeploy.terraform_generation.time.monotonic", fake_monotonic)
    with pytest.raises(ModelGatewayUnavailable, match="bounded 2-attempt, 1-second limit"):
        NovaTerraformGenerator(
            gateway=gateway,
            max_semantic_attempts=2,
            timeout_seconds=30,
            total_timeout_seconds=1,
        ).generate(
            approved_plan={"target": {"region": "us-east-1"}}, tenant=scope()
        )
    assert len(gateway.calls) == 1
    assert gateway.calls[0][0].timeout_seconds == 1


class FakeBedrockClient:
    def __init__(self, tool_inputs):
        self.tool_inputs = list(tool_inputs)
        self.calls = []

    def converse(self, **kwargs):
        self.calls.append(kwargs)
        tool_input = self.tool_inputs.pop(0)
        return {
            "stopReason": "tool_use",
            "output": {
                "message": {
                    "content": [{
                        "toolUse": {
                            "toolUseId": f"tool-{len(self.calls)}",
                            "name": "submit_terraform_proposal",
                            "input": tool_input,
                        }
                    }]
                }
            },
            "usage": {"inputTokens": 10 + len(self.calls), "outputTokens": 5},
            "metrics": {"latencyMs": 8},
            "ResponseMetadata": {"RequestId": f"request-{len(self.calls)}"},
        }


def test_bedrock_gateway_accepts_generator_full_document_digest_and_rejects_tampering():
    approved_plan = {"target": {"region": "us-east-1"}}
    trusted_digest = generation_context_digest(approved_plan, "revision-123")
    valid_output = {
        "contract_version": "1.1",
        "source_revision": "revision-123",
        "context_digest": trusted_digest,
        "resources": [
            {
                "resource_id": "application",
                "resource_type": "aws_ecs_cluster",
                "name": "application",
                "arguments": {"name": "customer-application"},
                "rationale": "Runs the proposed workload.",
            }
        ],
        "requirements": {"region": "us-east-1"},
        "assumptions": [],
        "limitations": [],
    }
    fake_client = FakeBedrockClient([{"proposal": valid_output}])

    class CapturingGateway(BedrockNovaGateway):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.inputs = []

        def generate_structured(self, request, document, output_schema=None):
            self.inputs.append((request, document, output_schema))
            return super().generate_structured(request, document, output_schema)

    gateway = CapturingGateway(
        config=NovaGatewayConfig(
            input_price_per_million_usd=1.0,
            output_price_per_million_usd=2.0,
            pricing_catalog_version="test-catalog-1",
        ),
        client=fake_client,
    )
    result = NovaTerraformGenerator(gateway=gateway).generate(
        approved_plan=approved_plan,
        tenant=scope(),
        source_revision="revision-123",
    )
    request, document, schema = gateway.inputs[0]
    assert request.input_digest == model_input_digest(document)
    assert result.proposal.context_digest == trusted_digest
    assert schema["required"] == ["proposal"]
    assert set(schema["properties"]) == {"proposal"}
    assert schema["additionalProperties"] is False
    assert result.response.usage.input_tokens == 11
    assert result.response.usage.output_tokens == 5
    assert result.response.usage.retry_count == 0
    assert result.response.usage.estimated_cost_usd == pytest.approx(0.000021)
    assert len(fake_client.calls) == 1
    assert fake_client.calls[0]["toolConfig"]["toolChoice"] == {
        "tool": {"name": "submit_terraform_proposal"}
    }
    assert [item.location for item in result.response.evidence] == [
        "bedrock-request:request-1",
    ]

    tampered = {**document, "approved_plan": {"target": {"region": "eu-west-1"}}}
    with pytest.raises(ModelGatewayUnavailable, match="input digest does not match"):
        gateway.generate_structured(request, tampered, schema)
    assert len(fake_client.calls) == 1


def test_nova_single_object_lambda_environment_is_compiled_as_one_block():
    secret_reference = {
        "kind": "resource_reference",
        "resource_id": "db",
        "output_name": "master_user_secret[0].secret_arn",
        "value_type": "secret_reference",
    }
    output = {
        "resources": [
            {"resource_id": "db", "resource_type": "aws_rds_cluster", "arguments": {}},
            {
                "resource_id": "api",
                "resource_type": "aws_lambda_function",
                "arguments": {"environment": {"variables": {"MISPLACED": secret_reference}}},
            },
            {
                "resource_id": "api-secret-access",
                "resource_type": "aws_iam_role_policy",
                "arguments": {"role": "api-execution-role", "policy": secret_reference},
            },
        ],
        "managed_rds_secret_consumers": [
            {
                "database_resource_id": "db",
                "lambda_resource_id": "api",
                "role_policy_resource_id": "api-secret-access",
                "environment_variable_name": "DATABASE_SECRET_ARN",
            }
        ],
    }

    normalized = _normalize_nova_managed_rds_secret_consumers(output)

    assert "managed_rds_secret_consumers" not in normalized
    environment = normalized["resources"][1]["arguments"]["environment"]
    assert isinstance(environment, list) and len(environment) == 1
    assert environment[0]["variables"]["DATABASE_SECRET_ARN"] is not None


def test_unconsumed_secret_consumer_binding_gets_its_own_safe_issue():
    sample = {
        **proposal(
            None,
            {"trusted_generation_context": {"context_digest": "a" * 64, "region": "us-east-1"}},
        ),
        "managed_rds_secret_consumers": [],
    }
    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(sample)

    feedback = _sanitize_pydantic_feedback(error.value, sample)
    binding = next(item for item in feedback if item["field"] == "managed_rds_secret_consumers")
    assert binding["issue"] == "secret_consumer_binding_not_compiled"
    assert binding["guidance"] == _SECRET_CONSUMER_BINDING_NOT_COMPILED_GUIDANCE
    assert not any(
        item["field"] == "proposal" and item.get("issue") == "proposal_field_extra_unclassified"
        for item in feedback
    )


def test_secret_environment_conflict_feedback_gives_fixed_value_free_repair():
    sample = {
        **proposal(
            None,
            {"trusted_generation_context": {"context_digest": "a" * 64, "region": "us-east-1"}},
        ),
        "managed_rds_secret_consumers": [],
    }
    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(sample)

    feedback = _sanitize_pydantic_feedback(
        error.value,
        sample,
        secret_binding_diagnostics=["lambda_bound_environment_variable_conflict"],
    )
    binding = next(item for item in feedback if item["field"] == "managed_rds_secret_consumers")
    assert binding["secret_binding_issue_categories"] == [
        "lambda_bound_environment_variable_conflict"
    ]
    assert binding["guidance"] == _SECRET_CONSUMER_ENVIRONMENT_REPAIR_GUIDANCE
    assert "omit the binding-selected `_SECRET_ARN` variable key" in binding["guidance"]
    assert "preserve all unrelated variable names and values" in binding["guidance"].lower()
    assert "a" * 64 not in repr(feedback)


def test_uncompiled_secret_binding_and_missing_rationale_get_combined_repair_guidance():
    sample = {
        **proposal(
            None,
            {"trusted_generation_context": {"context_digest": "a" * 64, "region": "us-east-1"}},
        ),
        "managed_rds_secret_consumers": [],
    }
    sample["resources"][0].pop("rationale")
    with pytest.raises(ValidationError) as error:
        GeneratedDeploymentProposal.model_validate(sample)

    feedback = _sanitize_pydantic_feedback(error.value, sample)

    binding = next(item for item in feedback if item["field"] == "managed_rds_secret_consumers")
    rationale = next(item for item in feedback if item["field"] == "resources[*].rationale")
    assert binding["issue"] == "secret_consumer_binding_not_compiled"
    assert binding["guidance"] == _COMBINED_SECRET_BINDING_AND_RATIONALE_GUIDANCE
    assert rationale["guidance"] == _RESOURCE_REQUIRED_FIELD_GUIDANCE["rationale"]
    assert "omit `arguments.policy`" in binding["guidance"].lower()
    assert "every resource" in binding["guidance"]
    assert "do not author an iam policy" in binding["guidance"].lower()
    assert "managed_rds_secret_consumers" in binding["guidance"]
    assert '"database_resource_id":"<existing database resource_id>"' in binding["guidance"]
    assert '"environment_variable_name":"<existing Lambda variable ending in _SECRET_ARN>"' in binding["guidance"]
    assert "replace every placeholder" in binding["guidance"].lower()
    assert "omit that binding-selected variable key" in binding["guidance"]
    assert "a" * 64 not in repr(feedback)
    failure = NovaTerraformGenerationFailed(
        "safe failure",
        attempt_count=2,
        usage=ModelUsage(),
        evidence=(),
        validation_feedback=tuple(feedback),
    )
    persisted_binding = next(
        item
        for item in failure.validation_feedback
        if item.get("field") == "managed_rds_secret_consumers"
    )
    assert persisted_binding["guidance"] == _COMBINED_SECRET_BINDING_AND_RATIONALE_GUIDANCE
