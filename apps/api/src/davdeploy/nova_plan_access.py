"""Fixed read-only AWS permission profile for the Nova Terraform planner.

The AWS provider is pinned in ``generated_terraform_plan.py``. This profile is
deliberately smaller than AWS ReadOnlyAccess: it excludes customer object and
secret contents, workload invocation, and every mutation action. Unsupported
resource types fail before the customer role is assumed.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass

from davdeploy.generated_deployment_contract import GeneratedDeploymentProposal, GeneratedResource
from davdeploy.generated_plan_static_site_policy import publishes_static_site
from davdeploy.regions import CLOUDFRONT_CERTIFICATE_REGION

PLAN_ROLE_ACCESS_POLICY_VERSION = "nova-plan-read-v1.15"
# Refreshing an Aurora cluster lists global clusters with no resource ARN.
PLAN_RDS_UNSCOPED_READS = ("rds:DescribeGlobalClusters",)
_MAPPING_GET = "lambda:GetEventSourceMapping"

# EC2's Describe APIs in this set do not support resource-level authorization.
# Keep them separate from the ordinary ARN-scoped profile and allow them only
# for a proposal that actually contains the supported private-network types.
# The per-run session policy constrains these reads to the trusted region.
PLAN_NETWORK_METADATA_ACTIONS = (
    "ec2:DescribeInternetGateways",
    # Refreshing a VPC reads its default network ACL and main route table.
    "ec2:DescribeNetworkAcls",
    "ec2:DescribeRouteTables",
    "ec2:DescribeSecurityGroups",
    "ec2:DescribeSubnets",
    "ec2:DescribeVpcAttribute",
    "ec2:DescribeVpcs",
)
# Refreshing the virtual machine blueprint's instance and launch template (also
# without resource-level authorization); only a plan with an instance gets them.
PLAN_VM_METADATA_ACTIONS = (
    "ec2:DescribeImages",
    "ec2:DescribeInstanceAttribute",
    "ec2:DescribeInstanceCreditSpecifications",
    "ec2:DescribeInstanceTypes",
    "ec2:DescribeInstances",
    "ec2:DescribeLaunchTemplateVersions",
    "ec2:DescribeLaunchTemplates",
    "ec2:DescribeNetworkInterfaces",
    # The provider reads a live instance's aws:ec2launchtemplate:id tag on refresh.
    "ec2:DescribeTags",
    "ec2:DescribeVolumes",
)
# Refreshing the Kubernetes blueprint's load balancer, listener and target group:
# Elastic Load Balancing authorizes its reads only against "*".
# What refreshing a user pool and its app client reads (the pool's tags come with it).
PLAN_COGNITO_READS = ("cognito-idp:DescribeUserPool", "cognito-idp:DescribeUserPoolClient",
                      "cognito-idp:GetUserPoolMfaConfig")
PLAN_LOAD_BALANCER_READS = (
    "elasticloadbalancing:DescribeCapacityReservation",
    "elasticloadbalancing:DescribeListenerAttributes",
    "elasticloadbalancing:DescribeListeners",
    "elasticloadbalancing:DescribeLoadBalancerAttributes",
    "elasticloadbalancing:DescribeLoadBalancers",
    "elasticloadbalancing:DescribeTags",
    "elasticloadbalancing:DescribeTargetGroupAttributes",
    "elasticloadbalancing:DescribeTargetGroups",
)
PLAN_KUBERNETES_TYPES = frozenset({"aws_eks_cluster", "aws_lb", "aws_lb_listener", "aws_lb_target_group"})
SUPPORTED_PLAN_NETWORK_RESOURCE_TYPES = frozenset(
    {
        "aws_vpc",
        "aws_subnet",
        "aws_security_group",
        # The container web service's public network.
        "aws_internet_gateway",
        "aws_route",
        "aws_route_table",
        "aws_route_table_association",
        # The virtual machine blueprint's instance and its launch template.
        "aws_instance",
        "aws_launch_template",
    }
)

# Role-level action patterns bound the possible reads. The worker session gets
# an exact provider-version action list and exact resource ARNs. The patterns
# also support explicit denies against direct resource-policy grants.
PLAN_ROLE_READ_ACTIONS = (
    # Refreshing the static website's custom-domain certificate.
    *("acm:DescribeCertificate", "acm:ListTagsForCertificate"),
    "apigateway:GET",
    # Refreshing the static website's distribution and its origin access control.
    *("cloudfront:GetDistribution", "cloudfront:GetOriginAccessControl", "cloudfront:ListTagsForResource"),
    "dynamodb:Describe*",
    "dynamodb:ListTagsOfResource",
    *PLAN_NETWORK_METADATA_ACTIONS,
    *PLAN_VM_METADATA_ACTIONS,
    # Refreshing the container web service and its image repository.
    *("ecr:DescribeRepositories", "ecr:ListTagsForResource"),
    *("ecs:DescribeExpressGatewayService", "ecs:ListTagsForResource"),
    # Refreshing the container worker's service and task definition.
    *("ecs:DescribeServices", "ecs:DescribeTaskDefinition"),
    # Refreshing the Kubernetes blueprint's cluster.
    "eks:DescribeCluster",
    # Refreshing the container cache and the worker's cache-endpoint parameter.
    *("elasticache:DescribeServerlessCaches", "elasticache:ListTagsForResource"),
    # Refreshing the sign-in add-on's user pool and its app client.
    *PLAN_COGNITO_READS,
    *PLAN_LOAD_BALANCER_READS,
    "iam:Get*",
    "iam:List*",
    # Refreshing existing resources: DynamoDB SSE key metadata and log groups.
    "kms:DescribeKey",
    "lambda:Get*",
    "lambda:List*",
    "logs:DescribeLogGroups",
    "logs:ListTagsForResource",
    "rds:DescribeDBClusters",
    "rds:DescribeDBInstances",
    "rds:DescribeDBSubnetGroups",
    "rds:DescribeGlobalClusters",
    "rds:ListTagsForResource",
    "s3:GetAccelerateConfiguration",
    "s3:GetBucket*",
    "s3:Get*Configuration",
    "s3:ListBucket",
    "sqs:Get*",
    "sqs:ListQueueTags",
    *("ssm:DescribeParameters", "ssm:GetParameter", "ssm:GetParameters", "ssm:ListTagsForResource"),
    "sts:GetCallerIdentity",
)
# Reading a function's environment makes Lambda decrypt it as the caller; when
# that is denied the variables are silently dropped and every plan shows drift.
# The role allows it only through Lambda on Lambda's managed key, and denies any
# decrypt not made through Lambda (so a key-policy grant cannot widen it).
PLAN_LAMBDA_DECRYPT = "kms:Decrypt"
PLAN_LAMBDA_VIA_SERVICE = "lambda.*.amazonaws.com"
PLAN_LAMBDA_MANAGED_KEY_ALIAS = "alias/aws/lambda"


def plan_role_decrypt_statements() -> list[dict[str, object]]:
    """The plan role's two Lambda-environment decrypt statements."""
    return [
        {
            "Effect": "Allow",
            "Action": PLAN_LAMBDA_DECRYPT,
            "Resource": "*",
            "Condition": {
                "StringLike": {"kms:ViaService": PLAN_LAMBDA_VIA_SERVICE},
                "ForAnyValue:StringEquals": {"kms:ResourceAliases": PLAN_LAMBDA_MANAGED_KEY_ALIAS},
            },
        },
        {
            "Effect": "Deny",
            "Action": PLAN_LAMBDA_DECRYPT,
            "Resource": "*",
            "Condition": {"StringNotLike": {"kms:ViaService": PLAN_LAMBDA_VIA_SERVICE}},
        },
    ]


