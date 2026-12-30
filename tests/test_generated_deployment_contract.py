from __future__ import annotations

import pytest
from davdeploy.generated_deployment_contract import (
    GeneratedDeploymentProposal,
    HttpResponseAssertion,
)
from pydantic import ValidationError


def proposal(resources: list[dict[str, object]]) -> dict[str, object]:
    return {
        "contract_version": "1.1",
        "source_revision": "test-revision",
        "context_digest": "a" * 64,
        "resources": resources,
        "requirements": {"region": "us-east-1"},
    }


def resource(
    resource_id: str,
    name: str,
    *,
    resource_type: str = "aws_s3_bucket",
    arguments: dict[str, object] | None = None,
    depends_on: tuple[str, ...] = (),
    outputs: tuple[dict[str, object], ...] = (),
) -> dict[str, object]:
    return {
        "resource_id": resource_id,
        "resource_type": resource_type,
        "name": name,
        "arguments": arguments or {},
        "depends_on": depends_on,
        "outputs": outputs,
        "rationale": "Stores private application uploads.",
    }


def test_contract_accepts_a_typed_reference_and_infers_dependency() -> None:
    result = GeneratedDeploymentProposal.model_validate(
        proposal(
            [
                resource(
                    "uploads",
                    "uploads",
                    outputs=(
                        {"name": "bucket_name", "value_type": "resource_name"},
                    ),
                ),
                resource(
                    "api",
                    "api",
                    depends_on=("uploads",),
                    arguments={
                        "bucket": {
                            "kind": "resource_reference",
                            "resource_id": "uploads",
                            "output_name": "bucket_name",
                            "value_type": "resource_name",
                        }
                    },
                ),
            ]
        )
    )

    assert [item.resource_id for item in result.resources] == ["uploads", "api"]


def test_only_the_trusted_runtime_capability_tag_survives_proposal_validation() -> None:
    document = proposal(
        [resource(
            "task-role", "task_role", resource_type="aws_iam_role",
            arguments={"tags": {"DavDeployRuntimeCapability": "polly-synthesize-speech"}},
        )]
    )

    trusted = GeneratedDeploymentProposal.model_validate(document)
    reloaded = GeneratedDeploymentProposal.model_validate(trusted.model_dump(mode="json"))
    assert reloaded.resources[0].arguments["tags"] == {
        "DavDeployRuntimeCapability": "polly-synthesize-speech",
    }
    with pytest.raises(ValidationError, match="reserved DavDeploy ownership tags"):
        GeneratedDeploymentProposal.model_validate(
            document, context={"untrusted_model_output": True}
        )

    wrong_resource = proposal([resource(
        "task-role", "task_role", arguments={
            "tags": {"DavDeployRuntimeCapability": "polly-synthesize-speech"}
        },
    )])
    with pytest.raises(ValidationError, match="reserved DavDeploy ownership tags"):
        GeneratedDeploymentProposal.model_validate(wrong_resource)

    uploads = proposal([resource(
        "task-role", "task_role", resource_type="aws_iam_role",
        arguments={"tags": {"DavDeployPrivateUploads": "true"}},
    )])
    assert GeneratedDeploymentProposal.model_validate(uploads).resources[0].arguments["tags"] == {
        "DavDeployPrivateUploads": "true",
    }
    with pytest.raises(ValidationError, match="reserved DavDeploy ownership tags"):
        GeneratedDeploymentProposal.model_validate(uploads, context={"untrusted_model_output": True})


