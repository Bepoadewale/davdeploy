import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOOTSTRAP = ROOT / "infrastructure" / "terraform" / "terraform-operations-bootstrap"


def bootstrap_source() -> str:
    return "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted(BOOTSTRAP.glob("*.tf"))
    )


def test_bootstrap_reuses_existing_state_lock_and_oidc_provider() -> None:
    source = bootstrap_source()

    assert 'data "aws_s3_bucket" "state"' in source
    assert 'data "aws_dynamodb_table" "lock"' in source
    assert 'data "aws_iam_openid_connect_provider" "github"' in source
    assert 'resource "aws_iam_openid_connect_provider"' not in source


def test_bootstrap_separates_plan_and_apply_trust() -> None:
    source = bootstrap_source()

    assert '${var.github_oidc_repository_subject}:environment:terraform-plan' in source
    assert '${var.github_oidc_repository_subject}:environment:terraform-apply' in source
    assert 'default     = "repo:Bepoadewale@99020860/davdeploy@1391292548"' in source
    assert "sts:AssumeRoleWithWebIdentity" in source
    assert "AdministratorAccess" not in source
    assert "PowerUserAccess" not in source


def test_bootstrap_encrypts_and_expires_operational_artifacts() -> None:
    source = bootstrap_source()

    assert source.count('sse_algorithm     = "aws:kms"') == 2
    assert source.count("enable_key_rotation     = true") == 2
    assert 'resource "aws_s3_bucket_public_access_block" "plans"' in source
    assert 'resource "aws_s3_bucket_public_access_block" "releases"' in source
    assert "plan_retention_days" in source
    assert "release_retention_days" in source


def test_apply_role_is_limited_to_required_control_plane_services() -> None:
    source = bootstrap_source()

    assert 'resources = ["arn:${data.aws_partition.current.partition}:iam::${data.aws_caller_identity.current.account_id}:role/davdeploy-*"]' in source
    assert 'resources = ["arn:${data.aws_partition.current.partition}:lambda:${var.region}:${data.aws_caller_identity.current.account_id}:function:davdeploy-*"]' in source
    assert 'actions   = ["iam:CreateServiceLinkedRole"]' in source
    assert 'values   = ["rds.amazonaws.com"]' in source
    assert 'apigateway:${var.region}::/apis*' in source
    assert 'apigateway:${var.region}::/tags/arn%3Aaws%3Aapigateway%3A${var.region}%3A%3A%2Fv2%2Fapis%2F*' in source
    assert '"apigateway:TagResource", "apigateway:UntagResource"' in source
    assert '"secretsmanager:CreateSecret", "secretsmanager:TagResource"' in source
    assert 'secret:rds!cluster-*' in source


def test_nova_override_deny_policy_is_bootstrapped_without_expanding_apply_role() -> None:
    source = bootstrap_source()
    policy = source.split(
        'resource "aws_iam_policy" "nova_plan_only_start_build_overrides"', 1
    )[1].split('\nresource "', 1)[0]
    apply_permissions = source.split(
        'data "aws_iam_policy_document" "apply_backend"', 1
    )[1]
    keys_block = source.split("nova_plan_only_blocked_start_build_keys = [", 1)[1].split("]", 1)[0]
    keys = re.findall(r'"(codebuild:[^"]+)"', keys_block)
    expected_keys = [
        "codebuild:autoRetryLimit",
        "codebuild:source.buildspec",
        "codebuild:source",
        "codebuild:source.location",
        "codebuild:source.auth.resource",
        "codebuild:source.auth.type",
        "codebuild:source.insecureSsl",
        "codebuild:serviceRole",
        "codebuild:environment.image",
        "codebuild:environment.type",
        "codebuild:environment.computeType",
        "codebuild:environment.privilegedMode",
        "codebuild:environment.imagePullCredentialsType",
        "codebuild:environment.registryCredential",
        "codebuild:environment.certificate",
        "codebuild:environment.fleet.fleetArn",
        "codebuild:artifacts",
        "codebuild:secondaryArtifacts",
        "codebuild:secondarySources",
        "codebuild:encryptionKey",
        "codebuild:cache",
        "codebuild:logsConfig",
    ]

    assert 'name        = "nova-plan-only-start-build-overrides"' in policy
    assert "for condition_key in local.nova_plan_only_blocked_start_build_keys" in policy
    assert (
        'project/davdeploy-nova-plan-only"' in policy
        and '"ForAnyValue:StringNotEquals"' in policy
        and '"DAVDEPLOY_NOVA_PLAN_RUN_ID"' in policy
    )
    assert keys == expected_keys
    assert "iam:CreatePolicy" not in apply_permissions
    assert "iam:CreatePolicyVersion" not in apply_permissions

    policy_document = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Deny",
                "Action": ["codebuild:StartBuild"],
                "Resource": "arn:aws:codebuild:us-east-1:654654474502:project/davdeploy-nova-plan-only",
                "Condition": {"Null": {key: "false"}},
            }
            for key in keys
        ]
        + [
            {
                "Effect": "Deny",
                "Action": ["codebuild:StartBuild"],
                "Resource": "arn:aws:codebuild:us-east-1:654654474502:project/davdeploy-nova-plan-only",
                "Condition": {
                    "ForAnyValue:StringNotEquals": {
                        "codebuild:environment.environmentVariables.name": [
                            "DAVDEPLOY_NOVA_PLAN_RUN_ID"
                        ]
                    }
                },
            }
        ],
    }
    assert len(json.dumps(policy_document, separators=(",", ":"))) < 6144