PLAN_SCOPED_READ_ACTIONS: dict[str, tuple[str, ...]] = {
    "s3": (
        "s3:GetAccelerateConfiguration",
        "s3:GetBucketAcl",
        "s3:GetBucketCORS",
        "s3:GetBucketLocation",
        "s3:GetBucketLogging",
        "s3:GetBucketNotification",
        "s3:GetBucketObjectLockConfiguration",
        "s3:GetBucketOwnershipControls",
        "s3:GetBucketPolicy",
        "s3:GetBucketPublicAccessBlock",
        "s3:GetBucketRequestPayment",
        "s3:GetBucketTagging",
        "s3:GetBucketVersioning",
        "s3:GetBucketWebsite",
        "s3:GetEncryptionConfiguration",
        "s3:GetLifecycleConfiguration",
        "s3:GetReplicationConfiguration",
        "s3:ListBucket",
    ),
    "dynamodb": (
        "dynamodb:DescribeContinuousBackups",
        "dynamodb:DescribeTable",
        "dynamodb:DescribeTimeToLive",
        "dynamodb:ListTagsOfResource",
    ),
    "sqs": ("sqs:GetQueueAttributes", "sqs:ListQueueTags"),
    "lambda": (
        "lambda:GetEventSourceMapping",
        "lambda:GetFunction",
        "lambda:GetFunctionConfiguration",
        "lambda:GetPolicy",
        "lambda:ListTags",
        "lambda:ListVersionsByFunction",
    ),
    "iam-role": (
        "iam:GetRole",
        "iam:GetRolePolicy",
        "iam:ListAttachedRolePolicies",
        "iam:ListRolePolicies",
        "iam:ListRoleTags",
    ),
    "iam-policy": ("iam:GetPolicy", "iam:GetPolicyVersion", "iam:ListPolicyVersions"),
    "rds-cluster": ("rds:DescribeDBClusters", "rds:ListTagsForResource"),
    "rds-instance": ("rds:DescribeDBInstances", "rds:ListTagsForResource"),
    "rds-subnet-group": (
        "rds:DescribeDBSubnetGroups",
        "rds:ListTagsForResource",
    ),
}

SUPPORTED_PLAN_RESOURCE_TYPES = frozenset(
    {
        "aws_apigatewayv2_api",
        "aws_acm_certificate",
        "aws_acm_certificate_validation",
        "aws_apigatewayv2_authorizer",
        "aws_apigatewayv2_deployment",
        "aws_apigatewayv2_integration",
        "aws_apigatewayv2_integration_response",
        "aws_apigatewayv2_route",
        "aws_apigatewayv2_route_response",
        "aws_apigatewayv2_stage",
        "aws_dynamodb_table",
        "aws_cloudwatch_log_group",
        "aws_cloudfront_distribution",
        "aws_cloudfront_origin_access_control",
        "aws_ecr_repository",
        "aws_ecs_express_gateway_service",
        "aws_ecs_service",
        "aws_ecs_task_definition",
        "aws_elasticache_serverless_cache",
        "aws_cognito_user_pool",
        "aws_cognito_user_pool_client",
        "aws_iam_policy",
        "aws_iam_role",
        "aws_iam_role_policy",
        "aws_iam_role_policy_attachment",
        "aws_lambda_event_source_mapping",
        "aws_lambda_function",
        "aws_lambda_permission",
        "aws_db_instance",
        "aws_db_subnet_group",
        "aws_rds_cluster",
        "aws_rds_cluster_instance",
        "aws_s3_bucket",
        "aws_s3_bucket_acl",
        "aws_s3_bucket_cors_configuration",
        "aws_s3_bucket_lifecycle_configuration",
        "aws_s3_bucket_ownership_controls",
        "aws_s3_bucket_policy",
        "aws_s3_bucket_public_access_block",
        "aws_s3_bucket_server_side_encryption_configuration",
        "aws_s3_bucket_versioning",
        "aws_sqs_queue",
        "aws_sqs_queue_policy",
        "aws_ssm_parameter",
        *PLAN_KUBERNETES_TYPES,
        *SUPPORTED_PLAN_NETWORK_RESOURCE_TYPES,
    }
)


# Planned only through the deterministic container blueprint; free-form
# generation is never offered these types.
BLUEPRINT_ONLY_PLAN_RESOURCE_TYPES = frozenset({
    "aws_acm_certificate", "aws_acm_certificate_validation", "aws_cloudfront_distribution", "aws_cloudfront_origin_access_control",
    "aws_ecr_repository", "aws_ecs_express_gateway_service", "aws_ecs_service", "aws_ecs_task_definition",
    "aws_elasticache_serverless_cache", "aws_internet_gateway", "aws_route", "aws_ssm_parameter",
    "aws_cognito_user_pool", "aws_cognito_user_pool_client",
    "aws_route_table", "aws_route_table_association", "aws_instance", "aws_launch_template",
    *PLAN_KUBERNETES_TYPES,
})
MODEL_PLAN_RESOURCE_TYPES = SUPPORTED_PLAN_RESOURCE_TYPES - BLUEPRINT_ONLY_PLAN_RESOURCE_TYPES


@dataclass(frozen=True)
class NovaPlanAccessFinding:
    """One safe resource-scoping issue suitable for a bounded repair hint."""

    code: str
    message: str
    resource_type: str | None
    argument_field: str | None
    unsupported_resource_types: tuple[str, ...] = ()


