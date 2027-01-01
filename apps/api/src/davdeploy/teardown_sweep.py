"""After a teardown, look for the deployment's resources its state never recorded.

An apply that was stopped mid-way can leave resources Terraform created but never
saved to the state (see plan_adoption). The next apply plan adopts them, but a
teardown cannot: Terraform ignores ``import`` blocks in a destroy plan, so the
destroy removes only what the state records and the rest survives unseen. That is
how a duplicate HTTP API outlived a certified teardown: API Gateway accepts a second
API with the same name, so nothing refused it.

Before the destroy, :func:`unrecorded_candidates` lists each planned top-level
resource of an adoptable type whose literal planned name the state does not record,
and every planned HTTP API (duplicates share the name). After the destroy,
:func:`sweep_unrecorded` looks each one up with the tenant's apply session:

- An HTTP API with the planned name and this deployment's ``DavDeployProject`` tag
  is deleted (it holds no data) and reported as ``REMOVED``.
- Any other resource with the planned name and this deployment's tag is a survivor,
  ``NOT_IN_STATE``, so the teardown is not reported as verified.
- A resource without this deployment's tag is not DavDeploy's and is left alone; a
  lookup that cannot be answered is counted as unchecked.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from davdeploy.plan_adoption import ADOPTABLE, PROJECT_TAG, AdoptionConflict, _literal

_LOG = logging.getLogger("davdeploy.teardown_sweep")
HTTP_API = "aws_apigatewayv2_api"
# The teardown record's kind for each adoptable resource type.
SWEEP_KINDS = {
    "aws_s3_bucket": "bucket",
    "aws_dynamodb_table": "table",
    "aws_iam_role": "role",
    "aws_cloudwatch_log_group": "log_group",
    "aws_lambda_function": "function",
    "aws_sqs_queue": "queue",
    HTTP_API: "http_api",
    "aws_ecr_repository": "repository",
}


@dataclass(frozen=True)
class Unrecorded:
    resource_type: str
    name: str
    project_tag: str


def _planned_tag(values: dict[str, Any]) -> str | None:
    tags = values.get("tags")
    tag = tags.get(PROJECT_TAG) if isinstance(tags, dict) else None
    return tag if isinstance(tag, str) and tag else None


def unrecorded_candidates(
    config: dict[str, Any], state: dict[str, Any], *, name_suffix: str
) -> tuple[Unrecorded, ...]:
    """The planned names to look for once the destroy has run.

    Only literal, tenant-named identities with the deployment's planned project tag
    are listed, so the sweep never looks beyond this tenant.
    """
    module = (state.get("values") or {}).get("root_module") or {}
    recorded = {
        (str(item.get("type")), (item.get("values") or {}).get(ADOPTABLE[item["type"]][0]))
        for item in module.get("resources") or ()
        if isinstance(item, dict) and item.get("mode") == "managed" and item.get("type") in ADOPTABLE
    }
    found: list[Unrecorded] = []
    resources = config.get("resource") or {}
    for resource_type, (argument, _lookup) in ADOPTABLE.items():
        for _name, values in sorted((resources.get(resource_type) or {}).items()):
            if not isinstance(values, dict) or "count" in values or "for_each" in values:
                continue
            identity, tag = _literal(values.get(argument)), _planned_tag(values)
            if identity is None or tag is None or name_suffix not in identity:
                continue
            if resource_type == HTTP_API or (resource_type, identity) not in recorded:
                found.append(Unrecorded(resource_type, identity, tag))
    return tuple(found)


def _tagged_http_apis(client: Any, name: str, project_tag: str) -> list[str]:
    ids: list[str] = []
    token = None
    while True:
        page = client.get_apis(**({"NextToken": token} if token else {}))
        ids += [str(item["ApiId"]) for item in page.get("Items") or ()
                if item.get("Name") == name and (item.get("Tags") or {}).get(PROJECT_TAG) == project_tag]
        token = page.get("NextToken")
        if not token:
            return ids


def _sweep_http_api(session: Any, region: str, candidate: Unrecorded, result: dict[str, list[Any]]) -> None:
    client = session.client("apigatewayv2", region_name=region)
    for api_id in _tagged_http_apis(client, candidate.name, candidate.project_tag):
        try:
            client.delete_api(ApiId=api_id)
        except (BotoCoreError, ClientError) as error:
            _LOG.warning("unrecorded HTTP API could not be deleted: %s", type(error).__name__)
            result["survivors"].append({"kind": "http_api", "name": api_id, "code": "NOT_IN_STATE"})
            continue
        result["removed"].append({"kind": "http_api", "name": api_id, "code": "REMOVED"})


def sweep_unrecorded(
    candidates: tuple[Unrecorded, ...], *, session: Any, region: str, account_id: str
) -> dict[str, list[Any]]:
    """Remove this deployment's unrecorded HTTP APIs; report its other unrecorded resources."""
    result: dict[str, list[Any]] = {"survivors": [], "removed": [], "unchecked": []}
    for candidate in candidates:
        try:
            if candidate.resource_type == HTTP_API:
                _sweep_http_api(session, region, candidate, result)
                continue
            found = ADOPTABLE[candidate.resource_type][1](session, region, account_id, candidate.name)
        except (AdoptionConflict, BotoCoreError, ClientError, KeyError, IndexError, TypeError, ValueError) as error:
            _LOG.warning("unrecorded-resource lookup for %s failed: %s", candidate.resource_type,
                         type(error).__name__)
            result["unchecked"].append(candidate.resource_type)
            continue
        if found is not None and found.tags.get(PROJECT_TAG) == candidate.project_tag:
            result["survivors"].append(
                {"kind": SWEEP_KINDS[candidate.resource_type], "name": candidate.name, "code": "NOT_IN_STATE"})
    return result


def merge_sweep(teardown: dict[str, Any], candidates: tuple[Unrecorded, ...],
                sweep: dict[str, list[Any]]) -> dict[str, Any]:
    """The teardown record with the sweep's survivors and removals; its status follows the survivors."""
    survivors = [*teardown.get("survivors", []), *sweep["survivors"]]
    merged = {
        **teardown,
        "checked": min(64, int(teardown.get("checked", 0)) + len(candidates)),
        "survivors": survivors,
        "status": "DESTROYED_VERIFIED" if not survivors else "TEARDOWN_INCOMPLETE",
    }
    if sweep["removed"]:
        merged["removed"] = list(sweep["removed"])
    return merged