def test_proposal_health_recovery_and_cost_evidence_is_bounded() -> None:
    base = proposal([resource("uploads", "uploads")])
    base["health_assertions"] = [
        {
            "kind": "storage_roundtrip",
            "target_resource_id": "uploads",
            "description": "A synthetic object can be stored and read back.",
        }
    ]
    base["recovery"] = {
        "backup_required": True,
        "recovery_point_objective_minutes": 60,
        "recovery_time_objective_minutes": 240,
        "destructive_change_notes": "Keep the previous object version.",
    }
    base["cost_assumptions"] = [
        {
            "resource_id": "uploads",
            "description": "Low initial request volume.",
            "source": "customer input",
            "captured_at": "2026-11-13T00:00:00Z",
        }
    ]
    base["assumptions"] = ["Initial request volume is low."]
    base["limitations"] = ["Health checks have not run."]
    parsed = GeneratedDeploymentProposal.model_validate(base)
    assert parsed.health_assertions[0].target_resource_id == "uploads"
    assert parsed.recovery.backup_required is True
    assert parsed.cost_assumptions[0].resource_id == "uploads"

    stale_contract_version = {**base, "contract_version": "1.0"}
    with pytest.raises(ValidationError):
        GeneratedDeploymentProposal.model_validate(stale_contract_version)

    too_many_health_checks = {**base, "health_assertions": base["health_assertions"] * 65}
    with pytest.raises(ValidationError):
        GeneratedDeploymentProposal.model_validate(too_many_health_checks)

    overlong_assumption = {**base, "assumptions": ["x" * 501]}
    with pytest.raises(ValidationError, match="bounded text"):
        GeneratedDeploymentProposal.model_validate(overlong_assumption)


@pytest.mark.parametrize(
    "assertion",
    [
        {"kind": "http_response", "resource_type": "aws_apprunner_service"},
        {"kind": "tls_certificate", "resource_type": "aws_apprunner_service"},
        {"kind": "storage_roundtrip", "resource_type": "aws_s3_bucket"},
        {"kind": "database_roundtrip", "resource_type": "aws_dynamodb_table"},
        {"kind": "database_roundtrip", "resource_type": "aws_db_instance"},
        {"kind": "database_roundtrip", "resource_type": "aws_rds_cluster"},
        {"kind": "queue_roundtrip", "resource_type": "aws_sqs_queue"},
        {
            "kind": "event_processing",
            "resource_type": "aws_lambda_function",
            "source_resource_id": "source",
        },
        {"kind": "container_readiness", "resource_type": "aws_ecs_service"},
        {
            "kind": "retrieval_groundedness",
            "resource_type": "aws_bedrock_knowledge_base",
            "fixture_case_id": "synthetic-rag-smoke-v1",
        },
        {
            "kind": "inference_response",
            "resource_type": "aws_sagemaker_endpoint",
            "fixture_case_id": "synthetic-inference-smoke-v1",
        },
        {
            "kind": "network_connectivity",
            "resource_type": "aws_instance",
            "port": 443,
        },
        {"kind": "dns_resolution", "resource_type": "aws_route53_record"},
    ],
)
def test_health_assertion_catalog_accepts_typed_bounded_checks(
    assertion: dict[str, object],
) -> None:
    target_resource_type = assertion["resource_type"]
    resources = [resource("app", "app", resource_type=str(target_resource_type))]
    if assertion.get("kind") == "event_processing":
        resources = [
            resource(
                "app",
                "app",
                resource_type="aws_lambda_function",
                outputs=({"name": "arn", "value_type": "aws_arn"},),
            ),
            resource(
                "source",
                "source",
                resource_type="aws_sqs_queue",
                outputs=({"name": "arn", "value_type": "aws_arn"},),
            ),
            resource(
                "binding",
                "binding",
                resource_type="aws_lambda_event_source_mapping",
                arguments={
                    "event_source_arn": {
                        "kind": "resource_reference",
                        "resource_id": "source",
                        "output_name": "arn",
                        "value_type": "aws_arn",
                    },
                    "function_name": {
                        "kind": "resource_reference",
                        "resource_id": "app",
                        "output_name": "arn",
                        "value_type": "aws_arn",
                    },
                },
            ),
        ]
    health_assertion = {
        key: value for key, value in assertion.items() if key != "resource_type"
    }
    document = proposal(resources)
    document["health_assertions"] = [
        {
            **health_assertion,
            "target_resource_id": "app",
            "description": "Validate the declared application requirement.",
        }
    ]

    parsed = GeneratedDeploymentProposal.model_validate(document)

    assert parsed.health_assertions[0].kind == assertion["kind"]
    assert parsed.health_assertions[0].target_resource_id == "app"


