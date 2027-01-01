from __future__ import annotations

import json

import pytest
from davdeploy.nova_apply_access import (
    MAX_SESSION_POLICY_BYTES,
    NOVA_APPLY_ACCESS_POLICY_VERSION,
    NovaApplyAccessPolicyError,
    build_nova_apply_access_policy,
)

ACCOUNT = "123456789012"
REGION = "us-east-1"


def change(resource_type: str, actions: list[str], before=None, after=None) -> dict:
    return {
        "mode": "managed",
        "type": resource_type,
        "address": f"{resource_type}.example",
        "change": {"actions": actions, "before": before, "after": after},
    }


def policy(*changes: dict):
    return build_nova_apply_access_policy(
        {"resource_changes": list(changes)}, account_id=ACCOUNT, region=REGION
    )


def test_apply_scope_binds_supported_create_to_exact_bucket_and_operations():
    result = policy(change("aws_s3_bucket", ["create"], after={"bucket": "pilot-data"}))

    assert result.version == "nova-apply-plan-scope.v27"
    assert result.version == NOVA_APPLY_ACCESS_POLICY_VERSION
    allows = [
        statement
        for statement in result.document["Statement"]
        if statement["Effect"] == "Allow" and statement.get("Resource") != "*"
    ]
    assert len(allows) == 1
    assert allows[0]["Resource"] == "arn:aws:s3:::pilot-data"
    assert {
        "s3:CreateBucket",
        "s3:GetBucketLocation",
        "s3:GetBucketTagging",
        "s3:ListBucket",
        "s3:PutBucketTagging",
    } <= set(allows[0]["Action"])
    assert result.sha256
    exact_resource_deny = next(
        statement
        for statement in result.document["Statement"]
        if statement.get("Effect") == "Deny"
        and "NotAction" in statement
        and statement.get("Resource") == "arn:aws:s3:::pilot-data"
    )
    assert set(allows[0]["Action"]) <= set(exact_resource_deny["NotAction"])
    assert "sts:GetCallerIdentity" in exact_resource_deny["NotAction"]
    assert {
        "Effect": "Allow",
        "Action": "sts:GetCallerIdentity",
        "Resource": "*",
    } in result.document["Statement"]
    # This action is in the role's cross-service maximum profile but is not
    # allowed for this create plan. The explicit deny blocks direct session-
    # principal resource-policy grants that would bypass an implicit deny.
    assert "s3:PutBucketPolicy" not in allows[0]["Action"]
    assert "s3:PutBucketPolicy" not in exact_resource_deny["NotAction"]
    assert any(
        statement.get("Effect") == "Deny"
        and statement.get("NotAction") == "sts:GetCallerIdentity"
        and statement.get("NotResource") == ["arn:aws:s3:::pilot-data"]
        for statement in result.document["Statement"]
    )
    assert any(
        statement.get("Effect") == "Deny"
        and statement.get("Action") == "s3:*"
        and statement.get("Condition") == {
            "StringNotEquals": {"aws:ResourceAccount": ACCOUNT}
        }
        for statement in result.document["Statement"]
    )


def test_apply_scope_groups_identical_per_resource_action_denies():
    first_arn = f"arn:aws:sqs:{REGION}:{ACCOUNT}:first-queue"
    second_arn = f"arn:aws:sqs:{REGION}:{ACCOUNT}:second-queue"
    result = policy(
        change("aws_sqs_queue", ["create"], after={"name": "first-queue"}),
        change("aws_sqs_queue", ["create"], after={"name": "second-queue"}),
    )

    exact_denies = [
        statement
        for statement in result.document["Statement"]
        if statement.get("Effect") == "Deny"
        and statement.get("NotAction") != "sts:GetCallerIdentity"
        and isinstance(statement.get("Resource"), list)
    ]
    grouped = next(
        statement
        for statement in exact_denies
        if set(statement["Resource"]) == {first_arn, second_arn}
    )
    assert "sqs:DeleteQueue" not in grouped["NotAction"]
    assert "sqs:CreateQueue" in grouped["NotAction"]
    assert "sts:GetCallerIdentity" in grouped["NotAction"]


