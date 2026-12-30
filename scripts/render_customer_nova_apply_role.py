"""Render the customer Nova apply-role template from the broker's policy builders.

The broker verifies the deployed role policy against ``build_nova_apply_role_policy``
byte for byte, so the CloudFormation template is generated, never hand-edited.

    python scripts/render_customer_nova_apply_role.py > infrastructure/cloudformation/customer-nova-apply-role.yaml
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps/api/src"))

from davdeploy.nova_apply_access import (
    APPLY_ROLE_ACCESS_TAG,
    APPLY_ROLE_POLICY_NAME,
    CONTAINER_POLICY_PREFIX,
    EC2_INSTANCE_ROLE_PREFIX,
    EKS_CLUSTER_ROLE_PREFIX,
    EKS_NODE_ROLE_PREFIX,
    IDENTITY_POLICY_PREFIX,
    KUBERNETES_POLICY_PREFIX,
    SECRETS_POLICY_PREFIX,
    SPEND_POLICY_PREFIX,
    VM_POLICY_PREFIX,
    WORKLOAD_BOUNDARY_POLICY_PREFIX,
    build_nova_apply_container_policy,
    build_nova_apply_identity_policy,
    build_nova_apply_kubernetes_policy,
    build_nova_apply_role_policy,
    build_nova_apply_secrets_policy,
    build_nova_apply_spend_policy,
    build_nova_apply_vm_policy,
    build_nova_workload_boundary_policy,
)

ACCOUNT = "111122223333"
CONNECTION = "ConnectionIdToken"
SUB = "__SUB__"


def _substitute(value):
    if isinstance(value, dict):
        return {key: _substitute(child) for key, child in value.items()}
    if isinstance(value, list):
        return [_substitute(child) for child in value]
    if isinstance(value, str) and (ACCOUNT in value or CONNECTION in value):
        text = value.replace("arn:aws:", "arn:${AWS::Partition}:").replace(ACCOUNT, "${AWS::AccountId}")
        return SUB + text.replace(CONNECTION, "${ConnectionId}")
    return value


def _ecs_role(name: str, service: str, managed: str, description: str, policies: list | None = None) -> dict:
    """A role ECS assumes for the container blueprint; apply sessions may only pass it to ECS."""
    role = {
        "Type": "AWS::IAM::Role",
        "Properties": {
            "RoleName": SUB + name,
            "Description": description,
            "Tags": [
                {"Key": "ManagedBy", "Value": "davdeploy"},
                {"Key": "ConnectionId", "Value": "__REF__ConnectionId"},
            ],
            "AssumeRolePolicyDocument": {
                "Version": "2012-10-17",
                "Statement": [{
                    "Effect": "Allow",
                    "Principal": {"Service": service},
                    "Action": "sts:AssumeRole",
                    "Condition": {"StringEquals": {"aws:SourceAccount": "__REF__AWS::AccountId"}},
                }],
            },
            "ManagedPolicyArns": [SUB + "arn:${AWS::Partition}:iam::aws:policy/" + managed],
        },
    }
    if policies:
        role["Properties"]["Policies"] = policies
    return role


# The container + PostgreSQL blueprint injects its cluster's RDS-managed secret
# at task start. Only secrets RDS manages for a DavDeploy cluster are readable.
_DATABASE_SECRET_READ = [{
    "PolicyName": "davdeployDatabaseSecretRead",
    "PolicyDocument": {
        "Version": "2012-10-17",
        "Statement": [{
            "Effect": "Allow",
            "Action": "secretsmanager:GetSecretValue",
            "Resource": SUB + "arn:${AWS::Partition}:secretsmanager:*:${AWS::AccountId}:secret:rds!cluster-*",
            "Condition": {
                "StringEquals": {"secretsmanager:ResourceTag/aws:secretsmanager:owningService": "rds"},
                "StringLike": {
                    "secretsmanager:ResourceTag/aws:rds:primaryDBClusterArn":
                        SUB + "arn:${AWS::Partition}:rds:*:${AWS::AccountId}:cluster:davdeploy-*",
                },
            },
        }],
    },
}]


# The customer's application secrets (davdeploy.app_settings): ECS injects them, and
# the virtual machine's boot script reads them, at start.
_APP_SECRET_READ = {
    "PolicyName": "davdeployAppSecretRead",
    "PolicyDocument": {
        "Version": "2012-10-17",
        "Statement": [{
            "Effect": "Allow",
            "Action": "secretsmanager:GetSecretValue",
            "Resource": SUB + "arn:${AWS::Partition}:secretsmanager:*:${AWS::AccountId}:secret:davdeploy-*/app/*",
        }],
    },
}


# With a worker, the container cache add-on hands the worker its endpoint
# through a parameter ECS reads at task start.
_CACHE_HOST_READ = {
    "PolicyName": "davdeployCacheHostRead",
    "PolicyDocument": {
        "Version": "2012-10-17",
        "Statement": [{
            "Effect": "Allow",
            "Action": "ssm:GetParameters",
            "Resource": SUB + "arn:${AWS::Partition}:ssm:*:${AWS::AccountId}:parameter/davdeploy-*-cache-host",
        }],
    },
}


# A combined PostgreSQL + worker blueprint passes the endpoint and the managed
# secret ARN to its worker through two private SSM parameters. The worker then
# reads the secret under its own narrower task role.
_WORKER_DATABASE_PARAMETERS_READ = {
    "PolicyName": "davdeployWorkerDatabaseParametersRead",
    "PolicyDocument": {
        "Version": "2012-10-17",
        "Statement": [{
            "Effect": "Allow",
            "Action": "ssm:GetParameters",
            "Resource": [
                SUB + "arn:${AWS::Partition}:ssm:*:${AWS::AccountId}:parameter/davdeploy-*-database-host",
                SUB + "arn:${AWS::Partition}:ssm:*:${AWS::AccountId}:parameter/davdeploy-*-database-secret-arn",
            ],
        }],
    },
}


# The virtual machine blueprint's instance: pull DavDeploy images, write DavDeploy logs, nothing else.
_INSTANCE_ACCESS = [{
    "PolicyName": "davdeployInstanceAccess",
    "PolicyDocument": {
        "Version": "2012-10-17",
        "Statement": [
            {"Effect": "Allow", "Action": "ecr:GetAuthorizationToken", "Resource": "*"},
            {
                "Effect": "Allow",
                "Action": ["ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"],
                "Resource": SUB + "arn:${AWS::Partition}:ecr:*:${AWS::AccountId}:repository/davdeploy-*",
            },
            {
                "Effect": "Allow",
                "Action": ["logs:CreateLogStream", "logs:PutLogEvents"],
                "Resource": SUB + "arn:${AWS::Partition}:logs:*:${AWS::AccountId}:log-group:/davdeploy/vm/davdeploy-*",
            },
        ],
    },
}]


def _instance_role() -> dict:
    return {
        "Type": "AWS::IAM::Role",
        "Properties": {
            "RoleName": SUB + EC2_INSTANCE_ROLE_PREFIX + "${ConnectionId}",
            "Description": "Runs the virtual machine blueprint's image: pulls it from ECR, reads its application secrets and writes its logs.",
            "Tags": [
                {"Key": "ManagedBy", "Value": "davdeploy"},
                {"Key": "ConnectionId", "Value": "__REF__ConnectionId"},
            ],
            "AssumeRolePolicyDocument": {
                "Version": "2012-10-17",
                "Statement": [{
                    "Effect": "Allow",
                    "Principal": {"Service": "ec2.amazonaws.com"},
                    "Action": "sts:AssumeRole",
                }],
            },
            "Policies": [*_INSTANCE_ACCESS, _APP_SECRET_READ],
        },
    }


def _eks_role(prefix: str, service: str, actions: list[str], policies: list[str], description: str) -> dict:
    return {
        "Type": "AWS::IAM::Role",
        "Properties": {
            "RoleName": SUB + prefix + "${ConnectionId}",
            "Description": description,
            "Tags": [
                {"Key": "ManagedBy", "Value": "davdeploy"},
                {"Key": "ConnectionId", "Value": "__REF__ConnectionId"},
            ],
            "AssumeRolePolicyDocument": {
                "Version": "2012-10-17",
                "Statement": [{"Effect": "Allow", "Principal": {"Service": service}, "Action": actions}],
            },
            "ManagedPolicyArns": [SUB + f"arn:${{AWS::Partition}}:iam::aws:policy/{name}" for name in policies],
        },
    }


class _NoAliasDumper(yaml.SafeDumper):
    def ignore_aliases(self, data: object) -> bool:
        return True


def render() -> str:
    role_policy = build_nova_apply_role_policy(
        f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-{CONNECTION}"
    )
    template = {
        "AWSTemplateFormatVersion": "2010-09-09",
        "Description": (
            "Dedicated DavDeploy Nova apply role and the permissions boundary every "
            "workload role it creates must carry. Generated by "
            "scripts/render_customer_nova_apply_role.py; do not edit by hand."
        ),
        "Parameters": {
            "davdeployApplyBrokerRoleArn": {"Type": "String", "AllowedPattern": "arn:aws:iam::[0-9]{12}:role/.+"},
            "ExternalId": {"Type": "String", "NoEcho": True, "MinLength": 2, "MaxLength": 1224},
            "ConnectionId": {"Type": "String", "AllowedPattern": "[A-Za-z0-9-]{8,40}"},
        },
        "Resources": {
            "NovaWorkloadBoundary": {
                "Type": "AWS::IAM::ManagedPolicy",
                "Properties": {
                    "ManagedPolicyName": SUB + WORKLOAD_BOUNDARY_POLICY_PREFIX + "${ConnectionId}",
                    "Description": "Maximum access for DavDeploy blueprint workload roles.",
                    "PolicyDocument": _substitute(build_nova_workload_boundary_policy(ACCOUNT)),
                },
            },
            "NovaApplyContainerPolicy": {
                "Type": "AWS::IAM::ManagedPolicy",
                "Properties": {
                    "ManagedPolicyName": SUB + CONTAINER_POLICY_PREFIX + "${ConnectionId}",
                    "Description": "The apply role's ceiling for the container web service blueprint.",
                    "Roles": ["__REF__NovaApplyRole"],
                    "PolicyDocument": _substitute(build_nova_apply_container_policy(
                        f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-{CONNECTION}"
                    )),
                },
            },
            "NovaApplyVmPolicy": {
                "Type": "AWS::IAM::ManagedPolicy",
                "Properties": {
                    "ManagedPolicyName": SUB + VM_POLICY_PREFIX + "${ConnectionId}",
                    "Description": "The apply role's ceiling for the virtual machine blueprint.",
                    "Roles": ["__REF__NovaApplyRole"],
                    "PolicyDocument": _substitute(build_nova_apply_vm_policy(
                        f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-{CONNECTION}"
                    )),
                },
            },
            "NovaApplyKubernetesPolicy": {
                "Type": "AWS::IAM::ManagedPolicy",
                "Properties": {
                    "ManagedPolicyName": SUB + KUBERNETES_POLICY_PREFIX + "${ConnectionId}",
                    "Description": "The apply role's ceiling for the Kubernetes blueprint.",
                    "Roles": ["__REF__NovaApplyRole"],
                    "PolicyDocument": _substitute(build_nova_apply_kubernetes_policy(
                        f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-{CONNECTION}"
                    )),
                },
            },
            "NovaApplySpendPolicy": {
                "Type": "AWS::IAM::ManagedPolicy",
                "Properties": {
                    "ManagedPolicyName": SUB + SPEND_POLICY_PREFIX + "${ConnectionId}",
                    "Description": (
                        "Spend alerts: manage only DavDeploy project budgets (davdeploy-*), whose alerts "
                        "AWS emails to the customer, and turn on their cost allocation tag."
                    ),
                    "Roles": ["__REF__NovaApplyRole"],
                    "PolicyDocument": _substitute(build_nova_apply_spend_policy(
                        f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-{CONNECTION}"
                    )),
                },
            },
            "NovaApplySecretsPolicy": {
                "Type": "AWS::IAM::ManagedPolicy",
                "Properties": {
                    "ManagedPolicyName": SUB + SECRETS_POLICY_PREFIX + "${ConnectionId}",
                    "Description": (
                        "Application secrets: manage only DavDeploy application secrets "
                        "(davdeploy-*/app/*), whose values the customer sets in DavDeploy."
                    ),
                    "Roles": ["__REF__NovaApplyRole"],
                    "PolicyDocument": _substitute(build_nova_apply_secrets_policy(
                        f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-{CONNECTION}"
                    )),
                },
            },
            "NovaApplyIdentityPolicy": {
                "Type": "AWS::IAM::ManagedPolicy",
                "Properties": {
                    "ManagedPolicyName": SUB + IDENTITY_POLICY_PREFIX + "${ConnectionId}",
                    "Description": (
                        "User sign-in: Cognito user pools created with, and changed only while they "
                        "carry, a DavDeploy tenant tag."
                    ),
                    "Roles": ["__REF__NovaApplyRole"],
                    "PolicyDocument": _substitute(build_nova_apply_identity_policy(
                        f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-{CONNECTION}"
                    )),
                },
            },
            "EksClusterRole": _eks_role(
                EKS_CLUSTER_ROLE_PREFIX, "eks.amazonaws.com", ["sts:AssumeRole", "sts:TagSession"],
                ["AmazonEKSClusterPolicy", "AmazonEKSComputePolicy", "AmazonEKSBlockStoragePolicy",
                 "AmazonEKSLoadBalancingPolicy", "AmazonEKSNetworkingPolicy"],
                "Runs the Kubernetes blueprint's EKS Auto Mode cluster: its nodes, storage and load balancing.",
            ),
            "EksNodeRole": _eks_role(
                EKS_NODE_ROLE_PREFIX, "ec2.amazonaws.com", ["sts:AssumeRole"],
                ["AmazonEKSWorkerNodeMinimalPolicy", "AmazonEC2ContainerRegistryPullOnly"],
                "Runs the Kubernetes blueprint's nodes: joins the cluster and pulls images.",
            ),
            "Ec2InstanceRole": _instance_role(),
            "Ec2InstanceProfile": {
                "Type": "AWS::IAM::InstanceProfile",
                "Properties": {
                    "InstanceProfileName": SUB + EC2_INSTANCE_ROLE_PREFIX + "${ConnectionId}",
                    "Roles": ["__REF__Ec2InstanceRole"],
                },
            },
            "EcsTaskExecutionRole": _ecs_role(
                "davdeployEcsTaskExecution-${ConnectionId}", "ecs-tasks.amazonaws.com",
                "service-role/AmazonECSTaskExecutionRolePolicy",
                "Pulls images, writes logs and reads the container blueprint's database, application secrets and private parameters.",
                [*_DATABASE_SECRET_READ, _CACHE_HOST_READ, _WORKER_DATABASE_PARAMETERS_READ, _APP_SECRET_READ],
            ),
            "EcsInfrastructureRole": _ecs_role(
                "davdeployEcsInfrastructure-${ConnectionId}", "ecs.amazonaws.com",
                "service-role/AmazonECSInfrastructureRoleforExpressGatewayServices",
                "Lets ECS Express manage the container blueprint's load balancer and scaling.",
            ),
            "NovaApplyRole": {
                "Type": "AWS::IAM::Role",
                "Properties": {
                    "RoleName": SUB + "davdeployNovaApply-${ConnectionId}",
                    "Description": (
                        "Dedicated exact-plan apply role; session policy is bound to an approved "
                        "saved Terraform plan."
                    ),
                    "MaxSessionDuration": 3600,
                    "Tags": [
                        {"Key": "ManagedBy", "Value": "davdeploy"},
                        {"Key": "ConnectionId", "Value": "__REF__ConnectionId"},
                        {"Key": "Access", "Value": APPLY_ROLE_ACCESS_TAG},
                    ],
                    "AssumeRolePolicyDocument": {
                        "Version": "2012-10-17",
                        "Statement": [
                            {
                                "Effect": "Allow",
                                "Principal": {"AWS": "__REF__davdeployApplyBrokerRoleArn"},
                                "Action": "sts:AssumeRole",
                                "Condition": {"StringEquals": {"sts:ExternalId": "__REF__ExternalId"}},
                            }
                        ],
                    },
                    "Policies": [
                        {"PolicyName": APPLY_ROLE_POLICY_NAME, "PolicyDocument": _substitute(role_policy)}
                    ],
                },
            },
        },
        "Outputs": {
            "NovaApplyRoleArn": {
                "Description": (
                    "Dedicated Nova exact-plan apply role. The broker applies a plan-bound STS "
                    "session policy."
                ),
                "Value": "__GETATT__NovaApplyRole.Arn",
            },
            "NovaWorkloadBoundaryArn": {
                "Description": "Permissions boundary required on every blueprint workload role.",
                "Value": "__REF__NovaWorkloadBoundary",
            },
        },
    }
    # CloudFormation refuses YAML aliases, which PyYAML writes for any object used twice.
    text = yaml.dump(template, Dumper=_NoAliasDumper, sort_keys=False, width=200, default_flow_style=False)
    text = re.sub(r"'?__SUB__([^'\n]*)'?", lambda m: f'!Sub "{m.group(1)}"', text)
    text = re.sub(r"'?__REF__([A-Za-z:]+)'?", r"!Ref \1", text)
    return re.sub(r"'?__GETATT__([A-Za-z.]+)'?", r"!GetAtt \1", text)


if __name__ == "__main__":
    sys.stdout.write(render())
