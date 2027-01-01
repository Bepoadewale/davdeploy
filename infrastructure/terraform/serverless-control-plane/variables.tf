variable "region" {
  type        = string
  description = "AWS region for the davdeploy control plane."
  default     = "us-east-1"
}

variable "frontend_origin" {
  type        = string
  description = "Exact HTTPS Cloudflare Pages or custom-domain origin."

  validation {
    condition     = can(regex("^https://[^/]+$", var.frontend_origin))
    error_message = "frontend_origin must be one exact HTTPS origin without a trailing slash."
  }
}

variable "application_rate_limit_per_minute" {
  type        = number
  description = "Per-Lambda-instance fallback limit for non-health API requests. API Gateway route limits remain the primary distributed control."
  default     = 60

  validation {
    condition     = var.application_rate_limit_per_minute >= 1 && var.application_rate_limit_per_minute <= 600
    error_message = "application_rate_limit_per_minute must be between 1 and 600."
  }
}

variable "artifact_bucket" {
  type        = string
  description = "Existing private S3 bucket containing the verified Lambda package."
}

variable "artifact_key" {
  type        = string
  description = "Versioned S3 key for the verified Lambda zip package."
}

variable "artifact_object_version" {
  type        = string
  description = "Optional immutable S3 object version for the Lambda package."
  default     = null
}

variable "customer_execution_state_bucket" {
  type        = string
  description = "Versioned control-plane bucket used only for per-connection customer Terraform state."
}

variable "customer_execution_lock_table" {
  type        = string
  description = "Control-plane DynamoDB lock table used for per-connection customer Terraform state."
}

variable "customer_execution_artifact_key" {
  type        = string
  description = "Immutable S3 key for the reviewed customer execution runner archive."
}

variable "customer_execution_kms_key_arns" {
  type        = list(string)
  description = "Customer-managed KMS keys the isolated runner needs to decrypt its reviewed release and result artifacts."
  default     = []
}

variable "enable_nova_plan_reviews" {
  type        = bool
  description = "Enable encrypted, tenant-scoped Nova saved-plan review storage. This does not enable apply or destroy."
  default     = false
}

variable "enable_nova_plan_role_verification" {
  type        = bool
  description = "Allow the API to verify trust/account identity for customer roles named davdeployPlan-*. This does not attest the role's effective permissions or enable customer deployment. Defaults to false."
  default     = false
}

variable "enable_nova_plan_credential_broker" {
  type        = bool
  description = "Allow only the fixed Nova plan CodeBuild attempt to request proposal-scoped temporary customer-role credentials through the control plane. Defaults to false."
  default     = false

  validation {
    condition     = !var.enable_nova_plan_credential_broker || var.enable_nova_plan_role_verification
    error_message = "Nova plan credential brokerage requires customer plan-role identity verification."
  }
}

variable "nova_plan_artifact_bucket" {
  type        = string
  description = "Existing versioned SSE-KMS Terraform plan bucket used for Nova artifacts when review storage is enabled."
  default     = ""

  validation {
    condition     = var.nova_plan_artifact_bucket == "" || can(regex("^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$", var.nova_plan_artifact_bucket))
    error_message = "nova_plan_artifact_bucket must be an S3 bucket name."
  }
}

variable "nova_plan_kms_key_arn" {
  type        = string
  description = "Exact KMS key ARN used by the existing Terraform plan bucket for Nova saved-plan artifacts."
  default     = ""

  validation {
    condition     = var.nova_plan_kms_key_arn == "" || can(regex("^arn:aws:kms:[a-z0-9-]+:[0-9]{12}:key/[A-Za-z0-9-]+$", var.nova_plan_kms_key_arn))
    error_message = "nova_plan_kms_key_arn must be a concrete AWS KMS key ARN."
  }
}

variable "nova_plan_runner_release_kms_key_arn" {
  type        = string
  description = "Exact KMS key used to encrypt the immutable Lambda release archive that contains the fixed Nova runner."
  default     = ""

  validation {
    condition     = var.nova_plan_runner_release_kms_key_arn == "" || can(regex("^arn:aws:kms:[a-z0-9-]+:[0-9]{12}:key/[A-Za-z0-9-]+$", var.nova_plan_runner_release_kms_key_arn))
    error_message = "nova_plan_runner_release_kms_key_arn must be a concrete AWS KMS key ARN."
  }
}

