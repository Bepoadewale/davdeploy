"""Build a bounded STS session policy from an exact Terraform plan."""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from davdeploy.customer_builds import build_statements, builds_policy_arn
from davdeploy.regions import CLOUDFRONT_CERTIFICATE_REGION

NOVA_APPLY_ACCESS_POLICY_VERSION = "nova-apply-plan-scope.v27"
NOVA_APPLY_ROLE_PROFILE_VERSION = "nova-apply-role-profile.v40"
APPLY_ROLE_POLICY_NAME = "davdeployNovaApplyBoundedExecution"
APPLY_ROLE_ACCESS_TAG = "nova-apply-bounded-v1"
MAX_SESSION_POLICY_BYTES = 2048
APPLY_ROLE_INSPECTION_ACTIONS = (
    "iam:GetRole",
    "iam:GetRolePolicy",
    "iam:ListAttachedRolePolicies",
    "iam:ListRolePolicies",
    "iam:SimulatePrincipalPolicy",
)

_SQS_QUEUE_READ_ACTIONS = frozenset(
    {
        "sqs:GetQueueAttributes",
        "sqs:GetQueueUrl",
        "sqs:ListQueueTags",
    }
)
_DYNAMODB_TABLE_READ_ACTIONS = frozenset(
    {
        "dynamodb:DescribeContinuousBackups",
        "dynamodb:DescribeTable",
        "dynamodb:DescribeTimeToLive",
        "dynamodb:ListTagsOfResource",
    }
)
_S3_BUCKET_READ_ACTIONS = frozenset(
    {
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
    }
)

def _profile(
    service: str,
    field: str,
    read: set[str] | frozenset[str],
    create: set[str] | frozenset[str],
    update: set[str] | frozenset[str],
    delete: set[str] | frozenset[str],
) -> tuple[str, str, frozenset[str], frozenset[str], frozenset[str], frozenset[str]]:
    return service, field, frozenset(read), frozenset(create), frozenset(update), frozenset(delete)


_RESOURCE_PROFILES: dict[
    str, tuple[str, str, frozenset[str], frozenset[str], frozenset[str], frozenset[str]]
] = {
    "aws_s3_bucket": _profile(
        "s3", "bucket", _S3_BUCKET_READ_ACTIONS,
        {"s3:CreateBucket", "s3:PutBucketTagging"}, {"s3:PutBucketTagging"},
        {"s3:DeleteBucket"},
    ),
    "aws_s3_bucket_acl": _profile(
        "s3", "bucket", {"s3:GetBucketAcl"}, {"s3:PutBucketAcl"},
        {"s3:PutBucketAcl"}, {"s3:PutBucketAcl"},
    ),
    "aws_s3_bucket_cors_configuration": _profile(
        "s3", "bucket", {"s3:GetBucketCORS"}, {"s3:PutBucketCORS"},
        {"s3:PutBucketCORS"}, {"s3:PutBucketCORS"},
    ),
    "aws_s3_bucket_lifecycle_configuration": _profile(
        "s3", "bucket", {"s3:GetLifecycleConfiguration"},
        {"s3:PutLifecycleConfiguration"}, {"s3:PutLifecycleConfiguration"},
        {"s3:PutLifecycleConfiguration"},
    ),
    "aws_s3_bucket_ownership_controls": _profile(
        "s3", "bucket", {"s3:GetBucketOwnershipControls"},
        {"s3:PutBucketOwnershipControls"}, {"s3:PutBucketOwnershipControls"},
        {"s3:PutBucketOwnershipControls"},
    ),
    "aws_s3_bucket_policy": _profile(
        "s3", "bucket", {"s3:GetBucketPolicy"}, {"s3:PutBucketPolicy"},
        {"s3:PutBucketPolicy"}, {"s3:DeleteBucketPolicy"},
    ),
    "aws_s3_bucket_public_access_block": _profile(
        "s3", "bucket", {"s3:GetBucketPublicAccessBlock"},
        {"s3:PutBucketPublicAccessBlock"}, {"s3:PutBucketPublicAccessBlock"},
        {"s3:PutBucketPublicAccessBlock"},
    ),
    "aws_s3_bucket_server_side_encryption_configuration": _profile(
        "s3", "bucket", {"s3:GetEncryptionConfiguration"},
        {"s3:PutEncryptionConfiguration"}, {"s3:PutEncryptionConfiguration"},
        {"s3:PutEncryptionConfiguration"},
    ),
    "aws_s3_bucket_versioning": _profile(
        "s3", "bucket", {"s3:GetBucketVersioning"},
        {"s3:PutBucketVersioning"}, {"s3:PutBucketVersioning"},
        {"s3:PutBucketVersioning"},
    ),
    "aws_sqs_queue": _profile(
        "sqs", "name", _SQS_QUEUE_READ_ACTIONS,
        {"sqs:CreateQueue", "sqs:TagQueue"},
        {"sqs:SetQueueAttributes", "sqs:TagQueue", "sqs:UntagQueue"},
        {"sqs:DeleteQueue"},
    ),
    "aws_dynamodb_table": _profile(
        "dynamodb", "name", _DYNAMODB_TABLE_READ_ACTIONS,
        {"dynamodb:CreateTable", "dynamodb:TagResource", "dynamodb:UpdateContinuousBackups"},
        {
            "dynamodb:UpdateTable", "dynamodb:TagResource", "dynamodb:UntagResource",
            "dynamodb:UpdateContinuousBackups",
        },
        {"dynamodb:DeleteTable", "dynamodb:UpdateTable"},
    ),
}
_MUTATING_ACTIONS = frozenset({"create", "update", "delete"})
_UNSCOPED_S3_BUCKET_CONFIGURATION = frozenset(
    {
        "acl",
        "acceleration_status",
        "cors_rule",
        "grant",
        "lifecycle_rule",
        "logging",
        "object_lock_configuration",
        "policy",
        "replication_configuration",
        "request_payer",
        "server_side_encryption_configuration",
        "versioning",
        "website",
    }
)
_VALID_PLAN_ACTIONS = frozenset(
    {"no-op", "read", "create", "update", "delete"}
)
_ROLE_ACTIONS_BY_SERVICE: dict[str, set[str]] = {}
for _profile_value in _RESOURCE_PROFILES.values():
    _service, _, _read, _create, _update, _delete = _profile_value
    _ROLE_ACTIONS_BY_SERVICE.setdefault(_service, set()).update(
        _read | _create | _update | _delete
    )
# Blueprint (prefix-scoped) families. Their resources are bounded by the
# session policy's tenant name prefix; IAM is additionally bounded here.
_LOGS_ACTIONS = frozenset(
    {
        "logs:CreateLogGroup",
        "logs:DeleteLogGroup",
        "logs:DeleteRetentionPolicy",
        "logs:DescribeLogGroups",
        "logs:ListTagsForResource",
        "logs:ListTagsLogGroup",
        "logs:PutRetentionPolicy",
        "logs:TagLogGroup",
        "logs:TagResource",
        "logs:UntagLogGroup",
        "logs:UntagResource",
    }
)
_LAMBDA_FUNCTION_ACTIONS = frozenset(
    {
        "lambda:AddPermission",
        "lambda:CreateFunction",
        "lambda:DeleteFunction",
        "lambda:GetFunction",
        "lambda:GetFunctionCodeSigningConfig",
        "lambda:GetFunctionConfiguration",
        "lambda:GetPolicy",
        "lambda:ListTags",
        "lambda:ListVersionsByFunction",
        "lambda:RemovePermission",
        "lambda:TagResource",
        "lambda:UntagResource",
        "lambda:UpdateFunctionCode",
        "lambda:UpdateFunctionConfiguration",
    }
)
# CreateEventSourceMapping has no resource-level permissions: AWS evaluates
# it against "*", so it is granted (and simulated) separately, bound only by
# its lambda:FunctionArn condition.
EVENT_SOURCE_MAPPING_CREATE = "lambda:CreateEventSourceMapping"
# Terraform polls a mapping it deleted until it is gone. Lambda authorizes a
# get of a mapping that no longer exists against "*" (an existing mapping is
# authorized against its own ARN, with lambda:FunctionArn), so the get also
# needs "*" to see ResourceNotFound instead of AccessDenied. Checked live.
EVENT_SOURCE_MAPPING_GET = "lambda:GetEventSourceMapping"
_LAMBDA_EVENT_SOURCE_ACTIONS = frozenset(
    {
        "lambda:DeleteEventSourceMapping",
        "lambda:GetEventSourceMapping",
        "lambda:ListTags",
        "lambda:TagResource",
        "lambda:UntagResource",
        "lambda:UpdateEventSourceMapping",
    }
)
_APIGATEWAY_ACTIONS = frozenset(
    {"apigateway:DELETE", "apigateway:GET", "apigateway:PATCH", "apigateway:POST", "apigateway:PUT"}
)
# Workload-role management; CreateRole/PutRolePolicy/PassRole carry conditions.
_IAM_WORKLOAD_ACTIONS = frozenset(
    {
        "iam:DeleteRole",
        "iam:DeleteRolePolicy",
        "iam:GetRole",
        "iam:GetRolePolicy",
        "iam:ListAttachedRolePolicies",
        "iam:ListInstanceProfilesForRole",
        "iam:ListRolePolicies",
        "iam:TagRole",
        "iam:UntagRole",
    }
)
_IAM_BOUNDED_ACTIONS = frozenset({"iam:CreateRole", "iam:PutRolePolicy"})
_IAM_PASS_ROLE = "iam:PassRole"
# Authorization checks AWS makes for CreateExpressGatewayService beyond the call itself.
ECS_EXPRESS_CREATE_DEPENDENCIES = frozenset({
    "ecs:AssociateGatewayWithCluster", "ecs:CreateCluster", "ecs:CreateGateway",
    "ecs:DescribeClusters", "ecs:RegisterTaskDefinition", "ecs:TagResource",
})
WORKLOAD_ROLE_PREFIX = "davdeploy-"
WORKLOAD_BOUNDARY_POLICY_PREFIX = "davdeployNovaWorkloadBoundary-"
_ROLE_ACTIONS_BY_SERVICE["logs"] = set(_LOGS_ACTIONS)
_ROLE_ACTIONS_BY_SERVICE["lambda"] = set(
    _LAMBDA_FUNCTION_ACTIONS | _LAMBDA_EVENT_SOURCE_ACTIONS | {EVENT_SOURCE_MAPPING_CREATE}
)
# Tagging on create (HTTP API stages) authorizes these separately from the
# HTTP verbs; the IAM simulator also needs them probed apart.
_APIGATEWAY_TAG_ACTIONS = frozenset({"apigateway:TagResource", "apigateway:UntagResource"})
_ROLE_ACTIONS_BY_SERVICE["apigateway"] = set(_APIGATEWAY_ACTIONS | _APIGATEWAY_TAG_ACTIONS)
# DynamoDB server-side encryption uses the AWS managed aws/dynamodb key, so
# CreateTable calls these through DynamoDB as the caller.
DYNAMODB_KEY_ACTIONS = frozenset({"kms:CreateGrant", "kms:DescribeKey"})
DYNAMODB_VIA_SERVICE = "dynamodb.*.amazonaws.com"
# The AWS provider also reads the table's key itself (DescribeKey on
# alias/aws/dynamodb), outside DynamoDB; that read is bound to the managed alias.
DYNAMODB_MANAGED_KEY_ALIAS = "alias/aws/dynamodb"
# Lambda encrypts (and, for reads, decrypts) function environment variables
# with its AWS managed key, calling KMS as the caller.
LAMBDA_KEY_ACTIONS = frozenset({"kms:Decrypt", "kms:Encrypt"})
LAMBDA_VIA_SERVICE = "lambda.*.amazonaws.com"
LAMBDA_MANAGED_KEY_ALIAS = "alias/aws/lambda"
# CloudFront has ACM check a viewer certificate as the caller: ACM reads the AWS
# managed key protecting the certificate's private key and grants CloudFront its use.
ACM_MANAGED_KEY_ALIAS = "alias/aws/acm"
# EC2 encrypts a virtual machine's root volume with the AWS managed EBS key, as the
# caller: without these the instance terminates at launch (InvalidKMSKey.InvalidState).
EBS_KEY_ACTIONS = frozenset({"kms:CreateGrant", "kms:Decrypt", "kms:DescribeKey",
                             "kms:GenerateDataKeyWithoutPlaintext", "kms:ReEncryptFrom", "kms:ReEncryptTo"})
EBS_MANAGED_KEY_ALIAS = "alias/aws/ebs"
ACM_VIA_SERVICE = "acm.*.amazonaws.com"
# Gate 5 signs health probes to the applied API, with a separate broker session
# bound to that one API; gate 6 empties the versioned uploads bucket before
# destroy, confined to the tenant bucket by the apply session policy.
_S3_TEARDOWN_ACTIONS = frozenset({"s3:DeleteObject", "s3:DeleteObjectVersion", "s3:ListBucketVersions"})
_ROLE_ACTIONS_BY_SERVICE["s3"] = set(_ROLE_ACTIONS_BY_SERVICE["s3"]) | set(_S3_TEARDOWN_ACTIONS)
_ROLE_ACTIONS_BY_SERVICE["execute-api"] = {"execute-api:Invoke"}
_S3_OBJECT_ACTIONS = frozenset({"s3:DeleteObject", "s3:DeleteObjectVersion"})
_IAM_ROLE_ACTIONS = _IAM_WORKLOAD_ACTIONS | _IAM_BOUNDED_ACTIONS | {_IAM_PASS_ROLE}
# Creating an HTTP API stage makes API Gateway call iam:CreateServiceLinkedRole
# as the caller (even when the role already exists).
APIGATEWAY_SERVICE_NAME = "ops.apigateway.amazonaws.com"
CREATE_SERVICE_LINKED_ROLE = "iam:CreateServiceLinkedRole"


# kms:* here is bounded by the role ceiling to the managed-key calls above, and
# by the session's regional deny to this account and region.
STAR_SCOPE_ACTIONS = ["kms:*", "logs:DescribeLogGroups", "sts:GetCallerIdentity"]

# The PostgreSQL blueprint (serverless-api-postgres-async-v1) adds a private
# Aurora cluster in its own VPC. RDS names carry the tenant prefix; EC2 IDs are
# provider-assigned, so EC2 is bound by the DavDeployProject ownership tag: the
# role ceiling requires the tag on every EC2 change and the session pins its value.
_RDS_ACTIONS = frozenset(
    {
        "rds:AddTagsToResource",
        "rds:CreateDBCluster",
        "rds:CreateDBClusterSnapshot",
        "rds:CreateDBInstance",
        "rds:CreateDBSubnetGroup",
        "rds:DeleteDBCluster",
        "rds:DeleteDBInstance",
        "rds:DeleteDBSubnetGroup",
        "rds:DescribeDBClusterSnapshots",
        "rds:DescribeDBClusters",
        "rds:DescribeDBInstances",
        "rds:DescribeDBSubnetGroups",
        "rds:DescribeGlobalClusters",
        "rds:DisableHttpEndpoint",
        "rds:EnableHttpEndpoint",
        "rds:ListTagsForResource",
        "rds:ModifyDBCluster",
        "rds:ModifyDBInstance",
        "rds:ModifyDBSubnetGroup",
        "rds:RemoveTagsFromResource",
    }
)
EC2_READ_ACTIONS = frozenset(
    {
        "ec2:DescribeAccountAttributes",
        "ec2:DescribeAvailabilityZones",
        "ec2:DescribeNetworkAcls",
        "ec2:DescribeNetworkInterfaces",
        "ec2:DescribeRouteTables",
        "ec2:DescribeSecurityGroupRules",
        "ec2:DescribeSecurityGroups",
        "ec2:DescribeSubnets",
        "ec2:DescribeTags",
        "ec2:DescribeVpcAttribute",
        "ec2:DescribeVpcs",
    }
)
EC2_CREATE_ACTIONS = frozenset({"ec2:CreateSecurityGroup", "ec2:CreateSubnet", "ec2:CreateVpc"})
# No Authorize*: the blueprint's database security group has no ingress or egress.
EC2_OWNED_ACTIONS = frozenset(
    {
        "ec2:DeleteSecurityGroup",
        "ec2:DeleteSubnet",
        "ec2:DeleteTags",
        "ec2:DeleteVpc",
        "ec2:ModifySubnetAttribute",
        "ec2:ModifyVpcAttribute",
        "ec2:RevokeSecurityGroupEgress",
        "ec2:RevokeSecurityGroupIngress",
    }
)
_EC2_ACTIONS = EC2_READ_ACTIONS | EC2_CREATE_ACTIONS | EC2_OWNED_ACTIONS | {"ec2:CreateTags"}
# RDS creates, rotates and deletes the cluster's managed master-user secret on
# the caller's behalf; the caller can never touch such a secret directly.
RDS_SECRET_ACTIONS = frozenset(
    {
        "secretsmanager:CreateSecret",
        "secretsmanager:DeleteSecret",
        "secretsmanager:DescribeSecret",
        "secretsmanager:RotateSecret",
        "secretsmanager:TagResource",
        "secretsmanager:UntagResource",
    }
)
RDS_SECRET_PATTERN = "secret:rds!cluster-*"
# Encrypted Aurora storage and the managed secret use the AWS managed keys,
# which RDS and Secrets Manager call as the caller.
RDS_KEY_ACTIONS = frozenset({"kms:CreateGrant", "kms:Decrypt", "kms:DescribeKey", "kms:GenerateDataKey"})
RDS_KEY_VIA_SERVICES = ("rds.*.amazonaws.com", "secretsmanager.*.amazonaws.com")
RDS_SERVICE_NAME = "rds.amazonaws.com"
_ROLE_ACTIONS_BY_SERVICE["rds"] = set(_RDS_ACTIONS)
_ROLE_ACTIONS_BY_SERVICE["ec2"] = set(_EC2_ACTIONS)
# The relational session's "*" statement: reads AWS evaluates only against "*",
# and the managed-secret and managed-key calls the ceiling binds to RDS.
RELATIONAL_STAR_SCOPE_ACTIONS = [
    "ec2:Describe*", "kms:*", "logs:DescribeLogGroups", "rds:Describe*", "secretsmanager:*", "sts:GetCallerIdentity",
]
# The AWS provider lists global clusters with no resource, so it is a "*" read.
RDS_STAR_READ_ACTIONS = frozenset({"rds:DescribeGlobalClusters"})


def rds_service_linked_role_arn(account_id: str) -> str:
    return f"arn:aws:iam::{account_id}:role/aws-service-role/{RDS_SERVICE_NAME}/AWSServiceRoleForRDS"


def apigateway_service_linked_role_arn(account_id: str) -> str:
    return f"arn:aws:iam::{account_id}:role/aws-service-role/{APIGATEWAY_SERVICE_NAME}/AWSServiceRoleForAPIGateway"


_ROLE_ALLOWED_ACTIONS = frozenset(
    action
    for service_actions in _ROLE_ACTIONS_BY_SERVICE.values()
    for action in service_actions
) | frozenset(APPLY_ROLE_INSPECTION_ACTIONS) | _IAM_ROLE_ACTIONS | {
    "sts:GetCallerIdentity", CREATE_SERVICE_LINKED_ROLE
} | DYNAMODB_KEY_ACTIONS | LAMBDA_KEY_ACTIONS | RDS_SECRET_ACTIONS | RDS_KEY_ACTIONS
_APPLY_ROLE_ARN = re.compile(
    r"arn:aws:iam::(?P<account>\d{12}):role/davdeployNovaApply-(?P<connection>[A-Za-z0-9-]{8,40})"
)


def workload_boundary_arn(account_id: str, connection_id: str) -> str:
    """The per-connection permissions boundary every blueprint workload role must carry."""
    if not re.fullmatch(r"\d{12}", account_id or "") or not re.fullmatch(
        r"[A-Za-z0-9-]{8,40}", connection_id or ""
    ):
        raise NovaApplyAccessPolicyError("workload boundary identity is invalid")
    return f"arn:aws:iam::{account_id}:policy/{WORKLOAD_BOUNDARY_POLICY_PREFIX}{connection_id}"


class NovaApplyAccessPolicyError(ValueError):
    """A saved Terraform plan cannot be scoped to the supported IAM profile."""


@dataclass(frozen=True)
class NovaApplyAccessPolicy:
    version: str
    document: dict[str, Any]
    sha256: str