class NovaPlanAccessError(ValueError):
    """A proposal cannot run under the fixed customer plan permission profile."""

    def __init__(
        self,
        message: str,
        *,
        unsupported_resource_types: tuple[str, ...] = (),
        resource_type: str | None = None,
        argument_field: str | None = None,
        findings: tuple[NovaPlanAccessFinding, ...] = (),
    ) -> None:
        super().__init__(message)
        self.unsupported_resource_types = unsupported_resource_types
        self.resource_type = resource_type
        self.argument_field = argument_field
        self.findings = findings


def _raise_plan_access_findings(findings: list[NovaPlanAccessFinding]) -> None:
    bounded = list(dict.fromkeys(findings))[:8]
    if not bounded:
        return
    unsupported_types = tuple(
        sorted({item for finding in bounded for item in finding.unsupported_resource_types})
    )
    first = bounded[0]
    message = (
        first.message
        if len(bounded) == 1
        else "proposal contains multiple independently unscopable resources"
    )
    raise NovaPlanAccessError(
        message,
        unsupported_resource_types=unsupported_types,
        resource_type=first.resource_type,
        argument_field=first.argument_field,
        findings=tuple(bounded),
    )


def _unsupported_plan_findings(proposal: GeneratedDeploymentProposal) -> list[NovaPlanAccessFinding]:
    unsupported = sorted({
        item.resource_type for item in proposal.resources
        if item.resource_type not in SUPPORTED_PLAN_RESOURCE_TYPES
    })
    if len(unsupported) > 8:
        raise NovaPlanAccessError(
            "proposal contains unsupported plan resource types",
            unsupported_resource_types=tuple(unsupported),
        )
    if not unsupported:
        return []
    return [NovaPlanAccessFinding(
        code="unsupported_resource_type",
        message="proposal contains unsupported plan resource types",
        resource_type=None,
        argument_field=None,
        unsupported_resource_types=tuple(unsupported),
    )]


PLAN_ACCESS_ARGUMENT_FIELDS = frozenset(
    {
        "bucket",
        "cluster_identifier",
        "function_name",
        "identifier",
        "name",
        "path",
        "policy_arn",
        "queue_url",
        "role",
    }
)


_PLAN_ACCESS_REPAIR_CODES = {
    "proposal contains unsupported plan resource types": "unsupported_resource_type",
    "resource name cannot be safely scoped": "unsafe_resource_scope",
    "RDS subnet-group name cannot be safely scoped": "unsafe_resource_scope",
    "RDS identifier cannot be safely scoped": "unsafe_resource_scope",
    "IAM role path cannot be safely scoped": "unsafe_resource_scope",
    "IAM role references must target a declared role": "unsafe_resource_reference",
    "IAM attached policy cannot be safely scoped": "unsafe_resource_reference",
    "IAM policy path cannot be safely scoped": "unsafe_resource_scope",
    "proposal has no supported customer plan resources": "no_supported_resources",
}


def nova_plan_access_repair_code(error: NovaPlanAccessError) -> str | None:
    """Classify only fixed, model-correctable access-profile failures."""
    if not isinstance(error, NovaPlanAccessError):
        return None
    return _PLAN_ACCESS_REPAIR_CODES.get(str(error))


@dataclass(frozen=True)
class NovaPlanAccessPolicy:
    version: str
    document: dict[str, object]
    sha256: str


def _aws_partition(region: str) -> str:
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
    return "aws"


def _validate_trusted_plan_target(
    proposal: GeneratedDeploymentProposal, account_id: str, region: str
) -> None:
    if not isinstance(account_id, str) or len(account_id) != 12 or not account_id.isdigit():
        raise NovaPlanAccessError("trusted target account is invalid")
    if not isinstance(region, str) or not re.fullmatch(
        r"[a-z]{2}(?:-[a-z0-9]+)+-\d", region
    ):
        raise NovaPlanAccessError("trusted target region is invalid")
    if proposal.requirements.region != region:
        raise NovaPlanAccessError("proposal region does not match trusted region")


def _validate_plan_log_group(resource: GeneratedResource, proposal: GeneratedDeploymentProposal) -> None:
    log_name = resource.arguments.get("name")
    allowed_names = {f"/aws/lambda/{item.arguments.get('function_name')}"
                     for item in proposal.resources if item.resource_type == "aws_lambda_function"
                     and isinstance(item.arguments.get("function_name"), str)}
    allowed_names |= {f"/aws/ecs/{item.arguments.get('service_name')}"
                      for item in proposal.resources if item.resource_type == "aws_ecs_express_gateway_service"
                      and isinstance(item.arguments.get("service_name"), str)}
    # The virtual machine's container logs, named after its launch template's tenant name.
    allowed_names |= {f"/davdeploy/vm/{item.arguments['name'].removesuffix('-vm')}"
                      for item in proposal.resources if item.resource_type == "aws_launch_template"
                      and isinstance(item.arguments.get("name"), str) and item.arguments["name"].endswith("-vm")}
    if not isinstance(log_name, str) or log_name not in allowed_names:
        raise NovaPlanAccessError("resource name cannot be safely scoped",
                                  resource_type=resource.resource_type, argument_field="name")


def _refresh_metadata_access(
    proposal: GeneratedDeploymentProposal, partition: str, region: str, account_id: str
) -> tuple[set[str], list[str]]:
    """Reads the provider makes when refreshing resources that already exist.

    Bound to this account and region: KMS key metadata (and Lambda's decrypt of
    function environments, via Lambda only) and log group metadata.
    """
    kinds = {resource.resource_type for resource in proposal.resources}
    actions: set[str] = set()
    resources: set[str] = set()
    if kinds & {"aws_dynamodb_table", "aws_lambda_function"}:
        resources.add(f"arn:{partition}:kms:{region}:{account_id}:key/*")
        if "aws_dynamodb_table" in kinds:
            actions.add("kms:DescribeKey")
        if "aws_lambda_function" in kinds:
            actions.add(PLAN_LAMBDA_DECRYPT)
    if "aws_cloudwatch_log_group" in kinds:
        actions.update({"logs:DescribeLogGroups", "logs:ListTagsForResource"})
        resources.add(f"arn:{partition}:logs:{region}:{account_id}:log-group:*")
    if "aws_ecs_express_gateway_service" in kinds:
        actions.update({"ecs:DescribeExpressGatewayService", "ecs:ListTagsForResource"})
    if "aws_ecs_service" in kinds:
        actions.update({"ecs:DescribeServices", "ecs:ListTagsForResource"})
    if "aws_elasticache_serverless_cache" in kinds:
        actions.update({"elasticache:DescribeServerlessCaches", "elasticache:ListTagsForResource"})
    if "aws_cognito_user_pool" in kinds:
        actions.update(PLAN_COGNITO_READS)
    if "aws_ssm_parameter" in kinds:
        actions.update({"ssm:GetParameter", "ssm:GetParameters", "ssm:ListTagsForResource"})
    if "aws_ecr_repository" in kinds:
        actions.update({"ecr:DescribeRepositories", "ecr:ListTagsForResource"})
    if "aws_cloudfront_distribution" in kinds:
        actions.update({"cloudfront:GetDistribution", "cloudfront:ListTagsForResource"})
    if "aws_cloudfront_origin_access_control" in kinds:
        actions.add("cloudfront:GetOriginAccessControl")
    if kinds & {"aws_acm_certificate", "aws_acm_certificate_validation"}:
        actions.update({"acm:DescribeCertificate", "acm:ListTagsForCertificate"})
    return actions, sorted(resources)


