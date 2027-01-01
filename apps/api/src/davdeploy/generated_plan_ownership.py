"""Trusted ownership metadata for generated, plan-only Terraform work."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from davdeploy.regions import CERTIFICATE_PROVIDER_ALIAS

# The only DavDeploy-prefixed tags a proposal may carry: the container compiler's runtime
# markers on a task role, which the apply role's conditions and the plan policy read.
# The contract accepts them from trusted compiler output only.
TRUSTED_RUNTIME_ROLE_TAGS = frozenset({
    ("DavDeployRuntimeCapability", "polly-synthesize-speech"),
    ("DavDeployPrivateUploads", "true"),
})


class PlanOwnershipError(ValueError):
    """Ownership cannot be represented or verified safely for this plan."""


# The top-level Terraform resource is not the only AWS object these resource
# types can create. Until their nested or propagated tags are independently
# checked in plan output, a tag on the parent resource is insufficient proof.
RESOURCE_TYPES_WITH_UNPROVEN_CHILD_OWNERSHIP = frozenset(
    {
        "aws_autoscaling_group",
        "aws_batch_compute_environment",
        "aws_cloudformation_stack",
        "aws_ec2_fleet",
        "aws_ecs_service",
        "aws_eks_node_group",
        "aws_instance",
        "aws_lambda_function",
        "aws_launch_configuration",
        "aws_launch_template",
        "aws_spot_fleet_request",
    }
)
_S3_STATE_OWNED_CHILDREN = frozenset({
    "aws_s3_bucket_ownership_controls", "aws_s3_bucket_policy",
    "aws_s3_bucket_public_access_block", "aws_s3_bucket_server_side_encryption_configuration",
    "aws_s3_bucket_versioning",
})
UNTAGGABLE_RESOURCE_TYPES_WITH_STATE_OWNERSHIP = frozenset({
    "aws_apigatewayv2_route", "aws_apigatewayv2_integration", "aws_iam_role_policy",
    "aws_lambda_permission", "aws_route", "aws_route_table_association", *_S3_STATE_OWNED_CHILDREN,
    "aws_cloudfront_origin_access_control",
    # Terraform waiting for ACM to issue a certificate; it creates nothing in AWS.
    "aws_acm_certificate_validation",
    # An app client lives inside its user pool, which carries the tags.
    "aws_cognito_user_pool_client",
})


@dataclass(frozen=True)
class PlanOwnershipScope:
    """Server-owned identifiers bound to one exact plan request.

    These values must come from an authorized workspace/revision lookup. They
    must never be populated from Nova's proposal or customer-provided tags.
    Raw tenant identifiers are not written to customer AWS resource tags.
    Their SHA-256 values are stable correlators, not anonymization. ``plan_id``
    is a trusted immutable platform identifier, not the hash of the saved
    Terraform plan that this configuration produces.

    Tags are mutable metadata for ownership correlation and recovery. They are
    not an authorization boundary; hosted lifecycle must use tenant-scoped
    remote-state keys, tenant authorization and IAM isolation.
    """

    organization_id: str
    workspace_id: str
    project_id: str
    plan_id: str
    revision_id: str
    environment_id: str | None = None

    def __post_init__(self) -> None:
        for name in ("organization_id", "workspace_id", "project_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value or value != value.strip() or len(value) > 160:
                raise PlanOwnershipError(f"trusted {name} is invalid")
        if self.environment_id is not None and (
            not isinstance(self.environment_id, str)
            or not self.environment_id
            or self.environment_id != self.environment_id.strip()
            or len(self.environment_id) > 160
        ):
            raise PlanOwnershipError("trusted environment_id is invalid")
        for name in ("plan_id", "revision_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value or value != value.strip() or len(value) > 160:
                raise PlanOwnershipError(f"trusted {name} is invalid")

    @staticmethod
    def _identifier_tag(value: str) -> str:
        return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()

    def tags(self) -> dict[str, str]:
        """Return the exact reserved ownership tags for this trusted scope."""
        result = {
            "DavDeployManagedBy": "davdeploy",
            "DavDeployOrganization": self._identifier_tag(self.organization_id),
            "DavDeployWorkspace": self._identifier_tag(self.workspace_id),
            "DavDeployProject": self._identifier_tag(self.project_id),
            "DavDeployPlanId": self._identifier_tag(self.plan_id),
            "DavDeploySourceRevision": self._identifier_tag(self.revision_id),
        }
        if self.environment_id is not None:
            result["DavDeployEnvironment"] = self._identifier_tag(self.environment_id)
        return result

    def plan_id_sha256(self) -> str:
        return hashlib.sha256(self.plan_id.encode("utf-8")).hexdigest()

    def scope_sha256(self) -> str:
        encoded = json.dumps(self.tags(), sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class UntaggedResourceOwnershipRecord:
    """Exact Terraform address recorded as owned by one trusted remote state."""

    address: str
    resource_type: str


def _lambda_log_group_ownership_is_explicit(resources: dict[str, Any], instances: Any) -> bool:
    """Allow only unpublished functions with one same-plan, explicitly owned log group."""
    groups = resources.get("aws_cloudwatch_log_group")
    if not isinstance(instances, dict) or not instances or not isinstance(groups, dict):
        return False
    for function in instances.values():
        if not isinstance(function, dict):
            return False
        name = function.get("function_name")
        if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name)
                or function.get("publish") is not False):
            return False
        if any(function.get(key) not in (None, [], {}) for key in (
            "vpc_config", "layers", "file_system_config", "dead_letter_config",
            "snap_start", "code_signing_config_arn", "image_uri",
        )):
            return False
        # PassThrough tracing creates no X-Ray resources; plan policy needs the
        # value explicit (known) rather than left to the provider default.
        if function.get("tracing_config") not in (None, [], {}, [{"mode": "PassThrough"}]):
            return False
        logging = function.get("logging_config")
        expected_name = f"/aws/lambda/{name}"
        if logging != [{"log_format": "Text", "log_group": expected_name}]:
            return False
        matches = [key for key, group in groups.items()
                   if isinstance(key, str) and isinstance(group, dict) and group.get("name") == expected_name]
        dependencies = function.get("depends_on")
        if (len(matches) != 1 or not isinstance(dependencies, list)
                or f"aws_cloudwatch_log_group.{matches[0]}" not in dependencies):
            return False
    return True


def _same_plan_reference(resources: dict[str, Any], value: Any, resource_type: str, output: str,
                         suffix: str = "") -> bool:
    if not isinstance(value, str):
        return False
    pattern = r"\$\{" + re.escape(resource_type) + r"\.([a-z][a-z0-9_]{0,62})\." + re.escape(output) + r"\}" + re.escape(suffix)
    match = re.fullmatch(pattern, value)
    targets = resources.get(resource_type)
    return bool(match and isinstance(targets, dict) and isinstance(targets.get(match.group(1)), dict))


def _same_plan_named_parent(resources: dict[str, Any], arguments: dict[str, Any], kind: str,
                            field: str, name_field: str) -> bool:
    name, dependencies, targets = arguments.get(field), arguments.get("depends_on"), resources.get(kind)
    if not isinstance(name, str) or not isinstance(dependencies, list) or not isinstance(targets, dict):
        return False
    matches = [
        address
        for address, target in targets.items()
        if isinstance(address, str)
        and isinstance(target, dict)
        and (
            target.get(name_field) == name
            or name == f"${{{kind}.{address}.{name_field}}}"
        )
    ]
    return len(matches) == 1 and f"{kind}.{matches[0]}" in dependencies


def _untagged_relationship_is_bound(resources: dict[str, Any], kind: str, arguments: dict[str, Any]) -> bool:
    if kind == "aws_apigatewayv2_route":
        return True  # Existing state-owned route contract.
    if kind in _S3_STATE_OWNED_CHILDREN:
        return _same_plan_reference(resources, arguments.get("bucket"), "aws_s3_bucket", "id")
    if kind == "aws_iam_role_policy":
        return _same_plan_named_parent(resources, arguments, "aws_iam_role", "role", "name")
    if kind == "aws_apigatewayv2_integration":
        return (_same_plan_reference(resources, arguments.get("api_id"), "aws_apigatewayv2_api", "id")
                and _same_plan_reference(resources, arguments.get("integration_uri"), "aws_lambda_function", "invoke_arn"))
    if kind == "aws_route":
        # Only the default route of this plan's route table to this plan's gateway.
        return (_same_plan_reference(resources, arguments.get("route_table_id"), "aws_route_table", "id")
                and _same_plan_reference(resources, arguments.get("gateway_id"), "aws_internet_gateway", "id")
                and arguments.get("destination_cidr_block") == "0.0.0.0/0"
                and set(arguments) == {"route_table_id", "gateway_id", "destination_cidr_block"})
    if kind == "aws_route_table_association":
        # Binds one of this plan's subnets to one of this plan's route tables.
        return (_same_plan_reference(resources, arguments.get("subnet_id"), "aws_subnet", "id")
                and _same_plan_reference(resources, arguments.get("route_table_id"), "aws_route_table", "id")
                and set(arguments) <= {"subnet_id", "route_table_id"})
    if kind == "aws_acm_certificate_validation":
        # Waits on exactly one of this plan's certificates.
        # Outside us-east-1 the runner gives it, with the certificate, CloudFront's certificate provider.
        provider = arguments.get("provider", f"aws.{CERTIFICATE_PROVIDER_ALIAS}")
        return (_same_plan_reference(resources, arguments.get("certificate_arn"), "aws_acm_certificate", "arn")
                and set(arguments) - {"provider"} == {"certificate_arn"}
                and provider == f"aws.{CERTIFICATE_PROVIDER_ALIAS}")
    if kind == "aws_cognito_user_pool_client":
        return _same_plan_reference(resources, arguments.get("user_pool_id"), "aws_cognito_user_pool", "id")
    if kind == "aws_lambda_permission":
        return (arguments.get("principal") == "apigateway.amazonaws.com"
                and arguments.get("action") == "lambda:InvokeFunction"
                and _same_plan_named_parent(resources, arguments, "aws_lambda_function", "function_name", "function_name")
                and _same_plan_reference(resources, arguments.get("source_arn"), "aws_apigatewayv2_api", "execution_arn", "/*/*"))
    return False


def _origin_access_control_is_bound(
    resources: dict[str, Any], kind: str, name: str, arguments: dict[str, Any],
) -> bool:
    """An S3 signing control, used by exactly one of this plan's distributions."""
    if kind != "aws_cloudfront_origin_access_control" or arguments.get("origin_access_control_origin_type") != "s3":
        return False
    reference = f"${{aws_cloudfront_origin_access_control.{name}.id}}"
    users = [
        address for address, distribution in (resources.get("aws_cloudfront_distribution") or {}).items()
        if isinstance(distribution, dict) and any(
            isinstance(origin, dict) and origin.get("origin_access_control_id") == reference
            for origin in distribution.get("origin") or []
        )
    ]
    return len(users) == 1