def test_apply_role_can_manage_the_nova_plan_project_and_its_exact_log_group() -> None:
    source = bootstrap_source()
    project_create = source.split('sid    = "CodeBuildProjectCreate"', 1)[1].split(
        "statement {", 1
    )[0]
    project_lifecycle = source.split('sid    = "CodeBuildProjectLifecycle"', 1)[1].split(
        "statement {", 1
    )[0]
    nova_logs = source.split('sid    = "NovaPlanOnlyLogs"', 1)[1].split(
        "statement {", 1
    )[0]
    runtime_roles = source.split('sid    = "RuntimeRoles"', 1)[1].split(
        "statement {", 1
    )[0]

    # CreateProject has no project-level resource type; AWS supports it only
    # with Resource="*", so require the product and Terraform request tags.
    assert '"codebuild:CreateProject"' in project_create
    assert 'resources = ["*"]' in project_create
    assert 'variable = "aws:RequestTag/Product"' in project_create
    assert 'values   = ["davdeploy"]' in project_create
    assert 'variable = "aws:RequestTag/ManagedBy"' in project_create
    assert 'values   = ["Terraform"]' in project_create
    assert '"codebuild:UpdateProject"' in project_lifecycle
    assert '"codebuild:DeleteProject"' in project_lifecycle
    assert 'project/davdeploy-customer-executor' in project_lifecycle
    assert 'project/davdeploy-nova-*' in project_lifecycle
    # One prefix covers the plan-only and saved-plan-apply runners and their stream ARNs.
    assert 'log-group:/aws/codebuild/davdeploy-nova-*"' in nova_logs
    assert '"logs:CreateLogGroup"' in nova_logs
    assert '"logs:DeleteLogGroup"' in nova_logs
    assert '"logs:PutRetentionPolicy"' in nova_logs
    assert '"logs:ListTagsForResource"' in nova_logs
    assert 'log-group:/aws/codebuild/davdeploy-*' not in nova_logs
    assert '"iam:CreateRole"' in runtime_roles
    assert '"iam:PutRolePolicy"' in runtime_roles
    assert '"iam:PassRole"' in runtime_roles
    assert 'role/davdeploy-*' in runtime_roles


def test_apply_role_can_provision_only_the_nova_state_bucket_and_owned_key_alias() -> None:
    source = bootstrap_source()
    state_bucket = source.split('sid    = "ProvisionNovaTerraformStateBucket"', 1)[1].split(
        "statement {", 1
    )[0]
    alias = source.split('sid       = "CreateNovaTerraformStateAlias"', 1)[1].split(
        "statement {", 1
    )[0]
    key = source.split('sid       = "AttachNovaTerraformStateAliasToOwnedKey"', 1)[1].split(
        "statement {", 1
    )[0]

    assert '"s3:CreateBucket"' in state_bucket
    assert '"s3:PutBucketVersioning"' in state_bucket
    assert '"s3:PutEncryptionConfiguration"' in state_bucket
    assert '"s3:PutBucketPolicy"' in state_bucket
    assert 'arn:${data.aws_partition.current.partition}:s3:::davdeploy-tfstate-${data.aws_caller_identity.current.account_id}-${var.region}' in state_bucket
    assert 'variable = "s3:LocationConstraint"' in state_bucket
    assert '"s3:DeleteBucket"' not in state_bucket
    assert '"s3:GetObject"' not in state_bucket
    assert 'alias/davdeploy-nova-terraform-state' in alias
    assert '"kms:CreateAlias"' in alias
    assert '"kms:DeleteAlias"' not in alias
    assert 'key/*' in key
    assert 'variable = "aws:ResourceTag/Product"' in key
    assert 'values   = ["davdeploy"]' in key
    assert 'variable = "aws:ResourceTag/Purpose"' in key
    assert 'values   = ["nova-terraform-state"]' in key


