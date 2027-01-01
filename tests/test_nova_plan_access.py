import json
from fnmatch import fnmatchcase

import pytest
from davdeploy.generated_deployment_contract import (
    GeneratedDeploymentProposal,
    GeneratedOutput,
    GeneratedResource,
    WorkloadRequirements,
)
from davdeploy.nova_plan_access import (
    PLAN_NETWORK_METADATA_ACTIONS,
    PLAN_ROLE_ACCESS_POLICY_VERSION,
    PLAN_ROLE_READ_ACTIONS,
    PLAN_SCOPED_READ_ACTIONS,
    NovaPlanAccessError,
    build_nova_plan_access_policy,
    nova_plan_access_repair_code,
)

ACCOUNT_ID = "123456789012"
REGION = "us-east-1"


def proposal(*resources):
    return GeneratedDeploymentProposal(
        contract_version="1.1",
        source_revision="revision-1",
        context_digest="a" * 64,
        resources=tuple(resources),
        requirements=WorkloadRequirements(region=REGION),
    )


def resource(resource_id, resource_type, arguments, outputs=()):
    return GeneratedResource(
        resource_id=resource_id,
        resource_type=resource_type,
        name=resource_id.replace("-", "_"),
        arguments=arguments,
        outputs=outputs,
        rationale="Permission profile regression fixture.",
    )


def test_session_policy_is_read_only_proposal_scoped_and_bounded():
    bucket = resource("storage", "aws_s3_bucket", {"bucket": "private-data-123"})
    table = resource("database", "aws_dynamodb_table", {"name": "app-records"})
    queue = resource("jobs", "aws_sqs_queue", {"name": "app-jobs"})
    function = resource("api", "aws_lambda_function", {"function_name": "app-api"})
    api = resource("gateway", "aws_apigatewayv2_api", {"name": "app-gateway"})
    db_instance = resource("db-instance", "aws_db_instance", {"identifier": "app-db"})
    cluster = resource("cluster", "aws_rds_cluster", {"cluster_identifier": "app-cluster"})
    cluster_instance = resource(
        "cluster-instance", "aws_rds_cluster_instance", {"identifier": "app-cluster-db"}
    )
    subnet_group = resource(
        "database-subnets", "aws_db_subnet_group", {"name": "App-Db-Subnets"}
    )

    first = build_nova_plan_access_policy(
        proposal(
            bucket,
            table,
            queue,
            function,
            api,
            db_instance,
            cluster,
            cluster_instance,
            subnet_group,
        ),
        account_id=ACCOUNT_ID,
        region=REGION,
    )
    second = build_nova_plan_access_policy(
        proposal(
            bucket,
            table,
            queue,
            function,
            api,
            db_instance,
            cluster,
            cluster_instance,
            subnet_group,
        ),
        account_id=ACCOUNT_ID,
        region=REGION,
    )
    assert first == second
    assert first.version == PLAN_ROLE_ACCESS_POLICY_VERSION
    assert len(json.dumps(first.document, separators=(",", ":"))) <= 2048

    statements = first.document["Statement"]
    deny = next(item for item in statements if item["Effect"] == "Deny")
    assert "sts:GetCallerIdentity" in deny["NotAction"]
    for denied in (
        "s3:DeleteBucket",
        "lambda:InvokeFunction",
        "iam:PassRole",
        "dynamodb:DeleteTable",
    ):
        assert not any(fnmatchcase(denied, pattern) for pattern in deny["NotAction"])
    scope_deny = next(item for item in statements if "NotResource" in item)
    assert scope_deny["Effect"] == "Deny"
    assert scope_deny["NotAction"] == ["sts:GetCallerIdentity", "rds:DescribeGlobalClusters"]
    assert "arn:aws:s3:::private-data-123" in scope_deny["NotResource"]
    assert "arn:aws:s3:::unrelated-bucket" not in scope_deny["NotResource"]
    account_deny = next(
        item
        for item in statements
        if item["Effect"] == "Deny" and "Condition" in item
    )
    assert account_deny["Condition"] == {
        "StringNotEquals": {"aws:ResourceAccount": ACCOUNT_ID}
    }
    assert account_deny["Action"] == "s3:*"
    assert account_deny["Resource"] == "*"

    # Over the size limit the fitter drops the ARNs from the allow; the
    # NotResource deny, exempting only the unscoped reads, still confines it.
    assert scope_deny["NotAction"] == ["sts:GetCallerIdentity", "rds:DescribeGlobalClusters"]
    allowed = {action for item in statements if item["Effect"] == "Allow"
               for action in ([item["Action"]] if isinstance(item["Action"], str) else item["Action"])}
    assert {"s3:GetBucket*", "dynamodb:Describe*", "lambda:Get*", "rds:DescribeGlobalClusters"} <= allowed
    assert not any(action.startswith("ec2:") for action in allowed)
    for arn in (
        "arn:aws:s3:::private-data-123",
        "arn:aws:dynamodb:us-east-1:123456789012:table/app-records",
        "arn:aws:sqs:us-east-1:123456789012:app-jobs",
        "arn:aws:lambda:us-east-1:123456789012:function:app-api",
        "arn:aws:rds:us-east-1:123456789012:db:app-db",
        "arn:aws:rds:us-east-1:123456789012:cluster:app-cluster",
        "arn:aws:rds:us-east-1:123456789012:db:app-cluster-db",
        "arn:aws:rds:us-east-1:123456789012:subgrp:app-db-subnets",
    ):
        assert arn in scope_deny["NotResource"]


