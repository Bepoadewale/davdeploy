from __future__ import annotations

import pytest
from davdeploy.generated_plan_ownership import (
    PlanOwnershipError,
    PlanOwnershipScope,
    UntaggedResourceOwnershipRecord,
    _untagged_relationship_is_bound,
    inject_trusted_ownership_tags,
)


def scope(**overrides):
    values = {
        "organization_id": "org-internal-id",
        "workspace_id": "workspace-internal-id",
        "project_id": "project-internal-id",
        "environment_id": "production",
        "plan_id": "plan-internal-id",
        "revision_id": "revision-internal-id",
    }
    values.update(overrides)
    return PlanOwnershipScope(**values)


def provider_schema(*, tags_attribute=True):
    attributes = {
        "bucket": {"type": "string", "required": True},
    }
    if tags_attribute:
        attributes["tags"] = {"type": ["map", "string"], "optional": True}
    return {
        "provider_schemas": {
            "registry.terraform.io/hashicorp/aws": {
                "resource_schemas": {
                    "aws_s3_bucket": {"block": {"attributes": attributes}}
                }
            }
        }
    }


def configuration(tags=None):
    return {
        "resource": {
            "aws_s3_bucket": {
                "uploads": {
                    "bucket": "example-uploads",
                    "tags": tags or {"Purpose": "customer-uploads"},
                }
            },
            "terraform_data": {"account_guard": {"input": "trusted"}},
        }
    }


def test_ownership_tags_are_server_derived_and_custom_tags_are_preserved():
    generated = configuration()
    trusted = scope()

    inject_trusted_ownership_tags(generated, provider_schema(), trusted)

    tags = generated["resource"]["aws_s3_bucket"]["uploads"]["tags"]
    assert tags["Purpose"] == "customer-uploads"
    assert {key: tags[key] for key in trusted.tags()} == trusted.tags()
    assert tags["DavDeployWorkspace"] != trusted.workspace_id


def test_reserved_ownership_tags_are_discarded_and_trusted_values_are_applied():
    trusted = scope()
    generated = configuration(
        {
            "davdeployworkspace": "spoofed-lowercase",
            "DaVDeployOrganization": "spoofed-mixed-case",
            "Purpose": "customer-uploads",
        }
    )

    inject_trusted_ownership_tags(generated, provider_schema(), trusted)

    tags = generated["resource"]["aws_s3_bucket"]["uploads"]["tags"]
    assert tags["Purpose"] == "customer-uploads"
    assert {key: tags[key] for key in trusted.tags()} == trusted.tags()
    assert "davdeployworkspace" not in tags
    assert "DaVDeployOrganization" not in tags


def test_resource_without_writable_tag_schema_is_rejected():
    generated = configuration()

    with pytest.raises(PlanOwnershipError, match="no supported ownership mechanism"):
        inject_trusted_ownership_tags(
            generated,
            provider_schema(tags_attribute=False),
            scope(),
        )


def untaggable_route_schema():
    return {
        "provider_schemas": {
            "registry.terraform.io/hashicorp/aws": {
                "resource_schemas": {
                    "aws_apigatewayv2_route": {
                        "block": {
                            "attributes": {
                                "api_id": {"type": "string", "required": True},
                                "route_key": {"type": "string", "required": True},
                            }
                        }
                    }
                }
            }
        }
    }


def untaggable_route_configuration():
    return {
        "resource": {
            "aws_apigatewayv2_route": {
                "application": {"api_id": "api-123", "route_key": "GET /items"}
            }
        }
    }


def test_untaggable_api_route_requires_remote_state_and_records_exact_address():
    generated = untaggable_route_configuration()
    state_id = "12345678-1234-4234-8234-123456789012"

    records = inject_trusted_ownership_tags(
        generated,
        untaggable_route_schema(),
        scope(),
        remote_state_id=state_id,
        remote_state_scope_sha256="c" * 64,
        expected_remote_state_scope_sha256="c" * 64,
    )

    assert records == (
        UntaggedResourceOwnershipRecord(
            address="aws_apigatewayv2_route.application",
            resource_type="aws_apigatewayv2_route",
        ),
    )
    assert "tags" not in generated["resource"]["aws_apigatewayv2_route"]["application"]


def test_untaggable_api_route_fails_without_remote_state_or_on_scope_mismatch():
    for state_args in (
        {},
        {
            "remote_state_id": "12345678-1234-4234-8234-123456789012",
            "remote_state_scope_sha256": "c" * 64,
            "expected_remote_state_scope_sha256": "d" * 64,
        },
    ):
        with pytest.raises(PlanOwnershipError, match="no safely writable ownership tags or verified remote state"):
            inject_trusted_ownership_tags(
                untaggable_route_configuration(),
                untaggable_route_schema(),
                scope(),
                **state_args,
            )


