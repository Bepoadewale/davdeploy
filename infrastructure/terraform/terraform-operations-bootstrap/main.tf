data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}

data "aws_s3_bucket" "state" {
  bucket = var.state_bucket_name
}

data "aws_dynamodb_table" "lock" {
  name = var.lock_table_name
}

data "aws_iam_openid_connect_provider" "github" {
  arn = "arn:${data.aws_partition.current.partition}:iam::${data.aws_caller_identity.current.account_id}:oidc-provider/token.actions.githubusercontent.com"
}

locals {
  plan_bucket_name    = "davdeploy-tfplans-${data.aws_caller_identity.current.account_id}"
  release_bucket_name = "davdeploy-releases-${data.aws_caller_identity.current.account_id}"
  nova_plan_only_blocked_start_build_keys = [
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
  common_tags = {
    Product   = "davdeploy"
    ManagedBy = "Terraform"
    Scope     = "terraform-operations"
  }
}

# This fixed managed policy is created by the separately trusted operations
# bootstrap, not by the GitHub control-plane apply role. That role can attach
# it to davdeploy-api, but cannot create or rewrite its policy document.
resource "aws_iam_policy" "nova_plan_only_start_build_overrides" {
  name        = "nova-plan-only-start-build-overrides"
  description = "Deny caller overrides on the fixed DavDeploy Nova plan-only CodeBuild project"
  tags        = merge(local.common_tags, { Purpose = "nova-plan-only-start-build-guard" })
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(
      [
        for condition_key in local.nova_plan_only_blocked_start_build_keys : {
          Effect   = "Deny"
          Action   = ["codebuild:StartBuild"]
          Resource = "arn:${data.aws_partition.current.partition}:codebuild:${var.region}:${data.aws_caller_identity.current.account_id}:project/davdeploy-nova-plan-only"
          Condition = {
            Null = { (condition_key) = "false" }
          }
        }
      ],
      [
        {
          Effect   = "Deny"
          Action   = ["codebuild:StartBuild"]
          Resource = "arn:${data.aws_partition.current.partition}:codebuild:${var.region}:${data.aws_caller_identity.current.account_id}:project/davdeploy-nova-plan-only"
          Condition = {
            "ForAnyValue:StringNotEquals" = {
              "codebuild:environment.environmentVariables.name" = ["DAVDEPLOY_NOVA_PLAN_RUN_ID"]
            }
          }
        }
      ]
    )
  })
}

resource "aws_iam_policy" "nova_exact_plan_apply_start_build_overrides" {
  name        = "nova-exact-plan-apply-start-build-overrides"
  description = "Deny caller overrides on the fixed DavDeploy Nova exact-plan apply CodeBuild project"
  tags        = merge(local.common_tags, { Purpose = "nova-exact-plan-apply-start-build-guard" })
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(
      [
        for condition_key in local.nova_plan_only_blocked_start_build_keys : {
          Effect   = "Deny"
          Action   = ["codebuild:StartBuild"]
          Resource = "arn:${data.aws_partition.current.partition}:codebuild:${var.region}:${data.aws_caller_identity.current.account_id}:project/davdeploy-nova-saved-plan-apply"
          Condition = {
            Null = { (condition_key) = "false" }
          }
        }
      ],
      [
        {
          Effect   = "Deny"
          Action   = ["codebuild:StartBuild"]
          Resource = "arn:${data.aws_partition.current.partition}:codebuild:${var.region}:${data.aws_caller_identity.current.account_id}:project/davdeploy-nova-saved-plan-apply"
          Condition = {
            "ForAnyValue:StringNotEquals" = {
              "codebuild:environment.environmentVariables.name" = ["DAVDEPLOY_NOVA_APPLY_RUN_ID"]
            }
          }
        }
      ]
    )
  })
}

# A managed policy because the API role's inline policies would exceed IAM's
# 10,240-byte per-role aggregate. The control-plane root only attaches it.
resource "aws_iam_policy" "nova_exact_plan_apply_artifacts" {
  name        = "nova-exact-plan-apply-artifacts"
  description = "Let the DavDeploy API stage exact-plan apply inputs and read apply results"
  tags        = merge(local.common_tags, { Purpose = "nova-exact-plan-apply-artifacts" })
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["s3:PutObject"]
        Resource = "${aws_s3_bucket.plans.arn}/plans/nova-generated/apply-requests/*/input.json"
        Condition = {
          StringEquals = {
            "s3:x-amz-server-side-encryption"                = "aws:kms"
            "s3:x-amz-server-side-encryption-aws-kms-key-id" = aws_kms_key.plans.arn
          }
        }
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObjectVersion"]
        Resource = "${aws_s3_bucket.plans.arn}/plans/nova-generated/apply-requests/*/input.json"
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject"]
        Resource = "${aws_s3_bucket.plans.arn}/plans/nova-generated/apply-builds/*/result.json"
      },
      {
        Effect = "Allow"
        Action = ["s3:GetObjectVersion"]
        Resource = [
          "${aws_s3_bucket.plans.arn}/plans/nova-generated/builds/*/org-????????????????????????????????/project-????????????????????????????????/revision-????????????????????????????????/*.tfplan",
          "${aws_s3_bucket.plans.arn}/plans/nova-generated/builds/*/org-????????????????????????????????/project-????????????????????????????????/revision-????????????????????????????????/*.workspace.tar.gz",
          "${aws_s3_bucket.plans.arn}/plans/nova-generated/apply-builds/*/artifacts/*/saved.tfplan",
          "${aws_s3_bucket.plans.arn}/plans/nova-generated/apply-builds/*/artifacts/*/execution-workspace.tar.gz",
        ]
      },
      {
        Effect = "Allow"
        Action = ["s3:PutObject"]
        Resource = [
          "${aws_s3_bucket.plans.arn}/plans/nova-generated/apply-builds/*/artifacts/*/saved.tfplan",
          "${aws_s3_bucket.plans.arn}/plans/nova-generated/apply-builds/*/artifacts/*/execution-workspace.tar.gz",
        ]
        Condition = {
          StringEquals = {
            "s3:x-amz-server-side-encryption"                = "aws:kms"
            "s3:x-amz-server-side-encryption-aws-kms-key-id" = aws_kms_key.plans.arn
          }
        }
      },
      {
        Effect   = "Allow"
        Action   = ["kms:GenerateDataKey", "kms:Decrypt"]
        Resource = aws_kms_key.plans.arn
        Condition = {
          StringEquals = {
            "kms:ViaService" = "s3.${var.region}.${data.aws_partition.current.dns_suffix}"
          }
          StringLike = {
            "kms:EncryptionContext:aws:s3:arn" = aws_s3_bucket.plans.arn
          }
        }
      }
    ]
  })
}

