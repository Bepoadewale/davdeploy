"""Deterministic templates for narrowly supported Nova customer workloads.

The selection is untrusted. Account, project, revision and artifact digest must
come from the authenticated control plane, never from model output. The compiled
proposal still requires the normal plan, cost, policy and approval gates.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from davdeploy.generated_deployment_contract import (
    GeneratedDeploymentProposal,
    WorkloadRequirements,
)


class BlueprintSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    blueprint: Literal["serverless-api-data-async-v1"]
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


def validate_blueprint_context(context: BlueprintContext) -> None:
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
    if not isinstance(context.requirements, WorkloadRequirements) or context.requirements.region != context.region:
        raise ValueError("trusted blueprint requirements do not match its region")
    required = set(context.required_capabilities)
    if (
        not {"file_storage", "nosql_data"} <= required
        or not required.intersection({"jobs", "events"})
        or not required <= {"file_storage", "nosql_data", "jobs", "events"}
    ):
        raise ValueError("workload requirements are not supported by this blueprint")


def _runtime_policy(context: BlueprintContext, name: str, bucket: str) -> str:
    queue = f"arn:aws:sqs:{context.region}:{context.account_id}:{name}-queue"
    table = f"arn:aws:dynamodb:{context.region}:{context.account_id}:table/{name}-table"
    logs = f"arn:aws:logs:{context.region}:{context.account_id}:log-group:/aws/lambda/{name}-api:*"
    return json.dumps({"Version": "2012-10-17", "Statement": [
        {"Effect": "Allow", "Action": ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"], "Resource": logs},
        {"Effect": "Allow", "Action": ["s3:ListBucket"], "Resource": f"arn:aws:s3:::{bucket}"},
        {"Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"], "Resource": f"arn:aws:s3:::{bucket}/*"},
        {"Effect": "Allow", "Action": ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem"], "Resource": table},
        {"Effect": "Allow", "Action": ["sqs:SendMessage", "sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"], "Resource": queue},
    ]}, sort_keys=True, separators=(",", ":"))


def _data_resources(context: BlueprintContext, name: str, bucket: str, timeout: int) -> list[dict]:
    queue_arn = f"arn:aws:sqs:{context.region}:{context.account_id}:{name}-queue"
    dead_arn = f"{queue_arn}-dlq"
    transport_policy = json.dumps({"Version": "2012-10-17", "Statement": [{
        "Effect": "Deny", "Principal": "*", "Action": "s3:*",
        "Resource": [f"arn:aws:s3:::{bucket}", f"arn:aws:s3:::{bucket}/*"],
        "Condition": {"Bool": {"aws:SecureTransport": "false", "aws:PrincipalIsAWSService": "false"}},
    }]}, sort_keys=True, separators=(",", ":"))
    return [
        _resource("uploads", "aws_s3_bucket", {"bucket": bucket, "force_destroy": False}, outputs=[_output("id", "resource_name")]),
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
        _resource("records", "aws_dynamodb_table", {
            "name": f"{name}-table", "billing_mode": "PAY_PER_REQUEST", "hash_key": "id",
            "attribute": [{"name": "id", "type": "S"}],
            "point_in_time_recovery": [{"enabled": True}],
        }),
        _resource("dead-letter", "aws_sqs_queue", {
            "name": f"{name}-queue-dlq", "sqs_managed_sse_enabled": True,
            "message_retention_seconds": 1209600,
            "redrive_allow_policy": json.dumps({"redrivePermission": "byQueue", "sourceQueueArns": [queue_arn]}),
        }),
        _resource("queue", "aws_sqs_queue", {
            "name": f"{name}-queue", "sqs_managed_sse_enabled": True,
            "visibility_timeout_seconds": timeout * 6, "message_retention_seconds": 345600,
            "redrive_policy": json.dumps({"deadLetterTargetArn": dead_arn, "maxReceiveCount": 5}),
        }, depends_on=("dead-letter",), outputs=(_output("arn", "aws_arn"),)),
    ]


def _compute_resources(context: BlueprintContext, selection: BlueprintSelection, name: str, bucket: str) -> list[dict]:
    role_name = f"{name}-role"
    trust = json.dumps({"Version": "2012-10-17", "Statement": [{
        "Effect": "Allow", "Action": "sts:AssumeRole", "Principal": {"Service": "lambda.amazonaws.com"},
    }]}, sort_keys=True, separators=(",", ":"))
    source_hash = base64.b64encode(bytes.fromhex(context.artifact_sha256)).decode("ascii")
    return [
        _resource("runtime-role", "aws_iam_role", {"name": role_name, "assume_role_policy": trust}, outputs=[_output("name", "resource_name")]),
        _resource("runtime-policy", "aws_iam_role_policy", {
            "name": f"{name}-runtime", "role": _ref("runtime-role", "name", "resource_name"),
            "policy": _runtime_policy(context, name, bucket),
        }),
        _resource("api-function", "aws_lambda_function", {
            "function_name": f"{name}-api", "role": f"arn:aws:iam::{context.account_id}:role/{role_name}",
            "filename": "customer-lambda.zip", "source_code_hash": source_hash,
            "runtime": "python3.12", "handler": "index.handler", "package_type": "Zip",
            "memory_size": selection.memory_mb, "timeout": selection.timeout_seconds,
            "architectures": ["x86_64"],
            "environment": [{"variables": {"UPLOADS_BUCKET_NAME": bucket,
                "DYNAMODB_TABLE_NAME": f"{name}-table",
                "QUEUE_URL": f"https://sqs.{context.region}.amazonaws.com/{context.account_id}/{name}-queue"}}],
        }, depends_on=("runtime-role", "runtime-policy", "uploads", "records", "queue"),
            outputs=(_output("arn", "aws_arn"), _output("invoke_arn", "aws_arn"))),
        _resource("queue-consumer", "aws_lambda_event_source_mapping", {
            "function_name": _ref("api-function", "arn", "aws_arn"),
            "event_source_arn": _ref("queue", "arn", "aws_arn"),
            "batch_size": 1, "enabled": True,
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
            "target": _ref("integration", "id", "resource_name"), "authorization_type": "NONE",
        }),
        _resource("stage", "aws_apigatewayv2_stage", {
            "api_id": _ref("http-api", "id", "resource_name"), "name": "$default", "auto_deploy": True,
        }),
        _resource("api-permission", "aws_lambda_permission", {
            "statement_id": "AllowOwnedHttpApi", "action": "lambda:InvokeFunction",
            "function_name": f"{name}-api", "principal": "apigateway.amazonaws.com",
            "source_arn": _ref("http-api", "execution_arn", "aws_arn"),
        }, depends_on=("api-function",)),
    ]


def compile_blueprint(selection: BlueprintSelection, context: BlueprintContext) -> GeneratedDeploymentProposal:
    """Compile one explicitly selected profile; never infer unsupported requirements."""
    validate_blueprint_context(context)
    identity = json.dumps([context.account_id, context.region, context.organization_id,
                           context.project_id, context.environment_id], separators=(",", ":"))
    suffix = hashlib.sha256(identity.encode()).hexdigest()[:20]
    name = f"davdeploy-{suffix}"
    bucket = f"davdeploy-{context.account_id}-{suffix}"
    return GeneratedDeploymentProposal.model_validate({
        "contract_version": "1.1", "source_revision": context.revision_id,
        "context_digest": context.context_sha256, "requirements": context.requirements.model_dump(mode="json"),
        "resources": [*_data_resources(context, name, bucket, selection.timeout_seconds),
            *_compute_resources(context, selection, name, bucket), *_api_resources(name)],
        "health_assertions": [
            {"kind": "http_response", "target_resource_id": "stage", "path": "/health", "description": "The application responds to its health probe."},
            {"kind": "database_roundtrip", "target_resource_id": "records", "description": "A synthetic record can be written and removed."},
            {"kind": "storage_roundtrip", "target_resource_id": "uploads", "description": "A synthetic object can be written and removed."},
            {"kind": "event_processing", "target_resource_id": "api-function", "source_resource_id": "queue", "description": "The function processes a queued synthetic event."},
        ],
        "assumptions": [selection.rationale, "The source handler supports HTTP requests and SQS events with the specified environment variables."],
        "limitations": ["This blueprint requires a verified source artifact and exact-plan review before execution."],
    })