def _has_unproven_child_ownership(kind: str, resources: dict[str, Any], instances: Any) -> bool:
    return (kind in RESOURCE_TYPES_WITH_UNPROVEN_CHILD_OWNERSHIP and not (
        kind == "aws_lambda_function" and _lambda_log_group_ownership_is_explicit(resources, instances)
    ) and not (kind == "aws_ecs_service" and _ecs_service_tags_propagate(instances))
        and not (kind == "aws_launch_template" and _launch_template_specs_are_trusted(instances))
        and not (kind == "aws_instance" and _instances_launch_from_planned_templates(resources, instances)))


# What an instance launched from a template creates; the tagger tags each at launch.
LAUNCH_TAGGED_CHILDREN = ("instance", "network-interface", "volume")
_INSTANCE_CHILD_BLOCKS = ("ebs_block_device", "network_interface", "root_block_device", "volume_tags",
                          "ami", "subnet_id", "vpc_security_group_ids", "security_groups")


def _launch_template_specs_are_trusted(instances: Any) -> bool:
    """A launch template's only children are what it launches; the proposal may not tag them itself."""
    return isinstance(instances, dict) and bool(instances) and all(
        isinstance(block, dict) and "tag_specifications" not in block for block in instances.values()
    )


def _instances_launch_from_planned_templates(resources: dict[str, Any], instances: Any) -> bool:
    """Each instance launches from a template in this plan and creates no volume or interface of its own."""
    templates = resources.get("aws_launch_template")
    names = set(templates) if isinstance(templates, dict) else set()
    if not isinstance(instances, dict) or not instances or not names:
        return False
    for block in instances.values():
        launch = block.get("launch_template") if isinstance(block, dict) else None
        reference = launch[0].get("id") if isinstance(launch, list) and len(launch) == 1 \
            and isinstance(launch[0], dict) else None
        match = re.fullmatch(r"\$\{aws_launch_template\.([A-Za-z0-9_-]+)\.id\}", reference or "")
        if match is None or match.group(1) not in names or any(key in block for key in _INSTANCE_CHILD_BLOCKS):
            return False
    return True


