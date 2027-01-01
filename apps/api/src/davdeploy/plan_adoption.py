"""Adopt what a stopped apply created but never recorded in its state.

An apply build can be ended without a shutdown window (CodeBuild stop, timeout,
host loss). Terraform has then created resources it never saved to the state, and
the next plan tries to create them again: S3, DynamoDB, IAM, CloudWatch Logs,
Lambda and ECR refuse a second resource with the same name, and API Gateway
quietly makes a duplicate.

Before an apply plan, the runner looks up each planned top-level resource by its
exact planned identity, with the customer's read-only plan session. A resource that
exists and carries this deployment's own ``DavDeployProject`` tag gets a Terraform
``import`` block, so the plan adopts it instead of creating it. One that exists
without that tag stops the plan: DavDeploy never adopts what it does not own. The
plan policy checks every adopted resource's current tags again.

Only literal planned identities are looked up; a lookup that cannot be answered
adopts nothing, and the apply then fails as it would have without this step.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

PROJECT_TAG = "DavDeployProject"
_LOG = logging.getLogger("davdeploy.plan_adoption")


class AdoptionConflict(Exception):
    """A planned name is taken by a resource that this deployment does not own."""

    def __init__(self, resource_type: str) -> None:
        super().__init__(f"a planned {resource_type} name is already used by a resource DavDeploy does not own")
        self.resource_type = resource_type


@dataclass(frozen=True)
class Found:
    import_id: str
    tags: dict[str, str]


def _code(error: Exception) -> str:
    response = getattr(error, "response", None)
    return str(((response or {}).get("Error") or {}).get("Code") or "")


def _pairs(items: Any) -> dict[str, str]:
    return {str(item.get("Key")): str(item.get("Value")) for item in items or () if isinstance(item, dict)}


def _bucket(session: Any, region: str, account_id: str, name: str) -> Found | None:
    s3 = session.client("s3", region_name=region)
    try:
        tags = s3.get_bucket_tagging(Bucket=name, ExpectedBucketOwner=account_id).get("TagSet")
    except ClientError as error:
        if _code(error) in {"NoSuchBucket", "404", "NotFound"}:
            return None
        if _code(error) == "NoSuchTagSet":
            return Found(name, {})
        raise
    return Found(name, _pairs(tags))


def _table(session: Any, region: str, account_id: str, name: str) -> Found | None:
    dynamodb = session.client("dynamodb", region_name=region)
    try:
        arn = dynamodb.describe_table(TableName=name)["Table"]["TableArn"]
    except ClientError as error:
        if _code(error) == "ResourceNotFoundException":
            return None
        raise
    return Found(name, _pairs(dynamodb.list_tags_of_resource(ResourceArn=arn).get("Tags")))


def _role(session: Any, region: str, account_id: str, name: str) -> Found | None:
    iam = session.client("iam")
    try:
        role = iam.get_role(RoleName=name)["Role"]
    except ClientError as error:
        if _code(error) == "NoSuchEntity":
            return None
        raise
    return Found(name, _pairs(role.get("Tags")))


def _log_group(session: Any, region: str, account_id: str, name: str) -> Found | None:
    logs = session.client("logs", region_name=region)
    groups = logs.describe_log_groups(logGroupNamePrefix=name).get("logGroups") or []
    group = next((item for item in groups if item.get("logGroupName") == name), None)
    if group is None:
        return None
    arn = group.get("logGroupArn") or str(group.get("arn", "")).removesuffix(":*")
    return Found(name, dict(logs.list_tags_for_resource(resourceArn=arn).get("tags") or {}))


def _function(session: Any, region: str, account_id: str, name: str) -> Found | None:
    client = session.client("lambda", region_name=region)
    try:
        function = client.get_function(FunctionName=name)
    except ClientError as error:
        if _code(error) == "ResourceNotFoundException":
            return None
        raise
    return Found(name, dict(function.get("Tags") or {}))


def _queue(session: Any, region: str, account_id: str, name: str) -> Found | None:
    sqs = session.client("sqs", region_name=region)
    try:
        url = sqs.get_queue_url(QueueName=name, QueueOwnerAWSAccountId=account_id)["QueueUrl"]
    except ClientError as error:
        if _code(error) in {"AWS.SimpleQueueService.NonExistentQueue", "QueueDoesNotExist"}:
            return None
        raise
    return Found(url, dict(sqs.list_queue_tags(QueueUrl=url).get("Tags") or {}))


def _http_api(session: Any, region: str, account_id: str, name: str) -> Found | None:
    client = session.client("apigatewayv2", region_name=region)
    matches: list[dict[str, Any]] = []
    token = None
    while True:
        page = client.get_apis(**({"NextToken": token} if token else {}))
        matches += [item for item in page.get("Items") or () if item.get("Name") == name]
        token = page.get("NextToken")
        if not token:
            break
    if not matches:
        return None
    if len(matches) != 1:
        # More than one API with the planned name: adopting one of them would be a guess.
        raise AdoptionConflict("aws_apigatewayv2_api")
    return Found(str(matches[0]["ApiId"]), dict(matches[0].get("Tags") or {}))


def _repository(session: Any, region: str, account_id: str, name: str) -> Found | None:
    ecr = session.client("ecr", region_name=region)
    try:
        repository = ecr.describe_repositories(registryId=account_id, repositoryNames=[name])["repositories"][0]
    except ClientError as error:
        if _code(error) == "RepositoryNotFoundException":
            return None
        raise
    return Found(name, _pairs(ecr.list_tags_for_resource(resourceArn=repository["repositoryArn"]).get("tags")))


# Resource type -> (the planned argument that names it, its lookup).
ADOPTABLE: dict[str, tuple[str, Callable[[Any, str, str, str], Found | None]]] = {
    "aws_s3_bucket": ("bucket", _bucket),
    "aws_dynamodb_table": ("name", _table),
    "aws_iam_role": ("name", _role),
    "aws_cloudwatch_log_group": ("name", _log_group),
    "aws_lambda_function": ("function_name", _function),
    "aws_sqs_queue": ("name", _queue),
    "aws_apigatewayv2_api": ("name", _http_api),
    "aws_ecr_repository": ("name", _repository),
}


def _literal(value: Any) -> str | None:
    return value if isinstance(value, str) and value and "${" not in value else None


def adoption_imports(
    config: dict[str, Any],
    *,
    session: Any,
    region: str,
    account_id: str,
    project_tag: str,
    creates: set[str],
) -> list[dict[str, str]]:
    """Terraform import blocks for planned creates that already exist and are this deployment's.

    ``creates`` holds the addresses the first plan would create: only they are looked up,
    so nothing the state already records is ever imported. Raises AdoptionConflict when a
    planned name is held by a resource without this deployment's tag.
    """
    imports: list[dict[str, str]] = []
    resources = config.get("resource") or {}
    for resource_type, (argument, lookup) in ADOPTABLE.items():
        for name, values in sorted((resources.get(resource_type) or {}).items()):
            address = f"{resource_type}.{name}"
            if address not in creates or not isinstance(values, dict) or "count" in values or "for_each" in values:
                continue
            identity = _literal(values.get(argument))
            if identity is None:
                continue
            try:
                found = lookup(session, region, account_id, identity)
            except AdoptionConflict:
                raise
            except (BotoCoreError, ClientError, KeyError, IndexError, TypeError, ValueError) as error:
                # Unanswerable here (permissions, throttling): adopt nothing for it.
                _LOG.warning("adoption lookup for %s failed: %s", resource_type, type(error).__name__)
                continue
            if found is None:
                continue
            if found.tags.get(PROJECT_TAG) != project_tag:
                raise AdoptionConflict(resource_type)
            imports.append({"to": address, "id": found.import_id})
    return imports