# The API's spend alerts grant, kept off davdeploy-api's inline policies, which are
# at AWS's 10,240-byte aggregate limit. Like the policies above, it is created here
# and only attached by the control-plane apply.
resource "aws_iam_policy" "api_spend_alerts" {
  name = "davdeploy-api-spend-alerts"
  # The description is immutable in IAM (changing it replaces the attached policy), so it
  # keeps its first wording: the grant is now the deploy role, in the spend session only.
  description = "Let the DavDeploy API assume customers' davdeploySpend roles, which manage only DavDeploy project budgets"
  tags        = merge(local.common_tags, { Purpose = "project-spend-alerts" })
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        # Cross-account, this policy must also allow the session name the API uses.
        Effect   = "Allow"
        Action   = ["sts:AssumeRole"]
        Resource = "arn:${data.aws_partition.current.partition}:iam::*:role/davdeployNovaApply-*"
        Condition = {
          StringLike = {
            # Spend alerts, application secrets, and the live service's operations reads.
            "sts:RoleSessionName" = ["davdeploy-spend-*", "davdeploy-secrets-*", "davdeploy-ops-*"]
          }
        }
      }
    ]
  })
}

# Explaining a failed packaging build: the API reads only the three packaging
# builds' log groups, and keeps only fixed step markers and Docker's one-line
# failure (packaging_failures.py). Attached by the control-plane apply.
resource "aws_iam_policy" "api_packaging_logs" {
  name        = "davdeploy-api-packaging-logs"
  description = "Let the DavDeploy API read the packaging builds' own logs to explain a failed build"
  tags        = merge(local.common_tags, { Purpose = "packaging-failure-reasons" })
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = ["logs:FilterLogEvents"]
      Resource = [for build in ["davdeploy-nova-container-image-build", "davdeploy-nova-static-site-build", "davdeploy-customer-executor"] :
        "arn:${data.aws_partition.current.partition}:logs:${var.region}:${data.aws_caller_identity.current.account_id}:log-group:/aws/codebuild/${build}:*"
      ]
    }]
  })
}

