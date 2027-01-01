locals {
  # Builds of different customers' plans and applies run side by side; a limit
  # of one refused every StartBuild while another customer's build ran, leaving
  # that run uncertain. One deployment's applies still serialize on its
  # Terraform state lock. The account allows 15 small Linux builds in all.
  nova_runner_concurrent_builds = 5
}

locals {
  name = "davdeploy"
  common_tags = {
    Product     = "davdeploy"
    Environment = "production"
    ManagedBy   = "Terraform"
  }
}

locals {
  nova_plan_only_project_name                = "${local.name}-nova-plan-only"
  nova_plan_only_input_key                   = "plans/nova-generated/requests/*/input.json"
  nova_plan_only_build_prefix                = "plans/nova-generated/builds/*"
  nova_plan_only_scoped_prefix               = "plans/nova-generated/builds/$${codebuild:buildArn}"
  nova_plan_only_build_input_key             = "${local.nova_plan_only_build_prefix}/input.json"
  nova_plan_only_build_result_key            = "${local.nova_plan_only_build_prefix}/result.json"
  nova_plan_only_build_saved_plan_key        = "${local.nova_plan_only_build_prefix}/org-????????????????????????????????/project-????????????????????????????????/revision-????????????????????????????????/*.tfplan"
  nova_plan_only_build_workspace_key         = "${local.nova_plan_only_build_prefix}/org-????????????????????????????????/project-????????????????????????????????/revision-????????????????????????????????/*.workspace.tar.gz"
  nova_plan_only_scoped_input_key            = "${local.nova_plan_only_scoped_prefix}/input.json"
  nova_plan_only_scoped_source_artifact_key  = "${local.nova_plan_only_scoped_prefix}/source-artifact.zip"
  nova_plan_only_scoped_result_key           = "${local.nova_plan_only_scoped_prefix}/result.json"
  nova_plan_only_scoped_saved_plan_key       = "${local.nova_plan_only_scoped_prefix}/org-*/project-*/revision-*/*.tfplan"
  nova_plan_only_scoped_workspace_key        = "${local.nova_plan_only_scoped_prefix}/org-*/project-*/revision-*/*.workspace.tar.gz"
  nova_exact_plan_apply_project_name         = "${local.name}-nova-saved-plan-apply"
  nova_exact_plan_apply_input_key            = "plans/nova-generated/apply-requests/*/input.json"
  nova_exact_plan_apply_build_scoped_prefix  = "plans/nova-generated/apply-builds/$${codebuild:buildArn}"
  nova_exact_plan_apply_scoped_result_key    = "${local.nova_exact_plan_apply_build_scoped_prefix}/result.json"
  nova_exact_plan_apply_scoped_plan_key      = "${local.nova_exact_plan_apply_build_scoped_prefix}/artifacts/*/saved.tfplan"
  nova_exact_plan_apply_scoped_workspace_key = "${local.nova_exact_plan_apply_build_scoped_prefix}/artifacts/*/execution-workspace.tar.gz"
}

data "aws_availability_zones" "available" {
  state = "available"
}

data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}

resource "aws_vpc" "database" {
  cidr_block           = "10.44.0.0/20"
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = merge(local.common_tags, { Name = "${local.name}-database" })
}

resource "aws_subnet" "database" {
  count             = 2
  vpc_id            = aws_vpc.database.id
  cidr_block        = cidrsubnet(aws_vpc.database.cidr_block, 4, count.index)
  availability_zone = data.aws_availability_zones.available.names[count.index]
  tags              = merge(local.common_tags, { Name = "${local.name}-database-${count.index + 1}" })
}

resource "aws_db_subnet_group" "control_plane" {
  name       = local.name
  subnet_ids = aws_subnet.database[*].id
  tags       = local.common_tags
}

resource "aws_rds_cluster_parameter_group" "control_plane" {
  name        = "${local.name}-aurora-postgresql${split(".", var.aurora_engine_version)[0]}"
  family      = "aurora-postgresql${split(".", var.aurora_engine_version)[0]}"
  description = "Aurora PostgreSQL parameters for the DavDeploy control plane"
  tags        = local.common_tags

  parameter {
    name         = "idle_session_timeout"
    value        = "900000"
    apply_method = "immediate"
  }
}

resource "aws_security_group" "database" {
  name        = "${local.name}-database"
  description = "Aurora has no network clients; application access uses the Data API"
  vpc_id      = aws_vpc.database.id
  tags        = local.common_tags
}

resource "aws_rds_cluster" "control_plane" {
  cluster_identifier              = local.name
  engine                          = "aurora-postgresql"
  engine_mode                     = "provisioned"
  engine_version                  = var.aurora_engine_version
  database_name                   = var.database_name
  master_username                 = "davdeploy_admin"
  manage_master_user_password     = true
  enable_http_endpoint            = true
  db_subnet_group_name            = aws_db_subnet_group.control_plane.name
  db_cluster_parameter_group_name = aws_rds_cluster_parameter_group.control_plane.name
  vpc_security_group_ids          = [aws_security_group.database.id]
  backup_retention_period         = 7
  preferred_backup_window         = "03:00-04:00"
  storage_encrypted               = true
  deletion_protection             = var.database_deletion_protection
  skip_final_snapshot             = false
  final_snapshot_identifier       = "${local.name}-final"
  # The new cluster parameter group requires a reboot before its settings take effect.
  apply_immediately               = true
  enabled_cloudwatch_logs_exports = ["postgresql"]

  serverlessv2_scaling_configuration {
    min_capacity             = var.aurora_min_capacity
    max_capacity             = var.aurora_max_capacity
    seconds_until_auto_pause = var.aurora_min_capacity == 0 ? var.aurora_seconds_until_auto_pause : null
  }

  tags = local.common_tags
}

resource "aws_rds_cluster_instance" "control_plane" {
  identifier         = "${local.name}-1"
  cluster_identifier = aws_rds_cluster.control_plane.id
  instance_class     = "db.serverless"
  engine             = aws_rds_cluster.control_plane.engine
  engine_version     = aws_rds_cluster.control_plane.engine_version
  tags               = local.common_tags
}

resource "aws_cognito_user_pool" "identity" {
  name                     = local.name
  user_pool_tier           = "ESSENTIALS"
  username_attributes      = ["email"]
  auto_verified_attributes = ["email"]
  # Cognito requires a password first factor before software-token MFA.
  mfa_configuration = "ON"

  software_token_mfa_configuration {
    enabled = true
  }

  sign_in_policy {
    allowed_first_auth_factors = ["PASSWORD"]
  }

  password_policy {
    minimum_length                   = 12
    require_lowercase                = true
    require_numbers                  = true
    require_symbols                  = true
    require_uppercase                = true
    temporary_password_validity_days = 7
  }

  email_configuration {
    email_sending_account  = var.ses_identity_arn == "" ? "COGNITO_DEFAULT" : "DEVELOPER"
    source_arn             = var.ses_identity_arn == "" ? null : var.ses_identity_arn
    from_email_address     = var.ses_identity_arn == "" ? null : var.ses_from_address
    reply_to_email_address = var.ses_identity_arn == "" ? null : var.ses_from_address
  }

  lambda_config {
    pre_sign_up = aws_lambda_function.cognito_link.arn
    kms_key_id  = aws_kms_key.cognito_email.arn

    custom_email_sender {
      lambda_arn     = aws_lambda_function.cognito_email_sender.arn
      lambda_version = "V1_0"
    }
  }

  deletion_protection = "ACTIVE"
  tags                = local.common_tags
}

resource "aws_cognito_user_pool_client" "frontend" {
  name         = "${local.name}-frontend"
  user_pool_id = aws_cognito_user_pool.identity.id

  generate_secret                      = false
  prevent_user_existence_errors        = "ENABLED"
  enable_token_revocation              = true
  read_attributes                      = ["email", "email_verified", "name"]
  supported_identity_providers         = var.google_identity_provider_enabled ? ["COGNITO", "Google"] : ["COGNITO"]
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = ["openid", "email", "profile"]
  callback_urls                        = ["${var.frontend_origin}/auth/callback"]
  logout_urls                          = [var.frontend_origin]
  explicit_auth_flows                  = ["ALLOW_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"]
  access_token_validity                = 15
  id_token_validity                    = 15
  refresh_token_validity               = 30

  token_validity_units {
    access_token  = "minutes"
    id_token      = "minutes"
    refresh_token = "days"
  }
}

resource "aws_cognito_user_pool_domain" "identity" {
  domain       = var.cognito_domain_prefix
  user_pool_id = aws_cognito_user_pool.identity.id
}

resource "aws_iam_role" "api" {
  name = "${local.name}-api"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "lambda.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
  tags = local.common_tags
}

resource "aws_iam_role_policy_attachment" "api_logs" {
  role       = aws_iam_role.api.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role_policy" "api" {
  name = "control-plane-access"
  role = aws_iam_role.api.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat([
      {
        Effect   = "Allow"
        Action   = ["rds-data:BatchExecuteStatement", "rds-data:BeginTransaction", "rds-data:CommitTransaction", "rds-data:ExecuteStatement", "rds-data:RollbackTransaction"]
        Resource = aws_rds_cluster.control_plane.arn
      },
      {
        Effect   = "Allow"
        Action   = ["secretsmanager:GetSecretValue"]
        Resource = aws_rds_cluster.control_plane.master_user_secret[0].secret_arn
      },
      {
        Effect   = "Allow"
        Action   = ["lambda:InvokeFunction"]
        Resource = aws_lambda_function.policy.arn
      },
      {
        Effect = "Allow"
        Action = ["sts:AssumeRole"]
        # The discovery role stays read-only. An execution role exists only
        # when a customer explicitly selected and acknowledged the separate
        # administrator-pilot connection path. Plan roles are granted only by
        # the separate verification and run-scoped credential-broker gates.
        Resource = [
          "arn:aws:iam::*:role/davdeployDiscovery-*",
          "arn:aws:iam::*:role/davdeployExecution-*",
        ]
      },
      {
        Effect   = "Allow"
        Action   = ["codebuild:BatchGetBuilds", "codebuild:StartBuild"]
        Resource = aws_codebuild_project.customer_executor.arn
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject"]
        Resource = ["arn:aws:s3:::${var.customer_execution_state_bucket}/davdeploy/customer/*"]
      },
      ],
      # Keep this gated list as a separate concat argument. Nesting it in the
      # base list produces a nested Statement array rather than a statement.
      var.enable_nova_plan_only_runner ? [{
        # The Nova planner reads only immutable Lambda ZIP versions produced by
        # the customer artifact builder; ordinary execution results keep their
        # existing object-read path.
        Effect   = "Allow"
        Action   = ["s3:GetObjectVersion"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::${var.customer_execution_state_bucket}/davdeploy/customer/*/projects/*/artifacts/*/*/lambda.zip"
      }] : [],
      [
        {
          # Customer runner results are encrypted. The control-plane worker needs
          # decrypt-only access to verify the immutable result artifact; it never
          # writes customer execution artifacts.
          Effect   = "Allow"
          Action   = ["kms:Decrypt"]
          Resource = var.customer_execution_kms_key_arns
        },
        {
          Effect = "Allow"
          Action = [
            "secretsmanager:CreateSecret",
            "secretsmanager:DescribeSecret",
            "secretsmanager:GetSecretValue",
            "secretsmanager:PutSecretValue",
          ]
          Resource = ["arn:aws:secretsmanager:${var.region}:${data.aws_caller_identity.current.account_id}:secret:davdeploy/customer-connections/*"]
        },
        {
          Effect = "Allow"
          Action = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
          Resource = [
            "arn:aws:bedrock:*::foundation-model/amazon.nova-2-lite-v1:0",
            "arn:aws:bedrock:${var.region}:${data.aws_caller_identity.current.account_id}:inference-profile/${var.nova_model_id}"
          ]
        }
      ],
      var.enable_nova_plan_role_verification ? [{
        # The API may verify only customer roles with the plan-only name prefix.
        # The customer role trust also requires this connection's ExternalId.
        Effect   = "Allow"
        Action   = ["sts:AssumeRole"]
        Resource = "arn:aws:iam::*:role/davdeployPlan-*"
        Condition = {
          StringLike = {
            "sts:ExternalId"      = "?*"
            "sts:RoleSessionName" = "davdeploy-plan-verify-*"
          }
        }
      }] : [],
      var.enable_nova_plan_credential_broker ? [{
        # Only the run-scoped broker can assume a customer plan role for the
        # exact active build. Its proposal-derived session policy is applied
        # to each AssumeRole call; this base grant stays off by default.
        Effect   = "Allow"
        Action   = ["sts:AssumeRole"]
        Resource = "arn:aws:iam::*:role/davdeployPlan-*"
        Condition = {
          StringLike = {
            "sts:ExternalId"      = "?*"
            "sts:RoleSessionName" = "davdeploy-nova-plan-*"
          }
        }
      }] : [],
      var.enable_nova_exact_plan_apply_credential_broker ? [{
        # Apply credentials are brokered only for the dedicated customer role,
        # never the legacy administrator-pilot execution role.
        Effect   = "Allow"
        Action   = ["sts:AssumeRole"]
        Resource = "arn:aws:iam::*:role/davdeployNovaApply-*"
        Condition = {
          StringLike = {
            "sts:ExternalId" = "?*"
            # Every session the broker names: a cross-account AssumeRole needs this
            # policy and the customer trust both to allow it.
            "sts:RoleSessionName" = [
              "davdeploy-apply-verify-*",
              "davdeploy-nova-apply-*",
              "davdeploy-nova-health-*",
            ]
          }
        }
      }] : [],
      var.github_app_credential_secret_arn == "" ? [] : [{
        Effect   = "Allow"
        Action   = ["secretsmanager:GetSecretValue"]
        Resource = var.github_app_credential_secret_arn
      }],
      # No statement for var.github_app_oauth_secret_arn: this role's inline policies are at
      # IAM's 10,240-byte aggregate limit, so that secret's own resource policy grants
      # davdeploy-api secretsmanager:GetSecretValue (set with the secret, outside Terraform).
      var.ses_identity_arn == "" ? [] : [{
        Effect   = "Allow"
        Action   = ["ses:SendEmail"]
        Resource = var.ses_identity_arn
      }],
      var.resend_invitation_parameter_name == "" ? [] : [{
        Effect   = "Allow"
        Action   = ["ssm:GetParameter"]
        Resource = "arn:aws:ssm:${var.region}:${data.aws_caller_identity.current.account_id}:parameter${var.resend_invitation_parameter_name}"
      }],
      [{
        Effect   = "Allow"
        Action   = ["ssm:GetParameter"]
        Resource = "arn:aws:ssm:${var.region}:${data.aws_caller_identity.current.account_id}:parameter/${local.name}/runtime-config"
      }],
      var.edge_origin_token_parameter_name == "" ? [] : [{
        Effect   = "Allow"
        Action   = ["ssm:GetParameter"]
        Resource = "arn:aws:ssm:${var.region}:${data.aws_caller_identity.current.account_id}:parameter${var.edge_origin_token_parameter_name}"
      }],
      var.enable_nova_plan_reviews ? [{
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:GetObjectVersion"]
        Resource = "arn:aws:s3:::${var.nova_plan_artifact_bucket}/plans/nova-generated/*"
      }] : [],
      var.enable_nova_terraform_state_storage && var.enable_nova_terraform_state_api ? [{
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:GetObjectVersion", "s3:PutObject"]
        Resource = "${aws_s3_bucket.nova_terraform_state[0].arn}/terraform-state/*"
      }] : [],
      var.enable_nova_terraform_state_storage && var.enable_nova_terraform_state_api ? [{
        Effect   = "Allow"
        Action   = ["kms:Decrypt", "kms:GenerateDataKey"]
        Resource = aws_kms_key.nova_terraform_state[0].arn
        Condition = {
          StringEquals = {
            "kms:ViaService"                   = "s3.${var.region}.amazonaws.com"
            "kms:EncryptionContext:aws:s3:arn" = aws_s3_bucket.nova_terraform_state[0].arn
          }
        }
      }] : [],
      var.enable_nova_plan_reviews ? [{
        # Recovery can inspect only the dedicated Nova plan and apply projects
        # (the dispatchers look up an existing build before starting one).
        # Starting builds is granted separately, with run-ID conditions.
        Effect = "Allow"
        Action = ["codebuild:ListBuildsForProject", "codebuild:BatchGetBuilds"]
        Resource = concat(
          ["arn:aws:codebuild:${var.region}:${data.aws_caller_identity.current.account_id}:project/${local.name}-nova-plan-only"],
          var.enable_nova_exact_plan_apply_runner ? ["arn:aws:codebuild:${var.region}:${data.aws_caller_identity.current.account_id}:project/${local.nova_exact_plan_apply_project_name}"] : [],
        )
      }] : [],
      var.enable_nova_plan_reviews ? [{
        # HeadObject on the exact staged request uses s3:GetObject. Keep it
        # limited to input.json; no ListBucket permission is granted, so a 403
        # for a missing key remains uncertain and requires explicit attempt abandonment.
        Effect   = "Allow"
        Action   = ["s3:GetObject"]
        Resource = "arn:aws:s3:::${var.nova_plan_artifact_bucket}/plans/nova-generated/requests/????????-????-????-????-????????????/input.json"
      }] : [],
      var.enable_nova_plan_reviews ? [{
        Effect   = "Allow"
        Action   = ["kms:Decrypt", "kms:GenerateDataKey"]
        Resource = var.nova_plan_kms_key_arn
        Condition = {
          StringEquals = {
            "kms:ViaService" = "s3.${var.region}.amazonaws.com"
            # The existing plans bucket enables S3 Bucket Keys, whose KMS
            # encryption context is the bucket ARN. S3 permissions above
            # independently restrict object access to the Nova prefix.
            "kms:EncryptionContext:aws:s3:arn" = "arn:aws:s3:::${var.nova_plan_artifact_bucket}"
          }
        }
      }] : []
    )
  })
}

