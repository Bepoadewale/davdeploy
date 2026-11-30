from __future__ import annotations

from copy import deepcopy

import pytest
from davdeploy.nova_contract_generation import normalize_api_gateway_integration_target


def reference(resource_id: str, output_name: str = "integration_id", **extra: str) -> dict[str, str]:
    return {
        "kind": "resource_reference",
        "resource_id": resource_id,
        "output_name": output_name,
        "value_type": "resource_name",
        **extra,
    }


def output(*, target_type: str = "aws_apigatewayv2_integration", outputs=None, target=None) -> dict:
    return {
        "resources": [
            {
                "resource_id": "api",
                "resource_type": "aws_apigatewayv2_api",
                "name": "api",
                "arguments": {},
                "outputs": [{"name": "id", "value_type": "resource_name"}],
                "rationale": "Exposes the HTTP API.",
            },
            {
                "resource_id": "integration",
                "resource_type": target_type,
                "name": "integration",
                "arguments": {},
                "outputs": outputs if outputs is not None else [],
                "rationale": "Connects the API to its application.",
            },
            {
                "resource_id": "route",
                "resource_type": "aws_apigatewayv2_route",
                "name": "route",
                "arguments": {
                    "target": target if target is not None else reference("integration"),
                    "route_key": "GET /health",
                },
                "rationale": "Routes the health request.",
            },
        ]
    }


def test_route_target_is_normalized_to_the_provider_computed_integration_id():
    generated = output()
    original = deepcopy(generated)

    normalized = normalize_api_gateway_integration_target(generated)

    assert normalized is not generated
    integration = normalized["resources"][1]
    assert integration["outputs"] == [{"name": "id", "value_type": "resource_name"}]
    assert normalized["resources"][2]["arguments"]["target"] == reference(
        "integration", "id"
    )
    assert normalized["resources"][2]["arguments"]["route_key"] == "GET /health"
    assert generated == original


def test_existing_id_output_is_reused_and_custom_route_output_is_retargeted():
    generated = output(
        outputs=[{"name": "id", "value_type": "resource_name"}],
        target=reference("integration", "provider_integration_id"),
    )

    normalized = normalize_api_gateway_integration_target(generated)

    assert normalized["resources"][1]["outputs"] == [
        {"name": "id", "value_type": "resource_name"}
    ]
    assert normalized["resources"][2]["arguments"]["target"] == reference(
        "integration", "id"
    )


@pytest.mark.parametrize(
    "generated",
    [
        output(target_type="aws_lambda_function"),
        output(target=reference("integration", extra="untrusted")),
        output(
            outputs=[{"name": "id", "value_type": "aws_arn"}],
        ),
        output(
            outputs=[{"name": "id", "value_type": "resource_name", "sensitive": True}],
        ),
        output(target="integrations/arbitrary-id"),
    ],
    ids=["wrong-target-type", "extra-reference-field", "wrong-id-type", "sensitive-id", "literal-target"],
)
def test_unsupported_or_conflicting_route_target_is_left_unchanged(generated: dict):
    original = deepcopy(generated)

    assert normalize_api_gateway_integration_target(generated) is generated
    assert generated == original


def test_duplicate_resource_ids_fail_closed():
    generated = output()
    generated["resources"].append(deepcopy(generated["resources"][1]))

    assert normalize_api_gateway_integration_target(generated) is generated
