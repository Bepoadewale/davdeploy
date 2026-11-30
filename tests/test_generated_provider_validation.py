from __future__ import annotations

import pytest
from davdeploy.generated_deployment_contract import (
    GeneratedDeploymentProposal,
    GeneratedResource,
)
from davdeploy.generated_provider_validation import (
    GeneratedProviderSchemaError,
    provider_schema_provenance,
    validate_generated_proposal,
)

PROVIDER = "registry.terraform.io/hashicorp/aws"


def schema():
    return {
        "format_version": "1.0",
        "provider_schemas": {
            PROVIDER: {
                "provider": {"version": 0},
                "resource_schemas": {
                    "aws_test_resource": {
                        "block": {
                            "attributes": {
                                "name": {"type": "string", "required": True},
                                "enabled": {"type": "bool", "optional": True},
                                "secret": {
                                    "type": "string",
                                    "optional": True,
                                    "sensitive": True,
                                },
                                "id": {
                                    "type": "string",
                                    "computed": True,
                                    "sensitive": False,
                                },
                            },
                            "block_types": {},
                        }
                    },
                    "aws_db_instance": {
                        "block": {
                            "attributes": {
                                "manage_master_user_password": {
                                    "type": "bool",
                                    "optional": True,
                                },
                                "master_user_secret": {
                                    "type": [
                                        "list",
                                        ["object", {"secret_arn": "string", "secret_status": "string"}],
                                    ],
                                    "computed": True,
                                    "sensitive": False,
                                },
                            },
                            "block_types": {},
                        }
                    },
                    "aws_lambda_function": {
                        "block": {
                            "attributes": {
                                "function_name": {"type": "string", "required": True},
                            },
                            "block_types": {
                                "environment": {
                                    "nesting_mode": "list",
                                    "max_items": 1,
                                    "block": {
                                        "attributes": {
                                            "variables": {
                                                "type": ["map", "string"],
                                                "optional": True,
                                            }
                                        },
                                        "block_types": {},
                                    },
                                }
                            },
                        }
                    },
                },
            }
        }
    }


def test_provider_schema_provenance_is_canonical_and_rejects_unsupported_formats():
    first = schema()
    format_version, first_digest = provider_schema_provenance(first)
    reordered = {"provider_schemas": first["provider_schemas"], "format_version": "1.0"}
    assert format_version == "1.0"
    assert provider_schema_provenance(reordered) == ("1.0", first_digest)

    changed = schema()
    changed["provider_schemas"][PROVIDER]["resource_schemas"]["aws_test_resource"][
        "block"
    ]["attributes"]["name"]["description"] = "A changed schema field."
    assert provider_schema_provenance(changed)[1] != first_digest

    for unsupported in ({}, {"format_version": "2.0"}, {"format_version": "1"}):
        with pytest.raises(GeneratedProviderSchemaError):
            provider_schema_provenance(unsupported)


def proposal(arguments=None, outputs=None, resource_type="aws_test_resource"):
    return GeneratedDeploymentProposal.model_validate(
        {
            "contract_version": "1.1",
            "source_revision": "revision",
            "context_digest": "a" * 64,
            "requirements": {"region": "us-east-1"},
            "resources": [
                {
                    "resource_id": "primary",
                    "resource_type": resource_type,
                    "name": "primary",
                    "arguments": arguments if arguments is not None else {"name": "demo"},
                    "outputs": outputs
                    if outputs is not None
                    else [{"name": "id", "value_type": "string"}],
                    "rationale": "Test fixture.",
                }
            ],
        }
    )


def test_schema_validation_accepts_known_fields_and_pinned_provider():
    validate_generated_proposal(
        proposal({"name": "demo", "enabled": True}),
        schema(),
        expected_provider_schema_version=0,
    )


@pytest.mark.parametrize(
    "value, expected",
    [
        (proposal({"name": "demo", "made_up": True}), "unsupported arguments"),
        (proposal({"enabled": True}), "missing required argument"),
        (proposal(outputs=[{"name": "missing", "value_type": "string"}]), "not a provider output"),
        (proposal(resource_type="aws_unknown_resource"), "absent from the pinned AWS provider"),
    ],
)
def test_schema_validation_rejects_invalid_proposals(value, expected):
    with pytest.raises(GeneratedProviderSchemaError, match=expected):
        validate_generated_proposal(value, schema())


