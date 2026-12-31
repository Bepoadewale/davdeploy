from __future__ import annotations

from typing import Any

import pytest
from davdeploy.contracts import ModelResponse, ModelUsage, TenantScope
from davdeploy.domain import IntentScope
from davdeploy.intent import (
    NOVA_INTENT_CONTEXT_VERSION,
    NOVA_INTENT_PROPOSAL_VERSION,
    IntentOutOfScopeError,
    NovaIntentProposal,
    NovaIntentProvider,
)
from davdeploy.main import translate
from davdeploy.model_gateway import (
    NOVA_2_LITE_MODEL_ID,
    ModelGatewayUnavailable,
    model_input_digest,
)
from fastapi import HTTPException


def scope() -> TenantScope:
    return TenantScope(
        organization_id="org-demo",
        workspace_id="workspace-demo",
        project_id="project-demo",
        actor_id="user-founder",
    )


def proposal(**updates: Any) -> dict[str, Any]:
    base = {
        "request_scope": "INFRASTRUCTURE",
        "workload_type": "ai_api",
        "data_classification": "restricted",
        "average_rps": 20,
        "peak_rps": 100,
        "monthly_budget_usd": 1500,
        "environments": ["staging", "production"],
        "availability_target": "99.9%",
        "region_constraints": ["us-east-1"],
        "integration_requirements": ["slack"],
        "runtime": "containerized",
        "containerized": True,
        "event_driven": False,
        "stateful": True,
        "requires_private_connectivity": True,
        "requires_kubernetes": False,
        "requires_gpu": False,
        "multi_service": False,
        "execution_duration_minutes": None,
        "confidence": 0.91,
    }
    return base | updates


class RecordingGateway:
    def __init__(self, output: dict[str, Any] | list[dict[str, Any]]):
        self.output = output
        self.calls: list[tuple] = []

    def complete(self, request, document):
        raise AssertionError("unstructured completion must not be used")

    def generate_structured(self, request, document, output_schema=None):
        self.calls.append((request, document, output_schema))
        output = self.output
        if isinstance(output, list):
            output = output[min(len(self.calls) - 1, len(output) - 1)]
        return ModelResponse(
            request=request,
            output=output,
            usage=ModelUsage(input_tokens=200, output_tokens=80, latency_ms=25),
            finish_reason="end_turn",
            safety_result="bedrock-structured-output-validated",
        )

    def estimate_cost(self, request):
        return 0.0

    def validate_output(self, output):
        return isinstance(output, dict)


class FixtureRecordingGateway(RecordingGateway):
    def generate_structured(self, request, document, output_schema=None):
        response = super().generate_structured(request, document, output_schema)
        fixture_request = response.request.model_copy(
            update={"provider": "fixture", "model": "deterministic-fixture"}
        )
        return response.model_copy(update={"request": fixture_request})


def provider(
    output: dict[str, Any] | list[dict[str, Any]],
    *,
    schema_repair_attempts: int | None = None,
) -> tuple[NovaIntentProvider, RecordingGateway]:
    gateway = RecordingGateway(output)
    return (
        NovaIntentProvider(
            gateway=gateway,
            model_id=NOVA_2_LITE_MODEL_ID,
            max_output_tokens=800,
            timeout_seconds=30,
            data_policy="bedrock-no-training",
            schema_repair_attempts=schema_repair_attempts,
        ),
        gateway,
    )


