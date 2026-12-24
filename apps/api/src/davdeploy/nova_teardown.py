"""Gate 6: tear down an applied Nova blueprint and prove nothing is left.

``terraform destroy`` alone cannot remove a blueprint:

- the DynamoDB table has deletion protection enabled, and
- the uploads bucket is versioned with ``force_destroy = false``, so health
  probes and real uploads leave object versions and delete markers behind.

:func:`prepare_blueprint_teardown` clears both, using the apply session's
tenant-scoped credentials and only for resources inside the tenant's trusted
names. The saved destroy plan then runs as usual, and
:func:`verify_blueprint_teardown` confirms every recorded resource is gone.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

_MAX_VERSION_PAGES = 200


class NovaTeardownError(RuntimeError):
    """The teardown could not be prepared or verified."""


@dataclass(frozen=True)
class BlueprintResources:
    tables: tuple[str, ...]
    buckets: tuple[str, ...]
    queues: tuple[str, ...]
    functions: tuple[str, ...]
    roles: tuple[str, ...]


def blueprint_resources(
    state: dict[str, Any], *, account_id: str, name_suffix: str
) -> BlueprintResources:
    """Collect the tenant's resources from ``terraform show -json`` state; refuse foreign names."""
    if not re.fullmatch(r"\d{12}", account_id) or not re.fullmatch(r"[a-f0-9]{20}", name_suffix):
        raise NovaTeardownError("teardown scope is invalid")
    prefix = f"davdeploy-{name_suffix}-"
    bucket_name = f"davdeploy-{account_id}-{name_suffix}"
    found: dict[str, list[str]] = {"tables": [], "buckets": [], "queues": [], "functions": [], "roles": []}
    fields = {
        "aws_dynamodb_table": ("tables", "name"),
        "aws_s3_bucket": ("buckets", "bucket"),
        "aws_sqs_queue": ("queues", "name"),
        "aws_lambda_function": ("functions", "function_name"),
        "aws_iam_role": ("roles", "name"),
    }
    module = (state.get("values") or {}).get("root_module") or {}
    for resource in module.get("resources") or ():
        if not isinstance(resource, dict) or resource.get("mode") != "managed":
            continue
        kind = fields.get(str(resource.get("type")))
        if kind is None:
            continue
        name = (resource.get("values") or {}).get(kind[1])
        expected = name == bucket_name if kind[0] == "buckets" else (
            isinstance(name, str) and name.startswith(prefix)
        )
        if not expected:
            raise NovaTeardownError("applied state holds a resource outside the tenant scope")
        found[kind[0]].append(name)
    return BlueprintResources(**{key: tuple(sorted(value)) for key, value in found.items()})


def prepare_blueprint_teardown(
    resources: BlueprintResources, *, dynamodb: Any, s3: Any, expected_bucket_owner: str
) -> dict[str, int]:
    """Turn off deletion protection and empty versioned buckets. Safe to repeat."""
    for table in resources.tables:
        try:
            described = dynamodb.describe_table(TableName=table)["Table"]
        except dynamodb.exceptions.ResourceNotFoundException:
            continue
        if described.get("DeletionProtectionEnabled"):
            dynamodb.update_table(TableName=table, DeletionProtectionEnabled=False)
    deleted = 0
    for bucket in resources.buckets:
        deleted += _empty_versioned_bucket(s3, bucket, expected_bucket_owner)
    return {"tables_unprotected": len(resources.tables), "object_versions_deleted": deleted}


def _empty_versioned_bucket(s3: Any, bucket: str, owner: str) -> int:
    deleted = 0
    for _ in range(_MAX_VERSION_PAGES):
        try:
            page = s3.list_object_versions(Bucket=bucket, ExpectedBucketOwner=owner, MaxKeys=1000)
        except s3.exceptions.NoSuchBucket:
            return deleted
        objects = [
            {"Key": item["Key"], "VersionId": item["VersionId"]}
            for group in ("Versions", "DeleteMarkers")
            for item in page.get(group) or ()
        ]
        if not objects:
            return deleted
        response = s3.delete_objects(
            Bucket=bucket, ExpectedBucketOwner=owner, Delete={"Objects": objects, "Quiet": True}
        )
        if response.get("Errors"):
            raise NovaTeardownError("bucket object versions could not be deleted")
        deleted += len(objects)
    raise NovaTeardownError("bucket still holds object versions after the page limit")


def verify_blueprint_teardown(
    resources: BlueprintResources,
    *,
    dynamodb: Any,
    s3: Any,
    sqs: Any,
    lambda_client: Any,
    iam: Any,
    expected_bucket_owner: str,
) -> dict[str, Any]:
    """Confirm every recorded resource is absent; report the survivors, never raise for them."""
    checks: list[tuple[str, str, Callable[[], Any], tuple[str, ...]]] = [
        *[("table", name, lambda n=name: dynamodb.describe_table(TableName=n), ("ResourceNotFoundException",))
          for name in resources.tables],
        *[("bucket", name, lambda n=name: s3.head_bucket(Bucket=n, ExpectedBucketOwner=expected_bucket_owner),
           ("404", "NoSuchBucket", "NotFound")) for name in resources.buckets],
        *[("queue", name, lambda n=name: sqs.get_queue_url(QueueName=n),
           ("AWS.SimpleQueueService.NonExistentQueue", "QueueDoesNotExist")) for name in resources.queues],
        *[("function", name, lambda n=name: lambda_client.get_function(FunctionName=n),
           ("ResourceNotFoundException",)) for name in resources.functions],
        *[("role", name, lambda n=name: iam.get_role(RoleName=n), ("NoSuchEntity",)) for name in resources.roles],
    ]
    survivors: list[dict[str, str]] = []
    for kind, name, probe, absent_codes in checks:
        try:
            probe()
        except ClientError as error:
            if str(error.response.get("Error", {}).get("Code", "")) in absent_codes:
                continue
            survivors.append({"kind": kind, "name": name, "code": "UNVERIFIED"})
            continue
        except BotoCoreError:
            survivors.append({"kind": kind, "name": name, "code": "UNVERIFIED"})
            continue
        survivors.append({"kind": kind, "name": name, "code": "STILL_PRESENT"})
    return {
        "status": "DESTROYED_VERIFIED" if not survivors else "TEARDOWN_INCOMPLETE",
        "checked": len(checks),
        "survivors": survivors,
    }
