"""Deterministic templates for narrowly supported Nova customer workloads.

The selection is untrusted. Account, project, revision and artifact digest must
come from the authenticated control plane, never from model output. The compiled
proposal still requires the normal plan, cost, policy and approval gates.
"""

from __future__ import annotations

import base64
import dataclasses
import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from davdeploy.app_settings import LAMBDA_SECRET_SUFFIX, AppSettingsBinding, settings_document
from davdeploy.blueprint_capabilities import CONTAINER, HOST, SERVERLESS, STATIC, capability_gap
from davdeploy.generated_deployment_contract import (
    GeneratedDeploymentProposal,
    RecoveryRequirement,
    WorkloadRequirements,
)
from davdeploy.nova_apply_access import workload_boundary_arn
from davdeploy.nova_container_blueprint import (
    CONTAINER_BLUEPRINT,
    CONTAINER_POSTGRES_BLUEPRINT,
    CONTAINER_WORKER_BLUEPRINT,
    INFERENCE_CPU,
    INFERENCE_MEMORY_MB,
    ContainerImageBinding,
    container_resources,
)
from davdeploy.nova_custom_domain import CustomDomainBinding
from davdeploy.nova_eks_blueprint import (
    EKS_BLUEPRINT,
    EKS_MAX_NODES,
    EKS_NODE_INSTANCE_TYPE,
    eks_resources,
)
from davdeploy.nova_model_access import MODEL_ID_VARIABLE, model_access_statement, model_resources
from davdeploy.nova_static_site_blueprint import (
    STATIC_SITE_BLUEPRINT,
    StaticSiteBinding,
    static_site_resources,
)
from davdeploy.nova_vm_blueprint import VM_BLUEPRINT, vm_resources
from davdeploy.regions import require_supported


class BlueprintSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    blueprint: Literal["serverless-api-data-async-v1", "serverless-api-postgres-async-v1", "container-web-service-v1",
                       "container-postgres-v1", "container-worker-queue-v1", "static-website-v1",
                       "vm-web-service-v1", "eks-web-service-v1"]
    memory_mb: Literal[128, 256, 512, 1024] = 256
    timeout_seconds: int = Field(default=30, ge=1, le=120)
    rationale: str = Field(min_length=1, max_length=500)


@dataclass(frozen=True)
class BlueprintContext:
    """Control-plane inputs whose provenance must be checked by the caller."""

    account_id: str
    region: str
    project_id: str
    revision_id: str
    context_sha256: str
    artifact_sha256: str
    requirements: WorkloadRequirements
    required_capabilities: tuple[str, ...]
    organization_id: str
    environment_id: str | None
    recovery: RecoveryRequirement = field(default_factory=RecoveryRequirement)
    # The verified connection whose apply-role stack owns the workload boundary.
    connection_id: str | None = None
    # Set only for a revision packaged as a container image.
    container_image: ContainerImageBinding | None = None
    # Set only for a revision packaged as a static website.
    static_site: StaticSiteBinding | None = None
    # The service's or static website's own hostname, and whether its validation record is published.
    custom_domain: CustomDomainBinding | None = None
    # A serverless API's Amazon Bedrock model (an inference profile id).
    model_access: str | None = None
    # The revision runs its container image on a virtual machine (aws-ec2-managed).
    virtual_machine: bool = False
    # ...on the NVIDIA GPU instance (aws-gpu-inference).
    gpu: bool = False
    # The revision runs its container image on Kubernetes (aws-eks-governed).
    kubernetes: bool = False
    # The container serves a self-hosted CPU model (aws-cpu-inference): a larger task.
    cpu_inference: bool = False
    # The plan run compiling this proposal: names what each deployment keeps
    # after teardown, so a redeploy of one revision never reuses those names.
    plan_run_id: str | None = None
    # The customer's environment variables and secret references (davdeploy.app_settings).
    app_settings: AppSettingsBinding | None = None


def blueprint_name_suffix(
    account_id: str, region: str, organization_id: str, project_id: str, environment_id: str | None
) -> str:
    """Tenant name suffix shared by the compiler and the apply scope (ADR-015)."""
    identity = json.dumps([account_id, region, organization_id, project_id, environment_id],
                          separators=(",", ":"))
    return hashlib.sha256(identity.encode()).hexdigest()[:20]


def _ref(resource_id: str, output_name: str, value_type: str) -> dict[str, str]:
    return {
        "kind": "resource_reference", "resource_id": resource_id,
        "output_name": output_name, "value_type": value_type,
    }


def _resource(resource_id: str, kind: str, arguments: dict, *, depends_on=(), outputs=()):
    return {
        "resource_id": resource_id, "resource_type": kind,
        "name": resource_id.replace("-", "_"), "arguments": arguments,
        "depends_on": list(depends_on), "outputs": list(outputs),
        "rationale": "Implements the selected serverless API and data workload.",
    }