def build_nova_apply_role_policy(role_arn: str) -> dict[str, Any]:
    """Build the fixed role ceiling; each apply session adds its plan scope.

    IAM is limited to ``davdeploy-*`` workload roles: roles can be created and
    given inline policies only with this connection's workload boundary, and
    passed only to Lambda, so an apply cannot mint access beyond that boundary.
    """
    match = _APPLY_ROLE_ARN.fullmatch(role_arn) if isinstance(role_arn, str) else None
    if match is None:
        raise NovaApplyAccessPolicyError("dedicated Nova apply role ARN is invalid")
    account_id = match.group("account")
    workload_roles = f"arn:aws:iam::{account_id}:role/{WORKLOAD_ROLE_PREFIX}*"
    statements: list[dict[str, Any]] = [
        {
            "Effect": "Allow",
            "Action": sorted(actions),
            "Resource": "*",
        }
        for _, actions in sorted(_ROLE_ACTIONS_BY_SERVICE.items())
    ]
    statements.extend(
        [
            {
                "Effect": "Allow",
                "Action": sorted(_IAM_WORKLOAD_ACTIONS),
                "Resource": workload_roles,
            },
            {
                "Effect": "Allow",
                "Action": sorted(_IAM_BOUNDED_ACTIONS),
                "Resource": workload_roles,
                "Condition": {
                    "StringEquals": {
                        "iam:PermissionsBoundary": workload_boundary_arn(
                            account_id, match.group("connection")
                        )
                    }
                },
            },
            {
                "Effect": "Allow",
                "Action": _IAM_PASS_ROLE,
                "Resource": workload_roles,
                "Condition": {"StringEquals": {"iam:PassedToService": "lambda.amazonaws.com"}},
            },
            {
                "Effect": "Allow",
                "Action": list(APPLY_ROLE_INSPECTION_ACTIONS),
                "Resource": role_arn,
            },
            {
                "Effect": "Allow",
                "Action": CREATE_SERVICE_LINKED_ROLE,
                "Resource": apigateway_service_linked_role_arn(account_id),
                "Condition": {"StringEquals": {"iam:AWSServiceName": APIGATEWAY_SERVICE_NAME}},
            },
            {
                "Effect": "Allow",
                "Action": sorted(DYNAMODB_KEY_ACTIONS),
                "Resource": "*",
                "Condition": {"StringLike": {"kms:ViaService": DYNAMODB_VIA_SERVICE}},
            },
            {
                "Effect": "Allow",
                "Action": "kms:DescribeKey",
                "Resource": "*",
                "Condition": {"ForAnyValue:StringEquals": {"kms:ResourceAliases": DYNAMODB_MANAGED_KEY_ALIAS}},
            },
            {
                # Only through ACM, on its own managed key (the inline ceiling is at IAM's size limit).
                "Effect": "Allow",
                "Action": ["kms:CreateGrant", "kms:DescribeKey"],
                "Resource": "*",
                "Condition": {
                    "StringLike": {"kms:ViaService": ACM_VIA_SERVICE},
                    "ForAnyValue:StringEquals": {"kms:ResourceAliases": ACM_MANAGED_KEY_ALIAS},
                },
            },
            {
                "Effect": "Allow",
                "Action": sorted(LAMBDA_KEY_ACTIONS),
                "Resource": "*",
                "Condition": {
                    "StringLike": {"kms:ViaService": LAMBDA_VIA_SERVICE},
                    "ForAnyValue:StringEquals": {"kms:ResourceAliases": LAMBDA_MANAGED_KEY_ALIAS},
                },
            },
            {
                "Effect": "Allow",
                "Action": CREATE_SERVICE_LINKED_ROLE,
                "Resource": rds_service_linked_role_arn(account_id),
                "Condition": {"StringEquals": {"iam:AWSServiceName": RDS_SERVICE_NAME}},
            },
            {
                "Effect": "Allow",
                "Action": sorted(RDS_SECRET_ACTIONS),
                "Resource": f"arn:aws:secretsmanager:*:{account_id}:{RDS_SECRET_PATTERN}",
                "Condition": {"ForAnyValue:StringEquals": {"aws:CalledVia": RDS_SERVICE_NAME}},
            },
            {
                "Effect": "Allow",
                "Action": sorted(RDS_KEY_ACTIONS),
                "Resource": "*",
                "Condition": {"StringLike": {"kms:ViaService": list(RDS_KEY_VIA_SERVICES)}},
            },
            *_ec2_ownership_denies(),
            {"Effect": "Allow", "Action": "sts:GetCallerIdentity", "Resource": "*"},
            {
                # RDS and EC2 have no resource-based policies, so their wildcard
                # here cannot widen access past the explicit allows above (and
                # keeps the ceiling inside IAM's inline policy size limit).
                "Effect": "Deny",
                # The container blueprint's ECS, ECR, cache and parameter ceiling is the attached
                # managed policy (CONTAINER_POLICY_PREFIX), as are its own two
                # reads; the inline policy is at IAM's size limit. (IAM refuses a
                # wildcard in the service prefix, so the three are listed.)
                # CloudFront and the publish step's object write are the managed
                # policy's too; the bucket-setting reads share one pattern here.
                "NotAction": sorted(
                    # The EBS key's use is the VM managed policy's, bound to EC2 and its alias.
                    {action for action in _ROLE_ALLOWED_ACTIONS
                     if action.split(":", 1)[0] not in {"ec2", "rds", "secretsmanager"}
                     and not action.startswith("s3:GetBucket")
                     and action != "kms:GenerateDataKey" and action not in _ROLE_CEILING_IAM_PAIRS}
                    # EKS and its load balancer are the Kubernetes managed policy's.
                    | {"kms:GenerateDataKey*", "kms:ReEncrypt*", "acm:*", "cloudfront:*", "ec2:*", "ecr:*", "ecs:*", "eks:*",
                       "elasticache:*", "elasticloadbalancing:*", "iam:GetPolicy*", "rds:*",
                       "s3:GetBucket*", "ssm:*", STATIC_SITE_OBJECT_WRITE}
                    # Each pattern matches exactly the two IAM actions it replaces, which
                    # makes room for spend alerts: AWS Budgets and Cost Explorer have no
                    # resource-based policies, so their wildcards cannot widen access past
                    # the spend policy's allows.
                    | {"iam:GetRole*", "iam:List*RolePolicies", "budgets:*", "ce:*"}
                    # One pattern for the RDS secret actions above and the application
                    # secrets policy's: every allow stays the explicit statements'.
                    | {"secretsmanager:*"}
                    # Operating a live service: its logs, metrics and alarms. The spend
                    # policy holds the allows, each on DavDeploy's own names; CloudWatch
                    # has no resource-based policies, and no SNS policy-setting action is allowed.
                    | {"logs:FilterLogEvents", "cloudwatch:*", "sns:*"}
                    # User sign-in: the identity policy holds the allows, bound to the tenant tag.
                    | {"cognito-idp:*"}
                    # Customer builds: the builds policy holds the allows, on this connection's
                    # two builder projects only (customer_builds.py).
                    | {"codebuild:*"}
                ),
                "Resource": "*",
            },
        ]
    )
    return {"Version": "2012-10-17", "Statement": statements}


# iam:GetRole* is exactly GetRole and GetRolePolicy; iam:List*RolePolicies is exactly
# ListRolePolicies and ListAttachedRolePolicies.
_ROLE_CEILING_IAM_PAIRS = frozenset({
    "iam:GetRole", "iam:GetRolePolicy", "iam:ListAttachedRolePolicies", "iam:ListRolePolicies",
})


def _ec2_ownership_denies() -> list[dict[str, Any]]:
    """EC2 changes only on DavDeploy-tagged resources; the session pins the tag's value."""
    tag = "aws:ResourceTag/DavDeployProject"
    # Request tags are in context only for the resource being created, never
    # for the parent VPC that CreateSubnet and CreateSecurityGroup also authorize
    # against, so each request-tag Deny names only its created resource type.
    return [
        {
            "Effect": "Deny",
            "Action": "ec2:CreateVpc",
            "Resource": "arn:aws:ec2:*:*:vpc/*",
            "Condition": {"Null": {"aws:RequestTag/DavDeployProject": "true"}},
        },
        {
            "Effect": "Deny",
            "Action": ["ec2:CreateSecurityGroup", "ec2:CreateSubnet"],
            "Resource": ["arn:aws:ec2:*:*:security-group/*", "arn:aws:ec2:*:*:subnet/*"],
            "Condition": {"Null": {"aws:RequestTag/DavDeployProject": "true"}},
        },
        {
            "Effect": "Deny",
            "Action": sorted(EC2_OWNED_ACTIONS),
            "Resource": "*",
            "Condition": {"Null": {tag: "true"}},
        },
        {
            # A subnet or security group may be created only in a tagged VPC.
            "Effect": "Deny",
            "Action": ["ec2:CreateSecurityGroup", "ec2:CreateSubnet"],
            "Resource": "arn:aws:ec2:*:*:vpc/*",
            "Condition": {"Null": {tag: "true"}},
        },
        {
            # Tags go only on tagged resources, or on a resource as it is created.
            "Effect": "Deny",
            "Action": "ec2:CreateTags",
            "Resource": "*",
            "Condition": {"Null": {tag: "true", "ec2:CreateAction": "true"}},
        },
    ]


# The container blueprint's part of the role ceiling. The inline ceiling is at
# IAM's 10,240-byte limit, so it lives in a managed policy the same stack
# creates and attaches; the broker verifies it byte for byte like the inline one.
CONTAINER_POLICY_PREFIX = "davdeployNovaApplyContainers-"
CONTAINER_POLICY_READ_ACTIONS = ("iam:GetPolicy", "iam:GetPolicyVersion")
ECS_SERVICE_ACTIONS = frozenset({
    "ecs:CreateExpressGatewayService", "ecs:DeleteExpressGatewayService", "ecs:DescribeExpressGatewayService",
    "ecs:DescribeServiceDeployments", "ecs:DescribeServiceRevisions", "ecs:DescribeServices",
    "ecs:ListServiceDeployments", "ecs:ListTagsForResource", "ecs:TagResource", "ecs:UntagResource",
    "ecs:UpdateExpressGatewayService",
})
# The worker: a plain Fargate service and its task definition, whose reads and
# deregistration AWS authorizes only against "*".
ECS_TASK_DEFINITION_STAR_ACTIONS = frozenset({"ecs:DeregisterTaskDefinition", "ecs:DescribeTaskDefinition"})
ECS_WORKER_ACTIONS = frozenset({"ecs:CreateService", "ecs:DeleteService", "ecs:UpdateService"}) | (
    ECS_TASK_DEFINITION_STAR_ACTIONS)
ECS_ACTIONS = ECS_SERVICE_ACTIONS | ECS_EXPRESS_CREATE_DEPENDENCIES | ECS_WORKER_ACTIONS
ECR_ACTIONS = frozenset({
    "ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:CompleteLayerUpload", "ecr:CreateRepository",
    "ecr:DeleteRepository", "ecr:DescribeImages", "ecr:DescribeRepositories", "ecr:InitiateLayerUpload",
    "ecr:ListTagsForResource", "ecr:PutImage", "ecr:PutImageScanningConfiguration", "ecr:PutImageTagMutability",
    "ecr:TagResource", "ecr:UntagResource", "ecr:UploadLayerPart",
})
# The public VPC: an internet gateway and a route table, both tag-bound.
EC2_PUBLIC_CREATE_ACTIONS = frozenset({"ec2:CreateInternetGateway", "ec2:CreateRouteTable"})
EC2_PUBLIC_OWNED_ACTIONS = frozenset({
    "ec2:AssociateRouteTable", "ec2:AuthorizeSecurityGroupEgress", "ec2:AuthorizeSecurityGroupIngress", "ec2:AttachInternetGateway", "ec2:CreateRoute", "ec2:DeleteInternetGateway",
    "ec2:DeleteRoute", "ec2:DeleteRouteTable", "ec2:DetachInternetGateway", "ec2:DisassociateRouteTable",
    "ec2:ReplaceRoute",
})
EC2_PUBLIC_READ_ACTIONS = frozenset({"ec2:DescribeInternetGateways", "ec2:DescribeVpcEndpoints"})
# The container cache add-on: serverless Valkey, the VPC endpoints ElastiCache
# creates for it with the caller's credentials, and (with a worker) the
# parameter holding its endpoint.
ELASTICACHE_SERVERLESS_ACTIONS = frozenset({
    "elasticache:AddTagsToResource", "elasticache:CreateServerlessCache", "elasticache:DeleteServerlessCache",
    "elasticache:DescribeServerlessCaches", "elasticache:ListTagsForResource", "elasticache:ModifyServerlessCache",
    "elasticache:RemoveTagsFromResource",
})
ELASTICACHE_SERVERLESS_PATTERNS = ("elasticache:*ServerlessCache*", "elasticache:*TagsF*", "elasticache:*TagsT*")
ELASTICACHE_SERVICE_NAME = "elasticache.amazonaws.com"
# The sign-in add-on: a Cognito user pool, tagged for the tenant, and its app client.
COGNITO_CREATE_POOL = "cognito-idp:CreateUserPool"
# Teardown confirms a pool is gone by listing pools: a deleted pool has no tag to match.
COGNITO_LIST_POOLS = "cognito-idp:ListUserPools"
COGNITO_POOL_ACTIONS = frozenset({
    "cognito-idp:CreateUserPoolClient", "cognito-idp:DeleteUserPool", "cognito-idp:DeleteUserPoolClient",
    "cognito-idp:DescribeUserPool", "cognito-idp:DescribeUserPoolClient", "cognito-idp:GetUserPoolMfaConfig",
    "cognito-idp:ListTagsForResource", "cognito-idp:SetUserPoolMfaConfig", "cognito-idp:TagResource",
    "cognito-idp:UntagResource", "cognito-idp:UpdateUserPool", "cognito-idp:UpdateUserPoolClient",
})
ELASTICACHE_ENDPOINT_SERVICE = "com.amazonaws.elasticache.serverless.*"
CACHE_PARAMETER_ACTIONS = frozenset({
    "ssm:AddTagsToResource", "ssm:DeleteParameter", "ssm:GetParameter", "ssm:GetParameters",
    "ssm:ListTagsForResource", "ssm:PutParameter", "ssm:RemoveTagsFromResource",
})
# AWS authorizes DescribeParameters only against "*".
CACHE_PARAMETER_STAR_ACTIONS = frozenset({"ssm:DescribeParameters"})


def elasticache_service_linked_role_arn(account_id: str) -> str:
    return f"arn:aws:iam::{account_id}:role/aws-service-role/{ELASTICACHE_SERVICE_NAME}/AWSServiceRoleForElastiCache"
# The static website blueprint: one tagged distribution, its untaggable origin
# access control, and the objects the publish step writes to the tenant bucket.
CLOUDFRONT_DISTRIBUTION_OWNED_ACTIONS = frozenset({
    "cloudfront:CreateInvalidation", "cloudfront:DeleteDistribution", "cloudfront:UntagResource",
    "cloudfront:UpdateDistribution",
})
CLOUDFRONT_ACTIONS = CLOUDFRONT_DISTRIBUTION_OWNED_ACTIONS | {
    "cloudfront:CreateDistribution", "cloudfront:CreateOriginAccessControl", "cloudfront:DeleteOriginAccessControl",
    "cloudfront:GetDistribution", "cloudfront:GetDistributionConfig", "cloudfront:GetInvalidation",
    "cloudfront:GetOriginAccessControl", "cloudfront:GetOriginAccessControlConfig",
    "cloudfront:ListTagsForResource", "cloudfront:TagResource", "cloudfront:UpdateOriginAccessControl",
}
STATIC_SITE_OBJECT_WRITE = "s3:PutObject"
ECS_SERVICE_NAME = "ecs.amazonaws.com"
ECS_PASSED_TO_SERVICES = ("ecs-tasks.amazonaws.com", "ecs.amazonaws.com")


def ecs_service_linked_role_arn(account_id: str) -> str:
    return f"arn:aws:iam::{account_id}:role/aws-service-role/{ECS_SERVICE_NAME}/AWSServiceRoleForECS"


# The virtual machine blueprint: one instance from a tagged launch template,
# running as the instance role the same stack creates. Its ceiling is a second
# managed policy: the container one is at IAM's size limit.
VM_POLICY_PREFIX = "davdeployNovaApplyVms-"
EC2_INSTANCE_ROLE_PREFIX = "davdeployEc2Instance-"
VM_EC2_CREATE_ACTIONS = frozenset({"ec2:CreateLaunchTemplate", "ec2:RunInstances"})
VM_EC2_OWNED_ACTIONS = frozenset({
    "ec2:CreateLaunchTemplateVersion", "ec2:DeleteLaunchTemplate", "ec2:ModifyInstanceAttribute",
    "ec2:ModifyInstanceMetadataOptions", "ec2:ModifyLaunchTemplate", "ec2:StartInstances", "ec2:StopInstances",
    "ec2:TerminateInstances",
})
VM_EC2_READ_ACTIONS = frozenset({
    "ec2:DescribeImages", "ec2:DescribeInstanceAttribute", "ec2:DescribeInstanceCreditSpecifications",
    "ec2:DescribeInstanceTypes", "ec2:DescribeInstances", "ec2:DescribeLaunchTemplateVersions",
    "ec2:DescribeLaunchTemplates", "ec2:DescribeVolumes",
})
# EC2 resolves the template's image from AWS's public Amazon Linux parameter as the caller.
VM_IMAGE_PARAMETER_ACTIONS = frozenset({"ssm:GetParameter", "ssm:GetParameters"})
# AWS's public parameters (Amazon Linux, and the ECS GPU image): public data. Plan
# policy pins the one each launch template resolves.
VM_IMAGE_PARAMETERS = "arn:aws:ssm:*::parameter/aws/service/*"
EC2_SERVICE_NAME = "ec2.amazonaws.com"


def vm_policy_arn(account_id: str, connection_id: str) -> str:
    return f"arn:aws:iam::{account_id}:policy/{VM_POLICY_PREFIX}{connection_id}"


def vm_instance_profile_arn(account_id: str, connection_id: str) -> str:
    return f"arn:aws:iam::{account_id}:instance-profile/{EC2_INSTANCE_ROLE_PREFIX}{connection_id}"


def build_nova_apply_vm_policy(role_arn: str) -> dict[str, Any]:
    """The virtual machine blueprint's fixed ceiling, attached to the apply role."""
    match = _APPLY_ROLE_ARN.fullmatch(role_arn) if isinstance(role_arn, str) else None
    if match is None:
        raise NovaApplyAccessPolicyError("dedicated Nova apply role ARN is invalid")
    account_id, connection_id = match.group("account"), match.group("connection")
    tag = "aws:ResourceTag/DavDeployProject"
    created = ["arn:aws:ec2:*:*:instance/*", "arn:aws:ec2:*:*:network-interface/*", "arn:aws:ec2:*:*:volume/*"]
    return {
        "Version": "2012-10-17",
        "Statement": [
            {"Effect": "Allow", "Action": sorted(EBS_KEY_ACTIONS), "Resource": "*",
             "Condition": {"StringLike": {"kms:ViaService": "ec2.*.amazonaws.com"},
                           "ForAnyValue:StringEquals": {"kms:ResourceAliases": EBS_MANAGED_KEY_ALIAS}}},
            {"Effect": "Allow", "Action": sorted(VM_EC2_READ_ACTIONS), "Resource": "*"},
            {"Effect": "Allow", "Action": sorted(VM_EC2_CREATE_ACTIONS | VM_EC2_OWNED_ACTIONS), "Resource": "*"},
            {"Effect": "Allow", "Action": sorted(VM_IMAGE_PARAMETER_ACTIONS), "Resource": VM_IMAGE_PARAMETERS},
            {
                # Only the stack's own instance role, and only to EC2.
                "Effect": "Allow",
                "Action": _IAM_PASS_ROLE,
                "Resource": f"arn:aws:iam::{account_id}:role/{EC2_INSTANCE_ROLE_PREFIX}{connection_id}",
                "Condition": {"StringEquals": {"iam:PassedToService": EC2_SERVICE_NAME}},
            },
            {"Effect": "Allow", "Action": list(CONTAINER_POLICY_READ_ACTIONS),
             "Resource": vm_policy_arn(account_id, connection_id)},
            {
                # Templates, instances and what they create carry the tenant tag from the start
                # (a launch's request tags apply only to what it creates, not to its template)...
                "Effect": "Deny",
                "Action": "ec2:CreateLaunchTemplate",
                "Resource": "arn:aws:ec2:*:*:launch-template/*",
                "Condition": {"Null": {"aws:RequestTag/DavDeployProject": "true"}},
            },
            {
                "Effect": "Deny",
                "Action": "ec2:RunInstances",
                "Resource": created,
                "Condition": {"Null": {"aws:RequestTag/DavDeployProject": "true"}},
            },
            {
                # ...launch only from a tagged template into a tagged subnet and group...
                "Effect": "Deny",
                "Action": "ec2:RunInstances",
                "Resource": ["arn:aws:ec2:*:*:launch-template/*", "arn:aws:ec2:*:*:security-group/*",
                             "arn:aws:ec2:*:*:subnet/*"],
                "Condition": {"Null": {tag: "true"}},
            },
            {
                # ...with the stack's instance profile, never an SSH key...
                "Effect": "Deny",
                "Action": "ec2:RunInstances",
                "Resource": "arn:aws:ec2:*:*:instance/*",
                "Condition": {"StringNotEquals": {"ec2:InstanceProfile": vm_instance_profile_arn(
                    account_id, connection_id)}},
            },
            {"Effect": "Deny", "Action": "ec2:RunInstances", "Resource": "arn:aws:ec2:*:*:key-pair/*"},
            {
                # ...and change or remove only tagged ones.
                "Effect": "Deny",
                "Action": sorted(VM_EC2_OWNED_ACTIONS),
                "Resource": "*",
                "Condition": {"Null": {tag: "true"}},
            },
        ],
    }


# The Kubernetes blueprint: one EKS Auto Mode cluster running as the cluster and
# node roles the same stack creates, and its load balancer. Its ceiling is a
# third managed policy.
KUBERNETES_POLICY_PREFIX = "davdeployNovaApplyKubernetes-"
EKS_CLUSTER_ROLE_PREFIX = "davdeployEksCluster-"
EKS_NODE_ROLE_PREFIX = "davdeployEksNode-"
EKS_SERVICE_NAME = "eks.amazonaws.com"
ELB_SERVICE_NAME = "elasticloadbalancing.amazonaws.com"
EKS_OWNED_ACTIONS = frozenset({
    "eks:DeleteCluster", "eks:UntagResource", "eks:UpdateClusterConfig", "eks:UpdateClusterVersion",
})
# A cluster created with tags is also authorized as TagResource on the new (untagged)
# cluster, so tagging is not owned-only; the session pins the tag's value.
EKS_TAG_ACTION = "eks:TagResource"
EKS_READ_ACTIONS = frozenset({"eks:DescribeCluster", "eks:DescribeUpdate", "eks:ListTagsForResource"})
# Making the creator the cluster's only administrator creates its access entry and
# associates the admin policy with it, both authorized as the caller.
EKS_ACCESS_ENTRY_ACTIONS = frozenset({"eks:AssociateAccessPolicy", "eks:CreateAccessEntry"})
EKS_CLUSTER_ACTIONS = EKS_OWNED_ACTIONS | EKS_READ_ACTIONS | EKS_ACCESS_ENTRY_ACTIONS | {
    "eks:CreateCluster", EKS_TAG_ACTION}
ELB_CREATE_ACTIONS = frozenset({
    "elasticloadbalancing:CreateListener", "elasticloadbalancing:CreateLoadBalancer",
    "elasticloadbalancing:CreateTargetGroup",
})
ELB_OWNED_ACTIONS = frozenset({
    "elasticloadbalancing:DeleteListener", "elasticloadbalancing:DeleteLoadBalancer",
    "elasticloadbalancing:DeleteTargetGroup", "elasticloadbalancing:ModifyListener",
    "elasticloadbalancing:ModifyListenerAttributes", "elasticloadbalancing:ModifyLoadBalancerAttributes",
    "elasticloadbalancing:ModifyTargetGroup", "elasticloadbalancing:ModifyTargetGroupAttributes",
    "elasticloadbalancing:RemoveTags", "elasticloadbalancing:SetSecurityGroups", "elasticloadbalancing:SetSubnets",
})
# Tagging on create is its own check; the session pins the tag's value.
ELB_TAG_ACTION = "elasticloadbalancing:AddTags"
ELB_READ_ACTIONS = frozenset({"elasticloadbalancing:Describe*"})


def kubernetes_policy_arn(account_id: str, connection_id: str) -> str:
    return f"arn:aws:iam::{account_id}:policy/{KUBERNETES_POLICY_PREFIX}{connection_id}"