def test_apply_scope_uses_a_separate_action_deny_for_each_different_scope():
    result = policy(
        change("aws_sqs_queue", ["create"], after={"name": "created-queue"}),
        change("aws_sqs_queue", ["delete"], before={"name": "deleted-queue"}),
    )
    denies = [
        statement
        for statement in result.document["Statement"]
        if statement.get("Effect") == "Deny"
        and "NotAction" in statement
        and statement.get("Resource") != "*"
        and "NotResource" not in statement
    ]
    by_resource = {statement["Resource"]: set(statement["NotAction"]) for statement in denies}
    create_arn = f"arn:aws:sqs:{REGION}:{ACCOUNT}:created-queue"
    delete_arn = f"arn:aws:sqs:{REGION}:{ACCOUNT}:deleted-queue"
    assert set(by_resource) == {create_arn, delete_arn}
    assert "sqs:CreateQueue" in by_resource[create_arn]
    assert "sqs:DeleteQueue" not in by_resource[create_arn]
    assert "sqs:DeleteQueue" in by_resource[delete_arn]
    assert "sqs:CreateQueue" not in by_resource[delete_arn]
def test_apply_scope_fails_closed_when_mixed_plan_exceeds_sts_limit():
    with pytest.raises(NovaApplyAccessPolicyError, match="STS limit"):
        policy(
            change(
                "aws_s3_bucket",
                ["create"],
                after={"bucket": "davdeploy-apply-scope-test-bucket"},
            ),
            change(
                "aws_sqs_queue",
                ["create"],
                after={"name": "davdeploy-apply-scope-test-queue"},
            ),
            change(
                "aws_dynamodb_table",
                ["create"],
                after={"name": "davdeploy-apply-scope-test-table"},
            ),
        )


def test_apply_scope_fits_a_mixed_sqs_dynamodb_plan_under_sts_limit():
    result = policy(
        change(
            "aws_sqs_queue",
            ["create"],
            after={"name": "davdeploy-apply-scope-test-queue"},
        ),
        change(
            "aws_dynamodb_table",
            ["create"],
            after={"name": "davdeploy-apply-scope-test-table"},
        ),
    )
    encoded = json.dumps(result.document, sort_keys=True, separators=(",", ":")).encode()
    assert len(encoded) <= MAX_SESSION_POLICY_BYTES


def test_apply_scope_uses_before_and_after_arns_for_replacement():
    result = policy(
        change(
            "aws_dynamodb_table",
            ["delete", "create"],
            before={"name": "old-table"},
            after={"name": "new-table"},
        )
    )

    scoped = {
        statement["Resource"]: set(statement["Action"])
        for statement in result.document["Statement"]
        if statement["Effect"] == "Allow" and statement.get("Resource") != "*"
    }
    old_arn = f"arn:aws:dynamodb:{REGION}:{ACCOUNT}:table/old-table"
    new_arn = f"arn:aws:dynamodb:{REGION}:{ACCOUNT}:table/new-table"
    assert set(scoped) == {old_arn, new_arn}
    assert "dynamodb:DeleteTable" in scoped[old_arn]
    assert "dynamodb:CreateTable" not in scoped[old_arn]
    assert "dynamodb:CreateTable" in scoped[new_arn]
    assert "dynamodb:DeleteTable" not in scoped[new_arn]


def test_apply_scope_combines_actions_only_for_the_same_bucket():
    result = policy(
        change("aws_s3_bucket", ["update"], before={"bucket": "same"}, after={"bucket": "same"}),
        change(
            "aws_s3_bucket_versioning",
            ["update"],
            before={"bucket": "same"},
            after={"bucket": "same"},
        ),
    )

    allow = next(
        statement
        for statement in result.document["Statement"]
        if statement["Effect"] == "Allow" and statement.get("Resource") != "*"
    )
    assert allow["Resource"] == "arn:aws:s3:::same"
    assert "s3:PutBucketTagging" in allow["Action"]
    assert "s3:PutBucketVersioning" in allow["Action"]
    assert "s3:DeleteBucketPolicy" not in allow["Action"]


