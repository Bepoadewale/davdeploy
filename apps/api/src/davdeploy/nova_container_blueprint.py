"""The container web service blueprint: one customer image on ECS Express.

The image is built from the customer's pinned commit, verified by DavDeploy,
and pushed during apply into an ECR repository in the customer's own account,
so the running service never depends on DavDeploy's account. ECS Express
provides the HTTPS endpoint, load balancer and scaling.

The two ECS roles come from the customer's apply-role stack, never from the
plan: the plan can only pass them to ECS, not create roles with their
permissions.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from davdeploy.nova_static_site_blueprint import custom_domain_edge, custom_domain_resources
from davdeploy.regions import require_supported

CONTAINER_BLUEPRINT = "container-web-service-v1"
# The same service plus a private Aurora PostgreSQL database in its VPC.
CONTAINER_POSTGRES_BLUEPRINT = "container-postgres-v1"
# The same service plus a job queue and a background worker from the same image.
CONTAINER_WORKER_BLUEPRINT = "container-worker-queue-v1"
WORKER_CPU, WORKER_MEMORY_MB = 256, 512
QUEUE_VISIBILITY_SECONDS = 300
# Fargate CPU units and the memory sizes each allows (MiB), kept to small services.
FARGATE_SIZES = {256: (512, 1024, 2048), 512: (1024, 2048, 4096), 1024: (2048, 4096, 8192)}
DEFAULT_HEALTH_PATH = "/healthz"
_HEALTH_PATH_RE = re.compile(r"/[A-Za-z0-9._~/-]{0,127}\Z")
IMAGE_ARCHIVE_FILENAME = "customer-image.tar"
_VPC_CIDR = "10.206.0.0/16"
_SUBNETS = (("a", "10.206.0.0/24"), ("b", "10.206.1.0/24"))
# Database subnets keep the VPC's main route table: local routes only, no internet.
_DATABASE_SUBNETS = (("a", "10.206.10.0/24"), ("b", "10.206.11.0/24"))
POSTGRES_PORT = 5432
# The cache add-on: ElastiCache Serverless for Valkey in its own private subnets.
_CACHE_SUBNETS = (("a", "10.206.20.0/24"), ("b", "10.206.21.0/24"))
CACHE_PORT, CACHE_READER_PORT = 6379, 6380
CACHE_ENGINE, CACHE_ENGINE_VERSION = "valkey", "8"
# Usage limits bound the monthly cost: at most this much data and this ECPU rate.
CACHE_MAX_DATA_GB, CACHE_MAX_ECPU_PER_SECOND = 1, 1000
DATABASE_NAME = "application"
DATABASE_USER = "davdeploy"


# Revisions DavDeploy deploys as the container web service blueprint.
CPU_INFERENCE_PROFILE = "aws-cpu-inference"
CONTAINER_PROFILES = frozenset({"aws-app-runner", "aws-ecs-fargate", CPU_INFERENCE_PROFILE})
# A self-hosted CPU model's service: one vCPU, and 4 GB (or 8 GB when asked for more memory).
INFERENCE_CPU = 1024
INFERENCE_MEMORY_MB = (4096, 8192)
# AWS managed CloudFront policies: no caching, and every viewer header except Host.
CACHING_DISABLED_POLICY_ID = "4135ea2d-6df8-44a3-9df3-4b5a84be39ad"
ALL_VIEWER_EXCEPT_HOST_POLICY_ID = "b689b0a8-53d0-40ab-baf2-68738e2966ac"
# The service's own address, as CloudFront's origin: its HTTPS endpoint without the scheme.
SERVICE_ENDPOINT_OUTPUT = "ingress_paths[0].endpoint"
EDGE_CERTIFICATE_ID = "edge-certificate"



def worker_egress(*, cache: bool, database: bool = False) -> list[dict[str, Any]]:
    """HTTPS to AWS APIs and, with the cache add-on, the cache's ports inside the tenant network."""
    rule = {"ipv6_cidr_blocks": [], "prefix_list_ids": [], "security_groups": [], "self": False, "protocol": "tcp"}
    rules = [{**rule, "description": "HTTPS to AWS APIs", "from_port": 443, "to_port": 443,
              "cidr_blocks": ["0.0.0.0/0"]}]
    if cache:
        rules.append({**rule, "description": "The cache, inside the tenant network", "from_port": CACHE_PORT,
                      "to_port": CACHE_READER_PORT, "cidr_blocks": [_VPC_CIDR]})
    if database:
        rules.append({**rule, "description": "PostgreSQL inside the tenant network", "from_port": POSTGRES_PORT,
                      "to_port": POSTGRES_PORT, "cidr_blocks": [_VPC_CIDR]})
    return rules

def is_container_revision(revision_content: object) -> bool:
    summary = revision_content.get("summary") if isinstance(revision_content, dict) else None
    return isinstance(summary, dict) and summary.get("selected_profile") in CONTAINER_PROFILES


def is_cpu_inference_revision(revision_content: object) -> bool:
    summary = revision_content.get("summary") if isinstance(revision_content, dict) else None
    return isinstance(summary, dict) and summary.get("selected_profile") == CPU_INFERENCE_PROFILE