def _output(name: str, value_type: str) -> dict:
    return {"name": name, "value_type": value_type}


def _validate_container_context(context: BlueprintContext, required: set[str]) -> None:
    """One web container, optionally with one PostgreSQL database and its
    backups, or with a job queue and a worker from the same image; any of them
    optionally with a cache."""
    if not isinstance(context.container_image, ContainerImageBinding) or capability_gap(CONTAINER, required):
        raise ValueError("workload requirements are not supported by this blueprint")
    if "jobs" in required and not context.container_image.worker_command:
        raise ValueError("a container with background jobs needs the image's worker-command label")
    if (
        "speech_synthesis" in required
        and "polly-synthesize-speech" not in context.container_image.runtime_capabilities
    ):
        raise ValueError("speech synthesis needs the verified image's polly-synthesize-speech capability")
    if "backup_recovery" in required:
        _require_recovery_objectives(context)


def validate_blueprint_context(context: BlueprintContext) -> None:
    _validate_trusted_identity(context)
    if not isinstance(context.requirements, WorkloadRequirements) or context.requirements.region != context.region:
        raise ValueError("trusted blueprint requirements do not match its region")
    if context.model_access is not None and (context.container_image is not None or context.static_site is not None):
        raise ValueError("model access is offered for serverless APIs only")
    if context.model_access is not None:
        model_resources(context.account_id, context.region, context.model_access)
    required = set(context.required_capabilities)
    if context.cpu_inference or context.gpu:
        # A self-hosted model is what the CPU and GPU inference profiles are for: "ai" is theirs.
        required.discard("ai")
    if context.static_site is not None:
        # One public site and nothing else: it has no runtime, data or jobs.
        if (not isinstance(context.static_site, StaticSiteBinding) or capability_gap(STATIC, required)
                or context.container_image is not None):
            raise ValueError("workload requirements are not supported by this blueprint")
        return
    if context.virtual_machine or context.kubernetes:
        # One web container on one instance or cluster: no managed data, jobs or cache yet.
        if not isinstance(context.container_image, ContainerImageBinding) or capability_gap(HOST, required):
            raise ValueError("workload requirements are not supported by this blueprint")
        return
    if context.container_image is not None:
        _validate_container_context(context, required)
        return
    if capability_gap(SERVERLESS, required):
        raise ValueError("workload requirements are not supported by this blueprint")
    if "backup_recovery" in required:
        _require_recovery_objectives(context)


def _validate_trusted_identity(context: BlueprintContext) -> None:
    """The account, region, tenant and digests the platform supplies."""
    if not re.fullmatch(r"[0-9]{12}", context.account_id):
        raise ValueError("trusted blueprint account is invalid")
    if (not re.fullmatch(r"[a-z]{2}(?:-[a-z0-9]+)+-[0-9]", context.region)
            or context.region.startswith(("cn-", "us-gov-", "us-iso-", "us-isob-", "eu-iso-", "eu-isoe-", "us-isof-"))):
        raise ValueError("trusted blueprint region is invalid")
    if not all(isinstance(value, str) and value for value in (
        context.organization_id, context.project_id, context.revision_id
    )):
        raise ValueError("trusted blueprint organization, project and revision are required")
    if context.environment_id is not None and (
        not isinstance(context.environment_id, str) or not context.environment_id
    ):
        raise ValueError("trusted blueprint environment is invalid")
    if not re.fullmatch(r"[a-f0-9]{64}", context.context_sha256):
        raise ValueError("trusted blueprint context digest is invalid")
    if not re.fullmatch(r"[a-f0-9]{64}", context.artifact_sha256):
        raise ValueError("trusted blueprint artifact digest is invalid")


def _require_recovery_objectives(context: BlueprintContext) -> None:
    if (
        not isinstance(context.recovery, RecoveryRequirement)
        or not context.recovery.backup_required
        or context.recovery.recovery_point_objective_minutes is None
        or context.recovery.recovery_time_objective_minutes is None
    ):
        raise ValueError("backup recovery needs explicit typed RPO and RTO objectives")


def _with_table(context: BlueprintContext) -> bool:
    """A PostgreSQL service that also asked for a key-value store gets a DynamoDB table beside it."""
    return "nosql_data" in context.required_capabilities


def serverless_table_id(relational: bool) -> str:
    """The DynamoDB table's resource ID: "records" alone, "items" beside PostgreSQL (which is "records")."""
    return "items" if relational else "records"