def test_plan_access_batches_independent_resource_scoping_findings():
    with pytest.raises(NovaPlanAccessError) as error:
        build_nova_plan_access_policy(
            proposal(
                resource("storage", "aws_s3_bucket", {}),
                resource("database", "aws_dynamodb_table", {}),
            ),
            account_id=ACCOUNT_ID,
            region=REGION,
        )

    assert len(error.value.findings) == 2
    assert [finding.code for finding in error.value.findings] == [
        "unsafe_resource_scope",
        "unsafe_resource_scope",
    ]
    assert [finding.resource_type for finding in error.value.findings] == [
        "aws_s3_bucket",
        "aws_dynamodb_table",
    ]
    assert [finding.argument_field for finding in error.value.findings] == [
        "bucket",
        "name",
    ]


def test_fixed_role_action_patterns_cover_provider_reads_without_data_actions():
    assert all(action in PLAN_ROLE_READ_ACTIONS for action in PLAN_NETWORK_METADATA_ACTIONS)
    for actions in PLAN_SCOPED_READ_ACTIONS.values():
        for action in actions:
            assert any(fnmatchcase(action, pattern) for pattern in PLAN_ROLE_READ_ACTIONS)
    for forbidden in (
        "s3:GetObject",
        "dynamodb:GetItem",
        "sqs:ReceiveMessage",
        "lambda:InvokeFunction",
        "iam:PassRole",
        "iam:PutRolePolicy",
        "rds:ModifyDBInstance",
        "rds:ModifyDBCluster",
        "rds:DeleteDBCluster",
        "rds:RestoreDBInstanceFromDBSnapshot",
        "rds:StartExportTask",
        "rds:AddTagsToResource",
        "rds:CreateDBSubnetGroup",
        "rds:ModifyDBSubnetGroup",
        "rds:DeleteDBSubnetGroup",
        "rds:DownloadDBLogFilePortion",
        "rds-data:ExecuteStatement",
        "secretsmanager:GetSecretValue",
        "ec2:RunInstances",
        "ec2:CreateVpc",
        "ec2:CreateSubnet",
        "ec2:CreateSecurityGroup",
        "ec2:DeleteVpc",
    ):
        assert not any(fnmatchcase(forbidden, pattern) for pattern in PLAN_ROLE_READ_ACTIONS)