resource "aws_iam_policy" "api_nova_plan_only_codebuild" {
  count = var.enable_nova_plan_only_runner ? 1 : 0

  # Managed, not inline: davdeploy-api's inline policies share one 10,240-byte cap (#1015).
  name        = "davdeploy-runtime-api-nova-plan-only-codebuild"
  description = "DavDeploy API access for the Nova plan-only codebuild"
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["codebuild:StartBuild"]
        Resource = aws_codebuild_project.nova_plan_only[0].arn
        Condition = {
          Null = {
            "codebuild:environment.environmentVariables.name"                             = "false"
            "codebuild:environment.environmentVariables/DAVDEPLOY_NOVA_PLAN_RUN_ID.value" = "false"
          }
          "ForAllValues:StringEquals" = {
            "codebuild:environment.environmentVariables.name" = ["DAVDEPLOY_NOVA_PLAN_RUN_ID"]
          }
          StringLike = {
            "codebuild:environment.environmentVariables/DAVDEPLOY_NOVA_PLAN_RUN_ID.value" = "?*"
          }
        }
      },
      {
        Effect   = "Allow"
        Action   = ["codebuild:BatchGetBuilds"]
        Resource = aws_codebuild_project.nova_plan_only[0].arn
      },
      {
        Effect   = "Deny"
        Action   = ["codebuild:StartBuild"]
        Resource = aws_codebuild_project.nova_plan_only[0].arn
        Condition = {
          "ForAnyValue:StringNotEquals" = {
            "codebuild:environment.environmentVariables.name" = ["DAVDEPLOY_NOVA_PLAN_RUN_ID"]
          }
        }
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "api_nova_plan_only_codebuild" {
  count = var.enable_nova_plan_only_runner ? 1 : 0

  role       = aws_iam_role.api.name
  policy_arn = aws_iam_policy.api_nova_plan_only_codebuild[0].arn
}

# Keep the explicit StartBuild override denies on a separate managed policy.
# The API role already has several inline policies, whose aggregate AWS limit
# is 10,240 bytes; the fixed deny list must not be removed to fit that limit.
data "aws_iam_policy" "api_nova_plan_only_start_build_overrides" {
  arn = "arn:${data.aws_partition.current.partition}:iam::${data.aws_caller_identity.current.account_id}:policy/nova-plan-only-start-build-overrides"
}

resource "aws_iam_role_policy_attachment" "api_nova_plan_only_start_build_overrides" {
  count = var.enable_nova_plan_only_runner ? 1 : 0

  role       = aws_iam_role.api.name
  policy_arn = data.aws_iam_policy.api_nova_plan_only_start_build_overrides.arn
}

# Spend alerts: assume customers' deploy roles in a spend-only session (the policy is
# created by the operations bootstrap, because the inline policies are at AWS's size limit).
data "aws_iam_policy" "api_spend_alerts" {
  arn = "arn:${data.aws_partition.current.partition}:iam::${data.aws_caller_identity.current.account_id}:policy/davdeploy-api-spend-alerts"
}

resource "aws_iam_role_policy_attachment" "api_spend_alerts" {
  role       = aws_iam_role.api.name
  policy_arn = data.aws_iam_policy.api_spend_alerts.arn
}

data "aws_iam_policy" "api_customer_data_lifecycle" {
  arn = "arn:${data.aws_partition.current.partition}:iam::${data.aws_caller_identity.current.account_id}:policy/davdeploy-api-customer-data-lifecycle"
}

resource "aws_iam_role_policy_attachment" "api_customer_data_lifecycle" {
  role       = aws_iam_role.api.name
  policy_arn = data.aws_iam_policy.api_customer_data_lifecycle.arn
}

data "aws_iam_policy" "api_nova_exact_plan_apply_codebuild" {
  count = var.enable_nova_exact_plan_apply_runner ? 1 : 0

  arn = "arn:${data.aws_partition.current.partition}:iam::${data.aws_caller_identity.current.account_id}:policy/nova-exact-plan-apply-codebuild"
}

resource "aws_iam_role_policy_attachment" "api_nova_exact_plan_apply_codebuild" {
  count = var.enable_nova_exact_plan_apply_runner ? 1 : 0

  role       = aws_iam_role.api.name
  policy_arn = data.aws_iam_policy.api_nova_exact_plan_apply_codebuild[0].arn
}

data "aws_iam_policy" "api_nova_exact_plan_apply_start_build_overrides" {
  count = var.enable_nova_exact_plan_apply_runner ? 1 : 0

  arn = "arn:${data.aws_partition.current.partition}:iam::${data.aws_caller_identity.current.account_id}:policy/nova-exact-plan-apply-start-build-overrides"
}

resource "aws_iam_role_policy_attachment" "api_nova_exact_plan_apply_start_build_overrides" {
  count = var.enable_nova_exact_plan_apply_runner ? 1 : 0

  role       = aws_iam_role.api.name
  policy_arn = data.aws_iam_policy.api_nova_exact_plan_apply_start_build_overrides[0].arn
}

# Managed (owned by terraform-operations-bootstrap): the API role's inline
# policies would otherwise exceed IAM's 10,240-byte per-role aggregate.
data "aws_iam_policy" "api_nova_exact_plan_apply_artifacts" {
  count = var.enable_nova_exact_plan_apply_runner ? 1 : 0

  arn = "arn:${data.aws_partition.current.partition}:iam::${data.aws_caller_identity.current.account_id}:policy/nova-exact-plan-apply-artifacts"
}

resource "aws_iam_role_policy_attachment" "api_nova_exact_plan_apply_artifacts" {
  count = var.enable_nova_exact_plan_apply_runner ? 1 : 0

  role       = aws_iam_role.api.name
  policy_arn = data.aws_iam_policy.api_nova_exact_plan_apply_artifacts[0].arn
}

resource "aws_iam_policy" "api_nova_plan_only_artifacts" {
  count = var.enable_nova_plan_only_runner ? 1 : 0

  # Managed, not inline: davdeploy-api's inline policies share one 10,240-byte cap (#1015).
  name        = "davdeploy-runtime-api-nova-plan-only-artifacts"
  description = "DavDeploy API access for the Nova plan-only artifacts"
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["s3:PutObject"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::${var.nova_plan_artifact_bucket}/${local.nova_plan_only_input_key}"
        Condition = {
          StringEquals = {
            "s3:x-amz-server-side-encryption"                = "aws:kms"
            "s3:x-amz-server-side-encryption-aws-kms-key-id" = var.nova_plan_kms_key_arn
          }
        }
      },
      {
        Effect   = "Allow"
        Action   = ["s3:PutObject"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::${var.nova_plan_artifact_bucket}/${local.nova_plan_only_build_input_key}"
        Condition = {
          StringEquals = {
            "s3:x-amz-server-side-encryption"                = "aws:kms"
            "s3:x-amz-server-side-encryption-aws-kms-key-id" = var.nova_plan_kms_key_arn
          }
        }
      },
      {
        # Stage source bytes under their exact plan-build prefix, encrypted by
        # the reviewed Nova plan key; CodeBuild can read only that same object.
        Effect   = "Allow"
        Action   = ["s3:PutObject"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::${var.nova_plan_artifact_bucket}/${local.nova_plan_only_scoped_source_artifact_key}"
        Condition = {
          StringEquals = {
            "s3:x-amz-server-side-encryption"                = "aws:kms"
            "s3:x-amz-server-side-encryption-aws-kms-key-id" = var.nova_plan_kms_key_arn
          }
        }
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::${var.nova_plan_artifact_bucket}/${local.nova_plan_only_build_result_key}"
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObjectVersion"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::${var.nova_plan_artifact_bucket}/${local.nova_plan_only_input_key}"
      },
      {
        # Recovery can inspect the current immutable build-input object and
        # read its exact version. Both actions are limited to that exact key.
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:GetObjectVersion"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::${var.nova_plan_artifact_bucket}/${local.nova_plan_only_build_input_key}"
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObjectVersion"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::${var.nova_plan_artifact_bucket}/${local.nova_plan_only_build_saved_plan_key}"
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObjectVersion"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::${var.nova_plan_artifact_bucket}/${local.nova_plan_only_build_workspace_key}"
      },
      {
        Effect   = "Allow"
        Action   = ["kms:GenerateDataKey"]
        Resource = var.nova_plan_kms_key_arn
        Condition = {
          StringEquals = {
            "kms:ViaService" = "s3.${var.region}.${data.aws_partition.current.dns_suffix}"
          }
          StringLike = {
            # The plans bucket enables S3 Bucket Keys, so KMS receives the bucket ARN.
            # Per-build isolation remains enforced by the S3 object Resource ARNs.
            "kms:EncryptionContext:aws:s3:arn" = "arn:${data.aws_partition.current.partition}:s3:::${var.nova_plan_artifact_bucket}"
          }
        }
      },
      {
        Effect   = "Allow"
        Action   = ["kms:Decrypt"]
        Resource = var.nova_plan_kms_key_arn
        Condition = {
          StringEquals = {
            "kms:ViaService" = "s3.${var.region}.${data.aws_partition.current.dns_suffix}"
          }
          StringLike = {
            "kms:EncryptionContext:aws:s3:arn" = "arn:${data.aws_partition.current.partition}:s3:::${var.nova_plan_artifact_bucket}"
          }
        }
      },
      {
        Effect   = "Allow"
        Action   = ["kms:Decrypt"]
        Resource = var.nova_plan_kms_key_arn
        Condition = {
          StringEquals = {
            "kms:ViaService" = "s3.${var.region}.${data.aws_partition.current.dns_suffix}"
          }
          StringLike = {
            "kms:EncryptionContext:aws:s3:arn" = "arn:${data.aws_partition.current.partition}:s3:::${var.nova_plan_artifact_bucket}"
          }
        }
      },
    ]
  })
}

resource "aws_iam_role_policy_attachment" "api_nova_plan_only_artifacts" {
  count = var.enable_nova_plan_only_runner ? 1 : 0

  role       = aws_iam_role.api.name
  policy_arn = aws_iam_policy.api_nova_plan_only_artifacts[0].arn
}

resource "aws_iam_role" "customer_executor" {
  name = "${local.name}-customer-executor"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "codebuild.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
  tags = merge(local.common_tags, { Purpose = "bounded-customer-terraform-execution" })
}

resource "aws_iam_role_policy" "customer_executor" {
  name = "bounded-customer-terraform-execution"
  role = aws_iam_role.customer_executor.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "*"
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject"]
        Resource = ["arn:aws:s3:::${var.artifact_bucket}/*"]
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject", "s3:ListBucket"]
        Resource = ["arn:aws:s3:::${var.customer_execution_state_bucket}", "arn:aws:s3:::${var.customer_execution_state_bucket}/davdeploy/customer/*"]
      },
      {
        Effect   = "Allow"
        Action   = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:DeleteItem", "dynamodb:DescribeTable"]
        Resource = "arn:aws:dynamodb:${var.region}:${data.aws_caller_identity.current.account_id}:table/${var.customer_execution_lock_table}"
      },
      {
        Effect   = "Allow"
        Action   = ["secretsmanager:GetSecretValue"]
        Resource = "arn:aws:secretsmanager:${var.region}:${data.aws_caller_identity.current.account_id}:secret:davdeploy/customer-connections/*"
      },
      {
        Effect   = "Allow"
        Action   = ["sts:AssumeRole"]
        Resource = "arn:aws:iam::*:role/davdeployExecution-*"
      },
      {
        Effect   = "Allow"
        Action   = ["kms:Decrypt", "kms:Encrypt", "kms:GenerateDataKey"]
        Resource = var.customer_execution_kms_key_arns
      }
    ]
  })
}