@pytest.mark.parametrize(
    "assertion",
    [
        {"kind": "custom_shell"},
        {"kind": "http_response", "path": "https://attacker.example/"},
        {"kind": "http_response", "path": "//attacker.example/"},
        {"kind": "http_response", "path": "/../../etc/passwd"},
        {"kind": "kubernetes_readiness", "timeout_seconds": 901},
        {"kind": "storage_roundtrip", "cleanup_required": False},
        {
            "kind": "retrieval_groundedness",
            "fixture_case_id": "customer-controlled-input",
        },
    ],
)
def test_health_assertion_catalog_rejects_unsupported_or_unsafe_values(
    assertion: dict[str, object],
) -> None:
    document = proposal([resource("app", "app")])
    document["health_assertions"] = [
        {
            **assertion,
            "target_resource_id": "app",
            "description": "Validate the declared application requirement.",
        }
    ]

    with pytest.raises(ValidationError):
        GeneratedDeploymentProposal.model_validate(document)


def test_health_assertion_rejects_arbitrary_headers_and_host_fields() -> None:
    with pytest.raises(ValidationError):
        HttpResponseAssertion(
            kind="http_response",
            target_resource_id="app",
            description="GET the app readiness endpoint.",
            headers={"Authorization": "Bearer customer-token"},
        )


def test_health_assertion_targets_must_match_their_resource_kind() -> None:
    document = proposal([resource("app", "app", resource_type="aws_sqs_queue")])
    document["health_assertions"] = [
        {
            "kind": "storage_roundtrip",
            "target_resource_id": "app",
            "description": "Round trip a synthetic object.",
        }
    ]

    with pytest.raises(ValidationError, match="target resource type is incompatible"):
        GeneratedDeploymentProposal.model_validate(document)


def test_event_processing_assertion_requires_a_declared_sqs_source() -> None:
    document = proposal([resource("app", "app", resource_type="aws_lambda_function")])
    document["health_assertions"] = [
        {
            "kind": "event_processing",
            "target_resource_id": "app",
            "source_resource_id": "missing",
            "description": "Process a synthetic queued event.",
        }
    ]

    with pytest.raises(ValidationError, match="declared source queue"):
        GeneratedDeploymentProposal.model_validate(document)


def test_event_processing_assertion_requires_a_bound_sqs_lambda_pair() -> None:
    document = proposal(
        [
            resource("source", "source", resource_type="aws_sqs_queue"),
            resource("app", "app", resource_type="aws_lambda_function"),
        ]
    )
    document["health_assertions"] = [
        {
            "kind": "event_processing",
            "target_resource_id": "app",
            "source_resource_id": "source",
            "description": "Process a synthetic queued event.",
        }
    ]

    with pytest.raises(ValidationError, match="SQS-to-Lambda event binding"):
        GeneratedDeploymentProposal.model_validate(document)


@pytest.mark.parametrize(
    "resources",
    [
        [resource("same", "one"), resource("same", "two")],
        [resource("one", "same"), resource("two", "same")],
        [resource("one", "one", depends_on=("missing",))],
        [
            resource("one", "one", depends_on=("two",)),
            resource("two", "two", depends_on=("one",)),
        ],
        [
            resource(
                "api",
                "api",
                arguments={
                    "bucket": {
                        "kind": "resource_reference",
                        "resource_id": "missing",
                        "output_name": "bucket_name",
                        "value_type": "resource_name",
                    }
                },
            )
        ],
        [
            resource(
                "uploads",
                "uploads",
                outputs=({"name": "bucket_name", "value_type": "resource_name"},),
            ),
            resource(
                "api",
                "api",
                arguments={
                    "bucket": {
                        "kind": "resource_reference",
                        "resource_id": "uploads",
                        "output_name": "bucket_name",
                        "value_type": "aws_arn",
                    }
                },
            ),
        ],
        [resource("one", "one", arguments={"name": "file(unsafe)"})],
        [resource("one", "one", arguments={"user_data": "unsafe"})],
        [
            resource(
                "one",
                "one",
                arguments={"tags": {"davdeployworkspace": "spoofed-owner"}},
            )
        ],
    ],
)
def test_contract_rejects_unsafe_or_invalid_graphs(
    resources: list[dict[str, object]],
) -> None:
    with pytest.raises(ValidationError):
        GeneratedDeploymentProposal.model_validate(proposal(resources))