def test_profile_denies_content_reads_and_unrelated_resource_families():
    item = resource("queue", "aws_sqs_queue", {"name": "app-jobs"})
    policy = build_nova_plan_access_policy(proposal(item), account_id=ACCOUNT_ID, region=REGION)
    statement = next(
        item
        for item in policy.document["Statement"]
        if item["Effect"] == "Deny" and item.get("Resource") == "*"
    )
    scope_deny = next(
        item for item in policy.document["Statement"] if "NotResource" in item
    )
    for denied in (
        "s3:GetObject",
        "dynamodb:GetItem",
        "sqs:ReceiveMessage",
        "secretsmanager:GetSecretValue",
        "lambda:InvokeFunction",
        "iam:PassRole",
        "ec2:RunInstances",
    ):
        assert not any(fnmatchcase(denied, pattern) for pattern in statement["NotAction"])

    # A supported action from a service absent from this proposal is denied by
    # the resource scope, including grants directly to the assumed role session.
    assert "arn:aws:lambda:us-east-1:123456789012:function:app-api" not in scope_deny[
        "NotResource"
    ]


def test_resource_references_are_scoped_to_typed_target_identity():
    bucket = resource(
        "storage",
        "aws_s3_bucket",
        {"bucket": "private-data-123"},
        outputs=(GeneratedOutput(name="bucket", value_type="resource_name"),),
    )
    policy = resource(
        "policy",
        "aws_s3_bucket_policy",
        {
            "bucket": {
                "kind": "resource_reference",
                "resource_id": "storage",
                "output_name": "bucket",
                "value_type": "resource_name",
            },
            "policy": "{}",
        },
    )
    built = build_nova_plan_access_policy(
        proposal(bucket, policy), account_id=ACCOUNT_ID, region=REGION
    )
    s3 = next(
        statement
        for statement in built.document["Statement"]
        if statement["Effect"] == "Allow" and "s3:ListBucket" in statement["Action"]
    )
    assert "arn:aws:s3:::private-data-123" in s3["Resource"]


def test_reference_to_wrong_resource_type_fails_closed():
    queue = resource(
        "jobs",
        "aws_sqs_queue",
        {"name": "app-jobs"},
        outputs=(GeneratedOutput(name="name", value_type="resource_name"),),
    )
    policy = resource(
        "bucket-policy",
        "aws_s3_bucket_policy",
        {
            "bucket": {
                "kind": "resource_reference",
                "resource_id": "jobs",
                "output_name": "name",
                "value_type": "resource_name",
            },
            "policy": "{}",
        },
    )
    with pytest.raises(NovaPlanAccessError, match="resource name"):
        build_nova_plan_access_policy(proposal(queue, policy), account_id=ACCOUNT_ID, region=REGION)