@pytest.mark.parametrize(
    ("resource_type", "expected_action"),
    [
        ("aws_s3_bucket_cors_configuration", "s3:PutBucketCORS"),
        ("aws_s3_bucket_lifecycle_configuration", "s3:PutLifecycleConfiguration"),
        ("aws_s3_bucket_ownership_controls", "s3:PutBucketOwnershipControls"),
        ("aws_s3_bucket_public_access_block", "s3:PutBucketPublicAccessBlock"),
        (
            "aws_s3_bucket_server_side_encryption_configuration",
            "s3:PutEncryptionConfiguration",
        ),
    ],
)
def test_s3_subresource_deletes_use_the_iam_put_permission(resource_type, expected_action):
    result = policy(
        change(
            resource_type,
            ["delete"],
            before={"bucket": "pilot-data"},
        )
    )

    allow = next(
        statement
        for statement in result.document["Statement"]
        if statement["Effect"] == "Allow" and statement.get("Resource") != "*"
    )
    assert expected_action in allow["Action"]
    assert not any(action.startswith("s3:DeleteBucket") for action in allow["Action"])


@pytest.mark.parametrize(
    "resource_change",
    [
        change("aws_lambda_function", ["create"], after={"function_name": "example"}),
        change("aws_s3_bucket", ["create"], after={"bucket": "*"}),
        change("aws_sqs_queue", ["create"], after={"name": "bad name"}),
        change("aws_s3_bucket", ["import"], after={"bucket": "example"}),
        change("aws_s3_bucket", ["read", "update"], after={"bucket": "example"}),
    ],
)
def test_apply_scope_rejects_unmapped_or_unscopable_changes(resource_change):
    with pytest.raises(NovaApplyAccessPolicyError):
        policy(resource_change)


def test_apply_scope_rejects_noop_only_plan():
    with pytest.raises(NovaApplyAccessPolicyError, match="no supported resource changes"):
        policy(change("aws_s3_bucket", ["no-op"], before={"bucket": "example"}))


def test_apply_scope_rejects_policy_over_the_sts_inline_size_limit():
    changes = [
        change("aws_s3_bucket", ["create"], after={"bucket": f"bucket-{index:03d}-long-name"})
        for index in range(50)
    ]
    with pytest.raises(NovaApplyAccessPolicyError, match="STS limit"):
        policy(*changes)


def test_apply_scope_rejects_unmapped_embedded_bucket_configuration():
    with pytest.raises(NovaApplyAccessPolicyError, match="embedded S3 bucket settings"):
        policy(
            change(
                "aws_s3_bucket",
                ["create"],
                after={"bucket": "pilot-data", "website": [{"index_document": "index.html"}]},
            )
        )


def test_apply_scope_rejects_forced_bucket_deletion():
    with pytest.raises(NovaApplyAccessPolicyError, match="forced S3 bucket deletion"):
        policy(
            change(
                "aws_s3_bucket",
                ["delete"],
                before={"bucket": "pilot-data", "force_destroy": True},
            )
        )


