from __future__ import annotations

import re

import pytest
from davdeploy.nova_contract_generation import normalize_generated_resource_names

NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,62}$")


def resource(resource_id: str, name: str, *, resource_type: str = "aws_lambda_function"):
    return {
        "resource_id": resource_id,
        "resource_type": resource_type,
        "name": name,
        "arguments": {
            "environment": {
                "kind": "resource_reference",
                "resource_id": "db-primary",
                "output_name": "endpoint",
                "value_type": "resource_name",
            }
        },
        "depends_on": ["db-primary"],
        "outputs": [{"name": "arn", "value_type": "aws_arn"}],
    }


def test_safe_case_and_hyphen_spelling_is_normalized_without_rewriting_graph_ids():
    original = {
        "resources": [
            resource("api-main", "API-Gateway-V2"),
            resource("db-primary", "PrimaryDatabase", resource_type="aws_db_instance"),
        ],
        "health_assertions": [{"target_resource_id": "api-main"}],
        "cost_assumptions": [{"resource_id": "db-primary"}],
    }

    normalized = normalize_generated_resource_names(original)

    assert normalized is not original
    assert normalized["resources"][0]["name"] == "api_gateway_v2"
    assert normalized["resources"][1]["name"] == "primarydatabase"
    assert normalized["resources"][0]["resource_id"] == "api-main"
    assert normalized["resources"][0]["arguments"] == original["resources"][0]["arguments"]
    assert normalized["resources"][0]["depends_on"] == ["db-primary"]
    assert normalized["resources"][0]["outputs"] == original["resources"][0]["outputs"]
    assert normalized["health_assertions"] == original["health_assertions"]
    assert normalized["cost_assumptions"] == original["cost_assumptions"]
    assert all(NAME_PATTERN.fullmatch(item["name"]) for item in normalized["resources"])
    assert original["resources"][0]["name"] == "API-Gateway-V2"


def test_valid_unique_name_is_returned_unchanged():
    output = {"resources": [resource("api-main", "api_main")]}

    assert normalize_generated_resource_names(output) is output


def test_name_collisions_get_stable_unique_suffixes_independent_of_order():
    first = resource("api-one", "API-Server")
    second = resource("api-two", "api-server")

    forward = normalize_generated_resource_names({"resources": [first, second]})
    reverse = normalize_generated_resource_names({"resources": [second, first]})
    forward_names = {item["resource_id"]: item["name"] for item in forward["resources"]}
    reverse_names = {item["resource_id"]: item["name"] for item in reverse["resources"]}

    assert forward_names == reverse_names
    assert len(set(forward_names.values())) == 2
    assert all(NAME_PATTERN.fullmatch(name) for name in forward_names.values())
    assert forward_names["api-one"] == "api_server"
    assert forward_names["api-two"].startswith("api_server_")


def test_repaired_name_collision_with_existing_valid_name_is_suffixed():
    output = normalize_generated_resource_names(
        {"resources": [resource("api-one", "API-Server"), resource("api-two", "api_server")]}
    )
    names = {item["resource_id"]: item["name"] for item in output["resources"]}

    assert names["api-two"] == "api_server"
    assert names["api-one"].startswith("api_server_")
    assert all(NAME_PATTERN.fullmatch(name) for name in names.values())


@pytest.mark.parametrize(
    "name",
    ["api-secret", "api-password", "api name", "api.name", "api-123456789012", "api!"]
)
def test_sensitive_or_ambiguous_names_are_replaced_with_validated_resource_id(name: str):
    output = {"resources": [resource("api-main", name)]}

    normalized = normalize_generated_resource_names(output)

    assert normalized["resources"][0]["name"] == "api_main"
    assert NAME_PATTERN.fullmatch(normalized["resources"][0]["name"])
    assert output["resources"][0]["name"] == name


def test_duplicate_resource_ids_fail_closed():
    output = {
        "resources": [
            resource("api-main", "API-Main"),
            resource("api-main", "API-Worker"),
        ]
    }

    assert normalize_generated_resource_names(output) is output


def test_long_safe_source_name_is_bounded_to_terraform_limit():
    output = normalize_generated_resource_names(
        {"resources": [resource("api-main", "A" + "x" * 90)]}
    )

    name = output["resources"][0]["name"]
    assert len(name) == 63
    assert NAME_PATTERN.fullmatch(name)