def test_composed_api_storage_database_async_profile_fits_sts_policy_limit():
    bucket = resource(
        "storage",
        "aws_s3_bucket",
        {"bucket": "app-private-storage"},
        outputs=(GeneratedOutput(name="bucket", value_type="resource_name"),),
    )
    bucket_policy = resource(
        "storage-policy",
        "aws_s3_bucket_policy",
        {
            "bucket": {
                "kind": "resource_reference",
                "resource_id": "storage",
                "output_name": "bucket",
                "value_type": "resource_name",
            },
            "policy": "{}",
        },
    )
    table = resource("database", "aws_dynamodb_table", {"name": "app-records"})
    queue = resource(
        "jobs",
        "aws_sqs_queue",
        {"name": "app-jobs"},
        outputs=(GeneratedOutput(name="arn", value_type="aws_arn"),),
    )
    role = resource(
        "worker-role",
        "aws_iam_role",
        {"name": "app-worker"},
        outputs=(GeneratedOutput(name="name", value_type="resource_name"),),
    )
    role_policy = resource(
        "worker-policy",
        "aws_iam_role_policy",
        {
            "role": {
                "kind": "resource_reference",
                "resource_id": "worker-role",
                "output_name": "name",
                "value_type": "resource_name",
            },
            "policy": "{}",
        },
    )
    function = resource(
        "worker",
        "aws_lambda_function",
        {"function_name": "app-worker"},
        outputs=(GeneratedOutput(name="arn", value_type="aws_arn"),),
    )
    mapping = resource(
        "queue-consumer",
        "aws_lambda_event_source_mapping",
        {
            "function_name": {
                "kind": "resource_reference",
                "resource_id": "worker",
                "output_name": "arn",
                "value_type": "aws_arn",
            }
        },
    )
    api = resource("api", "aws_apigatewayv2_api", {"name": "app-api"})
    vpc = resource("network", "aws_vpc", {"cidr_block": "10.42.0.0/16"})
    subnet = resource(
        "private-subnet", "aws_subnet", {"cidr_block": "10.42.1.0/24", "vpc_id": "vpc-new"}
    )
    security_group = resource(
        "database-access", "aws_security_group", {"name": "database-access"}
    )

    policy = build_nova_plan_access_policy(
        proposal(
            bucket,
            bucket_policy,
            table,
            queue,
            role,
            role_policy,
            function,
            mapping,
            api,
            vpc,
            subnet,
            security_group,
        ),
        account_id=ACCOUNT_ID,
        region=REGION,
    )

    encoded = json.dumps(policy.document, sort_keys=True, separators=(",", ":"))
    assert len(encoded) <= 2048
    allow = next(item for item in policy.document["Statement"] if item["Effect"] == "Allow")
    assert not any(action.startswith("rds:") for action in allow["Action"])
    # At this size the allow names "*"; the resource deny confines it to these ARNs.
    scope = next(item for item in policy.document["Statement"] if "NotResource" in item)
    assert "arn:aws:s3:::app-private-storage" in scope["NotResource"]
    assert "arn:aws:dynamodb:us-east-1:123456789012:table/app-records" in scope["NotResource"]
    assert "arn:aws:sqs:us-east-1:123456789012:app-jobs" in scope["NotResource"]
    assert "arn:aws:lambda:us-east-1:123456789012:event-source-mapping:*" in scope["NotResource"]
    assert "arn:aws:apigateway:us-east-1::/apis/*" in scope["NotResource"]
    # Listing APIs is how a recovery plan finds one an interrupted apply never recorded.
    assert "arn:aws:apigateway:us-east-1::/apis" in scope["NotResource"]
    network_allow = next(
        item for item in policy.document["Statement"]
        if item.get("Resource") == "*" and item.get("Effect") == "Allow" and "Condition" in item
    )
    assert network_allow["Action"] == sorted(PLAN_NETWORK_METADATA_ACTIONS)
    assert network_allow["Condition"] == {"StringEquals": {"ec2:Region": REGION}}
    scope_deny = next(
        item
        for item in policy.document["Statement"]
        if item["Effect"] == "Deny" and "NotResource" in item
    )
    # With the mapping's "*" get, this profile uses the compact network form:
    # EC2 reads get their own region deny, and the get stays exempt.
    assert scope_deny["NotAction"] == ["ec2:*", "sts:*", "lambda:GetEventSourceMapping"]
    assert "Condition" not in scope_deny
    assert any(item.get("Action") == "ec2:*" and item.get("Condition") == {
        "StringNotEquals": {"ec2:Region": REGION}} for item in policy.document["Statement"])
    mapping_deny = next(
        item for item in policy.document["Statement"]
        if item.get("Action") == "lambda:GetEventSourceMapping" and item["Effect"] == "Deny"
    )
    assert mapping_deny["Condition"] == {
        "Null": {"lambda:FunctionArn": "false"},
        "StringNotLike": {
            "lambda:FunctionArn": [f"arn:aws:lambda:{REGION}:{ACCOUNT_ID}:function:app-worker"]},
    }


@pytest.mark.parametrize(
    ("resource_type", "arguments"),
    [
        ("aws_db_instance", {}),
        ("aws_db_instance", {"identifier": "${var.db_id}"}),
        ("aws_db_instance", {"identifier": "app-db*"}),
        ("aws_db_instance", {"identifier": "app--db"}),
        ("aws_db_instance", {"identifier": "app-db-"}),
        ("aws_rds_cluster", {"cluster_identifier": ""}),
        ("aws_rds_cluster", {"cluster_identifier": "db:other-account"}),
    ],
)
def test_rds_identifiers_must_be_concrete_and_arn_safe(resource_type, arguments):
    if any(isinstance(value, str) and "${" in value for value in arguments.values()):
        # Isolate the plan-access boundary from the earlier contract validator,
        # which already rejects model-authored Terraform expressions.
        item = GeneratedResource.model_construct(
            resource_id="database",
            resource_type=resource_type,
            name="database",
            arguments=arguments,
            depends_on=(),
            outputs=(),
            rationale="Malformed plan-access regression fixture.",
        )
    else:
        item = resource("database", resource_type, arguments)
    candidate = (
        GeneratedDeploymentProposal.model_construct(
            contract_version="1.1",
            source_revision="revision-1",
            context_digest="a" * 64,
            resources=(item,),
            requirements=WorkloadRequirements(region=REGION),
        )
        if any(isinstance(value, str) and "${" in value for value in arguments.values())
        else proposal(item)
    )
    with pytest.raises(NovaPlanAccessError, match="RDS identifier"):
        build_nova_plan_access_policy(candidate, account_id=ACCOUNT_ID, region=REGION)