def _runtime_policy(context: BlueprintContext, name: str, bucket: str, relational: bool) -> str:
    queue = f"arn:aws:sqs:{context.region}:{context.account_id}:{name}-queue"
    table = f"arn:aws:dynamodb:{context.region}:{context.account_id}:table/{name}-table"
    logs = f"arn:aws:logs:{context.region}:{context.account_id}:log-group:/aws/lambda/{name}-api:*"
    sql = {"Effect": "Allow", "Action": ["rds-data:ExecuteStatement", "rds-data:BatchExecuteStatement"],
           "Resource": f"arn:aws:rds:{context.region}:{context.account_id}:cluster:{name}-database"}
    items = {"Effect": "Allow", "Action": ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem",
                                           "dynamodb:DeleteItem"], "Resource": table}
    databases = [sql, *([items] if _with_table(context) else [])] if relational else [items]
    return json.dumps({"Version": "2012-10-17", "Statement": [
        {"Effect": "Allow", "Action": ["logs:CreateLogStream", "logs:PutLogEvents"], "Resource": logs},
        {"Effect": "Allow", "Action": ["s3:ListBucket"], "Resource": f"arn:aws:s3:::{bucket}"},
        {"Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"], "Resource": f"arn:aws:s3:::{bucket}/*"},
        *databases,
        {"Effect": "Allow", "Action": ["sqs:SendMessage", "sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"], "Resource": queue},
        *([model_access_statement(context.account_id, context.region, context.model_access)]
          if context.model_access is not None else []),
        # The customer's application secrets, which the function reads itself.
        *([{"Effect": "Allow", "Action": ["secretsmanager:GetSecretValue"],
            "Resource": sorted(item.secret_arn for item in context.app_settings.secrets)}]
          if context.app_settings is not None and context.app_settings.secrets else []),
    ]}, sort_keys=True, separators=(",", ":"))


def _data_resources(context: BlueprintContext, name: str, bucket: str, timeout: int, relational: bool) -> list[dict]:
    queue_arn = f"arn:aws:sqs:{context.region}:{context.account_id}:{name}-queue"
    dead_arn = f"{queue_arn}-dlq"
    transport_policy = json.dumps({"Version": "2012-10-17", "Statement": [{
        "Effect": "Deny", "Principal": "*", "Action": "s3:*",
        "Resource": [f"arn:aws:s3:::{bucket}", f"arn:aws:s3:::{bucket}/*"],
        "Condition": {"Bool": {"aws:SecureTransport": "false", "aws:PrincipalIsAWSService": "false"}},
    }]}, sort_keys=True, separators=(",", ":"))
    return [
        _resource("uploads", "aws_s3_bucket", {"bucket": bucket, "force_destroy": False, "object_lock_enabled": False}, outputs=[_output("id", "resource_name")]),
        _resource("uploads-owner", "aws_s3_bucket_ownership_controls", {
            "bucket": _ref("uploads", "id", "resource_name"),
            "rule": [{"object_ownership": "BucketOwnerEnforced"}],
        }),
        _resource("uploads-transport", "aws_s3_bucket_policy", {
            "bucket": _ref("uploads", "id", "resource_name"), "policy": transport_policy,
        }),
        _resource("uploads-block", "aws_s3_bucket_public_access_block", {
            "bucket": _ref("uploads", "id", "resource_name"), "block_public_acls": True,
            "block_public_policy": True, "ignore_public_acls": True, "restrict_public_buckets": True,
        }),
        _resource("uploads-encryption", "aws_s3_bucket_server_side_encryption_configuration", {
            "bucket": _ref("uploads", "id", "resource_name"),
            "rule": [{"apply_server_side_encryption_by_default": [{"sse_algorithm": "AES256"}]}],
        }),
        _resource("uploads-versioning", "aws_s3_bucket_versioning", {
            "bucket": _ref("uploads", "id", "resource_name"),
            "versioning_configuration": [{"status": "Enabled"}],
        }),
        *([] if relational and not _with_table(context) else [_resource(serverless_table_id(relational), "aws_dynamodb_table", {
            "name": f"{name}-table", "billing_mode": "PAY_PER_REQUEST", "hash_key": "id",
            "attribute": [{"name": "id", "type": "S"}],
            # Plan policy requires each of these to be explicit and known.
            "point_in_time_recovery": [{"enabled": True, "recovery_period_in_days": 35}],
            "server_side_encryption": [{"enabled": True}],
            "deletion_protection_enabled": True,
            "stream_enabled": False,
            "table_class": "STANDARD",
        })]),
        _resource("dead-letter", "aws_sqs_queue", {
            "name": f"{name}-queue-dlq", "sqs_managed_sse_enabled": True,
            "message_retention_seconds": 1209600, "visibility_timeout_seconds": 30,
            "redrive_allow_policy": json.dumps({"redrivePermission": "byQueue", "sourceQueueArns": [queue_arn]}),
        }),
        _resource("queue", "aws_sqs_queue", {
            "name": f"{name}-queue", "sqs_managed_sse_enabled": True,
            "visibility_timeout_seconds": timeout * 6, "message_retention_seconds": 345600,
            "redrive_policy": json.dumps({"deadLetterTargetArn": dead_arn, "maxReceiveCount": 5}),
        }, depends_on=("dead-letter",), outputs=(_output("arn", "aws_arn"),)),
    ]