variable "enable_nova_plan_only_runner" {
  type        = bool
  description = "Provision the isolated fixed Nova plan-only CodeBuild runner and expose it to the API. Keep disabled until its required state and policy gates are ready."
  default     = false

  validation {
    condition     = !var.enable_nova_plan_only_runner || (var.nova_plan_artifact_bucket != "" && var.nova_plan_kms_key_arn != "" && var.nova_plan_runner_release_kms_key_arn != "" && var.artifact_key != "" && var.artifact_object_version != null && var.artifact_object_version != "")
    error_message = "The Nova plan-only runner requires versioned plan storage, a fixed release KMS key, and an exact immutable Lambda package version."
  }

  validation {
    condition     = !var.enable_nova_plan_only_runner || var.enable_nova_plan_reviews
    error_message = "The Nova plan-only runner requires Nova plan reviews so the API has the permissions needed to stage and reconcile requests."
  }

  validation {
    condition     = !var.enable_nova_plan_only_runner || var.enable_nova_plan_role_verification
    error_message = "The Nova plan-only runner requires plan-role trust/account verification to be enabled."
  }

  validation {
    condition     = !var.enable_nova_plan_only_runner || var.enable_nova_plan_credential_broker
    error_message = "The Nova plan-only runner requires its run-scoped control-plane credential broker."
  }
}

variable "enable_nova_exact_plan_apply_runner" {
  type        = bool
  description = "Provision the separate disabled-by-default CodeBuild boundary for exact saved-plan apply. The API dispatch readiness flag remains closed until both this runner and the separate credential broker are enabled; customer role permission verification and lifecycle certification are still required."
  default     = false

  validation {
    condition     = !var.enable_nova_exact_plan_apply_runner || var.enable_nova_plan_only_runner
    error_message = "Nova exact-plan apply requires the isolated Nova plan-only boundary."
  }

  validation {
    condition     = !var.enable_nova_exact_plan_apply_runner || var.enable_nova_plan_reviews
    error_message = "Nova exact-plan apply requires encrypted plan review artifacts."
  }

  validation {
    condition     = !var.enable_nova_exact_plan_apply_runner || var.enable_nova_terraform_state_api
    error_message = "Nova exact-plan apply requires tenant-scoped remote state and locking."
  }
}

variable "enable_nova_exact_plan_apply_credential_broker" {
  type        = bool
  description = "Allow only the exact active apply build to request short-lived credentials for its verified customer execution role. Keep disabled until the fixed apply worker and lifecycle gates are independently verified."
  default     = false

  validation {
    condition     = !var.enable_nova_exact_plan_apply_credential_broker || var.enable_nova_exact_plan_apply_runner
    error_message = "The Nova apply credential broker requires the separate exact-plan apply runner."
  }
}

variable "enable_nova_apply_role_onboarding" {
  type        = bool
  description = "Allow workspace administrators to generate a CloudFormation Quick Create link for the dedicated customer Nova apply role. This does not provision the role or enable apply."
  default     = false

  validation {
    condition     = !var.enable_nova_apply_role_onboarding || var.enable_nova_plan_role_verification
    error_message = "Nova apply-role onboarding requires customer plan-role verification to be configured."
  }
}

variable "nova_apply_role_template_url" {
  type        = string
  description = "Public immutable content-hash URL for the separate customer Nova apply-role template."
  default     = ""

  validation {
    condition     = var.nova_apply_role_template_url == "" || can(regex("^https://[a-z0-9.-]+\\.s3\\.[a-z0-9-]+\\.amazonaws\\.com/cloudformation/customer-nova-apply-role-[0-9a-f]{64}\\.yaml$", var.nova_apply_role_template_url))
    error_message = "nova_apply_role_template_url must be an immutable content-hash S3 template URL."
  }

  validation {
    condition     = !var.enable_nova_apply_role_onboarding || var.nova_apply_role_template_url != ""
    error_message = "Nova apply-role onboarding requires the published customer role template URL."
  }
}

variable "enable_nova_terraform_state_storage" {
  type        = bool
  description = "Provision the private versioned KMS state bucket. This does not enable the HTTP API or change the backend-free Nova runner."
  default     = false
}