def test_rds_identifier_reference_must_target_same_declared_resource_family():
    instance = resource(
        "database", "aws_db_instance", {"identifier": "app-db"},
        outputs=(GeneratedOutput(name="identifier", value_type="resource_name"),),
    )
    cluster = resource(
        "cluster",
        "aws_rds_cluster",
        {
            "cluster_identifier": {
                "kind": "resource_reference",
                "resource_id": "database",
                "output_name": "identifier",
                "value_type": "resource_name",
            }
        },
    )
    with pytest.raises(NovaPlanAccessError, match="RDS identifier"):
        build_nova_plan_access_policy(
            proposal(instance, cluster), account_id=ACCOUNT_ID, region=REGION
        )


def test_rds_identifier_reference_is_bound_to_declared_typed_output():
    source = resource(
        "primary-db",
        "aws_db_instance",
        {"identifier": "app-db"},
        outputs=(GeneratedOutput(name="identifier", value_type="resource_name"),),
    )
    replica = resource(
        "replica-db",
        "aws_db_instance",
        {
            "identifier": {
                "kind": "resource_reference",
                "resource_id": "primary-db",
                "output_name": "identifier",
                "value_type": "resource_name",
            }
        },
    )
    policy = build_nova_plan_access_policy(
        proposal(source, replica), account_id=ACCOUNT_ID, region=REGION
    )
    allow = next(
        item
        for item in policy.document["Statement"]
        if item["Effect"] == "Allow" and "rds:DescribeDBInstances" in item["Action"]
    )
    assert allow["Resource"].count("arn:aws:rds:us-east-1:123456789012:db:app-db") == 1


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"name_prefix": "private-subnets-"},
        {"name": "default"},
        {"name": "1-private-subnets"},
        {"name": "private:subnets"},
        {"name": "private subnet group"},
        {"name": "private-subnets*"},
    ],
)
def test_rds_subnet_group_name_must_be_known_and_arn_safe(arguments):
    group = resource("database-subnets", "aws_db_subnet_group", arguments)
    with pytest.raises(NovaPlanAccessError, match="subnet-group name"):
        build_nova_plan_access_policy(proposal(group), account_id=ACCOUNT_ID, region=REGION)


def test_rds_subnet_group_name_rejects_model_expression_at_plan_access_boundary():
    group = GeneratedResource.model_construct(
        resource_id="database-subnets",
        resource_type="aws_db_subnet_group",
        name="database_subnets",
        arguments={"name": "${var.subnet_group_name}"},
        depends_on=(),
        outputs=(),
        rationale="Malformed subnet-group access regression fixture.",
    )
    candidate = GeneratedDeploymentProposal.model_construct(
        contract_version="1.1",
        source_revision="revision-1",
        context_digest="a" * 64,
        resources=(group,),
        requirements=WorkloadRequirements(region=REGION),
    )
    with pytest.raises(NovaPlanAccessError, match="subnet-group name"):
        build_nova_plan_access_policy(candidate, account_id=ACCOUNT_ID, region=REGION)