def _compute_resources(context: BlueprintContext, selection: BlueprintSelection, name: str, bucket: str, relational: bool) -> list[dict]:
    role_name = f"{name}-role"
    trust = json.dumps({"Version": "2012-10-17", "Statement": [{
        "Effect": "Allow", "Action": "sts:AssumeRole", "Principal": {"Service": "lambda.amazonaws.com"},
    }]}, sort_keys=True, separators=(",", ":"))
    source_hash = base64.b64encode(bytes.fromhex(context.artifact_sha256)).decode("ascii")
    role_ref = _ref("runtime-role", "arn", "aws_arn")
    secret = _ref("records", "master_user_secret[0].secret_arn", "secret_reference")
    variables = {"UPLOADS_BUCKET_NAME": bucket,
                 "QUEUE_URL": f"https://sqs.{context.region}.amazonaws.com/{context.account_id}/{name}-queue"}
    if relational:
        variables.update({"DATABASE_SECRET_ARN": secret, "DATABASE_NAME": "application",
                          "DATABASE_CLUSTER_ARN": f"arn:aws:rds:{context.region}:{context.account_id}:cluster:{name}-database"})
    if not relational or _with_table(context):
        variables["DYNAMODB_TABLE_NAME"] = f"{name}-table"
    if context.model_access is not None:
        variables[MODEL_ID_VARIABLE] = context.model_access
    if context.app_settings is not None:
        # Lambda cannot inject a secret: it gets each secret's ARN to read with the AWS SDK.
        variables.update(dict(context.app_settings.variables))
        variables.update({item.name + LAMBDA_SECRET_SUFFIX: item.secret_arn for item in context.app_settings.secrets})
    return [
        _resource("runtime-logs", "aws_cloudwatch_log_group", {
            "name": f"/aws/lambda/{name}-api", "retention_in_days": 30, "log_group_class": "STANDARD",
        }),
        _resource("runtime-role", "aws_iam_role", {
            "name": role_name, "assume_role_policy": trust,
            **({"permissions_boundary": workload_boundary_arn(context.account_id, context.connection_id)}
               if context.connection_id else {}),
        }, outputs=[_output("name", "resource_name"), _output("arn", "aws_arn")]),
        _resource("runtime-policy", "aws_iam_role_policy", {
            "name": f"{name}-runtime", "role": _ref("runtime-role", "name", "resource_name"),
            "policy": _runtime_policy(context, name, bucket, relational),
        }),
        *([_resource("database-secret-access", "aws_iam_role_policy", {
            "role": role_ref, "policy": {"kind": "rds_managed_secret_access", "secret_reference": secret},
        })] if relational else []),
        _resource("api-function", "aws_lambda_function", {
            "function_name": f"{name}-api", "role": role_ref,
            "filename": "customer-lambda.zip", "source_code_hash": source_hash,
            "runtime": "python3.12", "handler": "index.handler", "package_type": "Zip",
            "memory_size": selection.memory_mb, "timeout": selection.timeout_seconds,
            "architectures": ["x86_64"], "publish": False, "ephemeral_storage": [{"size": 512}],
            "logging_config": [{"log_format": "Text", "log_group": f"/aws/lambda/{name}-api"}],
            "tracing_config": [{"mode": "PassThrough"}],
            "environment": [{"variables": variables}],
        }, depends_on=("runtime-logs", "runtime-role", "runtime-policy", "uploads", "records", "queue",
                       *(("database-secret-access", "database-writer") if relational else ()),
                       *(("items",) if relational and _with_table(context) else ())),
            outputs=(
                _output("arn", "aws_arn"),
                _output("invoke_arn", "aws_arn"),
            )),
        _resource("queue-consumer", "aws_lambda_event_source_mapping", {
            "function_name": _ref("api-function", "arn", "aws_arn"),
            "event_source_arn": _ref("queue", "arn", "aws_arn"),
            "batch_size": 1, "enabled": True, "maximum_batching_window_in_seconds": 0,
        }, depends_on=("api-function", "queue")),
    ]