def test_schema_validation_rejects_wrong_provider_schema_format_version():
    with pytest.raises(GeneratedProviderSchemaError, match="format version"):
        validate_generated_proposal(
            proposal(), schema(), expected_provider_schema_version=1
        )


def test_provider_schema_still_rejects_sensitive_literal_after_contract_bypass():
    # Defense in depth: a corrupted or legacy proposal cannot bypass provider
    # sensitivity checks even if it did not pass current contract validation.
    generated = GeneratedDeploymentProposal.model_construct(
        resources=(
            GeneratedResource.model_construct(
                resource_id="primary",
                resource_type="aws_test_resource",
                name="primary",
                arguments={"name": "demo", "secret": "plaintext"},
                outputs=(),
            ),
        )
    )

    with pytest.raises(GeneratedProviderSchemaError, match="must use a declared reference"):
        validate_generated_proposal(generated, schema())


def test_schema_validation_accepts_typed_resource_output_reference():
    document = schema()
    attributes = document["provider_schemas"][PROVIDER]["resource_schemas"][
        "aws_test_resource"
    ]["block"]["attributes"]
    attributes["input"] = {"type": "string", "optional": True}
    generated = GeneratedDeploymentProposal.model_validate(
        {
            "contract_version": "1.1",
            "source_revision": "revision",
            "context_digest": "a" * 64,
            "requirements": {"region": "us-east-1"},
            "resources": [
                {
                    "resource_id": "source",
                    "resource_type": "aws_test_resource",
                    "name": "source",
                    "arguments": {"name": "source"},
                    "outputs": [{"name": "id", "value_type": "string"}],
                    "rationale": "Creates a source resource.",
                },
                {
                    "resource_id": "consumer",
                    "resource_type": "aws_test_resource",
                    "name": "consumer",
                    "arguments": {
                        "name": "consumer",
                        "input": {
                            "kind": "resource_reference",
                            "resource_id": "source",
                            "output_name": "id",
                            "value_type": "string",
                        },
                    },
                    "rationale": "Consumes the declared source output.",
                },
            ],
        }
    )

    validate_generated_proposal(generated, document)


def test_schema_validation_preserves_typed_numeric_references():
    document = schema()
    attributes = document["provider_schemas"][PROVIDER]["resource_schemas"][
        "aws_test_resource"
    ]["block"]["attributes"]
    attributes["number_output"] = {"type": "number", "computed": True}
    attributes["number_input"] = {"type": "number", "optional": True}
    generated = GeneratedDeploymentProposal.model_validate(
        {
            "contract_version": "1.1",
            "source_revision": "revision",
            "context_digest": "a" * 64,
            "requirements": {"region": "us-east-1"},
            "resources": [
                {
                    "resource_id": "source",
                    "resource_type": "aws_test_resource",
                    "name": "source",
                    "arguments": {"name": "source"},
                    "outputs": [{"name": "number_output", "value_type": "number"}],
                    "rationale": "Produces a number.",
                },
                {
                    "resource_id": "consumer",
                    "resource_type": "aws_test_resource",
                    "name": "consumer",
                    "arguments": {
                        "name": "consumer",
                        "number_input": {
                            "kind": "resource_reference",
                            "resource_id": "source",
                            "output_name": "number_output",
                            "value_type": "number",
                        },
                    },
                    "rationale": "Consumes the declared number.",
                },
            ],
        }
    )

    validate_generated_proposal(generated, document)


def test_schema_validation_accepts_rds_managed_nested_secret_arn_reference():
    document = schema()
    document["provider_schemas"][PROVIDER]["resource_schemas"][
        "aws_test_resource"
    ]["block"]["attributes"]["input"] = {"type": "string", "optional": True}
    generated = GeneratedDeploymentProposal.model_validate(
        {
            "contract_version": "1.1",
            "source_revision": "revision",
            "context_digest": "a" * 64,
            "requirements": {"region": "us-east-1"},
            "resources": [
                {
                    "resource_id": "database",
                    "resource_type": "aws_db_instance",
                    "name": "database",
                    "arguments": {"manage_master_user_password": True},
                    "outputs": [
                        {
                            "name": "master_user_secret[0].secret_arn",
                            "value_type": "secret_reference",
                        }
                    ],
                    "rationale": "Uses an RDS-managed master password.",
                },
                {
                    "resource_id": "application",
                    "resource_type": "aws_lambda_function",
                    "name": "application",
                    "arguments": {
                        "function_name": "application",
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
                        ],
                    },
                    "rationale": "Receives only the secret ARN reference.",
                },
            ],
        }
    )

    validate_generated_proposal(generated, document)