def _is_vm_blueprint_proposal(proposal: GeneratedDeploymentProposal) -> bool:
    """The virtual machine, Kubernetes or container blueprint's shape: its launch template, cluster or
    service and its one distribution, no access control."""
    addresses = {f"{item.resource_type}.{item.name}" for item in proposal.resources}
    return ({"aws_launch_template.vm_template", "aws_cloudfront_distribution.vm_edge"} <= addresses
            or {"aws_eks_cluster.cluster", "aws_cloudfront_distribution.eks_edge"} <= addresses
            # A container service's distribution, in front of its endpoint for its custom domain.
            or {"aws_ecs_express_gateway_service.service", "aws_cloudfront_distribution.service_edge"}
            <= addresses) and not any(
        item.resource_type == "aws_cloudfront_origin_access_control" for item in proposal.resources)


def _static_site_plan_resources(
    proposal: GeneratedDeploymentProposal, partition: str, account_id: str, region: str = "us-east-1",
) -> dict[str, set[str]]:
    """CloudFront IDs are AWS-assigned, so the blueprint's reads span this account's distributions.

    They are reads only, admitted only for the deterministic static website
    blueprint; any other CloudFront proposal cannot be scoped.
    """
    kinds = {item.resource_type for item in proposal.resources}
    cloudfront = kinds & {"aws_cloudfront_distribution", "aws_cloudfront_origin_access_control"}
    if not cloudfront:
        return {}
    if not publishes_static_site(proposal) and not _is_vm_blueprint_proposal(proposal):
        raise NovaPlanAccessError("resource name cannot be safely scoped",
                                  resource_type=min(cloudfront), argument_field=None)
    base = f"arn:{partition}:cloudfront::{account_id}:"
    found = {"cloudfront": {base + "distribution/*", base + "origin-access-control/*"}}
    if "aws_acm_certificate" in kinds:
        # The custom domain's certificate; its ID is AWS-assigned too. CloudFront takes
        # certificates only from us-east-1, so that is where it is, whatever the plan's region.
        found["acm"] = {f"arn:{partition}:acm:{CLOUDFRONT_CERTIFICATE_REGION}:{account_id}:certificate/*"}
    return found


_CONTAINER_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,254}")


def _container_plan_resources(
    proposal: GeneratedDeploymentProposal, partition: str, region: str, account_id: str
) -> dict[str, set[str]]:
    """Exact ARNs of the container service (default cluster) and its repository."""
    found: dict[str, set[str]] = {"ecs-service": set(), "ecr-repository": set(), "elasticache": set(),
                                  "ssm-parameter": set(), "eks-cluster": set()}
    for resource in proposal.resources:
        field, family, arn = {
            "aws_ecs_express_gateway_service": (
                "service_name", "ecs-service", f"arn:{partition}:ecs:{region}:{account_id}:service/default/"),
            "aws_ecs_service": ("name", "ecs-service", f"arn:{partition}:ecs:{region}:{account_id}:service/default/"),
            "aws_elasticache_serverless_cache": (
                "name", "elasticache", f"arn:{partition}:elasticache:{region}:{account_id}:serverlesscache:"),
            "aws_ssm_parameter": ("name", "ssm-parameter", f"arn:{partition}:ssm:{region}:{account_id}:parameter/"),
            "aws_ecr_repository": ("name", "ecr-repository", f"arn:{partition}:ecr:{region}:{account_id}:repository/"),
            "aws_eks_cluster": ("name", "eks-cluster", f"arn:{partition}:eks:{region}:{account_id}:cluster/"),
        }.get(resource.resource_type, (None, None, None))
        if resource.resource_type == "aws_cognito_user_pool":
            # A pool's ARN is its generated ID; the session reads only DavDeploy's own pools.
            found["cognito"] = {f"arn:{partition}:cognito-idp:{region}:{account_id}:userpool/*"}
        if field is None:
            continue
        name = resource.arguments.get(field)
        cluster = resource.arguments.get("cluster", "default")
        if not isinstance(name, str) or not _CONTAINER_NAME.fullmatch(name) or cluster not in {None, "default"}:
            raise NovaPlanAccessError("resource name cannot be safely scoped",
                                      resource_type=resource.resource_type, argument_field=field)
        found[str(family)].add(f"{arn}{name}")
    return {family: values for family, values in found.items() if values}


def _policy_bytes(statements: list[dict[str, object]]) -> int:
    document = {"Version": "2012-10-17", "Statement": statements}
    return len(json.dumps(document, sort_keys=True, separators=(",", ":")).encode())


def _unscoped_reads(proposal_families: set[str], kinds: set[str] | frozenset[str] = frozenset()) -> list[str]:
    """Reads with no resource ARN that a proposal's refresh needs."""
    reads = list(PLAN_RDS_UNSCOPED_READS) if "rds-cluster" in proposal_families else []
    # ECS authorizes DescribeTaskDefinition, and SSM DescribeParameters, only against "*".
    return reads + (["ecs:DescribeTaskDefinition"] if "aws_ecs_task_definition" in kinds else []) + (
        ["ssm:DescribeParameters"] if "aws_ssm_parameter" in kinds else []) + (
        list(PLAN_LOAD_BALANCER_READS) if kinds & PLAN_KUBERNETES_TYPES else [])


def _unscoped_read_allows(actions: list[str]) -> list[dict[str, object]]:
    return [{"Effect": "Allow", "Action": actions, "Resource": "*"}] if actions else []