def _api_resources(name: str) -> list[dict]:
    return [
        _resource("http-api", "aws_apigatewayv2_api", {"name": f"{name}-http", "protocol_type": "HTTP"},
            outputs=(_output("id", "resource_name"), _output("execution_arn", "aws_arn"))),
        _resource("integration", "aws_apigatewayv2_integration", {
            "api_id": _ref("http-api", "id", "resource_name"), "integration_type": "AWS_PROXY",
            "integration_uri": _ref("api-function", "invoke_arn", "aws_arn"), "payload_format_version": "2.0",
        }, outputs=(_output("id", "resource_name"),)),
        _resource("route", "aws_apigatewayv2_route", {
            "api_id": _ref("http-api", "id", "resource_name"), "route_key": "$default",
            "target": _ref("integration", "id", "resource_name"), "authorization_type": "AWS_IAM",
        }),
        _resource("stage", "aws_apigatewayv2_stage", {
            "api_id": _ref("http-api", "id", "resource_name"), "name": "$default", "auto_deploy": True,
        }),
        _resource("api-permission", "aws_lambda_permission", {
            "statement_id": "AllowOwnedHttpApi", "action": "lambda:InvokeFunction",
            # function_name is a provider input, not a computed output, so it
            # cannot be referenced. The ownership check binds an untaggable
            # permission to its planned function by exact name plus depends_on.
            "function_name": f"{name}-api",
            "principal": "apigateway.amazonaws.com",
            "source_arn": _ref("http-api", "execution_arn", "aws_arn"),
        }, depends_on=("api-function",)),
    ]


def _deployment_token(context: BlueprintContext) -> str:
    identity = context.revision_id
    if context.plan_run_id:
        identity = f"{identity}:{context.plan_run_id}"
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()[:12]


def _postgres_resources(context: BlueprintContext, name: str) -> list[dict]:
    """Private Aurora subnet group; SQL access uses the regional Data API."""
    require_supported(context.region, "PostgreSQL")
    vpc = _ref("database-vpc", "id", "resource_name")
    subnet_a = _ref("database-subnet-a", "id", "resource_name")
    subnet_b = _ref("database-subnet-b", "id", "resource_name")
    security = _ref("database-security", "id", "resource_name")
    subnet_group = _ref("database-subnet-group", "name", "resource_name")
    cluster_id = _ref("records", "id", "resource_name")
    return [
        _resource("database-vpc", "aws_vpc", {
            "cidr_block": "10.204.0.0/16", "enable_dns_support": True, "enable_dns_hostnames": True,
        }, outputs=[_output("id", "resource_name")]),
        *[_resource(f"database-subnet-{label}", "aws_subnet", {
            "vpc_id": vpc, "cidr_block": cidr, "availability_zone": f"{context.region}{label}",
            "map_public_ip_on_launch": False,
        }, outputs=[_output("id", "resource_name")]) for label, cidr in (("a", "10.204.0.0/24"), ("b", "10.204.1.0/24"))],
        _resource("database-security", "aws_security_group", {
            "name": f"{name}-database", "description": "Isolated Aurora cluster without network ingress.",
            "vpc_id": vpc, "ingress": [], "egress": [],
        }, outputs=[_output("id", "resource_name")]),
        _resource("database-subnet-group", "aws_db_subnet_group", {
            "name": f"{name}-database", "subnet_ids": [subnet_a, subnet_b],
        }, outputs=[_output("name", "resource_name")]),
        _resource("records", "aws_rds_cluster", {
            "cluster_identifier": f"{name}-database", "engine": "aurora-postgresql", "engine_version": "16.8",
            "engine_mode": "provisioned", "engine_lifecycle_support": "open-source-rds-extended-support-disabled",
            "storage_type": "aurora",
            "database_name": "application", "master_username": "davdeploy",
            "manage_master_user_password": True, "db_subnet_group_name": subnet_group,
            "vpc_security_group_ids": [security], "storage_encrypted": True, "backup_retention_period": 7,
            "deletion_protection": True, "skip_final_snapshot": False,
            # Per plan run, so no teardown collides with the snapshot an earlier
            # teardown kept (even of the same revision); an update renames it in place.
            "final_snapshot_identifier": f"{name}-final-{_deployment_token(context)}",
            "enable_http_endpoint": True,
            "serverlessv2_scaling_configuration": [{"min_capacity": 0, "max_capacity": 2, "seconds_until_auto_pause": 900}],
        }, outputs=[_output("id", "resource_name"),
                    {"name": "master_user_secret[0].secret_arn", "value_type": "secret_reference", "sensitive": False}]),
        _resource("database-writer", "aws_rds_cluster_instance", {
            "identifier": f"{name}-writer", "cluster_identifier": cluster_id,
            "instance_class": "db.serverless", "engine": "aurora-postgresql", "publicly_accessible": False,
            "db_subnet_group_name": subnet_group, "performance_insights_enabled": False,
        }),
    ]