resource "aws_codebuild_project" "customer_executor" {
  name           = "${local.name}-customer-executor"
  description    = "Runs only reviewed DavDeploy customer Terraform runner archives."
  service_role   = aws_iam_role.customer_executor.arn
  build_timeout  = 60
  queued_timeout = 30

  artifacts { type = "NO_ARTIFACTS" }

  environment {
    compute_type                = "BUILD_GENERAL1_SMALL"
    image                       = "aws/codebuild/standard:7.0"
    type                        = "LINUX_CONTAINER"
    privileged_mode             = true
    image_pull_credentials_type = "CODEBUILD"
  }

  source {
    type      = "NO_SOURCE"
    buildspec = <<-EOT
      version: 0.2
      phases:
        install:
          commands:
            - test -n "$DAVDEPLOY_EXECUTION_ARTIFACT_S3_URI"
            - mkdir -p /tmp/davdeploy-executor
            - aws s3 cp "$DAVDEPLOY_EXECUTION_ARTIFACT_S3_URI" /tmp/davdeploy-executor/archive.zip --only-show-errors
            - unzip -q /tmp/davdeploy-executor/archive.zip -d /tmp/davdeploy-executor/source
            - export PATH="$PATH:/usr/local/bin"
            - terraform version || (curl -fsSL -o /tmp/terraform.zip https://releases.hashicorp.com/terraform/1.14.7/terraform_1.14.7_linux_amd64.zip && unzip -q /tmp/terraform.zip -d /usr/local/bin)
        build:
          commands:
            - cd /tmp/davdeploy-executor/source
            - bash scripts/customer-workload-dispatcher.sh
    EOT
  }

  tags = merge(local.common_tags, { Purpose = "bounded-customer-terraform-execution" })
}

# Customer container images build here and nowhere else. Docker needs a
# privileged build, so the project's role can only write its own logs: the
# Dockerfile cannot reach any DavDeploy or customer credential. The control
# plane hands it the source and one presigned upload URL for the run's own
# image key, and verifies the uploaded archive itself (nova_container_image_build.py).
locals {
  container_image_build_project_name = "${local.name}-nova-container-image-build"
}

resource "aws_cloudwatch_log_group" "container_image_build" {
  name              = "/aws/codebuild/${local.container_image_build_project_name}"
  retention_in_days = 14
  tags              = merge(local.common_tags, { Purpose = "isolated-container-image-build" })
}

resource "aws_iam_role" "container_image_build" {
  name = local.container_image_build_project_name
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "codebuild.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = {
        StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current.account_id }
        ArnEquals = {
          "aws:SourceArn" = "arn:${data.aws_partition.current.partition}:codebuild:${var.region}:${data.aws_caller_identity.current.account_id}:project/${local.container_image_build_project_name}"
        }
      }
    }]
  })
  tags = merge(local.common_tags, { Purpose = "isolated-container-image-build" })
}

resource "aws_iam_role_policy" "container_image_build" {
  name = "isolated-container-image-build-logs"
  role = aws_iam_role.container_image_build.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
      Resource = "${aws_cloudwatch_log_group.container_image_build.arn}:*"
    }]
  })
}

resource "aws_codebuild_project" "container_image_build" {
  name           = local.container_image_build_project_name
  description    = "Builds one customer Dockerfile into an OCI archive; holds no credentials."
  service_role   = aws_iam_role.container_image_build.arn
  build_timeout  = 30
  queued_timeout = 30

  artifacts { type = "NO_ARTIFACTS" }

  environment {
    compute_type                = "BUILD_GENERAL1_MEDIUM"
    image                       = "aws/codebuild/standard:7.0"
    type                        = "LINUX_CONTAINER"
    privileged_mode             = true
    image_pull_credentials_type = "CODEBUILD"
  }

  logs_config {
    cloudwatch_logs { group_name = aws_cloudwatch_log_group.container_image_build.name }
  }

  source {
    type      = "NO_SOURCE"
    buildspec = <<-EOT
      version: 0.2
      env:
        shell: bash
      phases:
        build:
          commands:
            - |
              set -euo pipefail
              [[ "$DAVDEPLOY_SOURCE_REPOSITORY" =~ ^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]]
              [[ "$DAVDEPLOY_SOURCE_COMMIT" =~ ^[a-f0-9]{40}$ ]]
              [[ "$DAVDEPLOY_SOURCE_PROVIDER" == "github_public" || "$DAVDEPLOY_SOURCE_PROVIDER" == "github_app" ]]
              if [[ "$DAVDEPLOY_SOURCE_PROVIDER" == "github_app" ]]; then test -n "$DAVDEPLOY_GITHUB_INSTALLATION_TOKEN"; fi
              [[ "$DAVDEPLOY_IMAGE_UPLOAD_URL" =~ ^https://[a-z0-9.-]+\.s3(\.[a-z0-9-]+)?\.amazonaws\.com/ ]]
              [[ "$DAVDEPLOY_IMAGE_MAX_BYTES" =~ ^[0-9]+$ ]]
              # Each DAVDEPLOY_STEP line names the step that runs next; the control plane
              # explains a failure from the last one (packaging_failures.py).
              echo "DAVDEPLOY_STEP source"
              git init -q /tmp/source
              git -C /tmp/source remote add origin "$DAVDEPLOY_SOURCE_REPOSITORY"
              if [[ "$DAVDEPLOY_SOURCE_PROVIDER" == "github_app" ]]; then
                git_auth="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$DAVDEPLOY_GITHUB_INSTALLATION_TOKEN" | base64 -w 0)"
                GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=http.https://github.com/.extraheader GIT_CONFIG_VALUE_0="$git_auth" git -C /tmp/source fetch -q --depth 1 origin "$DAVDEPLOY_SOURCE_COMMIT"
                unset git_auth DAVDEPLOY_GITHUB_INSTALLATION_TOKEN
              else
                git -C /tmp/source fetch -q --depth 1 origin "$DAVDEPLOY_SOURCE_COMMIT"
              fi
              git -C /tmp/source -c advice.detachedHead=false checkout -q FETCH_HEAD
              test "$(git -C /tmp/source rev-parse HEAD)" = "$DAVDEPLOY_SOURCE_COMMIT"
              echo "DAVDEPLOY_STEP dockerfile"
              test -f /tmp/source/Dockerfile && test ! -L /tmp/source/Dockerfile
              echo "DAVDEPLOY_STEP build"
              docker buildx create --name davdeploy --driver docker-container --driver-opt image=public.ecr.aws/vend/moby/buildkit:buildx-stable-1 --use >/dev/null
              docker buildx build --platform linux/amd64 --provenance=false --sbom=false --output type=oci,dest=/tmp/image.tar /tmp/source
              echo "DAVDEPLOY_STEP size"
              test "$(stat -c %s /tmp/image.tar)" -le "$DAVDEPLOY_IMAGE_MAX_BYTES"
              echo "DAVDEPLOY_STEP upload"
              curl -fsS --retry 3 -X PUT --upload-file /tmp/image.tar "$DAVDEPLOY_IMAGE_UPLOAD_URL"
              echo "uploaded $(sha256sum /tmp/image.tar | cut -c1-64)"
    EOT
  }

  tags = merge(local.common_tags, { Purpose = "isolated-container-image-build" })
}

# Customer builds run in the customer's own account, in the builders their DavDeploy
# connection stack creates (customer_builds.py). The API starts and reads them from
# a session of the connection's deploy role; the session policy narrows it to those
# builders and their logs. Cross-account, this identity policy must allow the
# session name as well as the role's trust.
resource "aws_iam_policy" "api_customer_builds" {
  name        = "davdeploy-runtime-api-customer-builds"
  description = "Let the DavDeploy API run customer builds in customer accounts through their deploy role"
  tags        = merge(local.common_tags, { Purpose = "customer-account-builds" })
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = ["sts:AssumeRole"]
      Resource  = "arn:${data.aws_partition.current.partition}:iam::*:role/davdeployNovaApply-*"
      Condition = { StringLike = { "sts:RoleSessionName" = "davdeploy-build-*" } }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "api_customer_builds" {
  role       = aws_iam_role.api.name
  policy_arn = aws_iam_policy.api_customer_builds.arn
}

# A failed packaging build is explained from its own log (packaging_failures.py).
# The grant is managed, owned by terraform-operations-bootstrap: davdeploy-api's
# inline policies are at IAM's 10,240-byte aggregate limit.
data "aws_iam_policy" "api_packaging_logs" {
  arn = "arn:${data.aws_partition.current.partition}:iam::${data.aws_caller_identity.current.account_id}:policy/davdeploy-api-packaging-logs"
}

resource "aws_iam_role_policy_attachment" "api_packaging_logs" {
  role       = aws_iam_role.api.name
  policy_arn = data.aws_iam_policy.api_packaging_logs.arn
}

resource "aws_iam_role_policy" "api_container_image_build" {
  name = "container-image-build"
  role = aws_iam_role.api.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["codebuild:BatchGetBuilds", "codebuild:StartBuild"]
        Resource = aws_codebuild_project.container_image_build.arn
      },
      {
        # PutObject only signs the builder's one upload URL; the reads verify it.
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:GetObjectVersion", "s3:PutObject"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::${var.customer_execution_state_bucket}/davdeploy/customer/*/projects/*/artifacts/*/*/image.tar"
      },
      {
        Effect    = "Allow"
        Action    = ["s3:ListBucketVersions"]
        Resource  = "arn:${data.aws_partition.current.partition}:s3:::${var.customer_execution_state_bucket}"
        Condition = { StringLike = { "s3:prefix" = ["davdeploy/customer/*/projects/*/artifacts/*/*/image.tar"] } }
      },
    ]
  })
}

# Customer static websites build here and nowhere else. The build runs the
# customer's own npm scripts, so the project's role can only write its own
# logs. The control plane hands it the source and one presigned upload URL for
# the run's own site key, and verifies the uploaded archive itself
# (nova_static_site_build.py).
locals {
  static_site_build_project_name = "${local.name}-nova-static-site-build"
}

resource "aws_cloudwatch_log_group" "static_site_build" {
  name              = "/aws/codebuild/${local.static_site_build_project_name}"
  retention_in_days = 14
  tags              = merge(local.common_tags, { Purpose = "isolated-static-site-build" })
}

resource "aws_iam_role" "static_site_build" {
  name = local.static_site_build_project_name
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "codebuild.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = {
        StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current.account_id }
        ArnEquals = {
          "aws:SourceArn" = "arn:${data.aws_partition.current.partition}:codebuild:${var.region}:${data.aws_caller_identity.current.account_id}:project/${local.static_site_build_project_name}"
        }
      }
    }]
  })
  tags = merge(local.common_tags, { Purpose = "isolated-static-site-build" })
}

resource "aws_iam_role_policy" "static_site_build" {
  name = "isolated-static-site-build-logs"
  role = aws_iam_role.static_site_build.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
      Resource = "${aws_cloudwatch_log_group.static_site_build.arn}:*"
    }]
  })
}

resource "aws_codebuild_project" "static_site_build" {
  name           = local.static_site_build_project_name
  description    = "Builds one customer static website into a tar archive; holds no credentials."
  service_role   = aws_iam_role.static_site_build.arn
  build_timeout  = 30
  queued_timeout = 30

  artifacts { type = "NO_ARTIFACTS" }

  environment {
    compute_type                = "BUILD_GENERAL1_MEDIUM"
    image                       = "aws/codebuild/amazonlinux-x86_64-standard:5.0"
    type                        = "LINUX_CONTAINER"
    privileged_mode             = false
    image_pull_credentials_type = "CODEBUILD"
  }

  logs_config {
    cloudwatch_logs { group_name = aws_cloudwatch_log_group.static_site_build.name }
  }

  source {
    type      = "NO_SOURCE"
    buildspec = <<-EOT
      version: 0.2
      env:
        shell: bash
      phases:
        install:
          runtime-versions:
            nodejs: 22
        build:
          commands:
            - |
              set -euo pipefail
              [[ "$DAVDEPLOY_SOURCE_REPOSITORY" =~ ^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]]
              [[ "$DAVDEPLOY_SOURCE_COMMIT" =~ ^[a-f0-9]{40}$ ]]
              [[ "$DAVDEPLOY_SOURCE_PROVIDER" == "github_public" || "$DAVDEPLOY_SOURCE_PROVIDER" == "github_app" ]]
              if [[ "$DAVDEPLOY_SOURCE_PROVIDER" == "github_app" ]]; then test -n "$DAVDEPLOY_GITHUB_INSTALLATION_TOKEN"; fi
              [[ "$DAVDEPLOY_SITE_UPLOAD_URL" =~ ^https://[a-z0-9.-]+\.s3(\.[a-z0-9-]+)?\.amazonaws\.com/ ]]
              [[ "$DAVDEPLOY_SITE_MAX_BYTES" =~ ^[0-9]+$ ]]
              # Each DAVDEPLOY_STEP line names the step that runs next (packaging_failures.py).
              echo "DAVDEPLOY_STEP source"
              git init -q /tmp/source
              git -C /tmp/source remote add origin "$DAVDEPLOY_SOURCE_REPOSITORY"
              if [[ "$DAVDEPLOY_SOURCE_PROVIDER" == "github_app" ]]; then
                git_auth="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$DAVDEPLOY_GITHUB_INSTALLATION_TOKEN" | base64 -w 0)"
                GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=http.https://github.com/.extraheader GIT_CONFIG_VALUE_0="$git_auth" git -C /tmp/source fetch -q --depth 1 origin "$DAVDEPLOY_SOURCE_COMMIT"
                unset git_auth DAVDEPLOY_GITHUB_INSTALLATION_TOKEN
              else
                git -C /tmp/source fetch -q --depth 1 origin "$DAVDEPLOY_SOURCE_COMMIT"
              fi
              git -C /tmp/source -c advice.detachedHead=false checkout -q FETCH_HEAD
              test "$(git -C /tmp/source rev-parse HEAD)" = "$DAVDEPLOY_SOURCE_COMMIT"
              cd /tmp/source
              SITE=.
              if [ -f package.json ] && node -e 'process.exit(((require("./package.json").scripts) || {}).build ? 0 : 1)'; then
                echo "DAVDEPLOY_STEP install"
                if [ -f package-lock.json ]; then npm ci --no-audit --no-fund; else npm install --no-audit --no-fund; fi
                echo "DAVDEPLOY_STEP build"
                npm run build
                SITE=""
                for candidate in dist build out public _site; do
                  if [ -f "$candidate/index.html" ] && [ ! -L "$candidate" ]; then SITE="$candidate"; break; fi
                done
              fi
              echo "DAVDEPLOY_STEP site-root"
              test -n "$SITE" && test -f "$SITE/index.html"
              echo "site root: $SITE"
              cd "$SITE"
              # Regular files only; hidden paths stay out, except .well-known.
              { find . -type f | sed 's|^\./||' | grep -Ev '(^|/)\.' || true
                find . -type f -path './.well-known/*' | sed 's|^\./||' | grep -Ev '^\.well-known/(.*/)?\.' || true
              } | grep -v '^node_modules/' | LC_ALL=C sort > /tmp/site.files
              echo "DAVDEPLOY_STEP files"
              test -s /tmp/site.files
              tar --no-recursion --owner=0 --group=0 --numeric-owner --mtime=@0 --format=gnu -cf /tmp/site.tar -T /tmp/site.files
              echo "DAVDEPLOY_STEP size"
              test "$(stat -c %s /tmp/site.tar)" -le "$DAVDEPLOY_SITE_MAX_BYTES"
              echo "DAVDEPLOY_STEP upload"
              curl -fsS --retry 3 -X PUT --upload-file /tmp/site.tar "$DAVDEPLOY_SITE_UPLOAD_URL"
              echo "uploaded $(wc -l < /tmp/site.files) files, $(sha256sum /tmp/site.tar | cut -c1-64)"
    EOT
  }

  tags = merge(local.common_tags, { Purpose = "isolated-static-site-build" })
}

resource "aws_iam_role_policy" "api_static_site_build" {
  name = "static-site-build"
  role = aws_iam_role.api.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["codebuild:BatchGetBuilds", "codebuild:StartBuild"]
        Resource = aws_codebuild_project.static_site_build.arn
      },
      {
        # PutObject only signs the builder's one upload URL; the reads verify it.
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:GetObjectVersion", "s3:PutObject"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::${var.customer_execution_state_bucket}/davdeploy/customer/*/projects/*/artifacts/*/*/site.tar"
      },
      {
        Effect    = "Allow"
        Action    = ["s3:ListBucketVersions"]
        Resource  = "arn:${data.aws_partition.current.partition}:s3:::${var.customer_execution_state_bucket}"
        Condition = { StringLike = { "s3:prefix" = ["davdeploy/customer/*/projects/*/artifacts/*/*/site.tar"] } }
      },
    ]
  })
}