def test_nova_intent_is_typed_tenant_scoped_and_non_authoritative():
    intent_provider, gateway = provider(proposal())
    result = intent_provider.interpret(
        "Deploy this API with private customer data.", "example/support-rag-api", scope()
    )
    request, document, output_schema = gateway.calls[0]
    assert request.tenant.organization_id == "org-demo"
    assert request.provider == "bedrock"
    assert request.model == NOVA_2_LITE_MODEL_ID
    assert request.prompt_version == "intent-nova2-v2"
    assert document["selected_repository"] == "example/support-rag-api"
    assert "use false when the capability is not explicitly required" in document["task"]
    assert output_schema["additionalProperties"] is False
    assert result.spec.cloud == "aws"
    assert result.spec.unknowns == []
    assert result.spec.requires_kubernetes is False
    assert result.model_metadata["provider"] == "bedrock"
    context_digest = model_input_digest(document)
    assert result.model_metadata["context_version"] == NOVA_INTENT_CONTEXT_VERSION
    assert result.model_metadata["context_digest"] == context_digest
    assert result.spec.provenance["context_version"] == NOVA_INTENT_CONTEXT_VERSION
    assert result.spec.provenance["context_digest"] == context_digest
    changed_context_provider, _ = provider(proposal())
    changed_context = changed_context_provider.interpret(
        "Deploy this API with private customer data and asynchronous work.",
        "example/support-rag-api",
        scope(),
    )
    assert changed_context.model_metadata["context_digest"] != context_digest
    assert "customer_request" not in result.spec.provenance
    validated = NovaIntentProposal.model_validate(proposal())
    assert result.model_metadata["proposal_version"] == NOVA_INTENT_PROPOSAL_VERSION
    assert result.model_metadata["proposal_digest"] == model_input_digest(
        validated.model_dump(mode="json")
    )
    assert result.model_metadata["context_digest"] == model_input_digest(
        gateway.calls[0][1]
    )
    equivalent = NovaIntentProposal.model_validate(
        dict(reversed(list(proposal().items())))
    )
    assert model_input_digest(equivalent.model_dump(mode="json")) == result.model_metadata[
        "proposal_digest"
    ]
    changed = NovaIntentProposal.model_validate(proposal(monthly_budget_usd=1600))
    assert result.model_metadata["proposal_digest"] != model_input_digest(
        changed.model_dump(mode="json")
    )
    assert "approval" not in result.spec.model_dump()


def test_explicit_polly_speech_request_stays_narrow_when_nova_says_media():
    intent_provider, _ = provider(proposal(capability_requirements=["media"]))

    result = intent_provider.interpret(
        "Deploy this Flask API and use Amazon Polly text-to-speech for spoken workout encouragement.",
        "example/fitness-backend",
        scope(),
    )

    assert result.spec.capability_requirements == ["speech_synthesis"]
    assert result.spec.multi_service is False


def test_generic_video_request_keeps_the_unsupported_media_capability():
    intent_provider, _ = provider(proposal(capability_requirements=["media"]))

    result = intent_provider.interpret(
        "Deploy this API for video transcoding.", "example/video-api", scope()
    )

    assert result.spec.capability_requirements == ["media"]


def test_nova_intent_rejects_unrelated_requests_before_creating_a_workload_spec():
    intent_provider, gateway = provider(proposal(request_scope="OUT_OF_SCOPE"))

    result = intent_provider.interpret("Should I buy a particular stock?", None, scope())

    assert len(gateway.calls) == 1
    assert result.request_scope == IntentScope.OUT_OF_SCOPE
    assert result.spec is None
    validated = NovaIntentProposal.model_validate(proposal(request_scope="OUT_OF_SCOPE"))
    assert result.model_metadata["proposal_version"] == NOVA_INTENT_PROPOSAL_VERSION
    assert result.model_metadata["proposal_digest"] == model_input_digest(
        validated.model_dump(mode="json")
    )
    _, document, _ = gateway.calls[0]
    assert "investment picks and financial advice are OUT_OF_SCOPE" in document["task"]


def test_fixture_intent_metadata_does_not_claim_nova_proposal_provenance():
    gateway = FixtureRecordingGateway(proposal())
    intent_provider = NovaIntentProvider(gateway=gateway)

    result = intent_provider.interpret("Deploy my API.", "example/api", scope())

    assert result.model_metadata["provider"] == "fixture"
    assert "proposal_version" not in result.model_metadata
    assert "proposal_digest" not in result.model_metadata
    assert "context_version" not in result.model_metadata
    assert "context_digest" not in result.model_metadata