def test_apply_customer_exports_bucket_managed_policy_is_narrowly_scoped() -> None:
    source = bootstrap_source()
    policy = source.split('resource "aws_iam_policy" "apply_customer_exports_bucket"', 1)[1].split(
        'resource "aws_iam_role_policy_attachment" "apply_customer_exports_bucket"', 1
    )[0]
    attachment = source.split(
        'resource "aws_iam_role_policy_attachment" "apply_customer_exports_bucket"', 1
    )[1].split("resource ", 1)[0]

    assert '"s3:CreateBucket"' in policy
    assert '"s3:PutBucketVersioning"' in policy
    assert '"s3:PutBucketOwnershipControls"' in policy
    assert '"s3:PutBucketPublicAccessBlock"' in policy
    assert '"s3:PutEncryptionConfiguration"' in policy
    assert '"s3:PutBucketPolicy"' in policy
    assert '"s3:PutLifecycleConfiguration"' in policy
    assert 'davdeploy-customer-exports-${data.aws_caller_identity.current.account_id}-${var.region}' in policy
    assert '"s3:LocationConstraint" = var.region' in policy
    assert '"s3:DeleteBucket"' not in policy
    assert '"s3:GetObject"' not in policy
    assert '"s3:PutObject"' not in policy
    assert 'role       = aws_iam_role.apply.name' in attachment
    assert 'policy_arn = aws_iam_policy.apply_customer_exports_bucket.arn' in attachment


def test_api_customer_data_lifecycle_managed_policy_is_prefix_scoped() -> None:
    source = bootstrap_source()
    policy = source.split(
        'resource "aws_iam_policy" "api_customer_data_lifecycle"', 1
    )[1].split('\nresource "aws_iam_policy"', 1)[0]

    assert 'name        = "davdeploy-api-customer-data-lifecycle"' in policy
    # Verification and the download link both read the exact version written.
    assert '"s3:GetObject", "s3:GetObjectVersion", "s3:PutObject"' in policy
    assert '"s3:ListBucketVersions"' in policy
    assert '"s3:DeleteObjectVersion"' in policy
    assert '"secretsmanager:DeleteSecret"' in policy
    assert 'davdeploy-customer-exports-${data.aws_caller_identity.current.account_id}-${var.region}/workspace-exports/*' in policy
    assert '"s3:prefix" = ["davdeploy/customer/*"]' in policy
    assert '"s3:prefix" = ["plans/nova-generated/*"]' in policy
    assert '"s3:prefix" = ["terraform-state/*"]' in policy
    assert 'arn:${data.aws_partition.current.partition}:s3:::${var.state_bucket_name}/davdeploy/customer/*' in policy
    assert 'secret:davdeploy/customer-connections/*' in policy
    assert 'Resource = "*"' not in policy


def test_apply_role_can_manage_only_davdeploy_aurora_cluster_parameter_groups() -> None:
    source = bootstrap_source()
    statement = source.split('sid    = "DavDeployClusterParameterGroups"', 1)[1].split(
        "statement {", 1
    )[0]

    assert '"rds:CreateDBClusterParameterGroup"' in statement
    assert '"rds:ModifyDBClusterParameterGroup"' in statement
    assert 'cluster-pg:davdeploy-aurora-postgresql*' in statement
    assert '"rds:DeleteDBClusterParameterGroup"' not in statement
    assert 'resources = ["*"]' not in statement


def test_plan_workflow_uses_one_production_cognito_domain() -> None:
    workflow = (ROOT / ".github" / "workflows" / "terraform-plan.yml").read_text(
        encoding="utf-8"
    )

    assert "TF_VAR_cognito_domain_prefix: ${{ vars.COGNITO_DOMAIN_PREFIX }}" in workflow
    assert "TF_VAR_aws_connection_template_url: ${{ vars.AWS_CONNECTION_TEMPLATE_URL }}" in workflow
    assert "TF_VAR_aws_connection_template_url; do" in workflow
    assert "inputs.environment" not in workflow