def test_schema_validation_compiles_rds_secret_grant_with_trusted_context():
    document = schema()
    schemas = document["provider_schemas"][PROVIDER]["resource_schemas"]
    schemas["aws_rds_cluster"] = {
        "block": {
            "attributes": {
                "cluster_identifier": {"type": "string", "required": True},
                "manage_master_user_password": {"type": "bool", "optional": True},
                "master_user_secret": {
                    "type": ["list", ["object", {"secret_arn": "string"}]],
                    "computed": True,
                    "sensitive": True,
                },
            },
            "block_types": {},
        }
    }
    schemas["aws_iam_role"] = {
        "block": {
            "attributes": {"name": {"type": "string", "required": True}, "arn": {"type": "string", "computed": True}},
            "block_types": {},
        }
    }
    schemas["aws_iam_role_policy"] = {
        "block": {
            "attributes": {
                "name": {"type": "string", "required": True},
                "role": {"type": "string", "required": True},
                "policy": {"type": "string", "required": True},
            },
            "block_types": {},
        }
    }
    schemas["aws_lambda_function"]["block"]["attributes"]["role"] = {
        "type": "string",
        "required": True,
    }
    secret = {
        "kind": "resource_reference",
        "resource_id": "database",
        "output_name": "master_user_secret[0].secret_arn",
        "value_type": "secret_reference",
    }
    role = {
        "kind": "resource_reference",
        "resource_id": "role",
        "output_name": "arn",
        "value_type": "aws_arn",
    }
    generated = GeneratedDeploymentProposal.model_validate(
        {
            "contract_version": "1.1",
            "source_revision": "revision",
            "context_digest": "a" * 64,
            "requirements": {"region": "us-east-1"},
            "resources": [
                {"resource_id": "database", "resource_type": "aws_rds_cluster", "name": "database", "arguments": {"cluster_identifier": "app-database", "manage_master_user_password": True}, "outputs": [{"name": "master_user_secret[0].secret_arn", "value_type": "secret_reference", "sensitive": True}], "rationale": "Stores application records."},
                {"resource_id": "role", "resource_type": "aws_iam_role", "name": "role", "arguments": {"name": "app-role"}, "outputs": [{"name": "arn", "value_type": "aws_arn"}], "rationale": "Runs the application."},
                {"resource_id": "api", "resource_type": "aws_lambda_function", "name": "api", "arguments": {"function_name": "app-api", "role": role, "environment": [{"variables": {"DATABASE_SECRET_ARN": secret}}]}, "rationale": "Connects to the application database."},
                {"resource_id": "secret-access", "resource_type": "aws_iam_role_policy", "name": "secret_access", "arguments": {"role": role, "policy": {"kind": "rds_managed_secret_access", "secret_reference": secret}}, "rationale": "Allows the API to read the database credential."},
            ],
        }
    )

    validate_generated_proposal(
        generated, document, expected_account_id="654654474502", region="us-east-1"
    )
    with pytest.raises(GeneratedProviderSchemaError, match="trusted account context"):
        validate_generated_proposal(generated, document)


def test_schema_validation_rejects_nested_reference_path_missing_from_provider():
    document = schema()
    document["provider_schemas"][PROVIDER]["resource_schemas"]["aws_db_instance"][
        "block"
    ]["attributes"].pop("master_user_secret")
    generated = GeneratedDeploymentProposal.model_validate(
        {
            "contract_version": "1.1",
            "source_revision": "revision",
            "context_digest": "a" * 64,
            "requirements": {"region": "us-east-1"},
            "resources": [
                {
                    "resource_id": "database",
                    "resource_type": "aws_db_instance",
                    "name": "database",
                    "arguments": {"manage_master_user_password": True},
                    "outputs": [
                        {
                            "name": "master_user_secret[0].secret_arn",
                            "value_type": "secret_reference",
                        }
                    ],
                    "rationale": "Uses an RDS-managed master password.",
                }
            ],
        }
    )

    with pytest.raises(GeneratedProviderSchemaError, match="not a provider output"):
        validate_generated_proposal(generated, document)