def kubernetes_service_linked_role_arns(account_id: str) -> dict[str, str]:
    root = f"arn:aws:iam::{account_id}:role/aws-service-role"
    return {EKS_SERVICE_NAME: f"{root}/{EKS_SERVICE_NAME}/AWSServiceRoleForAmazonEKS",
            ELB_SERVICE_NAME: f"{root}/{ELB_SERVICE_NAME}/AWSServiceRoleForElasticLoadBalancing"}


def build_nova_apply_kubernetes_policy(role_arn: str) -> dict[str, Any]:
    """The Kubernetes blueprint's fixed ceiling, attached to the apply role."""
    match = _APPLY_ROLE_ARN.fullmatch(role_arn) if isinstance(role_arn, str) else None
    if match is None:
        raise NovaApplyAccessPolicyError("dedicated Nova apply role ARN is invalid")
    account_id, connection_id = match.group("account"), match.group("connection")
    linked = kubernetes_service_linked_role_arns(account_id)
    return {
        "Version": "2012-10-17",
        "Statement": [
            {"Effect": "Allow", "Action": sorted(EKS_CLUSTER_ACTIONS - {"eks:CreateCluster"}),
             "Resource": [f"arn:aws:eks:*:{account_id}:cluster/{WORKLOAD_ROLE_PREFIX}*",
                          f"arn:aws:eks:*:{account_id}:access-entry/{WORKLOAD_ROLE_PREFIX}*"]},
            # EKS authorizes a new cluster against "*" only; the deny below requires its tag.
            {"Effect": "Allow", "Action": "eks:CreateCluster", "Resource": "*"},
            {"Effect": "Allow", "Action": sorted(ELB_CREATE_ACTIONS | ELB_OWNED_ACTIONS | ELB_READ_ACTIONS
                                                 | {ELB_TAG_ACTION}), "Resource": "*"},
            {
                # Only the stack's own cluster and node roles, to EKS; the node role also to EC2,
                # which launches the nodes (the VM ceiling still pins any launch's instance profile).
                "Effect": "Allow",
                "Action": _IAM_PASS_ROLE,
                "Resource": [f"arn:aws:iam::{account_id}:role/{EKS_CLUSTER_ROLE_PREFIX}{connection_id}",
                             f"arn:aws:iam::{account_id}:role/{EKS_NODE_ROLE_PREFIX}{connection_id}"],
                "Condition": {"StringEquals": {"iam:PassedToService": EKS_SERVICE_NAME}},
            },
            {
                "Effect": "Allow",
                "Action": _IAM_PASS_ROLE,
                "Resource": f"arn:aws:iam::{account_id}:role/{EKS_NODE_ROLE_PREFIX}{connection_id}",
                "Condition": {"StringEquals": {"iam:PassedToService": EC2_SERVICE_NAME}},
            },
            {"Effect": "Allow", "Action": CREATE_SERVICE_LINKED_ROLE, "Resource": sorted(linked.values()),
             "Condition": {"StringEquals": {"iam:AWSServiceName": sorted(linked)}}},
            {"Effect": "Allow", "Action": list(CONTAINER_POLICY_READ_ACTIONS),
             "Resource": kubernetes_policy_arn(account_id, connection_id)},
            {
                # Clusters, balancers, target groups and listeners carry the tenant tag from the start...
                "Effect": "Deny",
                "Action": sorted(ELB_CREATE_ACTIONS | {"eks:CreateCluster"}),
                "Resource": "*",
                "Condition": {"Null": {"aws:RequestTag/DavDeployProject": "true"}},
            },
            {
                # ...and only tagged ones are changed or removed.
                "Effect": "Deny",
                "Action": sorted(EKS_OWNED_ACTIONS | ELB_OWNED_ACTIONS),
                "Resource": "*",
                "Condition": {"Null": {"aws:ResourceTag/DavDeployProject": "true"}},
            },
        ],
    }


def container_policy_arn(account_id: str, connection_id: str) -> str:
    return f"arn:aws:iam::{account_id}:policy/{CONTAINER_POLICY_PREFIX}{connection_id}"


def build_nova_apply_container_policy(role_arn: str) -> dict[str, Any]:
    """The container and static website blueprints' fixed ceiling, attached to the apply role."""
    match = _APPLY_ROLE_ARN.fullmatch(role_arn) if isinstance(role_arn, str) else None
    if match is None:
        raise NovaApplyAccessPolicyError("dedicated Nova apply role ARN is invalid")
    account_id, connection_id = match.group("account"), match.group("connection")
    tag = "aws:ResourceTag/DavDeployProject"
    return {
        "Version": "2012-10-17",
        "Statement": [
            {"Effect": "Allow", "Action": sorted(ECR_ACTIONS), "Resource": "*"},
            {"Effect": "Allow", "Action": sorted(ECS_ACTIONS), "Resource": "*"},
            {"Effect": "Allow", "Action": sorted(CLOUDFRONT_ACTIONS), "Resource": "*"},
            {
                # The static website's custom-domain certificate, requested and
                # changed only with a tenant tag (the session pins its value).
                "Effect": "Allow",
                # Matches exactly ACM_CERTIFICATE_ACTIONS, ListCertificates and RequestCertificate
                # (never import, export, renew or revoke); a test holds it to that.
                "Action": list(ACM_CEILING_PATTERNS),
                "Resource": "*",
            },
            {
                # Within the managed-policy size limit, as patterns that match
                # exactly ELASTICACHE_SERVERLESS_ACTIONS' kinds; and the parameter
                # read AWS authorizes only against "*".
                "Effect": "Allow",
                "Action": [*ELASTICACHE_SERVERLESS_PATTERNS, *sorted(CACHE_PARAMETER_STAR_ACTIONS)],
                "Resource": "*",
            },
            {
                "Effect": "Allow",
                "Action": sorted(CACHE_PARAMETER_ACTIONS),
                "Resource": f"arn:aws:ssm:*:{account_id}:parameter/{WORKLOAD_ROLE_PREFIX}*",
            },
            {
                # ElastiCache creates the cache's endpoints in the tenant's subnets
                # as the caller: only endpoints of its own serverless service...
                "Effect": "Allow",
                "Action": "ec2:CreateVpcEndpoint",
                "Resource": "arn:aws:ec2:*:*:vpc-endpoint/*",
                "Condition": {"StringLike": {"ec2:VpceServiceName": ELASTICACHE_ENDPOINT_SERVICE}},
            },
            {
                # ...in tagged subnets, groups and VPCs (the deny below)...
                "Effect": "Allow",
                "Action": "ec2:CreateVpcEndpoint",
                "NotResource": "arn:aws:ec2:*:*:vpc-endpoint/*",
            },
            {
                # ...tagged and removed only as ElastiCache's own.
                "Effect": "Allow",
                "Action": "ec2:CreateTags",
                "Resource": "arn:aws:ec2:*:*:vpc-endpoint/*",
                "Condition": {"StringEquals": {"ec2:CreateAction": "CreateVpcEndpoint",
                                               "aws:RequestTag/AmazonElastiCacheManaged": "true"}},
            },
            {
                "Effect": "Allow",
                "Action": "ec2:DeleteVpcEndpoints",
                "Resource": "arn:aws:ec2:*:*:vpc-endpoint/*",
                "Condition": {"StringEquals": {"aws:ResourceTag/AmazonElastiCacheManaged": "true"}},
            },
            {
                # The publish step writes only into DavDeploy's own tenant buckets.
                "Effect": "Allow",
                "Action": STATIC_SITE_OBJECT_WRITE,
                "Resource": f"arn:aws:s3:::{WORKLOAD_ROLE_PREFIX}{account_id}-*/*",
            },
            {
                "Effect": "Allow",
                "Action": sorted(EC2_PUBLIC_CREATE_ACTIONS | EC2_PUBLIC_OWNED_ACTIONS | EC2_PUBLIC_READ_ACTIONS),
                "Resource": "*",
            },
            {
                # The two ECS roles this stack creates and the tenant task roles
                # (created only with the workload boundary), only to ECS. An Express
                # service passes its roles as ecs.amazonaws.com; a task definition
                # as ecs-tasks.amazonaws.com.
                "Effect": "Allow",
                "Action": _IAM_PASS_ROLE,
                "Resource": [
                    f"arn:aws:iam::{account_id}:role/davdeployEcsInfrastructure-{connection_id}",
                    f"arn:aws:iam::{account_id}:role/davdeployEcsTaskExecution-{connection_id}",
                    f"arn:aws:iam::{account_id}:role/{WORKLOAD_ROLE_PREFIX}*",
                ],
                "Condition": {"StringEquals": {"iam:PassedToService": list(ECS_PASSED_TO_SERVICES)}},
            },
            {
                "Effect": "Allow",
                "Action": CREATE_SERVICE_LINKED_ROLE,
                "Resource": [ecs_service_linked_role_arn(account_id), elasticache_service_linked_role_arn(account_id)],
                "Condition": {"StringEquals": {"iam:AWSServiceName": [ECS_SERVICE_NAME, ELASTICACHE_SERVICE_NAME]}},
            },
            {
                "Effect": "Allow",
                "Action": list(CONTAINER_POLICY_READ_ACTIONS),
                "Resource": container_policy_arn(account_id, connection_id),
            },
            {
                "Effect": "Deny",
                "Action": sorted(EC2_PUBLIC_CREATE_ACTIONS),
                "Resource": ["arn:aws:ec2:*:*:internet-gateway/*", "arn:aws:ec2:*:*:route-table/*"],
                "Condition": {"Null": {"aws:RequestTag/DavDeployProject": "true"}},
            },
            {
                # Every change only on tagged resources. A security group rule
                # (the container database's ingress, the worker's egress) is
                # authorized only on a tagged group; the new rule has no tags yet.
                "Effect": "Deny",
                "Action": sorted(EC2_PUBLIC_OWNED_ACTIONS),
                "Resource": ["arn:aws:ec2:*:*:internet-gateway/*", "arn:aws:ec2:*:*:route-table/*",
                             "arn:aws:ec2:*:*:security-group/*",
                             "arn:aws:ec2:*:*:subnet/*", "arn:aws:ec2:*:*:vpc/*"],
                "Condition": {"Null": {tag: "true"}},
            },
            {
                # A cache endpoint only in the tenant's tagged subnets, groups and VPC.
                "Effect": "Deny",
                "Action": "ec2:CreateVpcEndpoint",
                "Resource": ["arn:aws:ec2:*:*:security-group/*", "arn:aws:ec2:*:*:subnet/*",
                             "arn:aws:ec2:*:*:vpc/*"],
                "Condition": {"Null": {tag: "true"}},
            },
            {
                # A route table only in a tagged VPC. The new table itself has no
                # resource tags yet; the request-tag deny above binds it.
                "Effect": "Deny",
                "Action": "ec2:CreateRouteTable",
                "Resource": "arn:aws:ec2:*:*:vpc/*",
                "Condition": {"Null": {tag: "true"}},
            },
            {
                "Effect": "Deny",
                "Action": ["acm:AddTagsToCertificate", "acm:RequestCertificate"],
                "Resource": "*",
                "Condition": {"Null": {"aws:RequestTag/DavDeployProject": "true"}},
            },
            {
                # A distribution is created, and tagged, only with the tenant tag...
                "Effect": "Deny",
                "Action": ["cloudfront:CreateDistribution", "cloudfront:TagResource"],
                "Resource": "*",
                "Condition": {"Null": {"aws:RequestTag/DavDeployProject": "true"}},
            },
            {
                # ...and changed, invalidated or deleted only while it carries one.
                "Effect": "Deny",
                "Action": sorted(CLOUDFRONT_DISTRIBUTION_OWNED_ACTIONS),
                "Resource": "arn:aws:cloudfront::*:distribution/*",
                "Condition": {"Null": {tag: "true"}},
            },
        ],
    }


def build_nova_apply_role_inspection_policy(role_arn: str) -> dict[str, Any]:
    """Limit role-profile inspection credentials to one customer role."""
    if not isinstance(role_arn, str) or re.fullmatch(
        r"arn:aws:iam::\d{12}:role/davdeployNovaApply-[A-Za-z0-9-]{8,40}", role_arn
    ) is None:
        raise NovaApplyAccessPolicyError("dedicated Nova apply role ARN is invalid")
    return {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Action": list(APPLY_ROLE_INSPECTION_ACTIONS),
                "Resource": role_arn,
            },
            {
                # The role's managed ceilings: containers, virtual machines, Kubernetes, spend alerts, secrets
                # and user sign-in.
                "Effect": "Allow",
                "Action": list(CONTAINER_POLICY_READ_ACTIONS),
                "Resource": [
                    arn(role_arn.split(":")[4], role_arn.split("davdeployNovaApply-")[1])
                    for arn in (container_policy_arn, vm_policy_arn, kubernetes_policy_arn, spend_policy_arn,
                                secrets_policy_arn, identity_policy_arn, builds_policy_arn)
                ],
            },
            {"Effect": "Allow", "Action": "sts:GetCallerIdentity", "Resource": "*"},
        ],
    }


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


def _exact_name(value: Any) -> str | None:
    if not isinstance(value, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_.+=,@-]{0,254}", value
    ):
        return None
    return value


def _has_configured_value(value: Any) -> bool:
    if value is None or value is False or value == "" or value == [] or value == {}:
        return False
    if isinstance(value, list):
        return any(_has_configured_value(item) for item in value)
    if isinstance(value, dict):
        return any(_has_configured_value(item) for item in value.values())
    return True


def _validate_s3_bucket_configuration(
    change: dict[str, Any], actions: list[str], *, force_deletable: str | None = None,
) -> None:
    """``force_deletable`` names the one bucket teardown may empty: a container's private uploads."""
    before = change.get("before")
    after = change.get("after")
    before = before if isinstance(before, dict) else {}
    after = after if isinstance(after, dict) else {}
    if "delete" in actions and before.get("force_destroy") is True and (
            force_deletable is None or before.get("bucket") != force_deletable):
        raise NovaApplyAccessPolicyError(
            "saved plan requires unsupported forced S3 bucket deletion"
        )
    if "create" in actions:
        configured = {
            field
            for field in _UNSCOPED_S3_BUCKET_CONFIGURATION
            if _has_configured_value(after.get(field))
        }
    elif "update" in actions:
        configured = {
            field
            for field in _UNSCOPED_S3_BUCKET_CONFIGURATION
            if before.get(field) != after.get(field)
            and (
                _has_configured_value(before.get(field))
                or _has_configured_value(after.get(field))
            )
        }
    else:
        configured = set()
    if configured:
        raise NovaApplyAccessPolicyError(
            "saved plan changes unsupported embedded S3 bucket settings"
        )


def _resource_arn(
    resource_type: str,
    values: dict[str, Any],
    *,
    account_id: str,
    region: str,
) -> tuple[str, str, str]:
    profile = _RESOURCE_PROFILES.get(resource_type)
    if profile is None:
        raise NovaApplyAccessPolicyError("saved plan contains an unsupported apply resource type")
    service, name_field = profile[:2]
    if service == "s3":
        bucket = _exact_name(values.get(name_field))
        if bucket is None:
            raise NovaApplyAccessPolicyError("saved plan has an unscopable S3 bucket name")
        return service, f"arn:{_aws_partition(region)}:s3:::{bucket}", name_field
    name = _exact_name(values.get(name_field))
    if name is None:
        raise NovaApplyAccessPolicyError("saved plan has an unscopable resource name")
    partition = _aws_partition(region)
    if service == "sqs":
        arn = f"arn:{partition}:sqs:{region}:{account_id}:{name}"
    else:
        arn = f"arn:{partition}:dynamodb:{region}:{account_id}:table/{name}"
    return service, arn, name_field


@dataclass(frozen=True)
class BlueprintApplyScope:
    """Trusted tenant naming for a vetted blueprint plan (never read from the plan).

    ``name_suffix`` is recomputed from the server-owned ownership scope the same
    way the blueprint compiler derives resource names; ``project_tag`` is the
    ownership tag value Terraform applies to every taggable resource.
    """

    name_suffix: str
    project_tag: str
    # The PostgreSQL blueprint's scope: RDS, its VPC and its managed secret.
    relational: bool = False
    # The container blueprint's scope: ECS Express, its ECR repository and VPC.
    container: bool = False
    # The static website blueprint's scope: its bucket and one CloudFront distribution.
    static_site: bool = False
    # With ``container``: the container + PostgreSQL blueprint's private Aurora cluster.
    container_database: bool = False
    # With ``container``: the worker blueprint's job queue, task role and worker service.
    container_worker: bool = False
    # With ``container``: the cache add-on's serverless Valkey (and, with a worker, its parameter).
    container_cache: bool = False
    # With ``container``: the sign-in add-on's Cognito user pool and its app client.
    container_identity: bool = False
    # With ``container``: the private uploads bucket, public-access block, encryption and policy.
    container_file_storage: bool = False
    # With ``static_site``, ``vm``, ``kubernetes`` or ``container``: the custom domain's ACM
    # certificate (and, for a container, the distribution in front of the service).
    domain_certificate: bool = False
    # The virtual machine blueprint's scope: its instance, template, VPC, repository and distribution.
    vm: bool = False
    # The Kubernetes blueprint's scope: its cluster, balancer, VPC, repository and distribution.
    kubernetes: bool = False
    # With ``relational``: the DynamoDB table a PostgreSQL service may have beside its database.
    relational_table: bool = False

    def __post_init__(self) -> None:
        flags = (self.relational, self.container, self.static_site, self.vm, self.kubernetes)
        if not re.fullmatch(r"[a-f0-9]{20}", self.name_suffix or "") or not re.fullmatch(
            r"sha256:[a-f0-9]{64}", self.project_tag or ""
        ) or not all(isinstance(flag, bool) for flag in (
            *flags, self.container_database, self.container_worker, self.container_cache,
            self.container_identity, self.container_file_storage, self.domain_certificate, self.relational_table)) or (
                self.relational_table and not self.relational) or (
            sum(flags) > 1
        ) or ((self.container_database or self.container_worker or self.container_cache
               or self.container_identity or self.container_file_storage) and not self.container) or (
            # The runner passes it before the plan's changes name the blueprint.
            self.domain_certificate and self.relational
        ) or (
            self.container_file_storage and (not self.container_identity or not self.container_database)
        ) or (
            self.container_identity and self.container_worker and not self.container_database
        ) or (
            self.container and self.domain_certificate and (self.container_identity or self.container_worker)
        ):
            raise NovaApplyAccessPolicyError("blueprint apply scope is invalid")


_BLUEPRINT_ONLY_TYPES = frozenset(
    {
        "aws_apigatewayv2_api",
        "aws_apigatewayv2_integration",
        "aws_apigatewayv2_route",
        "aws_apigatewayv2_stage",
        "aws_cloudwatch_log_group",
        "aws_iam_role",
        "aws_iam_role_policy",
        "aws_lambda_event_source_mapping",
        "aws_lambda_function",
        "aws_lambda_permission",
    }
)
RELATIONAL_BLUEPRINT_TYPES = frozenset(
    {
        "aws_db_subnet_group",
        "aws_rds_cluster",
        "aws_rds_cluster_instance",
        "aws_security_group",
        "aws_subnet",
        "aws_vpc",
    }
)
CONTAINER_BLUEPRINT_TYPES = frozenset(
    {
        "aws_cloudwatch_log_group",
        "aws_ecr_repository",
        "aws_ecs_express_gateway_service",
        "aws_internet_gateway",
        "aws_route",
        "aws_route_table",
        "aws_route_table_association",
        "aws_subnet",
        "aws_vpc",
    }
)
CONTAINER_CACHE_TYPES = frozenset({
    "aws_elasticache_serverless_cache", "aws_security_group", "aws_ssm_parameter", "aws_subnet",
})
CONTAINER_IDENTITY_TYPES = frozenset({"aws_cognito_user_pool", "aws_cognito_user_pool_client"})
CONTAINER_FILE_STORAGE_TYPES = frozenset({
    "aws_s3_bucket", "aws_s3_bucket_ownership_controls", "aws_s3_bucket_policy",
    "aws_s3_bucket_public_access_block", "aws_s3_bucket_server_side_encryption_configuration",
    # The task role that reaches the uploads, and its one grant.
    "aws_iam_role", "aws_iam_role_policy",
})
CONTAINER_WORKER_TYPES = frozenset({
    "aws_ecs_service", "aws_ecs_task_definition", "aws_iam_role", "aws_iam_role_policy", "aws_security_group",
    "aws_sqs_queue", "aws_ssm_parameter",
})
# The custom domain's certificate, changed only while it carries the tenant tag.
ACM_CERTIFICATE_ACTIONS = frozenset({
    "acm:AddTagsToCertificate", "acm:DeleteCertificate", "acm:DescribeCertificate", "acm:ListTagsForCertificate",
    "acm:RemoveTagsFromCertificate", "acm:UpdateCertificateOptions",
    # CloudFront reads the certificate and its chain as the caller when a
    # distribution is given it; without this, UpdateDistribution fails with
    # InvalidViewerCertificate.
    "acm:GetCertificate",
})
ACM_CEILING_PATTERNS = ("acm:*Tags*", "acm:De*", "acm:GetCertificate", "acm:List*", "acm:Request*", "acm:Update*")
ACM_CERTIFICATE_READ_ACTIONS = frozenset({"acm:DescribeCertificate", "acm:ListTagsForCertificate"})
# The static website's custom domain: its certificate and Terraform's wait for it.
DOMAIN_CERTIFICATE_TYPES = frozenset({"aws_acm_certificate", "aws_acm_certificate_validation"})
STATIC_SITE_BLUEPRINT_TYPES = frozenset(
    {
        "aws_cloudfront_distribution",
        "aws_cloudfront_origin_access_control",
        "aws_s3_bucket",
        "aws_s3_bucket_ownership_controls",
        "aws_s3_bucket_policy",
        "aws_s3_bucket_public_access_block",
        "aws_s3_bucket_server_side_encryption_configuration",
    }
)
_STATIC_SITE_COMMENT_PREFIX = "DavDeploy static site sha256:"
VM_BLUEPRINT_TYPES = frozenset({
    "aws_cloudfront_distribution", "aws_cloudwatch_log_group", "aws_ecr_repository", "aws_instance",
    "aws_internet_gateway", "aws_launch_template", "aws_route", "aws_route_table", "aws_route_table_association",
    "aws_security_group", "aws_subnet", "aws_vpc",
})
KUBERNETES_BLUEPRINT_TYPES = frozenset({
    "aws_cloudfront_distribution", "aws_ecr_repository", "aws_eks_cluster", "aws_internet_gateway", "aws_lb",
    "aws_lb_listener", "aws_lb_target_group", "aws_route", "aws_route_table", "aws_route_table_association",
    "aws_security_group", "aws_subnet", "aws_vpc",
})
# The two ECS roles the customer's apply-role stack creates; a plan only passes them.
ECS_STACK_ROLE_PREFIX = "davdeployEcs"
# EC2 resources have provider-assigned IDs; each must carry the tenant's tag.
_TAG_BOUND_TYPES = frozenset({"aws_internet_gateway", "aws_route_table", "aws_security_group", "aws_subnet", "aws_vpc",
                              "aws_instance", "aws_launch_template", "aws_eks_cluster", "aws_lb",
                              "aws_lb_listener", "aws_lb_target_group"})