@pytest.mark.parametrize(
    "field,value",
    [
        ("api_key", "literal-api-key"),
        ("clientSecret", "literal-client-secret"),
        ("AUTH-TOKEN", "literal-auth-token"),
        ("http_tokens", "literal-secret-token"),
        ("nested", {"session_token": "literal-session-token"}),
        (
            "environment",
            [{"name": "API_TOKEN", "value": "literal-env-token"}],
        ),
    ],
)
def test_contract_rejects_literal_secret_fields(field: str, value: object) -> None:
    with pytest.raises(ValidationError, match="typed secret_reference|forbidden"):
        GeneratedDeploymentProposal.model_validate(
            proposal([resource("api", "api", arguments={field: value})])
        )


def test_contract_accepts_typed_secret_reference_without_secret_material() -> None:
    result = GeneratedDeploymentProposal.model_validate(
        proposal(
            [
                resource(
                    "credentials",
                    "credentials",
                    resource_type="aws_db_instance",
                    arguments={"manage_master_user_password": True},
                    outputs=(
                        {
                            "name": "master_user_secret[0].secret_arn",
                            "value_type": "secret_reference",
                        },
                    ),
                ),
                resource(
                    "api",
                    "api",
                    resource_type="aws_lambda_function",
                    arguments={
                        "environment": [
                            {
                                "variables": {
                                    "API_TOKEN_SECRET_ARN": {
                                        "kind": "resource_reference",
                                        "resource_id": "credentials",
                                        "output_name": "master_user_secret[0].secret_arn",
                                        "value_type": "secret_reference",
                                    }
                                },
                            }
                        ]
                    },
                ),
            ]
        )
    )

    assert len(result.resources) == 2


def test_contract_allows_the_rds_secret_arn_only_in_the_worker_parameter():
    secret_reference = {
        "kind": "resource_reference", "resource_id": "database",
        "output_name": "master_user_secret[0].secret_arn", "value_type": "secret_reference",
    }
    result = GeneratedDeploymentProposal.model_validate(proposal([
        resource("database", "database", resource_type="aws_rds_cluster",
                 arguments={"manage_master_user_password": True}, outputs=(
                     {"name": "master_user_secret[0].secret_arn", "value_type": "secret_reference",
                      "sensitive": True},)),
        resource("database-secret-arn", "database_secret_arn", resource_type="aws_ssm_parameter",
                 arguments={"name": "davdeploy-" + "a" * 20 + "-database-secret-arn", "type": "String",
                            "value": secret_reference}),
    ]))
    assert len(result.resources) == 2

    with pytest.raises(ValidationError):
        GeneratedDeploymentProposal.model_validate(proposal([
            resource("database", "database", resource_type="aws_rds_cluster",
                     arguments={"manage_master_user_password": True}, outputs=(
                         {"name": "master_user_secret[0].secret_arn", "value_type": "secret_reference",
                          "sensitive": True},)),
            resource("other", "other", resource_type="aws_ssm_parameter",
                     arguments={"name": "other-parameter", "type": "String", "value": secret_reference}),
        ]))