def ecs_infrastructure_role_name(connection_id: str) -> str:
    return f"davdeployEcsInfrastructure-{connection_id}"


def ecs_task_execution_role_name(connection_id: str) -> str:
    return f"davdeployEcsTaskExecution-{connection_id}"


@dataclass(frozen=True)
class ContainerImageBinding:
    """Verified facts about the customer's image, read from its own config."""

    manifest_digest: str
    container_port: int
    health_path: str = DEFAULT_HEALTH_PATH
    # The command a background worker runs from the same image, if any.
    worker_command: tuple[str, ...] | None = None
    # AWS actions the verified image may call at runtime.
    runtime_capabilities: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        from davdeploy.container_image_archive import RUNTIME_CAPABILITIES, valid_worker_command

        if self.worker_command is not None and (
            not isinstance(self.worker_command, tuple) or not valid_worker_command(self.worker_command)
        ):
            raise ValueError("container worker command is invalid")
        if (not isinstance(self.runtime_capabilities, tuple)
                or any(not isinstance(item, str) or item not in RUNTIME_CAPABILITIES
                       for item in self.runtime_capabilities)
                or len(set(self.runtime_capabilities)) != len(self.runtime_capabilities)
                or tuple(sorted(self.runtime_capabilities)) != self.runtime_capabilities):
            raise ValueError("container runtime capabilities are invalid")
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", self.manifest_digest or ""):
            raise ValueError("container image digest is invalid")
        if (not isinstance(self.container_port, int) or isinstance(self.container_port, bool)
                or not 1 <= self.container_port <= 65535):
            raise ValueError("container image port is invalid")
        if not isinstance(self.health_path, str) or not _HEALTH_PATH_RE.fullmatch(self.health_path) \
                or "//" in self.health_path or "/../" in f"{self.health_path}/":
            raise ValueError("container health path is invalid")


def task_role_name(name: str) -> str:
    """The tenant's own ECS task role; it can carry only the workload boundary's permissions."""
    return f"{name}-tasks"


def cache_name(name: str) -> str:
    return f"{name}-cache"


def cache_host_parameter_arn(account_id: str, region: str, name: str) -> str:
    """The parameter holding the cache endpoint, read by ECS into the worker at task start."""
    return f"arn:aws:ssm:{region}:{account_id}:parameter/{name}-cache-host"


def queue_name(name: str) -> str:
    return f"{name}-jobs"


def queue_url(account_id: str, region: str, name: str) -> str:
    return f"https://sqs.{region}.amazonaws.com/{account_id}/{queue_name(name)}"


def image_repository_name(name: str) -> str:
    return f"{name}-app"


def image_repository_url(account_id: str, region: str, name: str) -> str:
    return f"{account_id}.dkr.ecr.{region}.amazonaws.com/{image_repository_name(name)}"


def uploads_bucket_name(account_id: str, name: str) -> str:
    return f"davdeploy-{account_id}-{name.removeprefix('davdeploy-')}"


def _ref(resource_id: str, output_name: str, value_type: str) -> dict[str, str]:
    return {"kind": "resource_reference", "resource_id": resource_id,
            "output_name": output_name, "value_type": value_type}


def _resource(resource_id: str, kind: str, arguments: dict, *, depends_on=(), outputs=()) -> dict:
    return {
        "resource_id": resource_id, "resource_type": kind,
        "name": resource_id.replace("-", "_"), "arguments": arguments,
        "depends_on": list(depends_on), "outputs": list(outputs),
        "rationale": "Implements the selected container web service.",
    }


def _output(name: str, value_type: str) -> dict:
    return {"name": name, "value_type": value_type}


