"""Classify Terraform plan diagnostics without printing their contents."""

from __future__ import annotations

import re
import sys
from pathlib import Path

MAX_DIAGNOSTIC_BYTES = 1024 * 1024

# The output vocabulary is deliberately fixed. These patterns only select a
# category; no matching text, provider response, address, or value is emitted.
DIAGNOSTIC_CATEGORIES = (
    (
        "aws_explicit_access_denial",
        re.compile(r"\baccessdenied(?:exception)?\b|\bunauthorizedoperation\b", re.IGNORECASE),
    ),
    (
        "authorization_wording_without_aws_code",
        re.compile(r"not authorized|forbidden", re.IGNORECASE),
    ),
    (
        "aws_throttling",
        re.compile(
            r"throttl(?:e|ed|ing)|requestlimitexceeded|too many requests|rate exceeded",
            re.IGNORECASE,
        ),
    ),
    (
        "aws_resource_not_found",
        re.compile(r"resourcenotfound|nosuchentity|not found|could not be found", re.IGNORECASE),
    ),
    (
        "aws_validation_failure",
        re.compile(r"validationexception|invalidparameter|invalidparametercombination", re.IGNORECASE),
    ),
    (
        "network_or_timeout",
        re.compile(
            r"deadline exceeded|timed? out|timeout|connection reset|connection refused|no such host",
            re.IGNORECASE,
        ),
    ),
    (
        "terraform_configuration_error",
        re.compile(
            r"invalid index|unsupported attribute|no declaration|inconsistent conditional result",
            re.IGNORECASE,
        ),
    ),
    (
        "terraform_provider_failure",
        re.compile(
            r"plugin did not respond|provider produced inconsistent|plugin crashed",
            re.IGNORECASE,
        ),
    ),
)

SAFE_AWS_ACTIONS = {
    ("iam", "getrole"): "iam:GetRole",
    ("iam", "getrolepolicy"): "iam:GetRolePolicy",
    ("iam", "listrolepolicies"): "iam:ListRolePolicies",
    ("iam", "listattachedrolepolicies"): "iam:ListAttachedRolePolicies",
    ("iam", "getpolicy"): "iam:GetPolicy",
    ("iam", "getpolicyversion"): "iam:GetPolicyVersion",
    ("lambda", "getfunction"): "lambda:GetFunction",
    ("lambda", "getfunctionconfiguration"): "lambda:GetFunctionConfiguration",
    ("lambda", "getpolicy"): "lambda:GetPolicy",
    ("lambda", "listtags"): "lambda:ListTags",
    ("lambda", "getfunctioneventinvokeconfig"): "lambda:GetFunctionEventInvokeConfig",
    ("s3", "getbucketversioning"): "s3:GetBucketVersioning",
    ("s3", "getbucketlifecycleconfiguration"): "s3:GetBucketLifecycleConfiguration",
    ("s3", "getbucketlogging"): "s3:GetBucketLogging",
    ("s3", "getbucketencryption"): "s3:GetBucketEncryption",
    ("s3", "getbucketpublicaccessblock"): "s3:GetBucketPublicAccessBlock",
    ("s3", "getbucketobjectlockconfiguration"): "s3:GetBucketObjectLockConfiguration",
    ("s3", "getbucketreplication"): "s3:GetBucketReplication",
    ("s3", "getbucketcors"): "s3:GetBucketCors",
    ("s3", "getbucketownershipcontrols"): "s3:GetBucketOwnershipControls",
    ("s3", "getbucketacl"): "s3:GetBucketAcl",
    ("s3", "getaccelerateconfiguration"): "s3:GetAccelerateConfiguration",
    ("s3", "getbucketpolicy"): "s3:GetBucketPolicy",
    ("s3", "getbuckettagging"): "s3:GetBucketTagging",
    ("rds", "describedbclusters"): "rds:DescribeDBClusters",
    ("rds", "describedbinstances"): "rds:DescribeDBInstances",
    ("rds", "describedbsubnetgroups"): "rds:DescribeDBSubnetGroups",
    ("rds", "describeglobalclusters"): "rds:DescribeGlobalClusters",
    ("events", "listtargetsbyrule"): "events:ListTargetsByRule",
    ("cloudtrail", "describetrails"): "cloudtrail:DescribeTrails",
    ("cloudtrail", "gettrailstatus"): "cloudtrail:GetTrailStatus",
    ("logs", "describemetricfilters"): "logs:DescribeMetricFilters",
    ("cloudwatch", "describealarms"): "cloudwatch:DescribeAlarms",
    ("cloudwatch", "listtagsforresource"): "cloudwatch:ListTagsForResource",
    ("kms", "listaliases"): "kms:ListAliases",
}
AWS_OPERATION_PATTERN = re.compile(
    r"operation error\s+([A-Za-z0-9_-]+):\s*([A-Za-z0-9_]+)", re.IGNORECASE
)
TERRAFORM_RESOURCE_PATTERN = re.compile(r"\baws_[a-z0-9_]+\b", re.IGNORECASE)
TERRAFORM_RESOURCE_ADDRESS_PATTERN = re.compile(
    r"\b(aws_[a-z0-9_]+)\.([a-zA-Z0-9_-]+)\b", re.IGNORECASE
)
SAFE_TERRAFORM_RESOURCE_TYPES = {
    "aws_apigatewayv2_api",
    "aws_apigatewayv2_authorizer",
    "aws_apigatewayv2_integration",
    "aws_apigatewayv2_route",
    "aws_apigatewayv2_stage",
    "aws_budgets_budget",
    "aws_cloudtrail",
    "aws_cloudwatch_event_rule",
    "aws_cloudwatch_event_target",
    "aws_cloudwatch_log_group",
    "aws_cloudwatch_log_metric_filter",
    "aws_cloudwatch_metric_alarm",
    "aws_codebuild_project",
    "aws_cognito_user_pool",
    "aws_cognito_user_pool_client",
    "aws_cognito_user_pool_domain",
    "aws_db_subnet_group",
    "aws_iam_role",
    "aws_iam_role_policy",
    "aws_iam_role_policy_attachment",
    "aws_kms_alias",
    "aws_kms_key",
    "aws_lambda_event_source_mapping",
    "aws_lambda_function",
    "aws_lambda_permission",
    "aws_rds_cluster",
    "aws_rds_cluster_instance",
    "aws_s3_bucket",
    "aws_s3_bucket_ownership_controls",
    "aws_s3_bucket_policy",
    "aws_s3_bucket_public_access_block",
    "aws_s3_bucket_server_side_encryption_configuration",
    "aws_s3_bucket_versioning",
    "aws_security_group",
    "aws_sns_topic",
    "aws_sns_topic_subscription",
    "aws_sqs_queue",
    "aws_sqs_queue_policy",
    "aws_subnet",
    "aws_vpc",
}
SAFE_TERRAFORM_RESOURCE_ADDRESSES = {
    "aws_lambda_function.api",
    "aws_lambda_function.cognito_email_sender",
    "aws_lambda_function.cognito_link",
    "aws_lambda_function.migrate",
    "aws_lambda_function.policy",
    "aws_lambda_function.worker",
}


