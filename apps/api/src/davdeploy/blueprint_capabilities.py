"""What DavDeploy's blueprints can build, by profile.

One rule for both ends: the planner rejects a candidate its blueprint cannot
build, before the customer sees or approves it, and the blueprint compiler
refuses the same workloads (``validate_blueprint_context``).
"""

from __future__ import annotations

from collections.abc import Iterable

STATIC = "static"
HOST = "host"
CONTAINER = "container"
SERVERLESS = "serverless"

_KIND_BY_PROFILE = {
    "aws-s3-cloudfront-static": STATIC,
    "aws-ec2-managed": HOST,
    "aws-gpu-inference": HOST,
    "aws-eks-governed": HOST,
    "aws-app-runner": CONTAINER,
    "aws-ecs-fargate": CONTAINER,
    "aws-cpu-inference": CONTAINER,
    # A managed-model plan compiles as a serverless API, with model access.
    "aws-lambda-api": SERVERLESS,
    "aws-managed-ai": SERVERLESS,
}
# A self-hosted model is what these profiles are for: "ai" is theirs.
_SELF_HOSTED_MODEL = frozenset({"aws-cpu-inference", "aws-gpu-inference"})
_CONTAINER_ADD_ONS = frozenset(
    {"relational_data", "backup_recovery", "jobs", "identity", "file_storage", "speech_synthesis"}
)
_SERVERLESS_CAPABILITIES = frozenset(
    {"backup_recovery", "file_storage", "nosql_data", "relational_data", "jobs", "events"}
)
_DATABASES = frozenset({"nosql_data", "relational_data"})

_NAMES = {
    "identity": "user sign-in", "relational_data": "a PostgreSQL database", "nosql_data": "a DynamoDB table",
    "file_storage": "file storage", "jobs": "background jobs", "events": "events", "realtime": "real-time "
    "connections", "cache": "a cache", "search": "search", "payments": "payments", "ai": "AI model access",
    "machine_learning": "machine learning", "analytics": "analytics", "streaming": "streaming", "media": "media "
    "processing", "speech_synthesis": "Amazon Polly speech synthesis",
    "private_connectivity": "private connectivity", "backup_recovery": "backups",
}


def _names(capabilities: Iterable[str]) -> str:
    return ", ".join(sorted(_NAMES.get(item, item) for item in capabilities))


def capability_gap(kind: str, required: set[str]) -> str | None:
    """Why the blueprints of this kind cannot build ``required``, or None when they can."""
    if kind == STATIC:
        return f"a static website has no runtime, so it cannot provide {_names(required)}" if required else None
    if kind == HOST:
        return (f"DavDeploy's virtual machine and Kubernetes blueprints run one web container, without "
                f"{_names(required)} yet") if required else None
    if kind == CONTAINER:
        # One web container can compose the fixed PostgreSQL, queue/worker, identity, private
        # uploads and cache add-ons. Stateful capabilities require PostgreSQL; custom domains
        # remain separately restricted by the compiler.
        rest = required - {"cache"}
        if rest - _CONTAINER_ADD_ONS:
            return f"DavDeploy's container blueprints cannot build {_names(rest - _CONTAINER_ADD_ONS)} yet"
        if "backup_recovery" in rest and "relational_data" not in rest:
            return "backups need the PostgreSQL database"
        needs_database = "file_storage" in rest or ("jobs" in rest and len(rest) > 1)
        if needs_database and "relational_data" not in rest:
            return "the selected container data, identity and storage add-ons require PostgreSQL"
        if "file_storage" in rest and "identity" not in rest:
            return "private uploads require authenticated app users"
        return None
    if kind == SERVERLESS:
        if required - _SERVERLESS_CAPABILITIES:
            return f"DavDeploy's serverless blueprints cannot build {_names(required - _SERVERLESS_CAPABILITIES)} yet"
        if not required & _DATABASES or "file_storage" not in required or not required & {"jobs", "events"}:
            return ("DavDeploy's serverless blueprints build an API with file storage, events or background jobs, "
                    "and one database")
        return None
    return "DavDeploy has no blueprint for this profile"


def profile_capability_gap(profile: str, capabilities: Iterable[str]) -> str | None:
    """Why the blueprint for ``profile`` cannot build these capabilities, or None when it can."""
    kind = _KIND_BY_PROFILE.get(profile)
    if kind is None:
        return "DavDeploy has no blueprint for this profile"
    required = set(capabilities)
    if "speech_synthesis" in required and profile != "aws-ecs-fargate":
        return "Amazon Polly speech synthesis is supported only by the verified ECS container runtime"
    if profile in _SELF_HOSTED_MODEL:
        required.discard("ai")
    return capability_gap(kind, required)