resource "aws_iam_role" "nova_plan_only" {
  count = var.enable_nova_plan_only_runner ? 1 : 0

  name = "${local.name}-nova-plan-only"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "codebuild.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = {
        StringEquals = {
          "aws:SourceAccount" = data.aws_caller_identity.current.account_id
        }
        ArnEquals = {
          "aws:SourceArn" = "arn:${data.aws_partition.current.partition}:codebuild:${var.region}:${data.aws_caller_identity.current.account_id}:project/${local.nova_plan_only_project_name}"
        }
      }
    }]
  })
  tags = merge(local.common_tags, { Purpose = "isolated-nova-plan-only-runner" })
}

resource "aws_iam_role_policy" "nova_plan_only" {
  count = var.enable_nova_plan_only_runner ? 1 : 0

  name = "isolated-nova-plan-only-artifacts"
  role = aws_iam_role.nova_plan_only[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.nova_plan_only[0].arn}:*"
      },
      {
        # AWS Price List queries are read-only public catalog lookups. Keep this
        # on DavDeploy's fixed planning role; customer plan-role credentials
        # must never be used to query or control billing APIs.
        Effect   = "Allow"
        Action   = ["pricing:GetProducts"]
        Resource = "*"
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:GetObjectVersion"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::${var.nova_plan_artifact_bucket}/${local.nova_plan_only_scoped_input_key}"
      },
      {
        # The plan runner reads one API-staged, build-scoped copy of the source ZIP.
        Effect   = "Allow"
        Action   = ["s3:GetObjectVersion"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::${var.nova_plan_artifact_bucket}/${local.nova_plan_only_scoped_source_artifact_key}"
      },
      {
        Effect   = "Allow"
        Action   = ["s3:PutObject"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::${var.nova_plan_artifact_bucket}/${local.nova_plan_only_scoped_result_key}"
        Condition = {
          StringEquals = {
            "s3:x-amz-server-side-encryption"                = "aws:kms"
            "s3:x-amz-server-side-encryption-aws-kms-key-id" = var.nova_plan_kms_key_arn
          }
        }
      },
      {
        Effect   = "Allow"
        Action   = ["s3:PutObject"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::${var.nova_plan_artifact_bucket}/${local.nova_plan_only_scoped_saved_plan_key}"
        Condition = {
          StringEquals = {
            "s3:x-amz-server-side-encryption"                = "aws:kms"
            "s3:x-amz-server-side-encryption-aws-kms-key-id" = var.nova_plan_kms_key_arn
          }
        }
      },
      {
        Effect   = "Allow"
        Action   = ["s3:PutObject"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::${var.nova_plan_artifact_bucket}/${local.nova_plan_only_scoped_workspace_key}"
        Condition = {
          StringEquals = {
            "s3:x-amz-server-side-encryption"                = "aws:kms"
            "s3:x-amz-server-side-encryption-aws-kms-key-id" = var.nova_plan_kms_key_arn
          }
        }
      },
      {
        Effect   = "Allow"
        Action   = ["kms:Decrypt"]
        Resource = var.nova_plan_kms_key_arn
        Condition = {
          StringEquals = {
            "kms:ViaService" = "s3.${var.region}.${data.aws_partition.current.dns_suffix}"
          }
          StringLike = {
            "kms:EncryptionContext:aws:s3:arn" = "arn:${data.aws_partition.current.partition}:s3:::${var.nova_plan_artifact_bucket}"
          }
        }
      },
      {
        Effect   = "Allow"
        Action   = ["kms:GenerateDataKey"]
        Resource = var.nova_plan_kms_key_arn
        Condition = {
          StringEquals = {
            "kms:ViaService" = "s3.${var.region}.${data.aws_partition.current.dns_suffix}"
          }
          StringLike = {
            "kms:EncryptionContext:aws:s3:arn" = "arn:${data.aws_partition.current.partition}:s3:::${var.nova_plan_artifact_bucket}"
          }
        }
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObjectVersion"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::${var.artifact_bucket}/${var.artifact_key}"
      },
      {
        Effect   = "Allow"
        Action   = ["kms:Decrypt"]
        Resource = var.nova_plan_runner_release_kms_key_arn
        Condition = {
          StringEquals = {
            "kms:ViaService" = "s3.${var.region}.${data.aws_partition.current.dns_suffix}"
          }
          StringLike = {
            "kms:EncryptionContext:aws:s3:arn" = [
              "arn:${data.aws_partition.current.partition}:s3:::${var.artifact_bucket}",
              "arn:${data.aws_partition.current.partition}:s3:::${var.artifact_bucket}/${var.artifact_key}",
            ]
          }
        }
      },
    ]
  })
}

resource "aws_iam_role" "nova_exact_plan_apply" {
  count = var.enable_nova_exact_plan_apply_runner ? 1 : 0

  name = "${local.name}-nova-saved-plan-apply"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "codebuild.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = {
        StringEquals = {
          "aws:SourceAccount" = data.aws_caller_identity.current.account_id
        }
        ArnEquals = {
          "aws:SourceArn" = "arn:${data.aws_partition.current.partition}:codebuild:${var.region}:${data.aws_caller_identity.current.account_id}:project/${local.nova_exact_plan_apply_project_name}"
        }
      }
    }]
  })
  tags = merge(local.common_tags, { Purpose = "isolated-nova-exact-plan-apply-runner" })
}

resource "aws_iam_role_policy" "nova_exact_plan_apply" {
  count = var.enable_nova_exact_plan_apply_runner ? 1 : 0

  name = "isolated-nova-exact-plan-apply-artifacts"
  role = aws_iam_role.nova_exact_plan_apply[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.nova_exact_plan_apply[0].arn}:*"
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:GetObjectVersion"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::${var.nova_plan_artifact_bucket}/${local.nova_exact_plan_apply_input_key}"
      },
      {
        Effect   = "Allow"
        Action   = ["s3:PutObject"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::${var.nova_plan_artifact_bucket}/${local.nova_exact_plan_apply_scoped_result_key}"
        Condition = {
          StringEquals = {
            "s3:x-amz-server-side-encryption"                = "aws:kms"
            "s3:x-amz-server-side-encryption-aws-kms-key-id" = var.nova_plan_kms_key_arn
          }
        }
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObjectVersion"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::${var.nova_plan_artifact_bucket}/${local.nova_exact_plan_apply_scoped_plan_key}"
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObjectVersion"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::${var.nova_plan_artifact_bucket}/${local.nova_exact_plan_apply_scoped_workspace_key}"
      },
      {
        # The approved container image or site archive, read by exact version and re-verified.
        Effect = "Allow"
        Action = ["s3:GetObject", "s3:GetObjectVersion"]
        Resource = [
          "arn:${data.aws_partition.current.partition}:s3:::${var.customer_execution_state_bucket}/davdeploy/customer/*/projects/*/artifacts/*/*/image.tar",
          "arn:${data.aws_partition.current.partition}:s3:::${var.customer_execution_state_bucket}/davdeploy/customer/*/projects/*/artifacts/*/*/site.tar",
        ]
      },
      {
        Effect   = "Allow"
        Action   = ["kms:Decrypt", "kms:GenerateDataKey"]
        Resource = var.nova_plan_kms_key_arn
        Condition = {
          StringEquals = {
            "kms:ViaService" = "s3.${var.region}.${data.aws_partition.current.dns_suffix}"
          }
          StringLike = {
            "kms:EncryptionContext:aws:s3:arn" = "arn:${data.aws_partition.current.partition}:s3:::${var.nova_plan_artifact_bucket}"
          }
        }
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObjectVersion"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::${var.artifact_bucket}/${var.artifact_key}"
      },
      {
        Effect   = "Allow"
        Action   = ["kms:Decrypt"]
        Resource = var.nova_plan_runner_release_kms_key_arn
        Condition = {
          StringEquals = {
            "kms:ViaService" = "s3.${var.region}.${data.aws_partition.current.dns_suffix}"
          }
          StringLike = {
            "kms:EncryptionContext:aws:s3:arn" = [
              "arn:${data.aws_partition.current.partition}:s3:::${var.artifact_bucket}",
              "arn:${data.aws_partition.current.partition}:s3:::${var.artifact_bucket}/${var.artifact_key}",
            ]
          }
        }
      },
      {
        Effect   = "Allow"
        Action   = ["execute-api:Invoke"]
        Resource = "${aws_apigatewayv2_api.control_plane.execution_arn}/*/POST/api/v1/nova-apply/credentials"
        Condition = {
          ArnLike = {
            "codebuild:BuildArn" = "arn:${data.aws_partition.current.partition}:codebuild:${var.region}:${data.aws_caller_identity.current.account_id}:build/${local.nova_exact_plan_apply_project_name}:*"
          }
        }
      },
      {
        Effect   = "Allow"
        Action   = ["execute-api:Invoke"]
        Resource = "${aws_apigatewayv2_api.control_plane.execution_arn}/*/POST/api/v1/nova-apply/input"
        Condition = {
          ArnLike = {
            "codebuild:BuildArn" = "arn:${data.aws_partition.current.partition}:codebuild:${var.region}:${data.aws_caller_identity.current.account_id}:build/${local.nova_exact_plan_apply_project_name}:*"
          }
        }
      },
      {
        Effect   = "Allow"
        Action   = ["execute-api:Invoke"]
        Resource = "${aws_apigatewayv2_api.control_plane.execution_arn}/*/POST/api/v1/terraform-state/credentials"
        Condition = {
          ArnLike = {
            "codebuild:BuildArn" = "arn:${data.aws_partition.current.partition}:codebuild:${var.region}:${data.aws_caller_identity.current.account_id}:build/${local.nova_exact_plan_apply_project_name}:*"
          }
        }
      },
    ]
  })
}

resource "aws_iam_role_policy" "nova_plan_credentials_bootstrap" {
  count = var.enable_nova_plan_credential_broker ? 1 : 0

  name = "nova-plan-credential-bootstrap"
  role = aws_iam_role.nova_plan_only[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["execute-api:Invoke"]
      Resource = "${aws_apigatewayv2_api.control_plane.execution_arn}/*/POST/api/v1/nova-plan/credentials"
      Condition = {
        ArnLike = {
          "codebuild:BuildArn" = "arn:${data.aws_partition.current.partition}:codebuild:${var.region}:${data.aws_caller_identity.current.account_id}:build/${local.nova_plan_only_project_name}:*"
        }
      }
    }]
  })
}

resource "aws_kms_key" "nova_terraform_state" {
  count = var.enable_nova_terraform_state_storage ? 1 : 0

  description             = "DavDeploy tenant-isolated Nova Terraform state"
  enable_key_rotation     = true
  deletion_window_in_days = 30
  tags                    = merge(local.common_tags, { Purpose = "nova-terraform-state" })

  lifecycle { prevent_destroy = true }
}

resource "aws_kms_alias" "nova_terraform_state" {
  count = var.enable_nova_terraform_state_storage ? 1 : 0

  name          = "alias/${local.name}-nova-terraform-state"
  target_key_id = aws_kms_key.nova_terraform_state[0].key_id
}

resource "aws_s3_bucket" "nova_terraform_state" {
  count = var.enable_nova_terraform_state_storage ? 1 : 0

  bucket        = "${local.name}-tfstate-${data.aws_caller_identity.current.account_id}-${var.region}"
  force_destroy = false
  tags          = merge(local.common_tags, { Purpose = "nova-terraform-state" })

  lifecycle { prevent_destroy = true }
}

resource "aws_s3_bucket_versioning" "nova_terraform_state" {
  count = var.enable_nova_terraform_state_storage ? 1 : 0

  bucket = aws_s3_bucket.nova_terraform_state[0].id
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "nova_terraform_state" {
  count = var.enable_nova_terraform_state_storage ? 1 : 0

  bucket = aws_s3_bucket.nova_terraform_state[0].id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.nova_terraform_state[0].arn
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_public_access_block" "nova_terraform_state" {
  count = var.enable_nova_terraform_state_storage ? 1 : 0

  bucket                  = aws_s3_bucket.nova_terraform_state[0].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "nova_terraform_state" {
  count = var.enable_nova_terraform_state_storage ? 1 : 0

  bucket = aws_s3_bucket.nova_terraform_state[0].id
  rule { object_ownership = "BucketOwnerEnforced" }
}

resource "aws_s3_bucket_policy" "nova_terraform_state" {
  count = var.enable_nova_terraform_state_storage ? 1 : 0

  bucket = aws_s3_bucket.nova_terraform_state[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource = [
        aws_s3_bucket.nova_terraform_state[0].arn,
        "${aws_s3_bucket.nova_terraform_state[0].arn}/*",
      ]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })
}

resource "aws_iam_role_policy" "nova_plan_only_state_bootstrap" {
  count = var.enable_nova_terraform_state_api ? 1 : 0

  name = "nova-plan-only-state-bootstrap"
  role = aws_iam_role.nova_plan_only[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["execute-api:Invoke"]
      Resource = "${aws_apigatewayv2_api.control_plane.execution_arn}/*/POST/api/v1/terraform-state/credentials"
      Condition = {
        ArnLike = {
          "codebuild:BuildArn" = "arn:${data.aws_partition.current.partition}:codebuild:${var.region}:${data.aws_caller_identity.current.account_id}:build/${local.nova_plan_only_project_name}:*"
        }
      }
    }]
  })
}

resource "aws_cloudwatch_log_group" "nova_plan_only" {
  count = var.enable_nova_plan_only_runner ? 1 : 0

  name              = "/aws/codebuild/${local.nova_plan_only_project_name}"
  retention_in_days = 14
  tags              = merge(local.common_tags, { Purpose = "isolated-nova-plan-only-runner" })
}