def rds_secret_grant_proposal(*, extra_lambda: bool = False, kms_key: str | None = None):
    cluster_arguments = {
        "cluster_identifier": "app-database",
        "manage_master_user_password": True,
    }
    if kms_key is not None:
        cluster_arguments["master_user_secret_kms_key_id"] = kms_key
    secret_reference = {
        "kind": "resource_reference",
        "resource_id": "database",
        "output_name": "master_user_secret[0].secret_arn",
        "value_type": "secret_reference",
    }
    role_reference = {
        "kind": "resource_reference",
        "resource_id": "role",
        "output_name": "arn",
        "value_type": "aws_arn",
    }
    resources = [
        resource(
            "database",
            "database",
            resource_type="aws_rds_cluster",
            arguments=cluster_arguments,
            outputs=(
                {
                    "name": "master_user_secret[0].secret_arn",
                    "value_type": "secret_reference",
                    "sensitive": True,
                },
            ),
        ),
        resource(
            "role",
            "role",
            resource_type="aws_iam_role",
            arguments={"name": "app-role"},
            outputs=({"name": "arn", "value_type": "aws_arn"},),
        ),
        resource(
            "api",
            "api",
            resource_type="aws_lambda_function",
            arguments={
                "role": role_reference,
                "environment": [{"variables": {"DATABASE_SECRET_ARN": secret_reference}}],
            },
        ),
        resource(
            "secret-access",
            "secret_access",
            resource_type="aws_iam_role_policy",
            depends_on=("database",),
            arguments={
                "role": role_reference,
                "policy": {
                    "kind": "rds_managed_secret_access",
                    "secret_reference": secret_reference,
                },
            },
        ),
    ]
    if extra_lambda:
        resources.append(
            resource("worker", "worker", resource_type="aws_lambda_function", arguments={"role": role_reference})
        )
    return proposal(resources)


def test_contract_accepts_typed_rds_secret_grant_and_compiles_exact_policy():
    from davdeploy.generated_deployment_contract import terraform_resource_blocks

    parsed = GeneratedDeploymentProposal.model_validate(rds_secret_grant_proposal())
    blocks = terraform_resource_blocks(
        parsed, expected_account_id="654654474502", region="us-east-1"
    )
    policy = blocks["aws_iam_role_policy"]["secret_access"]["policy"]
    assert policy == (
        '{"Statement":[{"Action":"secretsmanager:GetSecretValue","Condition":'
        '{"StringEquals":{"aws:ResourceTag/aws:rds:primaryDBClusterArn":'
        '"arn:aws:rds:us-east-1:654654474502:cluster:app-database",'
        '"aws:ResourceTag/aws:secretsmanager:owningService":"rds"}},"Effect":"Allow",'
        '"Resource":"arn:aws:secretsmanager:us-east-1:654654474502:secret:rds!cluster-*"}],'
        '"Version":"2012-10-17"}'
    )
    assert blocks["aws_iam_role_policy"]["secret_access"]["name"] == "secret_access"
    assert blocks["aws_iam_role_policy"]["secret_access"]["role"] == "app-role"
    assert blocks["aws_iam_role_policy"]["secret_access"]["depends_on"] == [
        "aws_rds_cluster.database",
        "aws_iam_role.role",
    ]


@pytest.mark.parametrize(
    "updates",
    [
        {"extra_lambda": True},
        {"kms_key": "arn:aws:kms:us-east-1:654654474502:key/example"},
    ],
)
def test_contract_rejects_ambiguous_or_customer_kms_rds_secret_grants(updates):
    with pytest.raises(ValidationError):
        GeneratedDeploymentProposal.model_validate(rds_secret_grant_proposal(**updates))


def test_rds_secret_grant_requires_trusted_account_and_region_to_compile():
    from davdeploy.generated_deployment_contract import terraform_resource_blocks

    parsed = GeneratedDeploymentProposal.model_validate(rds_secret_grant_proposal())
    with pytest.raises(ValueError, match="trusted account and region"):
        terraform_resource_blocks(parsed)


def test_contract_rejects_secret_arn_reference_as_a_password_value() -> None:
    with pytest.raises(ValidationError, match="supported secret ARN binding"):
        GeneratedDeploymentProposal.model_validate(
            proposal(
                [
                    resource(
                        "credentials",
                        "credentials",
                        resource_type="aws_db_instance",
                        arguments={"manage_master_user_password": True},
                        outputs=(
                            {
                                "name": "master_user_secret[0].secret_arn",
                                "value_type": "secret_reference",
                            },
                        ),
                    ),
                    resource(
                        "application",
                        "application",
                        resource_type="aws_lambda_function",
                        arguments={
                            "environment": [
                                {
                                    "variables": {
                                        "DATABASE_PASSWORD": {
                                            "kind": "resource_reference",
                                            "resource_id": "credentials",
                                            "output_name": "master_user_secret[0].secret_arn",
                                            "value_type": "secret_reference",
                                        }
                                    }
                                }
                            ]
                        },
                    ),
                ]
            )
        )