def compile_blueprint(selection: BlueprintSelection, context: BlueprintContext) -> GeneratedDeploymentProposal:
    """Compile one explicitly selected profile; never infer unsupported requirements."""
    validate_blueprint_context(context)
    vm_blueprint = selection.blueprint == VM_BLUEPRINT
    if vm_blueprint != context.virtual_machine or (selection.blueprint == EKS_BLUEPRINT) != context.kubernetes:
        raise ValueError("selected blueprint does not match the approved virtual machine or Kubernetes profile")
    container_blueprint = selection.blueprint in {
        CONTAINER_BLUEPRINT, CONTAINER_POSTGRES_BLUEPRINT, CONTAINER_WORKER_BLUEPRINT, VM_BLUEPRINT, EKS_BLUEPRINT}
    if (container_blueprint != (context.container_image is not None)
            or (selection.blueprint == STATIC_SITE_BLUEPRINT) != (context.static_site is not None)):
        raise ValueError("selected blueprint does not match the packaged artifact")
    if container_blueprint and (
        (selection.blueprint == CONTAINER_POSTGRES_BLUEPRINT) != ("relational_data" in context.required_capabilities)
        or (selection.blueprint == CONTAINER_WORKER_BLUEPRINT and "jobs" not in context.required_capabilities)
    ):
        raise ValueError("selected blueprint does not match the required database or jobs")
    image = context.container_image
    if image is not None and context.app_settings is not None and context.app_settings.health_path:
        # The customer's own health check path wins over the image label's (or the default).
        image = dataclasses.replace(image, health_path=context.app_settings.health_path)
    if vm_blueprint and image is not None:
        return _compile_vm(selection, context, image)
    if context.kubernetes and image is not None:
        return _compile_eks(selection, context, image)
    if image is not None:
        return _compile_container(selection, context, image)
    if context.static_site is not None:
        return _compile_static_site(selection, context, context.static_site)
    relational = selection.blueprint == "serverless-api-postgres-async-v1"
    expected_database = "relational_data" if relational else "nosql_data"
    if expected_database not in context.required_capabilities:
        raise ValueError("selected blueprint does not match the required database")
    suffix = blueprint_name_suffix(context.account_id, context.region, context.organization_id,
                                   context.project_id, context.environment_id)
    name = f"davdeploy-{suffix}"
    bucket = f"davdeploy-{context.account_id}-{suffix}"
    return GeneratedDeploymentProposal.model_validate({
        "contract_version": "1.1", "source_revision": context.revision_id,
        "context_digest": context.context_sha256, "requirements": context.requirements.model_dump(mode="json"),
        "resources": [*_data_resources(context, name, bucket, selection.timeout_seconds, relational),
            *(_postgres_resources(context, name) if relational else []),
            *_compute_resources(context, selection, name, bucket, relational), *_api_resources(name)],
        "health_assertions": [
            {"kind": "http_response", "target_resource_id": "stage", "path": "/health", "description": "The application responds to its health probe."},
            {"kind": "database_roundtrip", "target_resource_id": "records", "description": "A synthetic record can be written and removed."},
            *([{"kind": "database_roundtrip", "target_resource_id": "items",
                "description": "A synthetic item can be written to and removed from the DynamoDB table."}]
              if relational and _with_table(context) else []),
            {"kind": "storage_roundtrip", "target_resource_id": "uploads", "description": "A synthetic object can be written and removed."},
            {"kind": "event_processing", "target_resource_id": "api-function", "source_resource_id": "queue", "description": "The function processes a queued synthetic event."},
        ],
        "recovery": context.recovery.model_dump(mode="json"),
        "assumptions": [selection.rationale, "The source handler supports HTTP requests and SQS events with the specified environment variables."],
        "limitations": [
            "This blueprint requires a verified source artifact and exact-plan review before execution.",
            *(["Configured backup settings express the approved recovery objectives; a restore exercise is still required to measure actual RPO and RTO."]
              if context.recovery.backup_required else []),
            *([f"The function may invoke {context.model_access} on Amazon Bedrock; model use is billed per token and is not in the monthly estimate."]
              if context.model_access is not None else []),
        ],
    })