def _blueprint_plan(suffix="a" * 20, account="123456789012"):
    prefix = f"davdeploy-{suffix}"
    created = [
        ("aws_s3_bucket", {"bucket": f"davdeploy-{account}-{suffix}", "force_destroy": False}),
        ("aws_s3_bucket_versioning", {"bucket": None}),
        ("aws_dynamodb_table", {"name": f"{prefix}-table"}),
        ("aws_sqs_queue", {"name": f"{prefix}-queue"}),
        ("aws_iam_role", {"name": f"{prefix}-role"}),
        ("aws_iam_role_policy", {"name": f"{prefix}-runtime", "role": f"{prefix}-runtime"}),
        ("aws_cloudwatch_log_group", {"name": f"/aws/lambda/{prefix}-api"}),
        ("aws_lambda_function", {"function_name": f"{prefix}-api"}),
        ("aws_lambda_permission", {"function_name": f"{prefix}-api"}),
        ("aws_lambda_event_source_mapping", {"function_name": None}),
        ("aws_apigatewayv2_api", {"name": f"{prefix}-http"}),
        ("aws_apigatewayv2_route", {"api_id": None}),
        ("terraform_data", {}),
    ]
    return {"resource_changes": [
        {"address": f"{kind}.r{index}", "mode": "managed", "type": kind,
         "change": {"actions": ["create"], "before": None, "after": values}}
        for index, (kind, values) in enumerate(created)
    ]}


def test_blueprint_plan_is_scoped_to_its_trusted_tenant_prefix_under_the_sts_limit():
    from davdeploy.nova_apply_access import BlueprintApplyScope

    scope = BlueprintApplyScope("a" * 20, "sha256:" + "b" * 64)
    policy = build_nova_apply_access_policy(
        _blueprint_plan(), account_id="123456789012", region="us-east-1", blueprint_scope=scope
    )
    encoded = json.dumps(policy.document, sort_keys=True, separators=(",", ":"))
    assert len(encoded) <= 2048
    assert f"davdeploy-{'a' * 20}-*" in encoded and "davdeploy-123456789012-" + "a" * 20 in encoded
    deny = next(s for s in policy.document["Statement"] if s["Effect"] == "Deny" and "NotResource" in s)
    assert "arn:aws:*:us-east-1:123456789012:*" in deny["NotResource"]


def test_full_container_composition_stays_under_sts_limit_with_resource_scoped_grants():
    from davdeploy.nova_apply_access import BlueprintApplyScope, _container_scope_policy

    account, region, suffix = "123456789012", "ap-southeast-2", "a" * 20
    scope = BlueprintApplyScope(
        name_suffix=suffix, project_tag="sha256:" + "b" * 64, container=True,
        container_database=True, container_worker=True, container_cache=True,
        container_identity=True, container_file_storage=True,
    )
    policy = _container_scope_policy(account_id=account, region=region, scope=scope)
    encoded = json.dumps(policy, sort_keys=True, separators=(",", ":"))
    assert len(encoded) <= 2048
    assert not any(statement.get("Effect") == "Deny" for statement in policy["Statement"])

    wildcard_reads = [statement for statement in policy["Statement"]
                      if statement.get("Effect") == "Allow" and statement.get("Resource") == "*"
                      and "Condition" not in statement]
    assert len(wildcard_reads) == 1
    assert set(wildcard_reads[0]["Action"]) == {
        "ec2:Describe*", "logs:DescribeLogGroups", "rds:Describe*", "cognito-idp:ListUserPools",
        # AWS authorizes a task definition's reads and deregistration only against "*".
        "ecs:DeregisterTaskDefinition", "ecs:DescribeTaskDefinition", "ssm:DescribeParameters",
    }
    pool_creation = next(statement for statement in policy["Statement"]
                         if "cognito-idp:CreateUserPool" in statement.get("Action", []))
    assert pool_creation["Resource"] == "*"
    assert pool_creation["Condition"] == {
        "StringEquals": {"aws:RequestTag/DavDeployProject": scope.project_tag}
    }

    scoped_resources = [resource for statement in policy["Statement"]
                        for resource in (statement.get("Resource") if isinstance(statement.get("Resource"), list)
                                         else [statement.get("Resource")])]
    assert f"arn:aws:kms:{region}:{account}:key/*" in scoped_resources
    assert f"arn:aws:secretsmanager:{region}:{account}:secret:rds!cluster-*" in scoped_resources
    s3_resources = next(
        statement["Resource"] for statement in policy["Statement"]
        if isinstance(statement.get("Action"), list) and "s3:*" in statement["Action"]
    )
    assert f"arn:aws:s3:::davdeploy-{account}-{suffix}*" in s3_resources