def container_resources(*, account_id: str, region: str, connection_id: str, name: str,
                        image: ContainerImageBinding, cpu: int, memory_mb: int,
                        final_snapshot: str | None = None, worker_boundary: str | None = None,
                        worker_enabled: bool = False, cache: bool = False, identity: bool = False,
                        file_storage: bool = False, settings: Any = None,
                        custom_domain: Any = None) -> list[dict]:
    """The service; with ``final_snapshot``, also its private PostgreSQL database;
    with ``worker_boundary``, also a job queue and a worker bound by that boundary;
    with ``cache``, also a private Valkey cache; with ``identity``, also a Cognito
    user pool for the app's own users, and the app's client of it; with
    ``custom_domain``, also a CloudFront distribution in front of the service and the
    hostname's certificate."""
    require_supported(region, "container")
    if memory_mb not in FARGATE_SIZES.get(cpu, ()):
        raise ValueError("container CPU and memory are not a supported Fargate size")
    vpc = _ref("service-vpc", "id", "resource_name")
    gateway = _ref("service-gateway", "id", "resource_name")
    routes = _ref("service-routes", "id", "resource_name")
    role_base = f"arn:aws:iam::{account_id}:role/"
    database = final_snapshot is not None
    container: dict = {
        # The exact digest, in the repository this plan creates; the
        # trusted push step uploads it before the service is created.
        "image": f"{image_repository_url(account_id, region, name)}@{image.manifest_digest}",
        "container_port": image.container_port,
        "aws_logs_configuration": [{"log_group": f"/aws/ecs/{name}", "log_stream_prefix": "app"}],
    }
    if database:
        container["environment"] = [
            {"name": "DATABASE_HOST", "value": _ref("records", "endpoint", "resource_name")},
            {"name": "DATABASE_PORT", "value": str(POSTGRES_PORT)},
            {"name": "DATABASE_NAME", "value": DATABASE_NAME},
            {"name": "DATABASE_USER", "value": DATABASE_USER},
        ]
        # ECS reads the RDS-managed secret at task start; the password never
        # appears in the plan, state or task definition.
        container["secret"] = [{"name": "DATABASE_SECRET",
                                "value_from": _ref("records", "master_user_secret[0].secret_arn", "secret_reference")}]
    if cache:
        # Serverless Valkey accepts only TLS connections.
        container["environment"] = [
            *container.get("environment", []),
            {"name": "REDIS_HOST", "value": _ref("cache", "endpoint[0].address", "resource_name")},
            *_cache_environment(),
        ]
    if identity:
        # Public values: the app (and its browser code) signs users in with them.
        container["environment"] = [*container.get("environment", []), *identity_environment(region)]
    if file_storage:
        container["environment"] = [*container.get("environment", []), {
            "name": "UPLOADS_BUCKET_NAME", "value": uploads_bucket_name(account_id, name),
        }]
    worker = worker_enabled
    if worker and worker_boundary is None:
        raise ValueError("the worker needs the connection's workload boundary")
    if file_storage and not identity:
        raise ValueError("private uploads require app sign-in")
    if custom_domain is not None and (worker or identity):
        # Their deploy session would exceed the size STS allows a session policy.
        raise ValueError("a custom domain is not offered with user sign-in or background jobs yet")
    if worker and not image.worker_command:
        raise ValueError("the worker blueprint needs the image's tech.davdeploy.worker-command label")
    if worker:
        container["environment"] = [*container.get("environment", []),
                                    {"name": "QUEUE_URL", "value": queue_url(account_id, region, name)}]
    # The customer's settings come last: plain values as they are, and each secret
    # by its ARN, which ECS resolves when the task starts (davdeploy.app_settings).
    variables, secrets = app_settings_entries(settings)
    if variables:
        container["environment"] = [*container.get("environment", []), *variables]
    if secrets:
        container["secret"] = [*container.get("secret", []),
                               *({"name": item["name"], "value_from": item["valueFrom"]} for item in secrets)]
    needs_task_role = worker or bool(image.runtime_capabilities) or file_storage
    task_role = ({"task_role_arn": role_base + task_role_name(name)} if needs_task_role else {})
    return [
        _resource("service-vpc", "aws_vpc", {
            "cidr_block": _VPC_CIDR, "enable_dns_support": True, "enable_dns_hostnames": True,
        }, outputs=[_output("id", "resource_name")]),
        _resource("service-gateway", "aws_internet_gateway", {"vpc_id": vpc},
                  outputs=[_output("id", "resource_name")]),
        *[_resource(f"service-subnet-{label}", "aws_subnet", {
            "vpc_id": vpc, "cidr_block": cidr, "availability_zone": f"{region}{label}",
            # ECS Express gives tasks in a public subnet a public address; the
            # subnet itself assigns none to anything else launched into it.
            "map_public_ip_on_launch": False,
        }, outputs=[_output("id", "resource_name")]) for label, cidr in _SUBNETS],
        _resource("service-routes", "aws_route_table", {"vpc_id": vpc}, outputs=[_output("id", "resource_name")]),
        _resource("service-internet-route", "aws_route", {
            "route_table_id": routes, "destination_cidr_block": "0.0.0.0/0", "gateway_id": gateway,
        }),
        *[_resource(f"service-route-{label}", "aws_route_table_association", {
            "subnet_id": _ref(f"service-subnet-{label}", "id", "resource_name"), "route_table_id": routes,
        }) for label, _cidr in _SUBNETS],
        _resource("image-repository", "aws_ecr_repository", {
            "name": image_repository_name(name), "image_tag_mutability": "IMMUTABLE",
            # Teardown removes the images DavDeploy pushed with the repository.
            "force_delete": True,
            "image_scanning_configuration": [{"scan_on_push": True}],
            "encryption_configuration": [{"encryption_type": "AES256"}],
        }, outputs=[_output("repository_url", "resource_name")]),
        _resource("service-logs", "aws_cloudwatch_log_group", {
            "name": f"/aws/ecs/{name}", "retention_in_days": 30, "log_group_class": "STANDARD",
        }),
        _resource("service", "aws_ecs_express_gateway_service", {
            "service_name": name,
            "execution_role_arn": role_base + ecs_task_execution_role_name(connection_id),
            "infrastructure_role_arn": role_base + ecs_infrastructure_role_name(connection_id),
            "cpu": str(cpu), "memory": str(memory_mb),
            "health_check_path": image.health_path, "wait_for_steady_state": True,
            **task_role,
            "primary_container": [container],
            # ECS Express makes the service's security group when none is named.
            "network_configuration": [{"security_groups": None, "subnets": [
                _ref(f"service-subnet-{label}", "id", "resource_name") for label, _cidr in _SUBNETS
            ]}],
            "scaling_target": [{"auto_scaling_metric": "AVERAGE_CPU", "auto_scaling_target_value": 70,
                                "min_task_count": 1, "max_task_count": 1}],
        }, depends_on=("image-repository", "service-logs", "service-internet-route", "service-route-a",
                       "service-route-b", *(("records", "database-writer") if database else ()),
                       *(("task-role", "task-queue-access", "jobs") if worker else ()),
                       *(("task-polly-access",) if "polly-synthesize-speech" in image.runtime_capabilities else ()),
                       *(("task-role",) if image.runtime_capabilities and not worker else ()),
                       *(("cache",) if cache else ()), *(("users", "web-client") if identity else ())),
            outputs=[_output("service_arn", "aws_arn"),
                     *([_output(SERVICE_ENDPOINT_OUTPUT, "https_host")] if custom_domain is not None else [])]),
        *(service_edge_resources(name, custom_domain) if custom_domain is not None else []),
        *(_database_resources(name, region, final_snapshot) if final_snapshot is not None else []),
        *(_database_worker_parameters(name) if worker and database else []),
        *(_cache_resources(name, region, parameter=worker) if cache else []),
        *(identity_resources(name) if identity else []),
        *(_upload_bucket_resources(account_id=account_id, name=name) if file_storage else []),
        *(_worker_resources(account_id=account_id, region=region, connection_id=connection_id, name=name,
                            image=image, environment=container.get("environment", []), boundary=worker_boundary,
                            cache=cache, database=database, file_storage=file_storage, secrets=secrets)
          if worker else []),
        *(_runtime_role_resources(account_id=account_id, name=name, boundary=worker_boundary,
                                  capabilities=image.runtime_capabilities, file_storage=file_storage)
          if (image.runtime_capabilities or file_storage) and not worker else []),
    ]