# Kubernetes blueprint resources named exactly the tenant prefix.
_PREFIX_NAMED_TYPES = frozenset({"aws_eks_cluster", "aws_lb", "aws_lb_target_group"})
# Planned identity field per type; a None prefix means the value is the exact bucket.
_BLUEPRINT_NAME_FIELDS: dict[str, tuple[str, str | None]] = {
    "aws_sqs_queue": ("name", ""),
    "aws_dynamodb_table": ("name", ""),
    "aws_iam_role": ("name", ""),
    "aws_iam_role_policy": ("name", ""),
    "aws_lambda_function": ("function_name", ""),
    "aws_lambda_permission": ("function_name", ""),
    "aws_cloudwatch_log_group": ("name", "/aws/lambda/"),
    "aws_apigatewayv2_api": ("name", ""),
    "aws_db_subnet_group": ("name", ""),
    "aws_rds_cluster": ("cluster_identifier", ""),
    "aws_rds_cluster_instance": ("identifier", ""),
    "aws_security_group": ("name", ""),
    "aws_ecr_repository": ("name", ""),
}


def _internal_or_certificate_in_scope(resource_type: str, values: dict[str, Any], project_tag: str) -> bool:
    """Terraform-internal changes (the validation only reads its certificate), or the tenant's certificate."""
    if resource_type != "aws_acm_certificate":
        return True
    tags = values.get("tags")
    return isinstance(tags, dict) and tags.get("DavDeployProject") == project_tag


# Blueprint resources named exactly from the tenant prefix: (field, suffix).
_EXACT_TENANT_NAMES = {
    "aws_ecs_task_definition": ("family", "-worker"),
    "aws_elasticache_serverless_cache": ("name", "-cache"),
    # The worker reads the cache endpoint, the database endpoint and its secret's ARN from these.
    "aws_ssm_parameter": ("name", ("-cache-host", "-database-host", "-database-secret-arn")),
}
_TENANT_LOG_PATHS = ("/aws/ecs/", "/davdeploy/vm/")


def _tag_bound_change_in_scope(resource_type: str, values: dict[str, Any], *, prefix: str, project_tag: str) -> bool:
    tags = values.get("tags")
    if not isinstance(tags, dict) or tags.get("DavDeployProject") != project_tag:
        return False
    if resource_type == "aws_launch_template":
        return values.get("name") == f"{prefix}-vm"
    if resource_type in _PREFIX_NAMED_TYPES:
        return values.get("name") == prefix
    if resource_type == "aws_security_group":
        return _named_in_scope(resource_type, values, prefix=prefix)
    return True


def _named_in_scope(resource_type: str, values: dict[str, Any], *, prefix: str) -> bool:
    field, path = _BLUEPRINT_NAME_FIELDS[resource_type]
    name = values.get(field)
    return isinstance(name, str) and name.startswith(f"{path}{prefix}-") and _exact_name(
        name.removeprefix(path)) is not None


def _identity_change_in_scope(resource_type: str, values: dict[str, Any], *, prefix: str, project_tag: str) -> bool:
    """The tenant's user pool, by its name and tag; its app client by name (the session
    reaches a client only through its pool's tag)."""
    if resource_type == "aws_cognito_user_pool_client":
        return values.get("name") == f"{prefix}-web"
    tags = values.get("tags")
    return (values.get("name") == f"{prefix}-users" and isinstance(tags, dict)
            and tags.get("DavDeployProject") == project_tag)


def _blueprint_change_in_scope(
    resource_type: str, values: dict[str, Any], *, prefix: str, bucket: str, project_tag: str = ""
) -> bool:
    if resource_type in CONTAINER_IDENTITY_TYPES:
        return _identity_change_in_scope(resource_type, values, prefix=prefix, project_tag=project_tag)
    if resource_type in DOMAIN_CERTIFICATE_TYPES | {"terraform_data"}:
        return _internal_or_certificate_in_scope(resource_type, values, project_tag)
    if resource_type.startswith("aws_cloudfront_"):
        return _cloudfront_change_in_scope(resource_type, values, prefix=prefix, project_tag=project_tag)
    if resource_type in _TAG_BOUND_TYPES:
        return _tag_bound_change_in_scope(resource_type, values, prefix=prefix, project_tag=project_tag)
    if resource_type in _RESOURCE_PROFILES and _RESOURCE_PROFILES[resource_type][0] == "s3":
        # A bucket setting references its bucket, which is unknown until apply;
        # the session policy still confines every S3 call to the tenant bucket.
        return values.get("bucket") == bucket or (
            resource_type != "aws_s3_bucket" and values.get("bucket") is None
        )
    if resource_type == "aws_iam_role_policy":
        # An inline policy lives on its role; the session reaches only tenant roles.
        role = values.get("role")
        return isinstance(role, str) and role.startswith(f"{prefix}-") and _exact_name(role) is not None
    if resource_type == "aws_cloudwatch_log_group" and str(values.get("name", "")).startswith(_TENANT_LOG_PATHS):
        return values["name"] in {f"{path}{prefix}" for path in _TENANT_LOG_PATHS}
    if resource_type == "aws_ecs_express_gateway_service":
        # The service is named the tenant prefix itself, in the default cluster.
        return values.get("service_name") == prefix and values.get("cluster") in {None, "default"}
    if resource_type == "aws_ecs_service":
        # The worker service, in the default cluster beside the web service.
        return values.get("name") == f"{prefix}-worker" and values.get("cluster") in {"default"} or str(
            values.get("cluster") or "").endswith(":cluster/default") and values.get("name") == f"{prefix}-worker"
    if resource_type in _EXACT_TENANT_NAMES:
        field, suffixes = _EXACT_TENANT_NAMES[resource_type]
        return values.get(field) in {f"{prefix}{suffix}" for suffix in (
            suffixes if isinstance(suffixes, tuple) else (suffixes,))}
    if resource_type in _BLUEPRINT_NAME_FIELDS:
        return _named_in_scope(resource_type, values, prefix=prefix)
    # Integrations, routes, stages and event-source mappings have only
    # provider-assigned identities; the session policy binds them by parent.
    return resource_type in {
        "aws_apigatewayv2_integration",
        "aws_apigatewayv2_route",
        "aws_apigatewayv2_stage",
        "aws_lambda_event_source_mapping",
        # A route and an association live on the tag-bound route table and subnet.
        "aws_route",
        "aws_route_table_association",
    }


def _cloudfront_change_in_scope(resource_type: str, values: dict[str, Any], *, prefix: str, project_tag: str) -> bool:
    """CloudFront IDs are AWS-assigned: the distribution is bound by its tag and comment, the
    access control (untaggable) by its exact tenant name."""
    if resource_type == "aws_cloudfront_origin_access_control":
        return values.get("name") == prefix
    tags = values.get("tags_all") or values.get("tags")
    return (
        resource_type == "aws_cloudfront_distribution"
        and isinstance(tags, dict) and tags.get("DavDeployProject") == project_tag
        and (str(values.get("comment") or "").startswith(_STATIC_SITE_COMMENT_PREFIX)
             or values.get("comment") in {f"{prefix} virtual machine", f"{prefix} Kubernetes",
                                         f"{prefix} container service"})
        # At most the custom domain; CloudFront serves it only with a valid certificate
        # for it, and the plan policy binds it to the approved hostname.
        and (not values.get("aliases") or (isinstance(values["aliases"], list) and len(values["aliases"]) == 1))
    )


def _domain_certificate_statements(scope: BlueprintApplyScope, certificates: str) -> list[dict[str, Any]]:
    """The custom domain's certificate: requested and changed only with the tenant's tag."""
    if not scope.domain_certificate:
        return []
    return [
        {
            # Only certificates already carrying the tenant tag (an untagged one has no match);
            # the role's ceiling narrows acm:* to ACM_CERTIFICATE_ACTIONS.
            "Effect": "Allow",
            "Action": "acm:*",
            "Resource": certificates,
            "Condition": {"StringEquals": {"aws:ResourceTag/DavDeployProject": scope.project_tag}},
        },
        {
            "Effect": "Allow",
            "Action": "acm:RequestCertificate",
            "Resource": "*",
            "Condition": {"StringEquals": {"aws:RequestTag/DavDeployProject": scope.project_tag}},
        },
        # Reads only (listing authorizes against "*"), also of a deleted certificate,
        # which has no tags, so teardown can confirm it is gone.
        # CloudFront has ACM check the certificate as the caller: ACM reads its managed key
        # and grants CloudFront its use. The role's ceiling allows both only through ACM,
        # on alias/aws/acm.
        {"Effect": "Allow", "Action": sorted(ACM_CERTIFICATE_READ_ACTIONS | {
            "acm:ListCertificates", "kms:CreateGrant", "kms:DescribeKey"}), "Resource": "*"},
    ]


def _domain_star_actions(scope: BlueprintApplyScope) -> list[str]:
    """What a custom domain's certificate needs outside the scope's own resources: the request
    and listing (against "*"), and ACM's use of its managed key."""
    return ["acm:ListCertificates", "acm:RequestCertificate", "kms:*"] if scope.domain_certificate else []


def _host_domain(
    scope: BlueprintApplyScope, certificates: str
) -> tuple[list[str], list[str], list[dict[str, Any]], list[str]]:
    """A service's custom-domain certificate, folded into its session to fit the STS limit.

    Returns the reads added to the session's "*" statement (also of a deleted, untagged
    certificate, so teardown can confirm it is gone; CloudFront has ACM check the
    certificate as the caller, reading its managed key and granting CloudFront its use,
    which the role's ceiling allows only through ACM on alias/aws/acm), the request added
    to its tag-bound creates, the statement for certificates already carrying the
    tenant tag (an untagged one has no match; the ceiling narrows acm:* to
    ACM_CERTIFICATE_ACTIONS), and the services its region deny exempts: the certificate
    and ACM's key are in us-east-1 whatever the service's region, and the allows above
    already bound them.
    """
    if not scope.domain_certificate:
        return [], [], [], []
    reads = ["acm:Describe*", "acm:List*", "kms:CreateGrant", "kms:DescribeKey"]
    owned = {"Effect": "Allow", "Action": "acm:*", "Resource": certificates,
             "Condition": {"StringEquals": {"aws:ResourceTag/DavDeployProject": scope.project_tag}}}
    return reads, ["acm:RequestCertificate"], [owned], ["acm:*", "kms:*"]


def _static_site_scope_policy(*, account_id: str, region: str, scope: BlueprintApplyScope) -> dict[str, Any]:
    """The tenant's site bucket and objects, and its tagged CloudFront distribution."""
    partition = _aws_partition(region)
    cloudfront = f"arn:{partition}:cloudfront::{account_id}"
    bucket_and_objects = f"arn:{partition}:s3:::davdeploy-{account_id}-{scope.name_suffix}*"
    # These two authorize only against "*"; the distribution create must carry the tenant tag.
    star_creates = ["cloudfront:CreateDistribution", "cloudfront:CreateOriginAccessControl"]
    # CloudFront uses certificates only from us-east-1, whatever the bucket's region.
    certificates = f"arn:aws:acm:{CLOUDFRONT_CERTIFICATE_REGION}:{account_id}:certificate/*"
    return {
        "Version": "2012-10-17",
        "Statement": [
            {"Effect": "Allow", "Action": "s3:*", "Resource": bucket_and_objects},
            {
                "Effect": "Allow",
                "Action": "cloudfront:*",
                "Resource": f"{cloudfront}:distribution/*",
                "Condition": {
                    "StringEqualsIfExists": {
                        "aws:RequestTag/DavDeployProject": scope.project_tag,
                        "aws:ResourceTag/DavDeployProject": scope.project_tag,
                    }
                },
            },
            {
                # Untaggable; the plan names the tenant's one control, owned through state.
                "Effect": "Allow",
                "Action": "cloudfront:*OriginAccessControl*",
                "Resource": f"{cloudfront}:origin-access-control/*",
            },
            {
                "Effect": "Allow",
                "Action": "cloudfront:CreateDistribution",
                "Resource": "*",
                "Condition": {"StringEquals": {"aws:RequestTag/DavDeployProject": scope.project_tag}},
            },
            {"Effect": "Allow", "Action": ["cloudfront:CreateOriginAccessControl", "sts:GetCallerIdentity"],
             "Resource": "*"},
            *_domain_certificate_statements(scope, certificates),
            {
                # Nothing but the tenant bucket, this account's CloudFront and its certificates.
                "Effect": "Deny",
                "NotAction": sorted([*star_creates, "sts:GetCallerIdentity", *_domain_star_actions(scope)]),
                "NotResource": [f"{cloudfront}:*", bucket_and_objects,
                                *([certificates] if scope.domain_certificate else [])],
            },
            {
                "Effect": "Deny",
                "Action": "s3:*",
                "Resource": "*",
                "Condition": {"StringNotEquals": {"aws:ResourceAccount": account_id}},
            },
        ],
    }


def _container_scope_policy(*, account_id: str, region: str, scope: BlueprintApplyScope) -> dict[str, Any]:
    """Resource-scoped grants for one ECS tenant and its selected add-ons.

    The composed profile must fit STS's 2,048-character session-policy ceiling.
    Every mutating grant is therefore scoped to this tenant's resource names,
    the configured account and region, or the tenant tag. The only unscoped
    grants are read-only describe/list calls whose AWS APIs require Resource *.
    """
    partition = _aws_partition(region)
    prefix = f"davdeploy-{scope.name_suffix}"
    ecs = f"arn:{partition}:ecs:{region}:{account_id}"
    stack_roles = f"arn:{partition}:iam::{account_id}:role/{ECS_STACK_ROLE_PREFIX}*"
    ecs_linked_role = f"arn:{partition}:iam::{account_id}:role/aws-service-role/ecs.amazonaws.com/*"
    # These AWS reads authorize only against Resource *.
    star_allows = ["ec2:Describe*", "logs:DescribeLogGroups"]
    actions = ["ecr:*", "ecs:*", "logs:*"]
    # Every resource of this account and region whose ARN carries the tenant prefix: the
    # service, its deployments and revisions, the repository and log group, and with the
    # add-ons the queues, cache, parameter and database. The 20-character suffix is the
    # tenant's own, and one pattern keeps the session within the STS size limit.
    named = [tenant_named_pattern(partition, region, account_id, prefix)]
    if scope.container_file_storage:
        # The bucket and its objects: S3 names carry the tenant prefix like every other resource.
        named.append(f"arn:{partition}:s3:::davdeploy-{account_id}-{scope.name_suffix}*")
        actions.append("s3:*")
    tagged: list[dict[str, Any]] = []
    # Created against "*" only with the tenant tag: a user pool, a distribution, a certificate.
    tag_creates: list[str] = []
    # Changed only while carrying the tenant tag: the user pool, the certificate.
    owned_actions: list[str] = []
    owned_resources: list[str] = []
    if scope.container_worker:
        # The job queues, task role and task-definition family carry the tenant prefix;
        # AWS authorizes a task definition's reads and deregistration only against "*".
        actions += ["iam:*", "sqs:*"]
        star_allows = [*star_allows, *sorted(ECS_TASK_DEFINITION_STAR_ACTIONS)]
    if scope.container_worker or scope.container_file_storage:
        # The task role, the worker's or the one reaching the uploads, carries the tenant prefix.
        if "iam:*" not in actions:
            actions.append("iam:*")
        tenant_roles = f"arn:{partition}:iam::{account_id}:role/{prefix}-*"
        named.append(tenant_roles)
    if scope.container_cache:
        # The cache (and the worker's endpoint parameter) carry the tenant
        # prefix; the ceiling narrows the service-linked roles to ECS, RDS and
        # ElastiCache, and endpoint creation to ElastiCache's own service.
        actions.append("elasticache:*")
        ecs_linked_role = f"arn:{partition}:iam::{account_id}:role/aws-service-role/*"
    if scope.container_worker and (scope.container_cache or scope.container_database):
        # The worker's endpoint parameters carry the tenant prefix; AWS authorizes
        # listing parameters (which Terraform does to read one back) only against "*".
        actions.append("ssm:*")
        star_allows = [*star_allows, *sorted(CACHE_PARAMETER_STAR_ACTIONS)]
    if scope.container_database:
        # The cluster, writer, subnet group and final snapshot carry the tenant
        # prefix. The role ceiling binds the managed secret and managed keys to
        # RDS, and the service-linked role pattern to ECS and RDS.
        actions.append("rds:*")
        ecs_linked_role = f"arn:{partition}:iam::{account_id}:role/aws-service-role/*"
        star_allows = sorted([*star_allows, "rds:Describe*", "kms:*", "secretsmanager:*"])
    if scope.container_identity:
        # A user pool's ARN is its generated ID, so the pool is the tenant's by its tag:
        # created only with it, and changed (with its app client) only while it has it.
        star_allows = [*star_allows, COGNITO_LIST_POOLS]
        tag_creates.append(COGNITO_CREATE_POOL)
        owned_actions.append("cognito-idp:*")
        owned_resources.append(f"arn:{partition}:cognito-idp:{region}:{account_id}:userpool/*")
    ec2_actions: str | list[str] = "ec2:*"
    ec2_resources: str | list[str] = f"arn:{partition}:ec2:{region}:{account_id}:*"
    if scope.domain_certificate:
        # The distribution in front of the service, by its tag (its ID is AWS-assigned), and
        # the hostname's certificate, in us-east-1 whatever the service's region.
        cloudfront = f"arn:{partition}:cloudfront::{account_id}:*"
        certificates = f"arn:{partition}:acm:{CLOUDFRONT_CERTIFICATE_REGION}:{account_id}:certificate/*"
        reads, requests, _owned, _exempt = _host_domain(scope, certificates)
        ec2_actions, ec2_resources = ["cloudfront:*", "ec2:*"], [ec2_resources, cloudfront]
        # kms:* (with the database) already covers ACM's key reads.
        star_allows = sorted({*star_allows, *(read for read in reads
                                              if not (read.startswith("kms:") and "kms:*" in star_allows))})
        # CloudFront is global: its allows above already bind it to the tenant tag.
        tag_creates += ["cloudfront:CreateDistribution", *requests]
        owned_actions.insert(0, "acm:*")
        owned_resources.insert(0, certificates)
    if tag_creates:
        tagged.append({"Effect": "Allow", "Action": tag_creates[0] if len(tag_creates) == 1 else sorted(tag_creates),
                       "Resource": "*",
                       "Condition": {"StringEquals": {"aws:RequestTag/DavDeployProject": scope.project_tag}}})
    if owned_actions:
        # Each action matches only its own service's ARNs.
        tagged.append({"Effect": "Allow",
                       "Action": owned_actions[0] if len(owned_actions) == 1 else owned_actions,
                       "Resource": owned_resources[0] if len(owned_resources) == 1 else owned_resources,
                       "Condition": {"StringEquals": {"aws:ResourceTag/DavDeployProject": scope.project_tag}}})
    return {
        "Version": "2012-10-17",
        "Statement": [
            {
                # The service, its deployments and revisions in the default
                # cluster; the tenant's repository and log group.
                "Effect": "Allow",
                "Action": actions,
                "Resource": named,
            },
            {
                # What creating an Express service also authorizes; none deletes.
                "Effect": "Allow",
                "Action": sorted(ECS_EXPRESS_CREATE_DEPENDENCIES),
                "Resource": f"{ecs}:*",
            },
            {"Effect": "Allow", "Action": "iam:PassRole", "Resource": stack_roles},
            {"Effect": "Allow", "Action": CREATE_SERVICE_LINKED_ROLE, "Resource": ecs_linked_role},
            {"Effect": "Allow", "Action": sorted(set(star_allows) - {"kms:*", "secretsmanager:*"}),
             "Resource": "*"},
            # The database's managed keys and secret; each action matches only its own service's ARNs.
            *([{"Effect": "Allow", "Action": ["kms:*", "secretsmanager:*"],
                "Resource": [f"arn:{partition}:kms:{region}:{account_id}:key/*",
                             f"arn:{partition}:secretsmanager:{region}:{account_id}:secret:rds!cluster-*"]}]
              if scope.container_database else []),
            {
                "Effect": "Allow",
                "Action": ec2_actions,
                "Resource": ec2_resources,
                "Condition": {
                    "StringEqualsIfExists": {
                        "aws:RequestTag/DavDeployProject": scope.project_tag,
                        "aws:ResourceTag/DavDeployProject": scope.project_tag,
                    }
                },
            },
            *tagged,
        ],
    }


def tenant_named_pattern(partition: str, region: str, account_id: str, prefix: str) -> str:
    """Every ARN of this account and region that carries the tenant prefix."""
    return f"arn:{partition}:*:{region}:{account_id}:*{prefix}*"


def _vm_scope_policy(*, account_id: str, region: str, scope: BlueprintApplyScope) -> dict[str, Any]:
    """The instance, its template and tag-pinned VPC, repository, logs and distribution for one tenant."""
    partition = _aws_partition(region)
    prefix = f"davdeploy-{scope.name_suffix}"
    tags = {"aws:RequestTag/DavDeployProject": scope.project_tag,
            "aws:ResourceTag/DavDeployProject": scope.project_tag}
    images = f"arn:{partition}:ec2:{region}::image/*"
    parameters = f"arn:{partition}:ssm:{region}::parameter/aws/service/*"
    instance_roles = f"arn:{partition}:iam::{account_id}:role/{EC2_INSTANCE_ROLE_PREFIX}*"
    cloudfront = f"arn:{partition}:cloudfront::{account_id}:*"
    # CloudFront uses certificates only from us-east-1, whatever the instance's region.
    certificates = f"arn:{partition}:acm:{CLOUDFRONT_CERTIFICATE_REGION}:{account_id}:certificate/*"
    reads, requests, owned, exempt = _host_domain(scope, certificates)
    star = ["ec2:Describe*", "logs:DescribeLogGroups", "sts:GetCallerIdentity"]
    creates = ["cloudfront:CreateDistribution", *requests]
    # The root volume's key, in this account and region; the ceiling binds it to EC2 and aws/ebs.
    keys = ["kms:CreateGrant", "kms:Decrypt", "kms:DescribeKey", "kms:GenerateDataKey*", "kms:ReEncrypt*"]
    return {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Action": ["ecr:*", "logs:*"],
                "Resource": [f"arn:{partition}:ecr:{region}:{account_id}:repository/{prefix}-*",
                             f"arn:{partition}:logs:{region}:{account_id}:log-group:/davdeploy/vm/{prefix}*"],
            },
            # One tag condition for both services (each action matches only its own ARNs).
            {"Effect": "Allow", "Action": ["cloudfront:*", "ec2:*"],
             "Resource": [f"arn:{partition}:ec2:{region}:{account_id}:*", cloudfront],
             "Condition": {"StringEqualsIfExists": tags}},
            # Amazon Linux, resolved from AWS's public parameter; the role's ceiling passes
            # only the stack's instance role, only to EC2.
            {"Effect": "Allow", "Action": ["ec2:RunInstances", "ssm:GetParameter*", "iam:PassRole"],
             "Resource": [images, parameters, instance_roles]},
            {"Effect": "Allow", "Action": sorted({*star, *keys, *reads}), "Resource": "*"},
            # A distribution (and a domain's certificate) is created (against "*") only with the tenant tag.
            {"Effect": "Allow", "Action": creates[0] if len(creates) == 1 else creates, "Resource": "*",
             "Condition": {"StringEquals": {"aws:RequestTag/DavDeployProject": scope.project_tag}}},
            *owned,
            {
                # Nothing outside this account and region but the image, its parameter,
                # the instance roles, CloudFront and the custom domain's certificates.
                "Effect": "Deny",
                "NotAction": ["cloudfront:CreateDistribution", *star, *exempt],
                "NotResource": [f"arn:{partition}:*:{region}:{account_id}:*", images, parameters,
                                instance_roles, cloudfront],
            },
        ],
    }


