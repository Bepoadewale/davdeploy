import hashlib
import json
from datetime import UTC, datetime, timedelta

import pytest
from botocore.exceptions import ClientError, ReadTimeoutError
from davdeploy.contracts import JobEnvelope, JobKind, ModelPurpose, ModelRequest, TenantScope
from davdeploy.db import run_migrations
from davdeploy.generated_deployment_contract import GeneratedDeploymentProposal
from davdeploy.model_gateway import (
    NOVA_2_LITE_MODEL_ID,
    BedrockNovaGateway,
    DeterministicModelGateway,
    DisabledModelGateway,
    FallbackModelGateway,
    ModelCallPolicy,
    ModelGatewayUnavailable,
    NovaGatewayConfig,
    _bedrock_compatible_schema,
    _safe_provider_error_category,
    configured_model_gateway,
    decode_structured_json,
    guarded_complete,
    guarded_generate_structured,
    model_input_digest,
)
from davdeploy.models import Base
from davdeploy.queue import InMemoryJobQueue, PostgresJobQueue
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def tenant(org="org-demo"):
    return TenantScope(
        organization_id=org,
        workspace_id="workspace-demo",
        project_id="project-demo",
        actor_id="user-demo",
    )


def job(key="planning-123", org="org-demo"):
    return JobEnvelope(tenant=tenant(org), kind=JobKind.PLANNING, idempotency_key=key)


def test_in_memory_queue_is_idempotent_and_retries_then_dead_letters():
    queue = InMemoryJobQueue()
    first = queue.enqueue(job())
    duplicate = queue.enqueue(job())
    assert duplicate.job_id == first.job_id
    claimed = queue.claim("org-demo")
    assert claimed is not None and claimed.attempt == 1
    queue.claimed_at[claimed.job_id] = datetime.now(UTC) - timedelta(hours=1)
    assert queue.requeue_stale(60) == 1
    claimed = queue.claim("org-demo")
    assert claimed is not None
    assert queue.fail(claimed.job_id, "temporary") == "QUEUED"
    claimed_again = queue.claim("org-demo")
    assert claimed_again is not None and claimed_again.attempt == 3
    queue.heartbeat(claimed_again.job_id)
    queue.cancel(claimed_again.job_id, "operator requested cancellation")
    assert queue.fail(claimed_again.job_id, "permanent", retry=False) == "DEAD_LETTER"


def test_in_memory_queue_does_not_cross_tenants():
    queue = InMemoryJobQueue()
    queue.enqueue(job(org="org-a"))
    assert queue.claim("org-b") is None


def test_postgres_queue_persists_and_deduplicates_jobs():
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False})
    run_migrations(engine)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    with session_factory() as db:
        queue = PostgresJobQueue(db)
        first = queue.enqueue(job())
        duplicate = queue.enqueue(job())
        assert duplicate.job_id == first.job_id
        claimed = queue.claim("org-demo", [JobKind.PLANNING])
        assert claimed is not None and claimed.attempt == 1
        assert queue.fail(claimed.job_id, "retryable") == "QUEUED"
        assert queue.claim("org-demo") is not None
        queue.heartbeat(claimed.job_id)
        queue.acknowledge(claimed.job_id)


def test_fixture_model_gateway_returns_typed_non_authoritative_response():
    request = ModelRequest(
        tenant=tenant(),
        purpose=ModelPurpose.INTENT_EXTRACTION,
        provider="fixture",
        model="deterministic-fixture",
        prompt_version="intent-v1",
        input_digest="a" * 64,
    )
    response = DeterministicModelGateway().complete(request, {"prompt": "deploy api"})
    assert response.output["mode"] == "SIMULATED"
    assert response.evidence[0].kind.value == "fixture"
    assert response.usage is not None


def test_fallback_gateway_does_not_replay_uncertain_provider_calls():
    document = {"prompt": "deploy"}
    request = ModelRequest(
        tenant=tenant(),
        purpose=ModelPurpose.INTENT_EXTRACTION,
        provider="bedrock",
        model=NOVA_2_LITE_MODEL_ID,
        prompt_version="intent-v1",
        input_digest=model_input_digest(document),
    )

    class UncertainPrimary:
        def complete(self, *_args, **_kwargs):
            raise ModelGatewayUnavailable("response lost", outcome_uncertain=True)

    class CountingFallback(DeterministicModelGateway):
        def __init__(self):
            self.calls = 0

        def complete(self, *args, **kwargs):
            self.calls += 1
            return super().complete(*args, **kwargs)

    fallback = CountingFallback()
    gateway = FallbackModelGateway(UncertainPrimary(), fallback)

    with pytest.raises(ModelGatewayUnavailable) as error:
        gateway.complete(request, document)

    assert error.value.outcome_uncertain
    assert fallback.calls == 0