def _ecs_service_tags_propagate(instances: Any) -> bool:
    """An ECS service's tasks are its only children; ECS copies the service's tags onto each."""
    return isinstance(instances, dict) and bool(instances) and all(
        isinstance(block, dict) and block.get("propagate_tags") == "SERVICE"
        and block.get("enable_ecs_managed_tags") is True
        for block in instances.values()
    )


def _validate_untagged_state(resource_type: str, remote_state_id: str | None,
                             state_scope: str | None, expected_scope: str | None) -> None:
    if remote_state_id is None or state_scope is None or state_scope != expected_scope:
        raise PlanOwnershipError(
            f"AWS resource type {resource_type} has no safely writable ownership tags or verified remote state"
        )
    try:
        if str(UUID(remote_state_id)) != remote_state_id.lower():
            raise ValueError
    except (AttributeError, TypeError, ValueError):
        raise PlanOwnershipError("trusted remote-state identity is invalid") from None
    if not re.fullmatch(r"[a-f0-9]{64}", state_scope):
        raise PlanOwnershipError("trusted remote-state scope is invalid")


def inject_trusted_ownership_tags(
    configuration: dict[str, Any],
    provider_schema_document: dict[str, Any],
    ownership_scope: PlanOwnershipScope,
    *,
    remote_state_id: str | None = None,
    remote_state_scope_sha256: str | None = None,
    expected_remote_state_scope_sha256: str | None = None,
) -> tuple[UntaggedResourceOwnershipRecord, ...]:
    """Tag supported AWS resources and record exact state-owned exceptions.

    A resource without a safely writable ``map(string)`` tags argument is
    accepted only when a trusted, tenant-scoped state identity has already
    been verified. Its exact Terraform address is then bound to that state in
    the saved-plan manifest. Child-expanding types remain rejected below.
    """
    provider_schemas = provider_schema_document.get("provider_schemas")
    provider = (
        provider_schemas.get("registry.terraform.io/hashicorp/aws")
        if isinstance(provider_schemas, dict)
        else None
    )
    schemas = provider.get("resource_schemas") if isinstance(provider, dict) else None
    resources = configuration.get("resource")
    if not isinstance(schemas, dict) or not isinstance(resources, dict):
        raise PlanOwnershipError("pinned AWS tagging schema is unavailable")

    reserved_tags = ownership_scope.tags()
    aws_resources = 0
    untaggable: list[UntaggedResourceOwnershipRecord] = []
    for resource_type, instances in resources.items():
        if not isinstance(resource_type, str) or not resource_type.startswith("aws_"):
            continue
        if _has_unproven_child_ownership(resource_type, resources, instances):
            raise PlanOwnershipError(
                f"AWS resource type {resource_type} has child resources without verified ownership tags"
            )
        if not isinstance(instances, dict):
            raise PlanOwnershipError("generated AWS resource configuration is malformed")
        resource_schema = schemas.get(resource_type)
        block = resource_schema.get("block") if isinstance(resource_schema, dict) else None
        attributes = block.get("attributes") if isinstance(block, dict) else None
        tags_schema = attributes.get("tags") if isinstance(attributes, dict) else None
        tags_type = tags_schema.get("type") if isinstance(tags_schema, dict) else None
        writable = isinstance(tags_schema, dict) and (
            tags_schema.get("optional") is True or tags_schema.get("required") is True
        )
        if (
            tags_type != ["map", "string"]
            or not writable
            or tags_schema.get("sensitive") is True
        ):
            if resource_type not in UNTAGGABLE_RESOURCE_TYPES_WITH_STATE_OWNERSHIP:
                raise PlanOwnershipError(
                    f"AWS resource type {resource_type} has no supported ownership mechanism"
                )
            _validate_untagged_state(resource_type, remote_state_id, remote_state_scope_sha256,
                                     expected_remote_state_scope_sha256)
            for instance_name, arguments in instances.items():
                if not isinstance(instance_name, str) or not isinstance(arguments, dict):
                    raise PlanOwnershipError("generated AWS resource configuration is malformed")
                if "tags" in arguments:
                    raise PlanOwnershipError("proposal supplied tags for an untaggable AWS resource")
                if not (_untagged_relationship_is_bound(resources, resource_type, arguments)
                        or _origin_access_control_is_bound(resources, resource_type, instance_name, arguments)):
                    raise PlanOwnershipError("untaggable resource is not bound to its exact planned parent")
                untaggable.append(
                    UntaggedResourceOwnershipRecord(
                        address=f"{resource_type}.{instance_name}",
                        resource_type=resource_type,
                    )
                )
                aws_resources += 1
            continue
        for instance_name, arguments in instances.items():
            if not isinstance(instance_name, str) or not isinstance(arguments, dict):
                raise PlanOwnershipError("generated AWS resource configuration is malformed")
            current = arguments.get("tags", {})
            if not isinstance(current, dict) or any(not isinstance(key, str) for key in current):
                raise PlanOwnershipError("generated AWS resource tags are malformed")
            # Proposal-supplied tags are untrusted. Silently discard reserved
            # ownership keys so a model-generated collision cannot block a
            # safe plan, then overlay values derived from the trusted scope.
            customer_tags = {
                key: value
                for key, value in current.items()
                if not key.casefold().startswith("davdeploy")
                or (resource_type == "aws_iam_role" and (key, value) in TRUSTED_RUNTIME_ROLE_TAGS)
            }
            arguments["tags"] = {**customer_tags, **reserved_tags}
            if resource_type == "aws_launch_template":
                # The instance, its volumes and network interfaces carry the same tags from launch.
                arguments["tag_specifications"] = [
                    {"resource_type": child, "tags": dict(reserved_tags)} for child in LAUNCH_TAGGED_CHILDREN
                ]
            aws_resources += 1

    if aws_resources == 0:
        raise PlanOwnershipError("generated plan contains no verifiable AWS resources")
    return tuple(sorted(untaggable, key=lambda item: item.address))