resource "aws_codebuild_project" "nova_plan_only" {
  count = var.enable_nova_plan_only_runner ? 1 : 0

  name                   = local.nova_plan_only_project_name
  description            = "Fixed Nova Terraform plan-only runner; remote state is opt-in, with no approval, apply, or destroy."
  service_role           = aws_iam_role.nova_plan_only[0].arn
  build_timeout          = 15
  queued_timeout         = 5
  concurrent_build_limit = local.nova_runner_concurrent_builds

  artifacts { type = "NO_ARTIFACTS" }

  environment {
    compute_type                = "BUILD_GENERAL1_SMALL"
    image                       = "aws/codebuild/standard:7.0"
    type                        = "LINUX_CONTAINER"
    privileged_mode             = false
    image_pull_credentials_type = "CODEBUILD"
    environment_variable {
      name  = "DAVDEPLOY_NOVA_PLAN_ARTIFACT_BUCKET"
      value = var.nova_plan_artifact_bucket
      type  = "PLAINTEXT"
    }
    environment_variable {
      name  = "DAVDEPLOY_NOVA_PLAN_KMS_KEY_ARN"
      value = var.nova_plan_kms_key_arn
      type  = "PLAINTEXT"
    }
    environment_variable {
      name  = "DAVDEPLOY_NOVA_PLAN_BUCKET_OWNER"
      value = data.aws_caller_identity.current.account_id
      type  = "PLAINTEXT"
    }
    environment_variable {
      name  = "DAVDEPLOY_CUSTOMER_EXECUTION_STATE_BUCKET"
      value = var.customer_execution_state_bucket
      type  = "PLAINTEXT"
    }
    environment_variable {
      name  = "DAVDEPLOY_NOVA_PLAN_PROJECT_NAME"
      value = local.nova_plan_only_project_name
      type  = "PLAINTEXT"
    }
    environment_variable {
      name  = "DAVDEPLOY_NOVA_PLAN_CREDENTIAL_BROKER_URL"
      value = var.enable_nova_plan_credential_broker ? "${aws_apigatewayv2_api.control_plane.api_endpoint}/api/v1/nova-plan/credentials" : ""
      type  = "PLAINTEXT"
    }
    environment_variable {
      name  = "DAVDEPLOY_TERRAFORM_STATE_BOOTSTRAP_URL"
      value = "${aws_apigatewayv2_api.control_plane.api_endpoint}/api/v1/terraform-state/credentials"
      type  = "PLAINTEXT"
    }
    environment_variable {
      name  = "DAVDEPLOY_TERRAFORM_STATE_ENABLED"
      value = tostring(var.enable_nova_terraform_state_api)
      type  = "PLAINTEXT"
    }
    environment_variable {
      name  = "DAVDEPLOY_TERRAFORM_STATE_API_URL"
      value = var.enable_nova_terraform_state_api ? var.nova_terraform_state_api_url : ""
      type  = "PLAINTEXT"
    }
    environment_variable {
      name  = "DAVDEPLOY_NOVA_PLAN_CODE_BUCKET"
      value = var.artifact_bucket
      type  = "PLAINTEXT"
    }
    environment_variable {
      name  = "DAVDEPLOY_NOVA_PLAN_CODE_KEY"
      value = var.artifact_key
      type  = "PLAINTEXT"
    }
    environment_variable {
      name  = "DAVDEPLOY_NOVA_PLAN_CODE_VERSION"
      value = coalesce(var.artifact_object_version, "disabled")
      type  = "PLAINTEXT"
    }
    environment_variable {
      name  = "DAVDEPLOY_NOVA_PLAN_CODE_BUCKET_OWNER"
      value = data.aws_caller_identity.current.account_id
      type  = "PLAINTEXT"
    }
  }

  source {
    type      = "NO_SOURCE"
    buildspec = <<-EOT
      version: 0.2
      env:
        variables:
          DAVDEPLOY_NOVA_PLAN_RUNNER_RELEASE_VERSION: "1"
      phases:
        install:
          runtime-versions:
            python: 3.12
          commands:
            - mkdir -p /tmp/davdeploy-nova-runner/code /tmp/davdeploy-nova-runner/terraform
            - aws s3api get-object --bucket "$DAVDEPLOY_NOVA_PLAN_CODE_BUCKET" --key "$DAVDEPLOY_NOVA_PLAN_CODE_KEY" --version-id "$DAVDEPLOY_NOVA_PLAN_CODE_VERSION" --expected-bucket-owner "$DAVDEPLOY_NOVA_PLAN_CODE_BUCKET_OWNER" /tmp/davdeploy-nova-runner/code.zip >/dev/null
            - unzip -q /tmp/davdeploy-nova-runner/code.zip -d /tmp/davdeploy-nova-runner/code
            - curl -fsSL -o /tmp/davdeploy-nova-runner/terraform.zip https://releases.hashicorp.com/terraform/1.14.7/terraform_1.14.7_linux_amd64.zip
            - echo "e8bbcefea8015156e04e2a325cde37a0b2fb761728bda548e2fe3b8ad7c18c96  /tmp/davdeploy-nova-runner/terraform.zip" | sha256sum --check --status
            - unzip -q /tmp/davdeploy-nova-runner/terraform.zip -d /tmp/davdeploy-nova-runner/terraform
            - chmod 700 /tmp/davdeploy-nova-runner/terraform/terraform
        build:
          commands:
            - PATH="/tmp/davdeploy-nova-runner/terraform:$PATH" PYTHONPATH="/tmp/davdeploy-nova-runner/code" python3.12 -m davdeploy.nova_plan_codebuild
    EOT
  }

  logs_config {
    cloudwatch_logs {
      group_name  = aws_cloudwatch_log_group.nova_plan_only[0].name
      stream_name = "build"
      status      = "ENABLED"
    }
    s3_logs { status = "DISABLED" }
  }

  tags = merge(local.common_tags, { Purpose = "isolated-nova-plan-only-runner" })
}

resource "aws_cloudwatch_log_group" "nova_exact_plan_apply" {
  count = var.enable_nova_exact_plan_apply_runner ? 1 : 0

  name              = "/aws/codebuild/${local.nova_exact_plan_apply_project_name}"
  retention_in_days = 14
  tags              = merge(local.common_tags, { Purpose = "isolated-nova-exact-plan-apply-runner" })
}

resource "aws_codebuild_project" "nova_exact_plan_apply" {
  count = var.enable_nova_exact_plan_apply_runner ? 1 : 0

  name                   = local.nova_exact_plan_apply_project_name
  description            = "Separate fixed CodeBuild boundary for exact approved-plan Nova apply; disabled by default."
  service_role           = aws_iam_role.nova_exact_plan_apply[0].arn
  build_timeout          = 120
  queued_timeout         = 5
  concurrent_build_limit = local.nova_runner_concurrent_builds

  artifacts { type = "NO_ARTIFACTS" }

  environment {
    compute_type                = "BUILD_GENERAL1_SMALL"
    image                       = "aws/codebuild/standard:7.0"
    type                        = "LINUX_CONTAINER"
    privileged_mode             = false
    image_pull_credentials_type = "CODEBUILD"
    environment_variable {
      name  = "DAVDEPLOY_NOVA_APPLY_ARTIFACT_BUCKET"
      value = var.nova_plan_artifact_bucket
      type  = "PLAINTEXT"
    }
    environment_variable {
      name  = "DAVDEPLOY_NOVA_APPLY_KMS_KEY_ARN"
      value = var.nova_plan_kms_key_arn
      type  = "PLAINTEXT"
    }
    environment_variable {
      name  = "DAVDEPLOY_NOVA_APPLY_BUCKET_OWNER"
      value = data.aws_caller_identity.current.account_id
      type  = "PLAINTEXT"
    }
    environment_variable {
      name  = "DAVDEPLOY_NOVA_APPLY_PROJECT_NAME"
      value = local.nova_exact_plan_apply_project_name
      type  = "PLAINTEXT"
    }
    environment_variable {
      name  = "DAVDEPLOY_NOVA_APPLY_INPUT_URL"
      value = "${aws_apigatewayv2_api.control_plane.api_endpoint}/api/v1/nova-apply/input"
      type  = "PLAINTEXT"
    }
    environment_variable {
      name  = "DAVDEPLOY_NOVA_APPLY_CREDENTIAL_BROKER_URL"
      value = "${aws_apigatewayv2_api.control_plane.api_endpoint}/api/v1/nova-apply/credentials"
      type  = "PLAINTEXT"
    }
    environment_variable {
      name  = "DAVDEPLOY_TERRAFORM_STATE_BOOTSTRAP_URL"
      value = "${aws_apigatewayv2_api.control_plane.api_endpoint}/api/v1/terraform-state/credentials"
      type  = "PLAINTEXT"
    }
    environment_variable {
      name  = "DAVDEPLOY_TERRAFORM_STATE_ENABLED"
      value = tostring(var.enable_nova_terraform_state_api)
      type  = "PLAINTEXT"
    }
    environment_variable {
      name  = "DAVDEPLOY_TERRAFORM_STATE_API_URL"
      value = var.enable_nova_terraform_state_api ? var.nova_terraform_state_api_url : ""
      type  = "PLAINTEXT"
    }
    environment_variable {
      name  = "DAVDEPLOY_NOVA_APPLY_CODE_BUCKET"
      value = var.artifact_bucket
      type  = "PLAINTEXT"
    }
    environment_variable {
      name  = "DAVDEPLOY_NOVA_APPLY_CODE_KEY"
      value = var.artifact_key
      type  = "PLAINTEXT"
    }
    environment_variable {
      name  = "DAVDEPLOY_NOVA_APPLY_CODE_VERSION"
      value = coalesce(var.artifact_object_version, "disabled")
      type  = "PLAINTEXT"
    }
    environment_variable {
      name  = "DAVDEPLOY_NOVA_APPLY_CODE_BUCKET_OWNER"
      value = data.aws_caller_identity.current.account_id
      type  = "PLAINTEXT"
    }
  }

  source {
    type      = "NO_SOURCE"
    buildspec = <<-EOT
      version: 0.2
      phases:
        install:
          runtime-versions:
            python: 3.12
          commands:
            - mkdir -p /tmp/davdeploy-nova-apply/code /tmp/davdeploy-nova-apply/terraform
            - aws s3api get-object --bucket "$DAVDEPLOY_NOVA_APPLY_CODE_BUCKET" --key "$DAVDEPLOY_NOVA_APPLY_CODE_KEY" --version-id "$DAVDEPLOY_NOVA_APPLY_CODE_VERSION" --expected-bucket-owner "$DAVDEPLOY_NOVA_APPLY_CODE_BUCKET_OWNER" /tmp/davdeploy-nova-apply/code.zip >/dev/null
            - unzip -q /tmp/davdeploy-nova-apply/code.zip -d /tmp/davdeploy-nova-apply/code
            - curl -fsSL -o /tmp/davdeploy-nova-apply/terraform.zip https://releases.hashicorp.com/terraform/1.14.7/terraform_1.14.7_linux_amd64.zip
            - echo "e8bbcefea8015156e04e2a325cde37a0b2fb761728bda548e2fe3b8ad7c18c96  /tmp/davdeploy-nova-apply/terraform.zip" | sha256sum --check --status
            - unzip -q /tmp/davdeploy-nova-apply/terraform.zip -d /tmp/davdeploy-nova-apply/terraform
            - chmod 700 /tmp/davdeploy-nova-apply/terraform/terraform
        build:
          commands:
            - PATH="/tmp/davdeploy-nova-apply/terraform:$PATH" PYTHONPATH="/tmp/davdeploy-nova-apply/code" python3.12 -m davdeploy.nova_apply_codebuild
    EOT
  }

  logs_config {
    cloudwatch_logs {
      group_name  = aws_cloudwatch_log_group.nova_exact_plan_apply[0].name
      stream_name = "build"
      status      = "ENABLED"
    }
    s3_logs { status = "DISABLED" }
  }

  tags = merge(local.common_tags, { Purpose = "isolated-nova-exact-plan-apply-runner" })
}

resource "aws_iam_role" "policy" {
  name = "${local.name}-policy"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "lambda.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
  tags = local.common_tags
}

resource "aws_iam_role_policy_attachment" "policy_logs" {
  role       = aws_iam_role.policy.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role" "cognito_link" {
  name = "${local.name}-cognito-link"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "lambda.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
  tags = local.common_tags
}

resource "aws_kms_key" "cognito_email" {
  description             = "DavDeploy Cognito custom-email sender code encryption"
  deletion_window_in_days = 30
  enable_key_rotation     = true
  tags                    = local.common_tags
}

resource "aws_iam_role" "cognito_email_sender" {
  name = "${local.name}-cognito-email-sender"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "lambda.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
  tags = local.common_tags
}

resource "aws_iam_role_policy_attachment" "cognito_email_sender_logs" {
  role       = aws_iam_role.cognito_email_sender.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role_policy" "cognito_email_sender" {
  name = "send-cognito-email-through-resend"
  role = aws_iam_role.cognito_email_sender.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat([
      {
        Effect   = "Allow"
        Action   = ["kms:Decrypt"]
        Resource = aws_kms_key.cognito_email.arn
      }
      ], var.resend_invitation_parameter_name == "" ? [] : [{
        Effect   = "Allow"
        Action   = ["ssm:GetParameter"]
        Resource = "arn:aws:ssm:${var.region}:${data.aws_caller_identity.current.account_id}:parameter${var.resend_invitation_parameter_name}"
    }])
  })
}

resource "aws_iam_role_policy_attachment" "cognito_link_logs" {
  role       = aws_iam_role.cognito_link.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role_policy" "cognito_link" {
  name = "link-verified-google-identities"
  role = aws_iam_role.cognito_link.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat([{
      Effect   = "Allow"
      Action   = ["cognito-idp:ListUsers", "cognito-idp:AdminLinkProviderForUser"]
      Resource = aws_cognito_user_pool.identity.arn
      }], var.turnstile_secret_parameter_name == "" ? [] : [{
      Effect   = "Allow"
      Action   = ["ssm:GetParameter"]
      Resource = "arn:${data.aws_partition.current.partition}:ssm:${var.region}:${data.aws_caller_identity.current.account_id}:parameter/${trimprefix(var.turnstile_secret_parameter_name, "/")}"
    }])
  })
}

locals {
  lambda_log_groups = toset(["api", "cognito-email-sender", "cognito-link", "migrate", "policy", "worker"])
}

resource "aws_cloudwatch_log_group" "lambda" {
  for_each          = local.lambda_log_groups
  name              = "/aws/lambda/${local.name}-${each.value}"
  retention_in_days = 14
  tags              = local.common_tags
}

resource "aws_cloudwatch_log_group" "api_gateway" {
  name              = "/aws/apigateway/${local.name}"
  retention_in_days = 30
  tags              = local.common_tags
}

import {
  for_each = toset(["api", "cognito-link", "migrate", "worker"])
  to       = aws_cloudwatch_log_group.lambda[each.value]
  id       = "/aws/lambda/${local.name}-${each.value}"
}

resource "aws_lambda_function" "policy" {
  function_name     = "${local.name}-policy"
  role              = aws_iam_role.policy.arn
  runtime           = "python3.12"
  handler           = "davdeploy.lambda_policy.handler"
  s3_bucket         = var.artifact_bucket
  s3_key            = var.artifact_key
  s3_object_version = var.artifact_object_version
  timeout           = 5
  memory_size       = 256
  tags              = local.common_tags
  depends_on        = [aws_cloudwatch_log_group.lambda]
}