def test_model_scope_classification_keeps_deploying_financial_software_in_scope():
    intent_provider, _ = provider(proposal(workload_type="stockbroker_application"))

    result = intent_provider.interpret(
        "Deploy my stockbroking application to AWS.", "example/broker", scope()
    )

    assert result.spec.workload_type == "stockbroker_application"


def test_nova_intent_keeps_only_allow_listed_customer_capabilities():
    intent_provider, _ = provider(
        proposal(capability_requirements=["ai", "payments", "made_up_aws_admin_access"])
    )

    result = intent_provider.interpret("Deploy my AI product.", "example/ai", scope())

    assert result.spec.capability_requirements == ["ai", "payments"]


def test_nova_intent_preserves_explicit_storage_database_and_async_needs():
    intent_provider, _ = provider(proposal(capability_requirements=[]))

    result = intent_provider.interpret(
        "Deploy an API with private object storage for uploads, a relational database, "
        "and a separate asynchronous queue worker for background processing.",
        "example/fitness-api",
        scope(),
    )

    assert result.spec.capability_requirements == [
        "file_storage",
        "jobs",
        "relational_data",
    ]
    assert result.spec.stateful is True
    assert result.spec.event_driven is True
    # A container's database and queue worker are add-ons of its one service.
    assert result.spec.multi_service is False
    assert result.spec.provenance["capability_resolution_version"] == "explicit-prompt-v1"


def test_nova_intent_does_not_add_explicitly_negated_capabilities():
    intent_provider, _ = provider(proposal(capability_requirements=[], stateful=False))

    result = intent_provider.interpret(
        "Deploy an API with object storage and a queue worker, but do not include a database.",
        "example/fitness-api",
        scope(),
    )

    assert result.spec.capability_requirements == ["file_storage", "jobs"]
    assert result.spec.stateful is False


def test_nova_intent_recalculates_material_unknowns_locally():
    intent_provider, _ = provider(
        proposal(
            average_rps=None,
            peak_rps=None,
            monthly_budget_usd=None,
            environments=[],
        )
    )
    result = intent_provider.interpret("Deploy my API.", "example/api", scope())
    assert result.spec.unknowns == [
        "average_rps",
        "peak_rps",
        "monthly_budget_usd",
        "environments",
    ]
    assert [question.field for question in result.questions] == result.spec.unknowns


def test_nova_intent_rejects_fields_outside_the_contract():
    intent_provider, _ = provider(proposal(execute_terraform=True))
    with pytest.raises(ModelGatewayUnavailable, match="after one repair"):
        intent_provider.interpret("Deploy my API.", "example/api", scope())


def test_nova_intent_repairs_one_schema_violation_and_records_usage():
    invalid = proposal(execute_terraform=True)
    valid = proposal(workload_type="rag_application")
    intent_provider, gateway = provider(
        [invalid, valid]
    )
    result = intent_provider.interpret("Deploy my RAG API.", "example/rag", scope())
    assert len(gateway.calls) == 2
    assert result.spec.workload_type == "rag_application"
    assert result.model_metadata["usage"]["retry_count"] == 1
    expected = model_input_digest(
        NovaIntentProposal.model_validate(valid).model_dump(mode="json")
    )
    rejected = model_input_digest(invalid)
    assert result.model_metadata["proposal_digest"] == expected
    assert result.model_metadata["proposal_digest"] != rejected
    assert result.model_metadata["context_version"] == NOVA_INTENT_CONTEXT_VERSION
    assert result.model_metadata["context_digest"] == model_input_digest(
        gateway.calls[0][1]
    )
    assert result.model_metadata["input_digest"] == gateway.calls[1][0].input_digest
    assert result.model_metadata["context_digest"] != result.model_metadata["input_digest"]