def classify_diagnostic_categories(diagnostics: str) -> tuple[str, ...]:
    """Return only fixed categories that match an otherwise private diagnostic."""
    explicit_denial = DIAGNOSTIC_CATEGORIES[0][1].search(diagnostics)
    categories = tuple(
        category
        for category, pattern in DIAGNOSTIC_CATEGORIES
        if pattern.search(diagnostics)
        and not (explicit_denial and category == "authorization_wording_without_aws_code")
    )
    return categories or ("terraform_plan_unknown_failure",)


def allowlisted_aws_actions(diagnostics: str) -> tuple[str, ...]:
    """Extract only operation pairs present in the fixed AWS action allowlist."""
    actions = {
        SAFE_AWS_ACTIONS[(service.lower(), action.lower())]
        for service, action in AWS_OPERATION_PATTERN.findall(diagnostics)
        if (service.lower(), action.lower()) in SAFE_AWS_ACTIONS
    }
    return tuple(sorted(actions))


def allowlisted_terraform_resource_types(diagnostics: str) -> tuple[str, ...]:
    """Return only resource types declared in the control-plane Terraform root."""
    resource_types = {
        token.lower()
        for token in TERRAFORM_RESOURCE_PATTERN.findall(diagnostics)
        if token.lower() in SAFE_TERRAFORM_RESOURCE_TYPES
    }
    return tuple(sorted(resource_types))


def allowlisted_terraform_resource_addresses(diagnostics: str) -> tuple[str, ...]:
    """Return only statically declared addresses from the control-plane root."""
    addresses = {
        f"{resource_type.lower()}.{label.lower()}"
        for resource_type, label in TERRAFORM_RESOURCE_ADDRESS_PATTERN.findall(diagnostics)
        if f"{resource_type.lower()}.{label.lower()}" in SAFE_TERRAFORM_RESOURCE_ADDRESSES
    }
    return tuple(sorted(addresses))


def summarize_file(path: Path) -> str:
    with path.open("rb") as diagnostic_file:
        raw = diagnostic_file.read(MAX_DIAGNOSTIC_BYTES)
    diagnostics = raw.decode("utf-8", errors="replace")
    categories = ",".join(classify_diagnostic_categories(diagnostics))
    actions = allowlisted_aws_actions(diagnostics)
    resource_types = allowlisted_terraform_resource_types(diagnostics)
    resource_addresses = allowlisted_terraform_resource_addresses(diagnostics)
    safe_details = []
    if actions:
        safe_details.append(f"aws_actions={','.join(actions)}")
    if resource_types:
        safe_details.append(f"terraform_resource_types={','.join(resource_types)}")
    if resource_addresses:
        safe_details.append(f"terraform_resource_addresses={','.join(resource_addresses)}")
    detail_suffix = f"; {'; '.join(safe_details)}" if safe_details else ""
    suffix = ",diagnostic_truncated=true" if len(raw) == MAX_DIAGNOSTIC_BYTES else ""
    return (
        f"Terraform plan failed; diagnostic_categories={categories}{detail_suffix}{suffix}. "
        "Raw diagnostic text suppressed."
    )


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: summarize_terraform_failure.py <diagnostic-file>", file=sys.stderr)
        return 2
    try:
        summary = summarize_file(Path(sys.argv[1]))
    except OSError:
        print(
            "Terraform plan failed; diagnostic_categories=terraform_plan_unknown_failure; "
            "raw diagnostic text suppressed.",
            file=sys.stderr,
        )
        return 0
    print(summary, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