@pytest.mark.parametrize(
    "mutate",
    [
        lambda plan: plan["resource_changes"][2]["change"]["after"].update(name="davdeploy-" + "c" * 20 + "-table"),
        lambda plan: plan["resource_changes"][0]["change"]["after"].update(bucket="someone-elses-bucket"),
        lambda plan: plan["resource_changes"][7]["change"]["after"].update(function_name="unrelated-api"),
        lambda plan: plan["resource_changes"].append({"address": "aws_iam_user.x", "mode": "managed", "type": "aws_iam_user",
                                                      "change": {"actions": ["create"], "before": None, "after": {"name": "x"}}}),
    ],
)
def test_blueprint_scope_rejects_resources_outside_the_tenant_prefix(mutate):
    from davdeploy.nova_apply_access import BlueprintApplyScope

    plan = _blueprint_plan()
    mutate(plan)
    with pytest.raises(NovaApplyAccessPolicyError):
        build_nova_apply_access_policy(
            plan, account_id="123456789012", region="us-east-1",
            blueprint_scope=BlueprintApplyScope("a" * 20, "sha256:" + "b" * 64),
        )


def test_blueprint_plan_without_trusted_scope_is_not_scoped():
    with pytest.raises(NovaApplyAccessPolicyError):
        build_nova_apply_access_policy(_blueprint_plan(), account_id="123456789012", region="us-east-1")


def test_star_only_actions_are_the_only_exemptions_from_the_regional_deny():
    """These authorize against "*" (the mapping get only once the mapping is gone)."""
    from davdeploy.nova_apply_access import BlueprintApplyScope, blueprint_apply_access_policy

    scope = BlueprintApplyScope(name_suffix="0123456789abcdef0123", project_tag="sha256:" + "a" * 64)
    for region in ("us-east-1", "ap-southeast-2"):
        document = blueprint_apply_access_policy(account_id="654654474502", region=region, scope=scope).document
        # Every input is fixed-length, so this is deterministic; ap-southeast-2
        # (the longest region name) is the tightest case.
        assert len(json.dumps(document, sort_keys=True, separators=(",", ":")).encode()) <= 2048
        slr = "arn:aws:iam::654654474502:role/aws-service-role/ops.apigateway*"
        named = next(s for s in document["Statement"] if isinstance(s.get("Action"), list) and "iam:*" in s["Action"])
        assert slr in named["Resource"]
        deny = next(s for s in document["Statement"] if s["Effect"] == "Deny" and "NotAction" in s)
        assert slr in deny["NotResource"]
        assert not any(r.endswith(":role/*") for r in deny["NotResource"])
        # A get of a deleted mapping (Terraform's destroy wait) authorizes against "*".
        assert deny["NotAction"] == [
            "lambda:CreateEventSourceMapping", "lambda:GetEventSourceMapping",
            "logs:DescribeLogGroups", "sts:GetCallerIdentity",
        ]
        mapping = next(s for s in document["Statement"] if s.get("Action") == "lambda:*" and "Condition" in s)
        assert "*" in mapping["Resource"]
        assert mapping["Condition"] == {"StringLikeIfExists": {"lambda:FunctionArn": (
            f"arn:aws:lambda:{region}:654654474502:function:davdeploy-0123456789abcdef0123-*")}}