resource "aws_lambda_function" "cognito_link" {
  function_name     = "${local.name}-cognito-link"
  role              = aws_iam_role.cognito_link.arn
  runtime           = "python3.12"
  handler           = "davdeploy.lambda_cognito_link.handler"
  s3_bucket         = var.artifact_bucket
  s3_key            = var.artifact_key
  s3_object_version = var.artifact_object_version
  timeout           = 10
  memory_size       = 256
  tags              = local.common_tags
  environment {
    variables = {
      DAVDEPLOY_TURNSTILE_SECRET_PARAMETER = var.turnstile_secret_parameter_name
    }
  }
  depends_on = [aws_cloudwatch_log_group.lambda]
}

resource "aws_lambda_function" "cognito_email_sender" {
  function_name     = "${local.name}-cognito-email-sender"
  role              = aws_iam_role.cognito_email_sender.arn
  runtime           = "python3.12"
  handler           = "davdeploy.lambda_cognito_email_sender.handler"
  s3_bucket         = var.artifact_bucket
  s3_key            = var.artifact_key
  s3_object_version = var.artifact_object_version
  timeout           = 15
  memory_size       = 256
  environment {
    variables = {
      DAVDEPLOY_COGNITO_EMAIL_KMS_KEY_ARN    = aws_kms_key.cognito_email.arn
      DAVDEPLOY_RESEND_API_KEY_SSM_PARAMETER = var.resend_invitation_parameter_name
      DAVDEPLOY_RESEND_FROM_ADDRESS          = "DavDeploy <notify@davdeploy.tech>"
      DAVDEPLOY_RESEND_REPLY_TO_ADDRESS      = "support@davdeploy.tech"
    }
  }
  tags       = local.common_tags
  depends_on = [aws_cloudwatch_log_group.lambda]
}

resource "aws_lambda_permission" "cognito_email_sender" {
  statement_id  = "AllowCognitoEmailSender"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.cognito_email_sender.function_name
  principal     = "cognito-idp.amazonaws.com"
  source_arn    = aws_cognito_user_pool.identity.arn
}

resource "aws_lambda_permission" "cognito_link" {
  statement_id  = "AllowCognito"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.cognito_link.function_name
  principal     = "cognito-idp.amazonaws.com"
  source_arn    = aws_cognito_user_pool.identity.arn
}

locals {
  # Every static control-plane setting. They are stored in the runtime config
  # SSM parameter, not the Lambda environment: the environment hit Lambda's 4 KB
  # limit (#1013), and it now holds only what must be read before the parameter.
  runtime_settings = merge(
    {
      DAVDEPLOY_HOSTED_MODE                                = "true"
      DAVDEPLOY_AURORA_CLUSTER_ARN                         = aws_rds_cluster.control_plane.arn
      DAVDEPLOY_DATABASE_SECRET_ARN                        = aws_rds_cluster.control_plane.master_user_secret[0].secret_arn
      DAVDEPLOY_ALLOWED_FRONTEND_ORIGINS                   = var.frontend_origin
      DAVDEPLOY_RATE_LIMIT_PER_MINUTE                      = tostring(var.application_rate_limit_per_minute)
      DAVDEPLOY_OIDC_ISSUER                                = "https://cognito-idp.${var.region}.amazonaws.com/${aws_cognito_user_pool.identity.id}"
      DAVDEPLOY_OIDC_AUDIENCE                              = aws_cognito_user_pool_client.frontend.id
      DAVDEPLOY_POLICY_FUNCTION_ARN                        = aws_lambda_function.policy.arn
      DAVDEPLOY_MODEL_PROVIDER                             = "bedrock"
      DAVDEPLOY_BEDROCK_MODEL_ID                           = var.nova_model_id
      DAVDEPLOY_NOVA_INPUT_PRICE_PER_MILLION_USD           = tostring(var.nova_input_price_per_million_usd)
      DAVDEPLOY_NOVA_OUTPUT_PRICE_PER_MILLION_USD          = tostring(var.nova_output_price_per_million_usd)
      DAVDEPLOY_NOVA_PRICING_CATALOG_VERSION               = var.nova_pricing_catalog_version
      DAVDEPLOY_EXECUTOR_MODE                              = "embedded_fixture"
      DAVDEPLOY_EMAIL_PROVIDER                             = var.resend_invitation_parameter_name != "" ? "resend" : (var.ses_identity_arn == "" ? "disabled" : "ses")
      DAVDEPLOY_ENABLE_SERVERLESS_API_HOSTED_CERTIFICATION = tostring(var.enable_serverless_api_hosted_certification)
      DAVDEPLOY_EDGE_ORIGIN_TOKEN_SSM_PARAMETER            = var.edge_origin_token_parameter_name
      DAVDEPLOY_FRONTEND_ORIGIN                            = var.frontend_origin
      DAVDEPLOY_CONNECTION_SECRET_BACKEND                  = "aws_secrets_manager"
      DAVDEPLOY_CONNECTION_SECRET_PREFIX                   = "davdeploy/customer-connections"
      DAVDEPLOY_AWS_LIVE_DISCOVERY_ENABLED                 = "true"
      DAVDEPLOY_DISCOVERY_BROKER_ROLE_ARN                  = aws_iam_role.api.arn
      DAVDEPLOY_EXECUTION_BROKER_ROLE_ARN                  = aws_iam_role.customer_executor.arn
      DAVDEPLOY_NOVA_PLAN_PROJECT                          = var.enable_nova_plan_only_runner ? aws_codebuild_project.nova_plan_only[0].name : ""
      DAVDEPLOY_NOVA_PLAN_ONLY_ROLE_ARN                    = var.enable_nova_plan_only_runner ? aws_iam_role.nova_plan_only[0].arn : ""
      DAVDEPLOY_TERRAFORM_STATE_ENABLED                    = tostring(var.enable_nova_terraform_state_api)
      DAVDEPLOY_TERRAFORM_STATE_API_URL                    = var.enable_nova_terraform_state_api ? var.nova_terraform_state_api_url : ""
      DAVDEPLOY_TERRAFORM_STATE_BUCKET                     = var.enable_nova_terraform_state_storage ? aws_s3_bucket.nova_terraform_state[0].bucket : ""
      DAVDEPLOY_TERRAFORM_STATE_KMS_KEY_ARN                = var.enable_nova_terraform_state_storage ? aws_kms_key.nova_terraform_state[0].arn : ""
      DAVDEPLOY_NOVA_PLAN_RUNNER_READY                     = tostring(var.enable_nova_plan_only_runner)
      DAVDEPLOY_NOVA_PLAN_ROLE_VERIFY_ENABLED              = tostring(var.enable_nova_plan_role_verification)
      DAVDEPLOY_NOVA_PLAN_CREDENTIAL_BROKER_ENABLED        = tostring(var.enable_nova_plan_credential_broker)
      DAVDEPLOY_CUSTOMER_EXECUTOR_PROJECT                  = aws_codebuild_project.customer_executor.name
      DAVDEPLOY_CONTAINER_IMAGE_BUILD_PROJECT              = aws_codebuild_project.container_image_build.name
      DAVDEPLOY_STATIC_SITE_BUILD_PROJECT                  = aws_codebuild_project.static_site_build.name
      DAVDEPLOY_CLOUD_EXECUTION_BACKEND                    = "codebuild"
      DAVDEPLOY_CLOUD_EXECUTION_COMMAND_ENABLED            = tostring(var.enable_customer_cloud_execution)
      DAVDEPLOY_ENABLE_APP_RUNNER_EXECUTION                = tostring(var.enable_customer_cloud_execution)
      DAVDEPLOY_CUSTOMER_EXECUTION_ARTIFACT_S3_URI         = "s3://${var.artifact_bucket}/${var.customer_execution_artifact_key}"
      DAVDEPLOY_CUSTOMER_EXECUTION_STATE_BUCKET            = var.customer_execution_state_bucket
      DAVDEPLOY_CUSTOMER_EXECUTION_LOCK_TABLE              = var.customer_execution_lock_table
      DAVDEPLOY_NOVA_PLAN_REVIEWS_ENABLED                  = tostring(var.enable_nova_plan_reviews)
      DAVDEPLOY_NOVA_PLAN_ARTIFACT_BUCKET                  = var.nova_plan_artifact_bucket
      DAVDEPLOY_NOVA_PLAN_KMS_KEY_ARN                      = var.nova_plan_kms_key_arn
      DAVDEPLOY_NOVA_PLAN_BUCKET_OWNER                     = data.aws_caller_identity.current.account_id
      DAVDEPLOY_WORKER_QUEUE_URL                           = aws_sqs_queue.worker.id
      DAVDEPLOY_GITHUB_APP_READ_ONLY                       = tostring(var.enable_github_app_read_only)
      DAVDEPLOY_GITHUB_APP_ID                              = var.github_app_id
      DAVDEPLOY_GITHUB_APP_CREDENTIAL_SECRET_ARN           = var.github_app_credential_secret_arn
      DAVDEPLOY_GITHUB_APP_OAUTH_SECRET_ARN                = var.github_app_oauth_secret_arn
      DAVDEPLOY_DAILY_BUILD_MINUTE_CAP                     = tostring(var.daily_build_minute_cap)
      DAVDEPLOY_CODEBUILD_PAUSE_POLICY_ARN                 = aws_iam_policy.codebuild_pause.arn
      DAVDEPLOY_API_ROLE_NAME                              = aws_iam_role.api.name
    },
    var.resend_invitation_parameter_name != "" ? {
      DAVDEPLOY_RESEND_API_KEY_SSM_PARAMETER = var.resend_invitation_parameter_name
      DAVDEPLOY_RESEND_FROM_ADDRESS          = "DavDeploy <notify@davdeploy.tech>"
      DAVDEPLOY_RESEND_REPLY_TO_ADDRESS      = "support@davdeploy.tech"
    } : {},
    var.resend_invitation_parameter_name == "" && var.ses_identity_arn != "" ? {
      DAVDEPLOY_SES_FROM_ADDRESS = var.ses_from_address
    } : {},
    var.enable_serverless_api_hosted_certification ? {
    } : {},
    # Set only when they differ from the application's defaults, to stay under
    # Lambda's 4 KB environment limit.
    var.database_name != "davdeploy" ? { DAVDEPLOY_DATABASE_NAME = var.database_name } : {},
    var.nova_intent_schema_repair_attempts != 1 ? {
      DAVDEPLOY_INTENT_SCHEMA_REPAIR_ATTEMPTS = tostring(var.nova_intent_schema_repair_attempts)
    } : {},
  )
  # Static, non-secret settings that no longer fit Lambda's 4 KB environment.
  # davdeploy.runtime_config loads them once at cold start (fail closed);
  # a real environment variable always wins over the parameter.
  runtime_config = merge(
    local.runtime_settings,
    {
      DAVDEPLOY_AWS_CONNECTION_TEMPLATE_URL = var.aws_connection_template_url
      # Where GitHub sends deploy-on-push webhooks: the public edge, which reaches this API.
      DAVDEPLOY_PUBLIC_API_URL = var.public_api_url
      # Keep export storage settings out of Lambda's nearly-full 4 KiB
      # environment. These non-secret values are loaded before app imports.
      DAVDEPLOY_CUSTOMER_DATA_EXPORT_BUCKET       = aws_s3_bucket.customer_data_exports.bucket
      DAVDEPLOY_CUSTOMER_DATA_EXPORT_BUCKET_OWNER = data.aws_caller_identity.current.account_id
    },
    var.aws_connect_template_url != "" ? { DAVDEPLOY_AWS_CONNECT_TEMPLATE_URL = var.aws_connect_template_url } : {},
    var.enable_nova_exact_plan_apply_runner ? {
      DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_PROJECT                   = aws_codebuild_project.nova_exact_plan_apply[0].name
      DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_ROLE_ARN                  = aws_iam_role.nova_exact_plan_apply[0].arn
      DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_RUNNER_READY              = tostring(var.enable_nova_exact_plan_apply_runner && var.enable_nova_exact_plan_apply_credential_broker)
      DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_CREDENTIAL_BROKER_ENABLED = tostring(var.enable_nova_exact_plan_apply_credential_broker)
      DAVDEPLOY_NOVA_APPLY_BUCKET_OWNER                         = data.aws_caller_identity.current.account_id
      DAVDEPLOY_NOVA_APPLY_KMS_KEY_ARN                          = var.nova_plan_kms_key_arn
    } : {},
    var.enable_nova_apply_role_onboarding ? {
      DAVDEPLOY_NOVA_APPLY_ROLE_SETUP_ENABLED = tostring(var.enable_nova_apply_role_onboarding)
      DAVDEPLOY_NOVA_APPLY_ROLE_TEMPLATE_URL  = var.nova_apply_role_template_url
      DAVDEPLOY_NOVA_APPLY_BROKER_ROLE_ARN    = aws_iam_role.api.arn
    } : {},
  )
  # What the Lambdas must read before the runtime config parameter. The SHA-256
  # fingerprint changes the environment whenever the parameter changes, so a
  # setting change still replaces running instances, and load_runtime_config
  # refuses a parameter that does not match it.
  runtime_environment = {
    DAVDEPLOY_HOSTED_MODE              = "true"
    DAVDEPLOY_RUNTIME_CONFIG_PARAMETER = aws_ssm_parameter.runtime_config.name
    DAVDEPLOY_RUNTIME_CONFIG_SHA256    = sha256(jsonencode(local.runtime_config))
    ALLOW_CLOUD_PLAN                   = tostring(var.enable_customer_cloud_execution)
    ALLOW_CLOUD_APPLY                  = tostring(var.enable_customer_cloud_execution)
  }
  # AWS measures the JSON form of the variables (quotes, colons and commas
  # included). jsonencode also escapes < and >, so this slightly overstates it.
  runtime_environment_size_bytes = length(jsonencode(local.runtime_environment))
  migration_environment = {
    DAVDEPLOY_HOSTED_MODE         = "true"
    DAVDEPLOY_AURORA_CLUSTER_ARN  = aws_rds_cluster.control_plane.arn
    DAVDEPLOY_DATABASE_SECRET_ARN = aws_rds_cluster.control_plane.master_user_secret[0].secret_arn
    DAVDEPLOY_DATABASE_NAME       = var.database_name
  }
}

resource "aws_ssm_parameter" "runtime_config" {
  name        = "/${local.name}/runtime-config"
  description = "Static, non-secret DavDeploy control-plane settings loaded at Lambda cold start."
  type        = "String"
  # Advanced holds 8 KB. It costs US$0.05 a month.
  tier  = "Advanced"
  value = jsonencode(local.runtime_config)
  tags  = local.common_tags

  lifecycle {
    precondition {
      condition     = length(jsonencode(local.runtime_config)) <= 7168
      error_message = "The runtime config parameter must leave 1 KB of headroom under the SSM Advanced tier's 8 KB."
    }
  }
}

resource "aws_lambda_function" "api" {
  function_name     = "${local.name}-api"
  role              = aws_iam_role.api.arn
  runtime           = "python3.12"
  handler           = "davdeploy.lambda_api.handler"
  s3_bucket         = var.artifact_bucket
  s3_key            = var.artifact_key
  s3_object_version = var.artifact_object_version
  timeout           = 29
  memory_size       = 1024
  depends_on        = [aws_cloudwatch_log_group.lambda]

  environment {
    variables = local.runtime_environment
  }
  lifecycle {
    precondition {
      condition     = local.runtime_environment_size_bytes <= 4000
      error_message = "The Lambda environment must leave at least 96 bytes of headroom under AWS's 4 KiB limit."
    }
  }
  tags = local.common_tags
}