def test_disabled_model_gateway_fails_closed():
    try:
        DisabledModelGateway().complete(None, {})  # type: ignore[arg-type]
    except ModelGatewayUnavailable as error:
        assert "configured" in str(error)
    else:
        raise AssertionError("disabled model gateway returned a response")


def test_model_call_policy_enforces_provider_and_budget():
    request = ModelRequest(
        tenant=tenant(),
        purpose=ModelPurpose.INTENT_EXTRACTION,
        provider="fixture",
        model="deterministic-fixture",
        prompt_version="intent-v1",
        input_digest="a" * 64,
        max_output_tokens=100,
    )
    response = guarded_complete(
        DeterministicModelGateway(),
        request,
        {"prompt": "ok"},
        ModelCallPolicy(max_output_tokens=100),
    )
    assert response.request.request_id == request.request_id
    assert DeterministicModelGateway().validate_output(response.output) is True
    assert DeterministicModelGateway().estimate_cost(request) > 0
    with pytest.raises(ModelGatewayUnavailable):
        guarded_complete(
            DeterministicModelGateway(),
            request.model_copy(update={"provider": "unknown"}),
            {"prompt": "no"},
        )


class FakeBedrockRuntime:
    def __init__(self, output=None, stop_reason="end_turn"):
        self.output = output or {"workload_type": "ai_api"}
        self.stop_reason = stop_reason
        self.calls = []

    def converse(self, **kwargs):
        self.calls.append(kwargs)
        return {
            "output": {
                "message": {"content": [{"text": json.dumps(self.output)}]},
            },
            "stopReason": self.stop_reason,
            "usage": {"inputTokens": 100, "outputTokens": 20},
            "metrics": {"latencyMs": 42},
            "ResponseMetadata": {"RequestId": "bedrock-request-1"},
        }


def nova_request(document, **updates):
    base = ModelRequest(
        tenant=tenant(),
        purpose=ModelPurpose.INTENT_EXTRACTION,
        provider="bedrock",
        model=NOVA_2_LITE_MODEL_ID,
        prompt_version="intent-nova2-v1",
        input_digest=model_input_digest(document),
        max_output_tokens=500,
        timeout_seconds=30,
        data_policy="bedrock-no-training",
    )
    return base.model_copy(update=updates)


def nova_config(**updates):
    base = NovaGatewayConfig(
        model_id=NOVA_2_LITE_MODEL_ID,
        input_price_per_million_usd=0.10,
        output_price_per_million_usd=0.40,
        pricing_catalog_version="test-2026-10-15",
    )
    return NovaGatewayConfig(**(base.__dict__ | updates))


def test_nova_gateway_requests_json_schema_and_records_safe_usage():
    document = {"customer_request": "deploy an api", "selected_repository": "org/repo"}
    client = FakeBedrockRuntime()
    gateway = BedrockNovaGateway(nova_config(), client)
    response = guarded_generate_structured(
        gateway,
        nova_request(document),
        document,
        {
            "type": "object",
            "properties": {
                "workload_type": {"type": "string", "minLength": 1},
            },
            "required": ["workload_type"],
        },
        ModelCallPolicy(
            max_output_tokens=500,
            max_timeout_seconds=30,
            allowed_providers=frozenset({"bedrock"}),
            allowed_data_policies=frozenset({"bedrock-no-training"}),
        ),
    )
    call = client.calls[0]
    prompt = json.loads(call["messages"][0]["content"][0]["text"])
    schema = prompt["required_output_schema"]
    assert call["modelId"] == NOVA_2_LITE_MODEL_ID
    assert call["inferenceConfig"]["temperature"] == 0.0
    assert schema["additionalProperties"] is False
    assert "minLength" not in schema["properties"]["workload_type"]
    assert "outputConfig" not in call
    assert "toolConfig" not in call
    assert call["requestMetadata"]["tenant_digest"] != "org-demo"
    assert response.output == {"workload_type": "ai_api"}
    assert response.usage is not None
    assert response.usage.estimated_cost_usd == 0.000018
    assert response.evidence[0].kind.value == "model_inference"
    assert response.safety_result == "bedrock-json-locally-schema-validated"
    assert len(response.evidence) == 1
    assert response.evidence[0].location == "bedrock-request:bedrock-request-1"


