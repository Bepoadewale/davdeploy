"""Deterministic security and ownership review for generated Terraform plans."""

from __future__ import annotations

import base64
import binascii
import ipaddress
import json
import re
from dataclasses import dataclass
from enum import StrEnum
from fnmatch import fnmatchcase
from typing import Any

from davdeploy.generated_deployment_contract import (
    GeneratedDeploymentProposal,
    GeneratedResource,
    terraform_resource_blocks,
)
from davdeploy.generated_plan_container_policy import (
    IMAGE_PUSH_ADDRESS as CONTAINER_IMAGE_PUSH_ADDRESS,
)
from davdeploy.generated_plan_container_policy import (
    check_container_blueprint,
    container_unknown_paths,
    exact_task_role_grants,
    is_container_blueprint_plan,
    worker_parameter_references,
    worker_parameter_unknown_paths,
)
from davdeploy.generated_plan_eks_policy import EDGE_ADDRESS as EKS_EDGE_ADDRESS
from davdeploy.generated_plan_eks_policy import TRUSTED_STEPS as EKS_TRUSTED_STEPS
from davdeploy.generated_plan_eks_policy import check_eks_blueprint, is_eks_blueprint_plan
from davdeploy.generated_plan_inspection import (
    TerraformPlanInspectionError,
    inspect_terraform_plan,
)
from davdeploy.generated_plan_ownership import (
    UNTAGGABLE_RESOURCE_TYPES_WITH_STATE_OWNERSHIP,
    PlanOwnershipScope,
    UntaggedResourceOwnershipRecord,
)
from davdeploy.generated_plan_static_site_policy import (
    PUBLISH_ADDRESS as STATIC_SITE_PUBLISH_ADDRESS,
)
from davdeploy.generated_plan_static_site_policy import (
    access_controlled_s3_origin,
    check_static_site_blueprint,
    is_static_site_plan,
    publishes_static_site,
)
from davdeploy.generated_plan_vm_policy import EDGE_ADDRESS as VM_EDGE_ADDRESS
from davdeploy.generated_plan_vm_policy import TEMPLATE_ADDRESS as VM_TEMPLATE_ADDRESS
from davdeploy.generated_plan_vm_policy import check_vm_blueprint, is_vm_blueprint_plan
from davdeploy.nova_eks_blueprint import WORKLOAD_IMAGE_TAG as EKS_WORKLOAD_IMAGE_TAG


class PlanPolicyVerdict(StrEnum):
    DENY = "DENY"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    ELIGIBLE_FOR_HUMAN_REVIEW = "ELIGIBLE_FOR_HUMAN_REVIEW"


class GeneratedPlanPolicyError(ValueError):
    """Raised only for invalid policy inputs, never including raw plan values."""


@dataclass(frozen=True)
class PlanPolicyFinding:
    code: str
    severity: str
    address: str | None
    message: str


@dataclass(frozen=True)
class GeneratedPlanPolicyResult:
    verdict: PlanPolicyVerdict
    policy_version: str
    findings: tuple[PlanPolicyFinding, ...]
    human_approval_required: bool = True


POLICY_VERSION = "nova-generated-plan-2026-11-26.1"
TRUSTED_GUARD_ADDRESS = "terraform_data.account_guard"
LAMBDA_SUPPORTED_RUNTIME_IDS = frozenset(
    {
        "nodejs22.x",
        "nodejs24.x",
        "python3.11",
        "python3.12",
        "python3.13",
        "python3.14",
        "java8.al2023",
        "java11.al2023",
        "java17.al2023",
        "java21",
        "java25",
        "dotnet10",
        "ruby3.3",
        "ruby3.4",
        "ruby4.0",
        "provided.al2023",
    }
)
LAMBDA_SECRET_ENVIRONMENT_KEY_PARTS = (
    "SECRET",
    "PASSWORD",
    "PASSWD",
    "TOKEN",
    "CREDENTIAL",
    "PRIVATEKEY",
    "APIKEY",
    "ACCESSKEY",
)
SECRET_VALUE_READ_ACTIONS = (
    "secretsmanager:GetSecretValue",
    "secretsmanager:BatchGetSecretValue",
)
RISKY_PUBLIC_PORTS = frozenset(
    {
        20, 21, 22, 23, 135, 389, 445, 1433, 1434, 2375, 2376, 3000,
        3306, 3389, 4333, 5432, 5500, 5672, 5800, 5900, 6379, 6443,
        9200, 9300, 10250, 11211, 27017, 27018, 28017,
    }
)
S3_PUBLIC_BLOCK_FLAGS = (
    "block_public_acls",
    "block_public_policy",
    "ignore_public_acls",
    "restrict_public_buckets",
)
S3_SUPPORTED_DEFAULT_ENCRYPTION_ALGORITHMS = frozenset(
    {"AES256", "aws:kms", "aws:kms:dsse"}
)
POLICY_CRITICAL_UNKNOWN_PATHS: dict[str, tuple[tuple[str, ...], ...]] = {
    "aws_s3_bucket": (("bucket",),),
    "aws_s3_bucket_acl": (("acl",),),
    "aws_s3_bucket_policy": (("policy",),),
    "aws_s3_bucket_public_access_block": tuple((flag,) for flag in S3_PUBLIC_BLOCK_FLAGS),
    "aws_s3_bucket_server_side_encryption_configuration": (
        ("rule",),
        ("rule", "apply_server_side_encryption_by_default", "sse_algorithm"),
    ),
    "aws_s3_bucket_ownership_controls": (
        ("rule",),
        ("rule", "object_ownership"),
    ),
    "aws_iam_policy": (("policy",),),
    "aws_iam_role": (("assume_role_policy",),),
    "aws_iam_role_policy": (("role",), ("policy",)),
    "aws_ecr_repository": (
        ("image_tag_mutability",),
        ("image_scanning_configuration", "scan_on_push"),
        ("encryption_configuration", "encryption_type"),
        ("force_delete",),
    ),
    "aws_ecs_express_gateway_service": (
        ("service_name",),
        ("execution_role_arn",),
        ("infrastructure_role_arn",),
        ("task_role_arn",),
        ("cpu",),
        ("memory",),
        ("health_check_path",),
        ("primary_container",),
        ("network_configuration",),
        ("scaling_target",),
        ("wait_for_steady_state",),
    ),
    "aws_sqs_queue_policy": (("policy",),),
    "aws_sqs_queue": (
        ("sqs_managed_sse_enabled",),
        ("visibility_timeout_seconds",),
        ("message_retention_seconds",),
        ("redrive_policy",),
        ("redrive_allow_policy",),
    ),
    "aws_lambda_function": (
        ("function_name",),
        ("runtime",),
        ("role",),
        ("handler",),
        ("package_type",),
        ("source_code_hash",),
        ("architectures",),
        ("memory_size",),
        ("timeout",),
        ("ephemeral_storage",),
        ("snap_start",),
        ("vpc_config",),
        ("reserved_concurrent_executions",),
        ("environment",),
        ("layers",),
        ("tracing_config",),
        ("dead_letter_config",),
        ("file_system_config",),
        ("code_signing_config_arn",),
        ("kms_key_arn",),
    ),
    "aws_lambda_permission": (
        ("action",),
        ("function_name",),
        ("function_url_auth_type",),
        ("principal",),
        ("principal_org_id",),
        ("source_account",),
        ("source_arn",),
    ),
    "aws_sfn_state_machine": (("definition",), ("role_arn",), ("type",)),
    "aws_apigatewayv2_route": (("authorization_type",),),
    "aws_db_instance": (
        ("publicly_accessible",),
        ("storage_encrypted",),
        ("deletion_protection",),
        ("skip_final_snapshot",),
        ("backup_retention_period",),
    ),
    "aws_rds_cluster": (
        ("publicly_accessible",),
        ("storage_encrypted",),
        ("deletion_protection",),
        ("skip_final_snapshot",),
        ("backup_retention_period",),
    ),
    "aws_rds_cluster_instance": (("publicly_accessible",),),
    "aws_redshift_cluster": (("publicly_accessible",), ("encrypted",)),
    "aws_launch_template": (
        ("metadata_options", "http_endpoint"),
        ("metadata_options", "http_tokens"),
    ),
    "aws_ebs_volume": (("encrypted",),),
    "aws_instance": (
        ("metadata_options", "http_endpoint"),
        ("metadata_options", "http_tokens"),
    ),
    "aws_launch_configuration": (
        ("metadata_options", "http_endpoint"),
        ("metadata_options", "http_tokens"),
    ),
    "aws_ec2_instance_metadata_defaults": (("http_tokens",),),
    "aws_kms_key": (
        ("customer_master_key_spec",),
        ("key_usage",),
        ("enable_key_rotation",),
        ("deletion_window_in_days",),
        ("multi_region",),
    ),
    "aws_ssm_parameter": (("type",), ("tier",), ("key_id",)),
    "aws_acm_certificate": (
        ("domain_name",),
        ("validation_method",),
        ("key_algorithm",),
        ("options", "export"),
    ),
    "aws_route53_zone": (("name",), ("vpc",), ("force_destroy",)),
    "aws_appconfig_application": (("name",),),
    "aws_appconfig_environment": (("name",),),
    "aws_appconfig_configuration_profile": (
        ("name",),
        ("location_uri",),
        ("type",),
    ),
    "aws_appconfig_hosted_configuration_version": (("content",), ("content_type",)),
    "aws_appconfig_deployment_strategy": (
        ("name",),
        ("deployment_duration_in_minutes",),
        ("final_bake_time_in_minutes",),
        ("growth_factor",),
        ("growth_type",),
        ("replicate_to",),
    ),
    "aws_opensearch_domain": (
        ("engine_version",),
        ("cluster_config", "instance_type"),
        ("cluster_config", "instance_count"),
        ("cluster_config", "zone_awareness_enabled"),
        ("ebs_options", "ebs_enabled"),
        ("ebs_options", "volume_type"),
        ("ebs_options", "volume_size"),
        ("encrypt_at_rest", "enabled"),
        ("node_to_node_encryption", "enabled"),
        ("domain_endpoint_options", "enforce_https"),
        ("domain_endpoint_options", "tls_security_policy"),
    ),
    "aws_dynamodb_table": (
        ("name",),
        ("hash_key",),
        ("billing_mode",),
        ("server_side_encryption", "enabled"),
        ("deletion_protection_enabled",),
        ("point_in_time_recovery", "enabled"),
        ("point_in_time_recovery", "recovery_period_in_days"),
    ),
    "aws_kinesis_stream": (
        ("name",),
        ("shard_count",),
        ("retention_period",),
        ("encryption_type",),
        ("kms_key_id",),
        ("stream_mode_details", "stream_mode"),
    ),
    "aws_efs_file_system": (
        ("encrypted",),
        ("performance_mode",),
        ("throughput_mode",),
    ),
    "aws_elasticache_replication_group": (
        ("replication_group_id",),
        ("engine",),
        ("engine_version",),
        ("node_type",),
        ("num_cache_clusters",),
        ("port",),
        ("auth_token",),
        ("auth_token_update_strategy",),
        ("subnet_group_name",),
        ("at_rest_encryption_enabled",),
        ("transit_encryption_enabled",),
        ("transit_encryption_mode",),
        ("automatic_failover_enabled",),
        ("multi_az_enabled",),
    ),
    "aws_security_group": (("ingress",),),
    "aws_security_group_rule": (
        ("type",),
        ("protocol",),
        ("from_port",),
        ("to_port",),
        ("cidr_blocks",),
        ("ipv6_cidr_blocks",),
        ("prefix_list_ids",),
        ("source_security_group_id",),
        ("self",),
    ),
    "aws_vpc_security_group_ingress_rule": (
        ("ip_protocol",),
        ("from_port",),
        ("to_port",),
        ("cidr_ipv4",),
        ("cidr_ipv6",),
        ("prefix_list_id",),
        ("referenced_security_group_id",),
    ),
    "aws_cloudfront_distribution": (
        ("default_cache_behavior", "viewer_protocol_policy"),
        ("ordered_cache_behavior", "viewer_protocol_policy"),
        ("origin", "custom_origin_config", "origin_protocol_policy"),
        ("origin", "custom_origin_config", "origin_ssl_protocols"),
    ),
    "aws_network_acl": (("ingress",),),
    "aws_default_network_acl": (("ingress",),),
    "aws_network_acl_rule": (
        ("egress",),
        ("protocol",),
        ("rule_action",),
        ("cidr_block",),
        ("ipv6_cidr_block",),
        ("from_port",),
        ("to_port",),
        ("icmp_type",),
        ("icmp_code",),
    ),
    "aws_vpc": (
        ("cidr_block",),
        ("enable_dns_support",),
        ("enable_dns_hostnames",),
        ("assign_generated_ipv6_cidr_block",),
    ),
    "aws_subnet": (
        ("cidr_block",),
        ("availability_zone",),
        ("map_public_ip_on_launch",),
        ("assign_ipv6_address_on_creation",),
    ),
    "aws_eip": (("domain",),),
    "aws_nat_gateway": (("connectivity_type",),),
}


def evaluate_generated_plan_policy(
    document: dict[str, Any],
    proposal: GeneratedDeploymentProposal,
    *,
    expected_account_id: str,
    expected_region: str,
    ownership_scope: PlanOwnershipScope,
    trusted_configuration: dict[str, Any] | None = None,
    untagged_resource_ownership: tuple[UntaggedResourceOwnershipRecord, ...] = (),
) -> GeneratedPlanPolicyResult:
    """Evaluate trusted context and common AWS security risks, without output values."""
    try:
        return _evaluate(
            document,
            proposal,
            expected_account_id,
            expected_region,
            ownership_scope,
            trusted_configuration,
            untagged_resource_ownership,
        )
    except (
        GeneratedPlanPolicyError,
        TerraformPlanInspectionError,
        TypeError,
        ValueError,
        RecursionError,
    ):
        return GeneratedPlanPolicyResult(
            verdict=PlanPolicyVerdict.DENY,
            policy_version=POLICY_VERSION,
            findings=(
                PlanPolicyFinding(
                    "plan_policy_input_invalid",
                    "deny",
                    None,
                    "DavDeploy could not safely verify this infrastructure plan.",
                ),
            ),
        )


def _true_unknown_paths(value: Any, path: tuple[str | int, ...] = ()) -> frozenset[tuple[str | int, ...]]:
    if value is True:
        return frozenset({path})
    if isinstance(value, dict):
        return frozenset(
            unknown_path
            for key, child in value.items()
            for unknown_path in _true_unknown_paths(child, (*path, key))
        )
    if isinstance(value, list):
        return frozenset(
            unknown_path
            for index, child in enumerate(value)
            for unknown_path in _true_unknown_paths(child, (*path, index))
        )
    return frozenset()


def _expected_reference_traversal(address: str, output_name: str) -> frozenset[str]:
    """Return Terraform's full traversal and every significant implied prefix."""
    result = {address}
    current = address
    for step in re.findall(r"[^.\[\]]+|\[\d+\]", output_name):
        current = f"{current}{step}" if step.startswith("[") else f"{current}.{step}"
        result.add(current)
    return frozenset(result)


def _lambda_unknown_paths(
    proposal: GeneratedDeploymentProposal, document: dict[str, Any]
) -> dict[str, frozenset[tuple[str | int, ...]]]:
    """Union of every proven computed Lambda value, by function address."""
    result: dict[str, frozenset[tuple[str | int, ...]]] = {}
    for proven in (
        _rds_managed_secret_lambda_unknown_paths(proposal, document),
        _planned_role_lambda_unknown_paths(proposal, document),
    ):
        for address, paths in proven.items():
            result[address] = result.get(address, frozenset()) | paths
    return result


def _lambda_required_field_matches(
    field: str, values: dict[str, Any], after: dict[str, Any], after_unknown: dict[str, Any],
    bound_unknown_paths: frozenset[tuple[str | int, ...]],
) -> bool:
    """A required field is known and integrity-matched, or wholly a proven unknown."""
    if (field,) in bound_unknown_paths and after_unknown.get(field) is True:
        if field not in values and field not in after:
            return True
        return field in values and field in after and values[field] == after[field]
    if field not in values or field not in after or values[field] != after[field]:
        return False
    return not (
        _path_contains_unknown(after_unknown, (field,))
        and (field,) not in bound_unknown_paths
        and not (
            field == "environment"
            and any(path[0] == "environment" for path in bound_unknown_paths)
        )
    )


def _planned_role_lambda_unknown_paths(
    proposal: GeneratedDeploymentProposal, document: dict[str, Any]
) -> dict[str, frozenset[tuple[str | int, ...]]]:
    """Allow an unknown Lambda role only when it is a named role created in this plan.

    The proposal binds the function to the role's ARN output, the Terraform
    configuration references exactly that role's ARN, and the role itself is
    created here with a fixed name, so the unknown ARN cannot name another role.
    """
    by_id = {item.resource_id: item for item in proposal.resources}
    configured = _configured_resources(document)
    creates = _created_addresses(document)
    unknown_by_address = _after_unknown_by_address(document)
    result: dict[str, frozenset[tuple[str | int, ...]]] = {}
    for function in proposal.resources:
        if function.resource_type != "aws_lambda_function":
            continue
        reference = function.arguments.get("role")
        role = by_id.get(reference.get("resource_id")) if isinstance(reference, dict) else None
        if (
            not isinstance(reference, dict)
            or reference.get("kind") != "resource_reference"
            or reference.get("output_name") != "arn"
            or reference.get("value_type") != "aws_arn"
            or role is None
            or role.resource_type != "aws_iam_role"
            or not isinstance(role.arguments.get("name"), str)
            or not role.arguments.get("name")
            or "name_prefix" in role.arguments
        ):
            continue
        function_address = f"aws_lambda_function.{function.name}"
        role_address = f"aws_iam_role.{role.name}"
        configured_function = configured.get(function_address)
        expressions = (
            configured_function.get("expressions") if isinstance(configured_function, dict) else None
        )
        role_expression = expressions.get("role") if isinstance(expressions, dict) else None
        unknown = unknown_by_address.get(function_address)
        if (
            role_address not in creates
            or set(_expression_references(role_expression))
            != _expected_reference_traversal(role_address, "arn")
            or not isinstance(unknown, dict)
            or unknown.get("role") is not True
        ):
            continue
        result[function_address] = frozenset({("role",)})
    return result


_SQS_REDRIVE_FIELDS = ("redrive_policy", "redrive_allow_policy")
_SQS_STANDALONE_REDRIVE_TYPES = frozenset(
    {"aws_sqs_queue_redrive_policy", "aws_sqs_queue_redrive_allow_policy"}
)


def _unconfigured_sqs_redrive_unknown_paths(
    address: Any, change: dict[str, Any], document: dict[str, Any]
) -> frozenset[tuple[str | int, ...]]:
    """Allow an unknown redrive field only on a new queue that leaves it unset.

    The provider marks an unset optional-computed redrive field unknown on
    create. With no configured expression and no standalone redrive resource in
    the plan, AWS can only return its empty default for a new queue.
    """
    if not isinstance(address, str) or change.get("actions") != ["create"]:
        return frozenset()
    changes = document.get("resource_changes")
    if not isinstance(changes, list) or any(
        isinstance(item, dict) and item.get("type") in _SQS_STANDALONE_REDRIVE_TYPES
        for item in changes
    ):
        return frozenset()
    configured = _configured_resources(document).get(address)
    expressions = configured.get("expressions") if isinstance(configured, dict) else None
    unknown = change.get("after_unknown")
    if not isinstance(expressions, dict) or not isinstance(unknown, dict):
        return frozenset()
    return frozenset(
        (field,) for field in _SQS_REDRIVE_FIELDS
        if field not in expressions and unknown.get(field) is True
    )


def _created_addresses(document: dict[str, Any]) -> frozenset[str]:
    changes = document.get("resource_changes")
    if not isinstance(changes, list):
        return frozenset()
    return frozenset(
        item["address"]
        for item in changes
        if isinstance(item, dict)
        and isinstance(item.get("address"), str)
        and isinstance(item.get("change"), dict)
        and item["change"].get("actions") == ["create"]
    )


def _rds_managed_secret_lambda_unknown_paths(
    proposal: GeneratedDeploymentProposal, document: dict[str, Any]
) -> dict[str, frozenset[tuple[str | int, ...]]]:
    """Allow only the two computed values proven by the typed RDS grant."""
    grants = [
        resource for resource in proposal.resources
        if resource.resource_type == "aws_iam_role_policy"
        and isinstance(resource.arguments.get("policy"), dict)
        and resource.arguments["policy"].get("kind") == "rds_managed_secret_access"
    ]
    if len(grants) != 1:
        return {}
    grant = grants[0]
    role_ref = grant.arguments.get("role")
    policy = grant.arguments.get("policy")
    secret_ref = policy.get("secret_reference") if isinstance(policy, dict) else None
    if (
        not isinstance(role_ref, dict)
        or role_ref.get("kind") != "resource_reference"
        or role_ref.get("output_name") != "arn"
        or role_ref.get("value_type") != "aws_arn"
        or not isinstance(secret_ref, dict)
        or secret_ref.get("kind") != "resource_reference"
        or secret_ref.get("output_name") != "master_user_secret[0].secret_arn"
        or secret_ref.get("value_type") != "secret_reference"
    ):
        return {}
    role = next(
        (item for item in proposal.resources if item.resource_id == role_ref.get("resource_id")),
        None,
    )
    database = next(
        (item for item in proposal.resources if item.resource_id == secret_ref.get("resource_id")),
        None,
    )
    if (
        role is None or role.resource_type != "aws_iam_role"
        or not isinstance(role.arguments.get("name"), str)
        or not role.arguments.get("name")
        or "name_prefix" in role.arguments
        or database is None or database.resource_type != "aws_rds_cluster"
        or database.arguments.get("manage_master_user_password") is not True
        or database.arguments.get("master_user_secret_kms_key_id") not in (None, "")
    ):
        return {}
    consumers = []
    for item in proposal.resources:
        if item.resource_type != "aws_lambda_function":
            continue
        function_role = item.arguments.get("role")
        if (
            not isinstance(function_role, dict)
            or function_role.get("kind") != "resource_reference"
            or function_role.get("resource_id") != role.resource_id
            or function_role.get("output_name") != "arn"
            or function_role.get("value_type") != "aws_arn"
        ):
            continue
        secret_refs = [
            (path, ref)
            for path, ref in _proposal_secret_reference_paths(item.arguments)
        ]
        consumers.append((item, secret_refs))
    if len(consumers) != 1:
        return {}
    function, secret_refs = consumers[0]
    if len(secret_refs) != 1 or secret_refs[0][1] != secret_ref:
        return {}
    secret_path = secret_refs[0][0]
    if (
        len(secret_path) != 4
        or secret_path[:3] != ("environment", 0, "variables")
        or not isinstance(secret_path[3], str)
        or not secret_path[3].endswith("_SECRET_ARN")
    ):
        return {}
    function_address = f"aws_lambda_function.{function.name}"
    role_address = f"aws_iam_role.{role.name}"
    database_address = f"aws_rds_cluster.{database.name}"
    configured = _configured_resources(document)
    configured_function = configured.get(function_address)
    expressions = configured_function.get("expressions") if isinstance(configured_function, dict) else None
    role_expression = expressions.get("role") if isinstance(expressions, dict) else None
    environment_expression = expressions.get("environment") if isinstance(expressions, dict) else None
    role_references = _expression_references(role_expression)
    environment_references = _expression_references(environment_expression)
    if (
        set(role_references) != _expected_reference_traversal(role_address, "arn")
        or set(environment_references)
        != _expected_reference_traversal(
            database_address, "master_user_secret[0].secret_arn"
        )
    ):
        return {}
    changes = document.get("resource_changes", [])
    function_change = next(
        (
            item for item in changes
            if isinstance(item, dict) and item.get("address") == function_address
        ),
        None,
    ) if isinstance(changes, list) else None
    change = function_change.get("change") if isinstance(function_change, dict) else None
    unknown = change.get("after_unknown") if isinstance(change, dict) else None
    actual_unknowns = _true_unknown_paths(unknown)
    # The AWS provider marks the whole variables map unknown when one value is,
    # so accept that only when the proposal proves every other variable is a
    # literal and the configuration references nothing but the managed secret.
    variables_path = secret_path[:3]
    environment = function.arguments.get("environment")
    variables = (
        environment[0].get("variables")
        if isinstance(environment, list) and environment and isinstance(environment[0], dict)
        else None
    )
    literal_variables = isinstance(variables, dict) and all(
        isinstance(value, str) for key, value in variables.items() if key != secret_path[3]
    )
    candidates = [("role",), secret_path, *([variables_path] if literal_variables else [])]
    allowed = frozenset(path for path in candidates if path in actual_unknowns)
    if any(
        path and path[0] in {"role", "environment"} and path not in allowed
        for path in actual_unknowns
    ):
        return {}
    return {function_address: allowed} if allowed else {}


def _proposal_secret_reference_paths(
    value: Any, path: tuple[str | int, ...] = ()
) -> list[tuple[tuple[str | int, ...], dict[str, Any]]]:
    if isinstance(value, dict):
        if value.get("kind") == "resource_reference" and value.get("value_type") == "secret_reference":
            return [(path, value)]
        return [
            match
            for key, child in value.items()
            for match in _proposal_secret_reference_paths(child, (*path, key))
        ]
    if isinstance(value, list):
        return [
            match
            for index, child in enumerate(value)
            for match in _proposal_secret_reference_paths(child, (*path, index))
        ]
    return []


def _evaluate(
    document: dict[str, Any],
    proposal: GeneratedDeploymentProposal,
    expected_account_id: str,
    expected_region: str,
    ownership_scope: PlanOwnershipScope,
    trusted_configuration: dict[str, Any] | None,
    untagged_resource_ownership: tuple[UntaggedResourceOwnershipRecord, ...],
) -> GeneratedPlanPolicyResult:
    if not isinstance(ownership_scope, PlanOwnershipScope):
        raise GeneratedPlanPolicyError("trusted ownership scope is missing")
    if not re.fullmatch(r"\d{12}", expected_account_id):
        raise GeneratedPlanPolicyError("trusted account scope is invalid")
    if proposal.requirements.region != expected_region:
        raise GeneratedPlanPolicyError("trusted region does not match the proposal")
    if not _trusted_account_guard_matches(trusted_configuration, expected_account_id):
        raise GeneratedPlanPolicyError("trusted Terraform account guard is missing or mismatched")
    summary = inspect_terraform_plan(document)
    if summary.errored:
        raise GeneratedPlanPolicyError("Terraform plan reported an error")
    changed = (
        summary.create_count + summary.update_count + summary.delete_count + summary.replacement_count
    )
    if not summary.applyable and changed:
        raise GeneratedPlanPolicyError("Terraform plan cannot be applied")
    if document.get("complete") is False:
        raise GeneratedPlanPolicyError("Terraform plan is incomplete")

    findings: list[PlanPolicyFinding] = []
    _check_region(document, expected_region)
    resources = _planned_resources(document)
    # A destroy-only plan keeps nothing, so its inventory is what it deletes.
    destroyed = _destroyed_resources(document, resources)
    inventory = destroyed or resources
    _check_proposal_inventory(
        inventory, document, proposal, findings, destroy_only=bool(destroyed)
    )
    _validate_untagged_resource_ownership(
        untagged_resource_ownership, inventory, proposal, findings, destroy_only=bool(destroyed)
    )
    _check_resource_ownership(
        document, resources, ownership_scope, findings, untagged_resource_ownership
    )
    _check_policy_critical_unknowns(document, findings, proposal, trusted_configuration)
    _check_s3(document, resources, expected_region, findings, expected_account_id)
    _check_cloudfront_viewer_tls(resources, findings)
    vm_plan = is_vm_blueprint_plan(resources)
    eks_plan = is_eks_blueprint_plan(resources)
    # The VM and Kubernetes checkers hold their edge's HTTP origin to the exact shape.
    _check_cloudfront_origin_tls(
        tuple(item for item in resources
              if not (vm_plan and item.get("address") == VM_EDGE_ADDRESS)
              and not (eks_plan and item.get("address") == EKS_EDGE_ADDRESS)),
        findings, document,
    )
    if is_static_site_plan(resources):
        findings.extend(PlanPolicyFinding(code, severity, _safe_address(address), message)
                        for severity, code, address, message in check_static_site_blueprint(
                            document, resources, account_id=expected_account_id,
                            proposal=proposal, trusted_configuration=trusted_configuration))
    if is_container_blueprint_plan(resources):
        container_findings, ecs_express_ecr_addresses = check_container_blueprint(
            document, resources, account_id=expected_account_id, region=expected_region,
            proposal=proposal, trusted_configuration=trusted_configuration,
        )
        findings.extend(PlanPolicyFinding(code, severity, _safe_address(address), message)
                        for severity, code, address, message in container_findings)
    elif vm_plan:
        vm_findings, ecs_express_ecr_addresses = check_vm_blueprint(
            document, resources, region=expected_region, proposal=proposal,
            trusted_configuration=trusted_configuration,
        )
        findings.extend(PlanPolicyFinding(code, severity, _safe_address(address), message)
                        for severity, code, address, message in vm_findings)
    elif eks_plan:
        eks_findings, ecs_express_ecr_addresses = check_eks_blueprint(
            document, resources, account_id=expected_account_id, region=expected_region, proposal=proposal,
            trusted_configuration=trusted_configuration,
        )
        findings.extend(PlanPolicyFinding(code, severity, _safe_address(address), message)
                        for severity, code, address, message in eks_findings)
    else:
        ecs_express_ecr_addresses = _check_ecs_express_pilot(
            document, resources, findings, expected_account_id, expected_region
        )
    _check_ecr_repositories(
        resources, findings, allowed_force_delete_addresses=ecs_express_ecr_addresses
    )
    _check_kms_keys(resources, findings)
    _check_ssm_parameters(resources, findings)
    _check_opensearch_domains(resources, findings)
    _check_acm_certificates(resources, findings)
    _check_route53_zones(resources, findings)
    _check_appconfig_bindings(document, resources, findings)
    _check_batch_fargate(document, resources, findings, expected_account_id)
    if not eks_plan:
        _check_eks_cluster(document, resources, findings)
    _check_sqs_queue_encryption(resources, findings)
    _check_sqs_queue_policies(resources, findings, expected_account_id)
    _check_sns_sqs_subscription_bindings(
        resources, findings, expected_account_id, expected_region
    )
    _check_eventbridge_sqs_bindings(
        resources, findings, expected_account_id, expected_region
    )
    _check_sqs_delivery_contract(
        document, resources, findings, expected_account_id, expected_region
    )
    _check_step_functions_role_scope(
        document, resources, findings, expected_account_id, expected_region
    )
    _check_lambda_functions(
        document, resources, findings, expected_account_id, expected_region, proposal
    )
    _check_lambda_permissions(resources, findings)
    _check_api_gateway_routes(document, resources, proposal, findings)
    _check_iam(resources, findings, expected_account_id, expected_region, proposal, document,
               destroy_only=bool(destroyed))
    _check_network(resources, findings)
    _check_databases(document, resources, findings)
    _check_dynamodb_table_safety(resources, findings)
    _check_dynamodb_recovery(resources, findings)
    _check_kinesis_streams(resources, findings)
    _check_efs_file_systems(resources, findings)
    _check_efs_nfs_ingress(resources, findings)
    _check_efs_mount_target_binding(document, resources, findings)
    _check_elasticache_replication_groups(document, resources, findings)
    _check_redis_ingress(document, resources, findings)
    _check_rds_final_snapshot_changes(document, findings)
    _check_ebs_volumes(resources, findings)
    _check_instance_metadata(document, resources, findings)
    _check_autoscaling_groups(document, resources, findings)
    # A destroy-only plan leaves no network behind, so the creation shape (and
    # a partial one, after an interrupted apply) says nothing about its safety.
    # The VM blueprint's checker holds its one-subnet network to the exact shape.
    if not destroyed and not vm_plan and not eks_plan and not any(
        item.get("type") == "aws_ecs_express_gateway_service" for item in resources
    ):
        _check_vpc_topology(document, resources, findings, expected_region)

    if summary.delete_count or summary.replacement_count:
        findings.append(
            PlanPolicyFinding(
                "destructive_change_requires_review",
                "review",
                None,
                "This plan removes or replaces infrastructure. Review data retention and downtime before approval.",
            )
        )
    if summary.contains_sensitive_changes:
        findings.append(
            PlanPolicyFinding(
                "sensitive_change_requires_review",
                "review",
                None,
                "This plan changes sensitive settings. Review the change without exposing secret values.",
            )
        )

    ordered = tuple(sorted(set(findings), key=lambda item: (item.severity, item.code, item.address or "")))
    verdict = (
        PlanPolicyVerdict.DENY
        if any(item.severity == "deny" for item in ordered)
        else PlanPolicyVerdict.REVIEW_REQUIRED
        if ordered
        else PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    )
    return GeneratedPlanPolicyResult(verdict, POLICY_VERSION, ordered)


def _check_resource_ownership(
    document: dict[str, Any],
    resources: tuple[dict[str, Any], ...],
    ownership_scope: PlanOwnershipScope,
    findings: list[PlanPolicyFinding],
    untagged_resource_ownership: tuple[UntaggedResourceOwnershipRecord, ...],
) -> None:
    """Require exact scope tags or exact state ownership for untaggable resources."""
    expected_tags = ownership_scope.tags()
    state_owned = {item.address: item for item in untagged_resource_ownership}
    changes = document.get("resource_changes")
    if not isinstance(changes, list):
        raise GeneratedPlanPolicyError("resource changes are malformed")
    by_address: dict[str, dict[str, Any]] = {}
    for item in changes:
        if not isinstance(item, dict) or not isinstance(item.get("address"), str):
            raise GeneratedPlanPolicyError("resource change is malformed")
        if item["address"] in by_address:
            raise GeneratedPlanPolicyError("resource change addresses are duplicated")
        by_address[item["address"]] = item

        mode = item.get("mode", "managed")
        if mode == "data":
            continue
        kind = item.get("type")
        if not isinstance(kind, str) or not kind.startswith("aws_"):
            continue
        if mode != "managed":
            raise GeneratedPlanPolicyError("AWS resource mode is unsupported")
        address = item["address"]
        change = item.get("change")
        actions = change.get("actions") if isinstance(change, dict) else None
        if not isinstance(actions, list) or not all(isinstance(action, str) for action in actions):
            raise GeneratedPlanPolicyError("resource change actions are malformed")
        if tuple(actions) not in {
            ("no-op",),
            ("create",),
            ("update",),
            ("delete",),
            ("delete", "create"),
            ("create", "delete"),
        }:
            raise GeneratedPlanPolicyError("AWS resource change action is unsupported")

        ownership_record = state_owned.get(address)
        if ownership_record is not None:
            if ownership_record.resource_type != kind:
                _deny(
                    findings,
                    "resource_ownership_record_mismatch",
                    address,
                    "DavDeploy could not match this untaggable resource to its trusted ownership record.",
                )
            elif any(
                isinstance(change.get(key), dict) and "tags" in change[key]
                for key in ("before", "after")
            ):
                _deny(
                    findings,
                    "resource_ownership_record_conflict",
                    address,
                    "DavDeploy found conflicting ownership data for this infrastructure resource.",
                )
            continue

        if "delete" in actions or "update" in actions or actions == ["no-op"]:
            _check_resource_tag_values(
                address,
                change.get("before"),
                expected_tags,
                findings,
                allow_prior_source_revision=True,
            )
        if "create" in actions or "update" in actions or actions == ["no-op"]:
            after_unknown = change.get("after_unknown")
            if not isinstance(after_unknown, dict) or not _valid_unknown_tree(after_unknown) or any(
                _path_contains_unknown(after_unknown, ("tags", key))
                for key in expected_tags
            ):
                _deny(
                    findings,
                    "resource_ownership_unknown",
                    address,
                    "DavDeploy could not verify ownership tags in the planned AWS values.",
                )
            else:
                _check_resource_tag_values(address, change.get("after"), expected_tags, findings)

    for resource in resources:
        kind = resource.get("type")
        if not isinstance(kind, str) or not kind.startswith("aws_"):
            continue
        address = resource.get("address")
        values = resource.get("values")
        if not isinstance(address, str):
            _deny(
                findings,
                "resource_ownership_unknown",
                address,
                "DavDeploy could not verify ownership tags in the planned AWS values.",
            )
            continue
        if address not in by_address:
            _deny(
                findings,
                "resource_ownership_unknown",
                address,
                "DavDeploy could not connect this planned AWS resource to ownership evidence.",
            )
        ownership_record = state_owned.get(address)
        if ownership_record is not None:
            if ownership_record.resource_type != kind:
                _deny(
                    findings,
                    "resource_ownership_record_mismatch",
                    address,
                    "DavDeploy could not match this untaggable resource to its trusted ownership record.",
                )
            elif isinstance(values, dict) and "tags" in values:
                _deny(
                    findings,
                    "resource_ownership_record_conflict",
                    address,
                    "DavDeploy found conflicting ownership data for this infrastructure resource.",
                )
            continue
        _check_resource_tag_values(address, values, expected_tags, findings)


def _validate_untagged_resource_ownership(
    records: tuple[UntaggedResourceOwnershipRecord, ...],
    resources: tuple[dict[str, Any], ...],
    proposal: GeneratedDeploymentProposal,
    findings: list[PlanPolicyFinding],
    *,
    destroy_only: bool = False,
) -> None:
    if not isinstance(records, tuple) or len(records) > 2_000:
        raise GeneratedPlanPolicyError("untaggable resource ownership records are invalid")
    proposal_addresses = {
        f"{item.resource_type}.{item.name}": item.resource_type for item in proposal.resources
    }
    planned_addresses = {
        item.get("address"): item.get("type")
        for item in resources
        if isinstance(item.get("address"), str)
    }
    seen: set[str] = set()
    for record in records:
        resource_name = (
            record.address.removeprefix(record.resource_type + ".")
            if isinstance(record, UntaggedResourceOwnershipRecord)
            and isinstance(record.address, str)
            and isinstance(record.resource_type, str)
            else ""
        )
        if (
            destroy_only
            and isinstance(record, UntaggedResourceOwnershipRecord)
            and record.address not in planned_addresses
            and proposal_addresses.get(record.address) == record.resource_type
        ):
            # Already removed by an interrupted teardown: nothing left to own.
            continue
        if (
            not isinstance(record, UntaggedResourceOwnershipRecord)
            or record.resource_type not in UNTAGGABLE_RESOURCE_TYPES_WITH_STATE_OWNERSHIP
            or not resource_name
            or record.address != record.resource_type + "." + resource_name
            or proposal_addresses.get(record.address) != record.resource_type
            or planned_addresses.get(record.address) != record.resource_type
            or record.address in seen
        ):
            _deny(
                findings,
                "resource_ownership_record_invalid",
                record.address if isinstance(record, UntaggedResourceOwnershipRecord) else None,
                "DavDeploy could not verify the exact address of an untaggable AWS resource.",
            )
            continue
        seen.add(record.address)


def _check_resource_tag_values(
    address: str,
    values: Any,
    expected_tags: dict[str, str],
    findings: list[PlanPolicyFinding],
    *,
    allow_prior_source_revision: bool = False,
) -> None:
    tags = values.get("tags") if isinstance(values, dict) else None
    required_tags = (
        {
            key: value
            for key, value in expected_tags.items()
            if key != "DavDeploySourceRevision"
        }
        if allow_prior_source_revision
        else expected_tags
    )
    if not isinstance(tags, dict) or any(key not in tags for key in required_tags):
        _deny(
            findings,
            "resource_ownership_tags_missing",
            address,
            "DavDeploy could not verify which workspace owns this AWS resource.",
        )
    elif any(tags.get(key) != value for key, value in required_tags.items()):
        _deny(
            findings,
            "resource_ownership_tags_mismatch",
            address,
            "This AWS resource is not tagged for the workspace, project, and plan being reviewed.",
        )
    elif allow_prior_source_revision and not re.fullmatch(
        r"sha256:[a-f0-9]{64}", str(tags.get("DavDeploySourceRevision", ""))
    ):
        _deny(
            findings,
            "resource_ownership_tags_mismatch",
            address,
            "DavDeploy could not verify the prior source revision for this AWS resource.",
        )


def _check_policy_critical_unknowns(
    document: dict[str, Any],
    findings: list[PlanPolicyFinding],
    proposal: GeneratedDeploymentProposal,
    trusted_configuration: dict[str, Any] | None = None,
) -> None:
    changes = document.get("resource_changes", [])
    if not isinstance(changes, list):
        raise GeneratedPlanPolicyError("resource changes are malformed")
    for item in changes:
        if not isinstance(item, dict):
            raise GeneratedPlanPolicyError("resource change is malformed")
        kind = item.get("type")
        paths = POLICY_CRITICAL_UNKNOWN_PATHS.get(kind, ()) if isinstance(kind, str) else ()
        if not paths:
            continue
        address = item.get("address")
        change = item.get("change")
        if not isinstance(change, dict):
            raise GeneratedPlanPolicyError("resource change is malformed")
        after_unknown = change.get("after_unknown")
        if not isinstance(after_unknown, dict) or not _valid_unknown_tree(after_unknown):
            _deny(
                findings,
                "policy_critical_unknown_structure_invalid",
                address,
                "DavDeploy could not verify safety-critical values in this plan.",
            )
            continue
        allowed_lambda_unknowns = _allowed_policy_unknown_paths(
            kind, address, change, proposal, document, trusted_configuration
        )
        unknown_paths = _true_unknown_paths(after_unknown)
        if any(
            _path_contains_unknown(after_unknown, path)
            and not any(
                unknown_path[: len(path)] == path
                and unknown_path in allowed_lambda_unknowns
                for unknown_path in unknown_paths
            )
            for path in paths
        ) or (
            kind == "aws_lambda_function"
            and any(
                path and path[0] in {"role", "environment"}
                and path not in allowed_lambda_unknowns
                for path in unknown_paths
            )
        ):
            _deny(
                findings,
                "policy_critical_value_unknown",
                address,
                "A safety-critical infrastructure setting is unknown in this plan, so it cannot be approved yet.",
            )


def _allowed_policy_unknown_paths(
    kind: Any, address: Any, change: dict[str, Any], proposal: GeneratedDeploymentProposal,
    document: dict[str, Any], trusted_configuration: dict[str, Any] | None,
) -> frozenset[tuple[str | int, ...]]:
    if kind == "aws_lambda_function":
        return _lambda_unknown_paths(proposal, document).get(address, frozenset())
    if kind == "aws_sqs_queue":
        return _unconfigured_sqs_redrive_unknown_paths(address, change, document)
    if kind in {"aws_ecs_express_gateway_service", "aws_ecs_service"}:
        return container_unknown_paths(address, document)
    if kind == "aws_ssm_parameter" and address in worker_parameter_references():
        return worker_parameter_unknown_paths(document, address)
    if kind == "aws_s3_bucket_server_side_encryption_configuration":
        return _sse_s3_unknown_paths(change)
    if kind == "aws_rds_cluster" and _new_private_aurora_cluster(document, address):
        # Provider v6 computes this Multi-AZ-only flag; Aurora reaches the
        # network only through its instances, each proven private.
        return frozenset({("publicly_accessible",)})
    if kind == "aws_lambda_permission" and _owned_api_permission_source_proven(
        address, change, proposal, document, trusted_configuration
    ):
        return frozenset({("source_arn",)})
    return frozenset()


def _sse_s3_unknown_paths(change: dict[str, Any]) -> frozenset[tuple[str | int, ...]]:
    """Provider v6 computes these for SSE-S3; none of them can weaken AES-256 at rest.

    SSE-S3 uses no KMS key, a bucket key applies only to KMS, and blocked encryption
    types can only refuse writes.
    """
    after = change.get("after")
    rules = after.get("rule") if isinstance(after, dict) else None
    if not isinstance(rules, list) or not rules or not all(
        isinstance(rule, dict) and isinstance(rule.get("apply_server_side_encryption_by_default"), list)
        and len(rule["apply_server_side_encryption_by_default"]) == 1
        and isinstance(rule["apply_server_side_encryption_by_default"][0], dict)
        and rule["apply_server_side_encryption_by_default"][0].get("sse_algorithm") == "AES256"
        for rule in rules
    ):
        return frozenset()
    return frozenset(
        path
        for index in range(len(rules))
        for path in (
            ("rule", index, "apply_server_side_encryption_by_default", 0, "kms_master_key_id"),
            ("rule", index, "bucket_key_enabled"),
            ("rule", index, "blocked_encryption_types"),
        )
    )


def _owned_api_permission_source_proven(
    address: Any, change: dict[str, Any], proposal: GeneratedDeploymentProposal,
    document: dict[str, Any], configuration: dict[str, Any] | None,
) -> bool:
    """Prove the sole unknown source is the exact owned API execution ARN."""
    pair = _owned_api_permission_pair(address, proposal)
    if pair is None or not isinstance(configuration, dict):
        return False
    permission, api = pair
    function_binding = _owned_api_permission_function_binding(permission, proposal)
    if function_binding is None:
        return False
    function_resource_name, function_name, function_reference = function_binding
    api_address = f"aws_apigatewayv2_api.{api.name}"
    resource_blocks = configuration.get("resource")
    permissions_config = resource_blocks.get("aws_lambda_permission") if isinstance(resource_blocks, dict) else None
    apis_config = resource_blocks.get("aws_apigatewayv2_api") if isinstance(resource_blocks, dict) else None
    functions_config = resource_blocks.get("aws_lambda_function") if isinstance(resource_blocks, dict) else None
    block = permissions_config.get(permission.name) if isinstance(permissions_config, dict) else None
    function_block = functions_config.get(function_resource_name) if isinstance(functions_config, dict) else None
    after = change.get("after")
    expected = "${" + api_address + ".execution_arn}/*/*"
    if (not isinstance(apis_config, dict) or api.name not in apis_config
            or not _owned_api_permission_configuration_matches(
                block, after, function_block, expected, function_reference, function_name
            )):
        return False
    configured_resources = _configured_resources(document)
    configured = configured_resources.get(address)
    if api_address not in configured_resources:
        return False
    expressions = configured.get("expressions") if isinstance(configured, dict) else None
    source_expression = expressions.get("source_arn") if isinstance(expressions, dict) else None
    return set(_expression_references(source_expression)) == _expected_reference_traversal(
        api_address, "execution_arn"
    )


def _owned_api_permission_configuration_matches(
    block: Any, after: Any, function_block: Any, expected_source_arn: str,
    expected_function_reference: str, expected_function_name: str,
) -> bool:
    return (
        isinstance(block, dict) and isinstance(after, dict) and isinstance(function_block, dict)
        and function_block.get("function_name") == expected_function_name
        and block.get("source_arn") == expected_source_arn
        and block.get("principal") == "apigateway.amazonaws.com"
        and block.get("action") == "lambda:InvokeFunction"
        and isinstance(block.get("function_name"), str) and bool(block["function_name"])
        and block.get("function_name") == expected_function_reference
        and after.get("function_name") == expected_function_name
        and all(after.get(key) == block.get(key) for key in ("principal", "action"))
    )


def _owned_api_permission_literal_function_binding(
    permission: GeneratedResource, proposal: GeneratedDeploymentProposal,
) -> tuple[str, str, str] | None:
    """Bind a literal function name to exactly one planned function it depends on.

    ``function_name`` is a provider input, not a computed output, so the pinned
    schema validator refuses a reference to it. This form matches the ownership
    check's rule for untaggable permissions: exact planned name plus depends_on.
    """
    literal = permission.arguments.get("function_name")
    if not isinstance(literal, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", literal):
        return None
    functions = [
        resource for resource in proposal.resources
        if resource.resource_type == "aws_lambda_function"
        and resource.arguments.get("function_name") == literal
    ]
    if len(functions) != 1 or functions[0].resource_id not in permission.depends_on:
        return None
    return functions[0].name, literal, literal


def _owned_api_permission_function_binding(
    permission: GeneratedResource, proposal: GeneratedDeploymentProposal,
) -> tuple[str, str, str] | None:
    reference = permission.arguments.get("function_name")
    if isinstance(reference, str):
        return _owned_api_permission_literal_function_binding(permission, proposal)
    if (
        not isinstance(reference, dict)
        or set(reference) != {"kind", "resource_id", "output_name", "value_type"}
        or reference.get("kind") != "resource_reference"
        or reference.get("output_name") != "function_name"
        or reference.get("value_type") != "resource_name"
    ):
        return None
    functions = [
        resource for resource in proposal.resources
        if resource.resource_id == reference.get("resource_id")
        and resource.resource_type == "aws_lambda_function"
    ]
    if len(functions) != 1:
        return None
    function = functions[0]
    declared_outputs = {output.name: output.value_type for output in function.outputs}
    literal_function_name = function.arguments.get("function_name")
    if (
        declared_outputs.get("function_name") != "resource_name"
        or not isinstance(literal_function_name, str)
        or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", literal_function_name)
    ):
        return None
    return (
        function.name,
        literal_function_name,
        f"${{aws_lambda_function.{function.name}.function_name}}",
    )


def _owned_api_permission_pair(
    address: Any, proposal: GeneratedDeploymentProposal,
) -> tuple[GeneratedResource, GeneratedResource] | None:
    permissions = [
        resource for resource in proposal.resources
        if resource.resource_type == "aws_lambda_permission"
        and address == f"aws_lambda_permission.{resource.name}"
    ]
    if len(permissions) != 1:
        return None
    permission = permissions[0]
    source = permission.arguments.get("source_arn")
    if (permission.arguments.get("principal") != "apigateway.amazonaws.com"
            or permission.arguments.get("action") != "lambda:InvokeFunction"
            or not isinstance(source, dict)
            or source.get("kind") != "resource_reference"
            or source.get("output_name") != "execution_arn"
            or source.get("value_type") != "aws_arn"):
        return None
    targets = [resource for resource in proposal.resources
               if resource.resource_id == source.get("resource_id")
               and resource.resource_type == "aws_apigatewayv2_api"]
    if len(targets) != 1:
        return None
    return permission, targets[0]


def _valid_unknown_tree(tree: dict[str, Any]) -> bool:
    pending: list[tuple[Any, bool]] = [(tree, False)]
    visited = 0
    while pending:
        value, in_list = pending.pop()
        visited += 1
        if visited > 10_000:
            raise GeneratedPlanPolicyError("unknown-value metadata exceeds its limit")
        # Terraform marks known list elements with false (e.g. "architectures": [false]);
        # a known map attribute is omitted, so false there is malformed.
        if value is True or (value is False and in_list):
            continue
        if isinstance(value, dict):
            pending.extend((child, False) for child in value.values())
        elif isinstance(value, list):
            pending.extend((child, True) for child in value)
        else:
            return False
    return True


def _path_contains_unknown(tree: dict[str, Any], path: tuple[str, ...]) -> bool:
    pending: list[tuple[Any, tuple[str, ...]]] = [(tree, path)]
    visited = 0
    while pending:
        value, remaining = pending.pop()
        visited += 1
        if visited > 10_000:
            raise GeneratedPlanPolicyError("unknown-value metadata exceeds its limit")
        if value is True:
            return True
        if not remaining:
            if isinstance(value, dict):
                pending.extend((child, ()) for child in value.values())
            elif isinstance(value, list):
                pending.extend((child, ()) for child in value)
        elif isinstance(value, dict):
            pending.append((value.get(remaining[0]), remaining[1:]))
        elif isinstance(value, list):
            pending.extend((child, remaining) for child in value)
    return False


def _check_region(document: dict[str, Any], expected_region: str) -> None:
    provider_config = (
        document.get("configuration", {}).get("provider_config", {})
        if isinstance(document.get("configuration"), dict)
        else {}
    )
    aws = provider_config.get("aws") if isinstance(provider_config, dict) else None
    expressions = aws.get("expressions", {}) if isinstance(aws, dict) else {}
    region_expression = expressions.get("region") if isinstance(expressions, dict) else None
    actual_region = (
        region_expression.get("constant_value") if isinstance(region_expression, dict) else None
    )
    variables = document.get("variables")
    region_variable = variables.get("region") if isinstance(variables, dict) else None
    variable_region = (
        region_variable.get("value") if isinstance(region_variable, dict) else None
    )
    region_references = (
        region_expression.get("references")
        if isinstance(region_expression, dict)
        else None
    )
    constant_match = actual_region == expected_region
    trusted_variable_match = (
        region_references == ["var.region"] and variable_region == expected_region
    )
    if not constant_match and not trusted_variable_match:
        raise GeneratedPlanPolicyError("AWS plan region is unknown or does not match trusted scope")


def _destroyed_resources(
    document: dict[str, Any], planned: tuple[dict[str, Any], ...]
) -> tuple[dict[str, Any], ...]:
    """Prior-state managed resources when every change deletes and nothing remains; else ()."""
    changes = document.get("resource_changes")
    managed = [
        item for item in changes or ()
        if isinstance(item, dict) and item.get("mode", "managed") == "managed"
    ] if isinstance(changes, list) else []
    if planned or not managed or any(
        not isinstance(item.get("change"), dict) or item["change"].get("actions") != ["delete"]
        for item in managed
    ):
        return ()
    prior = document.get("prior_state")
    values = prior.get("values") if isinstance(prior, dict) else None
    root = values.get("root_module") if isinstance(values, dict) else None
    if not isinstance(root, dict) or root.get("child_modules"):
        raise GeneratedPlanPolicyError("destroyed resource inventory is malformed")
    destroyed = tuple(
        item for item in root.get("resources") or ()
        if isinstance(item, dict) and item.get("mode", "managed") == "managed"
    )
    if {item.get("address") for item in destroyed} != {item.get("address") for item in managed}:
        raise GeneratedPlanPolicyError("destroyed resources do not match the prior state")
    return destroyed


def _planned_resources(document: dict[str, Any]) -> tuple[dict[str, Any], ...]:
    planned_values = document.get("planned_values")
    root = planned_values.get("root_module") if isinstance(planned_values, dict) else None
    if not isinstance(root, dict):
        raise GeneratedPlanPolicyError("planned resource inventory is missing")
    resources: list[dict[str, Any]] = []
    modules = [root]
    while modules:
        module = modules.pop()
        module_resources = module.get("resources", [])
        children = module.get("child_modules", [])
        if (
            not isinstance(module_resources, list)
            or any(not isinstance(item, dict) for item in module_resources)
            or not isinstance(children, list)
            or any(not isinstance(item, dict) for item in children)
        ):
            raise GeneratedPlanPolicyError("planned resource inventory is malformed")
        for item in module_resources:
            if item.get("mode", "managed") == "managed" and (
                not isinstance(item.get("address"), str)
                or not isinstance(item.get("type"), str)
                or not isinstance(item.get("values"), dict)
            ):
                raise GeneratedPlanPolicyError("planned managed resource is malformed")
        resources.extend(module_resources)
        modules.extend(children)
        if len(resources) > 2_000:
            raise GeneratedPlanPolicyError("planned resource inventory exceeds its limit")
    if len(resources) > 2_000:
        raise GeneratedPlanPolicyError("planned resource inventory exceeds its limit")
    return tuple(
        resource
        for resource in resources
        if isinstance(resource, dict) and resource.get("mode", "managed") == "managed"
    )


def _planned_data_resources(document: dict[str, Any]) -> tuple[dict[str, Any], ...]:
    inventories = []
    prior_state = document.get("prior_state")
    prior_values = prior_state.get("values") if isinstance(prior_state, dict) else None
    prior_root = prior_values.get("root_module") if isinstance(prior_values, dict) else None
    if isinstance(prior_root, dict):
        inventories.append(prior_root)
    planned_values = document.get("planned_values")
    planned_root = (
        planned_values.get("root_module") if isinstance(planned_values, dict) else None
    )
    if isinstance(planned_root, dict):
        inventories.append(planned_root)
    resources_by_address: dict[str, dict[str, Any]] = {}
    for root in inventories:
        modules = [root]
        while modules:
            module = modules.pop()
            module_resources = module.get("resources", [])
            children = module.get("child_modules", [])
            if (
                not isinstance(module_resources, list)
                or any(not isinstance(item, dict) for item in module_resources)
                or not isinstance(children, list)
                or any(not isinstance(item, dict) for item in children)
            ):
                raise GeneratedPlanPolicyError("planned data-source inventory is malformed")
            for item in module_resources:
                if item.get("mode") != "data":
                    continue
                address = item.get("address")
                if isinstance(address, str):
                    resources_by_address[address] = item
            modules.extend(children)
            if len(resources_by_address) > 2_000:
                raise GeneratedPlanPolicyError("planned data-source inventory exceeds its limit")
    return tuple(resources_by_address.values())


def _expression_references(expression: Any) -> tuple[str, ...]:
    references: list[str] = []
    pending = [expression]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            refs = value.get("references")
            if isinstance(refs, list):
                references.extend(item for item in refs if isinstance(item, str))
            pending.extend(child for key, child in value.items() if key != "references")
        elif isinstance(value, list):
            pending.extend(value)
    return tuple(references)


def _check_proposal_inventory(
    resources: tuple[dict[str, Any], ...],
    document: dict[str, Any],
    proposal: GeneratedDeploymentProposal,
    findings: list[PlanPolicyFinding],
    *,
    destroy_only: bool = False,
) -> None:
    expected = {f"{item.resource_type}.{item.name}" for item in proposal.resources}
    expected.add(TRUSTED_GUARD_ADDRESS)
    if any(item.resource_type == "aws_ecs_express_gateway_service"
           or f"{item.resource_type}.{item.name}" == VM_TEMPLATE_ADDRESS for item in proposal.resources):
        expected.add(CONTAINER_IMAGE_PUSH_ADDRESS)
    if any(item.resource_type == "aws_eks_cluster" and EKS_WORKLOAD_IMAGE_TAG in (item.arguments.get("tags") or {})
           for item in proposal.resources):
        expected.update(EKS_TRUSTED_STEPS - {TRUSTED_GUARD_ADDRESS})
    if publishes_static_site(proposal):
        expected.add(STATIC_SITE_PUBLISH_ADDRESS)
    actual = {item.get("address") for item in resources}
    # A destroy removes what remains of the approved resources: after an
    # interrupted teardown that is a subset, never anything outside it.
    if (not actual <= expected) if destroy_only else actual != expected:
        findings.append(
            PlanPolicyFinding(
                "plan_resource_inventory_mismatch",
                "deny",
                None,
                "The resources in this plan do not match the approved architecture proposal.",
            )
        )

    changes = document.get("resource_changes", [])
    if not isinstance(changes, list):
        raise GeneratedPlanPolicyError("resource changes are malformed")
    for item in changes:
        if not isinstance(item, dict):
            raise GeneratedPlanPolicyError("resource change is malformed")
        actions = item.get("change", {}).get("actions", []) if isinstance(item.get("change"), dict) else []
        address = item.get("address")
        if not isinstance(address, str):
            raise GeneratedPlanPolicyError("resource address is malformed")
        if address not in expected and actions not in (["no-op"], ["read"]):
            findings.append(
                PlanPolicyFinding(
                    "unproposed_resource_change",
                    "deny",
                    address[:1_024],
                    "This plan changes a resource that is not in the approved architecture proposal.",
                )
            )


def _check_s3(
    document: dict[str, Any],
    resources: tuple[dict[str, Any], ...],
    expected_region: str,
    findings: list[PlanPolicyFinding],
    expected_account_id: str,
) -> None:
    buckets = {
        item.get("values", {}).get("bucket"): item
        for item in resources
        if item.get("type") == "aws_s3_bucket" and isinstance(item.get("values"), dict)
    }
    blocks = [
        item
        for item in resources
        if item.get("type") == "aws_s3_bucket_public_access_block"
    ]
    configured_references = _configured_resource_references(document)
    for bucket_name, bucket in buckets.items():
        address = bucket.get("address")
        if not isinstance(bucket_name, str):
            _deny(findings, "s3_bucket_name_unknown", address, "The planned storage bucket name is unknown.")
            continue
        block = next(
            (
                item
                for item in blocks
                if (
                    isinstance(item.get("values"), dict)
                    and item["values"].get("bucket") == bucket_name
                )
                or _references_resource(
                    configured_references.get(item.get("address"), ()), address
                )
            ),
            None,
        )
        if block is None:
            _deny(
                findings,
                "s3_public_access_block_missing",
                address,
                "Private file storage must block public access in all four S3 settings.",
            )
        else:
            values = block.get("values", {})
            for flag in S3_PUBLIC_BLOCK_FLAGS:
                if values.get(flag) is not True:
                    _deny(
                        findings,
                        "s3_public_access_block_incomplete",
                        block.get("address"),
                        "Private file storage must block public access in all four S3 settings.",
                    )
                    break

    for item in resources:
        kind = item.get("type")
        values = item.get("values", {})
        if not isinstance(values, dict):
            continue
        address = item.get("address")
        if kind == "aws_s3_bucket_acl" and str(values.get("acl", "")).lower() in {
            "public-read",
            "public-read-write",
            "authenticated-read",
        }:
            _deny(findings, "s3_public_acl", address, "The plan grants public access through an S3 access control list.")
        if kind == "aws_s3_bucket_policy":
            policy = _json_document(values.get("policy"), findings, address)
            if policy is not None:
                if _has_public_allow(policy):
                    _deny(
                        findings,
                        "s3_public_policy_denied",
                        address,
                        "The plan grants direct public access to storage. Serve public files through a private origin instead.",
                    )
                elif _has_unverified_resource_policy_principal(
                    policy, expected_account_id
                ):
                    _deny(
                        findings,
                        "s3_unverified_policy_principal_denied",
                        address,
                        "The storage policy names an external or unverified principal.",
                    )
                elif _has_not_action_allow(policy):
                    _deny(
                        findings,
                        "s3_not_action_policy_denied",
                        address,
                        "The storage policy uses an inverse action scope that cannot be safely bounded.",
                    )
                elif _has_unbounded_resource_allow(policy):
                    _deny(
                        findings,
                        "s3_not_resource_policy_denied",
                        address,
                        "The storage policy uses an inverse resource scope that cannot be safely bounded.",
                    )
                elif _has_unbounded_resource_arn_allow(policy, "s3"):
                    _deny(
                        findings,
                        "s3_resource_arn_unbounded",
                        address,
                        "The storage policy resource must use a complete, bounded S3 ARN.",
                    )

    _check_s3_secure_transport(document, resources, expected_region, findings)
    _check_s3_default_encryption(document, resources, findings)
    _check_s3_ownership_controls(document, resources, findings)


def _check_s3_default_encryption(
    document: dict[str, Any],
    resources: tuple[dict[str, Any], ...],
    findings: list[PlanPolicyFinding],
) -> None:
    buckets = [item for item in resources if item.get("type") == "aws_s3_bucket"]
    configurations = [
        item
        for item in resources
        if item.get("type") == "aws_s3_bucket_server_side_encryption_configuration"
    ]
    configured_references = _configured_resource_references(document)
    checked_addresses: set[str] = set()

    for bucket in buckets:
        address = bucket.get("address")
        values = bucket.get("values")
        bucket_name = values.get("bucket") if isinstance(values, dict) else None
        if not isinstance(bucket_name, str) or not bucket_name:
            _deny(
                findings,
                "s3_default_encryption_bucket_unknown",
                address,
                "DavDeploy could not verify the bucket identity for its encryption configuration.",
            )
            continue

        matches = []
        for configuration in configurations:
            configuration_values = configuration.get("values")
            configured_bucket = (
                configuration_values.get("bucket")
                if isinstance(configuration_values, dict)
                else None
            )
            references_bucket = _references_resource(
                configured_references.get(configuration.get("address"), ()), address
            )
            if configured_bucket == bucket_name or (
                configured_bucket is None and references_bucket
            ):
                matches.append(configuration)

        if not matches:
            _deny(
                findings,
                "s3_default_encryption_configuration_missing",
                address,
                "Every planned S3 bucket must have a same-plan default-encryption configuration.",
            )
            continue
        if len(matches) != 1:
            checked_addresses.update(
                configuration.get("address")
                for configuration in matches
                if isinstance(configuration.get("address"), str)
            )
            _deny(
                findings,
                "s3_default_encryption_configuration_ambiguous",
                address,
                "DavDeploy could not identify exactly one default-encryption configuration for this S3 bucket.",
            )
            continue

        configuration = matches[0]
        configuration_address = configuration.get("address")
        if isinstance(configuration_address, str):
            checked_addresses.add(configuration_address)
        _check_s3_default_encryption_configuration(
            configuration, configuration_address, findings
        )

    for configuration in configurations:
        address = configuration.get("address")
        if isinstance(address, str) and address in checked_addresses:
            continue
        _deny(
            findings,
            "s3_default_encryption_bucket_unknown",
            address,
            "A planned S3 encryption configuration is not bound to exactly one planned bucket.",
        )


def _check_s3_default_encryption_configuration(
    configuration: dict[str, Any],
    address: Any,
    findings: list[PlanPolicyFinding],
) -> None:
    values = configuration.get("values")
    rules = values.get("rule") if isinstance(values, dict) else None
    if not isinstance(rules, list) or len(rules) != 1 or not isinstance(rules[0], dict):
        _deny(
            findings,
            "s3_default_encryption_configuration_incomplete",
            address,
            "S3 default encryption must have exactly one complete rule.",
        )
        return

    default_settings = rules[0].get("apply_server_side_encryption_by_default")
    if (
        not isinstance(default_settings, list)
        or len(default_settings) != 1
        or not isinstance(default_settings[0], dict)
    ):
        _deny(
            findings,
            "s3_default_encryption_configuration_incomplete",
            address,
            "S3 default encryption must declare exactly one default encryption mode.",
        )
        return

    algorithm = default_settings[0].get("sse_algorithm")
    if not isinstance(algorithm, str) or not algorithm:
        _deny(
            findings,
            "s3_default_encryption_algorithm_unknown",
            address,
            "The S3 default encryption algorithm is missing or unknown.",
        )
        return
    if algorithm not in S3_SUPPORTED_DEFAULT_ENCRYPTION_ALGORITHMS:
        _deny(
            findings,
            "s3_default_encryption_algorithm_unsupported",
            address,
            "The S3 default encryption algorithm is not supported by this policy.",
        )


def _check_s3_ownership_controls(
    document: dict[str, Any],
    resources: tuple[dict[str, Any], ...],
    findings: list[PlanPolicyFinding],
) -> None:
    buckets = [item for item in resources if item.get("type") == "aws_s3_bucket"]
    controls = [
        item
        for item in resources
        if item.get("type") == "aws_s3_bucket_ownership_controls"
    ]
    configured_references = _configured_resource_references(document)
    checked_addresses: set[str] = set()

    for bucket in buckets:
        address = bucket.get("address")
        values = bucket.get("values")
        bucket_name = values.get("bucket") if isinstance(values, dict) else None
        if not isinstance(bucket_name, str) or not bucket_name:
            _deny(
                findings,
                "s3_ownership_bucket_unknown",
                address,
                "DavDeploy could not verify the bucket identity for its ownership controls.",
            )
            continue

        matches = []
        for control in controls:
            control_values = control.get("values")
            control_bucket = (
                control_values.get("bucket") if isinstance(control_values, dict) else None
            )
            references_bucket = _references_resource(
                configured_references.get(control.get("address"), ()), address
            )
            if control_bucket == bucket_name or (
                control_bucket is None and references_bucket
            ):
                matches.append(control)

        if not matches:
            _deny(
                findings,
                "s3_ownership_controls_missing",
                address,
                "Every planned S3 bucket must explicitly enforce bucket-owner-enforced object ownership.",
            )
            continue
        if len(matches) != 1:
            checked_addresses.update(
                control.get("address")
                for control in matches
                if isinstance(control.get("address"), str)
            )
            _deny(
                findings,
                "s3_ownership_controls_ambiguous",
                address,
                "DavDeploy could not identify exactly one ownership-controls resource for this S3 bucket.",
            )
            continue

        control = matches[0]
        control_address = control.get("address")
        if isinstance(control_address, str):
            checked_addresses.add(control_address)
        _check_s3_ownership_control_configuration(control, control_address, findings)

    for control in controls:
        address = control.get("address")
        if isinstance(address, str) and address in checked_addresses:
            continue
        _deny(
            findings,
            "s3_ownership_bucket_unknown",
            address,
            "A planned S3 ownership-controls resource is not bound to exactly one planned bucket.",
        )


def _check_s3_ownership_control_configuration(
    control: dict[str, Any],
    address: Any,
    findings: list[PlanPolicyFinding],
) -> None:
    values = control.get("values")
    rules = values.get("rule") if isinstance(values, dict) else None
    if not isinstance(rules, list) or len(rules) != 1 or not isinstance(rules[0], dict):
        _deny(
            findings,
            "s3_ownership_controls_incomplete",
            address,
            "S3 ownership controls must have exactly one complete rule.",
        )
        return

    object_ownership = rules[0].get("object_ownership")
    if not isinstance(object_ownership, str) or not object_ownership:
        _deny(
            findings,
            "s3_object_ownership_unknown",
            address,
            "The S3 object ownership setting is missing or unknown.",
        )
        return
    if object_ownership != "BucketOwnerEnforced":
        _deny(
            findings,
            "s3_object_ownership_unsupported",
            address,
            "S3 buckets must disable ACLs and enforce bucket ownership of all objects.",
        )


def _check_s3_secure_transport(
    document: dict[str, Any],
    resources: tuple[dict[str, Any], ...],
    expected_region: str,
    findings: list[PlanPolicyFinding],
) -> None:
    buckets = [item for item in resources if item.get("type") == "aws_s3_bucket"]
    policies = [
        item for item in resources if item.get("type") == "aws_s3_bucket_policy"
    ]
    configured_references = _configured_resource_references(document)
    checked_policy_addresses: set[str] = set()

    for bucket in buckets:
        address = bucket.get("address")
        values = bucket.get("values")
        bucket_name = values.get("bucket") if isinstance(values, dict) else None
        bucket_arn = _s3_bucket_arn(
            values.get("arn") if isinstance(values, dict) else None,
            bucket_name,
            expected_region,
        )
        if bucket_arn is None:
            _deny(
                findings,
                "s3_secure_transport_bucket_unknown",
                address,
                "DavDeploy could not verify the identity of an S3 bucket requiring a transport policy.",
            )
            continue

        matches = []
        for policy in policies:
            policy_values = policy.get("values")
            policy_bucket = (
                policy_values.get("bucket") if isinstance(policy_values, dict) else None
            )
            policy_bucket_arn = _s3_bucket_arn(
                policy_bucket, policy_bucket, expected_region
            )
            policy_references_bucket = _references_resource(
                configured_references.get(policy.get("address"), ()), address
            )
            if policy_bucket_arn == bucket_arn or (
                policy_bucket is None and policy_references_bucket
            ):
                matches.append(policy)

        if not matches:
            _deny(
                findings,
                "s3_secure_transport_policy_missing",
                address,
                "Every planned S3 bucket must have a same-plan policy that requires secure transport.",
            )
            continue
        if len(matches) != 1:
            for policy in matches:
                policy_address = policy.get("address")
                if isinstance(policy_address, str):
                    checked_policy_addresses.add(policy_address)
            _deny(
                findings,
                "s3_secure_transport_policy_ambiguous",
                address,
                "DavDeploy could not identify exactly one transport policy for this S3 bucket.",
            )
            continue

        policy = matches[0]
        policy_address = policy.get("address")
        if isinstance(policy_address, str):
            checked_policy_addresses.add(policy_address)
        policy_values = policy.get("values")
        policy_document = (
            _json_document(policy_values.get("policy"), findings, policy_address)
            if isinstance(policy_values, dict)
            else None
        )
        if policy_document is not None and not _s3_policy_requires_secure_transport(
            policy_document, bucket_arn
        ):
            _deny(
                findings,
                "s3_secure_transport_policy_incomplete",
                policy_address,
                "The S3 bucket policy must deny non-TLS S3 requests to the bucket and its objects while allowing AWS service principals.",
            )

    for policy in policies:
        address = policy.get("address")
        if isinstance(address, str) and address in checked_policy_addresses:
            continue
        values = policy.get("values")
        bucket_identity = values.get("bucket") if isinstance(values, dict) else None
        bucket_arn = _s3_bucket_arn(
            bucket_identity, bucket_identity, expected_region
        )
        if bucket_arn is None:
            _deny(
                findings,
                "s3_secure_transport_bucket_unknown",
                address,
                "DavDeploy could not verify the bucket targeted by an S3 transport policy.",
            )
            continue
        policy_document = (
            _json_document(values.get("policy"), findings, address)
            if isinstance(values, dict)
            else None
        )
        if policy_document is not None and not _s3_policy_requires_secure_transport(
            policy_document, bucket_arn
        ):
            _deny(
                findings,
                "s3_secure_transport_policy_incomplete",
                address,
                "The S3 bucket policy must deny non-TLS S3 requests to the bucket and its objects while allowing AWS service principals.",
            )


def _s3_bucket_arn(identity: Any, bucket_name: Any, region: str) -> str | None:
    partition = _aws_partition_for_region(region)
    if partition is None:
        return None
    if isinstance(identity, str):
        match = re.fullmatch(r"arn:([a-z0-9-]+):s3:::([a-z0-9.-]{3,63})", identity)
        if match:
            if match.group(1) != partition:
                return None
            if (
                isinstance(bucket_name, str)
                and re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket_name)
                and match.group(2) != bucket_name
            ):
                return None
            return identity
    if not isinstance(bucket_name, str) or not re.fullmatch(
        r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket_name
    ):
        return None
    return f"arn:{partition}:s3:::{bucket_name}"


def _aws_partition_for_region(region: str) -> str | None:
    if region.startswith("cn-"):
        return "aws-cn"
    if region.startswith("us-gov-"):
        return "aws-us-gov"
    if region.startswith("us-iso-"):
        return "aws-iso"
    if region.startswith("us-isob-"):
        return "aws-iso-b"
    if region.startswith("eu-isoe-"):
        return "aws-iso-e"
    if region.startswith("us-isof-"):
        return "aws-iso-f"
    if region.startswith(("us-", "af-", "ap-", "ca-", "eu-", "me-", "sa-", "il-", "mx-", "eusc-")):
        return "aws"
    return None


def _s3_policy_requires_secure_transport(
    policy: dict[str, Any], bucket_arn: str
) -> bool:
    required_resources = {bucket_arn, f"{bucket_arn}/*"}
    try:
        statements = _statements(policy, require_resource=True, require_principal=True)
    except GeneratedPlanPolicyError:
        return False
    covered_resources: set[str] = set()
    required_condition = {
        "aws:SecureTransport": "false",
        "aws:PrincipalIsAWSService": "false",
    }
    for statement in statements:
        if (
            statement.get("Effect") != "Deny"
            or statement.get("Principal") != "*"
            or _string_list(statement.get("Action")) != ("s3:*",)
            or statement.get("Condition") != {"Bool": required_condition}
        ):
            continue
        covered_resources.update(_string_list(statement.get("Resource")))
    return required_resources <= covered_resources


def _check_cloudfront_viewer_tls(
    resources: tuple[dict[str, Any], ...], findings: list[PlanPolicyFinding]
) -> None:
    secure_policies = {"https-only", "redirect-to-https"}
    behavior_fields = (
        ("default_cache_behavior", True),
        ("ordered_cache_behavior", False),
    )
    for item in resources:
        if item.get("type") != "aws_cloudfront_distribution":
            continue
        address = item.get("address")
        values = item.get("values")
        if not isinstance(values, dict):
            _deny(
                findings,
                "cloudfront_viewer_behavior_unknown",
                address,
                "The plan does not make CloudFront viewer protocol settings clear.",
            )
            continue
        for field, required in behavior_fields:
            behaviors = values.get(field)
            if not isinstance(behaviors, list) or (required and len(behaviors) != 1):
                _deny(
                    findings,
                    "cloudfront_viewer_behavior_unknown",
                    address,
                    "The plan does not make every CloudFront cache behavior clear.",
                )
                continue
            for behavior in behaviors:
                if not isinstance(behavior, dict):
                    _deny(
                        findings,
                        "cloudfront_viewer_behavior_unknown",
                        address,
                        "The plan does not make every CloudFront cache behavior clear.",
                    )
                    continue
                viewer_policy = behavior.get("viewer_protocol_policy")
                if isinstance(viewer_policy, str) and viewer_policy in secure_policies:
                    continue
                if viewer_policy == "allow-all":
                    _deny(
                        findings,
                        "cloudfront_cleartext_viewer_access",
                        address,
                        "A CloudFront cache behavior allows viewers to use cleartext HTTP.",
                    )
                else:
                    _deny(
                        findings,
                        "cloudfront_viewer_protocol_unknown",
                        address,
                        "The plan does not make a CloudFront viewer protocol policy clear.",
                    )


def _check_cloudfront_origin_tls(
    resources: tuple[dict[str, Any], ...], findings: list[PlanPolicyFinding], document: dict[str, Any]
) -> None:
    secure_origin_policies = {"https-only", "match-viewer"}
    for item in resources:
        if item.get("type") != "aws_cloudfront_distribution":
            continue
        address = item.get("address")
        values = item.get("values")
        origins = values.get("origin") if isinstance(values, dict) else None
        if not isinstance(origins, list) or not origins:
            _deny(
                findings,
                "cloudfront_origin_settings_unknown",
                address,
                "The plan does not make CloudFront origin protocol settings clear.",
            )
            continue

        for origin in origins:
            if not isinstance(origin, dict):
                _deny(
                    findings,
                    "cloudfront_origin_settings_unknown",
                    address,
                    "The plan does not make every CloudFront origin protocol setting clear.",
                )
                continue

            custom_configs = origin.get("custom_origin_config")
            s3_configs = origin.get("s3_origin_config")
            custom_absent = custom_configs is None or custom_configs == []
            s3_absent = s3_configs is None or s3_configs == []
            if (
                isinstance(custom_configs, list)
                and len(custom_configs) == 1
                and s3_absent
            ):
                custom = custom_configs[0]
                if not isinstance(custom, dict):
                    _deny(
                        findings,
                        "cloudfront_origin_settings_unknown",
                        address,
                        "The plan does not make a CloudFront custom origin protocol setting clear.",
                    )
                    continue
                protocol_policy = custom.get("origin_protocol_policy")
                ssl_protocols = custom.get("origin_ssl_protocols")
                if protocol_policy == "http-only":
                    _deny(
                        findings,
                        "cloudfront_cleartext_origin_access",
                        address,
                        "A CloudFront custom origin can receive requests over cleartext HTTP.",
                    )
                elif (
                    not isinstance(protocol_policy, str)
                    or protocol_policy not in secure_origin_policies
                ):
                    _deny(
                        findings,
                        "cloudfront_origin_protocol_unknown",
                        address,
                        "The plan does not make a CloudFront custom origin protocol policy clear.",
                    )
                if ssl_protocols != ["TLSv1.2"]:
                    _deny(
                        findings,
                        "cloudfront_origin_tls_protocol_weak_or_unknown",
                        address,
                        "A CloudFront custom origin must allow only TLS 1.2.",
                    )
                continue

            if (
                isinstance(s3_configs, list)
                and len(s3_configs) == 1
                and custom_absent
            ):
                if not isinstance(s3_configs[0], dict):
                    _deny(
                        findings,
                        "cloudfront_origin_settings_unknown",
                        address,
                        "The plan does not make a CloudFront S3 origin setting clear.",
                    )
                continue

            if custom_absent and s3_absent and access_controlled_s3_origin(document, address):
                continue  # The plan's own bucket, which CloudFront reaches over HTTPS with SigV4.
            _deny(
                findings,
                "cloudfront_origin_settings_unknown",
                address,
                "The plan uses an unsupported or ambiguous CloudFront origin configuration.",
            )


def _check_iam(
    resources: tuple[dict[str, Any], ...],
    findings: list[PlanPolicyFinding],
    expected_account_id: str,
    expected_region: str,
    proposal: GeneratedDeploymentProposal,
    document: dict[str, Any],
    *,
    destroy_only: bool = False,
) -> None:
    expected_secret_grants: dict[str, dict[str, Any]] = {}
    expected_secret_grant_roles: dict[str, str] = {}
    grant_role_ids: set[str] = set()
    grant_role_policy_addresses: dict[str, str] = {}
    compiled = terraform_resource_blocks(
        proposal, expected_account_id=expected_account_id, region=expected_region
    )
    for resource in proposal.resources:
        if resource.resource_type != "aws_iam_role_policy":
            continue
        original_policy = resource.arguments.get("policy")
        if isinstance(original_policy, dict) and original_policy.get("kind") == "rds_managed_secret_access":
            role_reference = resource.arguments.get("role")
            if isinstance(role_reference, dict) and isinstance(role_reference.get("resource_id"), str):
                grant_role_ids.add(role_reference["resource_id"])
                grant_role_policy_addresses[role_reference["resource_id"]] = (
                    f"aws_iam_role_policy.{resource.name}"
                )
                role_resource = next(
                    (
                        item
                        for item in proposal.resources
                        if item.resource_id == role_reference["resource_id"]
                        and item.resource_type == "aws_iam_role"
                    ),
                    None,
                )
                role_name = role_resource.arguments.get("name") if role_resource else None
                if isinstance(role_name, str) and role_name:
                    expected_secret_grant_roles[f"aws_iam_role_policy.{resource.name}"] = role_name
            expected_secret_grants[f"aws_iam_role_policy.{resource.name}"] = json.loads(
                compiled[resource.resource_type][resource.name]["policy"]
            )
    grant_role_names: set[str] = set()
    unknown_grant_role_identity = False
    role_changes = {
        item.get("address"): item
        for item in document.get("resource_changes", [])
        if isinstance(item, dict) and isinstance(item.get("address"), str)
    }
    proposal_roles = {
        resource.resource_id: resource
        for resource in proposal.resources
        if resource.resource_type == "aws_iam_role"
    }
    for role_id in grant_role_ids:
        role = proposal_roles.get(role_id)
        role_address = f"aws_iam_role.{role.name}" if role is not None else None
        role_change = role_changes.get(role_address)
        change = role_change.get("change") if isinstance(role_change, dict) else None
        # Removing the grant and its role cannot widen access to the secret; nor can
        # leaving a role this plan already manages as is, or retagging it.
        if not _is_created_or_metadata_only(change) and not destroy_only:
            _deny(
                findings,
                "iam_secret_grant_role_must_be_new",
                grant_role_policy_addresses.get(role_id),
                "Database-secret access requires a newly created, workload-scoped Lambda role.",
            )
        role_name = role.arguments.get("name") if role is not None else None
        if isinstance(role_name, str) and role_name:
            grant_role_names.add(role_name)
            continue
        planned_role = next(
            (
                item
                for item in resources
                if isinstance(item, dict) and item.get("address") == role_address
            ),
            None,
        )
        planned_values = planned_role.get("values") if isinstance(planned_role, dict) else None
        planned_name = planned_values.get("name") if isinstance(planned_values, dict) else None
        if isinstance(planned_name, str) and planned_name:
            grant_role_names.add(planned_name)
        else:
            unknown_grant_role_identity = True
    exact_container_grants = (
        exact_task_role_grants(resources, expected_account_id, expected_region)
        if is_container_blueprint_plan(resources) else {}
    )
    for item in resources:
        kind = item.get("type")
        values = item.get("values", {})
        if not isinstance(values, dict):
            continue
        address = item.get("address")
        if kind in {"aws_iam_policy", "aws_iam_role_policy"}:
            policy = _json_document(values.get("policy"), findings, address)
            # The container checks prove these exact grants; see exact_task_role_grants.
            if policy is not None and not (
                kind == "aws_iam_role_policy" and address in exact_container_grants
                and (values.get("role"), policy) == exact_container_grants[address]
            ):
                _check_iam_permissions(
                    policy,
                    address,
                    expected_account_id,
                    findings,
                    allow_exact_rds_secret_grant=(
                        kind == "aws_iam_role_policy"
                        and address in expected_secret_grants
                        and policy == expected_secret_grants[address]
                        and values.get("role") == expected_secret_grant_roles.get(address)
                        and _configured_resource_literal_matches(
                            document,
                            address,
                            "role",
                            expected_secret_grant_roles.get(address),
                        )
                    ),
                )
        if kind == "aws_iam_role":
            trust = _json_document(values.get("assume_role_policy"), findings, address)
            if trust is not None:
                _check_role_trust(trust, address, expected_account_id, findings)
        if kind in {"aws_iam_role_policy_attachment", "aws_iam_policy_attachment"}:
            attachment_roles = (
                [values.get("role")]
                if kind == "aws_iam_role_policy_attachment"
                else values.get("roles")
            )
            if expected_secret_grants and (
                unknown_grant_role_identity
                or not isinstance(attachment_roles, (list, tuple))
                and kind == "aws_iam_policy_attachment"
                or isinstance(attachment_roles, list)
                and any(not isinstance(role_name, str) for role_name in attachment_roles)
                or isinstance(attachment_roles, list)
                and bool(set(attachment_roles) & grant_role_names)
            ):
                _deny(
                    findings,
                    "iam_secret_grant_role_managed_attachment_denied",
                    address,
                    "The Lambda role with direct database-secret access also receives an uninspected managed policy.",
                )
                continue
            policy_arn = values.get("policy_arn")
            if not isinstance(policy_arn, str) or not policy_arn:
                _deny(
                    findings,
                    "iam_attached_policy_unknown",
                    address,
                    "The permissions attached to this role could not be verified.",
                )
            elif policy_arn.endswith(":policy/AdministratorAccess"):
                _deny(
                    findings,
                    "iam_administrator_access_attached",
                    address,
                    "The plan attaches the AWS AdministratorAccess policy to an application role.",
                )
            else:
                _review(
                    findings,
                    "iam_managed_policy_contents_unverified",
                    address,
                    "The attached managed policy contents are not present in this plan and require explicit review.",
                )


def _vpc_attribute_references(
    document: dict[str, Any], address: Any, attribute: str
) -> tuple[str, ...]:
    configured = _configured_resources(document)
    item = configured.get(address) if isinstance(address, str) else None
    if item is None and isinstance(address, str):
        matches = [
            configured_item
            for configured_address, configured_item in configured.items()
            if address.startswith(f"{configured_address}[")
        ]
        if len(matches) == 1:
            item = matches[0]
    expressions = item.get("expressions") if isinstance(item, dict) else None
    expression = expressions.get(attribute) if isinstance(expressions, dict) else None
    pending: list[Any] = [expression]
    found: list[str] = []
    visited = 0
    while pending:
        visited += 1
        if visited > 10_000:
            return ()
        current = pending.pop()
        if isinstance(current, dict):
            refs = current.get("references")
            if isinstance(refs, list):
                found.extend(value for value in refs if isinstance(value, str))
            pending.extend(value for key, value in current.items() if key != "references")
        elif isinstance(current, list):
            pending.extend(current)
    return tuple(found)


def _vpc_reference_matches(reference: str, target: dict[str, Any]) -> bool:
    address = target.get("address")
    kind = target.get("type")
    if not isinstance(address, str) or not isinstance(kind, str):
        return False
    # Terraform configuration can reference an entire for_each collection
    # (for example aws_subnet.public); bind that collection to its planned
    # instances while preserving exact-key references when present.
    marker = f"{kind}."
    position = address.rfind(marker)
    if position < 0:
        return _reference_targets_resource(reference, address, kind)
    root = address[:position] + address[position:].split("[", 1)[0]
    if reference == address or reference.startswith(f"{address}."):
        return True
    resource_suffix = address[position:]
    relative_root = resource_suffix.split("[", 1)[0]
    for candidate_root, candidate_address in ((root, address), (relative_root, resource_suffix)):
        if reference == candidate_root or reference.startswith(f"{candidate_root}."):
            return True
        if reference.startswith(f"{candidate_root}["):
            closing_bracket = reference.find("]", len(candidate_root))
            instance_reference = (
                reference[: closing_bracket + 1] if closing_bracket >= 0 else reference
            )
            if instance_reference == candidate_address:
                return True
    return False


def _vpc_bound_targets(
    document: dict[str, Any],
    item: dict[str, Any],
    attribute: str,
    candidates: list[dict[str, Any]],
) -> set[str]:
    refs = _vpc_attribute_references(document, item.get("address"), attribute)
    return {
        candidate["address"]
        for candidate in candidates
        if isinstance(candidate.get("address"), str)
        and any(_vpc_reference_matches(ref, candidate) for ref in refs)
    }


def _vpc_references_only_targets(
    document: dict[str, Any],
    item: dict[str, Any],
    attribute: str,
    candidates: list[dict[str, Any]],
    expected: set[Any],
) -> bool:
    refs = _vpc_attribute_references(document, item.get("address"), attribute)
    if not refs:
        return False
    matched = _vpc_bound_targets(document, item, attribute, candidates)
    return matched == expected and all(
        any(_vpc_reference_matches(ref, candidate) for candidate in candidates if candidate.get("address") in expected)
        for ref in refs
    )


def _check_vpc_topology(
    document: dict[str, Any],
    resources: tuple[dict[str, Any], ...],
    findings: list[PlanPolicyFinding],
    expected_region: str,
) -> None:
    """Check the small VPC topology produced by modules/vpc, including egress bindings."""
    supported_types = {
        "aws_vpc",
        "aws_subnet",
        "aws_internet_gateway",
        "aws_route_table",
        "aws_route_table_association",
        "aws_eip",
        "aws_nat_gateway",
        "aws_vpc_endpoint",
    }
    route_resource_types = {
        "aws_route",
        "aws_default_route",
        "aws_default_route_table",
        "aws_internet_gateway_attachment",
        "aws_main_route_table_association",
        "aws_vpc_peering_connection",
        "aws_vpc_peering_connection_accepter",
        "aws_vpc_dhcp_options",
        "aws_vpc_dhcp_options_association",
        "aws_ec2_transit_gateway",
        "aws_ec2_transit_gateway_route_table",
        "aws_ec2_transit_gateway_route_table_association",
        "aws_ec2_transit_gateway_vpc_attachment",
        "aws_ec2_transit_gateway_vpc_attachment_accepter",
        "aws_ec2_transit_gateway_route",
        "aws_egress_only_internet_gateway",
        "aws_vpc_ipv4_cidr_block_association",
        "aws_vpc_ipv6_cidr_block_association",
        "aws_eip_association",
        "aws_network_acl",
        "aws_default_network_acl",
        "aws_network_acl_association",
        "aws_subnet_network_acl_association",
        "aws_network_interface",
    }
    changes = document.get("resource_changes")
    changed_types = {
        item.get("type")
        for item in (changes if isinstance(changes, list) else [])
        if isinstance(item, dict)
    }
    planned_types = {item.get("type") for item in resources}
    if not (planned_types | changed_types) & (supported_types | route_resource_types):
        return

    if ("aws_rds_cluster" in planned_types
            and not (planned_types | changed_types) & (route_resource_types | {
                "aws_internet_gateway", "aws_route_table", "aws_route_table_association",
                "aws_eip", "aws_nat_gateway", "aws_vpc_endpoint",
                "aws_security_group_rule", "aws_vpc_security_group_ingress_rule",
                "aws_vpc_security_group_egress_rule",
            })):
        _check_isolated_aurora_network(document, resources, findings, expected_region)
        return

    by_type = {
        kind: [item for item in resources if item.get("type") == kind]
        for kind in supported_types | route_resource_types
    }
    subnets = by_type["aws_subnet"]
    associations = by_type["aws_route_table_association"]
    if _vpc_resource_shape_is_invalid(
        findings,
        associations=associations,
        by_type=by_type,
        route_resource_types=route_resource_types,
        subnets=subnets,
    ):
        return

    vpc = by_type["aws_vpc"][0]
    vpc_address = vpc.get("address")
    vpc_values = vpc.get("values")
    if not isinstance(vpc_address, str) or not isinstance(vpc_values, dict):
        return _deny(findings, "vpc_values_unknown", vpc_address, "A required VPC setting is unknown.")
    cidr = vpc_values.get("cidr_block")
    try:
        vpc_network = ipaddress.ip_network(cidr, strict=True)
    except (TypeError, ValueError):
        vpc_network = None
    if (
        not isinstance(vpc_network, ipaddress.IPv4Network)
        or not vpc_network.subnet_of(ipaddress.ip_network("10.0.0.0/8"))
        and not vpc_network.subnet_of(ipaddress.ip_network("172.16.0.0/12"))
        and not vpc_network.subnet_of(ipaddress.ip_network("192.168.0.0/16"))
        or vpc_values.get("enable_dns_support") is not True
        or vpc_values.get("enable_dns_hostnames") is not True
        or vpc_values.get("assign_generated_ipv6_cidr_block") is True
        or any(
            vpc_values.get(key) not in (None, "")
            for key in ("ipv6_cidr_block", "ipv6_ipam_pool_id", "ipv6_netmask_length")
        )
    ):
        _deny(
            findings,
            "vpc_configuration_unsupported",
            vpc_address,
            "The supported VPC requires a known private IPv4 CIDR, DNS support, DNS hostnames, and no generated IPv6 CIDR.",
        )

    vpc_candidates = [vpc]
    _check_vpc_subnets(
        document,
        findings,
        by_type=by_type,
        subnets=subnets,
        vpc_address=vpc_address,
        vpc_candidates=vpc_candidates,
        vpc_network=vpc_network,
    )

    subnet_by_address = {
        item.get("address"): item for item in subnets if isinstance(item.get("address"), str)
    }
    route_tables = by_type["aws_route_table"]
    public_tables = []
    private_tables = []
    _classify_vpc_route_tables(
        document,
        findings,
        by_type=by_type,
        private_tables=private_tables,
        public_tables=public_tables,
        route_tables=route_tables,
    )

    if len(public_tables) != 1 or len(private_tables) != 1:
        _deny(
            findings,
            "vpc_public_private_route_tables_invalid",
            None,
            "The VPC requires one public-to-IGW route table and one private-to-NAT route table.",
        )
        return

    igw = by_type["aws_internet_gateway"][0]
    nat = by_type["aws_nat_gateway"][0]
    eip = by_type["aws_eip"][0]
    public_table = public_tables[0]
    private_table = private_tables[0]
    _check_vpc_gateway_bindings(
        document,
        findings,
        eip=eip,
        igw=igw,
        nat=nat,
        private_table=private_table,
        public_table=public_table,
        subnets=subnets,
    )

    public_addresses: set[str] = set()
    private_addresses: set[str] = set()
    _check_vpc_subnet_associations(
        document,
        findings,
        associations=associations,
        nat=nat,
        private_addresses=private_addresses,
        private_table=private_table,
        public_addresses=public_addresses,
        public_table=public_table,
        subnet_by_address=subnet_by_address,
        subnets=subnets,
    )

    # Endpoint support is limited to the exact services priced by
    # generated_plan_pricing and the already classified private path.
    endpoints = by_type["aws_vpc_endpoint"]
    _check_vpc_endpoints(
        document,
        resources,
        findings,
        expected_region,
        endpoints=endpoints,
        private_addresses=private_addresses,
        private_table=private_table,
        route_tables=route_tables,
        subnet_by_address=subnet_by_address,
        subnets=subnets,
        vpc_address=vpc_address,
        vpc_candidates=vpc_candidates,
    )
    _review(
        findings,
        "vpc_nat_egress_cost_review",
        nat.get("address"),
        "This VPC includes a chargeable NAT gateway and outbound data transfer. Confirm the egress need and expected monthly cost.",
    )


def _check_isolated_aurora_network(
    document: dict[str, Any], resources: tuple[dict[str, Any], ...], findings: list[PlanPolicyFinding], region: str,
) -> None:
    """Permit only a new, isolated VPC dedicated to one private Aurora cluster."""
    kinds = ("aws_vpc", "aws_subnet", "aws_security_group", "aws_db_subnet_group", "aws_rds_cluster")
    grouped = {kind: [item for item in resources if item.get("type") == kind] for kind in kinds}
    if any(len(grouped[kind]) != (2 if kind == "aws_subnet" else 1) for kind in kinds):
        _deny(findings, "isolated_aurora_network_shape_invalid", None,
              "An isolated Aurora network requires one VPC, two subnets, one security group, one subnet group and one cluster.")
        return
    vpc, subnets = grouped["aws_vpc"][0], grouped["aws_subnet"]
    security, group, cluster = (grouped[kind][0] for kind in kinds[2:])
    network_items = (vpc, *subnets, security, group, cluster)
    if not all(_isolated_aurora_resource_is_new(document, item) for item in network_items):
        _deny(findings, "isolated_aurora_network_not_new", None,
              "The isolated Aurora network requires new, fully planned resources.")
        return
    if not _isolated_aurora_vpc_is_safe(document, vpc, subnets, security, region):
        _deny(findings, "isolated_aurora_network_invalid", None,
              "The Aurora VPC, private subnets or security group cannot be verified as isolated.")
    if not _isolated_aurora_bindings_are_safe(document, subnets, security, group, cluster):
        _deny(findings, "isolated_aurora_bindings_invalid", None,
              "The database must use exactly the planned private subnets and isolated security group.")


# An in-place change limited to these cannot widen network, database or IAM access.
_METADATA_ONLY_FIELDS = frozenset({"tags", "tags_all", "final_snapshot_identifier"})


def _is_created_or_metadata_only(change: Any) -> bool:
    """Created by this plan, or a resource it already manages left as is or changed only in metadata."""
    if not isinstance(change, dict):
        return False
    actions = change.get("actions")
    if actions == ["create"]:
        return True
    before, after, unknown = change.get("before"), change.get("after"), change.get("after_unknown")
    if actions not in (["no-op"], ["update"]) or not isinstance(before, dict) or not isinstance(after, dict):
        return False
    if not isinstance(unknown, dict) or not _valid_unknown_tree(unknown) or any(
        _path_contains_unknown(unknown, (key,)) for key in unknown
    ):
        return False
    changed = {key for key in set(before) | set(after) if before.get(key) != after.get(key)}
    return changed <= _METADATA_ONLY_FIELDS


def _isolated_aurora_resource_is_new(document: dict[str, Any], resource: dict[str, Any]) -> bool:
    changes = document.get("resource_changes")
    if not isinstance(changes, list) or not isinstance(resource.get("address"), str):
        return False
    matches = [item for item in changes if isinstance(item, dict) and item.get("address") == resource["address"]]
    change = matches[0].get("change") if len(matches) == 1 else None
    return _is_created_or_metadata_only(change)


def _isolated_aurora_vpc_is_safe(
    document: dict[str, Any], vpc: dict[str, Any], subnets: list[dict[str, Any]], security: dict[str, Any], region: str,
) -> bool:
    values, vpc_address = vpc.get("values"), vpc.get("address")
    if not isinstance(values, dict) or not isinstance(vpc_address, str):
        return False
    try:
        network = ipaddress.ip_network(values.get("cidr_block"), strict=True)
    except (TypeError, ValueError):
        return False
    private_ranges = tuple(ipaddress.ip_network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
    if not _isolated_vpc_settings_are_safe(values, network, private_ranges):
        return False
    security_values = security.get("values")
    if (not isinstance(security_values, dict) or security_values.get("ingress") != []
            or security_values.get("egress") != [] or not _isolated_security_rules_are_known(document, security)):
        return False
    if not all(_exact_config_reference(document, item, "vpc_id", {vpc_address}) for item in (*subnets, security)):
        return False
    return _isolated_aurora_subnets_are_safe(subnets, network, region)


def _isolated_vpc_settings_are_safe(values: dict[str, Any], network: Any, private_ranges: tuple) -> bool:
    return (isinstance(network, ipaddress.IPv4Network)
            and any(network.subnet_of(cidr) for cidr in private_ranges)
            and values.get("enable_dns_support") is True and values.get("enable_dns_hostnames") is True
            and values.get("assign_generated_ipv6_cidr_block") is not True
            and all(values.get(key) in (None, "") for key in ("ipv6_cidr_block", "ipv6_ipam_pool_id"))
            # An existing VPC without IPv6 reads its netmask length back as 0.
            and (values.get("ipv6_netmask_length") in (None, "")
                 or (values.get("ipv6_netmask_length") == 0 and not isinstance(values.get("ipv6_netmask_length"), bool))))


def _isolated_aurora_subnets_are_safe(subnets: list[dict[str, Any]], network: Any, region: str) -> bool:
    networks = []
    zones = []
    for subnet in subnets:
        values = subnet.get("values")
        if not isinstance(values, dict):
            return False
        try:
            cidr = ipaddress.ip_network(values.get("cidr_block"), strict=True)
        except (TypeError, ValueError):
            return False
        zone = values.get("availability_zone")
        if (not isinstance(cidr, ipaddress.IPv4Network) or not cidr.subnet_of(network)
                or values.get("map_public_ip_on_launch") is not False
                or values.get("assign_ipv6_address_on_creation") is True
                or values.get("ipv6_cidr_block") not in (None, "")
                or not isinstance(zone, str) or not re.fullmatch(re.escape(region) + r"[a-z]", zone)):
            return False
        networks.append(cidr)
        zones.append(zone)
    return len(set(zones)) == 2 and not networks[0].overlaps(networks[1])


def _exact_config_reference(
    document: dict[str, Any], item: dict[str, Any], field: str, target_addresses: set[str], output: str = "id",
) -> bool:
    configured = _configured_resources(document).get(item.get("address"))
    expressions = configured.get("expressions") if isinstance(configured, dict) else None
    expression = expressions.get(field) if isinstance(expressions, dict) else None
    expected = set().union(*(_expected_reference_traversal(address, output) for address in target_addresses))
    return set(_expression_references(expression)) == expected


def _isolated_aurora_bindings_are_safe(
    document: dict[str, Any], subnets: list[dict[str, Any]], security: dict[str, Any],
    group: dict[str, Any], cluster: dict[str, Any],
) -> bool:
    addresses = {item.get("address") for item in subnets}
    sg_address, group_address = security.get("address"), group.get("address")
    if not all(isinstance(address, str) for address in (*addresses, sg_address, group_address)):
        return False
    return (_exact_config_reference(document, group, "subnet_ids", addresses)
            and _exact_config_reference(document, cluster, "vpc_security_group_ids", {sg_address})
            and _exact_config_reference(document, cluster, "db_subnet_group_name", {group_address}, "name"))


def _isolated_security_rules_are_known(document: dict[str, Any], security: dict[str, Any]) -> bool:
    changes = document.get("resource_changes")
    matches = [item for item in changes if isinstance(item, dict) and item.get("address") == security.get("address")] if isinstance(changes, list) else []
    change = matches[0].get("change") if len(matches) == 1 else None
    after = change.get("after") if isinstance(change, dict) else None
    unknown = change.get("after_unknown") if isinstance(change, dict) else None
    return (isinstance(after, dict) and after.get("ingress") == [] and after.get("egress") == []
            and isinstance(unknown, dict) and _valid_unknown_tree(unknown)
            and not _path_contains_unknown(unknown, ("ingress",))
            and not _path_contains_unknown(unknown, ("egress",)))


def _vpc_resource_shape_is_invalid(
    findings: list[PlanPolicyFinding],
    *,
    associations: list[dict[str, Any]],
    by_type: dict[str, list[dict[str, Any]]],
    route_resource_types: set[str],
    subnets: list[dict[str, Any]],
) -> bool:
    required_counts = {
        "aws_vpc": (1, 1),
        "aws_internet_gateway": (1, 1),
        "aws_route_table": (2, 2),
        "aws_eip": (1, 1),
        "aws_nat_gateway": (1, 1),
    }
    invalid = False
    for kind, (minimum, maximum) in required_counts.items():
        count = len(by_type[kind])
        if not minimum <= count <= maximum:
            invalid = True
            _deny(
                findings,
                "vpc_supported_shape_incomplete",
                None,
                "The supported VPC plan requires one VPC, internet gateway, public/private route table, EIP, and NAT gateway.",
            )
            break
    if not 4 <= len(subnets) <= 6 or len(subnets) % 2:
        invalid = True
        _deny(
            findings,
            "vpc_subnet_count_unsupported",
            None,
            "The supported VPC plan requires two or three public and private subnet pairs.",
        )
    if len(associations) != len(subnets):
        invalid = True
        _deny(
            findings,
            "vpc_route_association_incomplete",
            None,
            "Every supported VPC subnet must have exactly one route-table association.",
        )
    if any(by_type[kind] for kind in route_resource_types):
        invalid = True
        _deny(
            findings,
            "vpc_route_resource_unsupported",
            None,
            "The supported VPC profile excludes separate routes, endpoints, peering, transit gateways, IPv6 egress, and secondary CIDR associations.",
        )
    return invalid


def _check_vpc_subnets(
    document: dict[str, Any],
    findings: list[PlanPolicyFinding],
    *,
    by_type: dict[str, list[dict[str, Any]]],
    subnets: list[dict[str, Any]],
    vpc_address: str,
    vpc_candidates: list[dict[str, Any]],
    vpc_network: ipaddress.IPv4Network | ipaddress.IPv6Network | None,
) -> None:
    for item in subnets + by_type["aws_internet_gateway"] + by_type["aws_route_table"]:
        values = item.get("values")
        address = item.get("address")
        if not isinstance(values, dict):
            _deny(findings, "vpc_values_unknown", address, "A required VPC topology value is unknown.")
            continue
        if not _vpc_references_only_targets(document, item, "vpc_id", vpc_candidates, {vpc_address}):
            _deny(
                findings,
                "vpc_resource_binding_invalid",
                address,
                "Every subnet, internet gateway, and route table must bind to the same planned VPC.",
            )
    subnet_networks: list[tuple[dict[str, Any], ipaddress.IPv4Network]] = []
    for subnet in subnets:
        values = subnet.get("values")
        address = subnet.get("address")
        if not isinstance(values, dict):
            continue
        try:
            subnet_network = ipaddress.ip_network(values.get("cidr_block"), strict=True)
        except (TypeError, ValueError):
            subnet_network = None
        if (
            not isinstance(subnet_network, ipaddress.IPv4Network)
            or not isinstance(vpc_network, ipaddress.IPv4Network)
            or not subnet_network.subnet_of(vpc_network)
            or values.get("map_public_ip_on_launch") is not False
            or values.get("assign_ipv6_address_on_creation") is True
            or not isinstance(values.get("availability_zone"), str)
        ):
            _deny(
                findings,
                "vpc_subnet_configuration_invalid",
                address,
                "Subnets must use known in-VPC IPv4 CIDRs, distinct reviewed availability zones, and no automatic public or IPv6 address assignment.",
            )
            continue
        if any(subnet_network.overlaps(previous) for _, previous in subnet_networks):
            _deny(
                findings,
                "vpc_subnet_cidr_overlap",
                address,
                "VPC subnet CIDRs must not overlap.",
            )
        subnet_networks.append((subnet, subnet_network))


def _classify_vpc_route_tables(
    document: dict[str, Any],
    findings: list[PlanPolicyFinding],
    *,
    by_type: dict[str, list[dict[str, Any]]],
    private_tables: list[dict[str, Any]],
    public_tables: list[dict[str, Any]],
    route_tables: list[dict[str, Any]],
) -> None:
    for table in route_tables:
        values = table.get("values")
        routes = values.get("route") if isinstance(values, dict) else None
        address = table.get("address")
        if not isinstance(routes, list) or len(routes) != 1 or not isinstance(routes[0], dict):
            _deny(
                findings,
                "vpc_route_shape_unsupported",
                address,
                "Each supported VPC route table must contain exactly one reviewed IPv4 default route.",
            )
            continue
        route = routes[0]
        destination = route.get("cidr_block")
        gateway_targets = [
            key for key in ("gateway_id", "nat_gateway_id") if route.get(key) not in (None, "")
        ]
        if destination != "0.0.0.0/0" or len(gateway_targets) > 1 or any(
            route.get(key) not in (None, "")
            for key in (
                "ipv6_cidr_block",
                "destination_prefix_list_id",
                "carrier_gateway_id",
                "local_gateway_id",
                "transit_gateway_id",
                "vpc_peering_connection_id",
                "egress_only_gateway_id",
                "instance_id",
                "network_interface_id",
                "core_network_arn",
                "vpc_endpoint_id",
            )
        ):
            _deny(
                findings,
                "vpc_route_shape_unsupported",
                address,
                "Only one IPv4 default route to the reviewed internet or NAT gateway is supported.",
            )
            continue
        if route.get("gateway_id") not in (None, ""):
            public_tables.append(table)
        elif route.get("nat_gateway_id") not in (None, ""):
            private_tables.append(table)
        else:
            # Gateway identifiers can be unknown in planned_values; use the
            # configuration reference to classify their exact planned target.
            refs = _vpc_attribute_references(document, address, "route")
            if any(_vpc_reference_matches(ref, by_type["aws_internet_gateway"][0]) for ref in refs):
                public_tables.append(table)
            elif any(_vpc_reference_matches(ref, by_type["aws_nat_gateway"][0]) for ref in refs):
                private_tables.append(table)
            else:
                _deny(findings, "vpc_route_target_unknown", address, "The VPC default route target is not bound to a supported same-plan gateway.")


def _check_vpc_gateway_bindings(
    document: dict[str, Any],
    findings: list[PlanPolicyFinding],
    *,
    eip: dict[str, Any],
    igw: dict[str, Any],
    nat: dict[str, Any],
    private_table: dict[str, Any],
    public_table: dict[str, Any],
    subnets: list[dict[str, Any]],
) -> None:
    if not _vpc_references_only_targets(document, public_table, "route", [igw], {igw.get("address")}):
        _deny(findings, "vpc_public_route_binding_invalid", public_table.get("address"), "The public default route must bind only to the planned internet gateway.")
    if not _vpc_references_only_targets(document, private_table, "route", [nat], {nat.get("address")}):
        _deny(findings, "vpc_private_route_binding_invalid", private_table.get("address"), "The private default route must bind only to the planned NAT gateway.")
    if not _vpc_references_only_targets(document, nat, "allocation_id", [eip], {eip.get("address")}):
        _deny(findings, "vpc_nat_address_binding_invalid", nat.get("address"), "The NAT gateway must use the planned VPC Elastic IP.")
    nat_values = nat.get("values")
    eip_values = eip.get("values")
    if (
        not isinstance(nat_values, dict)
        or nat_values.get("connectivity_type", "public") != "public"
        or not _vpc_references_only_targets(document, nat, "subnet_id", subnets, {
            item.get("address") for item in subnets
            if isinstance(item.get("values"), dict)
            and isinstance(item["values"].get("tags"), dict)
            and "kubernetes.io/role/elb" in item["values"]["tags"]
            and isinstance(item.get("address"), str)
        })
        or not isinstance(eip_values, dict)
        or eip_values.get("domain") != "vpc"
    ):
        _deny(
            findings,
            "vpc_nat_configuration_invalid",
            nat.get("address"),
            "The supported NAT gateway must be public, use a VPC Elastic IP, and attach to a same-plan public subnet.",
        )


def _check_vpc_subnet_associations(
    document: dict[str, Any],
    findings: list[PlanPolicyFinding],
    *,
    associations: list[dict[str, Any]],
    nat: dict[str, Any],
    private_addresses: set[str],
    private_table: dict[str, Any],
    public_addresses: set[str],
    public_table: dict[str, Any],
    subnet_by_address: dict[Any, dict[str, Any]],
    subnets: list[dict[str, Any]],
) -> None:
    for association in associations:
        values = association.get("values")
        address = association.get("address")
        if not isinstance(values, dict):
            continue
        subnet_refs = _vpc_attribute_references(document, address, "subnet_id")
        table_refs = _vpc_attribute_references(document, address, "route_table_id")
        subnet_targets = {
            item["address"] for item in subnets
            if isinstance(item.get("address"), str)
            and any(_vpc_reference_matches(ref, item) for ref in subnet_refs)
        }
        # for_each association instances in modules/vpc use the same index as
        # their corresponding subnet. Configuration references identify the
        # public/private collection; the instance key binds this association
        # to one member of that collection.
        expected_subnet_address = None
        if isinstance(address, str) and "aws_route_table_association.public[" in address:
            expected_subnet_address = address.replace(
                "aws_route_table_association.public[", "aws_subnet.public[", 1
            )
        elif isinstance(address, str) and "aws_route_table_association.private[" in address:
            expected_subnet_address = address.replace(
                "aws_route_table_association.private[", "aws_subnet.private[", 1
            )
        if expected_subnet_address is not None and expected_subnet_address in subnet_targets:
            subnet_targets = {expected_subnet_address}
        elif expected_subnet_address is not None:
            subnet_targets = set()
        if len(subnet_targets) != 1:
            _deny(findings, "vpc_route_association_binding_invalid", address, "Each route-table association must bind exactly one planned subnet.")
            continue
        subnet_address = next(iter(subnet_targets))
        if subnet_address not in subnet_by_address or subnet_address in public_addresses | private_addresses:
            _deny(findings, "vpc_route_association_duplicate", address, "A VPC subnet may have only one explicit route-table association.")
            continue
        public_target = any(_vpc_reference_matches(ref, public_table) for ref in table_refs)
        private_target = any(_vpc_reference_matches(ref, private_table) for ref in table_refs)
        if public_target == private_target:
            _deny(findings, "vpc_route_association_binding_invalid", address, "Each subnet association must bind to exactly one supported route table.")
            continue
        subnet_values = subnet_by_address[subnet_address].get("values", {})
        tags = subnet_values.get("tags") if isinstance(subnet_values, dict) else None
        tagged_public = isinstance(tags, dict) and "kubernetes.io/role/elb" in tags
        tagged_private = isinstance(tags, dict) and "kubernetes.io/role/internal-elb" in tags
        # The module's public/private role tags are its stable classification
        # signal; require them to agree with the route table.
        if public_target:
            public_addresses.add(subnet_address)
            if not tagged_public or tagged_private:
                _deny(findings, "vpc_subnet_classification_invalid", subnet_address, "Public subnets must carry only the reviewed public load-balancer role tag.")
        else:
            private_addresses.add(subnet_address)
            if not tagged_private or tagged_public:
                _deny(findings, "vpc_subnet_classification_invalid", subnet_address, "Private subnets must carry only the reviewed internal load-balancer role tag.")
    if (
        len(public_addresses) != len(subnets) // 2
        or len(private_addresses) != len(subnets) // 2
        or public_addresses | private_addresses != set(subnet_by_address)
    ):
        _deny(findings, "vpc_route_association_incomplete", None, "All VPC subnets must be classified exactly once as public or private.")
    public_azs = {
        subnet_by_address[address].get("values", {}).get("availability_zone")
        for address in public_addresses
    }
    private_azs = {
        subnet_by_address[address].get("values", {}).get("availability_zone")
        for address in private_addresses
    }
    if len(public_azs) != len(public_addresses) or public_azs != private_azs:
        _deny(findings, "vpc_availability_zone_pairing_invalid", None, "Each public subnet must pair with one private subnet in the same distinct availability zone set.")
    if public_addresses and not any(
        _vpc_reference_matches(ref, subnet_by_address[address])
        for ref in _vpc_attribute_references(document, nat.get("address"), "subnet_id")
        for address in public_addresses
    ):
        _deny(findings, "vpc_nat_subnet_not_public", nat.get("address"), "The NAT gateway must attach to a subnet associated with the public route table.")


def _check_vpc_endpoints(
    document: dict[str, Any],
    resources: tuple[dict[str, Any], ...],
    findings: list[PlanPolicyFinding],
    expected_region: str,
    *,
    endpoints: list[dict[str, Any]],
    private_addresses: set[str],
    private_table: dict[str, Any],
    route_tables: list[dict[str, Any]],
    subnet_by_address: dict[Any, dict[str, Any]],
    subnets: list[dict[str, Any]],
    vpc_address: str,
    vpc_candidates: list[dict[str, Any]],
) -> None:
    if endpoints:
        configured = _configured_resources(document)

        def nested_references(address: Any, path: tuple[str, ...]) -> tuple[str, ...]:
            item = configured.get(address) if isinstance(address, str) else None
            current: list[Any] = [item.get("expressions") if isinstance(item, dict) else None]
            for part in path:
                next_values: list[Any] = []
                for value in current:
                    if isinstance(value, dict) and part in value:
                        next_values.append(value[part])
                    elif isinstance(value, list):
                        next_values.extend(
                            child[part] for child in value
                            if isinstance(child, dict) and part in child
                        )
                current = next_values
            return tuple(
                reference
                for expression in current
                for reference in _expression_references(expression)
            )

        security_groups = [item for item in resources if item.get("type") == "aws_security_group"]
        batch_environments = [
            item for item in resources
            if item.get("type") == "aws_batch_compute_environment"
        ]

        def endpoint_bound_targets(
            address: Any,
            attribute: str,
            candidates: list[dict[str, Any]],
            nested_path: tuple[str, ...] | None = None,
        ) -> set[str]:
            refs = (
                nested_references(address, nested_path)
                if nested_path is not None
                else _vpc_attribute_references(document, address, attribute)
            )
            matched = {
                candidate["address"]
                for candidate in candidates
                if isinstance(candidate.get("address"), str)
                and any(_vpc_reference_matches(ref, candidate) for ref in refs)
            }
            configured_item = configured.get(address) if isinstance(address, str) else None
            planned = next(
                (item for item in resources if item.get("address") == address), None
            )
            values = planned.get("values") if isinstance(planned, dict) else None
            identifiers = values.get(attribute) if isinstance(values, dict) else None
            identifiers = identifiers if isinstance(identifiers, list) else [identifiers]
            if isinstance(configured_item, dict) and isinstance(values, dict):
                for candidate in candidates:
                    candidate_values = candidate.get("values")
                    candidate_id = candidate_values.get("id") if isinstance(candidate_values, dict) else None
                    if isinstance(candidate_id, str) and candidate_id in identifiers:
                        matched.add(candidate["address"])
            return matched

        for endpoint in endpoints:
            address = endpoint.get("address")
            values = endpoint.get("values")
            if not isinstance(address, str) or not isinstance(values, dict):
                _deny(findings, "vpc_endpoint_values_unknown", address, "Required VPC endpoint settings are unknown.")
                continue
            endpoint_type = values.get("vpc_endpoint_type")
            service_name = values.get("service_name")
            service_suffix = (
                service_name.removeprefix(f"com.amazonaws.{expected_region}.")
                if isinstance(service_name, str)
                else None
            )
            if not _vpc_references_only_targets(document, endpoint, "vpc_id", vpc_candidates, {vpc_address}):
                _deny(findings, "vpc_endpoint_vpc_binding_invalid", address, "A VPC endpoint must bind to the same planned VPC.")
            if values.get("policy") not in (None, ""):
                _deny(findings, "vpc_endpoint_policy_unsupported", address, "Custom VPC endpoint policies require separate deterministic review.")
            if endpoint_type == "Interface":
                if service_suffix not in {"ecr.api", "ecr.dkr", "logs"}:
                    _deny(findings, "vpc_interface_endpoint_unsupported", address, "Only same-region ECR API, ECR Docker, and CloudWatch Logs interface endpoints are supported.")
                if (
                    values.get("private_dns_enabled") is not True
                    or values.get("ip_address_type") != "ipv4"
                    or values.get("dns_options") not in (None, [], [{}])
                    or not isinstance(values.get("subnet_ids"), list)
                    or not values.get("subnet_ids")
                ):
                    _deny(findings, "vpc_interface_endpoint_configuration_invalid", address, "Interface endpoints require private DNS, IPv4, known private subnet IDs, and default DNS options.")
                endpoint_subnet_ids = values.get("subnet_ids")
                endpoint_subnet_ids = endpoint_subnet_ids if isinstance(endpoint_subnet_ids, list) else []
                selected_subnets = endpoint_bound_targets(address, "subnet_ids", subnets)
                if (
                    not _vpc_references_only_targets(document, endpoint, "subnet_ids", subnets, selected_subnets)
                    or not selected_subnets
                    or not selected_subnets.issubset(private_addresses)
                    or len(selected_subnets) != len(endpoint_subnet_ids)
                    or len({subnet_by_address[item].get("values", {}).get("availability_zone") for item in selected_subnets}) != len(selected_subnets)
                ):
                    _deny(findings, "vpc_interface_endpoint_subnet_binding_invalid", address, "Interface endpoint ENIs must bind to one known same-plan private subnet per distinct Availability Zone.")

                endpoint_groups = endpoint_bound_targets(address, "security_group_ids", security_groups)
                if (
                    not isinstance(values.get("security_group_ids"), list)
                    or not values.get("security_group_ids")
                    or len(endpoint_groups) != len(values.get("security_group_ids", []))
                    or not _vpc_references_only_targets(document, endpoint, "security_group_ids", security_groups, endpoint_groups)
                ):
                    _deny(findings, "vpc_interface_endpoint_security_group_binding_invalid", address, "Interface endpoints must bind only known same-plan security groups.")
                    continue
                batch_sources: set[str] = set()
                for environment in batch_environments:
                    batch_sources.update(endpoint_bound_targets(
                        environment.get("address"), "security_group_ids", security_groups,
                        ("compute_resources", "security_group_ids"),
                    ))
                batch_sources = {
                    group_address
                    for group_address in batch_sources
                    for group in security_groups
                    if group.get("address") == group_address
                    and _vpc_references_only_targets(document, group, "vpc_id", vpc_candidates, {vpc_address})
                }
                for rule in resources:
                    if rule.get("type") not in {
                        "aws_vpc_security_group_ingress_rule",
                        "aws_vpc_security_group_egress_rule",
                        "aws_security_group_rule",
                    }:
                        continue
                    if not endpoint_bound_targets(
                        rule.get("address"), "security_group_id", security_groups
                    ):
                        _deny(
                            findings,
                            "vpc_interface_endpoint_rule_binding_unknown",
                            address,
                            "Every security-group rule in an interface-endpoint plan must bind to a known same-plan security group.",
                        )
                        break
                valid_endpoint_groups: set[str] = set()
                for group in security_groups:
                    group_address = group.get("address")
                    group_values = group.get("values")
                    if group_address not in endpoint_groups or not isinstance(group_values, dict):
                        continue
                    if (
                        not _vpc_references_only_targets(document, group, "vpc_id", vpc_candidates, {vpc_address})
                        or group_values.get("ingress") != []
                        or group_values.get("egress") != []
                    ):
                        continue
                    matching_rules = []
                    unsafe_rules = False
                    for rule in resources:
                        kind = rule.get("type")
                        if kind not in {"aws_vpc_security_group_ingress_rule", "aws_security_group_rule"}:
                            continue
                        rule_address = rule.get("address")
                        if group_address not in endpoint_bound_targets(rule_address, "security_group_id", security_groups):
                            continue
                        rule_values = rule.get("values")
                        if kind == "aws_security_group_rule":
                            # The legacy combined rule resource is not admitted
                            # for endpoint groups because it can mix broad
                            # ingress/egress settings in one planned object.
                            unsafe_rules = True
                            continue
                        matching_rules.append(rule)
                        if (
                            not isinstance(rule_values, dict)
                            or rule_values.get("ip_protocol") != "tcp"
                            or rule_values.get("from_port") != 443
                            or rule_values.get("to_port") != 443
                            or any(rule_values.get(key) not in (None, "") for key in ("cidr_ipv4", "cidr_ipv6", "prefix_list_id"))
                        ):
                            unsafe_rules = True
                            continue
                        sources = endpoint_bound_targets(rule_address, "referenced_security_group_id", security_groups)
                        if not sources or not sources.issubset(batch_sources):
                            unsafe_rules = True
                    has_egress_rule = any(
                        rule.get("type") in {"aws_vpc_security_group_egress_rule", "aws_security_group_rule"}
                        and group_address in endpoint_bound_targets(rule.get("address"), "security_group_id", security_groups)
                        for rule in resources
                    )
                    if matching_rules and not unsafe_rules and not has_egress_rule:
                        valid_endpoint_groups.add(group_address)
                if not endpoint_groups.issubset(valid_endpoint_groups) or len(batch_environments) != 1:
                    _deny(findings, "vpc_interface_endpoint_ingress_invalid", address, "Endpoint security groups must allow only TCP/443 from a same-plan AWS Batch workload security group, with no unrestricted egress rules.")
            elif endpoint_type == "Gateway":
                if (
                    service_suffix not in {"s3", "dynamodb"}
                    or values.get("ip_address_type") != "ipv4"
                    or values.get("private_dns_enabled") not in (None, False)
                    or values.get("subnet_ids") not in (None, [])
                    or values.get("security_group_ids") not in (None, [])
                    or not isinstance(values.get("route_table_ids"), list)
                    or not values.get("route_table_ids")
                ):
                    _deny(findings, "vpc_gateway_endpoint_configuration_invalid", address, "Gateway endpoints support only same-region S3 or DynamoDB with IPv4, private route-table associations, and no interface-only settings.")
                endpoint_route_table_ids = values.get("route_table_ids")
                endpoint_route_table_ids = endpoint_route_table_ids if isinstance(endpoint_route_table_ids, list) else []
                selected_tables = endpoint_bound_targets(address, "route_table_ids", route_tables)
                if (
                    not _vpc_references_only_targets(document, endpoint, "route_table_ids", route_tables, selected_tables)
                    or not selected_tables
                    or selected_tables != {private_table.get("address")}
                    or len(selected_tables) != len(endpoint_route_table_ids)
                ):
                    _deny(findings, "vpc_gateway_endpoint_route_table_binding_invalid", address, "Gateway endpoints must bind only to the planned private NAT route table.")
            else:
                _deny(findings, "vpc_endpoint_type_unsupported", address, "Only the specifically bounded interface and gateway endpoint types are supported.")


def _check_network(resources: tuple[dict[str, Any], ...], findings: list[PlanPolicyFinding]) -> None:
    for item in resources:
        kind = item.get("type")
        values = item.get("values", {})
        if not isinstance(values, dict):
            continue
        address = item.get("address")
        rules = values.get("ingress", []) if kind == "aws_security_group" else [values]
        if kind not in {"aws_security_group", "aws_security_group_rule", "aws_vpc_security_group_ingress_rule"}:
            continue
        if not isinstance(rules, list):
            _deny(findings, "security_group_ingress_unknown", address, "The plan does not make inbound network access clear.")
            continue
        for rule in rules:
            if not isinstance(rule, dict):
                _deny(findings, "security_group_ingress_unknown", address, "The plan does not make inbound network access clear.")
                continue
            if _source_is_unknown(rule):
                _deny(findings, "security_group_ingress_unknown", address, "The plan does not make inbound network access clear.")
                continue
            if not _is_public_source(rule):
                continue
            protocol = str(rule.get("ip_protocol", rule.get("protocol", "")))
            low = _integer(rule.get("from_port"))
            high = _integer(rule.get("to_port"))
            if protocol == "-1" or low is None or high is None:
                _deny(findings, "public_all_ports", address, "The plan exposes all inbound ports to the internet.")
                continue
            if any(low <= port <= high for port in RISKY_PUBLIC_PORTS):
                _deny(
                    findings,
                    "public_sensitive_port",
                    address,
                    "The plan exposes an administrative or data port to the internet.",
                )
            elif low <= 80 <= high or low <= 443 <= high:
                _review(
                    findings,
                    "public_web_ingress_review",
                    address,
                    "The plan exposes web traffic to the internet. Confirm that the service is intended to be public.",
                )
            else:
                _review(
                    findings,
                    "public_ingress_review",
                    address,
                    "The plan exposes a network port to the internet. Confirm that the access is required.",
                )

    _check_network_acls(resources, findings)


def _check_network_acls(
    resources: tuple[dict[str, Any], ...], findings: list[PlanPolicyFinding]
) -> None:
    for item in resources:
        kind = item.get("type")
        values = item.get("values")
        address = item.get("address")
        if not isinstance(values, dict):
            if kind in {"aws_network_acl", "aws_default_network_acl", "aws_network_acl_rule"}:
                _deny(
                    findings,
                    "network_acl_ingress_unknown",
                    address,
                    "The plan does not make network ACL inbound access clear.",
                )
            continue

        if kind in {"aws_network_acl", "aws_default_network_acl"}:
            rules = values.get("ingress", [])
            if not isinstance(rules, list):
                _deny(
                    findings,
                    "network_acl_ingress_unknown",
                    address,
                    "The plan does not make network ACL inbound access clear.",
                )
                continue
            for rule in rules:
                if not isinstance(rule, dict):
                    _deny(
                        findings,
                        "network_acl_ingress_unknown",
                        address,
                        "The plan does not make network ACL inbound access clear.",
                    )
                    continue
                _check_network_acl_ingress(rule, address, findings)
        elif kind == "aws_network_acl_rule":
            egress = values.get("egress")
            if not isinstance(egress, bool):
                _deny(
                    findings,
                    "network_acl_ingress_unknown",
                    address,
                    "The plan does not make network ACL direction clear.",
                )
            elif not egress:
                _check_network_acl_ingress(values, address, findings)


def _check_network_acl_ingress(
    rule: dict[str, Any], address: Any, findings: list[PlanPolicyFinding]
) -> None:
    action = rule.get("rule_action")
    if action == "deny":
        return
    if action != "allow":
        _deny(
            findings,
            "network_acl_ingress_unknown",
            address,
            "The plan does not make network ACL rule behavior clear.",
        )
        return
    if _network_acl_source_is_unknown(rule):
        _deny(
            findings,
            "network_acl_ingress_unknown",
            address,
            "The plan does not make network ACL inbound access clear.",
        )
        return
    source = {
        "cidr_blocks": [rule["cidr_block"]] if rule.get("cidr_block") else [],
        "ipv6_cidr_blocks": [rule["ipv6_cidr_block"]] if rule.get("ipv6_cidr_block") else [],
    }
    if not _is_public_source(source):
        return

    protocol = rule.get("protocol")
    if isinstance(protocol, int) and not isinstance(protocol, bool):
        protocol = str(protocol)
    if not isinstance(protocol, str) or not protocol:
        _deny(
            findings,
            "network_acl_ingress_unknown",
            address,
            "The plan does not make network ACL protocol exposure clear.",
        )
        return
    if protocol == "-1":
        _deny(
            findings,
            "network_acl_public_all_protocols_denied",
            address,
            "The plan allows all inbound network protocols from a public address range.",
        )
        return

    low, high = _network_acl_ports(rule)
    if protocol in {"6", "17", "tcp", "udp"}:
        if low is None or high is None or low > high:
            _deny(
                findings,
                "network_acl_ingress_unknown",
                address,
                "The plan does not make public TCP or UDP ports clear.",
            )
            return
        if any(low <= port <= high for port in RISKY_PUBLIC_PORTS):
            _deny(
                findings,
                "network_acl_public_sensitive_port_denied",
                address,
                "The plan exposes an administrative or data port through a public network ACL.",
            )
            return
        if low <= 80 <= high or low <= 443 <= high:
            _review(
                findings,
                "network_acl_public_web_ingress_review",
                address,
                "The plan allows public web traffic through a network ACL. Confirm that the service is intended to be public.",
            )
        else:
            _review(
                findings,
                "network_acl_public_ingress_review",
                address,
                "The plan allows public traffic through a network ACL. Confirm that the access is required.",
            )
        return

    _review(
        findings,
        "network_acl_public_ingress_review",
        address,
        "The plan allows a non-TCP/UDP protocol from a public address range. Confirm that the access is required.",
    )


def _network_acl_source_is_unknown(rule: dict[str, Any]) -> bool:
    keys = ("cidr_block", "ipv6_cidr_block")
    present = [key for key in keys if key in rule]
    if not present:
        return True
    found = False
    for key in present:
        value = rule[key]
        if value is None:
            continue
        if value == "":
            continue
        if not isinstance(value, str):
            return True
        try:
            ipaddress.ip_network(value, strict=False)
        except ValueError:
            return True
        found = True
    return not found


def _network_acl_ports(rule: dict[str, Any]) -> tuple[int | None, int | None]:
    port_range = rule.get("port_range")
    if port_range is not None:
        if not isinstance(port_range, dict):
            return None, None
        return _integer(port_range.get("from")), _integer(port_range.get("to"))
    return _integer(rule.get("from_port")), _integer(rule.get("to_port"))


def _check_databases(
    document: dict[str, Any], resources: tuple[dict[str, Any], ...], findings: list[PlanPolicyFinding],
) -> None:
    public_database_types = {
        "aws_db_instance",
        "aws_rds_cluster",
        "aws_rds_cluster_instance",
        "aws_redshift_cluster",
        "aws_dms_replication_instance",
    }
    encrypted_database_types = {"aws_db_instance", "aws_rds_cluster"}
    for item in resources:
        kind = item.get("type")
        if kind not in public_database_types:
            continue
        values = item.get("values", {})
        if not isinstance(values, dict):
            _deny(findings, "database_settings_unknown", item.get("address"), "Database security settings are not known.")
            continue
        address = item.get("address")
        if not _database_public_access_is_safe(document, resources, item, values):
            _deny(findings, "database_publicly_accessible", address, "The plan makes a database reachable from the public internet.")
        if kind in encrypted_database_types and values.get("storage_encrypted") is not True:
            _deny(findings, "database_encryption_required", address, "The plan does not confirm encryption at rest for this database.")
        if kind == "aws_db_instance":
            retention = values.get("backup_retention_period")
            if not isinstance(retention, int) or isinstance(retention, bool) or not 0 <= retention <= 35:
                _deny(
                    findings,
                    "database_backup_retention_invalid",
                    address,
                    "The plan does not confirm a valid RDS backup retention period.",
                )
            elif retention == 0:
                _review(
                    findings,
                    "database_backup_retention_disabled",
                    address,
                    "Automated backups and point-in-time recovery are disabled for this database. Confirm that this data-retention choice is intended.",
                )
        if kind == "aws_rds_cluster":
            retention = values.get("backup_retention_period")
            if not isinstance(retention, int) or isinstance(retention, bool) or not 1 <= retention <= 35:
                _deny(
                    findings,
                    "database_backup_retention_invalid",
                    address,
                    "The plan does not confirm a valid RDS cluster backup retention period.",
                )
        if kind == "aws_redshift_cluster" and values.get("encrypted") is not True:
            _deny(findings, "database_encryption_required", address, "The plan does not confirm encryption at rest for this database.")


def _database_public_access_is_safe(
    document: dict[str, Any], resources: tuple[dict[str, Any], ...],
    item: dict[str, Any], values: dict[str, Any],
) -> bool:
    public = values.get("publicly_accessible")
    if public is False:
        return True
    return (item.get("type") == "aws_rds_cluster" and public is None
            and _new_aurora_cluster_instances_are_private(document, resources, item))


def _new_private_aurora_cluster(document: dict[str, Any], address: Any) -> bool:
    planned = ((document.get("planned_values") or {}).get("root_module") or {}).get("resources") or []
    resources = tuple(item for item in planned if isinstance(item, dict))
    cluster = next((item for item in resources if item.get("address") == address), None)
    values = cluster.get("values") if isinstance(cluster, dict) else None
    return (isinstance(values, dict) and str(values.get("engine") or "").startswith("aurora-")
            and _new_aurora_cluster_instances_are_private(document, resources, cluster))


def _new_aurora_cluster_instances_are_private(
    document: dict[str, Any], resources: tuple[dict[str, Any], ...], cluster: dict[str, Any],
) -> bool:
    """A newly created Aurora cluster has no public flag; check each planned instance."""
    address = cluster.get("address")
    changes = document.get("resource_changes")
    if not isinstance(address, str) or not isinstance(changes, list):
        return False
    matching = [item for item in changes if isinstance(item, dict) and item.get("address") == address]
    if len(matching) != 1 or not isinstance(matching[0].get("change"), dict):
        return False
    if not _is_created_or_metadata_only(matching[0]["change"]):
        return False
    configured = _configured_resources(document)
    instances = []
    for item in resources:
        if item.get("type") != "aws_rds_cluster_instance":
            continue
        configured_instance = configured.get(item.get("address"))
        expressions = configured_instance.get("expressions") if isinstance(configured_instance, dict) else None
        expression = expressions.get("cluster_identifier") if isinstance(expressions, dict) else None
        references = set(_expression_references(expression))
        if references == _expected_reference_traversal(address, "id"):
            instances.append(item)
    return bool(instances) and all(_planned_private_aurora_instance(item, changes) for item in instances)


def _planned_private_aurora_instance(instance: dict[str, Any], changes: list[Any]) -> bool:
    values = instance.get("values")
    matching = [item for item in changes if isinstance(item, dict) and item.get("address") == instance.get("address")]
    change = matching[0].get("change") if len(matching) == 1 else None
    after = change.get("after") if isinstance(change, dict) else None
    unknown = change.get("after_unknown") if isinstance(change, dict) else None
    return (isinstance(values, dict) and values.get("publicly_accessible") is False
            and _is_created_or_metadata_only(change)
            and isinstance(after, dict) and after.get("publicly_accessible") is False
            and isinstance(unknown, dict) and _valid_unknown_tree(unknown)
            and not _path_contains_unknown(unknown, ("publicly_accessible",)))


def _check_rds_final_snapshot_changes(
    document: dict[str, Any], findings: list[PlanPolicyFinding]
) -> None:
    changes = document.get("resource_changes")
    if not isinstance(changes, list):
        raise GeneratedPlanPolicyError("resource changes are malformed")
    for item in changes:
        if not isinstance(item, dict) or item.get("type") not in {"aws_db_instance", "aws_rds_cluster"}:
            continue
        change_value = item.get("change")
        if not isinstance(change_value, dict):
            raise GeneratedPlanPolicyError("resource change is malformed")
        actions = change_value.get("actions")
        if not isinstance(actions, list) or not all(isinstance(action, str) for action in actions):
            raise GeneratedPlanPolicyError("resource change actions are malformed")
        # Terraform represents replacement as delete + create.
        if "delete" not in actions:
            continue
        before = change_value.get("before")
        address = item.get("address")
        if not isinstance(before, dict) or not isinstance(before.get("skip_final_snapshot"), bool):
            _deny(
                findings,
                "rds_final_snapshot_setting_unknown",
                address,
                "DavDeploy could not verify whether this database change preserves a final snapshot.",
            )
            continue
        if before["skip_final_snapshot"]:
            _review(
                findings,
                "rds_final_snapshot_skipped",
                address,
                "This database will be removed or replaced without a final snapshot. Confirm that the data can be discarded.",
            )
        elif not isinstance(before.get("final_snapshot_identifier"), str) or not before["final_snapshot_identifier"].strip():
            _deny(
                findings,
                "rds_final_snapshot_identifier_missing",
                address,
                "A final snapshot is required for this database change, but its identifier is missing.",
            )


def _check_ebs_volumes(
    resources: tuple[dict[str, Any], ...], findings: list[PlanPolicyFinding]
) -> None:
    for item in resources:
        if item.get("type") != "aws_ebs_volume":
            continue
        values = item.get("values")
        if not isinstance(values, dict) or values.get("encrypted") is not True:
            _deny(
                findings,
                "ebs_encryption_required",
                item.get("address"),
                "EBS volumes must have encryption enabled.",
            )


def _check_eks_cluster(
    document: dict[str, Any],
    resources: tuple[dict[str, Any], ...],
    findings: list[PlanPolicyFinding],
) -> None:
    """Bound the repository's private EKS cluster and managed node group."""
    by_type = {
        kind: [item for item in resources if item.get("type") == kind]
        for kind in ("aws_eks_cluster", "aws_eks_node_group")
    }
    if not any(by_type.values()):
        return
    if any(len(items) != 1 for items in by_type.values()):
        _deny(
            findings,
            "eks_supported_shape_incomplete",
            None,
            "The supported EKS shape requires exactly one cluster and one managed node group.",
        )
        return

    changes = document.get("resource_changes")
    if not isinstance(changes, list):
        _deny(
            findings,
            "eks_change_metadata_invalid",
            None,
            "DavDeploy could not verify EKS plan metadata.",
        )
        return
    changes_by_address = {
        item.get("address"): item.get("change")
        for item in changes
        if isinstance(item, dict) and isinstance(item.get("address"), str)
    }

    def known_values(item: dict[str, Any], paths: tuple[tuple[str, ...], ...]):
        address = item.get("address")
        values = item.get("values")
        change_value = changes_by_address.get(address)
        unknown = change_value.get("after_unknown") if isinstance(change_value, dict) else None
        if (
            not isinstance(address, str)
            or not isinstance(values, dict)
            or not isinstance(unknown, dict)
            or not _valid_unknown_tree(unknown)
            or any(_path_contains_unknown(unknown, path) for path in paths)
        ):
            _deny(
                findings,
                "eks_plan_value_unknown",
                address,
                "A required EKS safety setting is missing or unknown in this plan.",
            )
            return address, None
        return address, values

    configured = _configured_resources(document)

    def references_for(address: Any, attribute: str) -> list[str] | None:
        item = configured.get(address) if isinstance(address, str) else None
        expressions = item.get("expressions") if isinstance(item, dict) else None
        expression = expressions.get(attribute) if isinstance(expressions, dict) else None
        pending: list[Any] = [expression]
        references: list[str] = []
        visited = 0
        while pending:
            visited += 1
            if visited > 10_000:
                return None
            current = pending.pop()
            if isinstance(current, dict):
                raw_references = current.get("references")
                if isinstance(raw_references, list):
                    references.extend(
                        value for value in raw_references if isinstance(value, str)
                    )
                pending.extend(
                    value for key, value in current.items() if key != "references"
                )
            elif isinstance(current, list):
                pending.extend(current)
        return references

    def has_one_same_plan_reference(
        address: Any, attribute: str, resource_type: str
    ) -> bool:
        references = references_for(address, attribute)
        candidates = [
            item
            for item in resources
            if item.get("type") == resource_type
            and isinstance(item.get("address"), str)
            and references
            and any(
                _reference_targets_resource(reference, item["address"], resource_type)
                for reference in references
            )
        ]
        matched_addresses = {item["address"] for item in candidates}
        every_reference_is_planned = bool(references) and all(
            any(
                _reference_targets_resource(reference, item["address"], resource_type)
                for item in candidates
            )
            for reference in references
        )
        return len(matched_addresses) == 1 and every_reference_is_planned

    cluster = by_type["aws_eks_cluster"][0]
    cluster_address, cluster_values = known_values(
        cluster,
        (
            ("name",),
            ("version",),
            ("enabled_cluster_log_types",),
            ("vpc_config", "subnet_ids"),
            ("vpc_config", "endpoint_public_access"),
            ("vpc_config", "endpoint_private_access"),
        ),
    )
    cluster_name = None
    cluster_subnets: list[str] = []
    if cluster_values is not None:
        cluster_name = cluster_values.get("name")
        version = cluster_values.get("version")
        version_match = re.fullmatch(r"1\.(\d{2})", version) if isinstance(version, str) else None
        # As of 2026-11-25, Kubernetes 1.36 is a current EKS standard-support
        # version with a longer runway than the oldest supported minors. Keep
        # this threshold synchronized with AWS lifecycle data.
        if version_match is None or int(version_match.group(1)) < 36:
            _deny(
                findings,
                "eks_kubernetes_version_out_of_support_window",
                cluster_address,
                "The EKS Kubernetes version is malformed or below the current supported-version floor.",
            )
        required_logs = {"api", "audit", "authenticator"}
        enabled_logs = cluster_values.get("enabled_cluster_log_types")
        if (
            not isinstance(enabled_logs, list)
            or any(not isinstance(value, str) for value in enabled_logs)
            or not required_logs.issubset(set(enabled_logs))
            or len(enabled_logs) != len(set(enabled_logs))
            or not set(enabled_logs).issubset(
                {"api", "audit", "authenticator", "controllerManager", "scheduler"}
            )
        ):
            _deny(
                findings,
                "eks_control_plane_logging_incomplete",
                cluster_address,
                "EKS must enable API, audit, and authenticator logs using supported log types.",
            )

        vpc_config = cluster_values.get("vpc_config")
        if isinstance(vpc_config, dict):
            vpc_config = [vpc_config]
        if not isinstance(vpc_config, list) or len(vpc_config) != 1 or not isinstance(
            vpc_config[0], dict
        ):
            _deny(
                findings,
                "eks_vpc_configuration_invalid",
                cluster_address,
                "The supported EKS cluster requires one known VPC configuration block.",
            )
        else:
            vpc = vpc_config[0]
            if vpc.get("endpoint_public_access") is not False or vpc.get(
                "endpoint_private_access"
            ) is not True:
                _deny(
                    findings,
                    "eks_public_endpoint_denied",
                    cluster_address,
                    "The supported EKS API endpoint must be private-only.",
                )
            subnets = vpc.get("subnet_ids")
            if (
                not isinstance(subnets, list)
                or len(subnets) < 2
                or any(
                    not isinstance(subnet, str)
                    or not re.fullmatch(r"subnet-[0-9a-fA-F]+", subnet)
                    for subnet in subnets
                )
                or len(subnets) != len(set(subnets))
            ):
                _deny(
                    findings,
                    "eks_subnet_set_invalid",
                    cluster_address,
                    "EKS requires at least two distinct known subnet IDs in this supported shape.",
                )
            else:
                cluster_subnets = subnets

        if not has_one_same_plan_reference(cluster_address, "role_arn", "aws_iam_role"):
            _deny(
                findings,
                "eks_cluster_role_unbound",
                cluster_address,
                "The EKS control plane must reference exactly one IAM role created in this plan.",
            )

    node_group = by_type["aws_eks_node_group"][0]
    node_address, node_values = known_values(
        node_group,
        (
            ("cluster_name",),
            ("node_role_arn",),
            ("subnet_ids",),
            ("instance_types",),
            ("capacity_type",),
            ("scaling_config", "min_size"),
            ("scaling_config", "desired_size"),
            ("scaling_config", "max_size"),
            ("remote_access",),
        ),
    )
    if node_values is None:
        return
    if (
        not isinstance(cluster_name, str)
        or node_values.get("cluster_name") != cluster_name
        or not has_one_same_plan_reference(node_address, "cluster_name", "aws_eks_cluster")
    ):
        _deny(
            findings,
            "eks_node_cluster_unbound",
            node_address,
            "The managed node group must reference the exact cluster created in this plan.",
        )
    if not has_one_same_plan_reference(node_address, "node_role_arn", "aws_iam_role"):
        _deny(
            findings,
            "eks_node_role_unbound",
            node_address,
            "The managed node group must reference one IAM role created in this plan.",
        )
    if not has_one_same_plan_reference(node_address, "launch_template", "aws_launch_template"):
        _deny(
            findings,
            "eks_node_launch_template_unbound",
            node_address,
            "The managed node group must reference one launch template created in this plan.",
        )

    scaling = node_values.get("scaling_config")
    if isinstance(scaling, dict):
        scaling = [scaling]
    if not isinstance(scaling, list) or len(scaling) != 1 or not isinstance(scaling[0], dict):
        _deny(
            findings,
            "eks_node_scaling_invalid",
            node_address,
            "The managed node group must use one explicit bounded scaling configuration.",
        )
    else:
        minimum = scaling[0].get("min_size")
        desired = scaling[0].get("desired_size")
        maximum = scaling[0].get("max_size")
        if (
            any(isinstance(value, bool) or not isinstance(value, int) for value in (minimum, desired, maximum))
            or not 1 <= minimum <= desired <= maximum <= 3
        ):
            _deny(
                findings,
                "eks_node_scaling_out_of_bounds",
                node_address,
                "EKS node capacity must satisfy 1 <= min <= desired <= max <= 3.",
            )
    if node_values.get("instance_types") != ["t3.medium"]:
        _deny(
            findings,
            "eks_node_instance_type_unsupported",
            node_address,
            "The current EKS profile supports one t3.medium node instance type.",
        )
    if node_values.get("capacity_type") != "ON_DEMAND":
        _deny(
            findings,
            "eks_node_capacity_type_unsupported",
            node_address,
            "The current EKS profile supports bounded ON_DEMAND nodes only.",
        )
    if node_values.get("remote_access") not in (None, []):
        _deny(
            findings,
            "eks_node_remote_access_denied",
            node_address,
            "Managed-node SSH remote access is unsupported by the current EKS profile.",
        )
    node_subnets = node_values.get("subnet_ids")
    if not isinstance(node_subnets, list) or node_subnets != cluster_subnets:
        _deny(
            findings,
            "eks_node_subnet_binding_invalid",
            node_address,
            "The managed node group must use the cluster's exact known subnet set.",
        )


def _check_instance_metadata(
    document: dict[str, Any],
    resources: tuple[dict[str, Any], ...],
    findings: list[PlanPolicyFinding],
) -> None:
    planned_launch_templates = {
        item.get("address"): item
        for item in resources
        if item.get("type") == "aws_launch_template"
        and isinstance(item.get("address"), str)
    }
    configured_resources = _configured_resources(document)
    for item in resources:
        kind = item.get("type")
        if kind == "aws_ec2_instance_metadata_defaults":
            values = item.get("values")
            if not isinstance(values, dict) or values.get("http_tokens") != "required":
                _deny(
                    findings,
                    "instance_metadata_defaults_require_v2",
                    item.get("address"),
                    "Regional EC2 metadata defaults must require Instance Metadata Service Version 2 tokens.",
                )
            continue
        if kind == "aws_eks_node_group":
            address = item.get("address")
            values = item.get("values")
            launch_templates = (
                values.get("launch_template") if isinstance(values, dict) else None
            )
            configured = configured_resources.get(address)
            expressions = configured.get("expressions") if isinstance(configured, dict) else None
            launch_template_expression = (
                expressions.get("launch_template") if isinstance(expressions, dict) else None
            )
            references = (
                launch_template_expression.get("references")
                if isinstance(launch_template_expression, dict)
                else None
            )
            referenced_templates = {
                template_address
                for reference in references or ()
                if isinstance(reference, str)
                for template_address in planned_launch_templates
                if _reference_targets_resource(reference, template_address, "aws_launch_template")
            }
            references_are_bound = bool(references) and all(
                isinstance(reference, str)
                and any(
                    _reference_targets_resource(
                        reference, template_address, "aws_launch_template"
                    )
                    for template_address in planned_launch_templates
                )
                for reference in references
            )
            if (
                not isinstance(address, str)
                or not isinstance(launch_templates, list)
                or len(launch_templates) != 1
                or not isinstance(launch_templates[0], dict)
                or len(referenced_templates) != 1
                or not references_are_bound
            ):
                _deny(
                    findings,
                    "eks_node_metadata_unverifiable",
                    address,
                    "Managed EKS nodes require one verifiable same-plan launch template so their metadata settings can be checked.",
                )
            continue
        if kind not in {
            "aws_instance",
            "aws_launch_template",
            "aws_launch_configuration",
        }:
            continue
        address = item.get("address")
        values = item.get("values")
        options = values.get("metadata_options") if isinstance(values, dict) else None
        if isinstance(options, list):
            options = options[0] if len(options) == 1 else None
        if not isinstance(options, dict):
            _deny(
                findings,
                "instance_metadata_options_unknown",
                address,
                "The plan does not make instance metadata settings clear.",
            )
            continue

        endpoint = options.get("http_endpoint")
        tokens = options.get("http_tokens")
        if endpoint == "disabled":
            continue
        if endpoint != "enabled" or tokens != "required":
            _deny(
                findings,
                "instance_metadata_v2_required",
                address,
                "Instances with metadata access must require Instance Metadata Service Version 2 tokens.",
            )


def _check_autoscaling_groups(
    document: dict[str, Any],
    resources: tuple[dict[str, Any], ...],
    findings: list[PlanPolicyFinding],
) -> None:
    """Allow only a small, predictable ASG backed by a same-plan launch template."""
    templates = {
        item.get("address"): item
        for item in resources
        if item.get("type") == "aws_launch_template"
        and isinstance(item.get("address"), str)
    }
    ami_sources = {
        item.get("address"): item
        for item in _planned_data_resources(document)
        if item.get("type") == "aws_ami" and isinstance(item.get("address"), str)
    }
    ami_changes = {
        item.get("address"): item
        for item in document.get("resource_changes", [])
        if isinstance(item, dict)
        and item.get("mode") == "data"
        and item.get("type") == "aws_ami"
        and isinstance(item.get("address"), str)
    }
    template_changes = {
        item.get("address"): item
        for item in document.get("resource_changes", [])
        if isinstance(item, dict)
        and item.get("type") == "aws_launch_template"
        and isinstance(item.get("address"), str)
    }
    configured = _configured_resources(document)
    for group in resources:
        if group.get("type") != "aws_autoscaling_group":
            continue
        address = group.get("address")
        values = group.get("values")
        if not isinstance(address, str) or not isinstance(values, dict):
            _deny(
                findings,
                "autoscaling_capacity_unknown",
                address,
                "Auto Scaling capacity must be known and within the supported limit.",
            )
            continue

        minimum = values.get("min_size")
        desired = values.get("desired_capacity")
        maximum = values.get("max_size")
        capacities = (minimum, desired, maximum)
        if (
            any(not isinstance(value, int) or isinstance(value, bool) for value in capacities)
            or minimum < 0
            or minimum > desired
            or desired > maximum
            or maximum > 3
        ):
            _deny(
                findings,
                "autoscaling_capacity_out_of_bounds",
                address,
                "Auto Scaling capacity must satisfy 0 <= minimum <= desired <= maximum <= 3.",
            )

        group_config = configured.get(address)
        expressions = group_config.get("expressions") if isinstance(group_config, dict) else None
        template_expression = (
            expressions.get("launch_template") if isinstance(expressions, dict) else None
        )
        references = (
            template_expression.get("references")
            if isinstance(template_expression, dict)
            else None
        )
        template_addresses = {
            template_address
            for reference in references or ()
            if isinstance(reference, str)
            for template_address in templates
            if _reference_targets_resource(
                reference, template_address, "aws_launch_template"
            )
        }
        template_references = [
            reference
            for reference in references or ()
            if isinstance(reference, str)
            and any(
                _reference_targets_resource(reference, template_address, "aws_launch_template")
                for template_address in templates
            )
        ]
        version_bound = any(
            ".latest_version" in reference for reference in template_references
        )
        references_are_bound = bool(references) and len(template_references) == len(references)
        launch_templates = values.get("launch_template")
        template_config = (
            launch_templates[0]
            if isinstance(launch_templates, list)
            and len(launch_templates) == 1
            and isinstance(launch_templates[0], dict)
            else None
        )
        template_version = template_config.get("version") if template_config else None
        version_is_fixed = (
            isinstance(template_version, int)
            and not isinstance(template_version, bool)
            and template_version > 0
        ) or (isinstance(template_version, str) and template_version.isdigit())
        if (
            len(template_addresses) != 1
            or not references_are_bound
            or not version_bound
            or not version_is_fixed
        ):
            _deny(
                findings,
                "autoscaling_launch_template_unverifiable",
                address,
                "Auto Scaling requires one same-plan launch template with a fixed version from that template.",
            )
            continue

        if values.get("launch_configuration") not in (None, "") or values.get(
            "mixed_instances_policy"
        ) not in (None, [], {}):
            _deny(
                findings,
                "autoscaling_profile_unsupported",
                address,
                "Launch configurations and mixed-instance Auto Scaling profiles are unsupported.",
            )

        template = templates[next(iter(template_addresses))]
        template_change = template_changes.get(template.get("address"))
        template_change_values = (
            template_change.get("change") if isinstance(template_change, dict) else None
        )
        after_unknown = (
            template_change_values.get("after_unknown")
            if isinstance(template_change_values, dict)
            else None
        )
        root_unknown_paths = (
            ("block_device_mappings", "device_name"),
            ("block_device_mappings", "ebs", "delete_on_termination"),
            ("block_device_mappings", "ebs", "encrypted"),
            ("block_device_mappings", "ebs", "volume_size"),
            ("block_device_mappings", "ebs", "volume_type"),
        )
        if not isinstance(after_unknown, dict) or not _valid_unknown_tree(after_unknown):
            _deny(
                findings,
                "autoscaling_root_volume_unverifiable",
                template.get("address"),
                "The Auto Scaling root EBS settings could not be verified from the plan.",
            )
        elif any(_path_contains_unknown(after_unknown, path) for path in root_unknown_paths):
            _deny(
                findings,
                "autoscaling_root_volume_unverifiable",
                template.get("address"),
                "The Auto Scaling root EBS settings must be known in the plan.",
            )
        template_values = template.get("values")
        template_values = template_values if isinstance(template_values, dict) else {}
        mappings = template_values.get("block_device_mappings")
        mapping = mappings[0] if isinstance(mappings, list) and len(mappings) == 1 else None
        ebs_mappings = mapping.get("ebs") if isinstance(mapping, dict) else None
        ebs = ebs_mappings[0] if isinstance(ebs_mappings, list) and len(ebs_mappings) == 1 else None
        template_configuration = configured.get(template.get("address"))
        template_expressions = (
            template_configuration.get("expressions")
            if isinstance(template_configuration, dict)
            else None
        )
        image_references = _expression_references(
            template_expressions.get("image_id")
            if isinstance(template_expressions, dict)
            else None
        )
        mapping_expressions = (
            template_expressions.get("block_device_mappings")
            if isinstance(template_expressions, dict)
            else None
        )
        mapping_expression = (
            mapping_expressions[0]
            if isinstance(mapping_expressions, list) and len(mapping_expressions) == 1
            else None
        )
        device_expression = (
            mapping_expression.get("device_name")
            if isinstance(mapping_expression, dict)
            else None
        )
        device_references = _expression_references(device_expression)
        root_device_is_bound = False
        for ami_address, ami_source in ami_sources.items():
            ami_values = ami_source.get("values")
            ami_change = ami_changes.get(ami_address)
            ami_change_values = ami_change.get("change") if isinstance(ami_change, dict) else None
            ami_after_unknown = (
                ami_change_values.get("after_unknown")
                if isinstance(ami_change_values, dict)
                else {} if ami_change is None else None
            )
            if (
                not isinstance(ami_values, dict)
                or not isinstance(ami_values.get("id"), str)
                or not isinstance(ami_values.get("root_device_name"), str)
                or not isinstance(ami_after_unknown, dict)
                or not _valid_unknown_tree(ami_after_unknown)
                or _path_contains_unknown(ami_after_unknown, ("id",))
                or _path_contains_unknown(ami_after_unknown, ("root_device_name",))
            ):
                continue
            image_is_bound = any(
                _reference_targets_resource(reference, ami_address, "aws_ami")
                and reference.endswith(".id")
                for reference in image_references
            )
            device_is_bound = any(
                _reference_targets_resource(reference, ami_address, "aws_ami")
                and reference.endswith(".root_device_name")
                for reference in device_references
            )
            if (
                image_is_bound
                and device_is_bound
                and ami_values.get("id") == template_values.get("image_id")
                and ami_values.get("root_device_name")
                == (mapping.get("device_name") if isinstance(mapping, dict) else None)
            ):
                root_device_is_bound = True
                break
        if not root_device_is_bound:
            _deny(
                findings,
                "autoscaling_root_device_unverifiable",
                template.get("address"),
                "The launch-template image and root device must be bound to the same verified AMI metadata.",
            )
        if (
            not isinstance(mapping, dict)
            or not isinstance(mapping.get("device_name"), str)
            or not isinstance(ebs, dict)
        ):
            _deny(
                findings,
                "autoscaling_root_volume_unverifiable",
                template.get("address"),
                "The Auto Scaling launch template must define one known root EBS mapping.",
            )
        else:
            root_settings = (
                ebs.get("encrypted"),
                ebs.get("delete_on_termination"),
                ebs.get("volume_type"),
                ebs.get("volume_size"),
            )
            if any(value is None for value in root_settings):
                _deny(
                    findings,
                    "autoscaling_root_volume_unverifiable",
                    template.get("address"),
                    "The Auto Scaling root EBS encryption, retention, and size settings must be known.",
                )
            elif (
                ebs.get("encrypted") != "true"
                or ebs.get("delete_on_termination") != "true"
                or ebs.get("volume_type") != "gp3"
                or ebs.get("volume_size") != 8
            ):
                _deny(
                    findings,
                    "autoscaling_root_volume_unsafe",
                    template.get("address"),
                    "The Auto Scaling root EBS volume must be encrypted gp3, 8 GiB, and deleted with its instance.",
                )
        image_id = template_values.get("image_id")
        if not isinstance(image_id, str) or not re.fullmatch(r"ami-[0-9a-fA-F]{8,17}", image_id):
            _deny(
                findings,
                "autoscaling_ami_unknown",
                template.get("address"),
                "The Auto Scaling launch template must use a known AMI ID.",
            )
        if template_values.get("instance_type") != "t3.micro":
            _deny(
                findings,
                "autoscaling_instance_type_unsupported",
                template.get("address"),
                "The supported Auto Scaling profile uses t3.micro instances.",
            )
        if template_values.get("instance_market_options") not in (None, [], {}):
            _deny(
                findings,
                "autoscaling_profile_unsupported",
                template.get("address"),
                "Spot market options are unsupported by the bounded Auto Scaling profile.",
            )


def _json_document(value: Any, findings: list[PlanPolicyFinding], address: Any) -> dict[str, Any] | None:
    if isinstance(value, dict):
        return value
    if not isinstance(value, str):
        _deny(findings, "policy_document_unknown", address, "A security policy document is missing or unknown.")
        return None
    try:
        document = json.loads(value)
    except (json.JSONDecodeError, RecursionError):
        _deny(findings, "policy_document_invalid", address, "A security policy document could not be validated.")
        return None
    if not isinstance(document, dict):
        _deny(findings, "policy_document_invalid", address, "A security policy document could not be validated.")
        return None
    return document


def _configured_resource_references(document: dict[str, Any]) -> dict[str, tuple[str, ...]]:
    configuration = document.get("configuration")
    root = configuration.get("root_module") if isinstance(configuration, dict) else None
    resources = root.get("resources") if isinstance(root, dict) else None
    if not isinstance(resources, list):
        return {}
    result: dict[str, tuple[str, ...]] = {}
    for resource in resources:
        if not isinstance(resource, dict) or not isinstance(resource.get("address"), str):
            continue
        expressions = resource.get("expressions")
        if not isinstance(expressions, dict):
            continue
        references: list[str] = []
        for expression in expressions.values():
            if isinstance(expression, dict) and isinstance(expression.get("references"), list):
                references.extend(item for item in expression["references"] if isinstance(item, str))
        result[resource["address"]] = tuple(references)
    return result


def _configured_resource_literal_matches(
    document: dict[str, Any], address: Any, field: str, expected: Any
) -> bool:
    if not isinstance(address, str) or not isinstance(expected, str):
        return False
    resource = _configured_resources(document).get(address)
    expressions = resource.get("expressions") if isinstance(resource, dict) else None
    expression = expressions.get(field) if isinstance(expressions, dict) else None
    return (
        isinstance(expression, dict)
        and expression.get("constant_value") == expected
        and not expression.get("references")
    )


def _configured_resources(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    configuration = document.get("configuration")
    root = configuration.get("root_module") if isinstance(configuration, dict) else None
    if not isinstance(root, dict):
        return {}
    result: dict[str, dict[str, Any]] = {}
    modules = [root]
    while modules:
        module = modules.pop()
        resources = module.get("resources", [])
        module_calls = module.get("module_calls", {})
        if (
            not isinstance(resources, list)
            or any(not isinstance(resource, dict) for resource in resources)
            or not isinstance(module_calls, dict)
            or any(not isinstance(call, dict) for call in module_calls.values())
        ):
            return {}
        for resource in resources:
            address = resource.get("address")
            if not isinstance(address, str):
                continue
            if address in result:
                return {}
            result[address] = resource
        for call in module_calls.values():
            child_module = call.get("module")
            if not isinstance(child_module, dict):
                return {}
            modules.append(child_module)
        if len(result) > 2_000:
            return {}
    return result


def _reference_targets_resource(reference: str, address: str, resource_type: str) -> bool:
    if reference == address or reference.startswith(f"{address}."):
        return True
    resource_address = address[address.rfind(f"{resource_type}.") :]
    return bool(resource_address) and (
        reference == resource_address or reference.startswith(f"{resource_address}.")
    )


def _trusted_account_guard_matches(configuration: Any, expected_account_id: str) -> bool:
    if not isinstance(configuration, dict):
        return False
    data = configuration.get("data")
    identity = data.get("aws_caller_identity") if isinstance(data, dict) else None
    if not isinstance(identity, dict) or not isinstance(identity.get("trusted"), dict):
        return False
    resources = configuration.get("resource")
    terraform_data = resources.get("terraform_data") if isinstance(resources, dict) else None
    guard = terraform_data.get("account_guard") if isinstance(terraform_data, dict) else None
    lifecycle = guard.get("lifecycle") if isinstance(guard, dict) else None
    precondition = lifecycle.get("precondition") if isinstance(lifecycle, dict) else None
    condition = precondition.get("condition") if isinstance(precondition, dict) else None
    expected = (
        "${data.aws_caller_identity.trusted.account_id == "
        + json.dumps(expected_account_id)
        + "}"
    )
    return condition == expected


def _check_dynamodb_recovery(
    resources: tuple[dict[str, Any], ...],
    findings: list[PlanPolicyFinding],
) -> None:
    """Require known, enabled PITR for generated DynamoDB tables."""
    for item in resources:
        if item.get("type") != "aws_dynamodb_table":
            continue
        address = item.get("address")
        values = item.get("values")
        if not isinstance(values, dict):
            _deny(
                findings,
                "dynamodb_pitr_settings_invalid",
                address,
                "DavDeploy could not verify DynamoDB point-in-time recovery settings.",
            )
            continue

        raw_pitr = values.get("point_in_time_recovery")
        if raw_pitr is None or raw_pitr == []:
            pitr = None
        elif isinstance(raw_pitr, dict):
            pitr = raw_pitr
        elif (
            isinstance(raw_pitr, list)
            and len(raw_pitr) == 1
            and isinstance(raw_pitr[0], dict)
        ):
            pitr = raw_pitr[0]
        else:
            pitr = "invalid"

        if pitr is None:
            enabled = False
            recovery_period = None
        elif isinstance(pitr, dict):
            enabled = pitr.get("enabled")
            recovery_period = pitr.get("recovery_period_in_days")
        else:
            enabled = None
            recovery_period = None

        if enabled is not True:
            _deny(
                findings,
                "dynamodb_pitr_required",
                address,
                "Generated DynamoDB tables must have point-in-time recovery enabled.",
            )
            continue

        if (
            not isinstance(recovery_period, int)
            or isinstance(recovery_period, bool)
            or not 1 <= recovery_period <= 35
        ):
            _deny(
                findings,
                "dynamodb_pitr_recovery_period_invalid",
                address,
                "The plan does not confirm a valid DynamoDB point-in-time recovery period.",
            )


def _check_dynamodb_table_safety(
    resources: tuple[dict[str, Any], ...], findings: list[PlanPolicyFinding]
) -> None:
    """Require the bounded encrypted, protected, on-demand table shape."""
    for item in resources:
        if item.get("type") != "aws_dynamodb_table":
            continue
        address = item.get("address")
        values = item.get("values")
        if not isinstance(values, dict):
            _deny(
                findings,
                "dynamodb_table_settings_invalid",
                address,
                "DavDeploy could not verify the required DynamoDB table settings.",
            )
            continue

        for key in ("name", "hash_key"):
            value = values.get(key)
            if not isinstance(value, str) or not value.strip():
                _deny(
                    findings,
                    "dynamodb_table_identity_invalid",
                    address,
                    "The DynamoDB table name and partition key must be known and non-empty.",
                )
                break

        if values.get("billing_mode") != "PAY_PER_REQUEST":
            _deny(
                findings,
                "dynamodb_billing_mode_unsupported",
                address,
                "Generated DynamoDB tables must use the module's bounded on-demand billing mode.",
            )

        encryption = values.get("server_side_encryption")
        if isinstance(encryption, list) and len(encryption) == 1:
            encryption = encryption[0]
        if not isinstance(encryption, dict) or encryption.get("enabled") is not True:
            _deny(
                findings,
                "dynamodb_encryption_required",
                address,
                "Generated DynamoDB tables must have server-side encryption enabled.",
            )

        if values.get("deletion_protection_enabled") is not True:
            _deny(
                findings,
                "dynamodb_deletion_protection_required",
                address,
                "Generated DynamoDB tables must have deletion protection enabled.",
            )


def _check_kinesis_streams(
    resources: tuple[dict[str, Any], ...], findings: list[PlanPolicyFinding]
) -> None:
    """Require the module's single-shard, short-retention encrypted stream."""
    for item in resources:
        if item.get("type") != "aws_kinesis_stream":
            continue
        address = item.get("address")
        values = item.get("values")
        if not isinstance(values, dict):
            _deny(
                findings,
                "kinesis_stream_settings_invalid",
                address,
                "DavDeploy could not verify the required Kinesis stream settings.",
            )
            continue

        name = values.get("name")
        if not isinstance(name, str) or not name.strip():
            _deny(
                findings,
                "kinesis_stream_name_invalid",
                address,
                "The Kinesis stream name must be known and non-empty.",
            )

        shard_count = values.get("shard_count")
        if isinstance(shard_count, bool) or shard_count != 1:
            _deny(
                findings,
                "kinesis_shard_count_unsupported",
                address,
                "Generated Kinesis streams are limited to one provisioned shard.",
            )

        retention = values.get("retention_period")
        if isinstance(retention, bool) or retention != 24:
            _deny(
                findings,
                "kinesis_retention_period_unsupported",
                address,
                "Generated Kinesis streams must use 24-hour record retention.",
            )

        if values.get("encryption_type") != "KMS":
            _deny(
                findings,
                "kinesis_encryption_required",
                address,
                "Generated Kinesis streams must use KMS server-side encryption.",
            )

        if values.get("kms_key_id") != "alias/aws/kinesis":
            _deny(
                findings,
                "kinesis_key_unsupported",
                address,
                "Generated Kinesis streams must use the AWS-managed Kinesis key.",
            )

        raw_mode = values.get("stream_mode_details")
        if isinstance(raw_mode, list) and len(raw_mode) == 1:
            raw_mode = raw_mode[0]
        if not isinstance(raw_mode, dict) or raw_mode.get("stream_mode") != "PROVISIONED":
            _deny(
                findings,
                "kinesis_stream_mode_unsupported",
                address,
                "Generated Kinesis streams must use provisioned capacity mode.",
            )


def _check_ecs_express_pilot(
    document: dict[str, Any],
    resources: tuple[dict[str, Any], ...],
    findings: list[PlanPolicyFinding],
    expected_account_id: str,
    expected_region: str,
) -> frozenset[str]:
    """Validate the single checked-in ECS Express smoke-test root.

    ECS Express creates supporting resources that are not separate
    Terraform resources in this root, so a valid plan remains subject to
    mandatory human review.
    """
    services = [item for item in resources if item.get("type") == "aws_ecs_express_gateway_service"]
    if not services:
        return frozenset()
    service_address = services[0].get("address")
    force_delete_ecr_addresses: set[str] = set()

    def deny(code: str, address: Any, message: str) -> None:
        _deny(findings, code, address, message)

    configured_resources = _configured_resources(document)

    def references_for(resource: dict[str, Any], field: str) -> tuple[str, ...]:
        resource_address = resource.get("address")
        if not isinstance(resource_address, str):
            return ()
        configured = configured_resources.get(resource_address.split("[", maxsplit=1)[0])
        expressions = configured.get("expressions") if isinstance(configured, dict) else None
        expression = expressions.get(field) if isinstance(expressions, dict) else None
        references = expression.get("references") if isinstance(expression, dict) else None
        return tuple(item for item in references if isinstance(item, str)) if isinstance(references, list) else ()

    def references_resource(
        resource: dict[str, Any],
        address: str,
        field: str,
        *,
        allow_count_index: bool = False,
    ) -> bool:
        references = references_for(resource, field)
        target_references = tuple(
            reference for reference in references
            if reference == address or reference.startswith(f"{address}.")
        )
        return bool(target_references) and all(
            reference in target_references
            or (allow_count_index and reference == "count.index")
            for reference in references
        )

    def matches_or_references(
        value: Any,
        expected: Any,
        resource: dict[str, Any],
        target: str,
        field: str,
        *,
        allow_count_index: bool = False,
    ) -> bool:
        return value == expected if value is not None else references_resource(
            resource, target, field, allow_count_index=allow_count_index
        )

    allowed_types = {
        "terraform_data", "aws_ecs_express_gateway_service", "aws_iam_role",
        "aws_iam_role_policy_attachment", "aws_vpc", "aws_internet_gateway",
        "aws_subnet", "aws_route_table", "aws_route_table_association",
        "aws_ecr_repository", "aws_cloudwatch_log_group",
    }
    by_type = {
        kind: [item for item in resources if item.get("type") == kind]
        for kind in allowed_types
    }
    expected_counts = {
        "terraform_data": 1,
        "aws_ecs_express_gateway_service": 1,
        "aws_iam_role": 2,
        "aws_iam_role_policy_attachment": 2,
        "aws_vpc": 1,
        "aws_internet_gateway": 1,
        "aws_subnet": 2,
        "aws_route_table": 1,
        "aws_route_table_association": 2,
        "aws_ecr_repository": 1,
        "aws_cloudwatch_log_group": 1,
    }
    actual_counts = {
        kind: sum(1 for item in resources if item.get("type") == kind)
        for kind in expected_counts
    }
    if (
        any(item.get("type") not in allowed_types for item in resources)
        or actual_counts != expected_counts
        or len(services) != 1
    ):
        deny(
            "ecs_express_inventory_unsupported", service_address,
            "ECS Express supports only the exact single-service pilot inventory; extra or missing resources are not supported.",
        )
        return frozenset()

    guards = by_type["terraform_data"]
    if (
        guards[0].get("address") != "terraform_data.account_guard"
        or not isinstance(guards[0].get("values"), dict)
        or guards[0]["values"].get("input") != expected_account_id
    ):
        deny(
            "ecs_express_account_guard_invalid", guards[0].get("address"),
            "The pilot plan must retain its exact expected-account guard resource.",
        )

    service = services[0]
    address = service.get("address")
    values = service.get("values")
    if address != "aws_ecs_express_gateway_service.workload[0]" or not isinstance(values, dict):
        deny(
            "ecs_express_address_or_values_invalid", address,
            "ECS Express must use the fixed pilot resource address with fully visible planned values.",
        )
        return frozenset()

    service_name = values.get("service_name")
    if (
        not isinstance(service_name, str)
        or re.fullmatch(r"davdeploy-ecs-[a-f0-9]{24}", service_name) is None
        or values.get("cpu") not in ("256", 256)
        or values.get("memory") not in ("512", 512)
        or values.get("health_check_path") != "/healthz"
        or values.get("wait_for_steady_state") is not True
        or values.get("task_role_arn") not in (None, "")
        or values.get("cluster") not in (None, "default")
        or values.get("region") not in (None, expected_region)
    ):
        deny(
            "ecs_express_service_configuration_invalid", address,
            "ECS Express must use the fixed 256 CPU, 512 MiB, /healthz, no-task-role pilot settings and wait for steady state.",
        )

    containers = values.get("primary_container")
    if not isinstance(containers, list) or len(containers) != 1 or not isinstance(containers[0], dict):
        deny("ecs_express_container_shape_invalid", address, "The pilot requires exactly one primary container.")
        containers = []
    container = containers[0] if containers else {}
    image = container.get("image")
    image_service_name = service_name if isinstance(service_name, str) else ""
    image_pattern = (
        rf"^{re.escape(expected_account_id)}\.dkr\.ecr\.{re.escape(expected_region)}\.amazonaws\.com/"
        rf"{re.escape(image_service_name)}@sha256:[a-f0-9]{{64}}$"
    )
    if not isinstance(image, str) or re.fullmatch(image_pattern, image) is None:
        deny(
            "ecs_express_image_invalid", address,
            "The pilot requires a digest-pinned image in the same-account, same-region repository.",
        )

    environment = container.get("environment")
    if (
        container.get("container_port") not in (8000, "8000")
        or environment != [{"name": "DAVDEPLOY_TEST_SCOPE", "value": "same-account-customer-sandbox"}]
        or container.get("secret") not in (None, [])
        or container.get("repository_credentials") not in (None, [])
        or container.get("command") not in (None, [])
    ):
        deny(
            "ecs_express_container_configuration_invalid", address,
            "The pilot permits only its fixed health fixture, port, and non-secret environment value.",
        )

    scaling = values.get("scaling_target")
    if (
        not isinstance(scaling, list) or len(scaling) != 1 or not isinstance(scaling[0], dict)
        or scaling[0].get("min_task_count") != 1
        or scaling[0].get("max_task_count") != 1
        or scaling[0].get("auto_scaling_metric") != "AVERAGE_CPU"
        or scaling[0].get("auto_scaling_target_value") != 70
    ):
        deny(
            "ecs_express_scaling_invalid", address,
            "The pilot must remain at exactly one task with the fixed CPU scaling target.",
        )

    log_config = container.get("aws_logs_configuration")
    log_groups = by_type["aws_cloudwatch_log_group"]
    expected_log_group = f"/aws/ecs/{service_name}" if isinstance(service_name, str) else None
    log_values = log_groups[0].get("values", {})
    if (
        log_groups[0].get("address") != "aws_cloudwatch_log_group.workload"
        or
        not isinstance(log_config, list) or len(log_config) != 1 or not isinstance(log_config[0], dict)
        or log_config[0].get("log_group") != expected_log_group
        or log_config[0].get("log_stream_prefix") != "customer-test"
        or not isinstance(log_values, dict)
        or log_values.get("name") != expected_log_group
        or log_values.get("retention_in_days") != 3
    ):
        deny(
            "ecs_express_log_binding_invalid", address,
            "The container must use only the exact three-day pilot log group.",
        )

    repositories = by_type["aws_ecr_repository"]
    repository_values = repositories[0].get("values", {})
    repository_name = repository_values.get("name") if isinstance(repository_values, dict) else None
    repository_url = repository_values.get("repository_url") if isinstance(repository_values, dict) else None
    expected_repository_url = (
        f"{expected_account_id}.dkr.ecr.{expected_region}.amazonaws.com/{service_name}"
        if isinstance(service_name, str)
        else None
    )
    if (
        repositories[0].get("address") != "aws_ecr_repository.workload"
        or repository_name != service_name
        or not isinstance(image, str)
        or not isinstance(expected_repository_url, str)
        or not image.startswith(f"{expected_repository_url}@sha256:")
        or (
            isinstance(repository_url, str)
            and repository_url != expected_repository_url
        )
        or repository_values.get("registry_id") not in (None, expected_account_id)
    ):
        deny(
            "ecs_express_repository_binding_invalid", repositories[0].get("address"),
            "The image must use the one same-account repository created for this pilot.",
        )
    elif repository_values.get("force_delete") is True:
        force_delete_ecr_addresses.add(repositories[0]["address"])

    vpcs = by_type["aws_vpc"]
    subnets = by_type["aws_subnet"]
    gateways = by_type["aws_internet_gateway"]
    tables = by_type["aws_route_table"]
    associations = by_type["aws_route_table_association"]
    vpc_values = vpcs[0].get("values", {})
    vpc_id = vpc_values.get("id") if isinstance(vpc_values, dict) else None
    if (
        vpcs[0].get("address") != "aws_vpc.customer"
        or not isinstance(vpc_values, dict)
        or vpc_values.get("cidr_block") != "10.84.0.0/16"
        or vpc_values.get("enable_dns_support") is not True
        or vpc_values.get("enable_dns_hostnames") is not True
        or vpc_values.get("assign_generated_ipv6_cidr_block") is True
        or any(vpc_values.get(key) for key in ("ipv6_cidr_block", "ipv6_ipam_pool_id", "ipv6_netmask_length"))
    ):
        deny(
            "ecs_express_vpc_invalid", vpcs[0].get("address"),
            "The pilot requires its fixed IPv4 VPC with DNS enabled and no IPv6 allocation.",
        )

    subnet_ids: set[str] = set()
    subnet_ids_unknown = False
    zones: set[str] = set()
    cidrs: set[str] = set()
    expected_cidrs = {"10.84.10.0/24", "10.84.11.0/24"}
    for subnet in subnets:
        subnet_values = subnet.get("values", {})
        subnet_vpc_id = subnet_values.get("vpc_id") if isinstance(subnet_values, dict) else None
        if (
            not isinstance(subnet_values, dict)
            or not matches_or_references(
                subnet_vpc_id, vpc_id, subnet, "aws_vpc.customer", "vpc_id"
            )
            or subnet_values.get("map_public_ip_on_launch") is not True
            or subnet_values.get("assign_ipv6_address_on_creation") is True
            or not isinstance(subnet_values.get("cidr_block"), str)
            or not isinstance(subnet_values.get("availability_zone"), str)
            or not subnet_values.get("availability_zone", "").startswith(expected_region)
            or (
                subnet_values.get("id") is not None
                and not isinstance(subnet_values.get("id"), str)
            )
        ):
            deny(
                "ecs_express_subnet_invalid", subnet.get("address"),
                "Pilot subnets must be the fixed public subnets in the selected Region and VPC.",
            )
            continue
        if isinstance(subnet_values.get("id"), str):
            subnet_ids.add(subnet_values["id"])
        else:
            subnet_ids_unknown = True
        zones.add(subnet_values["availability_zone"])
        cidrs.add(subnet_values["cidr_block"])
    if (
        len(subnets) != 2
        or len(zones) != 2
        or cidrs != expected_cidrs
        or (subnet_ids_unknown and subnet_ids)
        or (not subnet_ids_unknown and len(subnet_ids) != 2)
    ):
        deny(
            "ecs_express_subnet_set_invalid", address,
            "The pilot must use exactly two public subnets in distinct Availability Zones.",
        )
    if {item.get("address") for item in subnets} != {
        "aws_subnet.public[0]", "aws_subnet.public[1]"
    }:
        deny("ecs_express_subnet_addresses_invalid", address, "The pilot requires the two fixed subnet resource addresses.")

    gateway_values = gateways[0].get("values", {})
    table_values = tables[0].get("values", {})
    gateway_id = gateway_values.get("id") if isinstance(gateway_values, dict) else None
    routes = table_values.get("route") if isinstance(table_values, dict) else None
    if (
        gateways[0].get("address") != "aws_internet_gateway.customer"
        or not isinstance(gateway_values, dict)
        or not matches_or_references(
            gateway_values.get("vpc_id"), vpc_id, gateways[0], "aws_vpc.customer", "vpc_id"
        )
        or tables[0].get("address") != "aws_route_table.public"
        or not isinstance(table_values, dict)
        or not matches_or_references(
            table_values.get("vpc_id"), vpc_id, tables[0], "aws_vpc.customer", "vpc_id"
        )
        or not isinstance(routes, list) or len(routes) != 1 or not isinstance(routes[0], dict)
        or routes[0].get("cidr_block") != "0.0.0.0/0"
        or not matches_or_references(
            routes[0].get("gateway_id"), gateway_id, tables[0], "aws_internet_gateway.customer", "route"
        )
        or routes[0].get("nat_gateway_id") not in (None, "")
    ):
        deny(
            "ecs_express_public_route_invalid", tables[0].get("address"),
            "The pilot must use only its public IPv4 route through the same-plan internet gateway.",
        )

    associated_subnets: set[str] = set()
    association_targets_unknown = False
    table_id = table_values.get("id") if isinstance(table_values, dict) else None
    for association in associations:
        association_values = association.get("values", {})
        if (
            not isinstance(association_values, dict)
            or not matches_or_references(
                association_values.get("route_table_id"),
                table_id,
                association,
                "aws_route_table.public",
                "route_table_id",
            )
            or (
                association_values.get("subnet_id") is None
                and not references_resource(
                    association, "aws_subnet.public", "subnet_id", allow_count_index=True
                )
            )
            or (
                association_values.get("subnet_id") is not None
                and subnet_ids
                and association_values.get("subnet_id") not in subnet_ids
            )
        ):
            deny(
                "ecs_express_route_association_invalid", association.get("address"),
                "Every pilot subnet must use the same-plan public route table.",
            )
        else:
            if isinstance(association_values.get("subnet_id"), str):
                associated_subnets.add(association_values["subnet_id"])
            else:
                association_targets_unknown = True
    if (
        not association_targets_unknown and associated_subnets != subnet_ids
    ) or (association_targets_unknown and associated_subnets):
        deny(
            "ecs_express_route_association_incomplete", address,
            "The pilot route table must associate exactly the two approved public subnets.",
        )
    if {item.get("address") for item in associations} != {
        "aws_route_table_association.public[0]", "aws_route_table_association.public[1]"
    }:
        deny("ecs_express_route_association_addresses_invalid", address, "The pilot requires the two fixed route-association addresses.")

    network = values.get("network_configuration")
    network_subnets = network[0].get("subnets") if isinstance(network, list) and len(network) == 1 and isinstance(network[0], dict) else None
    network_groups = network[0].get("security_groups") if isinstance(network, list) and len(network) == 1 and isinstance(network[0], dict) else None
    network_subnets_unknown = (
        isinstance(network_subnets, list)
        and any(item is None for item in network_subnets)
    )
    network_subnets_match = (
        isinstance(network_subnets, list)
        and all(isinstance(item, str) for item in network_subnets)
        and set(network_subnets) == subnet_ids
    )
    if (
        not isinstance(network_subnets, list)
        or (
            not network_subnets_match
            and not (
                (network_subnets_unknown or not network_subnets)
                and references_resource(service, "aws_subnet.public", "network_configuration")
            )
        )
        or network_groups not in (None, [])
    ):
        deny(
            "ecs_express_network_binding_invalid", address,
            "The service must bind to both exact pilot subnets without unreviewed security groups.",
        )

    roles = by_type["aws_iam_role"]
    roles_by_name = {
        item.get("values", {}).get("name"): item
        for item in roles if isinstance(item.get("values"), dict)
    }
    expected_roles = {
        f"{service_name}-execution": "ecs-tasks.amazonaws.com",
        f"{service_name}-infrastructure": "ecs.amazonaws.com",
    }
    role_arns: dict[str, str] = {}
    if {item.get("address") for item in roles} != {
        "aws_iam_role.execution", "aws_iam_role.infrastructure"
    }:
        deny("ecs_express_role_addresses_invalid", address, "The pilot requires the two fixed role resource addresses.")
    for role_name, principal in expected_roles.items():
        role = roles_by_name.get(role_name)
        role_values = role.get("values") if isinstance(role, dict) else None
        role_arn = role_values.get("arn") if isinstance(role_values, dict) else None
        if (
            (
                role_arn is not None
                and (
                    not isinstance(role_arn, str)
                    or not _aws_arn_matches(role_arn, "iam", "", expected_account_id, "role/")
                    or role_arn.rsplit("/", maxsplit=1)[-1] != role_name
                )
            )
            or role.get("address")
            != ("aws_iam_role.execution" if principal == "ecs-tasks.amazonaws.com" else "aws_iam_role.infrastructure")
        ):
            deny(
                "ecs_express_role_scope_invalid", role.get("address") if isinstance(role, dict) else address,
                "ECS Express roles must be the exact same-account project roles from the pilot plan.",
            )
        else:
            role_arns[role_name] = role_arn
        try:
            trust = json.loads(role_values.get("assume_role_policy")) if isinstance(role_values, dict) else None
        except (json.JSONDecodeError, TypeError, RecursionError):
            trust = None
        statements = _statements(trust, require_resource=False) if isinstance(trust, dict) else []
        if (
            len(statements) != 1
            or statements[0].get("Effect") != "Allow"
            or _string_list(statements[0].get("Action")) != ("sts:AssumeRole",)
            or not isinstance(statements[0].get("Principal"), dict)
            or _string_list(statements[0]["Principal"].get("Service")) != (principal,)
        ):
            deny(
                "ecs_express_role_trust_invalid", role.get("address") if isinstance(role, dict) else address,
                "Each pilot role must trust only its expected ECS service principal.",
            )

    expected_attachments = {
        (f"{service_name}-execution", "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"),
        (f"{service_name}-infrastructure", "arn:aws:iam::aws:policy/service-role/AmazonECSInfrastructureRoleforExpressGatewayServices"),
    }
    attachments = {
        (item.get("values", {}).get("role"), item.get("values", {}).get("policy_arn"))
        for item in by_type["aws_iam_role_policy_attachment"]
        if isinstance(item.get("values"), dict)
    }
    if attachments != expected_attachments:
        deny(
            "ecs_express_managed_policies_invalid", address,
            "Only the two documented managed policies may be attached to the pilot roles.",
        )
    if {item.get("address") for item in by_type["aws_iam_role_policy_attachment"]} != {
        "aws_iam_role_policy_attachment.execution", "aws_iam_role_policy_attachment.infrastructure"
    }:
        deny("ecs_express_policy_attachment_addresses_invalid", address, "The pilot requires the two fixed role-policy attachment addresses.")
    if not matches_or_references(
        values.get("execution_role_arn"),
        role_arns.get(f"{service_name}-execution"),
        service,
        "aws_iam_role.execution",
        "execution_role_arn",
    ):
        deny("ecs_express_execution_role_binding_invalid", address, "The service must use its exact planned task execution role.")
    if not matches_or_references(
        values.get("infrastructure_role_arn"),
        role_arns.get(f"{service_name}-infrastructure"),
        service,
        "aws_iam_role.infrastructure",
        "infrastructure_role_arn",
    ):
        deny("ecs_express_infrastructure_role_binding_invalid", address, "The service must use its exact planned infrastructure role.")

    _review(
        findings, "ecs_express_managed_resources_review", address,
        "ECS Express creates load balancing, security groups, certificates, scaling, and service-linked resources that are not separate Terraform resources in this plan; verify ownership and cleanup behavior.",
    )
    _review(
        findings, "ecs_express_public_task_ip_review", address,
        "The pilot uses public subnets, so ECS Express assigns public task IPs and creates an internet-facing HTTPS load balancer; review egress and exposure duration.",
    )
    _review(
        findings, "ecs_express_managed_policy_review", address,
        "The two AWS-managed role policies can change independently of this plan; inspect their effective permissions before approval.",
    )
    return frozenset(force_delete_ecr_addresses)


def _check_batch_fargate(
    document: dict[str, Any],
    resources: tuple[dict[str, Any], ...],
    findings: list[PlanPolicyFinding],
    expected_account_id: str,
) -> None:
    """Allow one bounded Batch Fargate environment, queue, and container job."""
    resource_types = {
        "aws_batch_compute_environment",
        "aws_batch_job_queue",
        "aws_batch_job_definition",
    }
    selected = [item for item in resources if item.get("type") in resource_types]
    if not selected:
        return

    by_type = {
        kind: [item for item in selected if item.get("type") == kind]
        for kind in resource_types
    }
    if any(len(items) != 1 for items in by_type.values()):
        _deny(
            findings,
            "batch_supported_shape_incomplete",
            None,
            "The supported Batch shape requires exactly one compute environment, job queue, "
            "and job definition.",
        )
        return

    def same_account_role_arn(value: Any) -> bool:
        if not _aws_arn_matches(value, "iam", "", expected_account_id, "role/"):
            return False
        resource_name = value.split(":", maxsplit=5)[5][len("role/") :]
        return bool(resource_name) and not any(character in resource_name for character in "*?")

    changes = document.get("resource_changes")
    if not isinstance(changes, list):
        _deny(
            findings,
            "batch_change_metadata_invalid",
            None,
            "DavDeploy could not verify AWS Batch plan metadata.",
        )
        return
    changes_by_address = {
        item.get("address"): item.get("change")
        for item in changes
        if isinstance(item, dict) and isinstance(item.get("address"), str)
    }

    def values_for(item: dict[str, Any], required_paths: tuple[tuple[str, ...], ...]):
        address = item.get("address")
        values = item.get("values")
        change_value = changes_by_address.get(address)
        unknown = (
            change_value.get("after_unknown")
            if isinstance(change_value, dict)
            else None
        )
        if (
            not isinstance(address, str)
            or not isinstance(values, dict)
            or not isinstance(unknown, dict)
            or not _valid_unknown_tree(unknown)
        ):
            _deny(
                findings,
                "batch_plan_values_unknown",
                address,
                "DavDeploy could not verify a required AWS Batch plan value.",
            )
            return address, None
        if any(_path_contains_unknown(unknown, path) for path in required_paths):
            _deny(
                findings,
                "batch_plan_values_unknown",
                address,
                "A required AWS Batch setting is unknown in this plan.",
            )
            return address, None
        return address, values

    compute_environment = by_type["aws_batch_compute_environment"][0]
    environment_address, environment_values = values_for(
        compute_environment,
        (
            ("type",),
            ("state",),
            ("service_role",),
            ("compute_resources", "type"),
            ("compute_resources", "max_vcpus"),
            ("compute_resources", "subnets"),
            ("compute_resources", "security_group_ids"),
        ),
    )
    environment_arn = None
    if environment_values is not None:
        if (
            environment_values.get("type") != "MANAGED"
            or environment_values.get("state") != "ENABLED"
        ):
            _deny(
                findings,
                "batch_compute_environment_unsupported",
                environment_address,
                "Generated Batch compute environments must be enabled and managed.",
            )
        compute_resources = environment_values.get("compute_resources")
        if isinstance(compute_resources, dict):
            compute_resources = [compute_resources]
        if (
            not isinstance(compute_resources, list)
            or len(compute_resources) != 1
            or not isinstance(compute_resources[0], dict)
        ):
            _deny(
                findings,
                "batch_compute_resources_unsupported",
                environment_address,
                "Generated Batch environments must contain one known Fargate capacity block.",
            )
        else:
            capacity = compute_resources[0]
            max_vcpus = capacity.get("max_vcpus")
            if capacity.get("type") != "FARGATE":
                _deny(
                    findings,
                    "batch_compute_type_unsupported",
                    environment_address,
                    "The current Batch policy supports Fargate compute environments only.",
                )
            if (
                isinstance(max_vcpus, bool)
                or not isinstance(max_vcpus, int)
                or not 1 <= max_vcpus <= 6
            ):
                _deny(
                    findings,
                    "batch_capacity_limit_exceeded",
                    environment_address,
                    "Generated Batch Fargate capacity is limited to six vCPUs per environment.",
                )
            for name in ("subnets", "security_group_ids"):
                identifiers = capacity.get(name)
                if not isinstance(identifiers, list) or not identifiers or any(
                    not isinstance(value, str) or not value.strip() for value in identifiers
                ):
                    _deny(
                        findings,
                        "batch_network_configuration_invalid",
                        environment_address,
                        "Batch Fargate compute requires known subnet and security-group "
                        "references.",
                    )
        service_role = environment_values.get("service_role")
        if not same_account_role_arn(service_role):
            _deny(
                findings,
                "batch_service_role_scope_invalid",
                environment_address,
                "The Batch service role must be a known IAM role in the approved account.",
            )
        environment_arn = environment_values.get("arn")

    queue = by_type["aws_batch_job_queue"][0]
    queue_address, queue_values = values_for(
        queue,
        (("state",), ("priority",), ("compute_environment_order", "order")),
    )
    if queue_values is not None:
        if queue_values.get("state") != "ENABLED":
            _deny(
                findings,
                "batch_job_queue_state_unsupported",
                queue_address,
                "The supported Batch job queue must be enabled.",
            )
        priority = queue_values.get("priority")
        if isinstance(priority, bool) or not isinstance(priority, int) or not 0 <= priority <= 100:
            _deny(
                findings,
                "batch_job_queue_priority_invalid",
                queue_address,
                "Generated Batch job queues are limited to priority values from 0 through 100.",
            )
        order = queue_values.get("compute_environment_order")
        if (
            not isinstance(order, list)
            or len(order) != 1
            or not isinstance(order[0], dict)
            or order[0].get("order") != 1
        ):
            _deny(
                findings,
                "batch_job_queue_order_invalid",
                queue_address,
                "The supported Batch queue must use one compute environment at order 1.",
            )
        configured = _configured_resources(document)
        queue_configuration = configured.get(queue_address)
        expressions = (
            queue_configuration.get("expressions")
            if isinstance(queue_configuration, dict)
            else None
        )
        queue_expression = (
            expressions.get("compute_environment_order")
            if isinstance(expressions, dict)
            else None
        )
        pending_expressions = [queue_expression]
        references: list[str] = []
        expression_nodes = 0
        while pending_expressions:
            expression_nodes += 1
            if expression_nodes > 10_000:
                _deny(
                    findings,
                    "batch_configuration_too_large",
                    queue_address,
                    "The Batch queue reference configuration exceeds the policy inspection limit.",
                )
                break
            expression = pending_expressions.pop()
            if isinstance(expression, dict):
                raw_references = expression.get("references")
                if isinstance(raw_references, list):
                    references.extend(
                        reference
                        for reference in raw_references
                        if isinstance(reference, str)
                    )
                pending_expressions.extend(
                    child
                    for key, child in expression.items()
                    if key != "references"
                )
            elif isinstance(expression, list):
                pending_expressions.extend(expression)
        candidate_environments = [
            item
            for item in by_type["aws_batch_compute_environment"]
            if any(
                _reference_targets_resource(
                    reference,
                    item.get("address", ""),
                    "aws_batch_compute_environment",
                )
                for reference in references
            )
        ]
        if len(candidate_environments) != 1:
            _deny(
                findings,
                "batch_job_queue_compute_environment_unbound",
                queue_address,
                "The Batch queue must reference exactly one compute environment created in "
                "this plan.",
            )
        elif (
            environment_arn
            and order
            and order[0].get("compute_environment") not in (None, environment_arn)
        ):
            _deny(
                findings,
                "batch_job_queue_compute_environment_mismatch",
                queue_address,
                "The Batch queue target must match its same-plan compute environment.",
            )

    job = by_type["aws_batch_job_definition"][0]
    job_address, job_values = values_for(
        job,
        (
            ("type",),
            ("platform_capabilities",),
            ("container_properties",),
            ("retry_strategy",),
            ("timeout",),
        ),
    )
    if job_values is None:
        return
    if (
        job_values.get("type") != "container"
        or job_values.get("platform_capabilities") != ["FARGATE"]
    ):
        _deny(
            findings,
            "batch_job_definition_unsupported",
            job_address,
            "The supported Batch job definition is a single-container Fargate job.",
        )
        return
    raw_properties = job_values.get("container_properties")
    try:
        properties = json.loads(raw_properties) if isinstance(raw_properties, str) else None
    except (json.JSONDecodeError, RecursionError):
        properties = None
    if not isinstance(properties, dict):
        _deny(
            findings,
            "batch_container_properties_invalid",
            job_address,
            "The Fargate container properties must be a known JSON object.",
        )
        return

    image = properties.get("image")
    if not isinstance(image, str) or not re.search(r"@sha256:[a-f0-9]{64}$", image):
        _deny(
            findings,
            "batch_image_digest_required",
            job_address,
            "Batch job images must be pinned to a SHA-256 digest.",
        )
    privileged = properties.get("privileged")
    if privileged is not None and privileged is not False:
        _deny(
            findings,
            "batch_privileged_container_denied",
            job_address,
            "Privileged containers are unsupported for generated Batch Fargate jobs.",
        )

    requirements = properties.get("resourceRequirements")
    requirements_by_type = {}
    if isinstance(requirements, list):
        for item in requirements:
            if isinstance(item, dict) and isinstance(item.get("type"), str):
                if item["type"] in requirements_by_type:
                    requirements_by_type[item["type"]] = None
                else:
                    requirements_by_type[item["type"]] = item.get("value")
    if (
        not isinstance(requirements, list)
        or len(requirements) != 2
        or set(requirements_by_type) != {"VCPU", "MEMORY"}
    ):
        _deny(
            findings,
            "batch_job_resource_requirements_unsupported",
            job_address,
            "Fargate jobs must declare exactly one CPU and one memory resource requirement.",
        )
    cpu = requirements_by_type.get("VCPU")
    memory = requirements_by_type.get("MEMORY")
    supported_memory = {
        "0.25": {512, 1024, 2048},
        "0.5": set(range(1024, 4097, 1024)),
        "1": set(range(2048, 8193, 1024)),
        "2": set(range(4096, 16385, 1024)),
    }
    memory_mib = int(memory) if isinstance(memory, str) and memory.isdecimal() else None
    if cpu not in supported_memory or memory_mib not in supported_memory.get(cpu, set()):
        _deny(
            findings,
            "batch_job_resource_requirements_unsupported",
            job_address,
            "Batch Fargate jobs must use a supported CPU/memory pair and no more than two vCPUs.",
        )

    execution_role = properties.get("executionRoleArn")
    job_role = properties.get("jobRoleArn")
    if not same_account_role_arn(execution_role):
        _deny(
            findings,
            "batch_execution_role_scope_invalid",
            job_address,
            "Fargate jobs require a known execution role in the approved account.",
        )
    if job_role is not None and not same_account_role_arn(job_role):
        _deny(
            findings,
            "batch_job_role_scope_invalid",
            job_address,
            "A Batch application role must be a known IAM role in the approved account.",
        )

    planned_role_arns = {
        role_values.get("arn")
        for role in resources
        if role.get("type") == "aws_iam_role"
        and isinstance((role_values := role.get("values")), dict)
        and isinstance(role_values.get("arn"), str)
    }
    role_scopes = (
        (
            environment_values.get("service_role") if environment_values else None,
            environment_address,
        ),
        (execution_role, job_address),
        (job_role, job_address),
    )
    for role_arn, role_address in role_scopes:
        if role_arn is not None and role_arn not in planned_role_arns:
            _review(
                findings,
                "batch_role_permissions_unverified",
                role_address,
                "A Batch role is in the approved account, but its effective trust and "
                "permissions are outside this plan.",
            )

    retry = job_values.get("retry_strategy")
    if not isinstance(retry, list) or len(retry) != 1 or not isinstance(retry[0], dict):
        _deny(
            findings,
            "batch_retry_strategy_invalid",
            job_address,
            "Batch jobs require one explicit bounded retry strategy.",
        )
    else:
        attempts = retry[0].get("attempts")
        if isinstance(attempts, bool) or not isinstance(attempts, int) or not 1 <= attempts <= 3:
            _deny(
                findings,
                "batch_retry_attempts_invalid",
                job_address,
                "Generated Batch jobs are limited to one through three attempts.",
            )
        evaluate_on_exit = retry[0].get("evaluate_on_exit", [])
        if evaluate_on_exit not in (None, []):
            _deny(
                findings,
                "batch_retry_filters_unsupported",
                job_address,
                "Custom Batch retry filters require a separately reviewed policy.",
            )

    timeout = job_values.get("timeout")
    if not isinstance(timeout, list) or len(timeout) != 1 or not isinstance(timeout[0], dict):
        _deny(
            findings,
            "batch_timeout_required",
            job_address,
            "Batch jobs require one explicit per-attempt timeout.",
        )
    else:
        seconds = timeout[0].get("attempt_duration_seconds")
        if isinstance(seconds, bool) or not isinstance(seconds, int) or not 60 <= seconds <= 3600:
            _deny(
                findings,
                "batch_timeout_out_of_bounds",
                job_address,
                "Generated Batch jobs are limited to a 60–3,600 second attempt timeout.",
            )

    environment = properties.get("environment", [])
    if not isinstance(environment, list):
        _deny(
            findings,
            "batch_environment_invalid",
            job_address,
            "Batch job environment variables must be a known list.",
        )
    else:
        for item in environment:
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("name"), str)
                or not isinstance(item.get("value"), str)
            ):
                _deny(
                    findings,
                    "batch_environment_invalid",
                    job_address,
                    "Batch environment entries must have known names and values.",
                )
                continue
            if re.search(r"(?i)(secret|password|token|credential|api.?key)", item["name"]):
                _deny(
                    findings,
                    "batch_plaintext_secret_environment_denied",
                    job_address,
                    "Secret-like values must not be placed in Batch plaintext environment "
                    "variables.",
                )
            if item["name"].upper().startswith("AWS_BATCH"):
                _deny(
                    findings,
                    "batch_reserved_environment_name_denied",
                    job_address,
                    "AWS_BATCH-prefixed environment names are reserved by the Batch service.",
                )

    network = properties.get("networkConfiguration")
    if network is not None:
        public_ip = network.get("assignPublicIp") if isinstance(network, dict) else None
        if (
            not isinstance(network, dict)
            or not isinstance(public_ip, str)
            or public_ip not in {"ENABLED", "DISABLED"}
        ):
            _deny(
                findings,
                "batch_public_ip_setting_invalid",
                job_address,
                "Batch public-IP assignment must be an explicit ENABLED or DISABLED value.",
            )
        elif public_ip == "ENABLED":
            _review(
                findings,
                "batch_public_ip_enabled_review",
                job_address,
                "This Fargate job receives a public IP; review network exposure and egress cost.",
            )


def _check_efs_file_systems(
    resources: tuple[dict[str, Any], ...], findings: list[PlanPolicyFinding]
) -> None:
    """Require encryption and the module's bounded EFS performance profile."""
    for item in resources:
        if item.get("type") != "aws_efs_file_system":
            continue
        address = item.get("address")
        values = item.get("values")
        if not isinstance(values, dict):
            _deny(
                findings,
                "efs_settings_invalid",
                address,
                "DavDeploy could not verify the required EFS file-system settings.",
            )
            continue

        if values.get("encrypted") is not True:
            _deny(
                findings,
                "efs_encryption_required",
                address,
                "Generated EFS file systems must encrypt data at rest.",
            )
        if values.get("performance_mode") != "generalPurpose":
            _deny(
                findings,
                "efs_performance_mode_unsupported",
                address,
                "Generated EFS file systems must use the reviewed General Purpose mode.",
            )
        if values.get("throughput_mode") != "bursting":
            _deny(
                findings,
                "efs_throughput_mode_unsupported",
                address,
                "Generated EFS file systems must use the reviewed Bursting throughput mode.",
            )


def _check_efs_nfs_ingress(
    resources: tuple[dict[str, Any], ...], findings: list[PlanPolicyFinding]
) -> None:
    """Require any planned NFS ingress to be TCP/2049 from a security group."""
    _check_security_group_port_ingress(
        resources, port=2049, service_name="NFS", finding_prefix="efs_nfs", findings=findings
    )


def _check_efs_mount_target_binding(
    document: dict[str, Any],
    resources: tuple[dict[str, Any], ...],
    findings: list[PlanPolicyFinding],
) -> None:
    """Bind EFS mount targets and NFS rules to the same planned security groups."""
    efs_file_systems = {
        item.get("address")
        for item in resources
        if item.get("type") == "aws_efs_file_system"
        and isinstance(item.get("address"), str)
    }
    if not efs_file_systems:
        return

    configured = _configured_resource_references(document)
    security_groups = {
        item.get("address")
        for item in resources
        if item.get("type") == "aws_security_group"
        and isinstance(item.get("address"), str)
    }
    mount_target_groups: dict[str, set[str]] = {}
    mount_targets_by_file_system: dict[str, set[str]] = {
        address: set() for address in efs_file_systems
    }
    for item in resources:
        if item.get("type") != "aws_efs_mount_target":
            continue
        address = item.get("address")
        if not isinstance(address, str):
            continue
        references = configured.get(address, ())
        file_system_refs = {
            file_system
            for file_system in efs_file_systems
            if _references_resource(references, file_system)
        }
        if len(file_system_refs) != 1:
            _deny(
                findings,
                "efs_mount_target_file_system_binding_invalid",
                address,
                "Each EFS mount target must reference exactly one same-plan file system.",
            )
        else:
            mount_targets_by_file_system[next(iter(file_system_refs))].add(address)

        group_refs = {
            security_group
            for security_group in security_groups
            if _references_resource(references, security_group)
        }
        if not group_refs:
            _deny(
                findings,
                "efs_mount_target_security_group_binding_invalid",
                address,
                "Each EFS mount target must reference a same-plan security group.",
            )
        mount_target_groups[address] = group_refs

    for file_system, targets in mount_targets_by_file_system.items():
        if not targets:
            _deny(
                findings,
                "efs_mount_target_missing",
                file_system,
                "Each generated EFS file system must have a same-plan mount target.",
            )

    nfs_target_groups: dict[str, set[str]] = {}
    for item in resources:
        kind = item.get("type")
        if kind == "aws_security_group":
            values = item.get("values")
            rules = values.get("ingress", []) if isinstance(values, dict) else []
            if not isinstance(rules, list):
                continue
            for rule in rules:
                if not isinstance(rule, dict) or not _rule_includes_port(rule, 2049):
                    continue
                address = item.get("address")
                if isinstance(address, str):
                    nfs_target_groups.setdefault(address, set()).add(address)
            continue
        if kind not in {
            "aws_security_group_rule",
            "aws_vpc_security_group_ingress_rule",
        }:
            continue
        values = item.get("values")
        if not isinstance(values, dict):
            continue
        if kind == "aws_security_group_rule" and values.get("type") != "ingress":
            continue
        protocol = values.get(
            "protocol" if kind == "aws_security_group_rule" else "ip_protocol"
        )
        if not _rule_includes_port(values, 2049, protocol=protocol):
            continue
        address = item.get("address")
        references = configured.get(address, ())
        target_groups = {
            security_group
            for security_group in security_groups
            if _references_resource(references, security_group)
        }
        if not target_groups:
            _deny(
                findings,
                "efs_nfs_ingress_target_binding_invalid",
                address,
                "NFS ingress must target a same-plan security group attached to an EFS mount target.",
            )
        nfs_target_groups[address] = target_groups

    attached_groups = {
        group
        for groups in mount_target_groups.values()
        for group in groups
    }
    bound_nfs_groups = {
        group for groups in nfs_target_groups.values() for group in groups
    }
    for security_group in attached_groups.difference(bound_nfs_groups):
        _deny(
            findings,
            "efs_nfs_ingress_missing",
            security_group,
            "Each EFS mount-target security group must have a same-plan TCP/2049 ingress rule.",
        )
    for address, groups in nfs_target_groups.items():
        if not groups.intersection(attached_groups):
            _deny(
                findings,
                "efs_nfs_ingress_target_mismatch",
                address,
                "NFS ingress must target a security group attached to a same-plan EFS mount target.",
            )


def _rule_includes_port(
    rule: dict[str, Any], port: int, *, protocol: Any = None
) -> bool:
    protocol = rule.get("protocol") if protocol is None else protocol
    from_port = _integer(rule.get("from_port"))
    to_port = _integer(rule.get("to_port"))
    return protocol == "-1" or (
        protocol == "tcp"
        and from_port is not None
        and to_port is not None
        and from_port <= port <= to_port
    )


def _check_redis_ingress(
    document: dict[str, Any],
    resources: tuple[dict[str, Any], ...],
    findings: list[PlanPolicyFinding],
) -> None:
    """Require Redis ingress to be TCP/6379 from a security group."""
    if is_container_blueprint_plan(resources):
        # The container blueprint's cache group admits Valkey from its own VPC
        # only; the container policy checks that exact rule.
        resources = tuple(item for item in resources if item.get("address") != "aws_security_group.cache_security")
    _check_security_group_port_ingress(
        resources, port=6379, service_name="Redis", finding_prefix="redis", findings=findings
    )
    configured = _configured_resource_references(document)
    redis_groups = tuple(
        resource.get("address")
        for resource in resources
        if resource.get("type") == "aws_security_group"
        and isinstance(resource.get("address"), str)
        and any(
            resource_ref == resource["address"]
            or resource_ref.startswith(f"{resource['address']}.")
            for item in resources
            if item.get("type") == "aws_elasticache_replication_group"
            for resource_ref in configured.get(item.get("address"), ())
        )
    )
    if not redis_groups:
        return
    for item in resources:
        if item.get("type") == "aws_security_group":
            values = item.get("values")
            rules = values.get("ingress", []) if isinstance(values, dict) else []
            if not isinstance(rules, list):
                continue
            for rule in rules:
                if not isinstance(rule, dict):
                    continue
                protocol = rule.get("protocol")
                from_port = _integer(rule.get("from_port"))
                to_port = _integer(rule.get("to_port"))
                includes_redis = protocol == "-1" or (
                    protocol == "tcp"
                    and from_port is not None
                    and to_port is not None
                    and from_port <= 6379 <= to_port
                )
                if includes_redis and item.get("address") not in redis_groups:
                    _deny(
                        findings,
                        "redis_ingress_group_binding_invalid",
                        item.get("address"),
                        "Redis ingress must attach to the security group used by the replication group.",
                    )
            continue
        if item.get("type") not in {
            "aws_vpc_security_group_ingress_rule",
            "aws_security_group_rule",
        }:
            continue
        values = item.get("values")
        if not isinstance(values, dict):
            continue
        if item.get("type") == "aws_security_group_rule" and values.get("type") != "ingress":
            continue
        protocol = values.get(
            "protocol" if item.get("type") == "aws_security_group_rule" else "ip_protocol"
        )
        from_port = _integer(values.get("from_port"))
        to_port = _integer(values.get("to_port"))
        if not (
            protocol == "-1"
            or protocol == "tcp"
            and from_port is not None
            and to_port is not None
            and from_port <= 6379 <= to_port
        ):
            continue
        references = configured.get(item.get("address"), ())
        if not any(
            _references_resource(references, group_address)
            for group_address in redis_groups
        ):
            _deny(
                findings,
                "redis_ingress_group_binding_invalid",
                item.get("address"),
                "Redis ingress must attach to the security group used by the replication group.",
            )


def _check_security_group_port_ingress(
    resources: tuple[dict[str, Any], ...],
    *,
    port: int,
    service_name: str,
    finding_prefix: str,
    findings: list[PlanPolicyFinding],
) -> None:
    """Require scoped source groups for exact single-port TCP service ingress."""
    for item in resources:
        kind = item.get("type")
        if kind not in {
            "aws_security_group",
            "aws_security_group_rule",
            "aws_vpc_security_group_ingress_rule",
        }:
            continue
        address = item.get("address")
        values = item.get("values")
        if not isinstance(values, dict):
            continue

        if kind == "aws_security_group":
            rules = values.get("ingress", [])
            legacy = True
        elif kind == "aws_security_group_rule":
            if values.get("type") != "ingress":
                continue
            rules = [values]
            legacy = True
        else:
            rules = [values]
            legacy = False
        if not isinstance(rules, list):
            _deny(
                findings,
                f"{finding_prefix}_ingress_unknown",
                address,
                f"The plan does not make {service_name} inbound access clear.",
            )
            continue

        for rule in rules:
            if not isinstance(rule, dict):
                _deny(
                    findings,
                    f"{finding_prefix}_ingress_unknown",
                    address,
                    f"The plan does not make {service_name} inbound access clear.",
                )
                continue
            protocol = rule.get("protocol" if legacy else "ip_protocol")
            from_port = _integer(rule.get("from_port"))
            to_port = _integer(rule.get("to_port"))
            if protocol == "-1":
                is_service_port = True
            elif protocol == "tcp" and from_port is not None and to_port is not None:
                is_service_port = from_port <= port <= to_port
            elif protocol is None or from_port is None or to_port is None:
                _deny(
                    findings,
                    f"{finding_prefix}_ingress_unknown",
                    address,
                    f"The plan does not make {service_name} inbound access clear.",
                )
                continue
            else:
                is_service_port = False
            if not is_service_port:
                continue

            source_fields = (
                ("source_security_group_id", "security_groups")
                if legacy
                else ("referenced_security_group_id",)
            )
            group_source = any(
                isinstance(rule.get(key), str)
                and bool(rule[key].strip())
                or isinstance(rule.get(key), list)
                and bool(rule[key])
                and all(isinstance(value, str) and value.strip() for value in rule[key])
                for key in source_fields
            )
            has_ip_source = any(
                rule.get(key) not in (None, "", [])
                for key in (
                    "cidr_ipv4",
                    "cidr_ipv6",
                    "cidr_blocks",
                    "ipv6_cidr_blocks",
                    "prefix_list_id",
                    "prefix_list_ids",
                )
            )
            if (
                protocol != "tcp"
                or from_port != port
                or to_port != port
                or not group_source
                or has_ip_source
                or rule.get("self") is True
            ):
                _deny(
                    findings,
                    f"{finding_prefix}_ingress_unsupported",
                    address,
                    f"{service_name} access must use exactly TCP port {port} from a security group.",
                )


def _check_elasticache_replication_groups(
    document: dict[str, Any],
    resources: tuple[dict[str, Any], ...],
    findings: list[PlanPolicyFinding],
) -> None:
    """Require the bounded, encrypted, AUTH-protected Redis module profile."""
    changes = {
        item.get("address"): item.get("change")
        for item in document.get("resource_changes", [])
        if isinstance(item, dict)
    }
    configured = _configured_resource_references(document)
    for item in resources:
        if item.get("type") != "aws_elasticache_replication_group":
            continue
        address = item.get("address")
        values = item.get("values")
        if not isinstance(values, dict):
            _deny(
                findings,
                "redis_settings_invalid",
                address,
                "DavDeploy could not verify the required Redis replication-group settings.",
            )
            continue

        if not isinstance(values.get("replication_group_id"), str) or not values[
            "replication_group_id"
        ].strip():
            _deny(
                findings,
                "redis_identity_invalid",
                address,
                "The Redis replication-group identity must be known and non-empty.",
            )
        exact_values = {
            "engine": ("redis", "redis_engine_unsupported"),
            "engine_version": ("7.1", "redis_engine_version_unsupported"),
            "node_type": ("cache.t4g.micro", "redis_node_type_unsupported"),
            "num_cache_clusters": (1, "redis_cluster_size_unsupported"),
            "port": (6379, "redis_port_unsupported"),
            "auth_token_update_strategy": ("SET", "redis_auth_strategy_unsupported"),
            "transit_encryption_mode": ("required", "redis_tls_mode_unsupported"),
            "automatic_failover_enabled": (False, "redis_failover_shape_unsupported"),
            "multi_az_enabled": (False, "redis_multi_az_shape_unsupported"),
        }
        for key, (expected, code) in exact_values.items():
            actual = values.get(key)
            if isinstance(expected, int) and not isinstance(expected, bool):
                matches = isinstance(actual, int) and not isinstance(actual, bool) and actual == expected
            else:
                matches = actual is expected if isinstance(expected, bool) else actual == expected
            if not matches:
                _deny(
                    findings,
                    code,
                    address,
                    "Generated Redis replication groups must use the module's reviewed bounded profile.",
                )

        if values.get("at_rest_encryption_enabled") is not True:
            _deny(
                findings,
                "redis_at_rest_encryption_required",
                address,
                "Generated Redis replication groups must encrypt data at rest.",
            )
        if values.get("transit_encryption_enabled") is not True:
            _deny(
                findings,
                "redis_transit_encryption_required",
                address,
                "Generated Redis replication groups must require encrypted client connections.",
            )

        token = values.get("auth_token")
        if (
            not isinstance(token, str)
            or not 16 <= len(token) <= 128
            or re.fullmatch(r"[A-Za-z0-9!&#$^<>-]{16,128}", token) is None
        ):
            _deny(
                findings,
                "redis_auth_token_invalid",
                address,
                "Generated Redis replication groups must have a valid AUTH token.",
            )

        change = changes.get(address)
        after_sensitive = change.get("after_sensitive") if isinstance(change, dict) else None
        if (
            not isinstance(after_sensitive, dict)
            or not _path_contains_unknown(after_sensitive, ("auth_token",))
        ):
            _deny(
                findings,
                "redis_auth_token_not_sensitive",
                address,
                "Redis AUTH token values must remain marked sensitive in the Terraform plan.",
            )

        if not isinstance(values.get("subnet_group_name"), str) or not values[
            "subnet_group_name"
        ].strip():
            _deny(
                findings,
                "redis_network_binding_invalid",
                address,
                "Redis replication groups must identify a known subnet group.",
            )
        references = configured.get(address, ())
        security_group_bound = any(
            resource.get("type") == "aws_security_group"
            and isinstance(resource.get("address"), str)
            and _references_resource(references, resource["address"])
            for resource in resources
        )
        subnet_group_bound = any(
            resource.get("type") == "aws_elasticache_subnet_group"
            and isinstance(resource.get("address"), str)
            and _references_resource(references, resource["address"])
            for resource in resources
        )
        if not security_group_bound or not subnet_group_bound:
            _deny(
                findings,
                "redis_network_binding_invalid",
                address,
                "Redis replication groups must reference same-plan subnet and security groups.",
            )


def _references_resource(references: tuple[str, ...], resource_address: Any) -> bool:
    if not isinstance(resource_address, str):
        return False
    return any(
        reference == resource_address or reference.startswith(f"{resource_address}.")
        for reference in references
    )


def _has_public_allow(policy: dict[str, Any]) -> bool:
    for statement in _statements(policy, require_resource=True, require_principal=True):
        if str(statement.get("Effect", "")).lower() != "allow":
            continue
        if "NotPrincipal" in statement:
            return True
        principal = statement.get("Principal")
        if principal == "*" or (
            isinstance(principal, dict)
            and any(value == "*" or isinstance(value, list) and "*" in value for value in principal.values())
        ):
            return True
    return False


def _has_unbounded_resource_allow(policy: dict[str, Any]) -> bool:
    return any(
        str(statement.get("Effect", "")).lower() == "allow"
        and "NotResource" in statement
        for statement in _statements(policy, require_resource=True)
    )


def _has_unbounded_resource_arn_allow(
    policy: dict[str, Any], service: str
) -> bool:
    return any(
        str(statement.get("Effect", "")).lower() == "allow"
        and any(
            _unbounded_data_resource(resource, service)
            for resource in _string_list(statement.get("Resource"))
        )
        for statement in _statements(policy, require_resource=True)
    )


def _has_not_action_allow(policy: dict[str, Any]) -> bool:
    return any(
        str(statement.get("Effect", "")).lower() == "allow"
        and "NotAction" in statement
        for statement in _statements(policy, require_resource=True)
    )


def _has_unverified_resource_policy_principal(
    policy: dict[str, Any], expected_account_id: str
) -> bool:
    service_pattern = r"[a-z0-9-]+(?:\.[a-z0-9-]+)*\.amazonaws\.com(?:\.cn)?"
    for statement in _statements(policy, require_resource=True, require_principal=True):
        if str(statement.get("Effect", "")).lower() != "allow" or "NotPrincipal" in statement:
            continue
        principal = statement.get("Principal")
        if principal == "*":
            continue
        principals = principal if isinstance(principal, dict) else {"AWS": principal}
        for principal_type, raw_values in principals.items():
            values = _string_list(raw_values)
            if not values or any("*" in value or "?" in value for value in values):
                return True
            if principal_type == "AWS":
                if any(
                    not _is_same_account_principal(value, expected_account_id)
                    for value in values
                ):
                    return True
            elif principal_type == "Service":
                if any(not re.fullmatch(service_pattern, value) for value in values):
                    return True
            else:
                return True
    return False


def _check_sqs_queue_policies(
    resources: tuple[dict[str, Any], ...],
    findings: list[PlanPolicyFinding],
    expected_account_id: str,
) -> None:
    for item in resources:
        if item.get("type") != "aws_sqs_queue_policy":
            continue
        values = item.get("values")
        if not isinstance(values, dict):
            _deny(
                findings,
                "sqs_policy_unknown",
                item.get("address"),
                "The queue access policy is missing or unknown.",
            )
            continue
        address = item.get("address")
        policy = _json_document(values.get("policy"), findings, address)
        if policy is not None:
            if _has_public_allow(policy):
                _deny(
                    findings,
                    "sqs_public_policy_denied",
                    address,
                    "The plan grants public or unbounded access to an SQS queue.",
                )
            elif _has_unverified_resource_policy_principal(
                policy, expected_account_id
            ):
                _deny(
                    findings,
                    "sqs_unverified_policy_principal_denied",
                    address,
                    "The queue policy names an external or unverified principal.",
                )
            elif _has_not_action_allow(policy):
                _deny(
                    findings,
                    "sqs_not_action_policy_denied",
                    address,
                    "The queue policy uses an inverse action scope that cannot be safely bounded.",
                )
            elif _has_unbounded_resource_allow(policy):
                _deny(
                    findings,
                    "sqs_not_resource_policy_denied",
                    address,
                    "The queue policy uses an inverse resource scope that cannot be safely bounded.",
                )
            elif _has_unbounded_resource_arn_allow(policy, "sqs"):
                _deny(
                    findings,
                    "sqs_resource_arn_unbounded",
                    address,
                    "The queue policy resource must use a complete, bounded SQS ARN.",
                )


def _sns_topic_arn(name: Any, account_id: str, region: str) -> str | None:
    if not isinstance(name, str) or not re.fullmatch(
        r"(?=.{1,256}\Z)[A-Za-z0-9_-]+(?:\.fifo)?", name
    ):
        return None
    return (
        f"arn:{_sqs_partition_for_region(region)}:sns:{region}:"
        f"{account_id}:{name}"
    )


def _sqs_queue_url(name: Any, account_id: str, region: str) -> str | None:
    if _sqs_queue_arn(name, account_id, region) is None:
        return None
    partition = _sqs_partition_for_region(region)
    if partition not in {"aws", "aws-us-gov", "aws-cn"}:
        return None
    domain = "amazonaws.com.cn" if partition == "aws-cn" else "amazonaws.com"
    return f"https://sqs.{region}.{domain}/{account_id}/{name}"


def _sqs_policy_queue_arn(queue_urls: dict[str, str], queue_url: Any) -> str | None:
    return queue_urls.get(queue_url) if isinstance(queue_url, str) else None


def _sqs_action_may_send(action: Any) -> bool:
    actions = _string_list(action)
    return any(
        fnmatchcase("sqs:sendmessage", item.lower())
        for item in actions
    )


def _valid_sns_sqs_send_statement(
    statement: dict[str, Any],
    *,
    queue_arn: str,
    topic_arn: str,
    account_id: str,
) -> bool:
    return (
        statement.get("Effect") == "Allow"
        and statement.get("Principal") == {"Service": "sns.amazonaws.com"}
        and statement.get("Action") == "sqs:SendMessage"
        and statement.get("Resource") == queue_arn
        and statement.get("Condition")
        == {
            "ArnEquals": {"aws:SourceArn": topic_arn},
            "StringEquals": {"aws:SourceAccount": account_id},
        }
    )


def _check_sns_sqs_subscription_bindings(
    resources: tuple[dict[str, Any], ...],
    findings: list[PlanPolicyFinding],
    expected_account_id: str,
    expected_region: str,
) -> None:
    """Bind planned SNS-to-SQS subscriptions to one exact, conditional send grant."""
    topics: set[str] = set()
    for item in resources:
        if item.get("type") != "aws_sns_topic":
            continue
        values = item.get("values")
        name = values.get("name") if isinstance(values, dict) else None
        address = item.get("address")
        derived_arn = _sns_topic_arn(name, expected_account_id, expected_region)
        arn = values.get("arn") if isinstance(values, dict) else None
        if derived_arn is not None and arn in (None, derived_arn):
            topics.add(derived_arn)
        elif derived_arn is not None:
            _deny(
                findings,
                "sns_topic_identity_invalid",
                address,
                "The planned SNS topic does not match the trusted account, region, and topic name.",
            )

    queues: set[str] = set()
    queue_urls: dict[str, str] = {}
    for item in resources:
        if item.get("type") != "aws_sqs_queue":
            continue
        values = item.get("values")
        name = values.get("name") if isinstance(values, dict) else None
        address = item.get("address")
        derived_arn = _sqs_queue_arn(name, expected_account_id, expected_region)
        arn = values.get("arn") if isinstance(values, dict) else None
        if derived_arn is not None and arn in (None, derived_arn):
            queues.add(derived_arn)
            derived_url = _sqs_queue_url(name, expected_account_id, expected_region)
            if derived_url is not None:
                queue_urls[derived_url] = derived_arn

    subscriptions = [
        item for item in resources if item.get("type") == "aws_sns_topic_subscription"
    ]
    subscription_pairs: set[tuple[str, str]] = set()
    for subscription in subscriptions:
        address = subscription.get("address")
        values = subscription.get("values")
        if not isinstance(values, dict) or values.get("protocol") != "sqs":
            _deny(
                findings,
                "sns_subscription_protocol_unsupported",
                address,
                "Only a known SNS-to-SQS subscription protocol is supported by this plan policy.",
            )
            continue

        topic_arn = values.get("topic_arn")
        queue_arn = values.get("endpoint")
        if not isinstance(topic_arn, str) or topic_arn not in topics:
            _deny(
                findings,
                "sns_subscription_topic_unplanned",
                address,
                "The SNS subscription must name one exact topic in the trusted plan account and region.",
            )
            continue
        if not isinstance(queue_arn, str) or queue_arn not in queues:
            _deny(
                findings,
                "sns_subscription_queue_unplanned",
                address,
                "The SNS subscription must target one exact SQS queue in the trusted plan account and region.",
            )
            continue

        pair = (topic_arn, queue_arn)
        if pair in subscription_pairs:
            _deny(
                findings,
                "sns_subscription_duplicate",
                address,
                "A topic and queue may have only one planned subscription pair.",
            )
            continue
        subscription_pairs.add(pair)

        matching_policies: list[dict[str, Any]] = []
        for policy_item in resources:
            if policy_item.get("type") != "aws_sqs_queue_policy":
                continue
            policy_values = policy_item.get("values")
            if not isinstance(policy_values, dict):
                continue
            policy_queue = _sqs_policy_queue_arn(
                queue_urls, policy_values.get("queue_url")
            )
            if policy_queue != queue_arn:
                continue
            policy = _json_document(
                policy_values.get("policy"), findings, policy_item.get("address")
            )
            if policy is None:
                continue
            for statement in _statements(policy, require_resource=True, require_principal=True):
                if str(statement.get("Effect", "")).lower() != "allow":
                    continue
                principal = statement.get("Principal")
                if not (
                    isinstance(principal, dict)
                    and "sns.amazonaws.com" in _string_list(principal.get("Service"))
                ):
                    continue
                resources_in_statement = _string_list(statement.get("Resource"))
                targets_queue = any(
                    fnmatchcase(queue_arn, resource_arn)
                    for resource_arn in resources_in_statement
                )
                if not targets_queue or not _sqs_action_may_send(statement.get("Action")):
                    continue
                matching_policies.append(
                    {
                        "statement": statement,
                        "queue_arn": queue_arn,
                        "address": policy_item.get("address"),
                    }
                )

        valid = [
            item
            for item in matching_policies
            if _valid_sns_sqs_send_statement(
                item["statement"],
                queue_arn=queue_arn,
                topic_arn=topic_arn,
                account_id=expected_account_id,
            )
        ]
        if len(matching_policies) != 1 or len(valid) != 1:
            _deny(
                findings,
                "sns_sqs_policy_binding_invalid",
                address,
                "The subscribed queue needs one exact SNS SendMessage grant with matching source ARN and account conditions.",
            )

    for policy_item in resources:
        if policy_item.get("type") != "aws_sqs_queue_policy":
            continue
        values = policy_item.get("values")
        if not isinstance(values, dict):
            continue
        policy_queue = _sqs_policy_queue_arn(queue_urls, values.get("queue_url"))
        policy = _json_document(values.get("policy"), findings, policy_item.get("address"))
        if policy is None:
            continue
        for statement in _statements(policy, require_resource=True, require_principal=True):
            principal = statement.get("Principal")
            sns_principal = (
                isinstance(principal, dict)
                and "sns.amazonaws.com" in _string_list(principal.get("Service"))
            )
            if (
                not sns_principal
                or str(statement.get("Effect", "")).lower() != "allow"
                or not _sqs_action_may_send(statement.get("Action"))
            ):
                continue
            resources_in_statement = _string_list(statement.get("Resource"))
            condition = statement.get("Condition")
            arn_equals = condition.get("ArnEquals") if isinstance(condition, dict) else None
            topic_arn = (
                arn_equals.get("aws:SourceArn")
                if isinstance(arn_equals, dict)
                else None
            )
            queue_arns = [
                resource_arn
                for resource_arn in resources_in_statement
                if resource_arn in queues and resource_arn == policy_queue
            ]
            if (
                len(queue_arns) != 1
                or not isinstance(topic_arn, str)
                or topic_arn not in topics
                or (topic_arn, queue_arns[0]) not in subscription_pairs
                or not _valid_sns_sqs_send_statement(
                    statement,
                    queue_arn=queue_arns[0] if len(queue_arns) == 1 else "",
                    topic_arn=topic_arn if isinstance(topic_arn, str) else "",
                    account_id=expected_account_id,
                )
            ):
                _deny(
                    findings,
                    "sns_sqs_policy_binding_invalid",
                    policy_item.get("address"),
                    "SNS may send to SQS only through one exact planned topic, queue, and subscription with source conditions.",
                )


def _event_bus_name(value: Any, account_id: str, region: str) -> str | None:
    if value is None:
        return "default"
    if not isinstance(value, str):
        return None
    name_pattern = r"(?=.{1,256}\Z)[A-Za-z0-9_.-]+"
    if re.fullmatch(name_pattern, value):
        return value
    expected_prefix = (
        f"arn:{_sqs_partition_for_region(region)}:events:{region}:"
        f"{account_id}:event-bus/"
    )
    if value.startswith(expected_prefix):
        name = value[len(expected_prefix) :]
        return name if re.fullmatch(name_pattern, name) else None
    return None


def _event_rule_arn(name: Any, event_bus: str, account_id: str, region: str) -> str | None:
    if not isinstance(name, str) or not re.fullmatch(
        r"(?=.{1,64}\Z)[A-Za-z0-9_.-]+", name
    ):
        return None
    suffix = name if event_bus == "default" else f"{event_bus}/{name}"
    return (
        f"arn:{_sqs_partition_for_region(region)}:events:{region}:"
        f"{account_id}:rule/{suffix}"
    )


def _valid_eventbridge_sqs_send_statement(
    statement: dict[str, Any],
    *,
    queue_arn: str,
    rule_arn: str,
    account_id: str,
) -> bool:
    condition = {"ArnEquals": {"aws:SourceArn": rule_arn}}
    condition_with_account = {
        **condition,
        "StringEquals": {"aws:SourceAccount": account_id},
    }
    return (
        statement.get("Effect") == "Allow"
        and statement.get("Principal") == {"Service": "events.amazonaws.com"}
        and statement.get("Action") == "sqs:SendMessage"
        and statement.get("Resource") == queue_arn
        and statement.get("Condition") in (condition, condition_with_account)
    )


def _single_nested_plan_block(value: Any) -> dict[str, Any] | None:
    if isinstance(value, dict):
        return value
    if isinstance(value, list) and len(value) == 1 and isinstance(value[0], dict):
        return value[0]
    return None


def _eventbridge_sqs_send_statements(
    resources: tuple[dict[str, Any], ...],
    findings: list[PlanPolicyFinding],
    queue_urls: dict[str, str],
    queue_arn: str,
) -> list[dict[str, Any]]:
    matching: list[dict[str, Any]] = []
    for policy_item in resources:
        if policy_item.get("type") != "aws_sqs_queue_policy":
            continue
        policy_values = policy_item.get("values")
        if not isinstance(policy_values, dict):
            continue
        if _sqs_policy_queue_arn(queue_urls, policy_values.get("queue_url")) != queue_arn:
            continue
        policy = _json_document(
            policy_values.get("policy"), findings, policy_item.get("address")
        )
        if policy is None:
            continue
        for statement in _statements(policy, require_resource=True, require_principal=True):
            principal = statement.get("Principal")
            is_eventbridge = (
                isinstance(principal, dict)
                and "events.amazonaws.com" in _string_list(principal.get("Service"))
            )
            resources_in_statement = _string_list(statement.get("Resource"))
            if (
                is_eventbridge
                and str(statement.get("Effect", "")).lower() == "allow"
                and _sqs_action_may_send(statement.get("Action"))
                and any(
                    fnmatchcase(queue_arn, resource_arn)
                    for resource_arn in resources_in_statement
                )
            ):
                matching.append(statement)
    return matching


def _check_eventbridge_sqs_bindings(
    resources: tuple[dict[str, Any], ...],
    findings: list[PlanPolicyFinding],
    expected_account_id: str,
    expected_region: str,
) -> None:
    """Bind EventBridge SQS targets to exact planned rules and queue grants."""
    bus_names = {"default"}
    for item in resources:
        if item.get("type") != "aws_cloudwatch_event_bus":
            continue
        values = item.get("values")
        name = values.get("name") if isinstance(values, dict) else None
        if not isinstance(name, str) or not re.fullmatch(
            r"(?=.{1,256}\Z)[A-Za-z0-9_.-]+", name
        ):
            continue
        expected_arn = (
            f"arn:{_sqs_partition_for_region(expected_region)}:events:"
            f"{expected_region}:{expected_account_id}:event-bus/{name}"
        )
        planned_arn = values.get("arn") if isinstance(values, dict) else None
        if planned_arn not in (None, expected_arn):
            _deny(
                findings,
                "eventbridge_bus_identity_invalid",
                item.get("address"),
                "The planned EventBridge bus does not match the trusted account, region, and bus name.",
            )
            continue
        bus_names.add(name)

    rules: dict[tuple[str, str], str] = {}
    for item in resources:
        if item.get("type") != "aws_cloudwatch_event_rule":
            continue
        values = item.get("values")
        if not isinstance(values, dict):
            continue
        event_bus = _event_bus_name(
            values.get("event_bus_name"), expected_account_id, expected_region
        )
        rule_arn = _event_rule_arn(
            values.get("name"), event_bus or "", expected_account_id, expected_region
        )
        if event_bus is None or event_bus not in bus_names or rule_arn is None:
            continue
        planned_arn = values.get("arn")
        if planned_arn not in (None, rule_arn):
            _deny(
                findings,
                "eventbridge_rule_identity_invalid",
                item.get("address"),
                "The planned EventBridge rule does not match the trusted account, region, bus, and rule name.",
            )
            continue
        key = (event_bus, values["name"])
        if key in rules:
            _deny(
                findings,
                "eventbridge_rule_duplicate",
                item.get("address"),
                "An EventBridge bus and rule name may appear only once in the plan.",
            )
            continue
        rules[key] = rule_arn

    queues: set[str] = set()
    queue_names: dict[str, str] = {}
    queue_urls: dict[str, str] = {}
    for item in resources:
        if item.get("type") != "aws_sqs_queue":
            continue
        values = item.get("values")
        if not isinstance(values, dict):
            continue
        queue_arn = _sqs_queue_arn(
            values.get("name"), expected_account_id, expected_region
        )
        if queue_arn is None or values.get("arn") not in (None, queue_arn):
            continue
        queue_url = _sqs_queue_url(
            values.get("name"), expected_account_id, expected_region
        )
        queues.add(queue_arn)
        if queue_url is not None:
            queue_urls[queue_url] = queue_arn
        queue_names[queue_arn] = values["name"]

    target_pairs: set[tuple[str, str]] = set()
    for target in resources:
        if target.get("type") != "aws_cloudwatch_event_target":
            continue
        values = target.get("values")
        if not isinstance(values, dict):
            _deny(
                findings,
                "eventbridge_target_unknown",
                target.get("address"),
                "The EventBridge target must have known rule, bus, and destination values.",
            )
            continue
        target_arn = values.get("arn")
        if target_arn is None:
            _deny(
                findings,
                "eventbridge_target_unknown",
                target.get("address"),
                "The EventBridge target destination must be known before policy review.",
            )
            continue
        if not isinstance(target_arn, str) or not target_arn.startswith("arn:"):
            _deny(
                findings,
                "eventbridge_target_identity_invalid",
                target.get("address"),
                "The EventBridge target destination must be a known ARN.",
            )
            continue
        if ":sqs:" not in target_arn:
            continue

        event_bus = _event_bus_name(
            values.get("event_bus_name"), expected_account_id, expected_region
        )
        rule_name = values.get("rule")
        rule_arn = (
            rules.get((event_bus, rule_name))
            if event_bus is not None and isinstance(rule_name, str)
            else None
        )
        if rule_arn is None:
            _deny(
                findings,
                "eventbridge_target_rule_unplanned",
                target.get("address"),
                "An SQS target must name one exact EventBridge rule and bus in the plan.",
            )
            continue
        if target_arn not in queues:
            _deny(
                findings,
                "eventbridge_sqs_queue_unplanned",
                target.get("address"),
                "An EventBridge SQS target must use one exact queue in the trusted plan account and region.",
            )
            continue
        if values.get("role_arn"):
            _deny(
                findings,
                "eventbridge_sqs_role_unsupported",
                target.get("address"),
                "This policy supports direct EventBridge-to-SQS resource grants, not target execution roles.",
            )
            continue

        pair = (rule_arn, target_arn)
        if pair in target_pairs:
            _deny(
                findings,
                "eventbridge_target_duplicate",
                target.get("address"),
                "An EventBridge rule may target a given SQS queue only once in this plan.",
            )
            continue
        target_pairs.add(pair)
        matching = _eventbridge_sqs_send_statements(
            resources, findings, queue_urls, target_arn
        )
        valid = [
            statement
            for statement in matching
            if _valid_eventbridge_sqs_send_statement(
                statement,
                queue_arn=target_arn,
                rule_arn=rule_arn,
                account_id=expected_account_id,
            )
        ]
        if len(matching) != 1 or len(valid) != 1:
            _deny(
                findings,
                "eventbridge_sqs_policy_binding_invalid",
                target.get("address"),
                "The target queue needs one exact EventBridge SendMessage grant with the matching rule source ARN.",
            )

        retry_policy = _single_nested_plan_block(values.get("retry_policy"))
        retry_attempts = (
            retry_policy.get("maximum_retry_attempts")
            if retry_policy is not None
            else None
        )
        maximum_age = (
            retry_policy.get("maximum_event_age_in_seconds")
            if retry_policy is not None
            else None
        )
        if (
            type(retry_attempts) is not int
            or not 0 <= retry_attempts <= 185
            or type(maximum_age) is not int
            or not 60 <= maximum_age <= 86400
        ):
            _deny(
                findings,
                "eventbridge_retry_policy_invalid",
                target.get("address"),
                "An SQS target needs known retry attempts from 0 to 185 and maximum event age from 60 to 86400 seconds.",
            )

        dead_letter_config = _single_nested_plan_block(
            values.get("dead_letter_config")
        )
        dead_letter_arn = (
            dead_letter_config.get("arn")
            if dead_letter_config is not None
            else None
        )
        if (
            not isinstance(dead_letter_arn, str)
            or dead_letter_arn not in queues
            or dead_letter_arn == target_arn
            or queue_names.get(dead_letter_arn, "").endswith(".fifo")
        ):
            _deny(
                findings,
                "eventbridge_dlq_invalid",
                target.get("address"),
                "An SQS target needs a distinct planned standard queue for its dead-letter destination.",
            )
        else:
            dead_letter_pair = (rule_arn, dead_letter_arn)
            if dead_letter_pair in target_pairs:
                _deny(
                    findings,
                    "eventbridge_target_duplicate",
                    target.get("address"),
                    "An EventBridge rule may target a given SQS queue only once in this plan.",
                )
            else:
                target_pairs.add(dead_letter_pair)
            dead_letter_grants = _eventbridge_sqs_send_statements(
                resources, findings, queue_urls, dead_letter_arn
            )
            valid_dead_letter_grants = [
                statement
                for statement in dead_letter_grants
                if _valid_eventbridge_sqs_send_statement(
                    statement,
                    queue_arn=dead_letter_arn,
                    rule_arn=rule_arn,
                    account_id=expected_account_id,
                )
            ]
            if len(dead_letter_grants) != 1 or len(valid_dead_letter_grants) != 1:
                _deny(
                    findings,
                    "eventbridge_dlq_policy_binding_invalid",
                    target.get("address"),
                    "The dead-letter queue needs one exact EventBridge SendMessage grant with the matching rule source ARN.",
                )

    for policy_item in resources:
        if policy_item.get("type") != "aws_sqs_queue_policy":
            continue
        values = policy_item.get("values")
        if not isinstance(values, dict):
            continue
        policy_queue = _sqs_policy_queue_arn(queue_urls, values.get("queue_url"))
        policy = _json_document(values.get("policy"), findings, policy_item.get("address"))
        if policy is None:
            continue
        for statement in _statements(policy, require_resource=True, require_principal=True):
            principal = statement.get("Principal")
            is_eventbridge = (
                isinstance(principal, dict)
                and "events.amazonaws.com" in _string_list(principal.get("Service"))
            )
            if (
                not is_eventbridge
                or str(statement.get("Effect", "")).lower() != "allow"
                or not _sqs_action_may_send(statement.get("Action"))
            ):
                continue
            source = statement.get("Condition")
            arn_equals = source.get("ArnEquals") if isinstance(source, dict) else None
            rule_arn = arn_equals.get("aws:SourceArn") if isinstance(arn_equals, dict) else None
            resource_arns = _string_list(statement.get("Resource"))
            matching_queues = [
                arn for arn in resource_arns if arn in queues and arn == policy_queue
            ]
            if (
                len(matching_queues) != 1
                or not isinstance(rule_arn, str)
                or (rule_arn, matching_queues[0]) not in target_pairs
                or not _valid_eventbridge_sqs_send_statement(
                    statement,
                    queue_arn=matching_queues[0] if len(matching_queues) == 1 else "",
                    rule_arn=rule_arn if isinstance(rule_arn, str) else "",
                    account_id=expected_account_id,
                )
            ):
                _deny(
                    findings,
                    "eventbridge_sqs_policy_binding_invalid",
                    policy_item.get("address"),
                    "EventBridge may send to SQS only through an exact planned rule, queue, and target.",
                )


def _check_sqs_queue_encryption(
    resources: tuple[dict[str, Any], ...], findings: list[PlanPolicyFinding]
) -> None:
    for item in resources:
        if item.get("type") != "aws_sqs_queue":
            continue
        values = item.get("values")
        address = item.get("address")
        if not isinstance(values, dict):
            _deny(
                findings,
                "sqs_queue_encryption_unknown",
                address,
                "The plan does not show whether the SQS queue uses server-side encryption.",
            )
        elif values.get("sqs_managed_sse_enabled") is not True:
            _deny(
                findings,
                "sqs_queue_encryption_required",
                address,
                "The SQS queue must enable SQS-managed server-side encryption.",
            )


def _check_ecr_repositories(
    resources: tuple[dict[str, Any], ...],
    findings: list[PlanPolicyFinding],
    *,
    allowed_force_delete_addresses: frozenset[str] = frozenset(),
) -> None:
    for item in resources:
        if item.get("type") != "aws_ecr_repository":
            continue
        address = item.get("address")
        values = item.get("values")
        if not isinstance(values, dict):
            _deny(
                findings,
                "ecr_repository_configuration_unknown",
                address,
                "The plan does not show the ECR repository safety settings.",
            )
            continue

        if values.get("image_tag_mutability") != "IMMUTABLE":
            _deny(
                findings,
                "ecr_image_tags_must_be_immutable",
                address,
                "ECR image tags must be immutable so a published tag cannot be overwritten.",
            )

        scanning = values.get("image_scanning_configuration")
        if (
            not isinstance(scanning, list)
            or len(scanning) != 1
            or not isinstance(scanning[0], dict)
            or scanning[0].get("scan_on_push") is not True
        ):
            _deny(
                findings,
                "ecr_scan_on_push_required",
                address,
                "The ECR repository must declare scan-on-push enabled.",
            )

        encryption = values.get("encryption_configuration")
        if (
            not isinstance(encryption, list)
            or len(encryption) != 1
            or not isinstance(encryption[0], dict)
            or encryption[0].get("encryption_type") != "AES256"
        ):
            _deny(
                findings,
                "ecr_encryption_required",
                address,
                "Only ECR AES256 repository encryption is currently supported by this policy.",
            )

        if values.get("force_delete") is True and address in allowed_force_delete_addresses:
            _review(
                findings,
                "ecr_force_delete_pilot_review",
                address,
                "This DavDeploy-managed image repository is deleted with its images at teardown, within its verified tagged scope.",
            )
        elif values.get("force_delete") is not False:
            _deny(
                findings,
                "ecr_force_delete_denied",
                address,
                "ECR repositories cannot use force_delete because it removes stored images with the repository.",
            )


def _check_kms_keys(
    resources: tuple[dict[str, Any], ...], findings: list[PlanPolicyFinding]
) -> None:
    for item in resources:
        if item.get("type") != "aws_kms_key":
            continue
        address = item.get("address")
        values = item.get("values")
        if not isinstance(values, dict):
            _deny(
                findings,
                "kms_key_configuration_unknown",
                address,
                "The plan does not show the KMS key safety settings.",
            )
            continue

        requirements = (
            (
                "customer_master_key_spec",
                "SYMMETRIC_DEFAULT",
                "kms_key_must_be_symmetric",
                "Only symmetric-default KMS keys are currently supported.",
            ),
            (
                "key_usage",
                "ENCRYPT_DECRYPT",
                "kms_key_usage_invalid",
                "KMS keys must use ENCRYPT_DECRYPT usage.",
            ),
            (
                "enable_key_rotation",
                True,
                "kms_key_rotation_required",
                "KMS key material rotation must be enabled.",
            ),
            (
                "deletion_window_in_days",
                30,
                "kms_key_deletion_window_too_short",
                "KMS keys must use the maximum 30-day deletion waiting period.",
            ),
            (
                "multi_region",
                False,
                "kms_multi_region_unsupported",
                "Multi-Region KMS keys are unsupported by the current policy.",
            ),
        )
        for attribute, expected, code, message in requirements:
            actual = values.get(attribute)
            if actual != expected or isinstance(actual, bool) != isinstance(expected, bool):
                _deny(findings, code, address, message)


def _check_ssm_parameters(
    resources: tuple[dict[str, Any], ...], findings: list[PlanPolicyFinding]
) -> None:
    for item in resources:
        if item.get("type") != "aws_ssm_parameter":
            continue
        address = item.get("address")
        values = item.get("values")
        if not isinstance(values, dict):
            _deny(
                findings,
                "ssm_parameter_configuration_unknown",
                address,
                "The plan does not show the parameter encryption and tier settings.",
            )
            continue

        # The container worker's parameters hold endpoints and a secret's ARN,
        # not secrets; the container policy checks their exact shape.
        if values.get("type") != "SecureString" and not (
            address in worker_parameter_references() and is_container_blueprint_plan(resources)
        ):
            _deny(
                findings,
                "ssm_parameter_secure_string_required",
                address,
                "Parameters from this module must use SecureString encryption.",
            )
        if values.get("tier") != "Standard":
            _deny(
                findings,
                "ssm_parameter_standard_tier_required",
                address,
                "Only Standard-tier parameters are currently supported by this policy.",
            )

        key_id = values.get("key_id")
        # AWS reports no key as "" for a plain String parameter.
        if key_id == "" and values.get("type") == "String":
            key_id = None
        if key_id is not None and (not isinstance(key_id, str) or not key_id.strip()):
            _deny(
                findings,
                "ssm_parameter_kms_key_invalid",
                address,
                "A custom KMS key reference must be a known non-empty string.",
            )


def _check_opensearch_domains(
    resources: tuple[dict[str, Any], ...], findings: list[PlanPolicyFinding]
) -> None:
    for item in resources:
        if item.get("type") != "aws_opensearch_domain":
            continue
        address = item.get("address")
        values = item.get("values")
        if not isinstance(values, dict):
            _deny(
                findings,
                "opensearch_configuration_unknown",
                address,
                "The plan does not show the OpenSearch domain safety settings.",
            )
            continue

        if values.get("engine_version") != "OpenSearch_2.11":
            _deny(
                findings,
                "opensearch_engine_version_unsupported",
                address,
                "Only the module's reviewed OpenSearch_2.11 engine setting is supported.",
            )

        cluster = _single_plan_block(values, "cluster_config")
        if cluster is None:
            _deny(
                findings,
                "opensearch_cluster_configuration_invalid",
                address,
                "The OpenSearch cluster must have one known cluster configuration block.",
            )
        else:
            if cluster.get("instance_type") != "t3.small.search":
                _deny(
                    findings,
                    "opensearch_instance_type_unsupported",
                    address,
                    "Only the module's bounded t3.small.search instance shape is supported.",
                )
            if cluster.get("instance_count") != 1 or isinstance(
                cluster.get("instance_count"), bool
            ):
                _deny(
                    findings,
                    "opensearch_instance_count_unsupported",
                    address,
                    "Only a single OpenSearch data node is covered by this policy.",
                )
            if cluster.get("zone_awareness_enabled") is not False:
                _deny(
                    findings,
                    "opensearch_zone_awareness_unsupported",
                    address,
                    "Multi-AZ OpenSearch configurations require separate cost and recovery review.",
                )

        ebs = _single_plan_block(values, "ebs_options")
        if ebs is None:
            _deny(
                findings,
                "opensearch_ebs_configuration_invalid",
                address,
                "The OpenSearch domain must have one known EBS configuration block.",
            )
        else:
            if ebs.get("ebs_enabled") is not True:
                _deny(
                    findings,
                    "opensearch_ebs_required",
                    address,
                    "The reviewed OpenSearch module requires EBS-backed storage.",
                )
            if ebs.get("volume_type") != "gp3":
                _deny(
                    findings,
                    "opensearch_volume_type_unsupported",
                    address,
                    "Only gp3 OpenSearch storage is covered by this policy.",
                )
            if ebs.get("volume_size") != 10 or isinstance(ebs.get("volume_size"), bool):
                _deny(
                    findings,
                    "opensearch_volume_size_unsupported",
                    address,
                    "Only the module's 10 GiB OpenSearch volume is covered by this policy.",
                )

        vpc = _single_plan_block(values, "vpc_options")
        if (
            vpc is None
            or not isinstance(vpc.get("subnet_ids"), list)
            or not vpc.get("subnet_ids")
            or not isinstance(vpc.get("security_group_ids"), list)
            or not vpc.get("security_group_ids")
        ):
            _deny(
                findings,
                "opensearch_vpc_required",
                address,
                "OpenSearch domains must use the reviewed VPC networking mode.",
            )

        encryption = _single_plan_block(values, "encrypt_at_rest")
        if encryption is None or encryption.get("enabled") is not True:
            _deny(
                findings,
                "opensearch_at_rest_encryption_required",
                address,
                "OpenSearch encryption at rest must be enabled.",
            )

        node_encryption = _single_plan_block(values, "node_to_node_encryption")
        if node_encryption is None or node_encryption.get("enabled") is not True:
            _deny(
                findings,
                "opensearch_node_encryption_required",
                address,
                "OpenSearch node-to-node encryption must be enabled.",
            )

        endpoint = _single_plan_block(values, "domain_endpoint_options")
        if endpoint is None or endpoint.get("enforce_https") is not True:
            _deny(
                findings,
                "opensearch_https_required",
                address,
                "OpenSearch domain endpoints must require HTTPS.",
            )
        elif endpoint.get("tls_security_policy") != "Policy-Min-TLS-1-2-2019-07":
            _deny(
                findings,
                "opensearch_tls_policy_unsupported",
                address,
                "OpenSearch endpoints must use the reviewed TLS 1.2 policy.",
            )


def _single_plan_block(values: dict[str, Any], name: str) -> dict[str, Any] | None:
    blocks = values.get(name)
    if not isinstance(blocks, list) or len(blocks) != 1 or not isinstance(blocks[0], dict):
        return None
    return blocks[0]


def _check_acm_certificates(
    resources: tuple[dict[str, Any], ...], findings: list[PlanPolicyFinding]
) -> None:
    for item in resources:
        if item.get("type") != "aws_acm_certificate":
            continue
        address = item.get("address")
        values = item.get("values")
        if not isinstance(values, dict):
            _deny(
                findings,
                "acm_certificate_configuration_unknown",
                address,
                "The plan does not show the certificate request safety settings.",
            )
            continue

        domain_name = values.get("domain_name")
        if not isinstance(domain_name, str) or not domain_name.strip():
            _deny(
                findings,
                "acm_certificate_domain_unknown",
                address,
                "The ACM certificate domain must be a known non-empty name.",
            )
        if values.get("validation_method") != "DNS":
            _deny(
                findings,
                "acm_certificate_dns_validation_required",
                address,
                "The reviewed ACM module requires DNS domain validation.",
            )
        if values.get("key_algorithm") != "RSA_2048":
            _deny(
                findings,
                "acm_certificate_key_algorithm_unsupported",
                address,
                "Only the module's RSA_2048 certificate shape is currently supported.",
            )

        options = _single_plan_block(values, "options")
        # The pinned 5.x provider has no export argument and requests only
        # non-exportable certificates; a provider that has it must disable it.
        if options is None or options.get("export") not in (None, "DISABLED"):
            _deny(
                findings,
                "acm_certificate_export_denied",
                address,
                "Exportable ACM certificates are outside the supported cost and key-handling policy.",
            )


def _check_route53_zones(
    resources: tuple[dict[str, Any], ...], findings: list[PlanPolicyFinding]
) -> None:
    for item in resources:
        if item.get("type") != "aws_route53_zone":
            continue
        address = item.get("address")
        values = item.get("values")
        if not isinstance(values, dict):
            _deny(
                findings,
                "route53_zone_configuration_unknown",
                address,
                "The plan does not show the hosted zone identity and deletion settings.",
            )
            continue

        name = values.get("name")
        if not isinstance(name, str) or not name.strip():
            _deny(
                findings,
                "route53_zone_name_unknown",
                address,
                "The hosted zone name must be known and non-empty.",
            )
        if values.get("vpc") not in (None, [], {}):
            _deny(
                findings,
                "route53_private_zone_unsupported",
                address,
                "Only public Route 53 hosted zones without VPC associations are covered by this policy.",
            )
        if values.get("force_destroy") is not False:
            _deny(
                findings,
                "route53_zone_force_destroy_denied",
                address,
                "Hosted zones cannot delete their records implicitly during destruction.",
            )


def _check_appconfig_bindings(
    document: dict[str, Any],
    resources: tuple[dict[str, Any], ...],
    findings: list[PlanPolicyFinding],
) -> None:
    changes = document.get("resource_changes")
    if not isinstance(changes, list):
        _deny(
            findings,
            "appconfig_resource_changes_unknown",
            None,
            "AppConfig version changes must be known before review.",
        )
        return
    deleted_application_ids = {
        change.get("before", {}).get("id")
        for item in changes
        if isinstance(item, dict)
        and item.get("type") == "aws_appconfig_application"
        and isinstance((change := item.get("change")), dict)
        and "delete" in change.get("actions", [])
        and isinstance(change.get("before"), dict)
        and isinstance(change.get("before", {}).get("id"), str)
    }
    for item in changes:
        if not isinstance(item, dict) or item.get("type") != "aws_appconfig_hosted_configuration_version":
            continue
        change = item.get("change")
        actions = change.get("actions") if isinstance(change, dict) else None
        before = change.get("before") if isinstance(change, dict) else None
        application_id = before.get("application_id") if isinstance(before, dict) else None
        if isinstance(actions, list) and "delete" in actions and application_id not in deleted_application_ids:
            _deny(
                findings,
                "appconfig_hosted_version_delete_forbidden",
                item.get("address"),
                "Do not delete a hosted AppConfig version while its application remains; publish a new revision instead.",
            )

    applications = [
        item for item in resources if item.get("type") == "aws_appconfig_application"
    ]
    configured_references = _configured_resource_references(document)

    for application in applications:
        values = application.get("values")
        name = values.get("name") if isinstance(values, dict) else None
        if not isinstance(name, str) or not name.strip():
            _deny(
                findings,
                "appconfig_application_name_unknown",
                application.get("address"),
                "The AppConfig application name must be known and non-empty.",
            )

    for environment in (
        item for item in resources if item.get("type") == "aws_appconfig_environment"
    ):
        address = environment.get("address")
        values = environment.get("values")
        if not isinstance(address, str) or not isinstance(values, dict):
            _deny(
                findings,
                "appconfig_environment_configuration_unknown",
                address,
                "The AppConfig environment is missing its name or application binding.",
            )
            continue

        name = values.get("name")
        if not isinstance(name, str) or not name.strip():
            _deny(
                findings,
                "appconfig_environment_name_unknown",
                address,
                "The AppConfig environment name must be known and non-empty.",
            )

        references = configured_references.get(address, ())
        environment_application_id = values.get("application_id")
        matches = []
        for application in applications:
            application_address = application.get("address")
            application_values = application.get("values")
            application_id = (
                application_values.get("id") if isinstance(application_values, dict) else None
            )
            if _references_resource(references, application_address) or (
                isinstance(application_id, str)
                and environment_application_id == application_id
            ):
                matches.append(application)

        if len(matches) != 1:
            _deny(
                findings,
                "appconfig_environment_application_binding_invalid",
                address,
                "Each AppConfig environment must bind to exactly one same-plan application.",
            )

    profiles = [
        item
        for item in resources
        if item.get("type") == "aws_appconfig_configuration_profile"
    ]
    hosted_versions = [
        item
        for item in resources
        if item.get("type") == "aws_appconfig_hosted_configuration_version"
    ]
    strategies = [
        item
        for item in resources
        if item.get("type") == "aws_appconfig_deployment_strategy"
    ]
    deployments = [
        item for item in resources if item.get("type") == "aws_appconfig_deployment"
    ]

    def matches(
        references: tuple[str, ...],
        candidates: list[dict[str, Any]],
        identity_field: str,
        planned_identity: Any,
    ) -> list[dict[str, Any]]:
        result = []
        for candidate in candidates:
            candidate_address = candidate.get("address")
            candidate_values = candidate.get("values")
            candidate_identity = (
                candidate_values.get(identity_field)
                if isinstance(candidate_values, dict)
                else None
            )
            if _references_resource(references, candidate_address) or (
                isinstance(candidate_identity, str)
                and planned_identity == candidate_identity
            ):
                result.append(candidate)
        return result

    profile_applications: dict[str, dict[str, Any]] = {}
    for profile in profiles:
        address = profile.get("address")
        values = profile.get("values")
        if not isinstance(address, str) or not isinstance(values, dict):
            _deny(
                findings,
                "appconfig_profile_configuration_unknown",
                address,
                "The AppConfig profile must have known type, hosted source, and application identity.",
            )
            continue
        if (
            not isinstance(values.get("name"), str)
            or not values["name"].strip()
            or values.get("type") != "AWS.AppConfig.FeatureFlags"
            or values.get("location_uri") != "hosted"
        ):
            _deny(
                findings,
                "appconfig_feature_profile_invalid",
                address,
                "Feature flags must use a named hosted AWS.AppConfig.FeatureFlags profile.",
            )

        references = configured_references.get(address, ())
        matches_for_profile = matches(
            references, applications, "id", values.get("application_id")
        )
        if len(matches_for_profile) != 1:
            _deny(
                findings,
                "appconfig_profile_application_binding_invalid",
                address,
                "Each AppConfig feature profile must bind to exactly one same-plan application.",
            )
        elif isinstance(address, str):
            profile_applications[address] = matches_for_profile[0]

    hosted_bindings: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    for version in hosted_versions:
        address = version.get("address")
        values = version.get("values")
        if not isinstance(address, str) or not isinstance(values, dict):
            _deny(
                findings,
                "appconfig_hosted_version_configuration_unknown",
                address,
                "The hosted feature-flag version must have known content and profile bindings.",
            )
            continue

        if values.get("content_type") != "application/json":
            _deny(
                findings,
                "appconfig_feature_content_type_invalid",
                address,
                "The hosted feature-flag version must use application/json content.",
            )
        content = values.get("content")
        flag_content = None
        if isinstance(content, str) and len(content) <= 4096:
            try:
                flag_content = json.loads(content)
            except (json.JSONDecodeError, RecursionError):
                flag_content = None
        if not _valid_appconfig_feature_flag_content(flag_content):
            _deny(
                findings,
                "appconfig_feature_flag_content_invalid",
                address,
                "Hosted feature-flag content must define one known boolean flag without extra fields.",
            )

        references = configured_references.get(address, ())
        app_matches = matches(
            references, applications, "id", values.get("application_id")
        )
        profile_matches = matches(
            references,
            profiles,
            "configuration_profile_id",
            values.get("configuration_profile_id"),
        )
        if len(app_matches) != 1 or len(profile_matches) != 1:
            _deny(
                findings,
                "appconfig_hosted_version_binding_invalid",
                address,
                "Each hosted version must bind to exactly one same-plan application and feature profile.",
            )
        else:
            profile_address = profile_matches[0].get("address")
            if profile_applications.get(profile_address) is not app_matches[0]:
                _deny(
                    findings,
                    "appconfig_hosted_version_application_mismatch",
                    address,
                    "The hosted version application must match its profile application.",
                )
            elif isinstance(address, str) and isinstance(profile_address, str):
                hosted_bindings[address] = (app_matches[0], profile_matches[0])

    for strategy in strategies:
        address = strategy.get("address")
        values = strategy.get("values")
        if not isinstance(address, str) or not isinstance(values, dict):
            _deny(
                findings,
                "appconfig_strategy_configuration_unknown",
                address,
                "The AppConfig rollout strategy must have known bounded settings.",
            )
            continue
        growth_factor = values.get("growth_factor")
        if (
            not isinstance(values.get("name"), str)
            or not values["name"].strip()
            or isinstance(growth_factor, bool)
            or not isinstance(growth_factor, (int, float))
            or growth_factor != 50
            or values.get("deployment_duration_in_minutes") != 1
            or values.get("final_bake_time_in_minutes") != 1
            or values.get("growth_type") != "LINEAR"
            or values.get("replicate_to") != "NONE"
        ):
            _deny(
                findings,
                "appconfig_rollout_strategy_unsafe",
                address,
                "AppConfig rollout must use the reviewed 50% linear, one-minute, non-replicated strategy.",
            )

    for deployment in deployments:
        address = deployment.get("address")
        values = deployment.get("values")
        if not isinstance(address, str) or not isinstance(values, dict):
            _deny(
                findings,
                "appconfig_deployment_configuration_unknown",
                address,
                "The AppConfig deployment must have known same-plan targets.",
            )
            continue
        references = configured_references.get(address, ())
        app_matches = matches(
            references, applications, "id", values.get("application_id")
        )
        profile_matches = matches(
            references,
            profiles,
            "configuration_profile_id",
            values.get("configuration_profile_id"),
        )
        environment_matches = matches(
            references, [item for item in resources if item.get("type") == "aws_appconfig_environment"],
            "environment_id", values.get("environment_id")
        )
        version_matches = matches(
            references, hosted_versions, "version_number", values.get("configuration_version")
        )
        strategy_matches = matches(references, strategies, "id", values.get("deployment_strategy_id"))
        if not all(
            len(items) == 1
            for items in (
                app_matches,
                profile_matches,
                environment_matches,
                version_matches,
                strategy_matches,
            )
        ):
            _deny(
                findings,
                "appconfig_deployment_binding_invalid",
                address,
                "Each deployment must reference one same-plan application, environment, profile, version, and strategy.",
            )
            continue

        profile_address = profile_matches[0].get("address")
        version_address = version_matches[0].get("address")
        environment_refs = configured_references.get(environment_matches[0].get("address"), ())
        version_refs = configured_references.get(version_address, ())
        deployment_app = app_matches[0]
        if (
            profile_applications.get(profile_address) is not deployment_app
            or not _references_resource(environment_refs, deployment_app.get("address"))
            or not _references_resource(version_refs, deployment_app.get("address"))
            or not _references_resource(version_refs, profile_address)
            or hosted_bindings.get(version_address) != (deployment_app, profile_matches[0])
        ):
            _deny(
                findings,
                "appconfig_deployment_target_mismatch",
                address,
                "Deployment targets must all belong to the same planned feature-flag application.",
            )


def _valid_appconfig_feature_flag_content(content: Any) -> bool:
    if not isinstance(content, dict) or set(content) != {"flags", "values", "version"}:
        return False
    if content.get("version") != "1":
        return False
    flags = content.get("flags")
    values = content.get("values")
    if not isinstance(flags, dict) or not isinstance(values, dict) or len(flags) != 1:
        return False
    flag_key, flag = next(iter(flags.items()))
    if (
        not isinstance(flag_key, str)
        or not re.fullmatch(r"[a-z][A-Za-z0-9_-]{0,63}", flag_key)
        or not isinstance(flag, dict)
        or set(flag) != {"name"}
        or flag.get("name") != flag_key
        or set(values) != {flag_key}
    ):
        return False
    flag_value = values.get(flag_key)
    return (
        isinstance(flag_value, dict)
        and set(flag_value) == {"enabled"}
        and isinstance(flag_value.get("enabled"), bool)
    )


def _sqs_partition_for_region(region: str) -> str:
    if region.startswith("cn-"):
        return "aws-cn"
    if region.startswith("us-gov-"):
        return "aws-us-gov"
    if region.startswith("us-isob-"):
        return "aws-iso-b"
    if region.startswith("eu-isoe-"):
        return "aws-iso-e"
    if region.startswith("us-isof-"):
        return "aws-iso-f"
    if region.startswith(("us-iso-", "eu-iso-")):
        return "aws-iso"
    return "aws"


def _sqs_queue_arn(name: Any, account_id: str, region: str) -> str | None:
    if not isinstance(name, str) or not re.fullmatch(
        r"(?=.{1,80}\Z)[A-Za-z0-9_-]+(?:\.fifo)?", name
    ):
        return None
    return (
        f"arn:{_sqs_partition_for_region(region)}:sqs:{region}:"
        f"{account_id}:{name}"
    )


def _check_sqs_delivery_contract(
    document: dict[str, Any],
    resources: tuple[dict[str, Any], ...],
    findings: list[PlanPolicyFinding],
    expected_account_id: str,
    expected_region: str,
) -> None:
    """Require bounded queue retry pairs and bind Lambda consumers to them."""
    queues = [item for item in resources if item.get("type") == "aws_sqs_queue"]
    if not queues:
        return

    queue_by_arn: dict[str, dict[str, Any]] = {}
    queue_details: dict[str, tuple[dict[str, Any], str, int | None]] = {}
    for item in queues:
        address = item.get("address")
        values = item.get("values")
        if not isinstance(values, dict):
            _deny(
                findings,
                "sqs_queue_delivery_unknown",
                address,
                "The plan does not show the SQS queue delivery settings.",
            )
            continue

        name = values.get("name")
        derived_arn = _sqs_queue_arn(name, expected_account_id, expected_region)
        arn = values.get("arn")
        if derived_arn is None or arn not in {None, derived_arn}:
            _deny(
                findings,
                "sqs_queue_identity_invalid",
                address,
                "The plan does not bind the SQS queue name to the trusted account and region.",
            )
            continue
        if derived_arn in queue_by_arn:
            _deny(
                findings,
                "sqs_queue_identity_duplicate",
                address,
                "The plan contains ambiguous SQS queue identities.",
            )
            continue
        queue_by_arn[derived_arn] = item

        visibility = _integer(values.get("visibility_timeout_seconds"))
        if visibility is None or not 0 <= visibility <= 43_200:
            _deny(
                findings,
                "sqs_visibility_timeout_invalid",
                address,
                "The queue visibility timeout must be known and between 0 and 43,200 seconds.",
            )
        retention = _integer(values.get("message_retention_seconds"))
        if retention is None or not 60 <= retention <= 1_209_600:
            _deny(
                findings,
                "sqs_message_retention_invalid",
                address,
                "The queue message retention must be known and between 60 seconds and 14 days.",
            )
        queue_details[derived_arn] = (item, address, retention)

    redrive_pairs: dict[str, str] = {}
    redrive_targets: dict[str, str] = {}
    redrive_edges: dict[str, str] = {}
    eventbridge_dlq_targets: set[str] = set()
    for target in resources:
        if target.get("type") != "aws_cloudwatch_event_target":
            continue
        values = target.get("values")
        if not isinstance(values, dict):
            continue
        dead_letter = _single_nested_plan_block(values.get("dead_letter_config"))
        dead_letter_arn = dead_letter.get("arn") if dead_letter is not None else None
        if isinstance(dead_letter_arn, str) and dead_letter_arn in queue_by_arn:
            eventbridge_dlq_targets.add(dead_letter_arn)

    for arn, (item, address, source_retention) in queue_details.items():
        values = item["values"]
        redrive_raw = values.get("redrive_policy")
        allow_raw = values.get("redrive_allow_policy")

        if redrive_raw not in (None, ""):
            redrive = _json_document(redrive_raw, findings, address)
            if redrive is None:
                continue
            target_arn = redrive.get("deadLetterTargetArn")
            receive_count = _integer(redrive.get("maxReceiveCount"))
            if (
                set(redrive) != {"deadLetterTargetArn", "maxReceiveCount"}
                or not isinstance(target_arn, str)
                or receive_count is None
                or not 5 <= receive_count <= 10
                or target_arn == arn
            ):
                _deny(
                    findings,
                    "sqs_redrive_policy_invalid",
                    address,
                    "The queue redrive policy must use one different planned DLQ and 5 to 10 receives.",
                )
                continue
            if target_arn not in queue_by_arn:
                _deny(
                    findings,
                    "sqs_redrive_target_unplanned",
                    address,
                    "The queue redrive target must be a queue in the same Terraform plan and account.",
                )
                continue
            redrive_edges[arn] = target_arn
            if target_arn in redrive_targets:
                _deny(
                    findings,
                    "sqs_redrive_target_ambiguous",
                    address,
                    "A planned dead-letter queue must have one bounded source queue.",
                )
                continue
            target_retention = queue_details[target_arn][2]
            if (
                source_retention is None
                or target_retention is None
                or target_retention <= source_retention
            ):
                _deny(
                    findings,
                    "sqs_dlq_retention_not_longer",
                    queue_details[target_arn][1],
                    "Dead-letter queue retention must exceed its source queue retention.",
                )
                continue
            redrive_pairs[arn] = target_arn
            redrive_targets[target_arn] = arn
        elif allow_raw not in (None, ""):
            allow = _json_document(allow_raw, findings, address)
            if allow is None:
                continue
            source_arns = allow.get("sourceQueueArns")
            if (
                set(allow) != {"redrivePermission", "sourceQueueArns"}
                or allow.get("redrivePermission") != "byQueue"
                or not isinstance(source_arns, list)
                or len(source_arns) != 1
                or not isinstance(source_arns[0], str)
            ):
                _deny(
                    findings,
                    "sqs_redrive_allow_policy_invalid",
                    address,
                    "A dead-letter queue must allow exactly its planned source queue.",
                )

    for start_arn in redrive_edges:
        visited: set[str] = set()
        current_arn = start_arn
        while current_arn in redrive_edges:
            if current_arn in visited:
                _deny(
                    findings,
                    "sqs_redrive_cycle_denied",
                    queue_details[start_arn][1],
                    "The planned SQS redrive policies contain a cycle.",
                )
                break
            visited.add(current_arn)
            current_arn = redrive_edges[current_arn]

    for source_arn, target_arn in redrive_pairs.items():
        source_address = queue_details[source_arn][1]
        target_item, target_address, _ = queue_details[target_arn]
        target_values = target_item["values"]
        allow = _json_document(
            target_values.get("redrive_allow_policy"), findings, target_address
        )
        if allow is None:
            continue
        if (
            set(allow) != {"redrivePermission", "sourceQueueArns"}
            or allow.get("redrivePermission") != "byQueue"
            or allow.get("sourceQueueArns") != [source_arn]
        ):
            _deny(
                findings,
                "sqs_redrive_allow_source_mismatch",
                target_address,
                "The dead-letter queue must allow only its exact planned source queue.",
            )
        if target_arn in redrive_pairs:
            _deny(
                findings,
                "sqs_redrive_cycle_denied",
                source_address,
                "A planned dead-letter queue cannot itself redrive messages to another queue.",
            )

    for arn, (item, address, _) in queue_details.items():
        values = item["values"]
        if (
            arn not in redrive_pairs
            and arn not in redrive_targets
            and arn not in eventbridge_dlq_targets
        ):
            _deny(
                findings,
                "sqs_redrive_contract_missing",
                address,
                "Every planned SQS queue must be a bounded source queue or its paired dead-letter queue.",
            )
        if arn in redrive_pairs and values.get("redrive_allow_policy") not in (None, ""):
            _deny(
                findings,
                "sqs_queue_source_and_dlq_denied",
                address,
                "A planned queue cannot be both a retry source and a dead-letter target.",
            )
        if arn in redrive_targets and values.get("redrive_policy") not in (None, ""):
            _deny(
                findings,
                "sqs_queue_source_and_dlq_denied",
                address,
                "A planned queue cannot be both a retry source and a dead-letter target.",
            )

    _check_sqs_lambda_consumers(
        document,
        resources,
        queue_by_arn,
        findings,
        expected_account_id,
        expected_region,
    )


def _check_step_functions_role_scope(
    document: dict[str, Any],
    resources: tuple[dict[str, Any], ...],
    findings: list[PlanPolicyFinding],
    expected_account_id: str,
    expected_region: str,
) -> None:
    """Bound Standard workflows to exact same-plan Lambda invokes and role grants."""
    configured = _configured_resource_references(document)
    by_type: dict[str, list[dict[str, Any]]] = {}
    for item in resources:
        kind = item.get("type")
        if isinstance(kind, str):
            by_type.setdefault(kind, []).append(item)

    for machine in by_type.get("aws_sfn_state_machine", []):
        address = machine.get("address")
        values = machine.get("values")
        if not isinstance(address, str) or not isinstance(values, dict):
            _deny(
                findings,
                "step_functions_configuration_unknown",
                address,
                "The state machine is missing required plan values.",
            )
            continue
        if values.get("type") != "STANDARD":
            _deny(
                findings,
                "step_functions_type_unsupported",
                address,
                "Only Standard state machines are covered by the current execution policy.",
            )
            continue
        if not _aws_arn_matches(
            values.get("arn"), "states", expected_region, expected_account_id, "stateMachine:"
        ):
            _deny(
                findings,
                "step_functions_scope_mismatch",
                address,
                "The state machine ARN must match the approved account and region.",
            )
            continue
        if values.get("logging_configuration") not in (None, [], {}):
            _deny(
                findings,
                "step_functions_logging_unsupported",
                address,
                "State machine logging requires a separately reviewed log policy.",
            )
            continue

        definition = values.get("definition")
        try:
            asl = json.loads(definition) if isinstance(definition, str) else None
        except (json.JSONDecodeError, RecursionError):
            asl = None
        task_arns = _step_functions_lambda_tasks(asl)
        if task_arns is None or not task_arns:
            _deny(
                findings,
                "step_functions_definition_unsupported",
                address,
                "The state machine must use a known definition with direct Lambda task ARNs only.",
            )
            continue
        if not all(
            _aws_arn_matches(arn, "lambda", expected_region, expected_account_id, "function:")
            for arn in task_arns
        ):
            _deny(
                findings,
                "step_functions_task_scope_mismatch",
                address,
                "Lambda task ARNs must match the approved account and region.",
            )
            continue

        state_refs = configured.get(address, ())
        role_candidates = [
            role
            for role in by_type.get("aws_iam_role", [])
            if any(
                _reference_targets_resource(reference, role.get("address", ""), "aws_iam_role")
                for reference in state_refs
            )
        ]
        if len(role_candidates) != 1:
            _deny(
                findings,
                "step_functions_role_unbound",
                address,
                "The state machine must reference exactly one planned IAM execution role.",
            )
            continue

        lambda_arns = {
            item.get("values", {}).get("arn")
            for item in by_type.get("aws_lambda_function", [])
            if isinstance(item.get("values"), dict)
        }
        if not task_arns <= lambda_arns:
            _deny(
                findings,
                "step_functions_task_unplanned",
                address,
                "Every direct Lambda task must target a function in this plan.",
            )
            continue

        role = role_candidates[0]
        role_address = role.get("address")
        role_values = role.get("values")
        role_arn = role_values.get("arn") if isinstance(role_values, dict) else None
        role_name = role_values.get("name") if isinstance(role_values, dict) else None
        if (
            not isinstance(role_address, str)
            or not isinstance(role_arn, str)
            or not _aws_arn_matches(role_arn, "iam", "", expected_account_id, "role/")
            or values.get("role_arn") != role_arn
        ):
            _deny(
                findings,
                "step_functions_role_unbound",
                address,
                "The execution role must have a known planned ARN.",
            )
            continue
        role_trust = _json_document(role_values.get("assume_role_policy"), findings, role_address)
        state_machine_arn = values.get("arn")
        if (
            role_trust is None
            or not isinstance(state_machine_arn, str)
            or not _step_functions_role_trust_is_exact(
                role_trust, state_machine_arn, expected_account_id
            )
        ):
            _deny(
                findings,
                "step_functions_role_trust_invalid",
                role_address,
                "The execution role must trust only the Step Functions service.",
            )
            continue

        granted: set[str] = set()
        unsupported = False
        for policy_resource in by_type.get("aws_iam_role_policy", []):
            policy_address = policy_resource.get("address")
            policy_values = policy_resource.get("values")
            if not isinstance(policy_address, str) or not isinstance(policy_values, dict):
                continue
            references = configured.get(policy_address, ())
            bound = (
                any(
                    _reference_targets_resource(reference, role_address, "aws_iam_role")
                    for reference in references
                )
                or policy_values.get("role") == role_name
            )
            if not bound:
                continue
            if policy_values.get("role") != role_name:
                unsupported = True
                _deny(
                    findings,
                    "step_functions_role_scope_invalid",
                    policy_address,
                    "The inline policy must attach to the referenced execution role.",
                )
                continue
            policy = _json_document(policy_values.get("policy"), findings, policy_address)
            if policy is None:
                unsupported = True
                continue
            for statement in _statements(policy, require_resource=True):
                effect = statement.get("Effect")
                if str(effect).lower() == "deny":
                    continue
                actions = {item.lower() for item in _string_list(statement.get("Action"))}
                statement_resources = set(_string_list(statement.get("Resource")))
                if (
                    str(effect).lower() != "allow"
                    or actions != {"lambda:invokefunction"}
                    or not statement_resources
                    or not statement_resources <= task_arns
                    or "Condition" in statement
                    or "NotAction" in statement
                    or "NotResource" in statement
                ):
                    unsupported = True
                    _deny(
                        findings,
                        "step_functions_role_scope_invalid",
                        policy_address,
                        "The state machine role may grant only direct Lambda invocation on its exact planned task functions.",
                    )
                    continue
                granted.update(statement_resources)

        for attachment in (
            *by_type.get("aws_iam_role_policy_attachment", []),
            *by_type.get("aws_iam_policy_attachment", []),
        ):
            attachment_address = attachment.get("address")
            references = (
                configured.get(attachment_address, ())
                if isinstance(attachment_address, str)
                else ()
            )
            attachment_values = attachment.get("values")
            attached_to_role = any(
                _reference_targets_resource(reference, role_address, "aws_iam_role")
                for reference in references
            ) or (
                isinstance(attachment_values, dict)
                and (
                    attachment_values.get("role_arn") == role_arn
                    or attachment_values.get("role") == role_name
                    or role_name in _string_list(attachment_values.get("roles"))
                )
            )
            if attached_to_role:
                unsupported = True
                _deny(
                    findings,
                    "step_functions_managed_policy_unverified",
                    attachment_address,
                    "Managed policies attached to a state machine role are not covered by this policy.",
                )

        definition_references = set(state_refs)
        task_resources_bound = all(
            any(
                _reference_targets_resource(
                    reference, item.get("address", ""), "aws_lambda_function"
                )
                for reference in definition_references
            )
            for item in by_type.get("aws_lambda_function", [])
            if isinstance(item.get("values"), dict) and item["values"].get("arn") in task_arns
        )
        if unsupported or not task_resources_bound or not task_arns <= granted:
            _deny(
                findings,
                "step_functions_invoke_permission_missing",
                address,
                "The execution role must grant exact Lambda invoke access for every task in the state machine.",
            )


def _step_functions_lambda_tasks(asl: Any) -> set[str] | None:
    """Return direct Lambda task ARNs; return None for unsupported ASL shapes."""
    if not isinstance(asl, dict) or not isinstance(asl.get("States"), dict):
        return None
    tasks: set[str] = set()
    pending = [asl["States"]]
    while pending:
        states = pending.pop()
        if not isinstance(states, dict):
            return None
        for state in states.values():
            if not isinstance(state, dict) or not isinstance(state.get("Type"), str):
                return None
            state_type = state["Type"]
            if state_type == "Task":
                if "Credentials" in state:
                    return None
                resource_arn = state.get("Resource")
                if not isinstance(resource_arn, str) or not resource_arn.startswith("arn:"):
                    return None
                tasks.add(resource_arn)
            elif state_type not in {
                "Pass",
                "Succeed",
                "Fail",
                "Wait",
                "Choice",
            }:
                return None
    return tasks


def _step_functions_role_trust_is_exact(
    policy: dict[str, Any], state_machine_arn: str, account_id: str
) -> bool:
    statements = _statements(policy, require_resource=False)
    allows = [
        statement for statement in statements if str(statement.get("Effect", "")).lower() == "allow"
    ]
    return bool(allows) and all(
        {item.lower() for item in _string_list(statement.get("Action"))} == {"sts:assumerole"}
        and isinstance(statement.get("Principal"), dict)
        and set(_string_list(statement["Principal"].get("Service"))) == {"states.amazonaws.com"}
        and statement.get("Condition")
        == {
            "ArnEquals": {"aws:SourceArn": state_machine_arn},
            "StringEquals": {"aws:SourceAccount": account_id},
        }
        for statement in allows
    )


def _aws_arn_matches(
    value: Any, service: str, region: str, account_id: str, resource_prefix: str
) -> bool:
    if not isinstance(value, str):
        return False
    parts = value.split(":", maxsplit=5)
    return (
        len(parts) == 6
        and parts[0] == "arn"
        and bool(parts[1])
        and parts[2] == service
        and parts[3] == region
        and parts[4] == account_id
        and parts[5].startswith(resource_prefix)
    )


def _check_sqs_lambda_consumers(
    document: dict[str, Any],
    resources: tuple[dict[str, Any], ...],
    queue_by_arn: dict[str, dict[str, Any]],
    findings: list[PlanPolicyFinding],
    expected_account_id: str,
    expected_region: str,
) -> None:
    configured = _configured_resource_references(document)
    by_type: dict[str, list[dict[str, Any]]] = {}
    for item in resources:
        kind = item.get("type")
        address = item.get("address")
        if isinstance(kind, str) and isinstance(address, str):
            by_type.setdefault(kind, []).append(item)

    mappings = by_type.get("aws_lambda_event_source_mapping", [])
    for mapping in mappings:
        address = mapping.get("address")
        values = mapping.get("values")
        if not isinstance(address, str) or not isinstance(values, dict):
            _deny(
                findings,
                "sqs_lambda_mapping_unknown",
                address,
                "The SQS Lambda event source mapping is missing required plan values.",
            )
            continue
        references = configured.get(address, ())
        queue_candidates = [
            item
            for item in by_type.get("aws_sqs_queue", [])
            if any(
                _reference_targets_resource(reference, item["address"], "aws_sqs_queue")
                for reference in references
            )
        ]
        function_candidates = [
            item
            for item in by_type.get("aws_lambda_function", [])
            if any(
                _reference_targets_resource(reference, item["address"], "aws_lambda_function")
                for reference in references
            )
        ]
        if len(queue_candidates) != 1 or len(function_candidates) != 1:
            _deny(
                findings,
                "sqs_lambda_mapping_unbound",
                address,
                "The SQS Lambda mapping must reference exactly one planned queue and one planned function.",
            )
            continue

        queue = queue_candidates[0]
        function = function_candidates[0]
        queue_values = queue.get("values")
        function_values = function.get("values")
        queue_address = queue.get("address")
        function_address = function.get("address")
        if (
            not isinstance(queue_values, dict)
            or not isinstance(function_values, dict)
            or not isinstance(queue_address, str)
            or not isinstance(function_address, str)
        ):
            _deny(
                findings,
                "sqs_lambda_mapping_unbound",
                address,
                "The SQS Lambda mapping target resources are incomplete.",
            )
            continue

        queue_arn = _sqs_queue_arn(
            queue_values.get("name"), expected_account_id, expected_region
        )
        if queue_arn is None or queue_arn not in queue_by_arn:
            _deny(
                findings,
                "sqs_lambda_queue_unplanned",
                address,
                "The SQS Lambda mapping source must be an exact queue in this plan.",
            )
            continue
        mapping_queue_arn = values.get("event_source_arn")
        if isinstance(mapping_queue_arn, str) and mapping_queue_arn != queue_arn:
            _deny(
                findings,
                "sqs_lambda_queue_reference_mismatch",
                address,
                "The SQS Lambda mapping does not target its referenced queue.",
            )
        mapping_function_name = values.get("function_name")
        planned_function_name = function_values.get("function_name")
        # A refreshed mapping records the referenced function's ARN; a planned
        # one may still hold its name. Both must name the same planned function.
        partition = _aws_partition_for_region(expected_region) or "aws"
        function_arn = (
            f"arn:{partition}:lambda:{expected_region}:{expected_account_id}:function:{planned_function_name}"
        )
        referenced = {planned_function_name, function_arn}
        if (
            isinstance(mapping_function_name, str)
            and isinstance(planned_function_name, str)
            and mapping_function_name not in referenced
        ):
            _deny(
                findings,
                "sqs_lambda_function_reference_mismatch",
                address,
                "The SQS Lambda mapping does not target its referenced function.",
            )
        if values.get("enabled", True) is not True:
            _deny(
                findings,
                "sqs_lambda_mapping_disabled",
                address,
                "An SQS consumer mapping must be enabled in the proposed deployment.",
            )

        timeout = _integer(function_values.get("timeout"))
        visibility = _integer(queue_values.get("visibility_timeout_seconds"))
        window = _integer(values.get("maximum_batching_window_in_seconds", 0))
        if (
            timeout is None
            or not 1 <= timeout <= 900
            or visibility is None
            or window is None
            or not 0 <= window <= 300
            or visibility < 6 * timeout + window
        ):
            _deny(
                findings,
                "sqs_lambda_visibility_timeout_insufficient",
                address,
                "Queue visibility must be at least six times the known Lambda timeout plus its batch window.",
            )

        role_candidates = _sqs_role_candidates(
            document, configured, function_address, function_values,
            by_type.get("aws_iam_role", []), expected_account_id,
        )
        if len(role_candidates) != 1:
            _deny(
                findings,
                "sqs_lambda_role_unbound",
                function_address,
                "The Lambda function must reference exactly one planned execution role.",
            )
            continue
        role = role_candidates[0]
        role_address = role.get("address")
        role_values = role.get("values")
        if not isinstance(role_address, str) or not isinstance(role_values, dict):
            _deny(
                findings,
                "sqs_lambda_role_unbound",
                function_address,
                "The Lambda execution role is missing required plan values.",
            )
            continue

        if not _sqs_lambda_role_grants_queue(
            resources,
            configured,
            role_address,
            role_values.get("name"),
            queue_arn,
            findings,
            address,
        ):
            _deny(
                findings,
                "sqs_lambda_consumer_permission_missing",
                address,
                "The Lambda execution role must grant receive, delete, and queue-attribute access on this exact SQS queue.",
            )


def _sqs_role_candidates(
    document: dict[str, Any], configured: dict[str, tuple[str, ...]],
    function_address: str, function_values: dict[str, Any],
    roles: list[dict[str, Any]], account_id: str,
) -> list[dict[str, Any]]:
    references = configured.get(function_address, ())
    candidates = [
        item for item in roles if any(
            _reference_targets_resource(reference, item["address"], "aws_iam_role")
            for reference in references
        )
    ]
    if candidates:
        return candidates
    return [
        item for item in roles if _sqs_exact_literal_role_matches(
            document, function_address, function_values, item, account_id
        )
    ]


def _sqs_exact_literal_role_matches(
    document: dict[str, Any], function_address: str, function_values: dict[str, Any],
    role: dict[str, Any], account_id: str,
) -> bool:
    values = role.get("values")
    if not isinstance(values, dict) or values.get("path") not in (None, "/"):
        return False
    name = values.get("name")
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_+=,.@-]{1,64}", name):
        return False
    arn = f"arn:aws:iam::{account_id}:role/{name}"
    return function_values.get("role") == arn and _configured_resource_literal_matches(
        document, function_address, "role", arn
    )


def _sqs_lambda_role_grants_queue(
    resources: tuple[dict[str, Any], ...],
    configured_references: dict[str, tuple[str, ...]],
    role_address: str,
    role_name: Any,
    queue_arn: str,
    findings: list[PlanPolicyFinding],
    mapping_address: str,
) -> bool:
    required_actions = {
        "sqs:receivemessage",
        "sqs:deletemessage",
        "sqs:getqueueattributes",
    }
    allowed_actions = required_actions | {"sqs:changemessagevisibility", "sqs:sendmessage"}
    granted: set[str] = set()
    for item in resources:
        if item.get("type") != "aws_iam_role_policy":
            continue
        address = item.get("address")
        values = item.get("values")
        if not isinstance(address, str) or not isinstance(values, dict):
            continue
        references = configured_references.get(address, ())
        references_role = any(
            _reference_targets_resource(reference, role_address, "aws_iam_role")
            for reference in references
        )
        if not references_role and values.get("role") != role_name:
            continue
        policy = _json_document(values.get("policy"), findings, address)
        if policy is None:
            continue
        for statement in _statements(policy, require_resource=True):
            actions = {action.lower() for action in _string_list(statement.get("Action"))}
            sqs_actions = {action for action in actions if action.startswith("sqs:")}
            if not sqs_actions:
                continue
            resources_scoped = _string_list(statement.get("Resource"))
            if (
                statement.get("Effect") == "Deny"
                and any(
                    fnmatchcase(required, pattern)
                    for pattern in actions
                    for required in required_actions
                )
                and (queue_arn in resources_scoped or "*" in resources_scoped)
            ):
                _deny(
                    findings,
                    "sqs_lambda_consumer_explicit_deny",
                    mapping_address,
                    "The Lambda execution role explicitly denies a required SQS consumer action.",
                )
                continue
            if statement.get("Effect") != "Allow":
                continue
            if (
                not sqs_actions <= allowed_actions
                or resources_scoped != (queue_arn,)
                or "Condition" in statement
            ):
                _deny(
                    findings,
                    "sqs_lambda_consumer_scope_invalid",
                    address,
                    "SQS consumer permissions must name only required actions and the exact queue ARN without conditions.",
                )
                continue
            granted.update(sqs_actions)
    return required_actions <= granted


def _check_lambda_functions(
    document: dict[str, Any],
    resources: tuple[dict[str, Any], ...],
    findings: list[PlanPolicyFinding],
    expected_account_id: str,
    expected_region: str,
    proposal: GeneratedDeploymentProposal,
) -> None:
    """Bound the ZIP Lambda configuration priced by the generated-plan evaluator."""
    changes = document.get("resource_changes", [])
    change_by_address = {
        item.get("address"): item
        for item in changes
        if isinstance(item, dict) and isinstance(item.get("address"), str)
    } if isinstance(changes, list) else {}
    planned_roles = [
        item
        for item in resources
        if item.get("type") == "aws_iam_role" and isinstance(item.get("values"), dict)
    ]
    allowed_unknowns = _lambda_unknown_paths(proposal, document)

    required_fields = (
        "function_name",
        "runtime",
        "role",
        "handler",
        "package_type",
        "filename",
        "source_code_hash",
        "architectures",
        "memory_size",
        "timeout",
        "ephemeral_storage",
        "snap_start",
        "vpc_config",
        "reserved_concurrent_executions",
        "environment",
        "layers",
        "tracing_config",
        "dead_letter_config",
        "file_system_config",
        "code_signing_config_arn",
        "kms_key_arn",
    )
    for item in resources:
        if item.get("type") != "aws_lambda_function":
            continue
        address = item.get("address")
        values = item.get("values")
        change_item = change_by_address.get(address)
        change = change_item.get("change") if isinstance(change_item, dict) else None
        after = change.get("after") if isinstance(change, dict) else None
        after_unknown = change.get("after_unknown") if isinstance(change, dict) else None
        bound_unknown_paths = allowed_unknowns.get(address, frozenset())
        unknown_paths = _true_unknown_paths(after_unknown)
        if (
            not isinstance(address, str)
            or not isinstance(values, dict)
            or not isinstance(after, dict)
            or not isinstance(after_unknown, dict)
            or not _valid_unknown_tree(after_unknown)
            or any(
                path and path[0] in required_fields and path not in bound_unknown_paths
                for path in unknown_paths
            )
            or any(
                not _lambda_required_field_matches(
                    field, values, after, after_unknown, bound_unknown_paths
                )
                for field in required_fields
            )
        ):
            _deny(
                findings,
                "lambda_configuration_unknown",
                address,
                "The Lambda plan is missing known, integrity-matched configuration values required by the safety policy.",
            )
            continue

        function_name = values.get("function_name")
        if not isinstance(function_name, str) or not re.fullmatch(
            r"[A-Za-z0-9_-]{1,64}", function_name
        ):
            _deny(
                findings,
                "lambda_function_identity_invalid",
                address,
                "The Lambda function name must be known and use the supported AWS identifier format.",
            )

        runtime = values.get("runtime")
        if not isinstance(runtime, str) or runtime not in LAMBDA_SUPPORTED_RUNTIME_IDS:
            _deny(
                findings,
                "lambda_runtime_unsupported",
                address,
                "The Lambda runtime is missing, deprecated, or outside the reviewed managed-runtime set.",
            )

        handler = values.get("handler")
        if not isinstance(handler, str) or not handler or len(handler) > 128 or any(
            ord(char) < 32 for char in handler
        ):
            _deny(
                findings,
                "lambda_handler_invalid",
                address,
                "ZIP Lambda functions require a known, bounded handler string.",
            )

        if values.get("package_type") != "Zip" or values.get("image_uri") not in (None, ""):
            _deny(
                findings,
                "lambda_package_type_unsupported",
                address,
                "Only ZIP-packaged Lambda functions are covered by this policy.",
            )
        filename = values.get("filename")
        if not isinstance(filename, str) or not filename.strip():
            _deny(
                findings,
                "lambda_artifact_source_unknown",
                address,
                "The ZIP artifact must come from a known local file input.",
            )
        if any(values.get(field) not in (None, "") for field in ("s3_bucket", "s3_key", "s3_object_version")):
            _deny(
                findings,
                "lambda_artifact_source_unsupported",
                address,
                "S3-hosted Lambda artifacts are not covered by this source-bound ZIP policy.",
            )
        source_code_hash = values.get("source_code_hash")
        try:
            decoded_hash = base64.b64decode(source_code_hash, validate=True)
        except (binascii.Error, TypeError, ValueError):
            decoded_hash = b""
        if len(decoded_hash) != 32:
            _deny(
                findings,
                "lambda_source_hash_invalid",
                address,
                "The Lambda ZIP artifact must have a known SHA-256 source-code hash.",
            )

        role_arn = values.get("role")
        bound_role = next(
            (
                path for path in bound_unknown_paths
                if path == ("role",)
            ),
            None,
        )
        proposal_function = next(
            (
                resource for resource in proposal.resources
                if resource.resource_type == "aws_lambda_function"
                and f"aws_lambda_function.{resource.name}" == address
            ),
            None,
        )
        role_reference = (
            proposal_function.arguments.get("role")
            if proposal_function is not None
            else None
        )
        referenced_role = (
            next(
                (
                    resource for resource in proposal.resources
                    if resource.resource_id == role_reference.get("resource_id")
                    and resource.resource_type == "aws_iam_role"
                ),
                None,
            )
            if isinstance(role_reference, dict)
            else None
        )
        if bound_role:
            roles = [
                role for role in planned_roles
                if role.get("address") == f"aws_iam_role.{referenced_role.name}"
                and role["values"].get("name") == referenced_role.arguments.get("name")
            ] if referenced_role is not None else []
            if len(roles) != 1:
                _deny(
                    findings,
                    "lambda_execution_role_binding_invalid",
                    address,
                    "The unknown Lambda role is not bound to its one declared, planned execution role.",
                )
            else:
                trust = _json_document(
                    roles[0]["values"].get("assume_role_policy"),
                    findings,
                    roles[0].get("address"),
                )
                if trust is None or not _lambda_execution_role_trust_is_exact(trust):
                    _deny(
                        findings,
                        "lambda_execution_role_trust_invalid",
                        roles[0].get("address"),
                        "A planned Lambda execution role must trust only the Lambda service.",
                    )
        elif not _aws_arn_matches(role_arn, "iam", "", expected_account_id, "role/"):
            _deny(
                findings,
                "lambda_execution_role_scope_invalid",
                address,
                "The Lambda execution role must be a known role in the trusted AWS account.",
            )
        else:
            roles = [
                role
                for role in planned_roles
                if role["values"].get("arn") == role_arn
            ]
            if len(roles) > 1:
                _deny(
                    findings,
                    "lambda_execution_role_ambiguous",
                    address,
                    "More than one planned IAM role has the Lambda execution-role ARN.",
                )
            elif roles:
                trust = _json_document(
                    roles[0]["values"].get("assume_role_policy"),
                    findings,
                    roles[0].get("address"),
                )
                if trust is None or not _lambda_execution_role_trust_is_exact(trust):
                    _deny(
                        findings,
                        "lambda_execution_role_trust_invalid",
                        roles[0].get("address"),
                        "A planned Lambda execution role must trust only the Lambda service.",
                    )
            else:
                _review(
                    findings,
                    "lambda_execution_role_permissions_unverified",
                    address,
                    "The same-account execution role is external to this plan; its effective permissions require independent review.",
                )

        architectures = values.get("architectures")
        if (
            not isinstance(architectures, list)
            or len(architectures) != 1
            or not isinstance(architectures[0], str)
            or architectures[0] not in {"x86_64", "arm64"}
        ):
            _deny(
                findings,
                "lambda_architecture_unsupported",
                address,
                "A Lambda function must use exactly one supported CPU architecture.",
            )

        memory = _integer(values.get("memory_size"))
        if memory is None or not 128 <= memory <= 10_240:
            _deny(
                findings,
                "lambda_memory_out_of_bounds",
                address,
                "Lambda memory must be known and between 128 and 10,240 MB.",
            )
        timeout = _integer(values.get("timeout"))
        if timeout is None or not 1 <= timeout <= 900:
            _deny(
                findings,
                "lambda_timeout_out_of_bounds",
                address,
                "Lambda timeout must be known and between 1 and 900 seconds, matching the supported cost model.",
            )

        ephemeral = _single_nested_plan_block(values.get("ephemeral_storage"))
        if not isinstance(ephemeral, dict) or ephemeral.get("size") != 512:
            _deny(
                findings,
                "lambda_ephemeral_storage_unsupported",
                address,
                "Only the default 512 MB Lambda ephemeral-storage size is covered.",
            )

        if values.get("snap_start") not in (None, [], {}, {"apply_on": "None"}, [{"apply_on": "None"}]):
            _deny(
                findings,
                "lambda_snap_start_unsupported",
                address,
                "Lambda SnapStart is outside the supported artifact and cost profile.",
            )

        raw_vpc_config = values.get("vpc_config")
        vpc_config = _single_nested_plan_block(raw_vpc_config)
        if raw_vpc_config not in (None, [], {}) and (
            not isinstance(vpc_config, dict)
            or vpc_config.get("subnet_ids") not in (None, [])
            or vpc_config.get("security_group_ids") not in (None, [])
            or vpc_config.get("ipv6_allowed_for_dual_stack") not in (None, False)
        ):
            _deny(
                findings,
                "lambda_vpc_attachment_unsupported",
                address,
                "VPC-attached Lambda networking is outside the current policy and cost evidence.",
            )
        if values.get("reserved_concurrent_executions") not in (None, -1):
            _deny(
                findings,
                "lambda_reserved_concurrency_unsupported",
                address,
                "Reserved Lambda concurrency is outside the current execution and pricing profile.",
            )
        if values.get("layers") not in (None, []):
            _deny(
                findings,
                "lambda_layers_unsupported",
                address,
                "Lambda layers are not covered by the reviewed artifact-provenance policy.",
            )
        if values.get("tracing_config") not in (
            None,
            [],
            {"mode": "PassThrough"},
            [{"mode": "PassThrough"}],
        ):
            _deny(
                findings,
                "lambda_tracing_unsupported",
                address,
                "Active Lambda tracing is outside the current cost and evidence profile.",
            )
        if values.get("dead_letter_config") not in (None, [], {}):
            _deny(
                findings,
                "lambda_dead_letter_config_unsupported",
                address,
                "Lambda dead-letter configuration is not covered by this plan's delivery and cost policy.",
            )
        if values.get("file_system_config") not in (None, [], {}):
            _deny(
                findings,
                "lambda_file_system_config_unsupported",
                address,
                "Lambda file-system attachment is outside the current network and storage policy.",
            )
        if values.get("code_signing_config_arn") not in (None, ""):
            _deny(
                findings,
                "lambda_code_signing_unsupported",
                address,
                "Lambda code-signing configurations are not yet bound to this artifact evidence.",
            )
        if values.get("kms_key_arn") not in (None, ""):
            _deny(
                findings,
                "lambda_customer_kms_key_unpriced",
                address,
                "Customer-managed Lambda environment encryption keys are outside the current price evidence.",
            )

        raw_environment = values.get("environment")
        environment = _single_nested_plan_block(raw_environment)
        variables = environment.get("variables", {}) if isinstance(environment, dict) else {}
        bound_secret_keys = {
            path[3]
            for path in bound_unknown_paths
            if len(path) == 4 and path[:3] == ("environment", 0, "variables")
        }
        if raw_environment not in (None, [], {}) and not isinstance(environment, dict):
            _deny(
                findings,
                "lambda_environment_unknown",
                address,
                "Lambda environment configuration must be absent or one known variables block.",
            )
        elif not isinstance(variables, dict) or any(
            not isinstance(key, str)
            or (not isinstance(value, str) and not (key in bound_secret_keys and value is None))
            for key, value in variables.items()
        ):
            _deny(
                findings,
                "lambda_environment_unknown",
                address,
                "Lambda environment variables must be known string key/value pairs.",
            )
        elif sum(
            len(key.encode("utf-8"))
            + (len(value.encode("utf-8")) if isinstance(value, str) else 2048)
            for key, value in variables.items()
        ) > 4096:
            _deny(
                findings,
                "lambda_environment_too_large",
                address,
                "Lambda environment variables exceed AWS's aggregate 4 KB limit.",
            )
        elif any(
            _lambda_environment_key_is_secret_like(key)
            and not (
                key in bound_secret_keys
                or _lambda_environment_secret_arn_is_scoped(
                    key, value, expected_account_id, expected_region
                )
            )
            for key, value in variables.items()
        ):
            _deny(
                findings,
                "lambda_environment_secret_key_denied",
                address,
                "Secret-like Lambda environment variable names are denied; use a managed secret reference.",
            )


def _lambda_environment_key_is_secret_like(key: str) -> bool:
    normalized = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", key)
    tokens = re.findall(r"[A-Za-z0-9]+", normalized)
    compact_key = re.sub(r"[^A-Z0-9]", "", key.upper())
    return any(marker in compact_key for marker in LAMBDA_SECRET_ENVIRONMENT_KEY_PARTS) or any(
        marker in token.upper()
        for token in tokens
        for marker in LAMBDA_SECRET_ENVIRONMENT_KEY_PARTS
    )


def _lambda_environment_secret_arn_is_scoped(
    key: str, value: Any, expected_account_id: str, expected_region: str
) -> bool:
    if not key.endswith("_SECRET_ARN"):
        return False
    parts = value.split(":", maxsplit=5) if isinstance(value, str) else []
    return (
        len(parts) == 6
        and parts[0] == "arn"
        and parts[1] == "aws"
        and parts[2] == "secretsmanager"
        and parts[3] == expected_region
        and parts[4] == expected_account_id
        and parts[5].startswith("secret:")
        and len(parts[5]) > len("secret:")
    )


def _lambda_execution_role_trust_is_exact(policy: dict[str, Any]) -> bool:
    statements = _statements(policy, require_principal=True)
    allows = [
        statement
        for statement in statements
        if str(statement.get("Effect", "")).lower() == "allow"
    ]
    return bool(allows) and all(
        {action.lower() for action in _string_list(statement.get("Action"))}
        == {"sts:assumerole"}
        and isinstance(statement.get("Principal"), dict)
        and set(statement["Principal"]) == {"Service"}
        and set(_string_list(statement["Principal"].get("Service")))
        == {"lambda.amazonaws.com"}
        and not statement.get("Condition")
        and "NotPrincipal" not in statement
        for statement in allows
    )


def _check_lambda_permissions(
    resources: tuple[dict[str, Any], ...], findings: list[PlanPolicyFinding]
) -> None:
    for item in resources:
        if item.get("type") != "aws_lambda_permission":
            continue
        values = item.get("values")
        address = item.get("address")
        if not isinstance(values, dict):
            _deny(
                findings,
                "lambda_permission_unknown",
                address,
                "The function access permission is missing or unknown.",
            )
            continue
        principal = values.get("principal")
        if not isinstance(principal, str) or not principal:
            _deny(
                findings,
                "lambda_permission_principal_unknown",
                address,
                "The function access principal is missing or unknown.",
            )
            continue
        if principal.strip() != "*":
            continue
        source_arn = values.get("source_arn")
        if not isinstance(source_arn, str) or not source_arn.strip() or source_arn.strip() == "*":
            _deny(
                findings,
                "lambda_unscoped_public_invoke_denied",
                address,
                "The plan grants public function invocation without a scoped source.",
            )
        else:
            _review(
                findings,
                "lambda_public_invoke_review",
                address,
                "The plan permits wildcard-principal function invocation with a source restriction; confirm the source is intended.",
            )


def _after_unknown_by_address(document: dict[str, Any]) -> dict[Any, Any]:
    changes = document.get("resource_changes")
    return {
        item.get("address"): (item.get("change") or {}).get("after_unknown")
        for item in changes if isinstance(item, dict) and isinstance(item.get("change"), dict)
    } if isinstance(changes, list) else {}


def _route_api_id_resolved(values: Any, after_unknown: Any) -> bool:
    """A known API id, or one unknown only because the API is created in this plan.

    The caller has already proven from configuration that the route references
    exactly the planned API's id, so an unknown value cannot name another API.
    """
    if not isinstance(values, dict):
        return False
    api_id = values.get("api_id")
    if isinstance(api_id, str) and api_id:
        return True
    return isinstance(after_unknown, dict) and after_unknown.get("api_id") is True


def _check_api_gateway_routes(
    document: dict[str, Any],
    resources: tuple[dict[str, Any], ...],
    proposal: GeneratedDeploymentProposal,
    findings: list[PlanPolicyFinding],
) -> None:
    authenticated_types = {"JWT", "AWS_IAM", "CUSTOM"}
    planned_by_address = {item.get("address"): item for item in resources}
    proposal_by_id = {item.resource_id: item for item in proposal.resources}
    configured_references = _configured_resource_references(document)
    unknown_by_address = _after_unknown_by_address(document)
    for item in resources:
        if item.get("type") != "aws_apigatewayv2_route":
            continue
        values = item.get("values")
        address = item.get("address")
        route_references = configured_references.get(address, ())
        route_proposal = next(
            (
                candidate
                for candidate in proposal.resources
                if candidate.resource_type == "aws_apigatewayv2_route"
                and f"{candidate.resource_type}.{candidate.name}" == address
            ),
            None,
        )
        api_reference = route_proposal.arguments.get("api_id") if route_proposal else None
        api_proposal = (
            proposal_by_id.get(api_reference.get("resource_id"))
            if isinstance(api_reference, dict)
            and api_reference.get("kind") == "resource_reference"
            and api_reference.get("output_name") == "id"
            else None
        )
        expected_api_address = (
            f"{api_proposal.resource_type}.{api_proposal.name}" if api_proposal else None
        )
        api_references = tuple(
            reference
            for reference in route_references
            if reference.startswith("aws_apigatewayv2_api.")
        )
        planned_api = planned_by_address.get(expected_api_address)
        if (
            api_proposal is None
            or api_proposal.resource_type != "aws_apigatewayv2_api"
            or not any(output.name == "id" for output in api_proposal.outputs)
            or set(api_references) not in (
                {f"{expected_api_address}.id"},
                _expected_reference_traversal(expected_api_address, "id"),
            )
            or not isinstance(planned_api, dict)
            or planned_api.get("type") != "aws_apigatewayv2_api"
            or not _route_api_id_resolved(values, unknown_by_address.get(address))
        ):
            _deny(
                findings,
                "api_gateway_route_target_not_owned",
                address,
                "The API route must reference exactly one API included in this deployment.",
            )
        authorization_type = values.get("authorization_type") if isinstance(values, dict) else None
        if not isinstance(authorization_type, str) or authorization_type not in authenticated_types | {"NONE"}:
            _deny(
                findings,
                "api_gateway_route_authorization_unknown",
                address,
                "DavDeploy could not verify the authorization configured for this API route.",
            )
        elif authorization_type == "NONE":
            _review(
                findings,
                "api_gateway_open_route_review",
                address,
                "This API route allows open access. Confirm that public access is required before approval.",
            )


def _check_iam_permissions(
    policy: dict[str, Any],
    address: Any,
    expected_account_id: str,
    findings: list[PlanPolicyFinding],
    *,
    allow_exact_rds_secret_grant: bool = False,
) -> None:
    for statement in _statements(policy, require_resource=True):
        if str(statement.get("Effect", "")).lower() != "allow":
            continue
        if "NotResource" in statement:
            _deny(
                findings,
                "iam_not_resource_policy_denied",
                address,
                "An IAM allow policy uses NotResource, so its effective resource scope cannot be safely bounded.",
            )
            continue
        if "NotAction" in statement:
            _deny(
                findings,
                "iam_not_action_policy_denied",
                address,
                "An IAM allow policy uses NotAction, so its effective permissions cannot be safely bounded.",
            )
            continue
        actions = _string_list(statement.get("Action"))
        resources = _string_list(statement.get("Resource"))
        normalized_actions = {item.lower() for item in actions}
        if not allow_exact_rds_secret_grant and any(
            fnmatchcase(secret_action.lower(), action.lower())
            for action in actions
            for secret_action in SECRET_VALUE_READ_ACTIONS
        ):
            _deny(
                findings,
                "iam_secret_value_read_unbound",
                address,
                "The plan grants secret value reads that are not bound to a verified secret reference.",
            )
        wildcard_resource = any("*" in item or "?" in item for item in resources)
        pass_role = "iam:passrole" in normalized_actions
        broad_assume_role = any(
            action == "sts:*"
            or action.startswith("sts:assume") and action != "sts:assumerole"
            for action in normalized_actions
        )
        if broad_assume_role:
            _deny(
                findings,
                "sts_assume_role_unbounded_denied",
                address,
                "The plan uses a wildcard role-assumption action that cannot be safely bounded.",
            )
            continue
        if any("*" in action or "?" in action for action in actions):
            _deny(
                findings,
                "iam_privileged_wildcard",
                address,
                "The plan grants wildcard IAM permissions. Name each required action explicitly.",
            )
            continue
        if any(
            action.startswith(("s3:", "sqs:", "dynamodb:"))
            for action in normalized_actions
        ) and any(_unbounded_data_resource(resource) for resource in resources):
            _deny(
                findings,
                "iam_data_resource_unbounded",
                address,
                "The plan grants data-service access outside an exact bucket, queue, table, or table index scope.",
            )
            continue
        iam_mutations = {
            action
            for action in normalized_actions
            if action.startswith("iam:")
            and not action.startswith(("iam:get", "iam:list"))
            and action != "iam:passrole"
        }
        if iam_mutations:
            _deny(
                findings,
                "iam_permission_management_denied",
                address,
                "The plan grants IAM permission-management actions that could change or delegate account access.",
            )
        if pass_role:
            if not _pass_role_is_bounded(
                resources, statement.get("Condition"), expected_account_id
            ):
                _deny(
                    findings,
                    "iam_passrole_unbounded_denied",
                    address,
                    "The plan can pass a role without an exact same-account role ARN and a literal iam:PassedToService condition.",
                )
            else:
                _review(
                    findings,
                    "iam_passrole_requires_review",
                    address,
                    "The plan passes a specific role to a named AWS service; confirm the role permissions and service use before approval.",
                )
        assume_role = "sts:assumerole" in normalized_actions
        if assume_role:
            if wildcard_resource or not _same_account_role_resources(
                resources, expected_account_id
            ):
                _deny(
                    findings,
                    "sts_assume_role_unbounded_denied",
                    address,
                    "The plan grants role assumption outside a fixed same-account role scope.",
                )
            else:
                _review(
                    findings,
                    "sts_assume_role_requires_review",
                    address,
                    "The plan grants role assumption for a specific same-account role; review the target trust and application need.",
                )


def _unbounded_data_resource(resource: str, service: str | None = None) -> bool:
    """Allow complete data ARNs and only the exact S3/DynamoDB child scopes."""
    partition = r"aws(?:-[a-z0-9-]+)?"
    bucket = r"[a-z0-9](?:[a-z0-9.-]{1,61}[a-z0-9])"
    allowed_patterns = {
        "s3": (
            rf"arn:{partition}:s3:::{bucket}(?:/[^*?]+)?",
            rf"arn:{partition}:s3:::{bucket}/\*",
        ),
        "sqs": (
            rf"arn:{partition}:sqs:[a-z0-9-]+:\d{{12}}:(?:[A-Za-z0-9_-]{{1,80}}|[A-Za-z0-9_-]{{1,75}}\.fifo)",
        ),
        "dynamodb": (
            rf"arn:{partition}:dynamodb:[a-z0-9-]+:\d{{12}}:table/[A-Za-z0-9_.-]{{3,255}}",
            rf"arn:{partition}:dynamodb:[a-z0-9-]+:\d{{12}}:table/[A-Za-z0-9_.-]{{3,255}}/index/[A-Za-z0-9_.-]{{3,255}}",
            rf"arn:{partition}:dynamodb:[a-z0-9-]+:\d{{12}}:table/[A-Za-z0-9_.-]{{3,255}}/index/\*",
        ),
    }
    patterns = (
        allowed_patterns.get(service, ())
        if service is not None
        else tuple(pattern for group in allowed_patterns.values() for pattern in group)
    )
    return not any(re.fullmatch(pattern, resource) for pattern in patterns)


def _same_account_role_resources(resources: tuple[str, ...], account_id: str) -> bool:
    if not resources:
        return False
    return all(
        bool(
            re.fullmatch(
                rf"arn:[a-z0-9-]+:iam::{account_id}:role/"
                r"(?:[A-Za-z0-9+=,.@_-]+/)*[A-Za-z0-9+=,.@_-]+",
                resource,
            )
        )
        for resource in resources
    )


def _pass_role_is_bounded(resources: tuple[str, ...], condition: Any, account_id: str) -> bool:
    if not _same_account_role_resources(resources, account_id) or not isinstance(condition, dict):
        return False
    if set(condition) != {"StringEquals"}:
        return False
    equals = condition.get("StringEquals")
    if not isinstance(equals, dict) or set(equals) != {"iam:PassedToService"}:
        return False
    service = equals.get("iam:PassedToService") if isinstance(equals, dict) else None
    service_names = (
        (service,)
        if isinstance(service, str)
        else tuple(service)
        if isinstance(service, list)
        else ()
    )
    return bool(service_names) and all(
        isinstance(value, str) and bool(re.fullmatch(r"[a-z0-9-]+\.amazonaws\.com(?:\.cn)?", value))
        for value in service_names
    )


def _check_role_trust(
    policy: dict[str, Any],
    address: Any,
    expected_account_id: str,
    findings: list[PlanPolicyFinding],
) -> None:
    for statement in _statements(policy, require_principal=True):
        if str(statement.get("Effect", "")).lower() != "allow":
            continue
        if "NotPrincipal" in statement:
            _deny(
                findings,
                "iam_not_principal_trust_denied",
                address,
                "An IAM role trust allow uses NotPrincipal and cannot be safely bounded.",
            )
            continue
        principal = statement.get("Principal")
        if principal == "*":
            _deny(
                findings,
                "iam_wildcard_trust",
                address,
                "The role trust policy accepts an unrestricted principal.",
            )
            continue
        principals = principal if isinstance(principal, dict) else {"AWS": principal}
        same_account_aws_principal = False
        for principal_type, raw_values in principals.items():
            values = _string_list(raw_values)
            if not values or any("*" in value or "?" in value for value in values):
                _deny(
                    findings,
                    "iam_wildcard_trust",
                    address,
                    "The role trust policy contains a wildcard or malformed principal.",
                )
                continue
            if principal_type == "Service":
                if any(
                    not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*\.amazonaws\.com(?:\.cn)?", value)
                    for value in values
                ):
                    _deny(
                        findings,
                        "iam_unverified_trust_principal_denied",
                        address,
                        "The role trust policy contains a service principal outside the verified AWS service-name format.",
                    )
            elif principal_type == "AWS":
                if all(_is_same_account_principal(value, expected_account_id) for value in values):
                    same_account_aws_principal = True
                else:
                    _deny(
                        findings,
                        "iam_external_trust_denied",
                        address,
                        "The role trust policy grants access to an external or unverified AWS principal.",
                    )
            else:
                _deny(
                    findings,
                    "iam_unverified_trust_principal_denied",
                    address,
                    "The role trust policy uses an unverified principal type.",
                )
        if same_account_aws_principal:
            _review(
                findings,
                "iam_same_account_trust_requires_review",
                address,
                "The role trust policy accepts an AWS principal in this account; confirm that principal should assume the role.",
            )


def _is_same_account_principal(value: str, account_id: str) -> bool:
    if value == account_id or re.fullmatch(
        rf"arn:[a-z0-9-]+:iam::{account_id}:root", value
    ):
        return True
    return bool(
        re.fullmatch(
            rf"arn:[a-z0-9-]+:iam::{account_id}:(?:role|user)/"
            r"(?:[A-Za-z0-9+=,.@_-]+/)*[A-Za-z0-9+=,.@_-]+",
            value,
        )
    )


def _statements(
    policy: dict[str, Any], *, require_resource: bool = False, require_principal: bool = False
) -> tuple[dict[str, Any], ...]:
    statements = policy.get("Statement")
    if isinstance(statements, dict):
        statements = [statements]
    if not isinstance(statements, list) or not statements or any(not isinstance(item, dict) for item in statements):
        raise GeneratedPlanPolicyError("security policy statements are malformed")
    for statement in statements:
        if statement.get("Effect") not in {"Allow", "Deny"}:
            raise GeneratedPlanPolicyError("security policy effect is malformed")
        action_fields = [key for key in ("Action", "NotAction") if key in statement]
        if len(action_fields) != 1 or not _string_list(statement[action_fields[0]]):
            raise GeneratedPlanPolicyError("security policy actions are malformed")
        resource_fields = [key for key in ("Resource", "NotResource") if key in statement]
        if len(resource_fields) > 1 or require_resource and len(resource_fields) != 1:
            raise GeneratedPlanPolicyError("security policy resources are malformed")
        if resource_fields and not _string_list(statement[resource_fields[0]]):
            raise GeneratedPlanPolicyError("security policy resources are malformed")
        principal_fields = [key for key in ("Principal", "NotPrincipal") if key in statement]
        if len(principal_fields) > 1 or require_principal and len(principal_fields) != 1:
            raise GeneratedPlanPolicyError("security policy principals are malformed")
        if principal_fields and not _valid_principal(statement[principal_fields[0]]):
            raise GeneratedPlanPolicyError("security policy principals are malformed")
    return tuple(statements)


def _valid_principal(value: Any) -> bool:
    if value == "*" or isinstance(value, str) and bool(value):
        return True
    if not isinstance(value, dict) or not value:
        return False
    return all(bool(_string_list(child)) for child in value.values())


def _string_list(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,)
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return tuple(value)
    return ()


def _is_public_source(rule: dict[str, Any]) -> bool:
    sources = []
    for key in ("cidr_ipv4", "cidr_ipv6"):
        if rule.get(key):
            sources.append(rule[key])
    for key in ("cidr_blocks", "ipv6_cidr_blocks"):
        value = rule.get(key, [])
        if isinstance(value, list):
            sources.extend(value)
    for source in sources:
        if not isinstance(source, str):
            continue
        try:
            network = ipaddress.ip_network(source, strict=False)
        except ValueError:
            continue
        if network.is_global:
            return True
    return False


def _source_is_unknown(rule: dict[str, Any]) -> bool:
    """Fail closed when Terraform cannot prove an ingress source is scoped."""
    source_keys = (
        "cidr_ipv4", "cidr_ipv6", "cidr_blocks", "ipv6_cidr_blocks",
        "prefix_list_ids", "prefix_list_id", "source_security_group_id",
        "referenced_security_group_id", "security_groups", "self",
    )
    present = [key for key in source_keys if key in rule]
    if not present:
        return True
    has_source = False
    for key in present:
        value = rule[key]
        if value is None:
            continue
        if key == "self":
            if value is not True and value is not False:
                return True
            has_source = has_source or value is True
            continue
        if value == "" or value == []:
            continue
        values = value if isinstance(value, list) else [value]
        if any(not isinstance(item, str) or not item for item in values):
            return True
        if key in {"cidr_ipv4", "cidr_ipv6", "cidr_blocks", "ipv6_cidr_blocks"}:
            try:
                for item in values:
                    ipaddress.ip_network(item, strict=False)
            except ValueError:
                return True
        has_source = True
    return not has_source


def _integer(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _deny(findings: list[PlanPolicyFinding], code: str, address: Any, message: str) -> None:
    findings.append(PlanPolicyFinding(code, "deny", _safe_address(address), message))


def _review(findings: list[PlanPolicyFinding], code: str, address: Any, message: str) -> None:
    findings.append(PlanPolicyFinding(code, "review", _safe_address(address), message))


def _safe_address(address: Any) -> str | None:
    if not isinstance(address, str) or len(address) > 1_024:
        return None
    if re.fullmatch(r"(?:module\.[A-Za-z0-9_-]+\.)*[A-Za-z][A-Za-z0-9_]*\.[A-Za-z][A-Za-z0-9_]*", address):
        return address
    return None