def _kubernetes_scope_policy(*, account_id: str, region: str, scope: BlueprintApplyScope) -> dict[str, Any]:
    """The cluster, its balancer and tag-pinned VPC, repository and distribution for one tenant."""
    partition = _aws_partition(region)
    prefix = f"davdeploy-{scope.name_suffix}"
    tags = {"aws:RequestTag/DavDeployProject": scope.project_tag,
            "aws:ResourceTag/DavDeployProject": scope.project_tag}
    # The stack's cluster and node roles share this prefix; the role's ceiling names each exactly.
    eks_roles = os.path.commonprefix([EKS_CLUSTER_ROLE_PREFIX, EKS_NODE_ROLE_PREFIX])
    roles = [f"arn:{partition}:iam::{account_id}:role/{eks_roles}*",
             f"arn:{partition}:iam::{account_id}:role/aws-service-role/*"]
    cloudfront = f"arn:{partition}:cloudfront::{account_id}:*"
    certificates = f"arn:{partition}:acm:{CLOUDFRONT_CERTIFICATE_REGION}:{account_id}:certificate/*"
    reads, requests, owned, exempt = _host_domain(scope, certificates)
    star = ["ec2:Describe*", "elasticloadbalancing:Describe*", "sts:GetCallerIdentity"]
    creates = ["cloudfront:CreateDistribution", "eks:CreateCluster"]
    return {
        "Version": "2012-10-17",
        "Statement": [
            # Each action matches only its own service's ARNs: the repository; the stack's two
            # roles (the role's ceiling passes them only to EKS, and creates only EKS's and
            # Elastic Load Balancing's service-linked roles); and the workload's own application
            # secrets, which the deploy step copies into the cluster.
            {"Effect": "Allow",
             "Action": ["ecr:*", "iam:CreateServiceLinkedRole", "iam:PassRole", "secretsmanager:GetSecretValue"],
             "Resource": [f"arn:{partition}:ecr:{region}:{account_id}:repository/{prefix}-*", *roles,
                          f"arn:{partition}:secretsmanager:{region}:{account_id}:secret:{prefix}/app/*"]},
            # One tag condition for all four services (each action matches only its own ARNs).
            {"Effect": "Allow", "Action": ["cloudfront:*", "ec2:*", "eks:*", "elasticloadbalancing:*"],
             "Resource": [f"arn:{partition}:ec2:{region}:{account_id}:*",
                          f"arn:{partition}:elasticloadbalancing:{region}:{account_id}:*",
                          # The tenant's cluster and what hangs under it (its access entries).
                          f"arn:{partition}:eks:{region}:{account_id}:*/{prefix}*", cloudfront],
             "Condition": {"StringEqualsIfExists": tags}},
            {"Effect": "Allow", "Action": [*star, *reads], "Resource": "*"},
            # A distribution, a cluster (and a domain's certificate) are created (against "*")
            # only with the tenant tag.
            {"Effect": "Allow", "Action": [*creates, *requests], "Resource": "*",
             "Condition": {"StringEquals": {"aws:RequestTag/DavDeployProject": scope.project_tag}}},
            *owned,
            {
                # Nothing outside this account and region but its roles (the allow above names
                # them), CloudFront and the custom domain's certificate and key.
                "Effect": "Deny",
                "NotAction": [*creates, *star, *exempt],
                "NotResource": [f"arn:{partition}:*:{region}:{account_id}:*",
                                f"arn:{partition}:iam::{account_id}:role/*", cloudfront],
            },
        ],
    }


def _blueprint_scope_policy(
    *, account_id: str, region: str, scope: BlueprintApplyScope
) -> dict[str, Any]:
    if scope.container:
        return _container_scope_policy(account_id=account_id, region=region, scope=scope)
    if scope.static_site:
        return _static_site_scope_policy(account_id=account_id, region=region, scope=scope)
    if scope.vm:
        return _vm_scope_policy(account_id=account_id, region=region, scope=scope)
    if scope.kubernetes:
        return _kubernetes_scope_policy(account_id=account_id, region=region, scope=scope)
    partition = _aws_partition(region)
    prefix = f"davdeploy-{scope.name_suffix}"
    function = f"arn:{partition}:lambda:{region}:{account_id}:function:{prefix}-*"
    # The role ceiling narrows this to iam:CreateServiceLinkedRole on the exact
    # API Gateway service-linked role; the short pattern fits the STS limit.
    service_linked_roles = f"arn:{partition}:iam::{account_id}:role/aws-service-role/ops.apigateway*"
    named = sorted(
        [
            f"arn:{partition}:dynamodb:{region}:{account_id}:table/{prefix}-*",
            f"arn:{partition}:iam::{account_id}:role/{prefix}-*",
            service_linked_roles,
            function,
            f"arn:{partition}:logs:{region}:{account_id}:log-group:/aws/lambda/{prefix}-*",
            f"arn:{partition}:sqs:{region}:{account_id}:{prefix}-*",
        ]
    )
    if scope.relational:
        # No DynamoDB table; the tenant's RDS names instead. The STS size limit
        # leaves room only for the broader service-linked-role pattern, which
        # the role ceiling narrows to the API Gateway and RDS roles.
        service_linked_roles = f"arn:{partition}:iam::{account_id}:role/aws-service-role/*"
        named = sorted(
            [
                f"arn:{partition}:rds:{region}:{account_id}:*:{prefix}-*",
                f"arn:{partition}:iam::{account_id}:role/{prefix}-*",
                service_linked_roles,
                function,
                f"arn:{partition}:logs:{region}:{account_id}:log-group:/aws/lambda/{prefix}-*",
                f"arn:{partition}:sqs:{region}:{account_id}:{prefix}-*",
            ]
        )
    bucket = f"arn:{partition}:s3:::davdeploy-{account_id}-{scope.name_suffix}"
    # One pattern for the bucket and its objects ("*" also matches "/...").
    # The 20-hex tenant suffix ends the name, so it names this tenant's bucket.
    bucket_and_objects = f"{bucket}*"
    mappings = f"arn:{partition}:lambda:{region}:{account_id}:event-source-mapping:*"
    apis = [
        f"arn:{partition}:apigateway:{region}::/apis",
        f"arn:{partition}:apigateway:{region}::/apis/*",
        f"arn:{partition}:apigateway:{region}::/tags/*",
    ]
    tagged_actions: str | list[str] = "apigateway:*"
    star_actions = STAR_SCOPE_ACTIONS
    exempt_star_reads = ["logs:DescribeLogGroups"]
    if scope.relational:
        # "/apis*" covers both API patterns; EC2 shares the tag-pinned statement.
        apis = [
            f"arn:{partition}:apigateway:{region}::/apis*",
            f"arn:{partition}:apigateway:{region}::/tags/*",
            f"arn:{partition}:ec2:{region}:{account_id}:*",
        ]
        tagged_actions = ["apigateway:*", "ec2:*"]
        star_actions = RELATIONAL_STAR_SCOPE_ACTIONS
        exempt_star_reads = ["ec2:Describe*", "logs:DescribeLogGroups", "rds:Describe*"]
    service_actions = ["dynamodb:*", "iam:*", "lambda:*", "logs:*", "s3:*", "sqs:*"]
    if scope.relational:
        service_actions = ["iam:*", "lambda:*", "logs:*", "rds:*", "s3:*", "sqs:*"]
    if scope.relational_table:
        # PostgreSQL and a DynamoDB table: to fit the STS limit, one pattern names the tenant's
        # regional resources (its cluster, table, function, log group and queue). The action
        # list bounds the services; the 20-hex suffix bounds the names to this tenant.
        service_actions = sorted([*service_actions, "dynamodb:*"])
        named = sorted([
            f"arn:{partition}:*:{region}:{account_id}:*{prefix}-*",
            f"arn:{partition}:iam::{account_id}:role/{prefix}-*",
            service_linked_roles,
        ])
    return {
        "Version": "2012-10-17",
        "Statement": [
            {
                # Each service's actions match only its own ARNs, so one list
                # (the tenant bucket included) grants exactly the per-service scopes.
                "Effect": "Allow",
                "Action": service_actions,
                "Resource": sorted([*named, bucket_and_objects]),
            },
            {
                # "*" admits only the mapping create, which AWS evaluates
                # against "*": the deny below blocks every other action on it,
                # and a create always carries lambda:FunctionArn.
                "Effect": "Allow",
                "Action": "lambda:*",
                "Resource": [mappings, "*"],
                "Condition": {"StringLikeIfExists": {"lambda:FunctionArn": function}},
            },
            # DescribeLogGroups and GetCallerIdentity authorize only against "*";
            # the role ceiling limits the key actions to managed-key calls via
            # DynamoDB and Lambda.
            {"Effect": "Allow", "Action": star_actions, "Resource": "*"},
            {
                "Effect": "Allow",
                "Action": tagged_actions,
                "Resource": apis,
                "Condition": {
                    "StringEqualsIfExists": {
                        "aws:RequestTag/DavDeployProject": scope.project_tag,
                        "aws:ResourceTag/DavDeployProject": scope.project_tag,
                    }
                },
            },
            # Resource policies can grant past a session policy's implicit deny.
            # Deny everything outside this account and region (and outside the
            # tenant's global IAM and S3 names); the allows above are the
            # precise tenant scope. A same-account grant would have to name
            # this run's unpredictable session ARN. (Listing every allowed ARN
            # here does not fit the 2,048-character STS limit.)
            {
                "Effect": "Deny",
                # These act only on "*". The mapping create stays bound to this
                # account, region and prefix by its lambda:FunctionArn condition;
                # the other two are read-only identity and log-group listing.
                "NotAction": sorted([
                    EVENT_SOURCE_MAPPING_CREATE, EVENT_SOURCE_MAPPING_GET,
                    *exempt_star_reads, "sts:GetCallerIdentity",
                ]),
                "NotResource": sorted(
                    [
                        f"arn:{partition}:*:{region}:{account_id}:*",
                        f"arn:{partition}:apigateway:{region}::/*",
                        f"arn:{partition}:iam::{account_id}:role/{prefix}-*",
                        service_linked_roles,
                        bucket_and_objects,
                    ]
                ),
            },
            {
                "Effect": "Deny",
                "Action": "s3:*",
                "Resource": "*",
                "Condition": {"StringNotEquals": {"aws:ResourceAccount": account_id}},
            },
        ],
    }


def _build_blueprint_apply_access_policy(
    changes: list[Any], *, account_id: str, region: str, scope: BlueprintApplyScope
) -> NovaApplyAccessPolicy:
    """Bound a vetted blueprint plan to its tenant's name prefix (ADR-015 option 1)."""
    prefix = f"davdeploy-{scope.name_suffix}"
    bucket = f"davdeploy-{account_id}-{scope.name_suffix}"
    if scope.kubernetes or any(item["type"] in {"aws_eks_cluster", "aws_lb"} for item in changes):
        return _build_single_host_apply_access_policy(
            changes, account_id=account_id, region=region, scope=scope, prefix=prefix, bucket=bucket,
            kubernetes=True)
    if scope.vm or any(item["type"] in {"aws_instance", "aws_launch_template"} for item in changes):
        return _build_single_host_apply_access_policy(
            changes, account_id=account_id, region=region, scope=scope, prefix=prefix, bucket=bucket,
            kubernetes=False)
    return _build_named_blueprint_apply_access_policy(
        changes, account_id=account_id, region=region, scope=scope, prefix=prefix, bucket=bucket)


def _container_add_ons(changes: list[Any], scope: BlueprintApplyScope, *,
                       container: bool) -> tuple[bool, bool, bool, bool, bool]:
    """The container add-ons, from the trusted scope or the plan's changes."""
    def has(predicate: Callable[[str], bool]) -> bool:
        return container and any(predicate(item["type"]) for item in changes)

    # The container + PostgreSQL blueprint: the service's own private cluster.
    database = container and scope.container_database or has(lambda kind: kind.startswith(("aws_rds_", "aws_db_")))
    # The container worker blueprint: its queue, task role and worker service.
    worker = container and scope.container_worker or has(
        lambda kind: kind in {"aws_ecs_service", "aws_ecs_task_definition", "aws_sqs_queue"})
    cache = container and scope.container_cache or has(lambda kind: kind == "aws_elasticache_serverless_cache")
    identity = container and scope.container_identity or has(lambda kind: kind in CONTAINER_IDENTITY_TYPES)
    file_storage = container and scope.container_file_storage or has(lambda kind: kind == "aws_s3_bucket")
    return database, worker, cache, identity, file_storage


def _build_named_blueprint_apply_access_policy(
    changes: list[Any], *, account_id: str, region: str, scope: BlueprintApplyScope, prefix: str, bucket: str,
) -> NovaApplyAccessPolicy:
    """The serverless, relational, container and static website blueprints."""
    relational = any(
        item["type"] in RELATIONAL_BLUEPRINT_TYPES and _MUTATING_ACTIONS.intersection(item["change"]["actions"])
        for item in changes
    )
    # The container blueprint shares only its VPC types with the relational one;
    # its ECR repository (kept until the service is gone) marks every plan of it.
    # A trusted scope's flags (from the proposal) hold even when the changes no
    # longer show the resources that mark the blueprint.
    container = scope.container or any(
        item["type"] in {"aws_ecs_express_gateway_service", "aws_ecr_repository"}
        and _MUTATING_ACTIONS.intersection(item["change"]["actions"])
        for item in changes
    )
    container_database, container_worker, container_cache, container_identity, container_file_storage = _container_add_ons(
        changes, scope, container=container)
    if (container_database or container_worker) and any(
        item["type"] in _BLUEPRINT_ONLY_TYPES - {"aws_cloudwatch_log_group", "aws_iam_role", "aws_iam_role_policy"}
        for item in changes
    ) or (container_database and any(
        # The task role and its exact grants (queue, uploads, the database secret) are the
        # container's own; no other IAM resource belongs to a container with a database.
        item["type"].startswith("aws_iam_") and item["type"] not in {"aws_iam_role", "aws_iam_role_policy"}
        for item in changes
    )):
        raise NovaApplyAccessPolicyError("saved plan mixes the relational and container blueprints")
    relational = (relational or scope.relational) and not container
    # A static website plan always changes its distribution: its comment names the site. A
    # container service's distribution (its custom domain) is the container blueprint's.
    static_site = scope.static_site or (not container and any(
        item["type"].startswith("aws_cloudfront_") and _MUTATING_ACTIONS.intersection(item["change"]["actions"])
        for item in changes
    ))
    domain_certificate = (static_site or container) and (scope.domain_certificate or any(
        item["type"] == "aws_acm_certificate" for item in changes))
    if static_site and (container or relational):
        raise NovaApplyAccessPolicyError("saved plan mixes the static website with another blueprint")
    # The table beside PostgreSQL only when the trusted proposal has one: a plan cannot add it.
    relational_table = relational and scope.relational_table
    if relational or container or static_site:
        scope = BlueprintApplyScope(name_suffix=scope.name_suffix, project_tag=scope.project_tag,
                                    relational=relational, container=container, static_site=static_site,
                                    relational_table=relational_table,
                                    container_database=container_database, container_worker=container_worker,
                                    container_cache=container_cache, container_identity=container_identity,
                                    container_file_storage=container_file_storage,
                                    domain_certificate=domain_certificate)
    supported = (
        CONTAINER_BLUEPRINT_TYPES | {"terraform_data"}
        | (RELATIONAL_BLUEPRINT_TYPES if container_database else frozenset())
        | (CONTAINER_WORKER_TYPES if container_worker else frozenset())
        | (CONTAINER_CACHE_TYPES if container_cache else frozenset())
        | (CONTAINER_IDENTITY_TYPES if container_identity else frozenset())
        | (CONTAINER_FILE_STORAGE_TYPES if container_file_storage else frozenset())
        | (DOMAIN_CERTIFICATE_TYPES | {"aws_cloudfront_distribution"} if domain_certificate else frozenset())
    ) if container else (
        (STATIC_SITE_BLUEPRINT_TYPES | {"terraform_data"}
         | (DOMAIN_CERTIFICATE_TYPES if domain_certificate else frozenset())) if static_site else (
            set(_RESOURCE_PROFILES) | _BLUEPRINT_ONLY_TYPES | {"terraform_data"}
            | (RELATIONAL_BLUEPRINT_TYPES if relational else frozenset())
        )
    )
    if relational and not relational_table and any(item["type"] == "aws_dynamodb_table" for item in changes):
        raise NovaApplyAccessPolicyError("saved plan mixes the relational and key-value blueprints")
    if (static_site or container) and not _aliases_are_certified(changes):
        raise NovaApplyAccessPolicyError("saved plan serves a hostname its own certificate does not cover")
    mutating = 0
    for item in changes:
        resource_type, actions = item["type"], item["change"]["actions"]
        if not _MUTATING_ACTIONS.intersection(actions):
            continue
        if resource_type not in supported:
            raise NovaApplyAccessPolicyError("saved plan contains an unsupported apply resource type")
        if resource_type == "aws_s3_bucket":
            _validate_s3_bucket_configuration(item["change"], actions, force_deletable=(
                f"davdeploy-{account_id}-{scope.name_suffix}" if container and container_file_storage else None))
        for field in ("before", "after"):
            values = item["change"].get(field)
            if values is None:
                continue
            if not isinstance(values, dict) or not _blueprint_change_in_scope(
                resource_type, values, prefix=prefix, bucket=bucket, project_tag=scope.project_tag
            ):
                raise NovaApplyAccessPolicyError("saved plan changes a resource outside its tenant prefix")
        mutating += 1
    if mutating == 0:
        raise NovaApplyAccessPolicyError("saved plan has no supported resource changes to apply")
    return blueprint_apply_access_policy(account_id=account_id, region=region, scope=scope)


def _build_single_host_apply_access_policy(
    changes: list[Any], *, account_id: str, region: str, scope: BlueprintApplyScope, prefix: str, bucket: str,
    kubernetes: bool,
) -> NovaApplyAccessPolicy:
    """The virtual machine or Kubernetes blueprint: only its own types, each inside the tenant's scope."""
    if scope.relational or scope.container or scope.static_site or (scope.vm if kubernetes else scope.kubernetes):
        raise NovaApplyAccessPolicyError("saved plan mixes the virtual machine or cluster with another blueprint")
    domain = scope.domain_certificate or any(item["type"] == "aws_acm_certificate" for item in changes)
    types = (KUBERNETES_BLUEPRINT_TYPES if kubernetes else VM_BLUEPRINT_TYPES) | (
        DOMAIN_CERTIFICATE_TYPES if domain else frozenset())
    if not _aliases_are_certified(changes):
        raise NovaApplyAccessPolicyError("saved plan serves a hostname its own certificate does not cover")
    mutating = 0
    for item in changes:
        resource_type, actions = item["type"], item["change"]["actions"]
        if not _MUTATING_ACTIONS.intersection(actions):
            continue
        if resource_type not in types | {"terraform_data"}:
            raise NovaApplyAccessPolicyError("saved plan contains an unsupported apply resource type")
        for field in ("before", "after"):
            values = item["change"].get(field)
            if values is None:
                continue
            if not isinstance(values, dict) or not _blueprint_change_in_scope(
                resource_type, values, prefix=prefix, bucket=bucket, project_tag=scope.project_tag
            ):
                raise NovaApplyAccessPolicyError("saved plan changes a resource outside its tenant prefix")
        mutating += 1
    if mutating == 0:
        raise NovaApplyAccessPolicyError("saved plan has no supported resource changes to apply")
    host_scope = BlueprintApplyScope(name_suffix=scope.name_suffix, project_tag=scope.project_tag,
                                     vm=not kubernetes, kubernetes=kubernetes, domain_certificate=domain)
    return blueprint_apply_access_policy(account_id=account_id, region=region, scope=host_scope)


def _aliases_are_certified(changes: list[dict[str, Any]]) -> bool:
    """A distribution's alias is only the hostname of a certificate in the same plan."""
    def values(item: dict[str, Any]) -> list[dict[str, Any]]:
        return [item["change"][field] for field in ("before", "after") if isinstance(item["change"].get(field), dict)]
    hostnames = {value.get("domain_name") for item in changes if item["type"] == "aws_acm_certificate"
                 for value in values(item)}
    return all(
        not value.get("aliases") or (value["aliases"] in ([name] for name in hostnames if isinstance(name, str)))
        for item in changes if item["type"] == "aws_cloudfront_distribution" for value in values(item)
    )


def proposal_blueprint_flags(resource_types: set[str] | frozenset[str]) -> dict[str, bool]:
    """Which blueprint scope a trusted proposal's resource types say its plans have.

    The plan runner and the control plane both start from these, so a plan whose
    changes no longer show every blueprint resource (a teardown of a partly
    deleted deployment) keeps its blueprint's scope.
    """
    container = "aws_ecs_express_gateway_service" in resource_types
    database = "aws_rds_cluster" in resource_types
    return {
        "vm": "aws_launch_template" in resource_types,
        "kubernetes": "aws_eks_cluster" in resource_types,
        "relational": database and not container,
        "relational_table": database and not container and "aws_dynamodb_table" in resource_types,
        "container": container,
        "container_database": container and database,
        "container_worker": container and "aws_ecs_service" in resource_types,
        "container_cache": container and "aws_elasticache_serverless_cache" in resource_types,
        "container_identity": container and "aws_cognito_user_pool" in resource_types,
        "container_file_storage": container and "aws_s3_bucket" in resource_types,
        "domain_certificate": "aws_acm_certificate" in resource_types
        and "aws_cloudfront_distribution" in resource_types,
    }