variable "enable_nova_terraform_state_api" {
  type        = bool
  description = "Enable the tenant-scoped HTTP state API and remote-state worker path. Defaults off."
  default     = false

  validation {
    condition = !var.enable_nova_terraform_state_api || (
      var.enable_nova_plan_only_runner &&
      var.enable_nova_terraform_state_storage &&
      can(regex("^https://[A-Za-z0-9.-]+(:[0-9]+)?$", var.nova_terraform_state_api_url))
    )
    error_message = "Nova remote state requires the isolated plan runner, encrypted state storage, and an HTTPS state API origin."
  }
}

variable "nova_terraform_state_api_url" {
  type        = string
  description = "HTTPS origin of the public DavDeploy state API; required only when remote state is enabled."
  default     = ""
}

variable "enable_customer_cloud_execution" {
  type        = bool
  description = "Explicitly enable bounded authenticated customer plan/apply submissions. Defaults to false."
  default     = false
}

variable "enable_serverless_api_hosted_certification" {
  type        = bool
  description = "Enable the isolated Lambda/API certification route for allowlisted workspaces only. Defaults to false."
  default     = false
}

variable "enable_github_app_read_only" {
  type        = bool
  description = "Explicitly enable the configured GitHub App for read-only private repository onboarding."
  default     = false
}

variable "github_app_id" {
  type        = string
  description = "Non-secret GitHub App ID used only when read-only App onboarding is enabled."
  default     = ""
}

variable "github_app_credential_secret_arn" {
  type        = string
  description = "Dedicated Secrets Manager ARN holding a JSON private-key.pem value; never place the key in Terraform variables or state."
  default     = ""

  validation {
    condition = !var.enable_github_app_read_only || alltrue([
      var.github_app_id != "",
      var.github_app_credential_secret_arn != "",
    ])
    error_message = "Enabled GitHub App onboarding requires the App ID and a dedicated private-key secret ARN."
  }
}

variable "github_app_oauth_secret_arn" {
  type        = string
  description = "Dedicated Secrets Manager ARN holding JSON client_id, client_secret and webhook_secret values for the GitHub App; never place either in Terraform variables or state. The secret's resource policy must allow davdeploy-api to read it."
  default     = ""
}

variable "aws_connect_template_url" {
  type        = string
  description = "Public immutable content-hash URL for the one-stack customer connection template (discovery, plan and apply roles)."
  default     = ""

  validation {
    condition     = var.aws_connect_template_url == "" || can(regex("^https://[a-z0-9.-]+\\.s3\\.[a-z0-9-]+\\.amazonaws\\.com/cloudformation/customer-connect-[0-9a-f]{64}\\.yaml$", var.aws_connect_template_url))
    error_message = "aws_connect_template_url must be an immutable content-hash S3 template URL."
  }
}

variable "aws_connection_template_url" {
  type        = string
  description = "Immutable public S3 HTTPS URL for the reviewed customer AWS connection CloudFormation template. Supplied only by the protected Terraform-plan environment."
}

variable "cognito_domain_prefix" {
  type        = string
  description = "Globally unique Cognito managed-login domain prefix."
}

variable "google_identity_provider_enabled" {
  type        = bool
  description = "Expose Google after the provider is configured outside Terraform state."
  default     = false
}

variable "ses_identity_arn" {
  type        = string
  description = "Verified SES identity ARN for production OTP email. Empty uses Cognito default email delivery."
  default     = ""
}

variable "ses_from_address" {
  type        = string
  description = "Verified From address used when ses_identity_arn is set."
  default     = ""
}

variable "resend_invitation_parameter_name" {
  type        = string
  description = "Optional Standard SSM SecureString name containing the Resend invitation API key. The secret value is never a Terraform input."
  default     = ""
}

variable "edge_origin_token_parameter_name" {
  type        = string
  description = "Optional SecureString SSM parameter holding the Cloudflare Worker origin token. Empty keeps the direct API path available during a staged edge rollout."
  default     = ""
}

variable "database_name" {
  type        = string
  description = "Aurora PostgreSQL database name."
  default     = "davdeploy"
}

variable "aurora_engine_version" {
  type        = string
  description = "Aurora PostgreSQL version approved for Data API and Serverless v2."
  default     = "16.15"
}