def _compile_container(
    selection: BlueprintSelection, context: BlueprintContext, image: ContainerImageBinding,
) -> GeneratedDeploymentProposal:
    if not context.connection_id:
        raise ValueError("the container blueprint needs the connection's apply-role stack")
    suffix = blueprint_name_suffix(context.account_id, context.region, context.organization_id,
                                   context.project_id, context.environment_id)
    name = f"davdeploy-{suffix}"
    database = selection.blueprint == CONTAINER_POSTGRES_BLUEPRINT
    worker = "jobs" in context.required_capabilities
    cache = "cache" in context.required_capabilities
    identity = "identity" in context.required_capabilities
    file_storage = "file_storage" in context.required_capabilities
    if worker and not context.connection_id:
        raise ValueError("the worker blueprint needs the connection's workload boundary")
    return GeneratedDeploymentProposal.model_validate({
        "contract_version": "1.1", "source_revision": context.revision_id,
        "context_digest": context.context_sha256, "requirements": context.requirements.model_dump(mode="json"),
        "resources": container_resources(
            account_id=context.account_id, region=context.region, connection_id=context.connection_id,
            name=name, image=image, **_container_size(selection, context),
            final_snapshot=f"{name}-final-{_deployment_token(context)}" if database else None,
            worker_boundary=(workload_boundary_arn(context.account_id, context.connection_id)
                             if (worker or image.runtime_capabilities or file_storage) and context.connection_id
                             else None),
            worker_enabled=worker, cache=cache, identity=identity, file_storage=file_storage,
            settings=context.app_settings,
            custom_domain=context.custom_domain,
        ),
        "health_assertions": [
            {"kind": "http_response", "target_resource_id": "service", "path": image.health_path,
             "description": "The container answers its health path over HTTPS."},
        ],
        "recovery": context.recovery.model_dump(mode="json"),
        "assumptions": [selection.rationale,
                        f"The image serves HTTP on port {image.container_port} and answers {image.health_path}."],
        "limitations": [
            "This blueprint requires a verified container image and exact-plan review before execution.",
            "The service runs one task with a public HTTPS endpoint.",
            *(["The app task has no AWS runtime permissions."] if not image.runtime_capabilities else []),
            *([("The image declares Polly speech synthesis. Its task role may call only "
                "polly:SynthesizeSpeech; use is billed by AWS and is not included in the infrastructure estimate.")]
              if "polly-synthesize-speech" in image.runtime_capabilities else []),
            *([("PostgreSQL is reachable only from inside the service's VPC. The app reads DATABASE_HOST, "
               "DATABASE_PORT, DATABASE_NAME and DATABASE_USER, and the password from the JSON in DATABASE_SECRET."),
               "Teardown keeps a final database snapshot in the customer's account."] if database else []),
            *([("A worker task runs the image's tech.davdeploy.worker-command against the job queue named by "
                "QUEUE_URL; both containers may send, receive and delete its messages and nothing else. "
                "After five failed receives a message moves to the dead-letter queue.")] if worker else []),
            *([("A Valkey cache (Redis-compatible) is reachable only from inside the service's VPC, over TLS, "
                "at REDIS_HOST and REDIS_PORT (REDIS_TLS is true). It holds at most 1 GB and keeps no backups.")]
              if cache else []),
            *([("App users sign up and sign in with their email address through a Cognito user pool, free for "
                "the first 10,000 monthly active users. The app reads COGNITO_USER_POOL_ID, COGNITO_CLIENT_ID "
                "and COGNITO_REGION; the client has no secret, so the app's own pages can use it. Cognito sends "
                "the verification emails, at most 50 a day; there is no hosted sign-in page.")]
              if identity else []),
            *_custom_domain_limitations(context.custom_domain, "service"),
            *([(f"The model runs on {INFERENCE_CPU // 1024} vCPU and {_container_size(selection, context)['memory_mb'] // 1024}"
                " GB of memory, with no GPU; it must load within ten minutes of the task starting.")]
              if context.cpu_inference else []),
        ],
    })


def _container_size(selection: BlueprintSelection, context: BlueprintContext) -> dict[str, int]:
    """One quarter vCPU for a web service; one vCPU and 4 or 8 GB for a self-hosted CPU model."""
    if context.cpu_inference:
        return {"cpu": INFERENCE_CPU,
                "memory_mb": INFERENCE_MEMORY_MB[1] if selection.memory_mb >= 1024 else INFERENCE_MEMORY_MB[0]}
    return {"cpu": 256, "memory_mb": max(selection.memory_mb, 512)}


def _compile_vm(
    selection: BlueprintSelection, context: BlueprintContext, image: ContainerImageBinding,
) -> GeneratedDeploymentProposal:
    if not context.connection_id:
        raise ValueError("the virtual machine blueprint needs the connection's apply-role stack")
    suffix = blueprint_name_suffix(context.account_id, context.region, context.organization_id,
                                   context.project_id, context.environment_id)
    name = f"davdeploy-{suffix}"
    return GeneratedDeploymentProposal.model_validate({
        "contract_version": "1.1", "source_revision": context.revision_id,
        "context_digest": context.context_sha256, "requirements": context.requirements.model_dump(mode="json"),
        "resources": vm_resources(
            account_id=context.account_id, region=context.region, connection_id=context.connection_id,
            name=name, image=image, memory_mb=max(selection.memory_mb, 512), gpu=context.gpu,
            custom_domain=context.custom_domain,
        ),
        "health_assertions": [
            {"kind": "http_response", "target_resource_id": "vm-edge", "path": image.health_path,
             "description": "The instance answers its health path through CloudFront over HTTPS."},
        ],
        "recovery": context.recovery.model_dump(mode="json"),
        "assumptions": [selection.rationale,
                        f"The image serves HTTP on port {image.container_port} and answers {image.health_path}."],
        "app_settings": settings_document(context.app_settings),
        "limitations": [
            "This blueprint requires a verified container image and exact-plan review before execution.",
            ("One EC2 instance runs the image with Docker behind CloudFront's HTTPS endpoint. CloudFront does not "
             "cache its responses. There is no SSH access; the instance can pull its images, read its application "
             "secrets and write its logs only."),
            ("A new image replaces the instance, so anything written to its disk is lost and the service is briefly "
             "unavailable during an update; keep lasting data elsewhere."),
            *_gpu_limitations(context.gpu),
            *_custom_domain_limitations(context.custom_domain, "service"),
        ],
    })