def blueprint_apply_access_policy(
    *, account_id: str, region: str, scope: BlueprintApplyScope
) -> NovaApplyAccessPolicy:
    """The prefix-mode session policy for a trusted tenant scope.

    It depends only on trusted inputs, so the control plane can recompute it to
    verify the policy a plan runner reports.
    """
    _validate_target(account_id, region)
    document = _blueprint_scope_policy(account_id=account_id, region=region, scope=scope)
    encoded = json.dumps(document, sort_keys=True, separators=(",", ":")).encode()
    if len(encoded) > MAX_SESSION_POLICY_BYTES:
        raise NovaApplyAccessPolicyError(
            f"apply session policy exceeds the AWS STS limit ({len(encoded)} bytes)"
        )
    return NovaApplyAccessPolicy(
        version=NOVA_APPLY_ACCESS_POLICY_VERSION,
        document=document,
        sha256=hashlib.sha256(encoded).hexdigest(),
    )


def _validated_changes(plan_document: dict[str, Any]) -> list[dict[str, Any]]:
    changes = plan_document.get("resource_changes")
    if not isinstance(changes, list):
        raise NovaApplyAccessPolicyError("saved plan resource changes are unavailable")
    managed: list[dict[str, Any]] = []
    for item in changes:
        if not isinstance(item, dict):
            raise NovaApplyAccessPolicyError("saved plan resource change is malformed")
        if item.get("mode", "managed") == "data":
            continue
        if item.get("mode", "managed") != "managed":
            raise NovaApplyAccessPolicyError("saved plan resource mode is unsupported")
        change = item.get("change")
        actions = change.get("actions") if isinstance(change, dict) else None
        if not isinstance(item.get("type"), str) or not isinstance(actions, list):
            raise NovaApplyAccessPolicyError("saved plan resource action is malformed")
        if any(action not in _VALID_PLAN_ACTIONS for action in actions):
            raise NovaApplyAccessPolicyError("saved plan contains an unknown Terraform action")
        if _MUTATING_ACTIONS.intersection(actions) and (
            len(actions) > 2
            or len(set(actions)) != len(actions)
            or set(actions) - _MUTATING_ACTIONS
            or (len(actions) == 2 and set(actions) != {"create", "delete"})
        ):
            raise NovaApplyAccessPolicyError("saved plan has an unsupported replacement action")
        managed.append(item)
    return managed


def _validate_target(account_id: object, region: object) -> None:
    if not isinstance(account_id, str) or not re.fullmatch(r"\d{12}", account_id):
        raise NovaApplyAccessPolicyError("trusted target account is invalid")
    if not isinstance(region, str) or not re.fullmatch(r"[a-z]{2}(?:-[a-z0-9]+)+-\d", region):
        raise NovaApplyAccessPolicyError("trusted target region is invalid")


def _needs_blueprint_scope(changes: list[Any]) -> bool:
    return any(
        isinstance(item, dict)
        and item.get("type") in _BLUEPRINT_ONLY_TYPES | RELATIONAL_BLUEPRINT_TYPES | CONTAINER_BLUEPRINT_TYPES
        | VM_BLUEPRINT_TYPES | KUBERNETES_BLUEPRINT_TYPES
        | {"aws_cloudfront_distribution", "aws_cloudfront_origin_access_control"}
        and _MUTATING_ACTIONS.intersection((item.get("change") or {}).get("actions") or ())
        for item in changes
    )


def build_nova_apply_access_policy(
    plan_document: dict[str, Any], *, account_id: str, region: str,
    blueprint_scope: BlueprintApplyScope | None = None,
) -> NovaApplyAccessPolicy:
    """Scope temporary credentials to exact changed resources in a saved plan.

    The policy deliberately rejects unknown resource/action mappings and plans
    that exceed AWS STS's inline session-policy size limit. A plan that needs
    blueprint-only resource types is scoped by its trusted tenant name prefix
    instead, and only when the caller supplies that trusted scope.
    """
    _validate_target(account_id, region)
    changes = plan_document.get("resource_changes")
    if not isinstance(changes, list):
        raise NovaApplyAccessPolicyError("saved plan resource changes are unavailable")
    if blueprint_scope is not None and _needs_blueprint_scope(changes):
        return _build_blueprint_apply_access_policy(
            _validated_changes(plan_document), account_id=account_id, region=region,
            scope=blueprint_scope,
        )

    scoped: dict[str, set[str]] = {}
    mutating_count = 0
    for item in changes:
        if not isinstance(item, dict):
            raise NovaApplyAccessPolicyError("saved plan resource change is malformed")
        if item.get("mode", "managed") == "data":
            continue
        if item.get("mode", "managed") != "managed":
            raise NovaApplyAccessPolicyError("saved plan resource mode is unsupported")
        resource_type = item.get("type")
        change = item.get("change")
        actions = change.get("actions") if isinstance(change, dict) else None
        if not isinstance(resource_type, str) or not isinstance(actions, list):
            raise NovaApplyAccessPolicyError("saved plan resource action is malformed")
        if any(action not in _VALID_PLAN_ACTIONS for action in actions):
            raise NovaApplyAccessPolicyError("saved plan contains an unknown Terraform action")
        if not _MUTATING_ACTIONS.intersection(actions):
            continue
        if (
            len(actions) > 2
            or len(set(actions)) != len(actions)
            or set(actions) - _MUTATING_ACTIONS
            or (len(actions) == 2 and set(actions) != {"create", "delete"})
        ):
            raise NovaApplyAccessPolicyError("saved plan has an unsupported replacement action")
        if resource_type not in _RESOURCE_PROFILES:
            raise NovaApplyAccessPolicyError("saved plan contains an unsupported apply resource type")
        if resource_type == "aws_s3_bucket":
            _validate_s3_bucket_configuration(change, actions)
        profile = _RESOURCE_PROFILES[resource_type]
        if len(actions) == 2:
            value_actions = {"before": {"delete"}, "after": {"create"}}
        else:
            value_field = "before" if "delete" in actions else "after"
            value_actions = {value_field: set(actions)}
        mapped_actions = {"create": profile[3], "update": profile[4], "delete": profile[5]}
        for value_field, terraform_actions in value_actions.items():
            values = change.get(value_field)
            if not isinstance(values, dict):
                raise NovaApplyAccessPolicyError("saved plan resource identity is unavailable")
            _, arn, _ = _resource_arn(
                resource_type, values, account_id=account_id, region=region
            )
            actions_for_arn = scoped.setdefault(arn, set())
            actions_for_arn.update(profile[2])
            for terraform_action in terraform_actions:
                actions_for_arn.update(mapped_actions[terraform_action])
        mutating_count += 1
    if mutating_count == 0 or not scoped:
        raise NovaApplyAccessPolicyError("saved plan has no supported resource changes to apply")

    statements: list[dict[str, Any]] = []
    all_resources: set[str] = set()
    resources_by_actions: dict[tuple[str, ...], list[str]] = {}
    for arn, actions in scoped.items():
        all_resources.add(arn)
        resource_group = resources_by_actions.setdefault(tuple(sorted(actions)), [])
        resource_group.append(arn)
    for actions, resources in sorted(resources_by_actions.items()):
        scoped_resources: str | list[str] = (
            resources[0] if len(resources) == 1 else sorted(resources)
        )
        statements.append(
            {
                "Effect": "Allow",
                "Action": list(actions),
                "Resource": scoped_resources,
            }
        )
    statements.append(
        {"Effect": "Allow", "Action": "sts:GetCallerIdentity", "Resource": "*"}
    )
    # Resource-policy grants directly to an assumed-role session can bypass
    # an implicit session-policy deny. Deny actions outside this plan's exact
    # action set on each planned resource, as well as all actions on resources
    # outside the plan. The fixed role ceiling is a superset across profiles
    # and cannot replace this per-plan action boundary.
    for actions, resources in sorted(resources_by_actions.items()):
        scoped_resources = resources[0] if len(resources) == 1 else sorted(resources)
        statements.append(
            {
                "Effect": "Deny",
                "NotAction": sorted({*actions, "sts:GetCallerIdentity"}),
                "Resource": scoped_resources,
            }
        )
    statements.append(
        {
            "Effect": "Deny",
            "NotAction": "sts:GetCallerIdentity",
            "NotResource": sorted(all_resources),
        }
    )
    if any(arn.startswith(f"arn:{_aws_partition(region)}:s3:::") for arn in scoped):
        statements.append(
            {
                "Effect": "Deny",
                "Action": "s3:*",
                "Resource": "*",
                "Condition": {"StringNotEquals": {"aws:ResourceAccount": account_id}},
            }
        )
    document = {"Version": "2012-10-17", "Statement": statements}
    encoded = json.dumps(document, sort_keys=True, separators=(",", ":")).encode()
    if len(encoded) > MAX_SESSION_POLICY_BYTES:
        raise NovaApplyAccessPolicyError(
            f"apply session policy exceeds the AWS STS limit ({len(encoded)} bytes)"
        )
    return NovaApplyAccessPolicy(
        version=NOVA_APPLY_ACCESS_POLICY_VERSION,
        document=document,
        sha256=hashlib.sha256(encoded).hexdigest(),
    )


_PROBE = "probe"


def _container_scope_for_policy(
    session_policy: object, *, account: str, region: str, suffix: str, tag: str,
    first_actions: list[str],
) -> BlueprintApplyScope | None:
    database = "rds:*" in first_actions
    worker = "sqs:*" in first_actions
    cache = "elasticache:*" in first_actions
    file_storage = "s3:*" in first_actions
    for identity in (False, True):
        for domain in (False, True):
            try:
                scope = BlueprintApplyScope(
                    name_suffix=suffix, project_tag=tag, container=True,
                    container_database=database, container_worker=worker, container_cache=cache,
                    container_identity=identity, container_file_storage=file_storage,
                    domain_certificate=domain,
                )
            except NovaApplyAccessPolicyError:
                continue
            if session_policy == _container_scope_policy(account_id=account, region=region, scope=scope):
                return scope
    return None


def _cache_probes(region: str, account: str, prefix: str, tags: dict[str, str], *,
                  worker: bool) -> list[tuple[str, frozenset[str], dict[str, str]]]:
    """The cache, the endpoints ElastiCache creates as the caller, its service-linked role and parameter."""
    ec2 = f"arn:aws:ec2:{region}:{account}"
    probes = [
        (f"arn:aws:elasticache:{region}:{account}:serverlesscache:{prefix}-cache",
         ELASTICACHE_SERVERLESS_ACTIONS, {}),
        (f"{ec2}:vpc-endpoint/vpce-{_PROBE}", frozenset({"ec2:CreateVpcEndpoint"}),
         {"ec2:VpceServiceName": "com.amazonaws.elasticache.serverless.us-east-1.vpce-svc-probe"}),
        (f"{ec2}:vpc-endpoint/vpce-{_PROBE}", frozenset({"ec2:CreateTags"}),
         {"ec2:CreateAction": "CreateVpcEndpoint", "aws:RequestTag/AmazonElastiCacheManaged": "true"}),
        (f"{ec2}:vpc-endpoint/vpce-{_PROBE}", frozenset({"ec2:DeleteVpcEndpoints"}),
         {"aws:ResourceTag/AmazonElastiCacheManaged": "true"}),
        *[(f"{ec2}:{kind}/{kind}-{_PROBE}", frozenset({"ec2:CreateVpcEndpoint"}), dict(tags))
          for kind in ("subnet", "security-group", "vpc")],
        (elasticache_service_linked_role_arn(account), frozenset({CREATE_SERVICE_LINKED_ROLE}),
         {"iam:AWSServiceName": ELASTICACHE_SERVICE_NAME}),
    ]
    if worker:
        probes += [(f"arn:aws:ssm:{region}:{account}:parameter/{prefix}-cache-host", CACHE_PARAMETER_ACTIONS, {}),
                   ("*", CACHE_PARAMETER_STAR_ACTIONS, {})]
    return probes


def container_simulation_targets(
    session_policy: object, *, role_arn: str
) -> list[tuple[str, frozenset[str], dict[str, str]]] | None:
    """Concrete probes for a container session, or None if it is not exactly one.

    The session is recognised only when it equals the policy recomputed from its
    own tenant suffix and tag, so a probe list never stands in for a different policy.
    """
    match = _APPLY_ROLE_ARN.fullmatch(role_arn) if isinstance(role_arn, str) else None
    statements = session_policy.get("Statement") if isinstance(session_policy, dict) else None
    if match is None or not isinstance(statements, list) or not 6 <= len(statements) <= 10:
        return None
    first = statements[0]
    ec2 = next((item for item in statements if isinstance(item, dict)
                and "ec2:*" in (item.get("Action") if isinstance(item.get("Action"), list)
                                else [item.get("Action")])), {})
    resources = first.get("Resource") if isinstance(first, dict) else None
    service = resources[0] if isinstance(resources, list) and resources else ""
    found = re.fullmatch(r"arn:aws:\*:([a-z0-9-]+):(\d{12}):\*davdeploy-([a-f0-9]{20})\*", service)
    tag = (((ec2.get("Condition") or {}).get("StringEqualsIfExists") or {}).get("aws:ResourceTag/DavDeployProject")
           if isinstance(ec2, dict) else None)
    if found is None or found[2] != match.group("account") or not isinstance(tag, str):
        return None
    region, account, suffix = found[1], found[2], found[3]
    first_actions = first.get("Action") if isinstance(first.get("Action"), list) else []
    found_scope = _container_scope_for_policy(
        session_policy, account=account, region=region, suffix=suffix, tag=tag,
        first_actions=first_actions,
    )
    if found_scope is None:
        return None
    identity, domain = found_scope.container_identity, found_scope.domain_certificate
    database = found_scope.container_database
    worker = found_scope.container_worker
    cache = found_scope.container_cache
    file_storage = found_scope.container_file_storage
    prefix = f"davdeploy-{suffix}"
    ecs = f"arn:aws:ecs:{region}:{account}"
    connection = match.group("connection")
    tags = {"aws:RequestTag/DavDeployProject": tag, "aws:ResourceTag/DavDeployProject": tag}
    targets: list[tuple[str, frozenset[str], dict[str, str]]] = [
        (f"{ecs}:service/default/{prefix}", ECS_SERVICE_ACTIONS - {"ecs:DescribeServiceDeployments",
                                                                  "ecs:DescribeServiceRevisions"}, {}),
        (f"{ecs}:service-deployment/default/{prefix}/{_PROBE}", frozenset({"ecs:DescribeServiceDeployments"}), {}),
        (f"{ecs}:service-revision/default/{prefix}/{_PROBE}", frozenset({"ecs:DescribeServiceRevisions"}), {}),
        # ECS Express names its gateway and task definition itself.
        (f"{ecs}:cluster/default", frozenset({"ecs:CreateCluster", "ecs:DescribeClusters", "ecs:TagResource"}), {}),
        (f"{ecs}:gateway/{_PROBE}/{_PROBE}", frozenset({"ecs:AssociateGatewayWithCluster", "ecs:CreateGateway"}), {}),
        (f"{ecs}:task-definition/{prefix}:1", frozenset({"ecs:RegisterTaskDefinition"}), {}),
        (f"arn:aws:ecr:{region}:{account}:repository/{prefix}-app", ECR_ACTIONS, {}),
        (f"arn:aws:logs:{region}:{account}:log-group:/aws/ecs/{prefix}", _LOGS_ACTIONS - {"logs:DescribeLogGroups"},
         {}),
        (f"arn:aws:iam::{account}:role/davdeployEcsTaskExecution-{connection}", frozenset({_IAM_PASS_ROLE}),
         {"iam:PassedToService": "ecs-tasks.amazonaws.com"}),
        (f"arn:aws:iam::{account}:role/davdeployEcsInfrastructure-{connection}", frozenset({_IAM_PASS_ROLE}),
         {"iam:PassedToService": ECS_SERVICE_NAME}),
        (ecs_service_linked_role_arn(account), frozenset({CREATE_SERVICE_LINKED_ROLE}),
         {"iam:AWSServiceName": ECS_SERVICE_NAME}),
        # No sts:GetCallerIdentity: AWS answers it for every caller, whatever a policy says, so the
        # container session does not grant it and a probe for it can only report a false gap.
        ("*", EC2_READ_ACTIONS | EC2_PUBLIC_READ_ACTIONS | {"logs:DescribeLogGroups"}, {}),
    ]
    if worker:
        boundary = workload_boundary_arn(account, connection)
        targets.extend([
            (f"arn:aws:sqs:{region}:{account}:{prefix}-jobs", frozenset(_ROLE_ACTIONS_BY_SERVICE["sqs"]), {}),
            (f"arn:aws:iam::{account}:role/{prefix}-tasks", frozenset(_IAM_ROLE_ACTIONS - {_IAM_PASS_ROLE}),
             {"iam:PermissionsBoundary": boundary}),
            (f"arn:aws:iam::{account}:role/{prefix}-tasks", frozenset({_IAM_PASS_ROLE}),
             {"iam:PassedToService": "ecs-tasks.amazonaws.com"}),
            # The web service's Express gateway passes the same task role as ECS itself.
            (f"arn:aws:iam::{account}:role/{prefix}-tasks", frozenset({_IAM_PASS_ROLE}),
             {"iam:PassedToService": ECS_SERVICE_NAME}),
            (f"{ecs}:service/default/{prefix}-worker",
             frozenset({"ecs:CreateService", "ecs:DeleteService", "ecs:DescribeServices", "ecs:UpdateService"}), {}),
            (f"{ecs}:task-definition/{prefix}-worker:1", frozenset({"ecs:RegisterTaskDefinition"}), {}),
            ("*", ECS_TASK_DEFINITION_STAR_ACTIONS, {}),
            (f"arn:aws:ec2:{region}:{account}:security-group/security-group-{_PROBE}",
             frozenset({"ec2:AuthorizeSecurityGroupEgress", "ec2:CreateSecurityGroup", "ec2:DeleteSecurityGroup",
                        "ec2:RevokeSecurityGroupEgress"}), dict(tags)),
        ])
        if database:
            targets.extend([
                (f"arn:aws:ssm:{region}:{account}:parameter/{prefix}-database-host", CACHE_PARAMETER_ACTIONS, {}),
                (f"arn:aws:ssm:{region}:{account}:parameter/{prefix}-database-secret-arn",
                 CACHE_PARAMETER_ACTIONS, {}),
                ("*", CACHE_PARAMETER_STAR_ACTIONS, {}),
            ])
    if cache:
        targets.extend(_cache_probes(region, account, prefix, tags, worker=worker))
    if identity:
        # A new pool is created with the tag; an existing pool is changed only while it has it.
        targets.append(("*", frozenset({COGNITO_CREATE_POOL}), {"aws:RequestTag/DavDeployProject": tag}))
        targets.append(("*", frozenset({COGNITO_LIST_POOLS}), {}))
        targets.append((f"arn:aws:cognito-idp:{region}:{account}:userpool/{region}_{_PROBE}",
                        COGNITO_POOL_ACTIONS, {"aws:ResourceTag/DavDeployProject": tag}))
    if file_storage:
        bucket = f"arn:aws:s3:::davdeploy-{account}-{suffix}"
        targets.extend([
            (bucket, frozenset({
                "s3:CreateBucket", "s3:DeleteBucket", "s3:GetBucketLocation", "s3:GetBucketTagging",
                "s3:GetEncryptionConfiguration", "s3:GetBucketOwnershipControls", "s3:GetBucketPolicy",
                "s3:GetBucketPublicAccessBlock", "s3:ListBucket", "s3:ListBucketVersions", "s3:PutBucketTagging",
                "s3:PutEncryptionConfiguration", "s3:PutBucketOwnershipControls", "s3:PutBucketPolicy",
                "s3:PutBucketPublicAccessBlock",
            }), {}),
            # Emptying the bucket at teardown lists and deletes its objects; it never reads them.
            (f"{bucket}/{_PROBE}", frozenset({"s3:DeleteObject", "s3:DeleteObjectVersion"}), {}),
        ])
    if domain:
        # The distribution in front of the service, by its tag, and the hostname's certificate.
        targets.extend([
            (f"arn:aws:cloudfront::{account}:distribution/{_PROBE}",
             CLOUDFRONT_DISTRIBUTION_OWNED_ACTIONS | {"cloudfront:GetDistribution", "cloudfront:GetDistributionConfig",
                                                      "cloudfront:ListTagsForResource", "cloudfront:TagResource"},
             dict(tags)),
            ("*", frozenset({"cloudfront:CreateDistribution"}), {"aws:RequestTag/DavDeployProject": tag}),
            *_certificate_probes(account, tag, tags),
        ])
    if database:
        targets.extend(_tag_bound_probes("rds", f"arn:aws:rds:{region}:{account}:*:{prefix}-*", _RDS_ACTIONS, {}))
        targets.extend(_tag_bound_probes("ec2", f"arn:aws:ec2:{region}:{account}:*",
                                         EC2_CREATE_ACTIONS | EC2_OWNED_ACTIONS | {"ec2:CreateTags"}, dict(tags)))
        targets.append((rds_service_linked_role_arn(account), frozenset({CREATE_SERVICE_LINKED_ROLE}),
                        {"iam:AWSServiceName": RDS_SERVICE_NAME}))
        targets.append(("*", frozenset(RDS_STAR_READ_ACTIONS), {}))
        targets.append((f"arn:aws:ec2:{region}:{account}:security-group/security-group-{_PROBE}",
                        frozenset({"ec2:AuthorizeSecurityGroupEgress", "ec2:AuthorizeSecurityGroupIngress"}),
                        dict(tags)))
    for kind, actions in (
        ("vpc", {"ec2:CreateVpc", "ec2:DeleteVpc", "ec2:ModifyVpcAttribute", "ec2:CreateTags",
                 "ec2:AttachInternetGateway", "ec2:CreateRouteTable", "ec2:CreateSubnet"}),
        ("subnet", {"ec2:CreateSubnet", "ec2:DeleteSubnet", "ec2:ModifySubnetAttribute", "ec2:AssociateRouteTable"}),
        ("internet-gateway", {"ec2:CreateInternetGateway", "ec2:AttachInternetGateway", "ec2:DetachInternetGateway",
                              "ec2:DeleteInternetGateway"}),
        ("route-table", {"ec2:CreateRouteTable", "ec2:CreateRoute", "ec2:DeleteRoute", "ec2:AssociateRouteTable",
                         "ec2:DisassociateRouteTable", "ec2:DeleteRouteTable"}),
    ):
        arn = f"arn:aws:ec2:{region}:{account}:{kind}/{kind}-{_PROBE}"
        # The resource a create makes has no tags yet: only the request carries them.
        creates = {action for action in actions if action == _EC2_CREATES_BY_KIND[kind]}
        targets.append((arn, frozenset(actions - creates), dict(tags)))
        targets.append((arn, frozenset(creates), {"aws:RequestTag/DavDeployProject": tag}))
    return targets