resource "aws_lambda_function" "migrate" {
  function_name     = "${local.name}-migrate"
  role              = aws_iam_role.api.arn
  runtime           = "python3.12"
  handler           = "davdeploy.lambda_migrate.handler"
  s3_bucket         = var.artifact_bucket
  s3_key            = var.artifact_key
  s3_object_version = var.artifact_object_version
  timeout           = 300
  memory_size       = 1024
  depends_on        = [aws_cloudwatch_log_group.lambda]

  environment {
    variables = local.migration_environment
  }
  tags = local.common_tags
}

data "aws_iam_role" "terraform_apply" {
  name = "davdeploy-terraform-apply-github"
}

resource "aws_iam_role_policy" "terraform_apply_migrations" {
  name = "invoke-davdeploy-release-migrations"
  role = data.aws_iam_role.terraform_apply.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["lambda:InvokeFunction"]
      Resource = aws_lambda_function.migrate.arn
    }]
  })
}

resource "aws_apigatewayv2_api" "control_plane" {
  name          = local.name
  protocol_type = "HTTP"

  cors_configuration {
    allow_credentials = false
    allow_headers     = ["Authorization", "Content-Type", "Idempotency-Key"]
    allow_methods     = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
    allow_origins     = [var.frontend_origin]
    expose_headers    = ["X-davdeploy-API-Version", "X-Request-ID", "X-Correlation-ID"]
    max_age           = 600
  }
  tags = local.common_tags
}

resource "aws_apigatewayv2_authorizer" "cognito" {
  api_id           = aws_apigatewayv2_api.control_plane.id
  authorizer_type  = "JWT"
  identity_sources = ["$request.header.Authorization"]
  name             = "cognito"

  jwt_configuration {
    audience = [aws_cognito_user_pool_client.frontend.id]
    issuer   = "https://cognito-idp.${var.region}.amazonaws.com/${aws_cognito_user_pool.identity.id}"
  }
}

resource "aws_apigatewayv2_integration" "api" {
  api_id                 = aws_apigatewayv2_api.control_plane.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.api.invoke_arn
  payload_format_version = "2.0"
  timeout_milliseconds   = 29000
}

# The bootstrap request must be signed by the isolated CodeBuild role. API
# Gateway overwrites this header from the authenticated IAM identity, so a
# caller cannot select its own role by supplying a header value.
resource "aws_apigatewayv2_integration" "terraform_state_bootstrap" {
  api_id                 = aws_apigatewayv2_api.control_plane.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.api.invoke_arn
  payload_format_version = "2.0"
  timeout_milliseconds   = 29000
  request_parameters = {
    "overwrite:header.x-davdeploy-bootstrap-principal" = "$context.identity.userArn"
  }
}

# API Gateway authenticates the fixed plan worker and overwrites its principal
# header before the Lambda can issue customer role credentials.
resource "aws_apigatewayv2_integration" "nova_plan_credentials" {
  api_id                 = aws_apigatewayv2_api.control_plane.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.api.invoke_arn
  payload_format_version = "2.0"
  timeout_milliseconds   = 29000
  request_parameters = {
    "overwrite:header.x-davdeploy-bootstrap-principal" = "$context.identity.userArn"
  }
}

# Only the gated fixed apply runner can call this credential broker. API
# Gateway overwrites the principal header with its authenticated IAM identity.
resource "aws_apigatewayv2_integration" "nova_exact_plan_apply_credentials" {
  count = var.enable_nova_exact_plan_apply_credential_broker ? 1 : 0

  api_id                 = aws_apigatewayv2_api.control_plane.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.api.invoke_arn
  payload_format_version = "2.0"
  timeout_milliseconds   = 29000
  request_parameters = {
    "overwrite:header.x-davdeploy-bootstrap-principal" = "$context.identity.userArn"
  }
}

resource "aws_apigatewayv2_integration" "nova_exact_plan_apply_input" {
  count = var.enable_nova_exact_plan_apply_runner ? 1 : 0

  api_id                 = aws_apigatewayv2_api.control_plane.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.api.invoke_arn
  payload_format_version = "2.0"
  timeout_milliseconds   = 29000
  request_parameters = {
    "overwrite:header.x-davdeploy-bootstrap-principal" = "$context.identity.userArn"
  }
}

resource "aws_apigatewayv2_route" "authenticated" {
  api_id             = aws_apigatewayv2_api.control_plane.id
  route_key          = "$default"
  target             = "integrations/${aws_apigatewayv2_integration.api.id}"
  authorization_type = "JWT"
  authorizer_id      = aws_apigatewayv2_authorizer.cognito.id
}

resource "aws_apigatewayv2_route" "terraform_state_bootstrap" {
  api_id             = aws_apigatewayv2_api.control_plane.id
  route_key          = "POST /api/v1/terraform-state/credentials"
  target             = "integrations/${aws_apigatewayv2_integration.terraform_state_bootstrap.id}"
  authorization_type = "AWS_IAM"
}

resource "aws_apigatewayv2_route" "nova_plan_credentials" {
  api_id             = aws_apigatewayv2_api.control_plane.id
  route_key          = "POST /api/v1/nova-plan/credentials"
  target             = "integrations/${aws_apigatewayv2_integration.nova_plan_credentials.id}"
  authorization_type = "AWS_IAM"
}

resource "aws_apigatewayv2_route" "nova_exact_plan_apply_credentials" {
  count = var.enable_nova_exact_plan_apply_credential_broker ? 1 : 0

  api_id             = aws_apigatewayv2_api.control_plane.id
  route_key          = "POST /api/v1/nova-apply/credentials"
  target             = "integrations/${aws_apigatewayv2_integration.nova_exact_plan_apply_credentials[0].id}"
  authorization_type = "AWS_IAM"
}

resource "aws_apigatewayv2_route" "nova_exact_plan_apply_input" {
  count = var.enable_nova_exact_plan_apply_runner ? 1 : 0

  api_id             = aws_apigatewayv2_api.control_plane.id
  route_key          = "POST /api/v1/nova-apply/input"
  target             = "integrations/${aws_apigatewayv2_integration.nova_exact_plan_apply_input[0].id}"
  authorization_type = "AWS_IAM"
}

locals {
  # Terraform authenticates these calls with the short-lived Basic credential
  # checked by the API. The edge-origin middleware remains required for state
  # traffic; the direct API Gateway IAM exception exists only for bootstrap.
  terraform_state_routes = toset([
    "GET /api/v1/terraform-state/{state_id}",
    "POST /api/v1/terraform-state/{state_id}",
    "POST /api/v1/terraform-state/{state_id}/lock",
    "DELETE /api/v1/terraform-state/{state_id}/unlock",
  ])
}

resource "aws_apigatewayv2_route" "terraform_state" {
  for_each = local.terraform_state_routes

  api_id             = aws_apigatewayv2_api.control_plane.id
  route_key          = each.value
  target             = "integrations/${aws_apigatewayv2_integration.api.id}"
  authorization_type = "NONE"
}

locals {
  # API Gateway can throttle only declared routes. These routes take precedence over
  # the authenticated $default route and retain its exact integration and JWT boundary.
  sensitive_api_route_limits = {
    "POST /api/v1/workspace/invitations" = {
      burst = 3
      rate  = 1
    }
    "POST /api/v1/workspace/invitations/{invitation_id}/resend" = {
      burst = 2
      rate  = 1
    }
    "POST /api/v1/intents" = {
      burst = 3
      rate  = 1
    }
    "POST /api/v1/intents/{intent_id}/plans" = {
      burst = 2
      rate  = 0.5
    }
    "POST /api/v1/cloud-connections/{connection_id}/aws-verify" = {
      burst = 1
      rate  = 0.2
    }
    "POST /api/v1/support/tickets" = {
      burst = 3
      rate  = 1
    }
    "POST /api/v1/api-credentials" = {
      burst = 3
      rate  = 1
    }
    "DELETE /api/v1/api-credentials/{credential_id}" = {
      burst = 3
      rate  = 1
    }
  }
}

resource "aws_apigatewayv2_route" "sensitive" {
  for_each = local.sensitive_api_route_limits

  api_id             = aws_apigatewayv2_api.control_plane.id
  route_key          = each.key
  target             = "integrations/${aws_apigatewayv2_integration.api.id}"
  authorization_type = "JWT"
  authorizer_id      = aws_apigatewayv2_authorizer.cognito.id
}

resource "aws_apigatewayv2_route" "health" {
  api_id    = aws_apigatewayv2_api.control_plane.id
  route_key = "GET /healthz"
  target    = "integrations/${aws_apigatewayv2_integration.api.id}"
}

# The deep check needs no sign-in either: the uptime check and the post-deploy gate
# call it. Without this route it falls to $default and its JWT authorizer (401).
resource "aws_apigatewayv2_route" "deep_health" {
  api_id    = aws_apigatewayv2_api.control_plane.id
  route_key = "GET /healthz/deep"
  target    = "integrations/${aws_apigatewayv2_integration.api.id}"
}

# GitHub's webhooks carry no sign-in. Deploy-on-push deliveries are signed with each
# project's own secret, and GitHub App deliveries with the App's webhook secret; the API
# refuses any delivery whose signature does not match.
locals {
  push_webhook_route_limits = {
    "POST /api/v1/push-webhooks/{hook_id}" = {
      burst = 10
      rate  = 5
    }
    "POST /api/v1/github/webhooks" = {
      burst = 10
      rate  = 5
    }
  }
}

resource "aws_apigatewayv2_route" "push_webhook" {
  for_each = local.push_webhook_route_limits

  api_id    = aws_apigatewayv2_api.control_plane.id
  route_key = each.key
  target    = "integrations/${aws_apigatewayv2_integration.api.id}"
}

# Public editorial reading is intentionally explicit. All writes, team authoring,
# and comment changes continue through the JWT-protected $default route.
locals {
  public_blog_read_routes = toset([
    "GET /api/v1/blog/posts",
    "GET /api/v1/blog/posts/{slug}",
    "GET /api/v1/blog/posts/{slug}/comments",
  ])
}

resource "aws_apigatewayv2_route" "public_blog_read" {
  for_each = local.public_blog_read_routes

  api_id    = aws_apigatewayv2_api.control_plane.id
  route_key = each.value
  target    = "integrations/${aws_apigatewayv2_integration.api.id}"
}

# An authenticated $default route also captures preflight requests. Explicit OPTIONS routes take
# precedence and let the API's CORS middleware answer browsers without weakening application routes.
resource "aws_apigatewayv2_route" "preflight_root" {
  api_id    = aws_apigatewayv2_api.control_plane.id
  route_key = "OPTIONS /"
  target    = "integrations/${aws_apigatewayv2_integration.api.id}"
}

resource "aws_apigatewayv2_route" "preflight_proxy" {
  api_id    = aws_apigatewayv2_api.control_plane.id
  route_key = "OPTIONS /{proxy+}"
  target    = "integrations/${aws_apigatewayv2_integration.api.id}"
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.control_plane.id
  name        = "$default"
  auto_deploy = true

  # API Gateway rejects route-level settings until every referenced route exists.
  # Keep the stage update after creation when this map introduces a new route.
  depends_on = [
    aws_apigatewayv2_route.sensitive,
    aws_apigatewayv2_route.terraform_state_bootstrap,
    aws_apigatewayv2_route.nova_plan_credentials,
    aws_apigatewayv2_route.nova_exact_plan_apply_credentials,
    aws_apigatewayv2_route.nova_exact_plan_apply_input,
    aws_apigatewayv2_route.terraform_state,
    aws_apigatewayv2_route.push_webhook,
  ]

  default_route_settings {
    throttling_burst_limit = 50
    throttling_rate_limit  = 25
  }

  # These routes trigger email delivery, model work, cloud API calls, or credentials.
  # Gateway enforcement is shared across Lambda instances and happens before application work.
  dynamic "route_settings" {
    for_each = merge(local.sensitive_api_route_limits, local.push_webhook_route_limits)

    content {
      route_key              = route_settings.key
      throttling_burst_limit = route_settings.value.burst
      throttling_rate_limit  = route_settings.value.rate
    }
  }

  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.api_gateway.arn
    format = jsonencode({
      requestId        = "$context.requestId"
      routeKey         = "$context.routeKey"
      status           = "$context.status"
      integrationError = "$context.integrationErrorMessage"
      sourceIp         = "$context.identity.sourceIp"
      httpMethod       = "$context.httpMethod"
      path             = "$context.path"
      userAgent        = "$context.identity.userAgent"
    })
  }
  tags = local.common_tags
}