def _upload_bucket_resources(*, account_id: str, name: str) -> list[dict]:
    """Private, encrypted bucket for authenticated upload objects."""
    bucket = uploads_bucket_name(account_id, name)
    policy = json.dumps({"Version": "2012-10-17", "Statement": [{
        "Sid": "DenyInsecureTransport", "Effect": "Deny", "Principal": "*", "Action": "s3:*",
        "Resource": [f"arn:aws:s3:::{bucket}", f"arn:aws:s3:::{bucket}/*"],
        # AWS services reaching the bucket on a customer's behalf are not refused.
        "Condition": {"Bool": {"aws:SecureTransport": "false", "aws:PrincipalIsAWSService": "false"}},
    }]}, sort_keys=True, separators=(",", ":"))
    return [
        _resource("uploads", "aws_s3_bucket", {
            "bucket": bucket, "force_destroy": True, "object_lock_enabled": False,
        }, outputs=[_output("id", "resource_name"), _output("bucket", "resource_name")]),
        _resource("uploads-owner", "aws_s3_bucket_ownership_controls", {
            "bucket": _ref("uploads", "id", "resource_name"),
            "rule": [{"object_ownership": "BucketOwnerEnforced"}],
        }, depends_on=("uploads",)),
        _resource("uploads-public-access", "aws_s3_bucket_public_access_block", {
            "bucket": _ref("uploads", "id", "resource_name"), "block_public_acls": True,
            "block_public_policy": True, "ignore_public_acls": True, "restrict_public_buckets": True,
        }, depends_on=("uploads",)),
        _resource("uploads-encryption", "aws_s3_bucket_server_side_encryption_configuration", {
            "bucket": _ref("uploads", "id", "resource_name"),
            "rule": [{"apply_server_side_encryption_by_default": [{"sse_algorithm": "AES256"}]}],
        }, depends_on=("uploads",)),
        _resource("uploads-policy", "aws_s3_bucket_policy", {
            "bucket": _ref("uploads", "id", "resource_name"), "policy": policy,
        }, depends_on=("uploads",)),
    ]


def _database_worker_parameters(name: str) -> list[dict]:
    """Pass only the RDS endpoint and managed-secret ARN to the worker through SSM."""
    return [
        _resource("database-host", "aws_ssm_parameter", {
            "name": f"{name}-database-host", "type": "String", "tier": "Standard",
            "data_type": "text", "description": "The private database endpoint for the worker.",
            "value": _ref("records", "endpoint", "resource_name"),
        }),
        _resource("database-secret-arn", "aws_ssm_parameter", {
            "name": f"{name}-database-secret-arn", "type": "String", "tier": "Standard",
            "data_type": "text", "description": "The managed database secret ARN for the worker.",
            "value": _ref("records", "master_user_secret[0].secret_arn", "secret_reference"),
        }),
    ]