def _matching_domain(session_policy: object, build: Any, account: str, region: str, **scope: Any) -> bool | None:
    """Whether the session is exactly the scope's policy with a custom domain, without, or neither (None)."""
    for domain in (False, True):
        try:
            expected = build(account_id=account, region=region,
                             scope=BlueprintApplyScope(**scope, domain_certificate=domain))
        except NovaApplyAccessPolicyError:
            return None
        if session_policy == expected:
            return domain
    return None


def vm_simulation_targets(
    session_policy: object, *, role_arn: str
) -> list[tuple[str, frozenset[str], dict[str, Any]]] | None:
    """Concrete probes for a virtual machine session, or None if it is not exactly one."""
    match = _APPLY_ROLE_ARN.fullmatch(role_arn) if isinstance(role_arn, str) else None
    statements = session_policy.get("Statement") if isinstance(session_policy, dict) else None
    if match is None or not isinstance(statements, list) or len(statements) < 2:
        return None
    first, ec2 = statements[0], statements[1]
    resources = first.get("Resource") if isinstance(first, dict) else None
    repository = resources[0] if isinstance(resources, list) and resources else ""
    found = re.fullmatch(r"arn:aws:ecr:([a-z0-9-]+):(\d{12}):repository/davdeploy-([a-f0-9]{20})-\*", repository)
    tag = (((ec2.get("Condition") or {}).get("StringEqualsIfExists") or {}).get("aws:ResourceTag/DavDeployProject")
           if isinstance(ec2, dict) else None)
    if found is None or found[2] != match.group("account") or not isinstance(tag, str):
        return None
    region, account, suffix = found[1], found[2], found[3]
    domain = _matching_domain(session_policy, _vm_scope_policy, account, region,
                              name_suffix=suffix, project_tag=tag, vm=True)
    if domain is None:
        return None
    prefix, connection = f"davdeploy-{suffix}", match.group("connection")
    tags = {"aws:RequestTag/DavDeployProject": tag, "aws:ResourceTag/DavDeployProject": tag}
    request = {"aws:RequestTag/DavDeployProject": tag}
    owned = {"aws:ResourceTag/DavDeployProject": tag}
    ec2_arn = f"arn:aws:ec2:{region}:{account}"
    profile = vm_instance_profile_arn(account, connection)
    targets: list[tuple[str, frozenset[str], dict[str, Any]]] = [
        # EC2 encrypting the root volume with the managed EBS key, as the caller.
        (f"arn:aws:kms:{region}:{account}:key/{_PROBE_KEY}", EBS_KEY_ACTIONS,
         {"kms:ViaService": f"ec2.{region}.amazonaws.com", "kms:ResourceAliases": [EBS_MANAGED_KEY_ALIAS]}),
        (f"arn:aws:ecr:{region}:{account}:repository/{prefix}-app", ECR_ACTIONS, {}),
        (f"arn:aws:logs:{region}:{account}:log-group:/davdeploy/vm/{prefix}",
         _LOGS_ACTIONS - {"logs:DescribeLogGroups"}, {}),
        (f"{ec2_arn}:launch-template/lt-{_PROBE}", frozenset({"ec2:CreateLaunchTemplate"}), request),
        # A launch reads its template, subnet and group by their own tags; EC2 gives no
        # request tags for them (they are only for what the launch creates).
        (f"{ec2_arn}:launch-template/lt-{_PROBE}-owned",
         frozenset({"ec2:CreateLaunchTemplateVersion", "ec2:DeleteLaunchTemplate", "ec2:ModifyLaunchTemplate"}),
         dict(tags)),
        (f"{ec2_arn}:launch-template/lt-{_PROBE}-launch", frozenset({"ec2:RunInstances"}), owned),
        (f"{ec2_arn}:instance/i-{_PROBE}", frozenset({"ec2:RunInstances"}), {**request, "ec2:InstanceProfile": profile}),
        (f"{ec2_arn}:instance/i-{_PROBE}-owned", VM_EC2_OWNED_ACTIONS - {
            "ec2:CreateLaunchTemplateVersion", "ec2:DeleteLaunchTemplate", "ec2:ModifyLaunchTemplate"}, dict(tags)),
        (f"{ec2_arn}:volume/vol-{_PROBE}", frozenset({"ec2:RunInstances"}), request),
        (f"{ec2_arn}:network-interface/eni-{_PROBE}", frozenset({"ec2:RunInstances"}), request),
        (f"{ec2_arn}:subnet/subnet-{_PROBE}", frozenset({"ec2:RunInstances"}), owned),
        (f"{ec2_arn}:security-group/sg-{_PROBE}-launch", frozenset({"ec2:RunInstances"}), owned),
        (f"arn:aws:ec2:{region}::image/ami-{_PROBE}", frozenset({"ec2:RunInstances"}), {}),
        (f"arn:aws:ssm:{region}::parameter/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64",
         VM_IMAGE_PARAMETER_ACTIONS, {}),
        (f"arn:aws:ssm:{region}::parameter/aws/service/ecs/optimized-ami/amazon-linux-2023/gpu/recommended/image_id",
         VM_IMAGE_PARAMETER_ACTIONS, {}),
        (f"arn:aws:iam::{account}:role/{EC2_INSTANCE_ROLE_PREFIX}{connection}", frozenset({_IAM_PASS_ROLE}),
         {"iam:PassedToService": EC2_SERVICE_NAME}),
        (f"arn:aws:cloudfront::{account}:distribution/{_PROBE}",
         CLOUDFRONT_DISTRIBUTION_OWNED_ACTIONS | {"cloudfront:GetDistribution", "cloudfront:GetDistributionConfig",
                                                  "cloudfront:ListTagsForResource", "cloudfront:TagResource"},
         dict(tags)),
        ("*", frozenset({"cloudfront:CreateDistribution"}), request),
        ("*", EC2_READ_ACTIONS | EC2_PUBLIC_READ_ACTIONS | VM_EC2_READ_ACTIONS
         | {"logs:DescribeLogGroups", "sts:GetCallerIdentity"}, {}),
        *(_certificate_probes(account, tag, tags) if domain else []),
    ]
    return targets + _public_network_targets(ec2_arn, tag)


def _public_network_targets(ec2_arn: str, tag: str) -> list[tuple[str, frozenset[str], dict[str, Any]]]:
    """The tenant's own VPC, subnets, gateway, routes and security groups."""
    tags = {"aws:RequestTag/DavDeployProject": tag, "aws:ResourceTag/DavDeployProject": tag}
    request = {"aws:RequestTag/DavDeployProject": tag}
    targets: list[tuple[str, frozenset[str], dict[str, Any]]] = [
        (f"{ec2_arn}:security-group/sg-{_PROBE}",
         frozenset({"ec2:AuthorizeSecurityGroupEgress", "ec2:AuthorizeSecurityGroupIngress",
                    "ec2:RevokeSecurityGroupEgress", "ec2:RevokeSecurityGroupIngress", "ec2:DeleteSecurityGroup"}),
         dict(tags)),
        (f"{ec2_arn}:security-group/sg-{_PROBE}-new", frozenset({"ec2:CreateSecurityGroup"}), request),
    ]
    for kind, actions in (
        ("vpc", {"ec2:CreateVpc", "ec2:DeleteVpc", "ec2:ModifyVpcAttribute", "ec2:CreateTags",
                 "ec2:AttachInternetGateway", "ec2:CreateRouteTable", "ec2:CreateSubnet", "ec2:CreateSecurityGroup"}),
        ("subnet", {"ec2:CreateSubnet", "ec2:DeleteSubnet", "ec2:ModifySubnetAttribute", "ec2:AssociateRouteTable"}),
        ("internet-gateway", {"ec2:CreateInternetGateway", "ec2:AttachInternetGateway", "ec2:DetachInternetGateway",
                              "ec2:DeleteInternetGateway"}),
        ("route-table", {"ec2:CreateRouteTable", "ec2:CreateRoute", "ec2:DeleteRoute", "ec2:AssociateRouteTable",
                         "ec2:DisassociateRouteTable", "ec2:DeleteRouteTable"}),
    ):
        arn = f"{ec2_arn}:{kind}/{kind}-{_PROBE}"
        creates = {action for action in actions if action == _EC2_CREATES_BY_KIND[kind]}
        targets.append((arn, frozenset(actions - creates), dict(tags)))
        targets.append((arn, frozenset(creates), request))
    return targets


def kubernetes_simulation_targets(
    session_policy: object, *, role_arn: str
) -> list[tuple[str, frozenset[str], dict[str, Any]]] | None:
    """Concrete probes for a Kubernetes session, or None if it is not exactly one."""
    match = _APPLY_ROLE_ARN.fullmatch(role_arn) if isinstance(role_arn, str) else None
    statements = session_policy.get("Statement") if isinstance(session_policy, dict) else None
    if match is None or not isinstance(statements, list) or len(statements) < 2:
        return None
    first, network = statements[0], statements[1]
    resources = first.get("Resource") if isinstance(first, dict) else None
    repository = resources[0] if isinstance(resources, list) and resources else ""
    found = re.fullmatch(r"arn:aws:ecr:([a-z0-9-]+):(\d{12}):repository/davdeploy-([a-f0-9]{20})-\*", repository)
    tag = (((network.get("Condition") or {}).get("StringEqualsIfExists") or {}).get(
        "aws:ResourceTag/DavDeployProject") if isinstance(network, dict) else None)
    if found is None or found[2] != match.group("account") or not isinstance(tag, str):
        return None
    region, account, suffix = found[1], found[2], found[3]
    domain = _matching_domain(session_policy, _kubernetes_scope_policy, account, region,
                              name_suffix=suffix, project_tag=tag, kubernetes=True)
    if domain is None:
        return None
    prefix, connection = f"davdeploy-{suffix}", match.group("connection")
    tags = {"aws:RequestTag/DavDeployProject": tag, "aws:ResourceTag/DavDeployProject": tag}
    request = {"aws:RequestTag/DavDeployProject": tag}
    elb = f"arn:aws:elasticloadbalancing:{region}:{account}"
    balancer = f"{elb}:loadbalancer/app/{prefix}/{_PROBE}"
    group = f"{elb}:targetgroup/{prefix}/{_PROBE}"
    listener = f"{elb}:listener/app/{prefix}/{_PROBE}/{_PROBE}"
    targets: list[tuple[str, frozenset[str], dict[str, Any]]] = [
        (f"arn:aws:ecr:{region}:{account}:repository/{prefix}-app", ECR_ACTIONS, {}),
        ("*", frozenset({"eks:CreateCluster"}), request),
        (f"arn:aws:eks:{region}:{account}:cluster/{prefix}", EKS_OWNED_ACTIONS | EKS_READ_ACTIONS, dict(tags)),
        # Creating the cluster with its tags and its creator's admin entry, on the not-yet-tagged cluster.
        (f"arn:aws:eks:{region}:{account}:cluster/{prefix}",
         frozenset({EKS_TAG_ACTION, "eks:CreateAccessEntry"}), request),
        (f"arn:aws:eks:{region}:{account}:access-entry/{prefix}/role/{account}/{_PROBE}/{_PROBE}",
         frozenset({"eks:AssociateAccessPolicy"}), {}),
        (balancer, frozenset({"elasticloadbalancing:CreateLoadBalancer", ELB_TAG_ACTION}), request),
        (group, frozenset({"elasticloadbalancing:CreateTargetGroup", ELB_TAG_ACTION}), request),
        # A listener is created on its (tagged) balancer; tagging it carries the request tag.
        (listener, frozenset({ELB_TAG_ACTION}), request),
        (balancer, frozenset({"elasticloadbalancing:DeleteLoadBalancer", "elasticloadbalancing:ModifyLoadBalancerAttributes",
                              "elasticloadbalancing:SetSecurityGroups", "elasticloadbalancing:SetSubnets",
                              "elasticloadbalancing:RemoveTags", "elasticloadbalancing:CreateListener"}), dict(tags)),
        (group, frozenset({"elasticloadbalancing:DeleteTargetGroup", "elasticloadbalancing:ModifyTargetGroup",
                           "elasticloadbalancing:ModifyTargetGroupAttributes"}), dict(tags)),
        (listener, frozenset({"elasticloadbalancing:DeleteListener", "elasticloadbalancing:ModifyListener",
                              "elasticloadbalancing:ModifyListenerAttributes"}), dict(tags)),
        (f"arn:aws:cloudfront::{account}:distribution/{_PROBE}",
         CLOUDFRONT_DISTRIBUTION_OWNED_ACTIONS | {"cloudfront:GetDistribution", "cloudfront:GetDistributionConfig",
                                                  "cloudfront:ListTagsForResource", "cloudfront:TagResource"},
         dict(tags)),
        ("*", frozenset({"cloudfront:CreateDistribution"}), request),
        # The deploy step reads the workload's own application secrets.
        (f"arn:aws:secretsmanager:{region}:{account}:secret:{prefix}/app/{_PROBE}",
         frozenset({"secretsmanager:GetSecretValue"}), {}),
        ("*", EC2_READ_ACTIONS | EC2_PUBLIC_READ_ACTIONS | {"elasticloadbalancing:DescribeLoadBalancers",
                                                            "elasticloadbalancing:DescribeTargetGroups",
                                                            "elasticloadbalancing:DescribeListeners",
                                                            "elasticloadbalancing:DescribeTags",
                                                            "sts:GetCallerIdentity"}, {}),
        *(_certificate_probes(account, tag, tags) if domain else []),
    ]
    for role, service in ((EKS_CLUSTER_ROLE_PREFIX, EKS_SERVICE_NAME), (EKS_NODE_ROLE_PREFIX, EKS_SERVICE_NAME),
                          (EKS_NODE_ROLE_PREFIX, EC2_SERVICE_NAME)):
        targets.append((f"arn:aws:iam::{account}:role/{role}{connection}", frozenset({_IAM_PASS_ROLE}),
                        {"iam:PassedToService": service}))
    for service, linked in kubernetes_service_linked_role_arns(account).items():
        targets.append((linked, frozenset({CREATE_SERVICE_LINKED_ROLE}), {"iam:AWSServiceName": service}))
    return targets + _public_network_targets(f"arn:aws:ec2:{region}:{account}", tag)


_STATIC_SITE_BUCKET_ACTIONS = frozenset({
    "s3:CreateBucket", "s3:DeleteBucket", "s3:DeleteBucketPolicy", "s3:GetBucketOwnershipControls",
    "s3:GetBucketPolicy", "s3:GetBucketPublicAccessBlock", "s3:GetBucketTagging", "s3:GetEncryptionConfiguration",
    "s3:ListBucket", "s3:ListBucketVersions", "s3:PutBucketOwnershipControls", "s3:PutBucketPolicy",
    "s3:PutBucketPublicAccessBlock", "s3:PutBucketTagging", "s3:PutEncryptionConfiguration",
})
_STATIC_SITE_OBJECT_ACTIONS = frozenset({"s3:DeleteObject", "s3:DeleteObjectVersion", STATIC_SITE_OBJECT_WRITE})


def static_site_simulation_targets(
    session_policy: object, *, role_arn: str
) -> list[tuple[str, frozenset[str], dict[str, str]]] | None:
    """Concrete probes for a static website session, or None if it is not exactly one.

    Recognised only when it equals the policy recomputed from its own tenant suffix and tag.
    """
    match = _APPLY_ROLE_ARN.fullmatch(role_arn) if isinstance(role_arn, str) else None
    statements = session_policy.get("Statement") if isinstance(session_policy, dict) else None
    if match is None or not isinstance(statements, list) or len(statements) not in (7, 10):
        return None
    first, tagged = statements[0], statements[1]
    domain = len(statements) == 10
    bucket = first.get("Resource") if isinstance(first, dict) else None
    found = re.fullmatch(r"arn:aws:s3:::davdeploy-(\d{12})-([a-f0-9]{20})\*", bucket if isinstance(bucket, str) else "")
    tag = (((tagged.get("Condition") or {}).get("StringEqualsIfExists") or {}).get("aws:ResourceTag/DavDeployProject")
           if isinstance(tagged, dict) else None)
    if found is None or found[1] != match.group("account") or not isinstance(tag, str):
        return None
    account, suffix = found[1], found[2]
    try:
        scope = BlueprintApplyScope(name_suffix=suffix, project_tag=tag, static_site=True, domain_certificate=domain)
    except NovaApplyAccessPolicyError:
        return None
    # The policy names no region but the certificates', which is always us-east-1.
    if session_policy != _static_site_scope_policy(account_id=account, region="us-east-1", scope=scope):
        return None
    name = f"arn:aws:s3:::davdeploy-{account}-{suffix}"
    cloudfront = f"arn:aws:cloudfront::{account}"
    tags = {"aws:RequestTag/DavDeployProject": tag, "aws:ResourceTag/DavDeployProject": tag}
    return [
        (name, _STATIC_SITE_BUCKET_ACTIONS, {}),
        (f"{name}/{_PROBE}", _STATIC_SITE_OBJECT_ACTIONS, {}),
        (f"{cloudfront}:distribution/{_PROBE}",
         CLOUDFRONT_ACTIONS - {"cloudfront:CreateDistribution"} - _OAC_ACTIONS, dict(tags)),
        (f"{cloudfront}:origin-access-control/{_PROBE}", _OAC_ACTIONS - {"cloudfront:CreateOriginAccessControl"}, {}),
        ("*", frozenset({"cloudfront:CreateDistribution"}), {"aws:RequestTag/DavDeployProject": tag}),
        ("*", frozenset({"cloudfront:CreateOriginAccessControl", "sts:GetCallerIdentity"}), {}),
        *(_certificate_probes(account, tag, tags) if domain else []),
    ]


def _certificate_probes(
    account: str, tag: str, tags: dict[str, str]
) -> list[tuple[str, frozenset[str], dict[str, Any]]]:
    """One certificate ARN per context; requests and listings are evaluated against "*"."""
    certificate = f"arn:aws:acm:us-east-1:{account}:certificate/{_PROBE}"
    return [
        (certificate, ACM_CERTIFICATE_ACTIONS, dict(tags)),
        # A deleted certificate has no tags; teardown still reads it.
        (f"{certificate}-deleted", ACM_CERTIFICATE_READ_ACTIONS, {}),
        ("*", frozenset({"acm:ListCertificates", "acm:RequestCertificate"}),
         {"aws:RequestTag/DavDeployProject": tag}),
        # ACM reading its managed key, and granting CloudFront its use, while CloudFront
        # checks the certificate.
        # Its own key ARN: in us-east-1 the volume key's probe has another context.
        (f"arn:aws:kms:us-east-1:{account}:key/{_PROBE_ACM_KEY}", frozenset({"kms:CreateGrant", "kms:DescribeKey"}),
         {"kms:ViaService": "acm.us-east-1.amazonaws.com", "kms:ResourceAliases": [ACM_MANAGED_KEY_ALIAS]}),
    ]


_PROBE_KEY = "00000000-0000-4000-8000-0000000000ac"
_PROBE_ACM_KEY = "00000000-0000-4000-8000-0000000000ad"


_OAC_ACTIONS = frozenset(action for action in CLOUDFRONT_ACTIONS if "OriginAccessControl" in action)
_EC2_CREATES_BY_KIND = {
    "vpc": "ec2:CreateVpc", "subnet": "ec2:CreateSubnet", "internet-gateway": "ec2:CreateInternetGateway",
    "route-table": "ec2:CreateRouteTable",
}


_REGIONAL_TENANT_PATTERN = re.compile(r"arn:aws:\*:([a-z0-9-]+):(\d{12}):\*(davdeploy-[a-f0-9]{20})-\*")


def _expand_regional_tenant_pattern(resources: list[Any], services: set[str]) -> list[Any]:
    """The one pattern a PostgreSQL-and-table policy uses for the tenant's regional resources,
    as the per-service patterns it stands for, so each service is probed on its own ARN."""
    expanded: list[Any] = []
    for resource in resources:
        match = _REGIONAL_TENANT_PATTERN.fullmatch(resource) if isinstance(resource, str) else None
        if match is None:
            expanded.append(resource)
            continue
        region, account, prefix = match.groups()
        per_service = {
            "dynamodb": f"arn:aws:dynamodb:{region}:{account}:table/{prefix}-*",
            "lambda": f"arn:aws:lambda:{region}:{account}:function:{prefix}-*",
            "logs": f"arn:aws:logs:{region}:{account}:log-group:/aws/lambda/{prefix}-*",
            "rds": f"arn:aws:rds:{region}:{account}:*:{prefix}-*",
            "sqs": f"arn:aws:sqs:{region}:{account}:{prefix}-*",
        }
        expanded.extend(pattern for service, pattern in sorted(per_service.items()) if service in services)
    return expanded


