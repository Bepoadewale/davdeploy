"""Observed-permission contracts for certified Nova workload shapes.

IAM simulation checks the permissions DavDeploy *expects* a plan to need. AWS
also makes calls the plan never names: services act as the caller (DynamoDB
reading its managed KMS key, API Gateway creating its service-linked role),
and the Terraform provider reads back settings with extra APIs. A
certification run in an isolated account records every call its apply session
made in CloudTrail; this module turns those events into a contract of IAM
actions and checks that the role ceiling and session scope still allow each
one, so a gap fails CI instead of a customer's apply.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from davdeploy.nova_apply_access import (
    BlueprintApplyScope,
    blueprint_apply_access_policy,
    build_nova_apply_role_policy,
)

CONTRACT_VERSION = 1
CONTRACT_DIRECTORY = Path(__file__).resolve().parents[4] / "contracts" / "nova-permissions"

# CloudTrail names API Gateway v2 calls by operation, but IAM authorizes them
# by HTTP verb (tagging has its own actions).
_APIGATEWAY_VERBS = (
    ("Create", "apigateway:POST"),
    ("Import", "apigateway:PUT"),
    ("Reimport", "apigateway:PUT"),
    ("Update", "apigateway:PATCH"),
    ("Delete", "apigateway:DELETE"),
    ("Get", "apigateway:GET"),
)
# Lambda's CloudTrail event names carry an API version suffix.
_LAMBDA_VERSION_SUFFIX = re.compile(r"(20\d{6})(v\d+)?$")
_SERVICE = re.compile(r"^([a-z0-9-]+)\.amazonaws\.com$")


class NovaPermissionContractError(ValueError):
    """A contract file or CloudTrail event set is unusable."""


@dataclass(frozen=True)
class ObservedCall:
    action: str
    # "caller" for the apply session's own calls, else the AWS service acting for it.
    via: str


# S3 CloudTrail event names that differ from the IAM action AWS authorizes.
_S3_EVENT_ACTIONS = {
    "DeleteBucketEncryption": "s3:PutEncryptionConfiguration",
    "DeleteBucketOwnershipControls": "s3:PutBucketOwnershipControls",
    "DeleteBucketPublicAccessBlock": "s3:PutBucketPublicAccessBlock",
    "DeleteBucketLifecycle": "s3:PutLifecycleConfiguration",
    "DeleteBucketReplication": "s3:PutReplicationConfiguration",
    "GetBucketEncryption": "s3:GetEncryptionConfiguration",
    "GetBucketLifecycle": "s3:GetLifecycleConfiguration",
    "GetBucketLifecycleConfiguration": "s3:GetLifecycleConfiguration",
    "GetBucketReplication": "s3:GetReplicationConfiguration",
    "HeadBucket": "s3:ListBucket",
    "ListObjectVersions": "s3:ListBucketVersions",
    "ListObjects": "s3:ListBucket",
    "ListObjectsV2": "s3:ListBucket",
    "PutBucketEncryption": "s3:PutEncryptionConfiguration",
    "PutBucketLifecycle": "s3:PutLifecycleConfiguration",
    "PutBucketLifecycleConfiguration": "s3:PutLifecycleConfiguration",
    "PutBucketReplication": "s3:PutReplicationConfiguration",
}


def cloudtrail_iam_action(event: dict[str, Any]) -> str | None:
    """The IAM action that authorized one CloudTrail management event, if known."""
    source = event.get("eventSource")
    name = event.get("eventName")
    match = _SERVICE.fullmatch(source) if isinstance(source, str) else None
    if match is None or not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9]+", name):
        return None
    service = match.group(1)
    if service == "apigateway":
        if name in ("TagResource", "UntagResource"):
            return f"apigateway:{name}"
        verb = next((action for prefix, action in _APIGATEWAY_VERBS if name.startswith(prefix)), None)
        return verb
    if service == "lambda":
        return f"lambda:{_LAMBDA_VERSION_SUFFIX.sub('', name)}"
    if service == "s3" and name in _S3_EVENT_ACTIONS:
        return _S3_EVENT_ACTIONS[name]
    if service == "monitoring":
        service = "cloudwatch"
    return f"{service}:{name}"


def observed_calls(events: list[dict[str, Any]], session_name: str) -> list[ObservedCall]:
    """Every distinct IAM action the named apply session needed, denied calls included."""
    if not re.fullmatch(r"davdeploy-nova-apply-[A-Za-z0-9-]{8,64}", session_name or ""):
        raise NovaPermissionContractError("apply session name is invalid")
    found: set[ObservedCall] = set()
    for event in events:
        identity = event.get("userIdentity") if isinstance(event, dict) else None
        arn = identity.get("arn") if isinstance(identity, dict) else None
        if not isinstance(arn, str) or not arn.endswith(f"/{session_name}"):
            continue
        action = cloudtrail_iam_action(event)
        if action is None:
            continue
        invoked_by = identity.get("invokedBy")
        found.add(ObservedCall(action, invoked_by if isinstance(invoked_by, str) and invoked_by else "caller"))
    return sorted(found, key=lambda call: (call.action, call.via))


def contract_document(shape: str, calls: list[ObservedCall], *, source: str) -> dict[str, Any]:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,62}", shape or ""):
        raise NovaPermissionContractError("workload shape name is invalid")
    return {
        "contract_version": CONTRACT_VERSION,
        "shape": shape,
        "source": source,
        "calls": [{"action": call.action, "via": call.via} for call in calls],
    }


def load_contracts(directory: Path = CONTRACT_DIRECTORY) -> list[dict[str, Any]]:
    contracts = []
    for path in sorted(directory.glob("*.json")):
        document = json.loads(path.read_text())
        calls = document.get("calls") if isinstance(document, dict) else None
        if (
            not isinstance(document, dict)
            or document.get("contract_version") != CONTRACT_VERSION
            or document.get("shape") != path.stem
            or not isinstance(calls, list)
            or not calls
            or not all(
                isinstance(call, dict)
                and isinstance(call.get("action"), str)
                and re.fullmatch(r"[a-z0-9-]+:[A-Za-z0-9]+", call["action"])
                and isinstance(call.get("via"), str)
                for call in calls
            )
        ):
            raise NovaPermissionContractError(f"{path.name} is not a valid permission contract")
        contracts.append(document)
    return contracts


def _allowed_patterns(document: dict[str, Any]) -> list[str]:
    patterns: list[str] = []
    for statement in document.get("Statement", []):
        if statement.get("Effect") != "Allow":
            continue
        actions = statement.get("Action")
        patterns.extend([actions] if isinstance(actions, str) else actions)
    return patterns


def _denied_by_not_action(document: dict[str, Any], action: str) -> bool:
    """True when a NotAction deny covers the action on every resource (a ceiling)."""
    for statement in document.get("Statement", []):
        if (
            statement.get("Effect") == "Deny"
            and "NotAction" in statement
            and "NotResource" not in statement
            and not any(_matches(pattern, action) for pattern in statement["NotAction"])
        ):
            return True
    return False


def _matches(pattern: str, action: str) -> bool:
    return re.fullmatch(re.escape(pattern).replace(r"\*", ".*"), action, re.IGNORECASE) is not None


def contract_gaps(
    contract: dict[str, Any], *, account_id: str = "123456789012", region: str = "us-east-1"
) -> list[str]:
    """Observed actions the current role ceiling or session scope would not allow.

    This checks action coverage; the conditions and resources on each grant are
    checked against the live role by the IAM-simulation preflight.
    """
    ceiling = build_nova_apply_role_policy(
        f"arn:aws:iam::{account_id}:role/davdeployNovaApply-00000000-0000-4000-8000-000000000000"
    )
    session = blueprint_apply_access_policy(
        account_id=account_id,
        region=region,
        scope=BlueprintApplyScope(name_suffix="0" * 20, project_tag="sha256:" + "0" * 64),
    ).document
    ceiling_allows = _allowed_patterns(ceiling)
    session_allows = _allowed_patterns(session)
    gaps = []
    for call in contract["calls"]:
        action = call["action"]
        if _denied_by_not_action(ceiling, action) or not any(_matches(p, action) for p in ceiling_allows):
            gaps.append(f"{contract['shape']}: role ceiling does not allow {action} (via {call['via']})")
        if not any(_matches(p, action) for p in session_allows):
            gaps.append(f"{contract['shape']}: session scope does not allow {action} (via {call['via']})")
    return gaps
