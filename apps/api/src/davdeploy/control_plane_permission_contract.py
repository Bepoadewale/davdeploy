"""Observed-permission contract for DavDeploy's own protected Terraform apply.

A protected control-plane apply that fails on permissions may already have
changed resources, so its permission gaps must be caught in CI instead. A
recorded apply's CloudTrail calls (``scripts/control_plane_observed_permissions.py``)
are checked against the apply role's policies in
``infrastructure/terraform/terraform-operations-bootstrap/main.tf`` plus the
AWS-managed ``ReadOnlyAccess`` policy that role also carries.

Calls authorized by a resource policy instead (a KMS key policy, say) carry a
reviewed ``granted_by`` note in the contract; nothing else is exempt.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from davdeploy.nova_permission_contract import ObservedCall, cloudtrail_iam_action

REPOSITORY = Path(__file__).resolve().parents[4]
BOOTSTRAP = REPOSITORY / "infrastructure" / "terraform" / "terraform-operations-bootstrap" / "main.tf"
CONTRACT_DIRECTORY = REPOSITORY / "contracts" / "control-plane-permissions"
CONTRACT_VERSION = 1
APPLY_ROLE_NAME = "davdeploy-terraform-apply-github"
# The apply role's own policies, by Terraform block (see the bootstrap root).
APPLY_POLICY_BLOCKS = (
    ('resource "aws_iam_policy"', "apply_runtime_config"),
    ('data "aws_iam_policy_document"', "apply_backend"),
    ('data "aws_iam_policy_document"', "apply_control_plane"),
)
# ReadOnlyAccess grants these read verbs across services (approximated by prefix).
_READ_ONLY_PREFIXES = ("Get", "List", "Describe", "BatchGet", "Head", "Lookup", "Search")
_ACTION_TOKEN = re.compile(r'"([a-z0-9-]+:[A-Za-z0-9*]+)"')


class ControlPlaneContractError(ValueError):
    """The bootstrap policies or a contract file could not be read."""


def _block(text: str, kind: str, name: str) -> str:
    start = text.find(f'{kind} "{name}" {{')
    if start < 0:
        raise ControlPlaneContractError(f"bootstrap block {kind} {name} was not found")
    depth, index = 0, text.index("{", start)
    for position in range(index, len(text)):
        if text[position] == "{":
            depth += 1
        elif text[position] == "}":
            depth -= 1
            if depth == 0:
                return text[index : position + 1]
    raise ControlPlaneContractError(f"bootstrap block {kind} {name} is unterminated")


def apply_role_allowed_actions(bootstrap: Path = BOOTSTRAP) -> list[str]:
    """Every action pattern the apply role's own policies allow."""
    text = bootstrap.read_text()
    patterns: set[str] = set()
    for kind, name in APPLY_POLICY_BLOCKS:
        block = _block(text, kind, name)
        if re.search(r'effect\s*=\s*"Deny"|Effect\s*=\s*"Deny"', block):
            raise ControlPlaneContractError(f"{name} has a deny statement; extend the checker before relying on it")
        patterns.update(_ACTION_TOKEN.findall(block))
    return sorted(patterns)


def observed_role_calls(events: list[dict[str, Any]], role_name: str = APPLY_ROLE_NAME) -> list[ObservedCall]:
    found: set[ObservedCall] = set()
    for event in events:
        identity = event.get("userIdentity") if isinstance(event, dict) else None
        arn = identity.get("arn") if isinstance(identity, dict) else None
        if not isinstance(arn, str) or f":assumed-role/{role_name}/" not in arn:
            continue
        action = cloudtrail_iam_action(event)
        if action is None:
            continue
        invoked_by = identity.get("invokedBy")
        found.add(ObservedCall(action, invoked_by if isinstance(invoked_by, str) and invoked_by else "caller"))
    return sorted(found, key=lambda call: (call.action, call.via))


def _matches(pattern: str, action: str) -> bool:
    return re.fullmatch(re.escape(pattern).replace(r"\*", ".*"), action, re.IGNORECASE) is not None


def _read_only(action: str) -> bool:
    return action.split(":", 1)[1].startswith(_READ_ONLY_PREFIXES)


def load_contracts(directory: Path = CONTRACT_DIRECTORY) -> list[dict[str, Any]]:
    contracts = []
    for path in sorted(directory.glob("*.json")):
        document = json.loads(path.read_text())
        calls = document.get("calls") if isinstance(document, dict) else None
        if (
            not isinstance(document, dict)
            or document.get("contract_version") != CONTRACT_VERSION
            or document.get("name") != path.stem
            or not isinstance(calls, list)
            or not calls
            or not all(
                isinstance(call, dict) and isinstance(call.get("action"), str) and isinstance(call.get("via"), str)
                and (call.get("granted_by") is None or isinstance(call.get("granted_by"), str))
                for call in calls
            )
        ):
            raise ControlPlaneContractError(f"{path.name} is not a valid control-plane permission contract")
        contracts.append(document)
    return contracts


def contract_gaps(contract: dict[str, Any], allowed: list[str]) -> list[str]:
    gaps = []
    for call in contract["calls"]:
        action = call["action"]
        if call.get("granted_by") or _read_only(action) or any(_matches(p, action) for p in allowed):
            continue
        gaps.append(f"{contract['name']}: apply role does not allow {action} (via {call['via']})")
    return gaps