resource "aws_lambda_permission" "api_gateway" {
  statement_id  = "AllowApiGateway"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.api.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.control_plane.execution_arn}/*/*"
}

resource "aws_sqs_queue" "worker_dead_letter" {
  name                      = "${local.name}-worker-dlq"
  message_retention_seconds = 1209600
  sqs_managed_sse_enabled   = true
  tags                      = local.common_tags
}

resource "aws_sqs_queue" "worker" {
  name                       = "${local.name}-worker"
  visibility_timeout_seconds = 360
  message_retention_seconds  = 345600
  sqs_managed_sse_enabled    = true
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.worker_dead_letter.arn
    maxReceiveCount     = 5
  })
  tags = local.common_tags
}

resource "aws_sqs_queue_policy" "worker_events" {
  queue_url = aws_sqs_queue.worker.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(
      [{
        Effect    = "Allow"
        Principal = { Service = "events.amazonaws.com" }
        Action    = "sqs:SendMessage"
        Resource  = aws_sqs_queue.worker.arn
        Condition = {
          ArnEquals = {
            "aws:SourceArn" = aws_cloudwatch_event_rule.customer_executor_completion.arn
          }
        }
      }],
      var.enable_nova_plan_only_runner ? [{
        Effect    = "Allow"
        Principal = { Service = "events.amazonaws.com" }
        Action    = "sqs:SendMessage"
        Resource  = aws_sqs_queue.worker.arn
        Condition = {
          ArnEquals = {
            "aws:SourceArn" = aws_cloudwatch_event_rule.nova_plan_only_completion[0].arn
          }
        }
      }] : [],
      var.enable_nova_exact_plan_apply_runner ? [{
        Effect    = "Allow"
        Principal = { Service = "events.amazonaws.com" }
        Action    = "sqs:SendMessage"
        Resource  = aws_sqs_queue.worker.arn
        Condition = {
          ArnEquals = {
            "aws:SourceArn" = aws_cloudwatch_event_rule.nova_exact_plan_apply_completion[0].arn
          }
        }
      }] : []
    )
  })
}

resource "aws_cloudwatch_event_rule" "customer_executor_completion" {
  name = "${local.name}-customer-executor-completion"
  event_pattern = jsonencode({
    source        = ["aws.codebuild"]
    "detail-type" = ["CodeBuild Build State Change"]
    detail = { "project-name" = [
      aws_codebuild_project.customer_executor.name,
      aws_codebuild_project.container_image_build.name,
      aws_codebuild_project.static_site_build.name,
    ] }
  })
  tags = local.common_tags
}

resource "aws_cloudwatch_event_target" "customer_executor_completion" {
  rule       = aws_cloudwatch_event_rule.customer_executor_completion.name
  arn        = aws_sqs_queue.worker.arn
  depends_on = [aws_sqs_queue_policy.worker_events]
}

resource "aws_cloudwatch_event_rule" "nova_plan_only_completion" {
  count = var.enable_nova_plan_only_runner ? 1 : 0

  name = "${local.name}-nova-plan-only-completion"
  event_pattern = jsonencode({
    source        = ["aws.codebuild"]
    "detail-type" = ["CodeBuild Build State Change"]
    detail = {
      "project-name" = [aws_codebuild_project.nova_plan_only[0].name]
      "build-status" = ["SUCCEEDED", "FAILED", "FAULT", "TIMED_OUT", "STOPPED"]
    }
  })
  tags = merge(local.common_tags, { Purpose = "isolated-nova-plan-only-runner" })
}

resource "aws_cloudwatch_event_target" "nova_plan_only_completion" {
  count = var.enable_nova_plan_only_runner ? 1 : 0

  rule       = aws_cloudwatch_event_rule.nova_plan_only_completion[0].name
  arn        = aws_sqs_queue.worker.arn
  depends_on = [aws_sqs_queue_policy.worker_events]
}

resource "aws_cloudwatch_event_rule" "nova_exact_plan_apply_completion" {
  count = var.enable_nova_exact_plan_apply_runner ? 1 : 0

  name = "${local.name}-nova-exact-plan-apply-completion"
  event_pattern = jsonencode({
    source        = ["aws.codebuild"]
    "detail-type" = ["CodeBuild Build State Change"]
    detail = {
      "project-name" = [aws_codebuild_project.nova_exact_plan_apply[0].name]
      "build-status" = ["SUCCEEDED", "FAILED", "FAULT", "TIMED_OUT", "STOPPED"]
    }
  })
  tags = merge(local.common_tags, { Purpose = "isolated-nova-exact-plan-apply-runner" })
}

resource "aws_cloudwatch_event_target" "nova_exact_plan_apply_completion" {
  count = var.enable_nova_exact_plan_apply_runner ? 1 : 0

  rule       = aws_cloudwatch_event_rule.nova_exact_plan_apply_completion[0].name
  arn        = aws_sqs_queue.worker.arn
  depends_on = [aws_sqs_queue_policy.worker_events]
}

resource "aws_iam_role_policy" "worker_queue" {
  name = "worker-queue"
  role = aws_iam_role.api.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["sqs:SendMessage", "sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"]
      Resource = aws_sqs_queue.worker.arn
    }]
  })
}

resource "aws_lambda_function" "worker" {
  function_name     = "${local.name}-worker"
  role              = aws_iam_role.api.arn
  runtime           = "python3.12"
  handler           = "davdeploy.lambda_worker.handler"
  s3_bucket         = var.artifact_bucket
  s3_key            = var.artifact_key
  s3_object_version = var.artifact_object_version
  timeout           = 300
  memory_size       = 1024
  depends_on        = [aws_cloudwatch_log_group.lambda]

  environment {
    variables = local.runtime_environment
  }
  lifecycle {
    precondition {
      condition     = local.runtime_environment_size_bytes <= 4000
      error_message = "The Lambda environment must leave at least 96 bytes of headroom under AWS's 4 KiB limit."
    }
  }
  tags = local.common_tags
}

resource "aws_lambda_event_source_mapping" "worker" {
  event_source_arn = aws_sqs_queue.worker.arn
  function_name    = aws_lambda_function.worker.arn
  batch_size       = 1

  depends_on = [aws_iam_role_policy.worker_queue]
}

resource "aws_budgets_budget" "monthly" {
  name         = "${local.name}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  dynamic "notification" {
    for_each = var.budget_notification_email == "" ? [] : [var.budget_notification_email]
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = 80
      threshold_type             = "PERCENTAGE"
      notification_type          = "FORECASTED"
      subscriber_email_addresses = [notification.value]
    }
  }
}

# Build spending: a monthly budget on DavDeploy's own CodeBuild, whose action pauses
# every new build by attaching a deny policy to the API role (build_capacity.py).
# The API also caps build minutes per UTC day from CloudWatch, which reacts within
# a minute; Budgets data lags by hours, so the action is the backstop. An operator
# reverses the action in the Budgets console (or detaches the policy) to resume.
resource "aws_iam_policy" "codebuild_pause" {
  name        = "davdeploy-runtime-codebuild-pause"
  description = "Attached by the daily CodeBuild budget action: deny new DavDeploy builds"
  tags        = merge(local.common_tags, { Purpose = "build-spending-cap" })
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Deny"
      Action   = ["codebuild:StartBuild", "codebuild:StartBuildBatch", "codebuild:RetryBuild", "codebuild:RetryBuildBatch"]
      Resource = "*"
    }]
  })
}

resource "aws_iam_role" "budgets_action" {
  name = "${local.name}-budgets-action"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "budgets.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = { StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current.account_id } }
    }]
  })
  tags = merge(local.common_tags, { Purpose = "build-spending-cap" })
}

resource "aws_iam_role_policy" "budgets_action" {
  name = "attach-codebuild-pause"
  role = aws_iam_role.budgets_action.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = ["iam:AttachRolePolicy", "iam:DetachRolePolicy"]
      Resource  = aws_iam_role.api.arn
      Condition = { ArnEquals = { "iam:PolicyARN" = aws_iam_policy.codebuild_pause.arn } }
    }]
  })
}

resource "aws_budgets_budget" "codebuild_daily" {
  name         = "${local.name}-codebuild-daily"
  budget_type  = "COST"
  limit_amount = tostring(var.daily_codebuild_budget_usd)
  limit_unit   = "USD"
  time_unit    = "DAILY"

  cost_filter {
    name   = "Service"
    values = ["CodeBuild"]
  }

  dynamic "notification" {
    for_each = var.budget_notification_email == "" ? [] : [var.budget_notification_email]
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = 80
      threshold_type             = "PERCENTAGE"
      notification_type          = "ACTUAL"
      subscriber_email_addresses = [notification.value]
    }
  }
}

# Budgets actions do not support daily budgets, so the pause acts on a monthly
# CodeBuild budget. The daily limit is the API's minute cap; the daily budget
# above only emails.
resource "aws_budgets_budget" "codebuild_monthly" {
  name         = "${local.name}-codebuild-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_codebuild_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  cost_filter {
    name   = "Service"
    values = ["CodeBuild"]
  }
}

resource "aws_budgets_budget_action" "codebuild_pause" {
  # A budget action needs at least one subscriber.
  count = var.budget_notification_email == "" ? 0 : 1

  budget_name        = aws_budgets_budget.codebuild_monthly.name
  action_type        = "APPLY_IAM_POLICY"
  approval_model     = "AUTOMATIC"
  notification_type  = "ACTUAL"
  execution_role_arn = aws_iam_role.budgets_action.arn

  action_threshold {
    action_threshold_type  = "PERCENTAGE"
    action_threshold_value = 100
  }

  definition {
    iam_action_definition {
      policy_arn = aws_iam_policy.codebuild_pause.arn
      roles      = [aws_iam_role.api.name]
    }
  }

  # Email, not the operations topic: Budgets may publish to a topic only through a
  # topic policy, and replacing that policy risks the alarms that use it.
  dynamic "subscriber" {
    for_each = var.budget_notification_email == "" ? [] : [var.budget_notification_email]
    content {
      address           = subscriber.value
      subscription_type = "EMAIL"
    }
  }
}

# The API reads whether the pause is attached, and today's CodeBuild minutes.
resource "aws_iam_policy" "api_build_capacity" {
  name        = "davdeploy-runtime-api-build-capacity"
  description = "Let the DavDeploy API read its build pause and today's CodeBuild minutes"
  tags        = merge(local.common_tags, { Purpose = "build-spending-cap" })
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["iam:ListAttachedRolePolicies"], Resource = aws_iam_role.api.arn },
      # CloudWatch metric reads have no resource-level scope.
      { Effect = "Allow", Action = ["cloudwatch:GetMetricStatistics"], Resource = "*" },
    ]
  })
}

resource "aws_iam_role_policy_attachment" "api_build_capacity" {
  role       = aws_iam_role.api.name
  policy_arn = aws_iam_policy.api_build_capacity.arn
}

resource "aws_sns_topic" "operations" {
  name = "${local.name}-operations"
  tags = local.common_tags
}

resource "aws_sns_topic_subscription" "operations_email" {
  count     = var.budget_notification_email == "" ? 0 : 1
  topic_arn = aws_sns_topic.operations.arn
  protocol  = "email"
  endpoint  = var.budget_notification_email
}

locals {
  alarm_actions = [aws_sns_topic.operations.arn]
}

resource "aws_cloudwatch_metric_alarm" "api_errors" {
  alarm_name          = "${local.name}-api-errors"
  alarm_description   = "The control-plane API reported a Lambda error."
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_actions
  dimensions          = { FunctionName = aws_lambda_function.api.function_name }
  tags                = local.common_tags
}

resource "aws_cloudwatch_metric_alarm" "worker_errors" {
  alarm_name          = "${local.name}-worker-errors"
  alarm_description   = "The durable worker reported a Lambda error."
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_actions
  dimensions          = { FunctionName = aws_lambda_function.worker.function_name }
  tags                = local.common_tags
}

resource "aws_cloudwatch_metric_alarm" "api_gateway_5xx" {
  alarm_name          = "${local.name}-api-gateway-5xx"
  alarm_description   = "The public API returned a server error."
  namespace           = "AWS/ApiGateway"
  metric_name         = "5xx"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_actions
  dimensions = {
    ApiId = aws_apigatewayv2_api.control_plane.id
    Stage = aws_apigatewayv2_stage.default.name
  }
  tags = local.common_tags
}

resource "aws_cloudwatch_log_metric_filter" "api_unauthorized" {
  name           = "${local.name}-api-unauthorized"
  log_group_name = aws_cloudwatch_log_group.api_gateway.name
  pattern        = "{ $.status = 401 }"

  metric_transformation {
    name          = "UnauthorizedResponses"
    namespace     = "DavDeploy/Security"
    value         = "1"
    default_value = 0
  }
}

resource "aws_cloudwatch_log_metric_filter" "api_forbidden" {
  name           = "${local.name}-api-forbidden"
  log_group_name = aws_cloudwatch_log_group.api_gateway.name
  pattern        = "{ $.status = 403 }"

  metric_transformation {
    name          = "ForbiddenResponses"
    namespace     = "DavDeploy/Security"
    value         = "1"
    default_value = 0
  }
}

resource "aws_cloudwatch_log_metric_filter" "api_throttled" {
  name           = "${local.name}-api-throttled"
  log_group_name = aws_cloudwatch_log_group.api_gateway.name
  pattern        = "{ $.status = 429 }"

  metric_transformation {
    name          = "ThrottledResponses"
    namespace     = "DavDeploy/Security"
    value         = "1"
    default_value = 0
  }
}

resource "aws_cloudwatch_metric_alarm" "api_unauthorized_burst" {
  alarm_name          = "${local.name}-api-unauthorized-burst"
  alarm_description   = "Repeated unauthenticated API requests may indicate a broken client or credential attack."
  namespace           = "DavDeploy/Security"
  metric_name         = "UnauthorizedResponses"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 50
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_actions
  tags                = local.common_tags
}

resource "aws_cloudwatch_metric_alarm" "api_forbidden_burst" {
  alarm_name          = "${local.name}-api-forbidden-burst"
  alarm_description   = "Repeated denied API actions may indicate authorization probing or a broken client."
  namespace           = "DavDeploy/Security"
  metric_name         = "ForbiddenResponses"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 10
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_actions
  tags                = local.common_tags
}

resource "aws_cloudwatch_metric_alarm" "api_throttled_burst" {
  alarm_name          = "${local.name}-api-throttled-burst"
  alarm_description   = "Repeated API throttling may indicate abusive traffic or an undersized client retry policy."
  namespace           = "DavDeploy/Security"
  metric_name         = "ThrottledResponses"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 5
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_actions
  tags                = local.common_tags
}

resource "aws_cloudwatch_metric_alarm" "cognito_failed_sign_in_burst" {
  alarm_name          = "${local.name}-cognito-failed-sign-in-burst"
  alarm_description   = "Repeated Cognito sign-in failures may indicate a broken client or authentication attack."
  comparison_operator = "GreaterThanOrEqualToThreshold"
  evaluation_periods  = 1
  threshold           = 10
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_actions
  tags                = local.common_tags

  metric_query {
    id          = "failed_signins"
    expression  = "sign_in_attempts - successful_signins"
    label       = "Failed Cognito sign-ins"
    return_data = true
  }

  metric_query {
    id = "sign_in_attempts"
    metric {
      namespace   = "AWS/Cognito"
      metric_name = "SignInSuccesses"
      stat        = "SampleCount"
      period      = 300
      dimensions = {
        UserPool       = aws_cognito_user_pool.identity.id
        UserPoolClient = aws_cognito_user_pool_client.frontend.id
      }
    }
  }

  metric_query {
    id = "successful_signins"
    metric {
      namespace   = "AWS/Cognito"
      metric_name = "SignInSuccesses"
      stat        = "Sum"
      period      = 300
      dimensions = {
        UserPool       = aws_cognito_user_pool.identity.id
        UserPoolClient = aws_cognito_user_pool_client.frontend.id
      }
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "cognito_sign_in_throttles" {
  alarm_name          = "${local.name}-cognito-sign-in-throttles"
  alarm_description   = "Cognito throttled sign-in requests. Investigate abuse or client retry behavior."
  namespace           = "AWS/Cognito"
  metric_name         = "SignInThrottles"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_actions
  dimensions = {
    UserPool       = aws_cognito_user_pool.identity.id
    UserPoolClient = aws_cognito_user_pool_client.frontend.id
  }
  tags = local.common_tags
}

resource "aws_cloudwatch_metric_alarm" "worker_dead_letter" {
  alarm_name          = "${local.name}-worker-dead-letter"
  alarm_description   = "At least one worker job reached the dead-letter queue."
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_actions
  dimensions          = { QueueName = aws_sqs_queue.worker_dead_letter.name }
  tags                = local.common_tags
}

resource "aws_cloudwatch_metric_alarm" "database_capacity_high" {
  alarm_name          = "${local.name}-database-capacity-high"
  alarm_description   = "Aurora stayed near the configured serverless capacity ceiling."
  namespace           = "AWS/RDS"
  metric_name         = "ServerlessDatabaseCapacity"
  statistic           = "Average"
  period              = 300
  evaluation_periods  = 3
  threshold           = var.aurora_max_capacity * 0.8
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_actions
  dimensions          = { DBClusterIdentifier = aws_rds_cluster.control_plane.cluster_identifier }
  tags                = local.common_tags
}

check "no_network_egress_infrastructure" {
  assert {
    condition     = length(aws_subnet.database) == 2
    error_message = "Aurora requires exactly two isolated subnets. This stack must not add NAT or Internet Gateways."
  }
}