def test_role_ceiling_allows_only_the_api_gateway_service_linked_role_create():
    from davdeploy.nova_apply_access import build_nova_apply_role_policy

    role = "arn:aws:iam::654654474502:role/davdeployNovaApply-3964addb-9f00-4c87-b829-2c3cd3b0b48c"
    statements = build_nova_apply_role_policy(role)["Statement"]
    grants = [s for s in statements if s["Effect"] == "Allow" and "iam:CreateServiceLinkedRole" in (
        [s["Action"]] if isinstance(s["Action"], str) else s["Action"])]
    assert grants == [{
        "Effect": "Allow",
        "Action": "iam:CreateServiceLinkedRole",
        "Resource": "arn:aws:iam::654654474502:role/aws-service-role/ops.apigateway.amazonaws.com/AWSServiceRoleForAPIGateway",
        "Condition": {"StringEquals": {"iam:AWSServiceName": "ops.apigateway.amazonaws.com"}},
    }, {
        # Aurora (the PostgreSQL blueprint) creates the RDS service-linked role on first use.
        "Effect": "Allow",
        "Action": "iam:CreateServiceLinkedRole",
        "Resource": "arn:aws:iam::654654474502:role/aws-service-role/rds.amazonaws.com/AWSServiceRoleForRDS",
        "Condition": {"StringEquals": {"iam:AWSServiceName": "rds.amazonaws.com"}},
    }]


def test_role_ceiling_bounds_stage_tagging_and_the_dynamodb_managed_key():
    from davdeploy.nova_apply_access import build_nova_apply_role_policy

    role = "arn:aws:iam::654654474502:role/davdeployNovaApply-3964addb-9f00-4c87-b829-2c3cd3b0b48c"
    statements = build_nova_apply_role_policy(role)["Statement"]
    apigateway = next(s for s in statements if "apigateway:POST" in s["Action"])
    assert {"apigateway:TagResource", "apigateway:UntagResource"} <= set(apigateway["Action"])
    kms = [s for s in statements if any(str(a).startswith("kms:") for a in (
        [s["Action"]] if isinstance(s.get("Action"), str) else s.get("Action") or []))]
    assert kms == [{
        "Effect": "Allow",
        "Action": ["kms:CreateGrant", "kms:DescribeKey"],
        "Resource": "*",
        "Condition": {"StringLike": {"kms:ViaService": "dynamodb.*.amazonaws.com"}},
    }, {
        # The provider's own read of the table key, bound to the managed alias.
        "Effect": "Allow",
        "Action": "kms:DescribeKey",
        "Resource": "*",
        "Condition": {"ForAnyValue:StringEquals": {"kms:ResourceAliases": "alias/aws/dynamodb"}},
    }, {
        # ACM reading its managed key, and granting CloudFront its use, while CloudFront checks a certificate.
        "Effect": "Allow",
        "Action": ["kms:CreateGrant", "kms:DescribeKey"],
        "Resource": "*",
        "Condition": {
            "StringLike": {"kms:ViaService": "acm.*.amazonaws.com"},
            "ForAnyValue:StringEquals": {"kms:ResourceAliases": "alias/aws/acm"},
        },
    }, {
        # Lambda's environment-variable encryption: via Lambda and its managed key only.
        "Effect": "Allow",
        "Action": ["kms:Decrypt", "kms:Encrypt"],
        "Resource": "*",
        "Condition": {
            "StringLike": {"kms:ViaService": "lambda.*.amazonaws.com"},
            "ForAnyValue:StringEquals": {"kms:ResourceAliases": "alias/aws/lambda"},
        },
    }, {
        # Encrypted Aurora storage and its managed secret: only as RDS or Secrets Manager calls.
        "Effect": "Allow",
        "Action": ["kms:CreateGrant", "kms:Decrypt", "kms:DescribeKey", "kms:GenerateDataKey"],
        "Resource": "*",
        "Condition": {"StringLike": {"kms:ViaService": ["rds.*.amazonaws.com", "secretsmanager.*.amazonaws.com"]}},
    }]
    deny = statements[-1]
    assert deny["Effect"] == "Deny"
    assert {"kms:CreateGrant", "kms:DescribeKey"} <= set(deny["NotAction"])
    assert not {"kms:ScheduleKeyDeletion", "kms:PutKeyPolicy", "kms:ReEncryptFrom"} & set(deny["NotAction"])