def service_edge_resources(name: str, domain: Any) -> list[dict]:
    """A CloudFront distribution in front of the service's own HTTPS endpoint, uncached, and
    the hostname's certificate: CloudFront's own until the hostname is validated, then its."""
    edge_domain, edge_waits = custom_domain_edge(domain, EDGE_CERTIFICATE_ID)
    rationale = "Serves the container service at the customer's own hostname."
    return [
        {**_resource("service-edge", "aws_cloudfront_distribution", {
            "enabled": True, "is_ipv6_enabled": True, "comment": f"{name} container service",
            "price_class": "PriceClass_100", "http_version": "http2and3",
            "wait_for_deployment": True, "retain_on_delete": False,
            "origin": [{
                "origin_id": "service", "domain_name": _ref("service", SERVICE_ENDPOINT_OUTPUT, "https_host"),
                "connection_attempts": 3, "connection_timeout": 10,
                # ECS Express routes by its own hostname, which CloudFront sends as the origin's.
                "custom_origin_config": [{"http_port": 80, "https_port": 443,
                                          "origin_protocol_policy": "https-only",
                                          "origin_ssl_protocols": ["TLSv1.2"],
                                          "origin_read_timeout": 60, "origin_keepalive_timeout": 5}],
            }],
            "default_cache_behavior": [{
                "target_origin_id": "service", "viewer_protocol_policy": "redirect-to-https",
                "allowed_methods": ["DELETE", "GET", "HEAD", "OPTIONS", "PATCH", "POST", "PUT"],
                "cached_methods": ["GET", "HEAD"],
                "cache_policy_id": CACHING_DISABLED_POLICY_ID,
                "origin_request_policy_id": ALL_VIEWER_EXCEPT_HOST_POLICY_ID, "compress": True,
            }],
            "restrictions": [{"geo_restriction": [{"restriction_type": "none", "locations": []}]}],
            **edge_domain,
        }, depends_on=edge_waits, outputs=[_output("id", "resource_name"), _output("domain_name", "resource_name")]),
         "rationale": rationale},
        *custom_domain_resources(domain, EDGE_CERTIFICATE_ID, rationale=rationale, provider_v6=True),
    ]


def identity_environment(region: str) -> list[dict]:
    """Where the app's users sign in: the pool, its app client and the region."""
    return [{"name": "COGNITO_USER_POOL_ID", "value": _ref("users", "id", "resource_name")},
            {"name": "COGNITO_CLIENT_ID", "value": _ref("web-client", "id", "resource_name")},
            {"name": "COGNITO_REGION", "value": region}]


def identity_resources(name: str) -> list[dict]:
    """A user pool for the app's own users (email sign-up, self-service, verified by
    email) and one public app client, with no secret, for sign-in from the app."""
    return [
        _resource("users", "aws_cognito_user_pool", {
            "name": f"{name}-users",
            "username_attributes": ["email"], "auto_verified_attributes": ["email"],
            # The Lite tier: free for the first 10,000 monthly active users.
            "user_pool_tier": "LITE", "deletion_protection": "INACTIVE", "mfa_configuration": "OFF",
            "admin_create_user_config": [{"allow_admin_create_user_only": False}],
            "account_recovery_setting": [{"recovery_mechanism": [{"name": "verified_email", "priority": 1}]}],
            "email_configuration": [{"email_sending_account": "COGNITO_DEFAULT"}],
            "password_policy": [{"minimum_length": 8, "require_lowercase": True, "require_numbers": True,
                                 "require_symbols": False, "require_uppercase": True,
                                 "temporary_password_validity_days": 7}],
        }, outputs=[_output("id", "resource_name"), _output("arn", "aws_arn")]),
        _resource("web-client", "aws_cognito_user_pool_client", {
            "name": f"{name}-web", "user_pool_id": _ref("users", "id", "resource_name"),
            "generate_secret": False,
            "explicit_auth_flows": ["ALLOW_REFRESH_TOKEN_AUTH", "ALLOW_USER_PASSWORD_AUTH", "ALLOW_USER_SRP_AUTH"],
            "prevent_user_existence_errors": "ENABLED", "enable_token_revocation": True,
            "access_token_validity": 60, "id_token_validity": 60, "refresh_token_validity": 30,
            "token_validity_units": [{"access_token": "minutes", "id_token": "minutes", "refresh_token": "days"}],
        }, depends_on=("users",), outputs=[_output("id", "resource_name")]),
    ]


def _cache_environment() -> list[dict]:
    return [{"name": "REDIS_PORT", "value": str(CACHE_PORT)}, {"name": "REDIS_TLS", "value": "true"}]


def app_settings_entries(settings: Any) -> tuple[list[dict], list[dict]]:
    """The customer's variables as ECS environment entries, and secrets as ECS secrets, by name."""
    if settings is None:
        return [], []
    return ([{"name": key, "value": value} for key, value in settings.variables],
            [{"name": item.name, "valueFrom": item.secret_arn} for item in settings.secrets])


