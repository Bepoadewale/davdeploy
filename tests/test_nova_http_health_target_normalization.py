from __future__ import annotations

from copy import deepcopy

import pytest
from davdeploy.nova_contract_generation import normalize_lambda_http_response_target


def ref(resource_id: str, output_name: str, value_type: str) -> dict[str, str]:
    return {
        "kind": "resource_reference",
        "resource_id": resource_id,
        "output_name": output_name,
        "value_type": value_type,
    }


def resource(
    resource_id: str,
    resource_type: str,
    *,
    arguments: dict | None = None,
    outputs: list | None = None,
) -> dict:
    return {
        "resource_id": resource_id,
        "resource_type": resource_type,
        "name": resource_id.replace("-", "_"),
        "arguments": arguments or {},
        "outputs": outputs or [],
        "rationale": "Declared application component.",
    }


def api_graph(*, route_key: str = "GET /health", add_second_stage: bool = False) -> dict:
    api = resource(
        "api",
        "aws_apigatewayv2_api",
        outputs=[{"name": "id", "value_type": "resource_name"}],
    )
    function = resource(
        "function",
        "aws_lambda_function",
        outputs=[{"name": "arn", "value_type": "aws_arn"}],
    )
    integration = resource(
        "integration",
        "aws_apigatewayv2_integration",
        arguments={
            "api_id": ref("api", "id", "resource_name"),
            "integration_uri": ref("function", "arn", "aws_arn"),
        },
        outputs=[{"name": "integration_id", "value_type": "resource_name"}],
    )
    route = resource(
        "route",
        "aws_apigatewayv2_route",
        arguments={
            "api_id": ref("api", "id", "resource_name"),
            "route_key": route_key,
            "target": ref("integration", "integration_id", "resource_name"),
        },
    )
    stage = resource(
        "stage",
        "aws_apigatewayv2_stage",
        arguments={"api_id": ref("api", "id", "resource_name")},
    )
    resources = [api, function, integration, route, stage]
    if add_second_stage:
        resources.append(
            resource(
                "stage-2",
                "aws_apigatewayv2_stage",
                arguments={"api_id": ref("api", "id", "resource_name")},
            )
        )
    return {
        "resources": resources,
        "health_assertions": [
            {
                "kind": "http_response",
                "target_resource_id": "function",
                "path": "/health",
                "method": "GET",
                "expected_status_code": 200,
                "description": "HTTP health responds successfully.",
            }
        ],
    }


def test_direct_lambda_http_target_changes_only_to_the_unique_matching_stage():
    output = api_graph()
    original = deepcopy(output)

    normalized = normalize_lambda_http_response_target(output)

    assert normalized is not output
    assert normalized["health_assertions"][0]["target_resource_id"] == "stage"
    assert normalized["resources"] == original["resources"]
    assert normalized["health_assertions"][0] == {
        **original["health_assertions"][0],
        "target_resource_id": "stage",
    }
    assert output == original


@pytest.mark.parametrize(
    "output",
    [
        api_graph(route_key="GET /other"),
        api_graph(add_second_stage=True),
    ],
    ids=["route-path-mismatch", "ambiguous-stages"],
)
def test_mismatched_or_ambiguous_graph_is_left_unchanged(output: dict):
    original = deepcopy(output)

    assert normalize_lambda_http_response_target(output) is output
    assert output == original


def test_route_to_another_lambda_is_not_used_as_health_target():
    output = api_graph()
    output["resources"][2]["arguments"]["integration_uri"] = ref(
        "other-function", "arn", "aws_arn"
    )
    output["resources"].insert(
        2,
        resource(
            "other-function",
            "aws_lambda_function",
            outputs=[{"name": "arn", "value_type": "aws_arn"}],
        ),
    )

    assert normalize_lambda_http_response_target(output) is output
    assert output["health_assertions"][0]["target_resource_id"] == "function"


def test_graph_without_a_declared_stage_fails_closed():
    output = api_graph()
    output["resources"] = [
        item for item in output["resources"] if item["resource_type"] != "aws_apigatewayv2_stage"
    ]

    assert normalize_lambda_http_response_target(output) is output
    assert output["health_assertions"][0]["target_resource_id"] == "function"


def test_any_route_is_not_used_when_explicit_method_route_targets_another_lambda():
    output = api_graph(route_key="ANY /health")
    output["resources"].extend(
        [
            resource(
                "other-function",
                "aws_lambda_function",
                outputs=[{"name": "arn", "value_type": "aws_arn"}],
            ),
            resource(
                "other-integration",
                "aws_apigatewayv2_integration",
                arguments={
                    "api_id": ref("api", "id", "resource_name"),
                    "integration_uri": ref("other-function", "arn", "aws_arn"),
                },
                outputs=[{"name": "integration_id", "value_type": "resource_name"}],
            ),
            resource(
                "explicit-route",
                "aws_apigatewayv2_route",
                arguments={
                    "api_id": ref("api", "id", "resource_name"),
                    "route_key": "GET /health",
                    "target": ref("other-integration", "integration_id", "resource_name"),
                },
            ),
        ]
    )

    assert normalize_lambda_http_response_target(output) is output
    assert output["health_assertions"][0]["target_resource_id"] == "function"


def test_untyped_or_undeclared_graph_edge_fails_closed():
    output = api_graph()
    output["resources"][2]["arguments"]["integration_uri"]["value_type"] = "resource_name"

    assert normalize_lambda_http_response_target(output) is output


def test_duplicate_resource_ids_fail_closed():
    output = api_graph()
    output["resources"].append(deepcopy(output["resources"][-1]))

    assert normalize_lambda_http_response_target(output) is output