variable "aurora_min_capacity" {
  type        = number
  description = "Minimum Aurora capacity units."
  default     = 0
}

variable "aurora_seconds_until_auto_pause" {
  type        = number
  description = "Idle time before Aurora scales to zero when the selected engine supports auto-pause."
  default     = 900
}

variable "aurora_max_capacity" {
  type        = number
  description = "Maximum Aurora capacity units."
  default     = 2
}

variable "database_deletion_protection" {
  type        = bool
  description = "Protect the control-plane database from accidental deletion."
  default     = true
}

variable "monthly_budget_usd" {
  type        = number
  description = "Alerting threshold only. It does not automatically stop resources."
  default     = 50
}

variable "budget_notification_email" {
  type        = string
  description = "Optional operator email for budget alerts."
  default     = ""
  sensitive   = true
}

variable "nova_model_id" {
  type        = string
  description = "Amazon Nova 2 Lite inference profile."
  default     = "us.amazon.nova-2-lite-v1:0"
}

variable "nova_input_price_per_million_usd" {
  type        = number
  description = "Nova 2 Lite on-demand input price, USD per million tokens. Source: AWS Price List, AmazonBedrock us-east-1, usage type USE1-Nova2.0Lite-input-tokens ($0.00033 per 1K)."
  default     = 0.33

  validation {
    condition     = var.nova_input_price_per_million_usd >= 0
    error_message = "nova_input_price_per_million_usd cannot be negative."
  }
}

variable "nova_output_price_per_million_usd" {
  type        = number
  description = "Nova 2 Lite on-demand output price, USD per million tokens. Source: AWS Price List, AmazonBedrock us-east-1, usage type USE1-Nova2.0Lite-output-tokens ($0.00275 per 1K)."
  default     = 2.75

  validation {
    condition     = var.nova_output_price_per_million_usd >= 0
    error_message = "nova_output_price_per_million_usd cannot be negative."
  }
}

variable "nova_pricing_catalog_version" {
  type        = string
  description = "AWS Price List publication the Nova token prices were read from. Update it with the prices."
  default     = "aws-price-list/AmazonBedrock/us-east-1/20261204184017"
}

variable "nova_intent_schema_repair_attempts" {
  type        = number
  description = "Maximum locally validated Nova intent schema repairs, bounded from zero to two."
  default     = 1

  validation {
    condition = (
      var.nova_intent_schema_repair_attempts >= 0 &&
      var.nova_intent_schema_repair_attempts <= 2 &&
      floor(var.nova_intent_schema_repair_attempts) == var.nova_intent_schema_repair_attempts
    )
    error_message = "nova_intent_schema_repair_attempts must be an integer from zero to two."
  }
}

variable "public_api_url" {
  description = "The API's public edge URL, shown as the deploy-on-push webhook's address."
  type        = string
  default     = "https://api.davdeploy.tech"

  validation {
    condition     = can(regex("^https://[A-Za-z0-9.-]+$", var.public_api_url))
    error_message = "public_api_url must be an https origin without a path."
  }
}

variable "turnstile_secret_parameter_name" {
  type        = string
  description = "SSM SecureString parameter holding the Cloudflare Turnstile secret key. When set, self sign-up must pass the Turnstile check; empty leaves sign-up unchecked."
  default     = ""
}

variable "daily_build_minute_cap" {
  type        = number
  default     = 300
  description = "DavDeploy-account CodeBuild minutes per UTC day before the API stops starting builds; 0 turns the cap off."
  validation {
    condition     = var.daily_build_minute_cap >= 0
    error_message = "daily_build_minute_cap must not be negative."
  }
}

variable "daily_codebuild_budget_usd" {
  type        = number
  default     = 5
  description = "Daily CodeBuild spend at which AWS Budgets emails the operator."
  validation {
    condition     = var.daily_codebuild_budget_usd > 0
    error_message = "daily_codebuild_budget_usd must be positive."
  }
}

variable "monthly_codebuild_budget_usd" {
  type        = number
  default     = 60
  description = "Monthly CodeBuild spend at which AWS Budgets pauses every new DavDeploy build. Budgets actions do not support daily budgets."
  validation {
    condition     = var.monthly_codebuild_budget_usd > 0
    error_message = "monthly_codebuild_budget_usd must be positive."
  }
}
