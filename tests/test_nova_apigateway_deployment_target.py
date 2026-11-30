from __future__ import annotations

from copy import deepcopy

import pytest
from davdeploy.nova_contract_generation import normalize_api_gateway_stage_deployment_reference


def reference(resource_id: str, output_name: str = "deployment_id", **extra: str) -> dict[str, str]:
    return {
        "kind": "resource_reference",
        "resource_id": resource_id,
        "output_name": output_name,
        "value_type": "resource_name",
        **extra,
    }


def output(*, target_type: str = "aws_apigatewayv2_deployment", outputs=None, target=None) -> dict:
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
                "resource_id": "deployment",
                "resource_type": target_type,
                "name": "deployment",
                "arguments": {},
                "outputs": outputs if outputs is not None else [],
                "rationale": "Publishes the API configuration.",
            },
            {
                "resource_id": "stage",
                "resource_type": "aws_apigatewayv2_stage",
                "name": "stage",
                "arguments": {
                    "deployment_id": target if target is not None else reference("deployment"),
                    "name": "production",
                    "auto_deploy": False,
                },
                "rationale": "Publishes the API stage.",
            },
        ]
    }


def test_stage_deployment_reference_is_normalized_to_provider_computed_id():
    generated = output()
    original = deepcopy(generated)

    normalized = normalize_api_gateway_stage_deployment_reference(generated)

    assert normalized is not generated
    assert normalized["resources"][1]["outputs"] == [
        {"name": "id", "value_type": "resource_name"}
    ]
    assert normalized["resources"][2]["arguments"]["deployment_id"] == reference(
        "deployment", "id"
    )
    assert generated == original


def test_existing_id_output_is_reused_and_custom_stage_output_is_retargeted():
    generated = output(
        outputs=[{"name": "id", "value_type": "resource_name"}],
        target=reference("deployment", "published_id"),
    )

    normalized = normalize_api_gateway_stage_deployment_reference(generated)

    assert normalized["resources"][1]["outputs"] == [
        {"name": "id", "value_type": "resource_name"}
    ]
    assert normalized["resources"][2]["arguments"]["deployment_id"] == reference(
        "deployment", "id"
    )


@pytest.mark.parametrize(
    "generated",
    [
        output(target_type="aws_apigatewayv2_api"),
        output(target=reference("deployment", extra="untrusted")),
        output(target={"kind": "resource_reference", "resource_id": "deployment", "output_name": "id", "value_type": "aws_arn"}),
        output(outputs=[{"name": "id", "value_type": "aws_arn"}]),
        output(outputs=[{"name": "id", "value_type": "resource_name", "sensitive": True}]),
        output(target="deployment-123"),
    ],
    ids=["wrong-target-type", "extra-reference-field", "wrong-reference-type", "wrong-id-type", "sensitive-id", "literal-target"],
)
def test_unsupported_or_conflicting_stage_deployment_reference_is_left_unchanged(generated: dict):
    original = deepcopy(generated)

    assert normalize_api_gateway_stage_deployment_reference(generated) is generated
    assert generated == original


def test_duplicate_resource_ids_fail_closed():
    generated = output()
    generated["resources"].append(deepcopy(generated["resources"][1]))

    assert normalize_api_gateway_stage_deployment_reference(generated) is generated


def test_malformed_reference_id_with_valid_peer_does_not_crash_normalization():
    generated = output()
    malformed_stage = deepcopy(generated["resources"][2])
    malformed_stage["resource_id"] = "stage2"
    malformed_stage["arguments"]["deployment_id"] = reference("deployment")
    generated["resources"].append(malformed_stage)
    generated["resources"][3]["arguments"]["deployment_id"]["resource_id"] = [
        "deployment"
    ]
    original = deepcopy(generated)

    normalized = normalize_api_gateway_stage_deployment_reference(generated)

    assert normalized is not generated
    assert normalized["resources"][2]["arguments"]["deployment_id"] == reference(
        "deployment", "id"
    )
    assert normalized["resources"][3]["arguments"]["deployment_id"] == original[
        "resources"
    ][3]["arguments"]["deployment_id"]