@pytest.mark.parametrize(
    "resource_type,arguments,output_name",
    [
        ("aws_lambda_function", {}, "arn"),
        ("aws_db_instance", {"manage_master_user_password": False}, "master_user_secret[0].secret_arn"),
        ("aws_rds_cluster", {}, "master_user_secret[0].secret_status"),
    ],
)
def test_contract_rejects_forged_or_unmanaged_secret_reference_outputs(
    resource_type: str, arguments: dict[str, object], output_name: str
) -> None:
    with pytest.raises(ValidationError, match="RDS-managed master secret ARN"):
        GeneratedDeploymentProposal.model_validate(
            proposal(
                [
                    resource(
                        "credentials",
                        "credentials",
                        resource_type=resource_type,
                        arguments=arguments,
                        outputs=({"name": output_name, "value_type": "secret_reference"},),
                    )
                ]
            )
        )


def test_contract_rejects_non_literal_zero_output_indices() -> None:
    with pytest.raises(ValidationError):
        GeneratedDeploymentProposal.model_validate(
            proposal(
                [
                    resource(
                        "credentials",
                        "credentials",
                        resource_type="aws_db_instance",
                        arguments={"manage_master_user_password": True},
                        outputs=(
                            {
                                "name": "master_user_secret[1].secret_arn",
                                "value_type": "secret_reference",
                            },
                        ),
                    )
                ]
            )
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("manage_master_user_password", True),
        ("generate_secret", False),
        ("enable_token_revocation", True),
    ],
)
def test_contract_accepts_boolean_secret_related_configuration(field: str, value: bool) -> None:
    result = GeneratedDeploymentProposal.model_validate(
        proposal([resource("api", "api", arguments={field: value})])
    )

    assert result.resources[0].arguments[field] is value


@pytest.mark.parametrize(
    "arguments",
    [
        {"access_token_validity": 15, "id_token_validity": 15},
        {
            "password_policy": {
                "minimum_length": 12,
                "require_numbers": True,
                "temporary_password_validity_days": 7,
            }
        },
        {"software_token_mfa_configuration": {"enabled": True}},
        {
            "token_validity_units": {
                "access_token": "minutes",
                "id_token": "minutes",
                "refresh_token": "days",
            }
        },
        {"metadata_options": {"http_endpoint": "enabled", "http_tokens": "required"}},
    ],
)
def test_contract_accepts_secret_related_policy_and_lifetime_configuration(
    arguments: dict[str, object],
) -> None:
    result = GeneratedDeploymentProposal.model_validate(
        proposal([resource("identity", "identity", arguments=arguments)])
    )

    assert result.resources[0].arguments == arguments


def test_contract_emits_a_json_schema_for_nova_structured_generation() -> None:
    schema = GeneratedDeploymentProposal.model_json_schema()

    assert schema["title"] == "GeneratedDeploymentProposal"
    assert "resources" in schema["properties"]
    assert "requirements" in schema["properties"]


def test_resource_blocks_compile_references_only_after_contract_validation() -> None:
    from davdeploy.generated_deployment_contract import terraform_resource_blocks

    generated = GeneratedDeploymentProposal.model_validate(
        proposal(
            [
                resource(
                    "uploads",
                    "uploads",
                    outputs=(
                        {"name": "bucket_name", "value_type": "resource_name"},
                    ),
                ),
                resource(
                    "api",
                    "api",
                    depends_on=("uploads",),
                    arguments={
                        "bucket": {
                            "kind": "resource_reference",
                            "resource_id": "uploads",
                            "output_name": "bucket_name",
                            "value_type": "resource_name",
                        }
                    },
                ),
            ]
        )
    )

    blocks = terraform_resource_blocks(generated)
    assert blocks["aws_s3_bucket"]["api"]["bucket"] == (
        chr(36) + "{aws_s3_bucket.uploads.bucket_name}"
    )
    assert blocks["aws_s3_bucket"]["api"]["depends_on"] == [
        "aws_s3_bucket.uploads"
    ]