def test_rds_subnet_group_reference_requires_same_family_declared_name_output():
    group = resource(
        "database-subnets",
        "aws_db_subnet_group",
        {"name": "private-subnets"},
        outputs=(GeneratedOutput(name="name", value_type="resource_name"),),
    )
    consumer = resource(
        "database-subnets-alias",
        "aws_db_subnet_group",
        {
            "name": {
                "kind": "resource_reference",
                "resource_id": "database-subnets",
                "output_name": "name",
                "value_type": "resource_name",
            }
        },
    )
    policy = build_nova_plan_access_policy(
        proposal(group, consumer), account_id=ACCOUNT_ID, region=REGION
    )
    allow = next(
        item
        for item in policy.document["Statement"]
        if item["Effect"] == "Allow" and "rds:DescribeDBSubnetGroups" in item["Action"]
    )
    assert allow["Resource"].count("arn:aws:rds:us-east-1:123456789012:subgrp:private-subnets") == 1


def test_rds_subnet_group_reference_rejects_wrong_resource_family():
    instance = resource(
        "database",
        "aws_db_instance",
        {"identifier": "app-db"},
        outputs=(GeneratedOutput(name="id", value_type="resource_name"),),
    )
    group = resource(
        "database-subnets",
        "aws_db_subnet_group",
        {
            "name": {
                "kind": "resource_reference",
                "resource_id": "database",
                "output_name": "id",
                "value_type": "resource_name",
            }
        },
    )
    with pytest.raises(NovaPlanAccessError, match="subnet-group name"):
        build_nova_plan_access_policy(
            proposal(instance, group), account_id=ACCOUNT_ID, region=REGION
        )


def test_unsupported_resource_type_fails_before_policy_creation():
    # Bypass the contract to isolate the plan-access allowlist. The contract
    # rejects this forged secret-reference output before a runner can use it.
    source = GeneratedResource.model_construct(
        resource_id="secret",
        resource_type="aws_secretsmanager_secret",
        name="secret",
        arguments={},
        depends_on=(),
        outputs=(GeneratedOutput(name="arn", value_type="secret_reference"),),
        rationale="Unsupported provider resource regression fixture.",
    )
    unsupported = GeneratedResource.model_construct(
        resource_id="secret-version",
        resource_type="aws_secretsmanager_secret_version",
        name="secret_version",
        arguments={
            "secret_id": {
                "kind": "resource_reference",
                "resource_id": "secret",
                "output_name": "arn",
                "value_type": "secret_reference",
            }
        },
        depends_on=(),
        outputs=(),
        rationale="Permission profile regression fixture.",
    )
    with pytest.raises(NovaPlanAccessError, match="unsupported plan resource types") as error:
        build_nova_plan_access_policy(
            GeneratedDeploymentProposal.model_construct(
                contract_version="1.1",
                source_revision="revision-1",
                context_digest="a" * 64,
                resources=(source, unsupported),
                requirements=WorkloadRequirements(region=REGION),
            ),
            account_id=ACCOUNT_ID,
            region=REGION,
        )
    assert error.value.unsupported_resource_types == (
        "aws_secretsmanager_secret",
        "aws_secretsmanager_secret_version",
    )


def test_name_prefix_without_exact_resource_name_fails_closed():
    resource_with_prefix = resource("queue", "aws_sqs_queue", {"name_prefix": "app-jobs-"})
    with pytest.raises(NovaPlanAccessError, match="resource name") as error:
        build_nova_plan_access_policy(
            proposal(resource_with_prefix), account_id=ACCOUNT_ID, region=REGION
        )
    assert error.value.resource_type == "aws_sqs_queue"
    assert error.value.argument_field == "name"
    assert "app-jobs-" not in str(error.value)


def test_ordinary_role_policy_cannot_use_an_arn_as_its_role_name():
    role = resource("role", "aws_iam_role", {"name": "app-role"},
                    outputs=(GeneratedOutput(name="arn", value_type="aws_arn"),))
    policy = resource("policy", "aws_iam_role_policy", {"role": {
        "kind": "resource_reference", "resource_id": "role", "output_name": "arn", "value_type": "aws_arn",
    }, "policy": "{}"})
    with pytest.raises(NovaPlanAccessError):
        build_nova_plan_access_policy(proposal(role, policy), account_id=ACCOUNT_ID, region=REGION)