def test_nova_intent_repair_receives_bounded_validation_diagnostics():
    invalid = proposal(execute_terraform=True, average_rps="twenty")
    intent_provider, gateway = provider([invalid, proposal()])

    intent_provider.interpret("Deploy my API.", "example/api", scope())

    _, repair_document, _ = gateway.calls[1]
    assert repair_document["previous_response"] == invalid
    assert repair_document["validation_issues"] == [
        {"location": "average_rps", "type": "int_parsing"},
        {"location": "execute_terraform", "type": "extra_forbidden"},
    ]
    assert "input" not in repair_document["validation_issues"][0]


def test_nova_intent_can_disable_schema_repairs():
    intent_provider, gateway = provider(
        proposal(execute_terraform=True), schema_repair_attempts=0
    )

    with pytest.raises(ModelGatewayUnavailable, match="repair is disabled"):
        intent_provider.interpret("Deploy my API.", "example/api", scope())

    assert len(gateway.calls) == 1


def test_nova_intent_allows_two_bounded_schema_repairs_and_aggregates_usage():
    intent_provider, gateway = provider(
        [
            proposal(execute_terraform=True),
            proposal(execute_terraform=True),
            proposal(workload_type="rag_application"),
        ],
        schema_repair_attempts=2,
    )

    result = intent_provider.interpret("Deploy my RAG API.", "example/rag", scope())

    assert len(gateway.calls) == 3
    assert gateway.calls[1][1]["previous_response"] == proposal(execute_terraform=True)
    assert gateway.calls[2][1]["previous_response"] == proposal(execute_terraform=True)
    assert result.spec.workload_type == "rag_application"
    assert result.model_metadata["usage"]["input_tokens"] == 600
    assert result.model_metadata["usage"]["output_tokens"] == 240
    assert result.model_metadata["usage"]["retry_count"] == 2


def test_nova_intent_fails_closed_after_configured_repair_limit():
    intent_provider, gateway = provider(
        [proposal(execute_terraform=True), proposal(execute_terraform=True)],
        schema_repair_attempts=1,
    )

    with pytest.raises(ModelGatewayUnavailable, match="after one repair attempt"):
        intent_provider.interpret("Deploy my API.", "example/api", scope())

    assert len(gateway.calls) == 2


@pytest.mark.parametrize("attempts", [-1, 3, True, 1.5])
def test_nova_intent_repair_limit_rejects_invalid_configuration(attempts):
    with pytest.raises(ValueError, match="integer from 0 to 2"):
        NovaIntentProvider(
            gateway=RecordingGateway(proposal()),
            schema_repair_attempts=attempts,
        )


def test_nova_intent_repair_limit_reads_bounded_environment_setting(monkeypatch):
    monkeypatch.setenv("DAVDEPLOY_INTENT_SCHEMA_REPAIR_ATTEMPTS", "2")
    intent_provider = NovaIntentProvider(gateway=RecordingGateway(proposal()))

    assert intent_provider.schema_repair_attempts == 2


@pytest.mark.parametrize("value", ["-1", "3", "one", "1.5"])
def test_nova_intent_repair_limit_rejects_invalid_environment_setting(monkeypatch, value):
    monkeypatch.setenv("DAVDEPLOY_INTENT_SCHEMA_REPAIR_ATTEMPTS", value)

    with pytest.raises(ValueError, match="integer from 0 to 2"):
        NovaIntentProvider(gateway=RecordingGateway(proposal()))


def test_model_gateway_failure_translates_to_bounded_service_unavailable():
    with pytest.raises(HTTPException) as raised:
        translate(ModelGatewayUnavailable("model response failed validation"))
    assert raised.value.status_code == 503


def test_out_of_scope_request_translates_to_actionable_client_error():
    with pytest.raises(HTTPException) as raised:
        translate(IntentOutOfScopeError())
    assert raised.value.status_code == 422
    assert "cannot answer general questions" in raised.value.detail