def test_api_gateway_route_target_compiles_with_fixed_integration_prefix() -> None:
    from davdeploy.generated_deployment_contract import terraform_resource_blocks

    generated = GeneratedDeploymentProposal.model_validate(
        proposal(
            [
                resource(
                    "integration",
                    "integration",
                    resource_type="aws_apigatewayv2_integration",
                    outputs=({"name": "id", "value_type": "resource_name"},),
                ),
                resource(
                    "route",
                    "route",
                    resource_type="aws_apigatewayv2_route",
                    arguments={
                        "target": {
                            "kind": "resource_reference",
                            "resource_id": "integration",
                            "output_name": "id",
                            "value_type": "resource_name",
                        }
                    },
                ),
            ]
        )
    )

    blocks = terraform_resource_blocks(generated)
    assert blocks["aws_apigatewayv2_route"]["route"]["target"] == (
        "integrations/${aws_apigatewayv2_integration.integration.id}"
    )


def test_api_gateway_stage_deployment_id_compiles_to_declared_deployment() -> None:
    from davdeploy.generated_deployment_contract import terraform_resource_blocks

    generated = GeneratedDeploymentProposal.model_validate(
        proposal(
            [
                resource(
                    "deployment",
                    "deployment",
                    resource_type="aws_apigatewayv2_deployment",
                    outputs=({"name": "id", "value_type": "resource_name"},),
                ),
                resource(
                    "stage",
                    "stage",
                    resource_type="aws_apigatewayv2_stage",
                    arguments={
                        "deployment_id": {
                            "kind": "resource_reference",
                            "resource_id": "deployment",
                            "output_name": "id",
                            "value_type": "resource_name",
                        }
                    },
                ),
            ]
        )
    )

    blocks = terraform_resource_blocks(generated)
    assert blocks["aws_apigatewayv2_stage"]["stage"]["deployment_id"] == (
        "${aws_apigatewayv2_deployment.deployment.id}"
    )


@pytest.mark.parametrize(
    "target",
    [
        "integrations/external-integration",
        {
            "kind": "resource_reference",
            "resource_id": "lambda",
            "output_name": "arn",
            "value_type": "aws_arn",
        },
    ],
    ids=["literal", "wrong-resource-type"],
)
def test_api_gateway_route_requires_typed_declared_integration_target(target):
    integration = resource(
        "integration",
        "integration",
        resource_type="aws_apigatewayv2_integration",
        outputs=({"name": "id", "value_type": "resource_name"},),
    )
    resources = [integration]
    if isinstance(target, dict) and target["resource_id"] == "lambda":
        resources.append(
            resource(
                "lambda",
                "handler",
                resource_type="aws_lambda_function",
                outputs=({"name": "arn", "value_type": "aws_arn"},),
            )
        )
    resources.append(
        resource(
            "route",
            "route",
            resource_type="aws_apigatewayv2_route",
            arguments={"target": target},
        )
    )

    with pytest.raises(ValidationError, match="route targets must reference a declared integration"):
        GeneratedDeploymentProposal.model_validate(proposal(resources))


def test_resource_blocks_compile_nested_secret_arn_reference() -> None:
    from davdeploy.generated_deployment_contract import terraform_resource_blocks

    generated = GeneratedDeploymentProposal.model_validate(
        proposal(
            [
                resource(
                    "database",
                    "database",
                    resource_type="aws_db_instance",
                    arguments={"manage_master_user_password": True},
                    outputs=(
                        {
                            "name": "master_user_secret[0].secret_arn",
                            "value_type": "secret_reference",
                        },
                    ),
                ),
                resource(
                    "application",
                    "application",
                    resource_type="aws_lambda_function",
                    arguments={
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
                ),
            ]
        )
    )

    blocks = terraform_resource_blocks(generated)
    assert blocks["aws_lambda_function"]["application"]["environment"][0]["variables"][
        "DATABASE_SECRET_ARN"
    ] == "${aws_db_instance.database.master_user_secret[0].secret_arn}"