def _compile_eks(
    selection: BlueprintSelection, context: BlueprintContext, image: ContainerImageBinding,
) -> GeneratedDeploymentProposal:
    if not context.connection_id:
        raise ValueError("the Kubernetes blueprint needs the connection's apply-role stack")
    suffix = blueprint_name_suffix(context.account_id, context.region, context.organization_id,
                                   context.project_id, context.environment_id)
    name = f"davdeploy-{suffix}"
    return GeneratedDeploymentProposal.model_validate({
        "contract_version": "1.1", "source_revision": context.revision_id,
        "context_digest": context.context_sha256, "requirements": context.requirements.model_dump(mode="json"),
        "resources": eks_resources(account_id=context.account_id, region=context.region,
                                   connection_id=context.connection_id, name=name, image=image,
                                   custom_domain=context.custom_domain),
        "health_assertions": [
            {"kind": "http_response", "target_resource_id": "eks-edge", "path": image.health_path,
             "description": "The service answers its health path through CloudFront over HTTPS."},
        ],
        "recovery": context.recovery.model_dump(mode="json"),
        "assumptions": [selection.rationale,
                        f"The image serves HTTP on port {image.container_port} and answers {image.health_path}."],
        "app_settings": settings_document(context.app_settings),
        "limitations": [
            "This blueprint requires a verified container image and exact-plan review before execution.",
            (f"One EKS Auto Mode cluster runs the image as one Kubernetes Deployment on DavDeploy's own node pool "
             f"(on-demand {EKS_NODE_INSTANCE_TYPE}, at most {EKS_MAX_NODES}) behind an Application Load Balancer and "
             "CloudFront's HTTPS endpoint. CloudFront does not cache its responses."),
            ("Only DavDeploy's apply role administers the cluster: DavDeploy applies the Deployment, Service and "
             "load balancer binding itself, and removes them, and so the nodes, before the cluster is destroyed."),
            "Creating the cluster takes about fifteen minutes; the cluster bills every hour it exists.",
            *_custom_domain_limitations(context.custom_domain, "service"),
        ],
    })


def _gpu_limitations(gpu: bool) -> list[str]:
    if not gpu:
        return []
    return [("The model runs on one g4dn.xlarge: an NVIDIA T4 with 16 GB of GPU memory, 4 vCPUs and 16 GB of "
             "memory, with the container started with every GPU attached (docker --gpus all). It bills every hour "
             "it runs, and AWS accounts need a G-instance vCPU quota of at least 4 in the region."),
            ("The image should use a CUDA 12 base and load its weights at start-up; a 60 GB disk holds the "
             "operating system, the image and the weights.")]


def _custom_domain_limitations(domain: CustomDomainBinding | None, served: str = "site") -> list[str]:
    if domain is None:
        return []
    if domain.attach:
        return [(f"The {served} is also served at https://{domain.hostname} once AWS issues its certificate; point "
                 f"{domain.hostname} at the distribution with a CNAME (or your DNS provider's ALIAS).")]
    return [(f"This deploy requests a certificate for {domain.hostname}. Add the DNS records DavDeploy shows "
             f"after it finishes; the next plan then serves the {served} at that hostname.")]


def _compile_static_site(
    selection: BlueprintSelection, context: BlueprintContext, site: StaticSiteBinding,
) -> GeneratedDeploymentProposal:
    require_supported(context.region, "static website")
    suffix = blueprint_name_suffix(context.account_id, context.region, context.organization_id,
                                   context.project_id, context.environment_id)
    return GeneratedDeploymentProposal.model_validate({
        "contract_version": "1.1", "source_revision": context.revision_id,
        "context_digest": context.context_sha256, "requirements": context.requirements.model_dump(mode="json"),
        "resources": static_site_resources(account_id=context.account_id, suffix=suffix, site=site,
                                           custom_domain=context.custom_domain),
        "health_assertions": [
            {"kind": "http_response", "target_resource_id": "site", "path": "/",
             "description": "CloudFront serves the approved index.html over HTTPS."},
        ],
        "recovery": context.recovery.model_dump(mode="json"),
        "assumptions": [selection.rationale,
                        f"The site is the {site.file_count} verified files of the approved build."],
        "limitations": [
            "This blueprint requires a verified site build and exact-plan review before execution.",
            "The site is public, served from CloudFront's own domain over HTTPS, with no server-side code.",
            *_custom_domain_limitations(context.custom_domain),
        ],
    })