def _fit_session_policy(
    statements: list[dict[str, object]],
    scoped_resources: list[str],
    *,
    has_network_resources: bool,
    region: str,
) -> list[dict[str, object]]:
    """Shrink an over-limit session policy without changing its effect."""
    if _policy_bytes(statements) > 2048 and has_network_resources and scoped_resources:
        # Keep the same explicit resource deny while avoiding a second copy of
        # every resource ARN. Network metadata has its own region-bound deny.
        scoped_allow = next(item for item in statements if item.get("Effect") == "Allow"
                            and item.get("Resource") == scoped_resources)
        scope_deny = next(item for item in statements if "NotResource" in item)
        scoped_allow["Resource"] = "*"
        # The global action deny above still admits only the four EC2 reads
        # and GetCallerIdentity; these short patterns only avoid denying their
        # "*" resource while keeping every other action explicitly denied.
        scope_deny["NotAction"] = [
            "ec2:*", "sts:*",
            *(item for item in scope_deny["NotAction"] if item == _MAPPING_GET or item in PLAN_RDS_UNSCOPED_READS
              or item in {"ecs:DescribeTaskDefinition", "ssm:DescribeParameters", *PLAN_LOAD_BALANCER_READS}),
        ]
        scope_deny.pop("Condition", None)
        statements.append({
            "Effect": "Deny", "Action": "ec2:*", "Resource": "*",
            "Condition": {"StringNotEquals": {"ec2:Region": region}},
        })
    if _policy_bytes(statements) > 2048 and scoped_resources:
        # The NotResource deny already confines every action to the scoped
        # ARNs, so the allow need not repeat them.
        for item in statements:
            if item.get("Effect") == "Allow" and item.get("Resource") == scoped_resources:
                item["Resource"] = "*"
    if _policy_bytes(statements) > 2048 and has_network_resources:
        # The role's own policy lists only the exact EC2 metadata reads, and a
        # session never exceeds its role, so one pattern admits the same reads.
        for item in statements:
            not_action = item.get("NotAction")
            if item.get("Effect") == "Deny" and "Resource" in item and "NotResource" not in item \
                    and isinstance(not_action, list) and set(PLAN_NETWORK_METADATA_ACTIONS) <= set(not_action):
                item["NotAction"] = sorted(
                    {action for action in not_action
                     if action not in PLAN_NETWORK_METADATA_ACTIONS + PLAN_VM_METADATA_ACTIONS}
                    | {"ec2:Describe*"}
                )
    if _policy_bytes(statements) > 2048 and scoped_resources:
        # Same effect, fewer bytes: the session's NotAction deny enumerates
        # exactly the allowed reads, and its resource and region denies still
        # apply, so one allow-all statement replaces the enumerated allows.
        statements = [
            {"Effect": "Allow", "Action": "*", "Resource": "*"},
            *(item for item in statements if item.get("Effect") == "Deny"),
        ]
    if _policy_bytes(statements) > 2048 and scoped_resources:
        # Still over (PostgreSQL with a DynamoDB table): one service's several names under
        # the tenant's prefix become that prefix. The session only reads, and the 20-hex
        # suffix keeps every pattern to this tenant's own resources.
        grouped = _tenant_prefix_patterns(scoped_resources)
        for item in statements:
            if item.get("NotResource") == scoped_resources:
                item["NotResource"] = grouped
    if _policy_bytes(statements) > 2048 and scoped_resources:
        # A composed container proposal can have several independent read
        # families and still exceed STS's 2,048-byte session-policy limit. In
        # this oversized case, compact only read-only API families. The
        # independent NotResource deny below continues to confine resource-
        # scoped APIs; its explicit unscoped exceptions remain unchanged.
        _compact_session_read_actions(statements)
    return statements


_TENANT_ARN = re.compile(r"(arn:[a-z-]+:[a-z0-9-]+:[a-z0-9-]*:\d{12}:)[^*]*?(davdeploy-[a-f0-9]{20})-[^*]*")


def _tenant_prefix_patterns(resources: list[str]) -> list[str]:
    groups: dict[str, list[str]] = {}
    for arn in resources:
        match = _TENANT_ARN.fullmatch(arn)
        key = f"{match.group(1)}*{match.group(2)}-*" if match else arn
        groups.setdefault(key, []).append(arn)
    return sorted(key if len(arns) > 1 else arns[0] for key, arns in groups.items())


def _compact_session_read_actions(statements: list[dict[str, object]]) -> None:
    """Use shorter read-only API families inside the large-policy fallback."""
    families = (
        ({"ecs:DescribeExpressGatewayService", "ecs:DescribeServices", "ecs:DescribeTaskDefinition"},
         ("ecs:Describe*",)),
        ({"ecr:DescribeRepositories"}, ("ecr:Describe*",)),
        ({"elasticache:DescribeServerlessCaches"}, ("elasticache:Describe*",)),
        ({"rds:DescribeDBClusters", "rds:DescribeDBInstances", "rds:DescribeDBSubnetGroups"},
         ("rds:DescribeDB*",)),
        ({"cognito-idp:DescribeUserPool", "cognito-idp:DescribeUserPoolClient"},
         ("cognito-idp:DescribeUserPool*",)),
        ({"sqs:GetQueueAttributes", "sqs:ListQueueTags"}, ("sqs:Get*", "sqs:List*")),
    )
    for statement in statements:
        actions = statement.get("NotAction")
        if statement.get("Effect") != "Deny" or statement.get("Resource") != "*" \
                or not isinstance(actions, list):
            continue
        compacted = set(actions)
        for exact, patterns in families:
            if exact <= compacted:
                compacted.difference_update(exact)
                compacted.update(patterns)
        statement["NotAction"] = sorted(compacted)


def _user_pool_read_deny(resources_by_service: dict[str, set[str]]) -> list[dict[str, object]]:
    """User pool IDs are generated, so a refresh may read a pool only if DavDeploy made it
    (and DavDeploy's pools have only clients without a secret)."""
    if not resources_by_service.get("cognito"):
        return []
    return [{"Effect": "Deny", "Action": "cognito-idp:*", "Resource": "*", "Condition": {
        "StringNotEquals": {"aws:ResourceTag/DavDeployManagedBy": "davdeploy"}}}]


def _deleted_mapping_get_statements(
    statements: list[dict[str, object]],
    resources_by_service: dict[str, set[str]],
    *,
    has_scope: bool,
) -> list[str]:
    """Let a refresh see a deleted SQS mapping as gone; return the planned functions.

    A get of a mapping that no longer exists authorizes against "*" (an
    existing one against its own ARN, with lambda:FunctionArn). The get is
    allowed on "*" and bound to the planned functions by a deny that every
    size fallback keeps. The deny applies only when the key is present: a
    negated operator also matches a missing key, the deleted-mapping case.
    """
    if not (resources_by_service["lambda-event-source-mapping"] and has_scope):
        return []
    functions = sorted(resources_by_service["lambda"])
    statements.append({"Effect": "Allow", "Action": _MAPPING_GET, "Resource": "*"})
    statements.append(
        {
            "Effect": "Deny",
            "Action": _MAPPING_GET,
            "Resource": "*",
            "Condition": {
                "Null": {"lambda:FunctionArn": "false"},
                "StringNotLike": {"lambda:FunctionArn": functions},
            },
        }
    )
    return functions