def test_function_log_group_refresh_reads_stay_in_account_and_region():
    function = resource("function", "aws_lambda_function", {"function_name": "app-api"})
    logs = resource("logs", "aws_cloudwatch_log_group", {"name": "/aws/lambda/app-api"})
    policy = build_nova_plan_access_policy(proposal(function, logs), account_id=ACCOUNT_ID, region=REGION)
    statements = policy.document["Statement"]
    allowed = {action for item in statements if item["Effect"] == "Allow" for action in item["Action"]}
    # Refreshing an existing function and log group: log metadata and Lambda's
    # environment decrypt (confined to Lambda by the role ceiling).
    assert {"logs:DescribeLogGroups", "logs:ListTagsForResource", "kms:Decrypt"} <= allowed
    assert "kms:DescribeKey" not in allowed
    scope = next(item for item in statements if "NotResource" in item)["NotResource"]
    assert f"arn:aws:logs:{REGION}:{ACCOUNT_ID}:log-group:*" in scope
    assert f"arn:aws:kms:{REGION}:{ACCOUNT_ID}:key/*" in scope
    assert not any(arn.startswith(("arn:aws:logs:*", "arn:aws:kms:*")) for arn in scope)
    other = resource("logs", "aws_cloudwatch_log_group", {"name": "/aws/lambda/other"})
    with pytest.raises(NovaPlanAccessError):
        build_nova_plan_access_policy(proposal(function, other), account_id=ACCOUNT_ID, region=REGION)


def test_iam_role_path_feedback_targets_referenced_role_before_attachment_order():
    attachment = resource(
        "policy-attachment",
        "aws_iam_role_policy_attachment",
        {
            "role": {
                "kind": "resource_reference",
                "resource_id": "application-role",
                "output_name": "name",
                "value_type": "resource_name",
            },
            "policy_arn": "arn:aws:iam::aws:policy/ReadOnlyAccess",
        },
    )
    role = resource(
        "application-role",
        "aws_iam_role",
        {"name": "app-role", "path": "unsafe"},
        outputs=(GeneratedOutput(name="name", value_type="resource_name"),),
    )

    with pytest.raises(NovaPlanAccessError, match="IAM role path") as error:
        build_nova_plan_access_policy(
            proposal(attachment, role), account_id=ACCOUNT_ID, region=REGION
        )

    assert error.value.resource_type == "aws_iam_role"
    assert error.value.argument_field == "path"
    assert "unsafe" not in str(error.value)


def test_iam_role_name_feedback_targets_referenced_role_before_attachment_order():
    attachment = resource(
        "policy-attachment",
        "aws_iam_role_policy_attachment",
        {
            "role": {
                "kind": "resource_reference",
                "resource_id": "application-role",
                "output_name": "name",
                "value_type": "resource_name",
            },
            "policy_arn": "arn:aws:iam::aws:policy/ReadOnlyAccess",
        },
    )
    role = resource(
        "application-role",
        "aws_iam_role",
        {"name_prefix": "app-"},
        outputs=(GeneratedOutput(name="name", value_type="resource_name"),),
    )

    with pytest.raises(NovaPlanAccessError, match="resource name") as error:
        build_nova_plan_access_policy(
            proposal(attachment, role), account_id=ACCOUNT_ID, region=REGION
        )

    assert error.value.resource_type == "aws_iam_role"
    assert error.value.argument_field == "name"
    assert "app-" not in str(error.value)


def test_iam_policy_path_feedback_targets_referenced_policy_before_attachment_order():
    attachment = resource(
        "policy-attachment",
        "aws_iam_role_policy_attachment",
        {
            "role": {
                "kind": "resource_reference",
                "resource_id": "application-role",
                "output_name": "name",
                "value_type": "resource_name",
            },
            "policy_arn": {
                "kind": "resource_reference",
                "resource_id": "application-policy",
                "output_name": "name",
                "value_type": "resource_name",
            },
        },
    )
    role = resource(
        "application-role",
        "aws_iam_role",
        {"name": "app-role"},
        outputs=(GeneratedOutput(name="name", value_type="resource_name"),),
    )
    policy = resource(
        "application-policy",
        "aws_iam_policy",
        {"name": "app-policy", "path": "unsafe"},
        outputs=(GeneratedOutput(name="name", value_type="resource_name"),),
    )

    with pytest.raises(NovaPlanAccessError, match="IAM policy path") as error:
        build_nova_plan_access_policy(
            proposal(attachment, role, policy), account_id=ACCOUNT_ID, region=REGION
        )

    assert error.value.resource_type == "aws_iam_policy"
    assert error.value.argument_field == "path"
    assert "unsafe" not in str(error.value)