def blueprint_simulation_targets(
    statement: dict[str, Any], *, role_arn: str
) -> list[tuple[str, frozenset[str], dict[str, str]]] | None:
    """Expand one prefix-mode allow into concrete (resource, actions, context) checks.

    Returns ``None`` when the statement is not a recognised prefix-mode allow,
    so the caller keeps its exact-scope rules. Each wildcard action expands to
    the role ceiling's concrete actions for that resource kind, and each
    tenant pattern to a probe ARN inside it.
    """
    match = _APPLY_ROLE_ARN.fullmatch(role_arn) if isinstance(role_arn, str) else None
    actions = statement.get("Action")
    resources = statement.get("Resource")
    actions = [actions] if isinstance(actions, str) else actions
    resources = [resources] if isinstance(resources, str) else resources
    if (
        match is None
        or not isinstance(actions, list)
        or not isinstance(resources, list)
        or not any(isinstance(action, str) and action.endswith(":*") for action in actions)
    ):
        return None
    if any(not isinstance(action, str) or not re.fullmatch(r"[a-z0-9-]+:\*", action) for action in actions):
        return None
    services = {action.split(":", 1)[0] for action in actions}
    resources = _expand_regional_tenant_pattern(resources, services)
    account = match.group("account")
    boundary = workload_boundary_arn(account, match.group("connection"))
    condition = statement.get("Condition") or {}
    tag_values = condition.get("StringEqualsIfExists", {}) if isinstance(condition, dict) else {}
    function_pattern = (
        condition.get("StringLikeIfExists", {}).get("lambda:FunctionArn")
        if isinstance(condition, dict) else None
    )
    kinds: list[tuple[str, str, frozenset[str]]] = [
        ("s3", r"arn:aws:s3:::davdeploy-\d{12}-[a-f0-9]{20}\*", frozenset(_ROLE_ACTIONS_BY_SERVICE["s3"])),
        ("dynamodb", r"arn:aws:dynamodb:[a-z0-9-]+:\d{12}:table/davdeploy-[a-f0-9]{20}-\*",
         frozenset(_ROLE_ACTIONS_BY_SERVICE["dynamodb"])),
        ("sqs", r"arn:aws:sqs:[a-z0-9-]+:\d{12}:davdeploy-[a-f0-9]{20}-\*",
         frozenset(_ROLE_ACTIONS_BY_SERVICE["sqs"])),
        ("iam", r"arn:aws:iam::\d{12}:role/davdeploy-[a-f0-9]{20}-\*", _IAM_ROLE_ACTIONS),
        ("lambda", r"arn:aws:lambda:[a-z0-9-]+:\d{12}:function:davdeploy-[a-f0-9]{20}-\*",
         _LAMBDA_FUNCTION_ACTIONS),
        ("lambda", r"arn:aws:lambda:[a-z0-9-]+:\d{12}:event-source-mapping:\*", _LAMBDA_EVENT_SOURCE_ACTIONS),
        # DescribeLogGroups authorizes only against log-group:* (its own statement).
        ("logs", r"arn:aws:logs:[a-z0-9-]+:\d{12}:log-group:/aws/lambda/davdeploy-[a-f0-9]{20}-\*",
         _LOGS_ACTIONS - {"logs:DescribeLogGroups"}),
        ("apigateway", r"arn:aws:apigateway:[a-z0-9-]+::/(?:apis|apis/\*|apis\*|tags/\*)", _APIGATEWAY_ACTIONS),
        ("rds", r"arn:aws:rds:[a-z0-9-]+:\d{12}:\*:davdeploy-[a-f0-9]{20}-\*", _RDS_ACTIONS),
        ("ec2", r"arn:aws:ec2:[a-z0-9-]+:\d{12}:\*", EC2_CREATE_ACTIONS | EC2_OWNED_ACTIONS | {"ec2:CreateTags"}),
    ]
    targets: list[tuple[str, frozenset[str], dict[str, str]]] = []
    for resource in resources:
        kind = next(
            (item for item in kinds if item[0] in services and isinstance(resource, str)
             and re.fullmatch(item[1], resource)),
            None,
        )
        if kind is None and "iam" in services and isinstance(resource, str) and re.fullmatch(
            r"arn:aws:iam::\d{12}:role/aws-service-role/(?:ops\.apigateway)?\*", resource
        ):
            # Probe the exact service-linked roles the ceiling allows.
            targets.append((apigateway_service_linked_role_arn(account), frozenset({CREATE_SERVICE_LINKED_ROLE}),
                            {"iam:AWSServiceName": APIGATEWAY_SERVICE_NAME}))
            if resource.endswith("/aws-service-role/*"):
                targets.append((rds_service_linked_role_arn(account), frozenset({CREATE_SERVICE_LINKED_ROLE}),
                                {"iam:AWSServiceName": RDS_SERVICE_NAME}))
            continue
        if kind is None and resource == "*" and services == {"lambda"} and isinstance(function_pattern, str):
            # The "*" entry exists only for the mapping create (see the policy builder).
            targets.append(("*", frozenset({EVENT_SOURCE_MAPPING_CREATE, EVENT_SOURCE_MAPPING_GET}),
                            {"lambda:FunctionArn": function_pattern.replace("*", _PROBE)}))
            continue
        if kind is None:
            return None
        service, _, concrete_actions = kind
        context: dict[str, str] = {}
        if service == "iam":
            context = {"iam:PermissionsBoundary": boundary, "iam:PassedToService": "lambda.amazonaws.com"}
        elif service == "lambda" and resource.endswith("event-source-mapping:*"):
            if not isinstance(function_pattern, str):
                return None
            context = {"lambda:FunctionArn": function_pattern.replace("*", _PROBE)}
        elif service in {"apigateway", "ec2"}:
            context = {key: value for key, value in tag_values.items() if isinstance(value, str)}
        elif service == "s3":
            # The bucket-and-objects pattern needs one bucket and one object probe.
            bucket = resource.removesuffix("*")
            targets.append((bucket, concrete_actions - _S3_OBJECT_ACTIONS, {"aws:ResourceAccount": account}))
            targets.append((f"{bucket}/{_PROBE}", _S3_OBJECT_ACTIONS, {"aws:ResourceAccount": account}))
            continue
        targets.extend(_tag_bound_probes(service, resource, concrete_actions, context))
    return targets


_PARENT_PROBE = "parent-probe"
_RDS_TAG_ACTIONS = frozenset({"rds:AddTagsToResource", "rds:ListTagsForResource", "rds:RemoveTagsFromResource"})
# Each RDS and EC2 action authorizes against its own resource types only.
_RDS_PROBE_KINDS = {
    "cluster": _RDS_TAG_ACTIONS | {
        "rds:CreateDBCluster", "rds:CreateDBClusterSnapshot", "rds:CreateDBInstance", "rds:DeleteDBCluster",
        "rds:DescribeDBClusters", "rds:DisableHttpEndpoint", "rds:EnableHttpEndpoint", "rds:ModifyDBCluster",
    },
    "db": _RDS_TAG_ACTIONS | {
        "rds:CreateDBInstance", "rds:DeleteDBInstance", "rds:DescribeDBInstances", "rds:ModifyDBInstance",
    },
    "subgrp": _RDS_TAG_ACTIONS | {
        "rds:CreateDBCluster", "rds:CreateDBSubnetGroup", "rds:DeleteDBSubnetGroup",
        "rds:DescribeDBSubnetGroups", "rds:ModifyDBSubnetGroup",
    },
    "cluster-snapshot": _RDS_TAG_ACTIONS | {
        "rds:CreateDBClusterSnapshot", "rds:DeleteDBCluster", "rds:DescribeDBClusterSnapshots",
    },
}
_EC2_TAG_ACTIONS = frozenset({"ec2:CreateTags", "ec2:DeleteTags"})
_EC2_PROBE_KINDS = {
    "vpc": _EC2_TAG_ACTIONS | {"ec2:CreateVpc", "ec2:DeleteVpc", "ec2:ModifyVpcAttribute"},
    "subnet": _EC2_TAG_ACTIONS | {"ec2:CreateSubnet", "ec2:DeleteSubnet", "ec2:ModifySubnetAttribute"},
    "security-group": _EC2_TAG_ACTIONS | {
        "ec2:CreateSecurityGroup", "ec2:DeleteSecurityGroup",
        "ec2:RevokeSecurityGroupEgress", "ec2:RevokeSecurityGroupIngress",
    },
}


def _tag_bound_probes(
    service: str, resource: str, actions: frozenset[str], context: dict[str, str]
) -> list[tuple[str, frozenset[str], dict[str, str]]]:
    """Probe ARNs for one tenant pattern (EC2 and API Gateway need several)."""
    if service == "ec2":
        # One tagged probe per EC2 resource kind the blueprint creates, and the
        # parent VPC of a subnet or security group, which carries no request tags.
        parent = {key: value for key, value in context.items() if not key.startswith("aws:RequestTag/")}
        return [
            *[(resource.replace("*", f"{kind}/{_PROBE}"), actions & kind_actions, context)
              for kind, kind_actions in _EC2_PROBE_KINDS.items()],
            (resource.replace("*", f"vpc/{_PARENT_PROBE}"),
             actions & {"ec2:CreateSecurityGroup", "ec2:CreateSubnet"}, parent),
        ]
    if service == "rds":
        # "...:*:davdeploy-<suffix>-*": one tenant-named probe per RDS resource type.
        return [(resource.replace(":*:", f":{kind}:", 1).removesuffix("*") + _PROBE, actions & kind_actions, context)
                for kind, kind_actions in _RDS_PROBE_KINDS.items()]
    if service == "apigateway" and resource.endswith("/apis*"):
        return [
            (resource.replace("*", ""), actions, context),
            (resource.replace("*", f"/{_PROBE}"), actions, context),
            (resource.replace("*", f"/{_PROBE}/stages"), _APIGATEWAY_TAG_ACTIONS, context),
        ]
    probes = [(resource.replace("*", _PROBE), actions, context)]
    if service == "apigateway" and resource.endswith("/apis/*"):
        probes.append((resource.replace("*", f"{_PROBE}/stages"), _APIGATEWAY_TAG_ACTIONS, context))
    return probes


def build_nova_workload_boundary_policy(account_id: str) -> dict[str, Any]:
    """Maximum access for any blueprint workload role (the ADR-015 boundary).

    Every role the apply creates must carry this boundary, so the inline
    policies Terraform writes can never exceed these runtime data actions on
    ``davdeploy-*`` resources in the customer's own account.
    """
    if not re.fullmatch(r"\d{12}", account_id or ""):
        raise NovaApplyAccessPolicyError("workload boundary account is invalid")
    return {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Action": ["logs:CreateLogStream", "logs:PutLogEvents"],
                "Resource": f"arn:aws:logs:*:{account_id}:log-group:/aws/lambda/{WORKLOAD_ROLE_PREFIX}*",
            },
            {
                "Effect": "Allow",
                "Action": "s3:ListBucket",
                "Resource": f"arn:aws:s3:::{WORKLOAD_ROLE_PREFIX}{account_id}-*",
            },
            {
                "Effect": "Allow",
                "Action": ["s3:DeleteObject", "s3:GetObject", "s3:PutObject"],
                "Resource": f"arn:aws:s3:::{WORKLOAD_ROLE_PREFIX}{account_id}-*/*",
            },
            {
                "Effect": "Allow",
                "Action": [
                    "dynamodb:DeleteItem", "dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem",
                ],
                "Resource": f"arn:aws:dynamodb:*:{account_id}:table/{WORKLOAD_ROLE_PREFIX}*",
            },
            {
                "Effect": "Allow",
                "Action": [
                    "sqs:DeleteMessage", "sqs:GetQueueAttributes", "sqs:ReceiveMessage", "sqs:SendMessage",
                ],
                "Resource": f"arn:aws:sqs:*:{account_id}:{WORKLOAD_ROLE_PREFIX}*",
            },
            {
                "Effect": "Allow",
                "Action": "polly:SynthesizeSpeech",
                "Resource": "*",
                "Condition": {"StringEquals": {
                    "aws:PrincipalTag/DavDeployRuntimeCapability": "polly-synthesize-speech",
                }},
            },
            {
                "Effect": "Allow",
                "Action": ["rds-data:BatchExecuteStatement", "rds-data:ExecuteStatement"],
                "Resource": f"arn:aws:rds:*:{account_id}:cluster:{WORKLOAD_ROLE_PREFIX}*",
            },
            {
                "Effect": "Allow",
                "Action": "secretsmanager:GetSecretValue",
                "Resource": [f"arn:aws:secretsmanager:*:{account_id}:secret:rds!cluster-*",
                             # The customer's application secrets (davdeploy.app_settings).
                             f"arn:aws:secretsmanager:*:{account_id}:{APP_SECRET_PATTERN}"],
            },
            {
                # Amazon Nova models, the catalogue in nova_model_access.
                "Effect": "Allow",
                "Action": ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
                "Resource": [
                    f"arn:aws:bedrock:*:{account_id}:inference-profile/us.amazon.nova-*",
                    "arn:aws:bedrock:*::foundation-model/amazon.nova-*",
                ],
            },
        ],
    }


NOVA_APPLY_HEALTH_POLICY_VERSION = "nova-apply-health-scope.v1"
_API_ID = re.compile(r"[a-z0-9]{10}")


# The tenant-tagged API Gateway statement: alone in the key-value session, and
# shared with the tagged EC2 network in the relational one.
_TAGGED_API_ACTIONS = ("apigateway:*", ["apigateway:*", "ec2:*"])


def blueprint_api_scope_statement(apply_session_policy: Any) -> dict[str, Any]:
    """The approved session's one tenant-tagged API Gateway statement.

    The runner and the credential broker both locate it here, so they always
    agree on which statement names the tenant's project tag.
    """
    statements = apply_session_policy.get("Statement") if isinstance(apply_session_policy, dict) else None
    matches = [
        item for item in statements or []
        if isinstance(item, dict) and item.get("Effect") == "Allow" and item.get("Action") in _TAGGED_API_ACTIONS
    ]
    if len(matches) != 1:
        raise NovaApplyAccessPolicyError("health probe scope cannot be derived from the approved apply scope")
    return matches[0]


def blueprint_health_session_policy(
    apply_session_policy: Any, *, account_id: str, api_id: str
) -> tuple[dict[str, Any], str]:
    """The gate 5 session: invoke one applied API, and read it only if it is the tenant's.

    Derived from the approved apply session policy (its API Gateway statement
    names the region and the tenant's DavDeployProject tag), so the broker and
    the runner compute the same document and digest independently.
    """
    apigateway = [blueprint_api_scope_statement(apply_session_policy)]
    if not isinstance(api_id, str) or not _API_ID.fullmatch(api_id):
        raise NovaApplyAccessPolicyError("health probe scope cannot be derived from the approved apply scope")
    condition = apigateway[0].get("Condition", {}).get("StringEqualsIfExists", {})
    project_tag = condition.get("aws:ResourceTag/DavDeployProject")
    resources = apigateway[0].get("Resource")
    regions = {
        match.group(2)
        for resource in (resources if isinstance(resources, list) else [])
        if isinstance(resource, str)
        for match in [re.fullmatch(r"arn:(aws(?:-[a-z]+)*):apigateway:([a-z0-9-]+)::/apis\*?", resource)]
        if match
    }
    if not isinstance(project_tag, str) or not project_tag or len(regions) != 1 or not re.fullmatch(r"\d{12}", account_id):
        raise NovaApplyAccessPolicyError("health probe scope cannot be derived from the approved apply scope")
    region = regions.pop()
    partition = _aws_partition(region)
    document = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Action": "execute-api:Invoke",
                "Resource": f"arn:{partition}:execute-api:{region}:{account_id}:{api_id}/*",
            },
            {
                # The broker reads the API with these credentials before issuing
                # them: only the tenant's tagged API is readable.
                "Effect": "Allow",
                "Action": "apigateway:GET",
                "Resource": f"arn:{partition}:apigateway:{region}::/apis/{api_id}",
                "Condition": {"StringEquals": {"aws:ResourceTag/DavDeployProject": project_tag}},
            },
            {"Effect": "Allow", "Action": "sts:GetCallerIdentity", "Resource": "*"},
        ],
    }
    encoded = json.dumps(document, sort_keys=True, separators=(",", ":")).encode()
    return document, hashlib.sha256(encoded).hexdigest()


# Spend alerts: the project's AWS Budget, whose alerts AWS itself emails to the customer.
# Kept off the inline policy, which is at AWS's 10,240-byte limit, and outside every
# apply session: DavDeploy uses it only from a separate session limited to these actions.
SPEND_POLICY_PREFIX = "davdeployNovaApplySpend-"
SPEND_BUDGET_ACTIONS = ("budgets:ModifyBudget", "budgets:ViewBudget")
# Operating a live service. Reads: the workload's logs, its metrics, and which target
# groups are its own. Writes: its alarms and the topic that emails them.
OPS_LOG_ACTIONS = ("logs:FilterLogEvents",)
# DescribeAlarms is evaluated against ``alarm:*`` whatever names it lists, so it is a
# resource-less read here; it returns alarm settings, never data.
OPS_METRIC_ACTIONS = ("cloudwatch:DescribeAlarms", "cloudwatch:GetMetricData")
OPS_TARGET_ACTIONS = ("elasticloadbalancing:DescribeTags", "elasticloadbalancing:DescribeTargetGroups")
OPS_ALARM_ACTIONS = ("cloudwatch:DeleteAlarms", "cloudwatch:PutMetricAlarm", "cloudwatch:TagResource")
OPS_TOPIC_ACTIONS = ("sns:CreateTopic", "sns:DeleteTopic", "sns:GetTopicAttributes", "sns:ListSubscriptionsByTopic",
                     "sns:Subscribe", "sns:TagResource", "sns:Unsubscribe")


def operations_statements(account_id: str) -> list[dict[str, Any]]:
    """The deploy role's operations allows: only DavDeploy's own log groups, alarms and topics."""
    return [
        {"Effect": "Allow", "Action": list(OPS_LOG_ACTIONS),
         "Resource": f"arn:aws:logs:*:{account_id}:log-group:/aws/*/davdeploy-*"},
        {"Effect": "Allow", "Action": [*OPS_METRIC_ACTIONS, *OPS_TARGET_ACTIONS], "Resource": "*"},
        {"Effect": "Allow", "Action": list(OPS_ALARM_ACTIONS),
         "Resource": f"arn:aws:cloudwatch:*:{account_id}:alarm:davdeploy-*"},
        {"Effect": "Allow", "Action": list(OPS_TOPIC_ACTIONS), "Resource": f"arn:aws:sns:*:{account_id}:davdeploy-*"},
    ]
SPEND_COST_TAG_ACTIONS = ("ce:ListCostAllocationTags", "ce:UpdateCostAllocationTagsStatus")


def spend_policy_arn(account_id: str, connection_id: str) -> str:
    return f"arn:aws:iam::{account_id}:policy/{SPEND_POLICY_PREFIX}{connection_id}"


def build_nova_apply_spend_policy(role_arn: str) -> dict[str, Any]:
    """Manage only DavDeploy's own project budgets, and turn on their cost allocation tag."""
    match = _APPLY_ROLE_ARN.fullmatch(role_arn) if isinstance(role_arn, str) else None
    if match is None:
        raise NovaApplyAccessPolicyError("dedicated Nova apply role ARN is invalid")
    account_id = match.group("account")
    return {
        "Version": "2012-10-17",
        "Statement": [
            {"Effect": "Allow", "Action": list(SPEND_BUDGET_ACTIONS),
             "Resource": f"arn:aws:budgets::{account_id}:budget/davdeploy-*"},
            {"Effect": "Allow", "Action": list(SPEND_COST_TAG_ACTIONS), "Resource": "*"},
            *operations_statements(account_id),
            # Like each managed ceiling, it lets the role's inspection read it back.
            {"Effect": "Allow", "Action": list(CONTAINER_POLICY_READ_ACTIONS),
             "Resource": spend_policy_arn(account_id, match.group("connection"))},
        ],
    }


# Application secrets: the customer's own values, which DavDeploy writes to Secrets
# Manager in a session limited to them, and which the Kubernetes deploy step reads.
SECRETS_POLICY_PREFIX = "davdeployNovaApplySecrets-"
APP_SECRET_PATTERN = "secret:davdeploy-*/app/*"
APP_SECRET_ACTIONS = (
    "secretsmanager:CreateSecret",
    "secretsmanager:DeleteSecret",
    "secretsmanager:DescribeSecret",
    "secretsmanager:GetSecretValue",
    "secretsmanager:PutSecretValue",
    "secretsmanager:TagResource",
)


def secrets_policy_arn(account_id: str, connection_id: str) -> str:
    return f"arn:aws:iam::{account_id}:policy/{SECRETS_POLICY_PREFIX}{connection_id}"


def build_nova_apply_secrets_policy(role_arn: str) -> dict[str, Any]:
    """Manage only DavDeploy application secrets (``davdeploy-<workload>/app/<NAME>``)."""
    match = _APPLY_ROLE_ARN.fullmatch(role_arn) if isinstance(role_arn, str) else None
    if match is None:
        raise NovaApplyAccessPolicyError("dedicated Nova apply role ARN is invalid")
    account_id = match.group("account")
    return {
        "Version": "2012-10-17",
        "Statement": [
            {"Effect": "Allow", "Action": list(APP_SECRET_ACTIONS),
             "Resource": f"arn:aws:secretsmanager:*:{account_id}:{APP_SECRET_PATTERN}"},
            {"Effect": "Allow", "Action": list(CONTAINER_POLICY_READ_ACTIONS),
             "Resource": secrets_policy_arn(account_id, match.group("connection"))},
        ],
    }



# User sign-in: the container blueprints' Cognito user pool (tagged for its tenant) and app client.
IDENTITY_POLICY_PREFIX = "davdeployNovaApplyIdentity-"


def identity_policy_arn(account_id: str, connection_id: str) -> str:
    return f"arn:aws:iam::{account_id}:policy/{IDENTITY_POLICY_PREFIX}{connection_id}"


def build_nova_apply_identity_policy(role_arn: str) -> dict[str, Any]:
    """Create user pools only with a DavDeploy tenant tag, and change them (and their clients) only while
    they carry one; the deploy session pins the tag's value."""
    match = _APPLY_ROLE_ARN.fullmatch(role_arn) if isinstance(role_arn, str) else None
    if match is None:
        raise NovaApplyAccessPolicyError("dedicated Nova apply role ARN is invalid")
    account_id = match.group("account")
    return {
        "Version": "2012-10-17",
        "Statement": [
            {"Effect": "Allow", "Action": COGNITO_CREATE_POOL, "Resource": "*",
             "Condition": {"Null": {"aws:RequestTag/DavDeployProject": "false"}}},
            # Lists pool names and IDs only: how teardown confirms a pool is gone.
            {"Effect": "Allow", "Action": COGNITO_LIST_POOLS, "Resource": "*"},
            {"Effect": "Allow", "Action": sorted(COGNITO_POOL_ACTIONS),
             "Resource": f"arn:aws:cognito-idp:*:{account_id}:userpool/*",
             "Condition": {"Null": {"aws:ResourceTag/DavDeployProject": "false"}}},
            {"Effect": "Allow", "Action": list(CONTAINER_POLICY_READ_ACTIONS),
             "Resource": identity_policy_arn(account_id, match.group("connection"))},
        ],
    }


def build_nova_apply_builds_policy(role_arn: str) -> dict[str, Any]:
    """Run customer builds in the customer's account: only this connection's two builders."""
    match = _APPLY_ROLE_ARN.fullmatch(role_arn) if isinstance(role_arn, str) else None
    if match is None:
        raise NovaApplyAccessPolicyError("dedicated Nova apply role ARN is invalid")
    account_id, connection_id = match.group("account"), match.group("connection")
    return {
        "Version": "2012-10-17",
        "Statement": [
            *build_statements(account_id, connection_id),
            {"Effect": "Allow", "Action": list(CONTAINER_POLICY_READ_ACTIONS),
             "Resource": builds_policy_arn(account_id, connection_id)},
        ],
    }