def _relational_plan(*, sg_tag=None, extra=()):
    suffix, tag = "c" * 20, "sha256:" + "d" * 64
    prefix = f"davdeploy-{suffix}"
    tags = {"DavDeployProject": tag, "DavDeployManagedBy": "davdeploy"}
    rows = [
        ("aws_vpc", {"cidr_block": "10.204.0.0/16", "tags": tags}),
        ("aws_subnet", {"cidr_block": "10.204.1.0/24", "tags": tags}),
        ("aws_security_group", {"name": f"{prefix}-database", "tags": sg_tag or tags}),
        ("aws_db_subnet_group", {"name": f"{prefix}-database"}),
        ("aws_rds_cluster", {"cluster_identifier": f"{prefix}-database"}),
        ("aws_rds_cluster_instance", {"identifier": f"{prefix}-writer"}),
        ("aws_iam_role", {"name": f"{prefix}-runtime"}),
        ("aws_iam_role_policy", {"name": "database_secret_access", "role": f"{prefix}-runtime"}),
        ("aws_lambda_function", {"function_name": f"{prefix}-api"}),
        *extra,
    ]
    document = {"resource_changes": [
        {"address": f"{kind}.r{i}", "mode": "managed", "type": kind,
         "change": {"actions": ["create"], "before": None, "after": values}}
        for i, (kind, values) in enumerate(rows)
    ]}
    return document, suffix, tag


def test_relational_blueprint_plan_gets_the_rds_and_tagged_ec2_scope():
    import json as _json

    from davdeploy.nova_apply_access import (
        MAX_SESSION_POLICY_BYTES,
        BlueprintApplyScope,
        build_nova_apply_access_policy,
    )

    document, suffix, tag = _relational_plan()
    result = build_nova_apply_access_policy(
        document, account_id=ACCOUNT, region="us-east-1",
        blueprint_scope=BlueprintApplyScope(name_suffix=suffix, project_tag=tag),
    )
    statements = result.document["Statement"]
    services = statements[0]
    assert "rds:*" in services["Action"] and "dynamodb:*" not in services["Action"]
    assert f"arn:aws:rds:us-east-1:{ACCOUNT}:*:davdeploy-{suffix}-*" in services["Resource"]
    tagged = next(s for s in statements if s.get("Action") == ["apigateway:*", "ec2:*"])
    assert tagged["Condition"] == {"StringEqualsIfExists": {
        "aws:RequestTag/DavDeployProject": tag, "aws:ResourceTag/DavDeployProject": tag,
    }}
    encoded = _json.dumps(result.document, sort_keys=True, separators=(",", ":")).encode()
    assert len(encoded) <= MAX_SESSION_POLICY_BYTES


@pytest.mark.parametrize("mutation", ["foreign_tag", "with_table"])
def test_relational_blueprint_plan_rejects_foreign_or_mixed_resources(mutation):
    from davdeploy.nova_apply_access import (
        BlueprintApplyScope,
        NovaApplyAccessPolicyError,
        build_nova_apply_access_policy,
    )

    if mutation == "foreign_tag":
        document, suffix, tag = _relational_plan(sg_tag={"DavDeployProject": "sha256:" + "e" * 64})
    else:
        document, suffix, tag = _relational_plan(
            extra=[("aws_dynamodb_table", {"name": f"davdeploy-{'c' * 20}-records"})]
        )
    with pytest.raises(NovaApplyAccessPolicyError):
        build_nova_apply_access_policy(
            document, account_id=ACCOUNT, region="us-east-1",
            blueprint_scope=BlueprintApplyScope(name_suffix=suffix, project_tag=tag),
        )