def _cache_resources(name: str, region: str, *, parameter: bool) -> list[dict]:
    """Serverless Valkey reachable only from inside the service's VPC, over TLS."""
    vpc = _ref("service-vpc", "id", "resource_name")
    endpoint = _ref("cache", "endpoint[0].address", "resource_name")
    return [
        *[_resource(f"cache-subnet-{label}", "aws_subnet", {
            "vpc_id": vpc, "cidr_block": cidr, "availability_zone": f"{region}{label}",
            "map_public_ip_on_launch": False,
        }, outputs=[_output("id", "resource_name")]) for label, cidr in _CACHE_SUBNETS],
        _resource("cache-security", "aws_security_group", {
            "name": f"{name}-cache", "description": "Valkey reachable only from its own VPC.",
            "vpc_id": vpc,
            "ingress": [{"description": "Valkey from the service VPC", "protocol": "tcp",
                         "from_port": CACHE_PORT, "to_port": CACHE_READER_PORT, "cidr_blocks": [_VPC_CIDR],
                         "ipv6_cidr_blocks": [], "prefix_list_ids": [], "security_groups": [], "self": False}],
            "egress": [],
        }, outputs=[_output("id", "resource_name")]),
        _resource("cache", "aws_elasticache_serverless_cache", {
            "name": cache_name(name), "engine": CACHE_ENGINE, "major_engine_version": CACHE_ENGINE_VERSION,
            "description": "DavDeploy cache for the container service.",
            "subnet_ids": [_ref(f"cache-subnet-{label}", "id", "resource_name") for label, _cidr in _CACHE_SUBNETS],
            "security_group_ids": [_ref("cache-security", "id", "resource_name")],
            # A cache keeps no backups; its data can be rebuilt.
            "snapshot_retention_limit": 0,
            "cache_usage_limits": [{
                "data_storage": [{"maximum": CACHE_MAX_DATA_GB, "unit": "GB"}],
                "ecpu_per_second": [{"maximum": CACHE_MAX_ECPU_PER_SECOND}],
            }],
        }, outputs=[_output("endpoint[0].address", "resource_name")]),
        *([_resource("cache-host", "aws_ssm_parameter", {
            "name": f"{name}-cache-host", "type": "String", "tier": "Standard", "data_type": "text",
            "description": "The cache endpoint, for the worker.", "value": endpoint,
        })] if parameter else []),
    ]


def _worker_resources(*, account_id: str, region: str, connection_id: str, name: str,
                      image: ContainerImageBinding, environment: list[dict], boundary: str,
                      cache: bool = False, database: bool = False, file_storage: bool = False,
                      secrets: list[dict] | None = None) -> list[dict]:
    """A Fargate worker running the image's worker command against the tenant's job queue."""
    queue_arn = f"arn:aws:sqs:{region}:{account_id}:{queue_name(name)}"
    dead_arn = f"{queue_arn}-dlq"
    trust = json.dumps({"Version": "2012-10-17", "Statement": [{
        "Effect": "Allow", "Action": "sts:AssumeRole", "Principal": {"Service": "ecs-tasks.amazonaws.com"},
        "Condition": {"StringEquals": {"aws:SourceAccount": account_id}},
    }]}, sort_keys=True, separators=(",", ":"))
    queue_policy = json.dumps({"Version": "2012-10-17", "Statement": [{
        "Effect": "Allow", "Resource": queue_arn,
        "Action": ["sqs:DeleteMessage", "sqs:GetQueueAttributes", "sqs:ReceiveMessage", "sqs:SendMessage"],
    }]}, sort_keys=True, separators=(",", ":"))
    # References are passed through named SSM parameters because this provider
    # takes container_definitions as JSON text. Sorted for stable plans.
    constant = sorted((item for item in environment if isinstance(item.get("value"), str)), key=lambda item: item["name"])
    # Sorted by name, as the provider reports them back.
    worker_secrets = sorted([
        *([{"name": "REDIS_HOST", "valueFrom": cache_host_parameter_arn(account_id, region, name)}] if cache else []),
        *([{"name": "DATABASE_HOST", "valueFrom": f"arn:aws:ssm:{region}:{account_id}:parameter/{name}-database-host"},
           {"name": "DATABASE_SECRET_ARN", "valueFrom": f"arn:aws:ssm:{region}:{account_id}:parameter/{name}-database-secret-arn"}]
          if database else []),
        *(secrets or []),
    ], key=lambda item: item["name"])
    definition = json.dumps([{
        "name": "worker", "essential": True,
        "image": f"{image_repository_url(account_id, region, name)}@{image.manifest_digest}",
        "command": list(image.worker_command or ()),
        "environment": constant,
        # ECS reads the cache endpoint from its parameter when the task starts.
        **({"secrets": worker_secrets} if worker_secrets else {}),
        "logConfiguration": {"logDriver": "awslogs", "options": {
            "awslogs-group": f"/aws/ecs/{name}", "awslogs-region": region, "awslogs-stream-prefix": "worker"}},
    }], sort_keys=True, separators=(",", ":"))
    return [
        _resource("jobs-dead-letter", "aws_sqs_queue", {
            "name": f"{queue_name(name)}-dlq", "sqs_managed_sse_enabled": True,
            "message_retention_seconds": 1209600, "visibility_timeout_seconds": QUEUE_VISIBILITY_SECONDS,
            "redrive_allow_policy": json.dumps({"redrivePermission": "byQueue", "sourceQueueArns": [queue_arn]}),
        }),
        _resource("jobs", "aws_sqs_queue", {
            "name": queue_name(name), "sqs_managed_sse_enabled": True,
            "visibility_timeout_seconds": QUEUE_VISIBILITY_SECONDS, "message_retention_seconds": 345600,
            "redrive_policy": json.dumps({"deadLetterTargetArn": dead_arn, "maxReceiveCount": 5}),
        }, depends_on=("jobs-dead-letter",), outputs=(_output("arn", "aws_arn"),)),
        _resource("task-role", "aws_iam_role", {
            "name": task_role_name(name), "assume_role_policy": trust, "permissions_boundary": boundary,
            **({"tags": _runtime_tags(image.runtime_capabilities, file_storage)}
               if image.runtime_capabilities or file_storage else {}),
        }, outputs=[_output("name", "resource_name"), _output("arn", "aws_arn")]),
        _resource("task-queue-access", "aws_iam_role_policy", {
            "name": f"{name}-tasks-queue", "role": _ref("task-role", "name", "resource_name"), "policy": queue_policy,
        }),
        *(_polly_task_policy(name) if "polly-synthesize-speech" in image.runtime_capabilities else []),
        *(_upload_task_policy(account_id=account_id, name=name) if file_storage else []),
        *(_worker_database_secret_policy(account_id=account_id, region=region, name=name) if database else []),
        _resource("worker-security", "aws_security_group", {
            "name": f"{name}-worker", "description": "The worker reaches AWS APIs over HTTPS and accepts nothing.",
            "vpc_id": _ref("service-vpc", "id", "resource_name"), "ingress": [],
            "egress": worker_egress(cache=cache, database=database),
        }, outputs=[_output("id", "resource_name")]),
        _resource("worker-task", "aws_ecs_task_definition", {
            "family": f"{name}-worker", "cpu": str(WORKER_CPU), "memory": str(WORKER_MEMORY_MB),
            "network_mode": "awsvpc", "requires_compatibilities": ["FARGATE"],
            "execution_role_arn": f"arn:aws:iam::{account_id}:role/{ecs_task_execution_role_name(connection_id)}",
            "task_role_arn": f"arn:aws:iam::{account_id}:role/{task_role_name(name)}",
            "runtime_platform": [{"operating_system_family": "LINUX", "cpu_architecture": "X86_64"}],
            "container_definitions": definition,
        }, depends_on=("task-role", "service-logs", *(("cache-host",) if cache else ()),
                       *(("database-host", "database-secret-arn") if database else ())),
            outputs=[_output("arn", "aws_arn")]),
        _resource("worker", "aws_ecs_service", {
            "name": f"{name}-worker", "cluster": "default", "launch_type": "FARGATE",
            "task_definition": _ref("worker-task", "arn", "aws_arn"), "desired_count": 1,
            "enable_execute_command": False, "wait_for_steady_state": True,
            # Each task carries the service's ownership tags.
            "propagate_tags": "SERVICE", "enable_ecs_managed_tags": True,
            "deployment_minimum_healthy_percent": 0, "deployment_maximum_percent": 100,
            "network_configuration": [{
                "subnets": [_ref(f"service-subnet-{label}", "id", "resource_name") for label, _cidr in _SUBNETS],
                "security_groups": [_ref("worker-security", "id", "resource_name")],
                # Public subnets without NAT: the task's own address reaches SQS, ECR and logs.
                "assign_public_ip": True,
            }],
        }, depends_on=("service", "task-queue-access", "jobs", "service-internet-route",
                       "service-route-a", "service-route-b")),
    ]