def test_unsupported_untaggable_resource_stays_denied_even_with_state():
    with pytest.raises(PlanOwnershipError, match="no supported ownership mechanism"):
        inject_trusted_ownership_tags(
            configuration(),
            provider_schema(tags_attribute=False),
            scope(),
            remote_state_id="12345678-1234-4234-8234-123456789012",
            remote_state_scope_sha256="c" * 64,
            expected_remote_state_scope_sha256="c" * 64,
        )


@pytest.mark.parametrize(
    "resource_type",
    ["aws_instance", "aws_autoscaling_group", "aws_ecs_service", "aws_lambda_function"],
)
def test_resources_with_unverified_child_tag_propagation_are_rejected(resource_type):
    generated = {
        "resource": {
            resource_type: {"primary": {"tags": {"Purpose": "application"}}}
        }
    }

    with pytest.raises(PlanOwnershipError, match="child resources without verified ownership tags"):
        inject_trusted_ownership_tags(generated, provider_schema(), scope())


def test_lambda_child_logs_require_explicit_matching_owned_group_and_dependency():
    schema = provider_schema()
    schemas = schema["provider_schemas"]["registry.terraform.io/hashicorp/aws"]["resource_schemas"]
    for kind in ("aws_lambda_function", "aws_cloudwatch_log_group"):
        schemas[kind] = {"block": {"attributes": {"tags": {"type": ["map", "string"], "optional": True}}}}
    function = {"function_name": "app-api", "publish": False,
                "logging_config": [{"log_format": "Text", "log_group": "/aws/lambda/app-api"}],
                "depends_on": ["aws_cloudwatch_log_group.runtime"]}
    group = {"name": "/aws/lambda/app-api", "retention_in_days": 30}
    generated = {"resource": {"aws_lambda_function": {"app": function}, "aws_cloudwatch_log_group": {"runtime": group}}}
    inject_trusted_ownership_tags(generated, schema, scope())
    assert function["tags"] == scope().tags()
    assert group["tags"] == scope().tags()
    for key, value in (("publish", True), ("depends_on", []), ("vpc_config", [{"subnet_ids": ["subnet-1"]}])):
        changed = {**function, key: value}
        invalid = {"resource": {"aws_lambda_function": {"app": changed}, "aws_cloudwatch_log_group": {"runtime": group}}}
        with pytest.raises(PlanOwnershipError, match="child resources"):
            inject_trusted_ownership_tags(invalid, schema, scope())


def test_untagged_relationships_require_exact_same_plan_parents():
    resources = {"aws_s3_bucket": {"uploads": {}},
                 "aws_iam_role": {"runtime": {"name": "app-role"}},
                 "aws_lambda_function": {"api": {"function_name": "app-api"}},
                 "aws_apigatewayv2_api": {"http": {}}}
    cases = [
        ("aws_s3_bucket_versioning", {"bucket": "${aws_s3_bucket.uploads.id}"}, "bucket", "other-bucket"),
        ("aws_iam_role_policy", {"role": "app-role", "depends_on": ["aws_iam_role.runtime"]}, "role", "other-role"),
        ("aws_apigatewayv2_integration", {"api_id": "${aws_apigatewayv2_api.http.id}",
            "integration_uri": "${aws_lambda_function.api.invoke_arn}"}, "api_id", "${aws_apigatewayv2_api.other.id}"),
        ("aws_lambda_permission", {"principal": "apigateway.amazonaws.com", "action": "lambda:InvokeFunction",
            "function_name": "app-api", "depends_on": ["aws_lambda_function.api"],
            "source_arn": "${aws_apigatewayv2_api.http.execution_arn}/*/*"}, "source_arn", "*"),
    ]
    for kind, arguments, field, invalid in cases:
        assert _untagged_relationship_is_bound(resources, kind, arguments)
        assert not _untagged_relationship_is_bound(resources, kind, {**arguments, field: invalid})


def test_lambda_permission_accepts_only_exact_same_plan_function_name_reference():
    resources = {
        "aws_lambda_function": {"api": {"function_name": "app-api"}},
        "aws_apigatewayv2_api": {"http": {}},
    }
    permission = {
        "principal": "apigateway.amazonaws.com",
        "action": "lambda:InvokeFunction",
        "function_name": "${aws_lambda_function.api.function_name}",
        "depends_on": ["aws_lambda_function.api"],
        "source_arn": "${aws_apigatewayv2_api.http.execution_arn}/*/*",
    }

    assert _untagged_relationship_is_bound(resources, "aws_lambda_permission", permission)
    assert not _untagged_relationship_is_bound(
        resources,
        "aws_lambda_permission",
        {**permission, "function_name": "${aws_lambda_function.other.function_name}"},
    )
    assert not _untagged_relationship_is_bound(
        resources,
        "aws_lambda_permission",
        {**permission, "depends_on": ["aws_lambda_function.other"]},
    )


@pytest.mark.parametrize(
    "field, value",
    [
        ("organization_id", " "),
        ("workspace_id", "workspace\n"),
        ("project_id", ""),
        ("plan_id", " " ),
    ],
)
def test_untrusted_or_malformed_scope_is_rejected(field, value):
    with pytest.raises(PlanOwnershipError):
        scope(**{field: value})
