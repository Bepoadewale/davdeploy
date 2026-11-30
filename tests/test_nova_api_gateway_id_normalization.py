from __future__ import annotations

from copy import deepcopy

import pytest
from davdeploy.generated_deployment_contract import GeneratedDeploymentProposal
from davdeploy.generated_provider_validation import validate_generated_proposal
from davdeploy.nova_contract_generation import normalize_api_gateway_id_reference
from pydantic import ValidationError


def proposal(
    *,
    target_type: str = "aws_apigatewayv2_api",
    consumer_type: str = "aws_apigatewayv2_integration",
    argument_name: str = "api_id",
    output_name: str = "model_api_id",
    value_type: str = "resource_name",
    outputs: list[dict[str, object]] | None = None,
):
    return {
        "contract_version": "1.1",
        "source_revision": "revision-123",
        "context_digest": "0" * 64,
        "resources": [
            {
                "resource_id": "api",
                "resource_type": target_type,
                "name": "customer_api",
                "arguments": {"name": "customer-api", "protocol_type": "HTTP"},
                "outputs": outputs
                if outputs is not None
                else [
                    {"name": "execution_arn", "value_type": "aws_arn"},
                    {"name": "api_endpoint", "value_type": "https_url"},
                ],
                "rationale": "Provides the declared HTTP API.",
            },
            {
                "resource_id": "api-consumer",
                "resource_type": consumer_type,
                "name": "api_integration",
                "arguments": {
                    argument_name: {
                        "kind": "resource_reference",
                        "resource_id": "api",
                        "output_name": output_name,
                        "value_type": value_type,
                    }
                },
                "rationale": "Uses the declared API resource.",
            },
        ],
        "requirements": {"region": "us-east-1"},
    }


def test_api_id_reference_adds_only_the_computed_resource_name_output():
    original = proposal()

    normalized = normalize_api_gateway_id_reference(original)

    assert normalized is not original
    assert normalized["resources"][0]["outputs"] == [
        {"name": "execution_arn", "value_type": "aws_arn"},
        {"name": "api_endpoint", "value_type": "https_url"},
        {"name": "id", "value_type": "resource_name"},
    ]
    assert normalized["resources"][1]["arguments"]["api_id"] == {
        "kind": "resource_reference",
        "resource_id": "api",
        "output_name": "id",
        "value_type": "resource_name",
    }
    assert original["resources"][0]["outputs"] == [
        {"name": "execution_arn", "value_type": "aws_arn"},
        {"name": "api_endpoint", "value_type": "https_url"},
    ]
    assert original["resources"][1]["arguments"]["api_id"]["output_name"] == (
        "model_api_id"
    )
    validated = GeneratedDeploymentProposal.model_validate(normalized)
    validate_generated_proposal(
        validated,
        {
            "format_version": "1.0",
            "provider_schemas": {
                "registry.terraform.io/hashicorp/aws": {
                    "provider": {"version": 0},
                    "resource_schemas": {
                        "aws_apigatewayv2_api": {
                            "block": {
                                "attributes": {
                                    "name": {"type": "string", "required": True},
                                    "protocol_type": {"type": "string", "required": True},
                                    "id": {
                                        "type": "string",
                                        "computed": True,
                                        "sensitive": False,
                                    },
                                    "execution_arn": {
                                        "type": "string",
                                        "computed": True,
                                        "sensitive": False,
                                    },
                                    "api_endpoint": {
                                        "type": "string",
                                        "computed": True,
                                        "sensitive": False,
                                    },
                                },
                                "block_types": {},
                            }
                        },
                        "aws_apigatewayv2_integration": {
                            "block": {
                                "attributes": {"api_id": {"type": "string", "required": True}},
                                "block_types": {},
                            }
                        },
                    },
                }
            },
        },
    )


def test_declared_api_id_output_is_reused_without_duplication():
    original = proposal(
        outputs=[
            {"name": "id", "value_type": "resource_name"},
            {"name": "api_endpoint", "value_type": "https_url"},
        ]
    )

    normalized = normalize_api_gateway_id_reference(original)

    assert normalized["resources"][0]["outputs"] == original["resources"][0]["outputs"]
    assert normalized["resources"][1]["arguments"]["api_id"]["output_name"] == "id"
    GeneratedDeploymentProposal.model_validate(normalized)


@pytest.mark.parametrize(
    "source",
    [
        proposal(value_type="aws_arn"),
        proposal(target_type="aws_s3_bucket"),
        proposal(consumer_type="aws_lambda_function"),
        proposal(argument_name="integration_uri"),
        proposal(outputs=[{"name": "id", "value_type": "https_url"}]),
    ],
)
def test_unsupported_or_mismatched_shapes_are_left_unchanged(source):
    original = deepcopy(source)

    assert normalize_api_gateway_id_reference(source) is source
    assert source == original
    with pytest.raises(ValidationError):
        GeneratedDeploymentProposal.model_validate(source)


def test_ambiguous_resource_ids_and_malformed_outputs_are_not_normalized():
    duplicate_ids = proposal()
    duplicate_ids["resources"][1]["resource_id"] = "api"
    malformed_outputs = proposal(outputs=[{"name": [], "value_type": "resource_name"}])

    for source in (duplicate_ids, malformed_outputs):
        before = deepcopy(source)
        assert normalize_api_gateway_id_reference(source) is source
        assert source == before