def test_bedrock_schema_preserves_dynamic_terraform_arguments_and_closes_fixed_objects():
    schema = _bedrock_compatible_schema(GeneratedDeploymentProposal.model_json_schema())
    resource_schema = schema["$defs"]["GeneratedResource"]

    assert resource_schema["properties"]["arguments"]["additionalProperties"] is True
    assert resource_schema["additionalProperties"] is False
    assert schema["additionalProperties"] is False


def test_terraform_generation_forces_the_named_proposal_tool_and_hashes_input():
    document = {"task": "propose a small API", "approved_plan": {"requirements": []}}
    proposal = {"resources": [{"resource_type": "aws_s3_bucket"}]}

    class ToolRuntime:
        def __init__(self):
            self.calls = []

        def converse(self, **kwargs):
            self.calls.append(kwargs)
            return {
                "output": {
                    "message": {
                        "content": [{
                            "toolUse": {
                                "toolUseId": "tool-use-1",
                                "name": "submit_terraform_proposal",
                                "input": proposal,
                            }
                        }]
                    }
                },
                "stopReason": "tool_use",
                "usage": {"inputTokens": 100, "outputTokens": 20},
                "metrics": {"latencyMs": 42},
                "ResponseMetadata": {"RequestId": "tool-request-1"},
            }

    client = ToolRuntime()
    gateway = BedrockNovaGateway(nova_config(), client)
    response = gateway.generate_structured(
        nova_request(
            document,
            purpose=ModelPurpose.TERRAFORM_GENERATION,
            prompt_version="terraform-nova2-contract-v67",
        ),
        document,
        GeneratedDeploymentProposal.model_json_schema(),
    )

    call = client.calls[0]
    tool_config = call["toolConfig"]
    prompt = json.loads(call["messages"][0]["content"][0]["text"])
    assert tool_config["toolChoice"] == {"tool": {"name": "submit_terraform_proposal"}}
    assert len(tool_config["tools"]) == 1
    assert "one top-level proposal property" in prompt["instruction"]
    assert "verify the complete graph" in prompt["instruction"]
    tool_spec = tool_config["tools"][0]["toolSpec"]
    assert "only top-level property is proposal" in tool_spec["description"]
    assert "including resources" in tool_spec["description"]
    assert "unique resource IDs and addresses" in tool_spec["description"]
    assert "declared reference outputs with exact types" in tool_spec["description"]
    assert tool_config["tools"][0]["toolSpec"]["inputSchema"]["json"] == (
        _bedrock_compatible_schema(
            GeneratedDeploymentProposal.model_json_schema(), close_objects=False
        )
    )
    assert "required_output_schema" not in prompt
    assert response.output == proposal
    assert response.finish_reason == "tool_use"
    assert response.safety_result == "bedrock-forced-tool-input-untrusted"
    assert response.evidence[0].content_digest == hashlib.sha256(
        json.dumps(proposal, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


def test_terraform_generation_rejects_text_only_response_even_with_valid_json():
    document = {"task": "propose an API"}
    client = FakeBedrockRuntime(output={"resources": []})
    gateway = BedrockNovaGateway(nova_config(), client)

    with pytest.raises(ModelGatewayUnavailable) as error:
        gateway.generate_structured(
            nova_request(
                document,
                purpose=ModelPurpose.TERRAFORM_GENERATION,
                prompt_version="terraform-nova2-contract-v67",
            ),
            document,
            GeneratedDeploymentProposal.model_json_schema(),
        )
    assert client.calls[0]["toolConfig"]["toolChoice"] == {
        "tool": {"name": "submit_terraform_proposal"}
    }
    assert error.value.structured_response_category == "tool_use_stop_reason_invalid"


@pytest.mark.parametrize(
    ("content", "stop_reason", "expected_category"),
    [
        ([{"text": "unused"}], "tool_use", "tool_use_count_invalid"),
        (
            [
                {"toolUse": {"name": "submit_terraform_proposal", "input": {}}},
                {"text": "extra"},
            ],
            "tool_use",
            "tool_use_content_blocks_invalid",
        ),
        (
            [{"toolUse": {"name": "unexpected_tool", "input": {}}}],
            "tool_use",
            "tool_use_name_invalid",
        ),
        (
            [{"toolUse": {"name": "submit_terraform_proposal", "input": []}}],
            "tool_use",
            "tool_use_input_invalid",
        ),
    ],
)
def test_terraform_tool_use_shape_failures_get_specific_safe_categories(
    content, stop_reason, expected_category
):
    class ToolShapeRuntime:
        def converse(self, **kwargs):
            return {
                "output": {"message": {"content": content}},
                "stopReason": stop_reason,
                "usage": {"inputTokens": 10, "outputTokens": 2},
                "metrics": {"latencyMs": 1},
                "ResponseMetadata": {"RequestId": "safe-shape-test"},
            }

    gateway = BedrockNovaGateway(nova_config(), ToolShapeRuntime())
    with pytest.raises(ModelGatewayUnavailable) as error:
        gateway.generate_structured(
            nova_request(
                {"task": "propose an API"},
                purpose=ModelPurpose.TERRAFORM_GENERATION,
                prompt_version="terraform-nova2-contract-v100",
            ),
            {"task": "propose an API"},
            GeneratedDeploymentProposal.model_json_schema(),
        )
    assert error.value.structured_response_category == expected_category


def test_nova_gateway_shares_request_timeout_across_json_repair_calls(monkeypatch):
    document = {"customer_request": "deploy"}
    clock = {"now": 10.0}
    configs = []
    calls = []

    def fake_monotonic():
        return clock["now"]

    class AdvancingRuntime:
        def converse(self, **kwargs):
            calls.append(kwargs)
            if len(calls) == 1:
                clock["now"] += 3
                response_text = "not-json"
            else:
                response_text = '{"workload_type":"api"}'
            return {
                "output": {"message": {"content": [{"text": response_text}]}},
                "stopReason": "end_turn",
                "usage": {"inputTokens": 10, "outputTokens": 5},
                "metrics": {"latencyMs": 3},
                "ResponseMetadata": {"RequestId": f"request-{len(calls)}"},
            }

    runtime = AdvancingRuntime()

    def fake_boto_client(service_name, *, region_name, config):
        assert service_name == "bedrock-runtime"
        assert region_name == "us-east-1"
        configs.append(config)
        return runtime

    monkeypatch.setattr("davdeploy.model_gateway.time.monotonic", fake_monotonic)
    monkeypatch.setattr("davdeploy.model_gateway.boto3.client", fake_boto_client)
    gateway = BedrockNovaGateway(nova_config())
    response = gateway.generate_structured(
        nova_request(document, timeout_seconds=10),
        document,
        {
            "type": "object",
            "properties": {"workload_type": {"type": "string"}},
            "required": ["workload_type"],
            "additionalProperties": False,
        },
    )

    assert response.output == {"workload_type": "api"}
    assert [config.connect_timeout + config.read_timeout for config in configs] == [10, 7]
    assert all(config.retries["total_max_attempts"] == 1 for config in configs)
    request_ids = [call["requestMetadata"]["request_id"] for call in calls]
    assert request_ids == [
        response.request.request_id,
        f"{response.request.request_id}:json-repair",
    ]
    assert [item.location for item in response.evidence] == [
        "bedrock-request:request-1",
        "bedrock-request:request-2",
    ]


def test_nova_gateway_timeout_failure_preserves_partial_safe_usage_evidence(monkeypatch):
    document = {"customer_request": "deploy"}
    clock = {"now": 10.0}
    call_count = 0

    class PartialFailureRuntime:
        def converse(self, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return {
                    "output": {"message": {"content": [{"text": "not-json"}]}},
                    "stopReason": "end_turn",
                    "usage": {"inputTokens": 17, "outputTokens": 6},
                    "metrics": {"latencyMs": 4},
                    "ResponseMetadata": {"RequestId": "first-request"},
                }
            raise ClientError(
                {"Error": {"Code": "ThrottlingException", "Message": "ignored"}},
                "Converse",
            )

    monkeypatch.setattr("davdeploy.model_gateway.time.monotonic", lambda: clock["now"])
    monkeypatch.setattr(
        "davdeploy.model_gateway.boto3.client",
        lambda service_name, *, region_name, config: PartialFailureRuntime(),
    )
    gateway = BedrockNovaGateway(nova_config())

    with pytest.raises(ModelGatewayUnavailable) as error:
        gateway.generate_structured(
            nova_request(document, timeout_seconds=10),
            document,
            {"type": "object", "properties": {}, "additionalProperties": False},
        )

    assert error.value.usage is not None
    assert error.value.usage.input_tokens == 17
    assert error.value.usage.output_tokens == 6
    assert error.value.usage.estimated_cost_usd is None
    assert error.value.usage.retry_count == 1
    assert len(error.value.evidence) == 1
    assert error.value.evidence[0].location == "bedrock-request:first-request"
    assert error.value.provider_error_category == "throttled_or_quota_limited"
    assert "ignored" not in str(error.value)


def test_nova_gateway_transport_timeout_marks_provider_outcome_uncertain():
    document = {"customer_request": "deploy"}

    class TimeoutRuntime:
        def converse(self, **_kwargs):
            raise ReadTimeoutError(endpoint_url="https://bedrock-runtime.example.test")

    gateway = BedrockNovaGateway(nova_config(), TimeoutRuntime())

    with pytest.raises(ModelGatewayUnavailable) as error:
        gateway.generate_structured(
            nova_request(document),
            document,
            {"type": "object", "properties": {}, "additionalProperties": False},
        )

    assert error.value.outcome_uncertain
    assert error.value.provider_error_category == "provider_timeout"


@pytest.mark.parametrize(
    ("provider_code", "expected_category"),
    [
        ("AccessDeniedException", "access_denied"),
        ("ThrottlingException", "throttled_or_quota_limited"),
        ("ServiceQuotaExceededException", "throttled_or_quota_limited"),
        ("ResourceNotFoundException", "model_unavailable"),
        ("ValidationException", "request_rejected"),
        ("ModelTimeoutException", "provider_timeout"),
        ("InternalServerException", "provider_service_error"),
        ("PrivateSecretLeak", "provider_error_unclassified"),
    ],
)
def test_provider_error_codes_map_to_fixed_safe_categories(provider_code, expected_category):
    error = ClientError(
        {"Error": {"Code": provider_code, "Message": "private provider detail"}},
        "Converse",
    )

    assert _safe_provider_error_category(error) == expected_category
    assert "private provider detail" not in expected_category
    assert "PrivateSecretLeak" not in expected_category


def test_model_gateway_unavailable_rejects_untrusted_provider_category():
    error = ModelGatewayUnavailable(
        "provider unavailable",
        provider_error_category=["provider_service_error"],
        structured_response_category=["usage_missing_or_invalid"],
    )

    assert error.provider_error_category is None
    assert error.structured_response_category is None


def test_nova_gateway_definite_pre_call_rejection_is_not_uncertain():
    document = {"customer_request": "deploy"}
    client = FakeBedrockRuntime()
    gateway = BedrockNovaGateway(nova_config(), client)

    with pytest.raises(ModelGatewayUnavailable) as error:
        gateway.generate_structured(
            nova_request(document, model="unconfigured-model"),
            document,
            {"type": "object", "properties": {}, "additionalProperties": False},
        )

    assert not error.value.outcome_uncertain
    assert client.calls == []


def test_nova_gateway_provider_4xx_rejection_is_not_uncertain():
    document = {"customer_request": "deploy"}

    class RejectedRuntime:
        def converse(self, **_kwargs):
            raise ClientError(
                {
                    "Error": {"Code": "ValidationException"},
                    "ResponseMetadata": {"HTTPStatusCode": 400},
                },
                "Converse",
            )

    gateway = BedrockNovaGateway(nova_config(), RejectedRuntime())

    with pytest.raises(ModelGatewayUnavailable) as error:
        gateway.generate_structured(
            nova_request(document),
            document,
            {"type": "object", "properties": {}, "additionalProperties": False},
        )

    assert not error.value.outcome_uncertain


def test_nova_gateway_provider_5xx_is_uncertain():
    document = {"customer_request": "deploy"}

    class FailedRuntime:
        def converse(self, **_kwargs):
            raise ClientError(
                {
                    "Error": {"Code": "InternalServerException"},
                    "ResponseMetadata": {"HTTPStatusCode": 503},
                },
                "Converse",
            )

    gateway = BedrockNovaGateway(nova_config(), FailedRuntime())

    with pytest.raises(ModelGatewayUnavailable) as error:
        gateway.generate_structured(
            nova_request(document),
            document,
            {"type": "object", "properties": {}, "additionalProperties": False},
        )

    assert error.value.outcome_uncertain


def test_nova_gateway_provider_408_timeout_is_uncertain():
    document = {"customer_request": "deploy"}

    class TimeoutRuntime:
        def converse(self, **_kwargs):
            raise ClientError(
                {
                    "Error": {"Code": "ModelTimeoutException"},
                    "ResponseMetadata": {"HTTPStatusCode": 408},
                },
                "Converse",
            )

    gateway = BedrockNovaGateway(nova_config(), TimeoutRuntime())

    with pytest.raises(ModelGatewayUnavailable) as error:
        gateway.generate_structured(
            nova_request(document),
            document,
            {"type": "object", "properties": {}, "additionalProperties": False},
        )

    assert error.value.outcome_uncertain


def test_nova_gateway_exhausted_json_repair_preserves_complete_cost_and_evidence():
    document = {"customer_request": "deploy"}
    client = FakeBedrockRuntime(output={})
    client.responses = iter(
        [
            {
                "output": {"message": {"content": [{"text": "invalid-one"}]}},
                "stopReason": "end_turn",
                "usage": {"inputTokens": 17, "outputTokens": 6},
                "metrics": {"latencyMs": 4},
                "ResponseMetadata": {"RequestId": "invalid-request-1"},
            },
            {
                "output": {"message": {"content": [{"text": "invalid-two"}]}},
                "stopReason": "end_turn",
                "usage": {"inputTokens": 19, "outputTokens": 7},
                "metrics": {"latencyMs": 5},
                "ResponseMetadata": {"RequestId": "invalid-request-2"},
            },
        ]
    )

    def sequence_converse(**kwargs):
        client.calls.append(kwargs)
        return next(client.responses)

    client.converse = sequence_converse
    config = nova_config(
        input_price_per_million_usd=1.0,
        output_price_per_million_usd=2.0,
        pricing_catalog_version="test-repair-catalog",
    )
    gateway = BedrockNovaGateway(config, client)

    with pytest.raises(ModelGatewayUnavailable) as error:
        gateway.generate_structured(
            nova_request(document),
            document,
            {"type": "object", "properties": {}, "additionalProperties": False},
        )

    assert error.value.usage.input_tokens == 36
    assert error.value.usage.output_tokens == 13
    assert error.value.usage.estimated_cost_usd == pytest.approx(0.000062)
    assert error.value.structured_response_category == "structured_json_invalid"
    # One provider JSON repair was made; the final malformed response was not
    # counted as another retry because there was no third call.
    assert error.value.usage.retry_count == 1
    assert len(error.value.evidence) == 2
    assert [item.location for item in error.value.evidence] == [
        "bedrock-request:invalid-request-1",
        "bedrock-request:invalid-request-2",
    ]


@pytest.mark.parametrize(
    ("raw", "expected_input_tokens", "expected_category"),
    [
        (["malformed-private-response"], 0, "response_envelope_invalid"),
        ({"usage": "malformed-private-usage"}, 0, "usage_missing_or_invalid"),
        (
            {
                "usage": {"inputTokens": -1, "outputTokens": 2},
                "metrics": {"latencyMs": 2},
                "ResponseMetadata": {"RequestId": "request"},
                "stopReason": "end_turn",
            },
            0,
            "usage_token_counts_invalid",
        ),
        (
            {
                "usage": {"inputTokens": 7, "outputTokens": 3},
                "metrics": ["malformed-private-metrics"],
                "ResponseMetadata": {"RequestId": "request"},
                "stopReason": "end_turn",
            },
            7,
            "response_metrics_invalid",
        ),
        (
            {
                "usage": {"inputTokens": 7, "outputTokens": 3},
                "metrics": {"latencyMs": "malformed-private-latency"},
                "ResponseMetadata": {"RequestId": "request"},
                "stopReason": "end_turn",
            },
            7,
            "response_metadata_fields_invalid",
        ),
        (
            {
                "usage": {"inputTokens": 7, "outputTokens": 3},
                "metrics": {"latencyMs": 2},
                "ResponseMetadata": ["malformed-private-metadata"],
                "stopReason": "end_turn",
            },
            7,
            "response_metadata_invalid",
        ),
    ],
)
def test_nova_gateway_rejects_malformed_provider_shapes_with_unknown_cost(
    raw, expected_input_tokens, expected_category
):
    class MalformedRuntime:
        def converse(self, **kwargs):
            del kwargs
            return raw

    document = {"customer_request": "deploy"}
    gateway = BedrockNovaGateway(nova_config(), MalformedRuntime())

    with pytest.raises(ModelGatewayUnavailable) as error:
        gateway.generate_structured(
            nova_request(document),
            document,
            {"type": "object", "properties": {}, "additionalProperties": False},
        )

    assert "malformed structured response" in str(error.value)
    assert "malformed-private" not in str(error.value)
    assert error.value.usage.input_tokens == expected_input_tokens
    assert error.value.usage.estimated_cost_usd is None
    assert error.value.attempt_count == 1
    assert error.value.failure_code == "structured_response_invalid"
    assert error.value.structured_response_category == expected_category


def test_nova_gateway_accepts_only_plain_or_exact_fenced_json_objects():
    assert decode_structured_json('{"ok":true}') == {"ok": True}
    assert decode_structured_json('```json\n{"ok":true}\n```') == {"ok": True}
    with pytest.raises(json.JSONDecodeError):
        decode_structured_json('Here is the result:\n```json\n{"ok":true}\n```')
    with pytest.raises(TypeError, match="JSON object"):
        decode_structured_json('["not-an-object"]')


def test_nova_gateway_rejects_digest_mismatch_and_incomplete_output():
    document = {"customer_request": "deploy"}
    gateway = BedrockNovaGateway(nova_config(), FakeBedrockRuntime(stop_reason="max_tokens"))
    with pytest.raises(ModelGatewayUnavailable, match="digest"):
        gateway.generate_structured(
            nova_request(document, input_digest="b" * 64),
            document,
            {"type": "object", "properties": {}, "additionalProperties": False},
        )
    with pytest.raises(ModelGatewayUnavailable, match="incomplete") as error:
        gateway.generate_structured(
            nova_request(document),
            document,
            {"type": "object", "properties": {}, "additionalProperties": False},
        )
    assert error.value.structured_response_category == "stop_reason_incomplete"


def test_nova_gateway_classifies_invalid_content_blocks():
    class InvalidContentRuntime:
        def converse(self, **_kwargs):
            return {
                "output": {"message": {"content": "malformed-private-content"}},
                "stopReason": "end_turn",
                "usage": {"inputTokens": 3, "outputTokens": 2},
                "metrics": {"latencyMs": 1},
                "ResponseMetadata": {"RequestId": "invalid-content-request"},
            }

    document = {"customer_request": "deploy"}
    gateway = BedrockNovaGateway(nova_config(), InvalidContentRuntime())
    with pytest.raises(ModelGatewayUnavailable) as error:
        gateway.generate_structured(
            nova_request(document),
            document,
            {"type": "object", "properties": {}, "additionalProperties": False},
        )

    assert error.value.structured_response_category == "content_blocks_invalid"
    assert "malformed-private-content" not in str(error.value)


def test_model_policy_rejects_unapproved_tenant_data_policy():
    document = {"customer_request": "deploy"}
    request = nova_request(document, data_policy="provider-training-allowed")
    with pytest.raises(ModelGatewayUnavailable, match="data policy"):
        ModelCallPolicy(
            allowed_providers=frozenset({"bedrock"}),
            allowed_data_policies=frozenset({"bedrock-no-training"}),
        ).validate(request)


def test_explicit_fallback_preserves_fixture_identity():
    document = {"customer_request": "deploy"}
    primary = BedrockNovaGateway(nova_config(), FakeBedrockRuntime(stop_reason="max_tokens"))
    gateway = FallbackModelGateway(primary, DeterministicModelGateway())
    response = gateway.generate_structured(
        nova_request(document),
        document,
        {"type": "object", "properties": {}, "additionalProperties": False},
    )
    assert response.request.provider == "fixture"
    assert response.request.model == "deterministic-fixture"
    assert response.evidence[0].kind.value == "fixture"


def test_configured_gateway_accepts_legacy_bedrock_nova_provider(monkeypatch):
    monkeypatch.setenv("DAVDEPLOY_MODEL_PROVIDER", "bedrock-nova")
    configured_model_gateway.cache_clear()
    try:
        assert isinstance(configured_model_gateway(), BedrockNovaGateway)
    finally:
        configured_model_gateway.cache_clear()