def test_plan_access_repair_codes_are_fixed_and_do_not_include_proposal_values():
    assert (
        nova_plan_access_repair_code(
            NovaPlanAccessError("proposal contains unsupported plan resource types")
        )
        == "unsupported_resource_type"
    )
    assert (
        nova_plan_access_repair_code(
            NovaPlanAccessError("resource name cannot be safely scoped")
        )
        == "unsafe_resource_scope"
    )
    assert (
        nova_plan_access_repair_code(
            NovaPlanAccessError("IAM role references must target a declared role")
        )
        == "unsafe_resource_reference"
    )
    assert nova_plan_access_repair_code(
        NovaPlanAccessError("customer-private-resource-name could not be scoped")
    ) is None


def test_policy_rejects_wrong_trusted_region():
    item = resource("storage", "aws_s3_bucket", {"bucket": "private-data-123"})
    with pytest.raises(NovaPlanAccessError, match="trusted region"):
        build_nova_plan_access_policy(proposal(item), account_id=ACCOUNT_ID, region="us-west-2")


def test_private_network_metadata_reads_are_proposal_and_region_scoped():
    vpc = resource("network", "aws_vpc", {"cidr_block": "10.42.0.0/16"})
    subnet = resource(
        "private-subnet", "aws_subnet", {"cidr_block": "10.42.1.0/24", "vpc_id": "vpc-new"}
    )
    group = resource("database-access", "aws_security_group", {"name": "db-access"})
    built = build_nova_plan_access_policy(
        proposal(vpc, subnet, group), account_id=ACCOUNT_ID, region=REGION
    )
    statements = built.document["Statement"]
    network_allow = next(
        item
        for item in statements
        if item["Effect"] == "Allow" and item.get("Action") == sorted(PLAN_NETWORK_METADATA_ACTIONS)
    )
    assert network_allow == {
        "Effect": "Allow",
        "Action": sorted(PLAN_NETWORK_METADATA_ACTIONS),
        "Resource": "*",
        "Condition": {"StringEquals": {"ec2:Region": REGION}},
    }
    region_deny = next(
        item
        for item in statements
        if item["Effect"] == "Deny" and item.get("Action") == sorted(PLAN_NETWORK_METADATA_ACTIONS)
    )
    assert region_deny["Condition"] == {"StringNotEquals": {"ec2:Region": REGION}}
    # A network-only proposal has no empty NotResource list and denies other
    # direct grants to the role session.
    assert not any(item.get("NotResource") == [] for item in statements)
    direct_grant_deny = next(
        item
        for item in statements
        if item["Effect"] == "Deny"
        and item.get("NotAction") == sorted(
            set(PLAN_NETWORK_METADATA_ACTIONS) | {"sts:GetCallerIdentity"}
        )
    )
    assert direct_grant_deny["Resource"] == "*"
    for mutation in (
        "ec2:RunInstances",
        "ec2:CreateVpc",
        "ec2:CreateSecurityGroup",
        "ec2:DeleteVpc",
    ):
        assert not any(
            item["Effect"] == "Allow"
            and any(fnmatchcase(mutation, pattern) for pattern in item["Action"])
            for item in statements
        )


def test_non_network_proposal_does_not_receive_ec2_metadata_access():
    item = resource("storage", "aws_s3_bucket", {"bucket": "private-data-123"})
    built = build_nova_plan_access_policy(proposal(item), account_id=ACCOUNT_ID, region=REGION)
    statements = built.document["Statement"]
    assert not any(
        statement["Effect"] == "Allow"
        and any(action in PLAN_NETWORK_METADATA_ACTIONS for action in statement.get("Action", []))
        for statement in statements
    )
    scope_deny = next(statement for statement in statements if "NotResource" in statement)
    assert scope_deny["NotAction"] == ["sts:GetCallerIdentity"]
    assert "arn:aws:s3:::private-data-123" in scope_deny["NotResource"]