def _polly_task_policy(name: str) -> list[dict]:
    policy = json.dumps({"Version": "2012-10-17", "Statement": [{
        "Effect": "Allow", "Action": "polly:SynthesizeSpeech", "Resource": "*",
    }]}, sort_keys=True, separators=(",", ":"))
    return [_resource("task-polly-access", "aws_iam_role_policy", {
        "name": f"{name}-tasks-polly", "role": _ref("task-role", "name", "resource_name"), "policy": policy,
    }, depends_on=("task-role",))]


def _runtime_tags(capabilities: tuple[str, ...], file_storage: bool) -> dict[str, str]:
    tags = {}
    if "polly-synthesize-speech" in capabilities:
        tags["DavDeployRuntimeCapability"] = "polly-synthesize-speech"
    if file_storage:
        tags["DavDeployPrivateUploads"] = "true"
    return tags


def _upload_task_policy(*, account_id: str, name: str) -> list[dict]:
    bucket = uploads_bucket_name(account_id, name)
    grant = json.dumps({"Version": "2012-10-17", "Statement": [{
        "Effect": "Allow", "Action": ["s3:DeleteObject", "s3:GetObject", "s3:PutObject"],
        "Resource": f"arn:aws:s3:::{bucket}/users/*/uploads/*",
    }]}, sort_keys=True, separators=(",", ":"))
    return [_resource("task-upload-access", "aws_iam_role_policy", {
        "name": f"{name}-tasks-uploads", "role": _ref("task-role", "name", "resource_name"),
        "policy": grant,
    }, depends_on=("task-role",))]