def build_nova_plan_access_policy(
    proposal: GeneratedDeploymentProposal,
    *,
    account_id: str,
    region: str,
) -> NovaPlanAccessPolicy:
    """Build the only proposal-scoped session policy accepted by the worker."""
    _validate_trusted_plan_target(proposal, account_id, region)
    access_findings = _unsupported_plan_findings(proposal)

    has_network_resources = any(
        resource.resource_type in SUPPORTED_PLAN_NETWORK_RESOURCE_TYPES
        for resource in proposal.resources
    )
    network_reads = tuple(sorted({*PLAN_NETWORK_METADATA_ACTIONS, *(PLAN_VM_METADATA_ACTIONS if any(
        resource.resource_type in {"aws_instance", "aws_launch_template"} for resource in proposal.resources
    ) else ())}))

    by_id = {resource.resource_id: resource for resource in proposal.resources}
    partition = _aws_partition(region)

    def known_name(
        resource,
        field: str,
        *,
        allowed_reference_targets: dict[str, frozenset[str]],
        target_field: str | None = None,
    ) -> str:
        def exact(value: object) -> str | None:
            if isinstance(value, str) and re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9_.+=,@-]{0,255}", value
            ):
                return value
            return None

        value = resource.arguments.get(field)
        known = exact(value)
        if known is not None:
            return known
        if isinstance(value, dict) and value.get("kind") == "resource_reference":
            target = by_id.get(value.get("resource_id"))
            allowed_outputs = (
                allowed_reference_targets.get(target.resource_type, frozenset())
                if target
                else frozenset()
            )
            target_value = (
                exact(target.arguments.get(target_field or field)) if target is not None else None
            )
            if (
                target is not None
                and value.get("output_name") in allowed_outputs
                and target_value is not None
            ):
                return target_value
            if (
                target is not None
                and target.resource_type in allowed_reference_targets
                and value.get("output_name") in allowed_outputs
                and target_value is None
            ):
                raise NovaPlanAccessError(
                    "resource name cannot be safely scoped",
                    resource_type=target.resource_type,
                    argument_field=target_field or field,
                )
        raise NovaPlanAccessError(
            "resource name cannot be safely scoped",
            resource_type=resource.resource_type,
            argument_field=field,
        )

    resources_by_service: dict[str, set[str]] = {
        "s3": set(),
        "dynamodb": set(),
        "sqs": set(),
        "lambda": set(),
        "iam-role": set(),
        "iam-policy": set(),
        "rds-cluster": set(),
        "rds-instance": set(),
        "rds-subnet-group": set(),
    }
    resources_by_service["lambda-event-source-mapping"] = set()
    for resource in proposal.resources:
        scoped_before = {service: set(values) for service, values in resources_by_service.items()}
        try:
            kind = resource.resource_type
            if kind == "aws_cloudwatch_log_group":
                _validate_plan_log_group(resource, proposal)
            elif kind == "aws_db_subnet_group":
                name_value = resource.arguments.get("name")

                def exact_subnet_group_name(candidate: object) -> str | None:
                    if (
                        isinstance(candidate, str)
                        and re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,254}", candidate)
                        and candidate.casefold() != "default"
                    ):
                        return candidate.lower()
                    return None

                subnet_group_name = exact_subnet_group_name(name_value)
                if isinstance(name_value, dict) and name_value.get("kind") == "resource_reference":
                    target = by_id.get(name_value.get("resource_id"))
                    declared_outputs = (
                        {output.name: output.value_type for output in target.outputs}
                        if target is not None
                        else {}
                    )
                    if (
                        target is not None
                        and target.resource_type == "aws_db_subnet_group"
                        and name_value.get("output_name") in {"name", "id"}
                        and declared_outputs.get(name_value.get("output_name")) == "resource_name"
                        and name_value.get("value_type") == "resource_name"
                    ):
                        subnet_group_name = exact_subnet_group_name(target.arguments.get("name"))
                if subnet_group_name is None:
                    raise NovaPlanAccessError(
                        "RDS subnet-group name cannot be safely scoped",
                        resource_type=kind,
                        argument_field="name",
                    )
                resources_by_service["rds-subnet-group"].add(
                    f"arn:{partition}:rds:{region}:{account_id}:subgrp:{subnet_group_name}"
                )
            elif kind in {"aws_db_instance", "aws_rds_cluster", "aws_rds_cluster_instance"}:
                field = "cluster_identifier" if kind == "aws_rds_cluster" else "identifier"
                value = resource.arguments.get(field)

                def exact_rds_identifier(candidate: object) -> str | None:
                    if (
                        isinstance(candidate, str)
                        and re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{0,62}", candidate)
                        and not candidate.endswith("-")
                        and "--" not in candidate
                    ):
                        return candidate
                    return None

                identifier = exact_rds_identifier(value)
                if isinstance(value, dict) and value.get("kind") == "resource_reference":
                    target = by_id.get(value.get("resource_id"))
                    expected_type = kind
                    target_field = field
                    declared_outputs = (
                        {output.name: output.value_type for output in target.outputs}
                        if target is not None
                        else {}
                    )
                    if (
                        target is not None
                        and target.resource_type == expected_type
                        and value.get("output_name") in {target_field, "id"}
                        and declared_outputs.get(value.get("output_name")) == "resource_name"
                        and value.get("value_type") == "resource_name"
                    ):
                        identifier = exact_rds_identifier(target.arguments.get(target_field))
                if identifier is None:
                    raise NovaPlanAccessError(
                        "RDS identifier cannot be safely scoped",
                        resource_type=kind,
                        argument_field=field,
                    )
                resource_type = "cluster" if kind == "aws_rds_cluster" else "db"
                profile = "rds-cluster" if kind == "aws_rds_cluster" else "rds-instance"
                resources_by_service[profile].add(
                    f"arn:{partition}:rds:{region}:{account_id}:{resource_type}:{identifier}"
                )
            elif kind.startswith("aws_s3_bucket"):
                bucket = known_name(
                    resource,
                    "bucket",
                    allowed_reference_targets={"aws_s3_bucket": frozenset({"bucket", "id"})},
                )
                resources_by_service["s3"].add(f"arn:{partition}:s3:::{bucket}")
            elif kind == "aws_dynamodb_table" or kind.startswith("aws_dynamodb_table_"):
                table = known_name(
                    resource,
                    "name",
                    allowed_reference_targets={"aws_dynamodb_table": frozenset({"name", "id"})},
                )
                resources_by_service["dynamodb"].add(
                    f"arn:{partition}:dynamodb:{region}:{account_id}:table/{table}"
                )
            elif kind == "aws_sqs_queue" or kind == "aws_sqs_queue_policy":
                queue = known_name(
                    resource,
                    "name" if kind == "aws_sqs_queue" else "queue_url",
                    allowed_reference_targets={"aws_sqs_queue": frozenset({"name", "id", "url"})},
                    target_field="name",
                )
                queue_resource = (
                    resource
                    if kind == "aws_sqs_queue"
                    else by_id.get(resource.arguments.get("queue_url", {}).get("resource_id"))
                    if isinstance(resource.arguments.get("queue_url"), dict)
                    else None
                )
                if (
                    queue_resource is not None
                    and queue_resource.arguments.get("fifo_queue") is True
                    and not queue.endswith(".fifo")
                ):
                    queue += ".fifo"
                resources_by_service["sqs"].add(f"arn:{partition}:sqs:{region}:{account_id}:{queue}")
            elif kind.startswith("aws_lambda_"):
                function = known_name(
                    resource,
                    "function_name",
                    allowed_reference_targets={
                        "aws_lambda_function": frozenset({"function_name", "arn"})
                    },
                )
                resources_by_service["lambda"].add(
                    f"arn:{partition}:lambda:{region}:{account_id}:function:{function}"
                )
                if kind == "aws_lambda_event_source_mapping":
                    resources_by_service["lambda-event-source-mapping"].add(
                        f"arn:{partition}:lambda:{region}:{account_id}:event-source-mapping:*"
                    )
            elif kind == "aws_iam_role":
                role = known_name(
                    resource,
                    "name",
                    allowed_reference_targets={"aws_iam_role": frozenset({"name", "id"})},
                )
                path = resource.arguments.get("path", "/")
                if (
                    not isinstance(path, str)
                    or not path.startswith("/")
                    or (path != "/" and not path.endswith("/"))
                    or any(marker in path for marker in ("*", "?", "%{", "${"))
                ):
                    raise NovaPlanAccessError(
                        "IAM role path cannot be safely scoped",
                        resource_type=kind,
                        argument_field="path",
                    )
                resources_by_service["iam-role"].add(
                    f"arn:{partition}:iam::{account_id}:role/{path.lstrip('/')}{role}"
                )
            elif kind in {"aws_iam_role_policy", "aws_iam_role_policy_attachment"}:
                if not isinstance(resource.arguments.get("role"), dict):
                    raise NovaPlanAccessError(
                        "IAM role references must target a declared role",
                        resource_type=kind,
                        argument_field="role",
                    )
                policy = resource.arguments.get("policy")
                managed_secret = (kind == "aws_iam_role_policy" and isinstance(policy, dict)
                                  and policy.get("kind") == "rds_managed_secret_access")
                role = known_name(
                    resource,
                    "role",
                    allowed_reference_targets={"aws_iam_role": frozenset({"arn"} if managed_secret else {"name", "id"})},
                    target_field="name",
                )
                role_value = resource.arguments.get("role")
                target = (
                    by_id.get(role_value.get("resource_id")) if isinstance(role_value, dict) else None
                )
                path = target.arguments.get("path", "/") if target is not None else "/"
                if (
                    not isinstance(path, str)
                    or not path.startswith("/")
                    or (path != "/" and not path.endswith("/"))
                    or any(marker in path for marker in ("*", "?", "%{", "${"))
                ):
                    raise NovaPlanAccessError(
                        "IAM role path cannot be safely scoped",
                        resource_type=target.resource_type if target is not None else kind,
                        argument_field="path",
                    )
                resources_by_service["iam-role"].add(
                    f"arn:{partition}:iam::{account_id}:role/{path.lstrip('/')}{role.lstrip('/')}"
                )
                if kind == "aws_iam_role_policy_attachment":
                    policy_value = resource.arguments.get("policy_arn")
                    policy_arn = None
                    if (
                        isinstance(policy_value, dict)
                        and policy_value.get("kind") == "resource_reference"
                    ):
                        policy_target = by_id.get(policy_value.get("resource_id"))
                        if (
                            policy_target is not None
                            and policy_target.resource_type == "aws_iam_policy"
                        ):
                            policy_name = known_name(
                                policy_target,
                                "name",
                                allowed_reference_targets={},
                            )
                            policy_path = policy_target.arguments.get("path", "/")
                            if (
                                not isinstance(policy_path, str)
                                or not policy_path.startswith("/")
                                or (policy_path != "/" and not policy_path.endswith("/"))
                                or any(
                                    marker in policy_path for marker in ("*", "?", "%{", "${")
                                )
                            ):
                                raise NovaPlanAccessError(
                                    "IAM policy path cannot be safely scoped",
                                    resource_type=policy_target.resource_type,
                                    argument_field="path",
                                )
                            if (
                                isinstance(policy_path, str)
                                and policy_path.startswith("/")
                                and (policy_path == "/" or policy_path.endswith("/"))
                                and not any(marker in policy_path for marker in ("*", "?", "%{", "${"))
                            ):
                                policy_arn = (
                                    f"arn:{partition}:iam::{account_id}:policy/"
                                    f"{policy_path.lstrip('/')}{policy_name}"
                                )
                    elif isinstance(policy_value, str) and re.fullmatch(
                        rf"arn:{re.escape(partition)}:iam::(?:{account_id}|aws):policy/[A-Za-z0-9/_.+=,@-]+",
                        policy_value,
                    ):
                        policy_arn = policy_value
                    if policy_arn is None:
                        raise NovaPlanAccessError(
                            "IAM attached policy cannot be safely scoped",
                            resource_type=kind,
                            argument_field="policy_arn",
                        )
                    resources_by_service["iam-policy"].add(policy_arn)
            elif kind == "aws_iam_policy":
                name = known_name(resource, "name", allowed_reference_targets={})
                path = resource.arguments.get("path", "/")
                if (
                    not isinstance(path, str)
                    or not path.startswith("/")
                    or (path != "/" and not path.endswith("/"))
                    or any(marker in path for marker in ("*", "?", "%{", "${"))
                ):
                    raise NovaPlanAccessError(
                        "IAM policy path cannot be safely scoped",
                        resource_type=kind,
                        argument_field="path",
                    )
                resources_by_service["iam-policy"].add(
                    f"arn:{partition}:iam::{account_id}:policy/{path.lstrip('/')}{name}"
                )
        except NovaPlanAccessError as error:
            resources_by_service.update(scoped_before)
            code = _PLAN_ACCESS_REPAIR_CODES.get(str(error))
            if code is None:
                raise
            access_findings.append(
                NovaPlanAccessFinding(
                    code=code,
                    message=str(error),
                    resource_type=error.resource_type,
                    argument_field=error.argument_field,
                )
            )
    _raise_plan_access_findings(access_findings)
    resources_by_service.update(_container_plan_resources(proposal, partition, region, account_id))
    resources_by_service.update(_static_site_plan_resources(proposal, partition, account_id, region))
    statements: list[dict[str, object]] = []
    scoped_resources = sorted(
        {resource for values in resources_by_service.values() for resource in values}
        | (
            # Listing /apis is how a plan finds an API an interrupted apply made but never recorded.
            {f"arn:{partition}:apigateway:{region}::/apis", f"arn:{partition}:apigateway:{region}::/apis/*"}
            if any(
                resource.resource_type.startswith("aws_apigatewayv2_")
                for resource in proposal.resources
            )
            else set()
        )
    )
    if not scoped_resources and not has_network_resources:
        raise NovaPlanAccessError("proposal has no supported customer plan resources")
    proposal_families = {
        service
        for service in resources_by_service
        if resources_by_service[service]
    }
    if any(
        resource.resource_type.startswith("aws_apigatewayv2_")
        for resource in proposal.resources
    ):
        proposal_families.add("apigateway")
    if any(
        resource.resource_type in {"aws_dynamodb_table"}
        for resource in proposal.resources
    ):
        proposal_families.add("dynamodb")
    if any(resource.resource_type.startswith("aws_iam_") for resource in proposal.resources):
        proposal_families.update({"iam-role", "iam-policy"})
    if any(resource.resource_type.startswith("aws_lambda_") for resource in proposal.resources):
        proposal_families.update({"lambda", "lambda-event-source-mapping"})
    if any(
        resource.resource_type in {"aws_db_instance", "aws_rds_cluster", "aws_rds_cluster_instance"}
        for resource in proposal.resources
    ):
        proposal_families.update({"rds-cluster", "rds-instance"})
    proposal_scoped_actions = {
        action
        for action in PLAN_ROLE_READ_ACTIONS
        if (action.startswith("apigateway:") and "apigateway" in proposal_families)
        or (action.startswith("dynamodb:") and "dynamodb" in proposal_families)
        or (action.startswith("iam:") and bool(proposal_families & {"iam-role", "iam-policy"}))
        or (action.startswith("lambda:") and bool(proposal_families & {"lambda", "lambda-event-source-mapping"}))
        or (action.startswith("rds:") and bool(proposal_families & {"rds-cluster", "rds-instance", "rds-subnet-group"}))
        or (action.startswith("s3:") and "s3" in proposal_families)
        or (action.startswith("sqs:") and "sqs" in proposal_families)
        or (action.startswith("eks:") and "eks-cluster" in proposal_families)
    }
    # The broader read-only pattern already includes this exact S3 action. Keep
    # the exact action in the fixed role profile, but avoid serializing it twice
    # in a customer session policy.
    proposal_scoped_actions.discard("s3:GetAccelerateConfiguration")
    proposal_scoped_actions -= set(PLAN_RDS_UNSCOPED_READS)
    unscoped_reads = _unscoped_reads(proposal_families, {item.resource_type for item in proposal.resources})
    if not scoped_resources:
        proposal_scoped_actions.clear()
    if scoped_resources:
        # The role ceiling confines kms:Decrypt to Lambda on its managed key.
        refresh_actions, refresh_resources = _refresh_metadata_access(proposal, partition, region, account_id)
        proposal_scoped_actions |= refresh_actions
        scoped_resources = sorted(set(scoped_resources) | set(refresh_resources))
    session_read_actions = set(proposal_scoped_actions)
    if has_network_resources:
        session_read_actions.update(network_reads)
    session_read_actions.update(unscoped_reads)

    if scoped_resources:
        statements.append(
            {
                "Effect": "Allow",
                # Exact resource ARNs constrain the fixed role-level read patterns;
                # the explicit deny below also blocks direct grants outside them.
                "Action": sorted(proposal_scoped_actions),
                "Resource": scoped_resources,
            }
        )
    if has_network_resources:
        statements.append(
            {
                "Effect": "Allow",
                "Action": list(network_reads),
                "Resource": "*",
                "Condition": {"StringEquals": {"ec2:Region": region}},
            }
        )
    statements.extend(_unscoped_read_allows(unscoped_reads))
    # This explicit deny keeps the session read-only even if a customer edits
    # the role's identity policy or adds a resource-based grant.
    statements.append(
        {
            "Effect": "Deny",
            "NotAction": sorted(session_read_actions | {"sts:GetCallerIdentity"}),
            "Resource": "*",
        }
    )
    mapping_functions = _deleted_mapping_get_statements(
        statements, resources_by_service, has_scope=bool(scoped_resources)
    )
    statements.extend(_user_pool_read_deny(resources_by_service))
    # The action deny above prevents writes and out-of-profile APIs. This
    # resource deny also blocks direct resource-policy grants to the assumed
    # role session from escaping the proposal's resource scope.
    if scoped_resources:
        statements.append(
            {
                "Effect": "Deny",
                # With network resources, the region condition deliberately
                # applies to EC2 actions too: in-region reads pass this deny,
                # while out-of-region reads are explicitly denied.
                "NotAction": [
                    "sts:GetCallerIdentity",
                    *([_MAPPING_GET] if mapping_functions else []),
                    *unscoped_reads,
                ],
                "NotResource": scoped_resources,
                **(
                    {"Condition": {"StringNotEquals": {"ec2:Region": region}}}
                    if has_network_resources
                    else {}
                ),
            }
        )
    elif has_network_resources:
        statements.append(
            {
                "Effect": "Deny",
                "Action": list(network_reads),
                "Resource": "*",
                "Condition": {"StringNotEquals": {"ec2:Region": region}},
            }
        )
    if resources_by_service["s3"]:
        statements.append(
            {
                "Effect": "Deny",
                "Action": "s3:*",
                "Resource": "*",
                "Condition": {
                    "StringNotEquals": {"aws:ResourceAccount": account_id}
                },
            }
        )
    document: dict[str, object] = {
        "Version": "2012-10-17",
        "Statement": statements,
    }
    document["Statement"] = statements = _fit_session_policy(
        statements, scoped_resources, has_network_resources=has_network_resources, region=region
    )
    encoded = json.dumps(document, sort_keys=True, separators=(",", ":")).encode()
    if len(encoded) > 2048:
        raise NovaPlanAccessError(
            f"fixed plan role session policy exceeds the AWS limit ({len(encoded)} bytes)"
        )
    return NovaPlanAccessPolicy(
        version=PLAN_ROLE_ACCESS_POLICY_VERSION,
        document=document,
        sha256=hashlib.sha256(encoded).hexdigest(),
    )