# Customer export and deletion permissions stay out of davdeploy-api's inline
# policies, which are already at AWS's aggregate 10,240-byte role limit. The
# control-plane root attaches this managed policy to the API role.
resource "aws_iam_policy" "api_customer_data_lifecycle" {
  name        = "davdeploy-api-customer-data-lifecycle"
  description = "Allow DavDeploy API to export and remove only DavDeploy customer data"
  tags        = merge(local.common_tags, { Purpose = "customer-data-lifecycle" })
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "ExportCustomerDataObjects"
        Effect = "Allow"
        # The worker verifies, and the download link names, the exact version it wrote.
        Action   = ["s3:GetObject", "s3:GetObjectVersion", "s3:PutObject"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::davdeploy-customer-exports-${data.aws_caller_identity.current.account_id}-${var.region}/workspace-exports/*"
      },
      {
        Sid      = "ListExportVersions"
        Effect   = "Allow"
        Action   = ["s3:ListBucketVersions"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::davdeploy-customer-exports-${data.aws_caller_identity.current.account_id}-${var.region}"
        Condition = {
          StringLike = { "s3:prefix" = ["workspace-exports/*"] }
        }
      },
      {
        Sid      = "DeleteExportVersions"
        Effect   = "Allow"
        Action   = ["s3:DeleteObjectVersion"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::davdeploy-customer-exports-${data.aws_caller_identity.current.account_id}-${var.region}/workspace-exports/*"
      },
      {
        Sid      = "ListCustomerExecutionStateVersions"
        Effect   = "Allow"
        Action   = ["s3:ListBucketVersions"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::${var.state_bucket_name}"
        Condition = {
          StringLike = { "s3:prefix" = ["davdeploy/customer/*"] }
        }
      },
      {
        Sid      = "DeleteCustomerExecutionStateVersions"
        Effect   = "Allow"
        Action   = ["s3:DeleteObjectVersion"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::${var.state_bucket_name}/davdeploy/customer/*"
      },
      {
        Sid      = "ListNovaPlanArtifactVersions"
        Effect   = "Allow"
        Action   = ["s3:ListBucketVersions"]
        Resource = aws_s3_bucket.plans.arn
        Condition = {
          StringLike = { "s3:prefix" = ["plans/nova-generated/*"] }
        }
      },
      {
        Sid      = "DeleteNovaPlanArtifactVersions"
        Effect   = "Allow"
        Action   = ["s3:DeleteObjectVersion"]
        Resource = "${aws_s3_bucket.plans.arn}/plans/nova-generated/*"
      },
      {
        Sid      = "ListNovaTerraformStateVersions"
        Effect   = "Allow"
        Action   = ["s3:ListBucketVersions"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::davdeploy-tfstate-${data.aws_caller_identity.current.account_id}-${var.region}"
        Condition = {
          StringLike = { "s3:prefix" = ["terraform-state/*"] }
        }
      },
      {
        Sid      = "DeleteNovaTerraformStateVersions"
        Effect   = "Allow"
        Action   = ["s3:DeleteObjectVersion"]
        Resource = "arn:${data.aws_partition.current.partition}:s3:::davdeploy-tfstate-${data.aws_caller_identity.current.account_id}-${var.region}/terraform-state/*"
      },
      {
        Sid      = "DeleteCustomerConnectionSecrets"
        Effect   = "Allow"
        Action   = ["secretsmanager:DeleteSecret"]
        Resource = "arn:${data.aws_partition.current.partition}:secretsmanager:${var.region}:${data.aws_caller_identity.current.account_id}:secret:davdeploy/customer-connections/*"
      },
    ]
  })
}

resource "aws_iam_policy" "nova_exact_plan_apply_codebuild" {
  name        = "nova-exact-plan-apply-codebuild"
  description = "Allow only the DavDeploy API to start the fixed Nova exact-plan apply project with its durable run ID"
  tags        = merge(local.common_tags, { Purpose = "nova-exact-plan-apply-dispatch" })
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["codebuild:StartBuild"]
        Resource = "arn:${data.aws_partition.current.partition}:codebuild:${var.region}:${data.aws_caller_identity.current.account_id}:project/davdeploy-nova-saved-plan-apply"
        Condition = {
          Null = {
            "codebuild:environment.environmentVariables.name"                              = "false"
            "codebuild:environment.environmentVariables/DAVDEPLOY_NOVA_APPLY_RUN_ID.value" = "false"
          }
          "ForAllValues:StringEquals" = {
            "codebuild:environment.environmentVariables.name" = ["DAVDEPLOY_NOVA_APPLY_RUN_ID"]
          }
          StringLike = {
            "codebuild:environment.environmentVariables/DAVDEPLOY_NOVA_APPLY_RUN_ID.value" = "?*"
          }
        }
      },
      {
        Effect   = "Allow"
        Action   = ["codebuild:BatchGetBuilds"]
        Resource = "arn:${data.aws_partition.current.partition}:codebuild:${var.region}:${data.aws_caller_identity.current.account_id}:project/davdeploy-nova-saved-plan-apply"
      },
      {
        Effect   = "Deny"
        Action   = ["codebuild:StartBuild"]
        Resource = "arn:${data.aws_partition.current.partition}:codebuild:${var.region}:${data.aws_caller_identity.current.account_id}:project/davdeploy-nova-saved-plan-apply"
        Condition = {
          "ForAnyValue:StringNotEquals" = {
            "codebuild:environment.environmentVariables.name" = ["DAVDEPLOY_NOVA_APPLY_RUN_ID"]
          }
        }
      },
    ]
  })
}

resource "aws_kms_key" "plans" {
  description             = "Encrypt davdeploy saved Terraform plans"
  deletion_window_in_days = 30
  enable_key_rotation     = true
  tags                    = merge(local.common_tags, { Purpose = "saved-plans" })
}

resource "aws_kms_alias" "plans" {
  name          = "alias/davdeploy-terraform-plans"
  target_key_id = aws_kms_key.plans.key_id
}

resource "aws_kms_key" "releases" {
  description             = "Encrypt immutable davdeploy Lambda releases"
  deletion_window_in_days = 30
  enable_key_rotation     = true
  tags                    = merge(local.common_tags, { Purpose = "lambda-releases" })
}

resource "aws_kms_alias" "releases" {
  name          = "alias/davdeploy-lambda-releases"
  target_key_id = aws_kms_key.releases.key_id
}

resource "aws_s3_bucket" "plans" {
  bucket = local.plan_bucket_name
  tags   = merge(local.common_tags, { Purpose = "saved-plans" })
}

resource "aws_s3_bucket_ownership_controls" "plans" {
  bucket = aws_s3_bucket.plans.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_public_access_block" "plans" {
  bucket                  = aws_s3_bucket.plans.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "plans" {
  bucket = aws_s3_bucket.plans.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "plans" {
  bucket = aws_s3_bucket.plans.id
  rule {
    bucket_key_enabled = true
    apply_server_side_encryption_by_default {
      kms_master_key_id = aws_kms_key.plans.arn
      sse_algorithm     = "aws:kms"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "plans" {
  bucket = aws_s3_bucket.plans.id
  rule {
    id     = "expire-saved-plans"
    status = "Enabled"
    filter {}
    expiration {
      days = var.plan_retention_days
    }
    noncurrent_version_expiration {
      noncurrent_days = 7
    }
  }
  depends_on = [aws_s3_bucket_versioning.plans]
}

resource "aws_s3_bucket_policy" "plans" {
  bucket = aws_s3_bucket.plans.id
  policy = data.aws_iam_policy_document.plans_bucket.json
}

data "aws_iam_policy_document" "plans_bucket" {
  statement {
    sid     = "DenyInsecureTransport"
    effect  = "Deny"
    actions = ["s3:*"]
    resources = [
      aws_s3_bucket.plans.arn,
      "${aws_s3_bucket.plans.arn}/*",
    ]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket" "releases" {
  bucket = local.release_bucket_name
  tags   = merge(local.common_tags, { Purpose = "lambda-releases" })
}

resource "aws_s3_bucket_ownership_controls" "releases" {
  bucket = aws_s3_bucket.releases.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_public_access_block" "releases" {
  bucket                  = aws_s3_bucket.releases.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "releases" {
  bucket = aws_s3_bucket.releases.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "releases" {
  bucket = aws_s3_bucket.releases.id
  rule {
    bucket_key_enabled = true
    apply_server_side_encryption_by_default {
      kms_master_key_id = aws_kms_key.releases.arn
      sse_algorithm     = "aws:kms"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "releases" {
  bucket = aws_s3_bucket.releases.id
  rule {
    id     = "expire-old-releases"
    status = "Enabled"
    filter {}
    expiration {
      days = var.release_retention_days
    }
    noncurrent_version_expiration {
      noncurrent_days = 30
    }
  }
  depends_on = [aws_s3_bucket_versioning.releases]
}

resource "aws_s3_bucket_policy" "releases" {
  bucket = aws_s3_bucket.releases.id
  policy = data.aws_iam_policy_document.releases_bucket.json
}

data "aws_iam_policy_document" "releases_bucket" {
  statement {
    sid     = "DenyInsecureTransport"
    effect  = "Deny"
    actions = ["s3:*"]
    resources = [
      aws_s3_bucket.releases.arn,
      "${aws_s3_bucket.releases.arn}/*",
    ]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

data "aws_iam_policy_document" "plan_assume" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [data.aws_iam_openid_connect_provider.github.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["${var.github_oidc_repository_subject}:environment:terraform-plan"]
    }
  }
}

data "aws_iam_policy_document" "apply_assume" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [data.aws_iam_openid_connect_provider.github.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["${var.github_oidc_repository_subject}:environment:terraform-apply"]
    }
  }
}

resource "aws_iam_role" "plan" {
  name                 = "davdeploy-terraform-plan-github"
  description          = "GitHub OIDC role for read-only planning and encrypted plan publication"
  assume_role_policy   = data.aws_iam_policy_document.plan_assume.json
  max_session_duration = 3600
  tags                 = merge(local.common_tags, { Purpose = "terraform-plan" })
}

resource "aws_iam_role_policy_attachment" "plan_read_only" {
  role       = aws_iam_role.plan.name
  policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/ReadOnlyAccess"
}

resource "aws_iam_role_policy" "plan_operations" {
  name   = "davdeploy-terraform-plan-operations"
  role   = aws_iam_role.plan.id
  policy = data.aws_iam_policy_document.plan_operations.json
}

data "aws_iam_policy_document" "plan_operations" {
  statement {
    sid       = "StateBucket"
    effect    = "Allow"
    actions   = ["s3:GetBucketLocation", "s3:ListBucket"]
    resources = [data.aws_s3_bucket.state.arn]
  }
  statement {
    sid       = "StateObjects"
    effect    = "Allow"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = ["${data.aws_s3_bucket.state.arn}/serverless-control-plane/*"]
  }
  statement {
    sid       = "StateLock"
    effect    = "Allow"
    actions   = ["dynamodb:DescribeTable", "dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:DeleteItem"]
    resources = [data.aws_dynamodb_table.lock.arn]
  }
  statement {
    sid       = "PublishSavedPlans"
    effect    = "Allow"
    actions   = ["s3:GetBucketLocation", "s3:ListBucket"]
    resources = [aws_s3_bucket.plans.arn]
  }
  statement {
    sid       = "PublishSavedPlanObjects"
    effect    = "Allow"
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["${aws_s3_bucket.plans.arn}/plans/serverless-control-plane/*"]
  }
  statement {
    sid       = "PublishReleaseObjects"
    effect    = "Allow"
    actions   = ["s3:GetBucketLocation", "s3:GetBucketVersioning", "s3:ListBucket"]
    resources = [aws_s3_bucket.releases.arn]
  }
  statement {
    sid       = "PublishReleaseObjectVersions"
    effect    = "Allow"
    actions   = ["s3:GetObject", "s3:GetObjectVersion", "s3:PutObject"]
    resources = ["${aws_s3_bucket.releases.arn}/releases/serverless-control-plane/*"]
  }
  statement {
    sid       = "EncryptArtifacts"
    effect    = "Allow"
    actions   = ["kms:DescribeKey", "kms:Encrypt", "kms:Decrypt", "kms:GenerateDataKey"]
    resources = [aws_kms_key.plans.arn, aws_kms_key.releases.arn]
  }
}

# New deploy-role grants go in managed policies: the role's inline policies
# are near IAM's 10,240-byte per-role cap.
resource "aws_iam_policy" "apply_runtime_config" {
  name        = "davdeploy-terraform-apply-runtime-config"
  description = "Let the DavDeploy apply role manage the control plane's runtime config parameter"
  tags        = local.common_tags
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = [
        "ssm:AddTagsToResource", "ssm:DeleteParameter", "ssm:GetParameter", "ssm:GetParameters",
        "ssm:ListTagsForResource", "ssm:PutParameter", "ssm:RemoveTagsFromResource"
      ]
      Resource = "arn:${data.aws_partition.current.partition}:ssm:${var.region}:${data.aws_caller_identity.current.account_id}:parameter/davdeploy/runtime-config"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "apply_runtime_config" {
  role       = aws_iam_role.apply.name
  policy_arn = aws_iam_policy.apply_runtime_config.arn
}

resource "aws_iam_policy" "apply_customer_exports_bucket" {
  name        = "davdeploy-terraform-apply-customer-exports-bucket"
  description = "Let the DavDeploy apply role provision the customer export bucket and its guardrails"
  tags        = local.common_tags
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid    = "ProvisionCustomerExportsBucket"
      Effect = "Allow"
      Action = [
        "s3:CreateBucket",
        "s3:PutBucketTagging",
        "s3:TagResource",
        "s3:PutBucketVersioning",
        "s3:PutBucketOwnershipControls",
        "s3:PutBucketPublicAccessBlock",
        "s3:PutEncryptionConfiguration",
        "s3:PutBucketPolicy",
        "s3:PutLifecycleConfiguration",
      ]
      Resource = "arn:${data.aws_partition.current.partition}:s3:::davdeploy-customer-exports-${data.aws_caller_identity.current.account_id}-${var.region}"
      Condition = {
        StringEqualsIfExists = {
          "s3:LocationConstraint" = var.region
        }
      }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "apply_customer_exports_bucket" {
  role       = aws_iam_role.apply.name
  policy_arn = aws_iam_policy.apply_customer_exports_bucket.arn
}

# The control-plane root owns managed policies for its runtime roles, named
# davdeploy-runtime-*. davdeploy-api's inline policies are capped at 10,240 bytes
# in total, and an apply that overflowed them took the API down (#1015). This adds
# no new power: the same role may already put any inline policy on davdeploy-* roles.
resource "aws_iam_policy" "apply_runtime_managed_policies" {
  name        = "davdeploy-terraform-apply-runtime-managed-policies"
  description = "Let the control-plane apply manage its davdeploy-runtime-* managed policies"
  tags        = local.common_tags
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = [
        "iam:CreatePolicy", "iam:DeletePolicy", "iam:CreatePolicyVersion", "iam:DeletePolicyVersion",
        "iam:SetDefaultPolicyVersion", "iam:TagPolicy", "iam:UntagPolicy",
      ]
      Resource = "arn:${data.aws_partition.current.partition}:iam::${data.aws_caller_identity.current.account_id}:policy/davdeploy-runtime-*"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "apply_runtime_managed_policies" {
  role       = aws_iam_role.apply.name
  policy_arn = aws_iam_policy.apply_runtime_managed_policies.arn
}

# The daily CodeBuild budget's action pauses new builds (serverless-control-plane,
# build_capacity.py). Managing an action is separate from managing the budget.
resource "aws_iam_policy" "apply_budget_actions" {
  name        = "davdeploy-terraform-apply-budget-actions"
  description = "Let the control-plane apply manage actions on DavDeploy's own budgets"
  tags        = local.common_tags
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = [
        "budgets:CreateBudgetAction", "budgets:UpdateBudgetAction", "budgets:DeleteBudgetAction",
        "budgets:DescribeBudgetAction", "budgets:DescribeBudgetActionsForBudget", "budgets:ViewBudget",
      ]
      Resource = [
        "arn:${data.aws_partition.current.partition}:budgets::${data.aws_caller_identity.current.account_id}:budget/davdeploy-*",
        "arn:${data.aws_partition.current.partition}:budgets::${data.aws_caller_identity.current.account_id}:budget/davdeploy-*/action/*",
      ]
    }]
  })
}

resource "aws_iam_role_policy_attachment" "apply_budget_actions" {
  role       = aws_iam_role.apply.name
  policy_arn = aws_iam_policy.apply_budget_actions.arn
}

resource "aws_iam_role" "apply" {
  name                 = "davdeploy-terraform-apply-github"
  description          = "GitHub OIDC role for applying only reviewed davdeploy saved plans"
  assume_role_policy   = data.aws_iam_policy_document.apply_assume.json
  max_session_duration = 3600
  tags                 = merge(local.common_tags, { Purpose = "terraform-apply" })
}

resource "aws_iam_role_policy_attachment" "apply_read_only" {
  role       = aws_iam_role.apply.name
  policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/ReadOnlyAccess"
}

resource "aws_iam_role_policy" "apply_backend" {
  name   = "davdeploy-terraform-apply-backend"
  role   = aws_iam_role.apply.id
  policy = data.aws_iam_policy_document.apply_backend.json
}

data "aws_iam_policy_document" "apply_backend" {
  # The Nova state bucket is protected from deletion and is created only by the
  # reviewed state-storage rollout. Keep its one-time provisioning permissions
  # on the exact bucket name and exclude object access and bucket deletion.
  statement {
    sid    = "ProvisionNovaTerraformStateBucket"
    effect = "Allow"
    actions = [
      "s3:CreateBucket",
      "s3:PutBucketTagging",
      "s3:TagResource",
      "s3:PutBucketVersioning",
      "s3:PutBucketOwnershipControls",
      "s3:PutBucketPublicAccessBlock",
      "s3:PutEncryptionConfiguration",
      "s3:PutBucketPolicy",
    ]
    resources = ["arn:${data.aws_partition.current.partition}:s3:::davdeploy-tfstate-${data.aws_caller_identity.current.account_id}-${var.region}"]
    condition {
      test     = "StringEqualsIfExists"
      variable = "s3:LocationConstraint"
      values   = [var.region]
    }
  }
  statement {
    sid       = "CloudTrailAuditBucketLifecycle"
    effect    = "Allow"
    actions   = ["s3:CreateBucket", "s3:DeleteBucket", "s3:PutBucketPolicy", "s3:DeleteBucketPolicy", "s3:PutBucketPublicAccessBlock", "s3:PutBucketOwnershipControls", "s3:PutEncryptionConfiguration", "s3:PutBucketVersioning", "s3:PutBucketTagging"]
    resources = ["arn:${data.aws_partition.current.partition}:s3:::davdeploy-management-audit-${data.aws_caller_identity.current.account_id}-${var.region}"]
  }
  statement {
    sid       = "CloudTrailLifecycle"
    effect    = "Allow"
    actions   = ["cloudtrail:CreateTrail", "cloudtrail:UpdateTrail", "cloudtrail:DeleteTrail", "cloudtrail:StartLogging", "cloudtrail:StopLogging", "cloudtrail:PutEventSelectors", "cloudtrail:AddTags", "cloudtrail:RemoveTags"]
    resources = ["arn:${data.aws_partition.current.partition}:cloudtrail:${var.region}:${data.aws_caller_identity.current.account_id}:trail/davdeploy-management-audit"]
  }
  statement {
    sid       = "StateBucket"
    effect    = "Allow"
    actions   = ["s3:GetBucketLocation", "s3:ListBucket"]
    resources = [data.aws_s3_bucket.state.arn]
  }
  statement {
    sid       = "StateObjects"
    effect    = "Allow"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = ["${data.aws_s3_bucket.state.arn}/serverless-control-plane/*"]
  }
  statement {
    sid       = "StateLock"
    effect    = "Allow"
    actions   = ["dynamodb:DescribeTable", "dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:DeleteItem"]
    resources = [data.aws_dynamodb_table.lock.arn]
  }
  statement {
    sid       = "ReadSavedPlans"
    effect    = "Allow"
    actions   = ["s3:GetBucketLocation", "s3:ListBucket"]
    resources = [aws_s3_bucket.plans.arn]
  }
  statement {
    sid       = "ReadSavedPlanObjects"
    effect    = "Allow"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.plans.arn}/plans/serverless-control-plane/*"]
  }
  statement {
    sid       = "ReadReleaseObjects"
    effect    = "Allow"
    actions   = ["s3:GetObject", "s3:GetObjectVersion"]
    resources = ["${aws_s3_bucket.releases.arn}/releases/serverless-control-plane/*"]
  }
  statement {
    sid       = "DecryptArtifacts"
    effect    = "Allow"
    actions   = ["kms:DescribeKey", "kms:Decrypt"]
    resources = [aws_kms_key.plans.arn, aws_kms_key.releases.arn]
  }
}

resource "aws_iam_role_policy" "apply_control_plane" {
  name   = "davdeploy-serverless-control-plane"
  role   = aws_iam_role.apply.id
  policy = data.aws_iam_policy_document.apply_control_plane.json
}

data "aws_iam_policy_document" "apply_control_plane" {
  # KMS requires CreateAlias permission on both the alias and its target key.
  # The alias is exact, and the key must carry both DavDeploy ownership tags.
  statement {
    sid       = "CreateNovaTerraformStateAlias"
    effect    = "Allow"
    actions   = ["kms:CreateAlias"]
    resources = ["arn:${data.aws_partition.current.partition}:kms:${var.region}:${data.aws_caller_identity.current.account_id}:alias/davdeploy-nova-terraform-state"]
  }
  statement {
    sid       = "AttachNovaTerraformStateAliasToOwnedKey"
    effect    = "Allow"
    actions   = ["kms:CreateAlias"]
    resources = ["arn:${data.aws_partition.current.partition}:kms:${var.region}:${data.aws_caller_identity.current.account_id}:key/*"]
    condition {
      test     = "StringEquals"
      variable = "aws:ResourceTag/Product"
      values   = ["davdeploy"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:ResourceTag/Purpose"
      values   = ["nova-terraform-state"]
    }
  }
  statement {
    sid       = "CreateDavDeployCognitoEmailKey"
    effect    = "Allow"
    actions   = ["kms:CreateKey"]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "aws:RequestTag/Product"
      values   = ["davdeploy"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:RequestTag/ManagedBy"
      values   = ["Terraform"]
    }
  }
  statement {
    sid    = "ManageDavDeployCognitoEmailKey"
    effect = "Allow"
    actions = [
      "kms:DescribeKey", "kms:GetKeyPolicy", "kms:PutKeyPolicy", "kms:ListResourceTags",
      "kms:TagResource", "kms:UntagResource", "kms:EnableKeyRotation", "kms:DisableKeyRotation",
      "kms:ScheduleKeyDeletion", "kms:CancelKeyDeletion", "kms:CreateGrant", "kms:RevokeGrant"
    ]
    resources = ["arn:${data.aws_partition.current.partition}:kms:${var.region}:${data.aws_caller_identity.current.account_id}:key/*"]
    condition {
      test     = "StringEquals"
      variable = "aws:ResourceTag/Product"
      values   = ["davdeploy"]
    }
  }
  # CodeBuild CreateProject does not support resource-level authorization; require
  # the product and Terraform request tags, then scope later lifecycle calls by ARN.
  statement {
    sid    = "CodeBuildProjectCreate"
    effect = "Allow"
    actions = [
      "codebuild:CreateProject"
    ]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "aws:RequestTag/Product"
      values   = ["davdeploy"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:RequestTag/ManagedBy"
      values   = ["Terraform"]
    }
  }
  statement {
    sid    = "CodeBuildProjectLifecycle"
    effect = "Allow"
    actions = [
      "codebuild:UpdateProject",
      "codebuild:DeleteProject",
      "codebuild:TagResource",
      "codebuild:UntagResource"
    ]
    resources = [
      "arn:${data.aws_partition.current.partition}:codebuild:${var.region}:${data.aws_caller_identity.current.account_id}:project/davdeploy-customer-executor",
      "arn:${data.aws_partition.current.partition}:codebuild:${var.region}:${data.aws_caller_identity.current.account_id}:project/davdeploy-nova-*"
    ]
  }
  statement {
    sid    = "Networking"
    effect = "Allow"
    actions = [
      "ec2:CreateVpc", "ec2:DeleteVpc", "ec2:ModifyVpcAttribute",
      "ec2:CreateSubnet", "ec2:DeleteSubnet", "ec2:ModifySubnetAttribute",
      "ec2:CreateSecurityGroup", "ec2:DeleteSecurityGroup",
      "ec2:AuthorizeSecurityGroupIngress", "ec2:AuthorizeSecurityGroupEgress",
      "ec2:RevokeSecurityGroupIngress", "ec2:RevokeSecurityGroupEgress",
      "ec2:CreateTags", "ec2:DeleteTags"
    ]
    resources = ["*"]
  }
  statement {
    sid    = "Database"
    effect = "Allow"
    actions = [
      "rds:AddTagsToResource", "rds:RemoveTagsFromResource",
      "rds:CreateDBCluster", "rds:ModifyDBCluster", "rds:DeleteDBCluster",
      "rds:CreateDBInstance", "rds:ModifyDBInstance", "rds:DeleteDBInstance",
      "rds:CreateDBSubnetGroup", "rds:ModifyDBSubnetGroup", "rds:DeleteDBSubnetGroup"
    ]
    resources = ["*"]
  }
  statement {
    sid    = "DavDeployClusterParameterGroups"
    effect = "Allow"
    actions = [
      "rds:CreateDBClusterParameterGroup",
      "rds:ModifyDBClusterParameterGroup",
    ]
    resources = [
      "arn:${data.aws_partition.current.partition}:rds:${var.region}:${data.aws_caller_identity.current.account_id}:cluster-pg:davdeploy-aurora-postgresql*"
    ]
  }
  statement {
    sid    = "Runtime"
    effect = "Allow"
    actions = [
      "lambda:CreateFunction", "lambda:UpdateFunctionCode", "lambda:UpdateFunctionConfiguration",
      "lambda:DeleteFunction", "lambda:AddPermission", "lambda:RemovePermission", "lambda:TagResource", "lambda:UntagResource",
    ]
    resources = ["arn:${data.aws_partition.current.partition}:lambda:${var.region}:${data.aws_caller_identity.current.account_id}:function:davdeploy-*"]
  }
  statement {
    sid       = "RuntimeEventSources"
    effect    = "Allow"
    actions   = ["lambda:CreateEventSourceMapping", "lambda:UpdateEventSourceMapping", "lambda:DeleteEventSourceMapping"]
    resources = ["*"]
    condition {
      test     = "ArnLike"
      variable = "lambda:FunctionArn"
      values   = ["arn:${data.aws_partition.current.partition}:lambda:${var.region}:${data.aws_caller_identity.current.account_id}:function:davdeploy-worker"]
    }
  }
  statement {
    sid    = "Identity"
    effect = "Allow"
    actions = [
      "cognito-idp:CreateUserPool", "cognito-idp:UpdateUserPool", "cognito-idp:DeleteUserPool",
      "cognito-idp:CreateUserPoolClient", "cognito-idp:UpdateUserPoolClient", "cognito-idp:DeleteUserPoolClient",
      "cognito-idp:CreateUserPoolDomain", "cognito-idp:DeleteUserPoolDomain",
      "cognito-idp:SetUserPoolMfaConfig", "cognito-idp:TagResource", "cognito-idp:UntagResource"
    ]
    resources = ["*"]
  }
  statement {
    sid    = "ApiGateway"
    effect = "Allow"
    actions = [
      "apigateway:POST", "apigateway:PUT", "apigateway:PATCH", "apigateway:DELETE",
      "apigateway:TagResource", "apigateway:UntagResource"
    ]
    resources = [
      "arn:${data.aws_partition.current.partition}:apigateway:${var.region}::/apis*",
      "arn:${data.aws_partition.current.partition}:apigateway:${var.region}::/tags/arn%3Aaws%3Aapigateway%3A${var.region}%3A%3A%2Fv2%2Fapis%2F*"
    ]
  }
  statement {
    sid    = "RdsManagedMasterSecrets"
    effect = "Allow"
    actions = [
      "secretsmanager:CreateSecret", "secretsmanager:TagResource"
    ]
    resources = ["arn:${data.aws_partition.current.partition}:secretsmanager:${var.region}:${data.aws_caller_identity.current.account_id}:secret:rds!cluster-*"]
  }
  statement {
    sid    = "Queues"
    effect = "Allow"
    actions = [
      "sqs:CreateQueue", "sqs:DeleteQueue", "sqs:SetQueueAttributes", "sqs:TagQueue", "sqs:UntagQueue"
    ]
    resources = ["arn:${data.aws_partition.current.partition}:sqs:${var.region}:${data.aws_caller_identity.current.account_id}:davdeploy-*"]
  }
  statement {
    sid    = "Schedules"
    effect = "Allow"
    actions = [
      "events:PutRule", "events:DeleteRule", "events:PutTargets", "events:RemoveTargets", "events:TagResource", "events:UntagResource"
    ]
    resources = ["arn:${data.aws_partition.current.partition}:events:${var.region}:${data.aws_caller_identity.current.account_id}:rule/davdeploy-*"]
  }
  statement {
    sid       = "Budgets"
    effect    = "Allow"
    actions   = ["budgets:CreateBudget", "budgets:ModifyBudget", "budgets:DeleteBudget"]
    resources = ["arn:${data.aws_partition.current.partition}:budgets::${data.aws_caller_identity.current.account_id}:budget/davdeploy-*"]
  }
  statement {
    sid    = "OperationalLogs"
    effect = "Allow"
    actions = [
      "logs:CreateLogGroup", "logs:DeleteLogGroup", "logs:PutRetentionPolicy",
      "logs:DeleteRetentionPolicy", "logs:TagResource", "logs:UntagResource",
      "logs:PutMetricFilter", "logs:DeleteMetricFilter"
    ]
    resources = [
      "arn:${data.aws_partition.current.partition}:logs:${var.region}:${data.aws_caller_identity.current.account_id}:log-group:/aws/lambda/davdeploy-*",
      "arn:${data.aws_partition.current.partition}:logs:${var.region}:${data.aws_caller_identity.current.account_id}:log-group:/aws/lambda/davdeploy-*:*",
      "arn:${data.aws_partition.current.partition}:logs:${var.region}:${data.aws_caller_identity.current.account_id}:log-group:/aws/apigateway/davdeploy*",
      "arn:${data.aws_partition.current.partition}:logs:${var.region}:${data.aws_caller_identity.current.account_id}:log-group:/aws/apigateway/davdeploy*:*"
    ]
  }
  statement {
    sid    = "NovaPlanOnlyLogs"
    effect = "Allow"
    actions = [
      "logs:CreateLogGroup", "logs:DeleteLogGroup", "logs:PutRetentionPolicy",
      "logs:ListTagsForResource", "logs:TagResource", "logs:UntagResource"
    ]
    resources = [
      # One pattern for the plan-only and saved-plan-apply runners (and their
      # ":*" stream ARNs): this role's inline policies are near IAM's 10,240-byte cap.
      "arn:${data.aws_partition.current.partition}:logs:${var.region}:${data.aws_caller_identity.current.account_id}:log-group:/aws/codebuild/davdeploy-nova-*"
    ]
  }
  # API Gateway creates a CloudWatch Logs delivery when stage access logging is enabled.
  # CloudWatch Logs log-delivery actions do not support resource-level restrictions.
  statement {
    sid    = "ApiGatewayAccessLogDelivery"
    effect = "Allow"
    actions = [
      "logs:CreateLogDelivery", "logs:GetLogDelivery", "logs:UpdateLogDelivery",
      "logs:DeleteLogDelivery", "logs:ListLogDeliveries", "logs:DescribeLogGroups",
      "logs:DescribeResourcePolicies", "logs:PutResourcePolicy"
    ]
    resources = ["*"]
  }
  statement {
    sid    = "OperationalAlarms"
    effect = "Allow"
    actions = [
      "cloudwatch:PutMetricAlarm", "cloudwatch:DeleteAlarms",
      "cloudwatch:TagResource", "cloudwatch:UntagResource"
    ]
    resources = ["arn:${data.aws_partition.current.partition}:cloudwatch:${var.region}:${data.aws_caller_identity.current.account_id}:alarm:davdeploy-*"]
  }
  statement {
    sid    = "OperationalNotifications"
    effect = "Allow"
    actions = [
      "sns:CreateTopic", "sns:DeleteTopic", "sns:SetTopicAttributes",
      "sns:TagResource", "sns:UntagResource", "sns:Subscribe", "sns:Unsubscribe"
    ]
    resources = ["arn:${data.aws_partition.current.partition}:sns:${var.region}:${data.aws_caller_identity.current.account_id}:davdeploy-*"]
  }
  statement {
    # This existing davdeploy role boundary already includes the opt-in Nova plan role.
    sid    = "RuntimeRoles"
    effect = "Allow"
    actions = [
      "iam:CreateRole", "iam:DeleteRole", "iam:UpdateAssumeRolePolicy", "iam:TagRole", "iam:UntagRole",
      "iam:PutRolePolicy", "iam:DeleteRolePolicy", "iam:AttachRolePolicy", "iam:DetachRolePolicy", "iam:PassRole"
    ]
    resources = ["arn:${data.aws_partition.current.partition}:iam::${data.aws_caller_identity.current.account_id}:role/davdeploy-*"]
  }
  statement {
    sid       = "RdsServiceRole"
    effect    = "Allow"
    actions   = ["iam:CreateServiceLinkedRole"]
    resources = ["arn:${data.aws_partition.current.partition}:iam::*:role/aws-service-role/rds.amazonaws.com/AWSServiceRoleForRDS"]
    condition {
      test     = "StringEquals"
      variable = "iam:AWSServiceName"
      values   = ["rds.amazonaws.com"]
    }
  }
  statement {
    sid       = "CognitoEmailServiceRole"
    effect    = "Allow"
    actions   = ["iam:CreateServiceLinkedRole"]
    resources = ["arn:${data.aws_partition.current.partition}:iam::${data.aws_caller_identity.current.account_id}:role/aws-service-role/email.cognito-idp.amazonaws.com/AWSServiceRoleForAmazonCognitoIdpEmailService"]
    condition {
      test     = "StringEquals"
      variable = "iam:AWSServiceName"
      values   = ["email.cognito-idp.amazonaws.com"]
    }
  }
}