def _worker_database_secret_policy(*, account_id: str, region: str, name: str) -> list[dict]:
    cluster_arn = f"arn:aws:rds:{region}:{account_id}:cluster:{name}-database"
    grant = json.dumps({"Version": "2012-10-17", "Statement": [{
        "Effect": "Allow", "Action": "secretsmanager:GetSecretValue",
        # RDS names managed secrets from the generated cluster resource ID, not
        # the customer-chosen cluster identifier; the owning-cluster tag below
        # supplies the exact plan boundary.
        "Resource": f"arn:aws:secretsmanager:{region}:{account_id}:secret:rds!cluster-*",
        "Condition": {"StringEquals": {
            "aws:ResourceTag/aws:secretsmanager:owningService": "rds",
            "aws:ResourceTag/aws:rds:primaryDBClusterArn": cluster_arn,
        }},
    }]}, sort_keys=True, separators=(",", ":"))
    return [_resource("task-db-secret-access", "aws_iam_role_policy", {
        "name": f"{name}-tasks-database-secret", "role": _ref("task-role", "name", "resource_name"),
        "policy": grant,
    }, depends_on=("task-role",))]


def _runtime_role_resources(*, account_id: str, name: str, boundary: str | None,
                            capabilities: tuple[str, ...], file_storage: bool = False) -> list[dict]:
    """The web task's exact role grants, derived from verified image capabilities."""
    if boundary is None or not capabilities and not file_storage or set(capabilities) - {"polly-synthesize-speech"}:
        raise ValueError("container runtime capability is unsupported")
    trust = json.dumps({"Version": "2012-10-17", "Statement": [{
        "Effect": "Allow", "Action": "sts:AssumeRole", "Principal": {"Service": "ecs-tasks.amazonaws.com"},
        "Condition": {"StringEquals": {"aws:SourceAccount": account_id}},
    }]}, sort_keys=True, separators=(",", ":"))
    return [
        _resource("task-role", "aws_iam_role", {
            "name": task_role_name(name), "assume_role_policy": trust, "permissions_boundary": boundary,
            "tags": _runtime_tags(capabilities, file_storage),
        }, outputs=[_output("name", "resource_name"), _output("arn", "aws_arn")]),
        *(_polly_task_policy(name) if "polly-synthesize-speech" in capabilities else []),
        *(_upload_task_policy(account_id=account_id, name=name) if file_storage else []),
    ]


def _database_resources(name: str, region: str, final_snapshot: str) -> list[dict]:
    """Aurora PostgreSQL reachable only from inside the service's own VPC."""
    vpc = _ref("service-vpc", "id", "resource_name")
    subnet_group = _ref("database-subnet-group", "name", "resource_name")
    return [
        *[_resource(f"database-subnet-{label}", "aws_subnet", {
            "vpc_id": vpc, "cidr_block": cidr, "availability_zone": f"{region}{label}",
            "map_public_ip_on_launch": False,
        }, outputs=[_output("id", "resource_name")]) for label, cidr in _DATABASE_SUBNETS],
        _resource("database-security", "aws_security_group", {
            "name": f"{name}-database", "description": "Aurora PostgreSQL reachable only from its own VPC.",
            "vpc_id": vpc,
            "ingress": [{"description": "PostgreSQL from the service VPC", "protocol": "tcp",
                         "from_port": POSTGRES_PORT, "to_port": POSTGRES_PORT, "cidr_blocks": [_VPC_CIDR],
                         "ipv6_cidr_blocks": [], "prefix_list_ids": [], "security_groups": [], "self": False}],
            "egress": [],
        }, outputs=[_output("id", "resource_name")]),
        _resource("database-subnet-group", "aws_db_subnet_group", {
            "name": f"{name}-database",
            "subnet_ids": [_ref(f"database-subnet-{label}", "id", "resource_name") for label, _cidr in _DATABASE_SUBNETS],
        }, outputs=[_output("name", "resource_name")]),
        _resource("records", "aws_rds_cluster", {
            "cluster_identifier": f"{name}-database", "engine": "aurora-postgresql", "engine_version": "16.8",
            "engine_mode": "provisioned", "engine_lifecycle_support": "open-source-rds-extended-support-disabled",
            # No publicly_accessible: it applies only to Multi-AZ DB clusters, and
            # RDS refuses it for Aurora. The writer instance is the private one.
            "storage_type": "aurora", "port": POSTGRES_PORT,
            "database_name": DATABASE_NAME, "master_username": DATABASE_USER,
            "manage_master_user_password": True, "db_subnet_group_name": subnet_group,
            "vpc_security_group_ids": [_ref("database-security", "id", "resource_name")],
            "storage_encrypted": True, "backup_retention_period": 7,
            "deletion_protection": True, "skip_final_snapshot": False,
            # Named per plan run, so no teardown collides with a snapshot kept earlier.
            "final_snapshot_identifier": final_snapshot,
            "enable_http_endpoint": False,
            "serverlessv2_scaling_configuration": [{"min_capacity": 0, "max_capacity": 2, "seconds_until_auto_pause": 900}],
        }, outputs=[_output("id", "resource_name"), _output("endpoint", "resource_name"),
                    {"name": "master_user_secret[0].secret_arn", "value_type": "secret_reference", "sensitive": False}]),
        _resource("database-writer", "aws_rds_cluster_instance", {
            "identifier": f"{name}-writer", "cluster_identifier": _ref("records", "id", "resource_name"),
            "instance_class": "db.serverless", "engine": "aurora-postgresql", "publicly_accessible": False,
            "db_subnet_group_name": subnet_group, "performance_insights_enabled": False,
        }),
    ]