def test_role_ceiling_requires_the_ownership_tag_on_every_ec2_change():
    from davdeploy.nova_apply_access import build_nova_apply_role_policy

    role = "arn:aws:iam::654654474502:role/davdeployNovaApply-3964addb-9f00-4c87-b829-2c3cd3b0b48c"
    statements = build_nova_apply_role_policy(role)["Statement"]
    denies = [s for s in statements if s["Effect"] == "Deny" and "Condition" in s
              and any(str(a).startswith("ec2:") for a in ([s["Action"]] if isinstance(s["Action"], str) else s["Action"]))]
    covered = {a for s in denies for a in ([s["Action"]] if isinstance(s["Action"], str) else s["Action"])}
    assert {"ec2:CreateVpc", "ec2:CreateSubnet", "ec2:CreateSecurityGroup", "ec2:DeleteVpc",
            "ec2:DeleteSubnet", "ec2:DeleteSecurityGroup", "ec2:CreateTags"} <= covered
    assert not any("ec2:Authorize" in str(s.get("Action")) for s in statements)
    secret = next(s for s in statements if "secretsmanager:CreateSecret" in str(s.get("Action")))
    assert secret["Resource"].endswith(":secret:rds!cluster-*")
    assert secret["Condition"] == {"ForAnyValue:StringEquals": {"aws:CalledVia": "rds.amazonaws.com"}}


def test_ec2_request_tag_denies_never_cover_the_parent_vpc_of_a_subnet_or_security_group():
    # Live failure: CreateSubnet and CreateSecurityGroup also authorize against the
    # parent VPC, where aws:RequestTag is absent, so a "*" Null deny blocked them.
    from davdeploy.nova_apply_access import build_nova_apply_role_policy

    role = "arn:aws:iam::654654474502:role/davdeployNovaApply-3964addb-9f00-4c87-b829-2c3cd3b0b48c"
    for statement in build_nova_apply_role_policy(role)["Statement"]:
        null = (statement.get("Condition") or {}).get("Null", {})
        if statement["Effect"] != "Deny" or "aws:RequestTag/DavDeployProject" not in null:
            continue
        actions = {statement["Action"]} if isinstance(statement["Action"], str) else set(statement["Action"])
        resources = [statement["Resource"]] if isinstance(statement["Resource"], str) else statement["Resource"]
        assert "*" not in resources
        if actions & {"ec2:CreateSubnet", "ec2:CreateSecurityGroup"}:
            assert not any(resource.endswith(":vpc/*") for resource in resources)


def test_a_relational_plan_may_change_its_table_only_when_the_proposal_has_one():
    from davdeploy.nova_apply_access import (
        MAX_SESSION_POLICY_BYTES,
        BlueprintApplyScope,
        NovaApplyAccessPolicyError,
        build_nova_apply_access_policy,
    )

    document, suffix, tag = _relational_plan(
        extra=[("aws_dynamodb_table", {"name": f"davdeploy-{'c' * 20}-table"})])
    with pytest.raises(NovaApplyAccessPolicyError, match="relational and key-value"):
        build_nova_apply_access_policy(document, account_id=ACCOUNT, region="us-east-1",
                                       blueprint_scope=BlueprintApplyScope(name_suffix=suffix, project_tag=tag))
    result = build_nova_apply_access_policy(
        document, account_id=ACCOUNT, region="us-east-1",
        blueprint_scope=BlueprintApplyScope(name_suffix=suffix, project_tag=tag, relational=True,
                                            relational_table=True))
    assert {"dynamodb:*", "rds:*"} <= set(result.document["Statement"][0]["Action"])
    assert len(json.dumps(result.document, sort_keys=True, separators=(",", ":")).encode()) <= MAX_SESSION_POLICY_BYTES
    # Another tenant's table is still outside the scope.
    foreign, _, _ = _relational_plan(extra=[("aws_dynamodb_table", {"name": f"davdeploy-{'e' * 20}-table"})])
    with pytest.raises(NovaApplyAccessPolicyError, match="outside its tenant prefix"):
        build_nova_apply_access_policy(
            foreign, account_id=ACCOUNT, region="us-east-1",
            blueprint_scope=BlueprintApplyScope(name_suffix=suffix, project_tag=tag, relational=True,
                                                relational_table=True))
