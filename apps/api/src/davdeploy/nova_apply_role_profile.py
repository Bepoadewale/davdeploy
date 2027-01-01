"""Strict, read-only verification for the customer Nova apply-role profile."""

from __future__ import annotations

import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any
from urllib.parse import unquote

from davdeploy.customer_builds import BUILDS_POLICY_PREFIX, builds_policy_arn
from davdeploy.nova_apply_access import (
    APPLY_ROLE_ACCESS_TAG,
    APPLY_ROLE_POLICY_NAME,
    CONTAINER_POLICY_PREFIX,
    DYNAMODB_KEY_ACTIONS,
    DYNAMODB_MANAGED_KEY_ALIAS,
    EC2_READ_ACTIONS,
    IDENTITY_POLICY_PREFIX,
    KUBERNETES_POLICY_PREFIX,
    LAMBDA_KEY_ACTIONS,
    LAMBDA_MANAGED_KEY_ALIAS,
    NOVA_APPLY_ROLE_PROFILE_VERSION,
    RDS_KEY_ACTIONS,
    RDS_SECRET_ACTIONS,
    RDS_SERVICE_NAME,
    RDS_STAR_READ_ACTIONS,
    RELATIONAL_STAR_SCOPE_ACTIONS,
    SECRETS_POLICY_PREFIX,
    SPEND_POLICY_PREFIX,
    STAR_SCOPE_ACTIONS,
    VM_POLICY_PREFIX,
    NovaApplyAccessPolicyError,
    blueprint_simulation_targets,
    build_nova_apply_builds_policy,
    build_nova_apply_container_policy,
    build_nova_apply_identity_policy,
    build_nova_apply_kubernetes_policy,
    build_nova_apply_role_policy,
    build_nova_apply_secrets_policy,
    build_nova_apply_spend_policy,
    build_nova_apply_vm_policy,
    container_policy_arn,
    container_simulation_targets,
    identity_policy_arn,
    kubernetes_policy_arn,
    kubernetes_simulation_targets,
    secrets_policy_arn,
    spend_policy_arn,
    static_site_simulation_targets,
    vm_policy_arn,
    vm_simulation_targets,
)


class NovaApplyRoleProfileError(ValueError):
    """The assumed customer role does not match the reviewed apply profile."""


class NovaApplyRoleOutdatedError(NovaApplyRoleProfileError):
    """The role's maximum policy is not the current profile: one stack update fixes it."""

    def __init__(self, message: str, *, missing_actions: list[str]):
        super().__init__(message)
        self.missing_actions = missing_actions


class NovaApplyPermissionGapError(NovaApplyRoleProfileError):
    """IAM simulation denied part of the approved scope; ``missing`` lists every gap."""

    def __init__(self, message: str, *, missing: list[dict[str, str]]):
        super().__init__(message)
        self.missing = missing


# IAM simulations run at once by a permission preflight; IAM throttles well above this.
_SIMULATION_WORKERS = 6
# Resources with the same context share one simulation, up to this many.
_SIMULATION_BATCH = 20
# SimulatePrincipalPolicy's limit on ActionNames times ResourceArns.
_SIMULATION_PAIRS = 1000

def _policy_actions(document: dict[str, Any]) -> set[str]:
    statements = document.get("Statement") if isinstance(document, dict) else None
    statements = [statements] if isinstance(statements, dict) else statements or []
    found: set[str] = set()
    for statement in statements:
        if isinstance(statement, dict) and statement.get("Effect") == "Allow":
            actions = statement.get("Action")
            found.update([actions] if isinstance(actions, str) else [a for a in actions or [] if isinstance(a, str)])
    return found


@dataclass(frozen=True)
class NovaApplyRoleProfile:
    account_id: str
    role_arn: str
    version: str
    sha256: str
    simulated_action_resource_pairs: int


def _document(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(unquote(value))
        except json.JSONDecodeError as error:
            raise NovaApplyRoleProfileError("role policy document is not valid JSON") from error
        if isinstance(parsed, dict):
            return parsed
    raise NovaApplyRoleProfileError("role policy document is not an object")


def _canonical(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _canonical(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        values = [_canonical(item) for item in value]
        return sorted(values, key=lambda item: json.dumps(item, sort_keys=True))
    return value


def _policy_names(iam: Any, operation: str, role_name: str) -> list[str]:
    method = getattr(iam, operation, None)
    if not callable(method):
        raise NovaApplyRoleProfileError("role policy listing is unavailable")
    marker = None
    names: list[str] = []
    for _ in range(100):
        kwargs = {"RoleName": role_name}
        if marker:
            kwargs["Marker"] = marker
        response = method(**kwargs)
        if not isinstance(response, dict):
            raise NovaApplyRoleProfileError("role policy listing response is invalid")
        key = "PolicyNames" if operation == "list_role_policies" else "AttachedPolicies"
        items = response.get(key)
        if not isinstance(items, list):
            raise NovaApplyRoleProfileError("role policy listing response is invalid")
        for item in items:
            name = item if isinstance(item, str) else item.get("PolicyName") if isinstance(item, dict) else None
            if not isinstance(name, str) or not name:
                raise NovaApplyRoleProfileError("role policy listing item is invalid")
            names.append(name)
        if response.get("IsTruncated") is not True:
            return sorted(names)
        marker = response.get("Marker")
        if not isinstance(marker, str) or not marker:
            raise NovaApplyRoleProfileError("role policy pagination is invalid")
    raise NovaApplyRoleProfileError("role policy listing exceeded its page limit")


def _add_prefix_scope_targets(
    statement: dict[str, Any],
    role_arn: str,
    actions_by_resource: dict[str, set[str]],
    context_by_resource: dict[str, dict[str, str]],
    *,
    region: str | None,
) -> bool:
    """Record concrete probes for a prefix-mode (ADR-015) statement; False if it is not one."""
    expanded = blueprint_simulation_targets(statement, role_arn=role_arn)
    if (
        expanded is None
        and statement.get("Action") == STAR_SCOPE_ACTIONS
        and statement.get("Resource") == "*"
        and not statement.get("Condition")
        and region is not None
    ):
        # Read-only calls AWS evaluates against "*". The managed-key calls
        # DynamoDB makes as the caller name an in-region key, so probe one (the
        # regional deny exempts no "*" key call); the ceiling needs kms:ViaService.
        account = role_arn.split(":")[4]
        expanded = [
            ("*", frozenset(action for action in STAR_SCOPE_ACTIONS if not action.startswith("kms:")), {}),
            (f"arn:aws:kms:{region}:{account}:key/{_KEY_PROBE}", DYNAMODB_KEY_ACTIONS,
             {"kms:ViaService": f"dynamodb.{region}.amazonaws.com"}),
            # Lambda's environment-variable encryption with its managed key.
            (f"arn:aws:kms:{region}:{account}:key/{_LAMBDA_KEY_PROBE}", LAMBDA_KEY_ACTIONS,
             {"kms:ViaService": f"lambda.{region}.amazonaws.com",
              "kms:ResourceAliases": [LAMBDA_MANAGED_KEY_ALIAS]}),
            # The provider's own read of the managed key, with no calling service.
            (f"arn:aws:kms:{region}:{account}:key/{_DIRECT_KEY_PROBE}", frozenset({"kms:DescribeKey"}),
             {"kms:ResourceAliases": [DYNAMODB_MANAGED_KEY_ALIAS]}),
        ]
    if (
        expanded is None
        and statement.get("Action") == RELATIONAL_STAR_SCOPE_ACTIONS
        and statement.get("Resource") == "*"
        and not statement.get("Condition")
        and region is not None
    ):
        # The PostgreSQL blueprint's "*" reads, and the managed-secret and
        # managed-key calls RDS and Secrets Manager make as the caller.
        account = role_arn.split(":")[4]
        expanded = [
            ("*", frozenset(EC2_READ_ACTIONS | RDS_STAR_READ_ACTIONS
                            | {"logs:DescribeLogGroups", "sts:GetCallerIdentity"}), {}),
            (f"arn:aws:secretsmanager:{region}:{account}:secret:rds!cluster-{_KEY_PROBE}", RDS_SECRET_ACTIONS,
             {"aws:CalledVia": [RDS_SERVICE_NAME]}),
            (f"arn:aws:kms:{region}:{account}:key/{_RDS_KEY_PROBE}", RDS_KEY_ACTIONS,
             {"kms:ViaService": f"rds.{region}.amazonaws.com"}),
            (f"arn:aws:kms:{region}:{account}:key/{_SECRET_KEY_PROBE}", RDS_KEY_ACTIONS,
             {"kms:ViaService": f"secretsmanager.{region}.amazonaws.com"}),
            (f"arn:aws:kms:{region}:{account}:key/{_LAMBDA_KEY_PROBE}", LAMBDA_KEY_ACTIONS,
             {"kms:ViaService": f"lambda.{region}.amazonaws.com",
              "kms:ResourceAliases": [LAMBDA_MANAGED_KEY_ALIAS]}),
        ]
    if expanded is None:
        return False
    for resource, concrete, context in expanded:
        actions_by_resource.setdefault(resource, set()).update(concrete)
        context_by_resource.setdefault(resource, {}).update(context)
    return True


_KEY_PROBE = "00000000-0000-4000-8000-000000000000"
_DIRECT_KEY_PROBE = "00000000-0000-4000-8000-000000000001"
_LAMBDA_KEY_PROBE = "00000000-0000-4000-8000-000000000002"
_RDS_KEY_PROBE = "00000000-0000-4000-8000-000000000003"
_SECRET_KEY_PROBE = "00000000-0000-4000-8000-000000000004"


def _session_region(statements: list[Any]) -> str | None:
    """The one region every regional ARN in a prefix-mode scope names, if any."""
    regions = {
        match.group(1)
        for statement in statements if isinstance(statement, dict)
        for resource in ([statement.get("Resource")] if isinstance(statement.get("Resource"), str)
                         else statement.get("Resource") or [])
        if isinstance(resource, str)
        for match in [re.match(r"arn:aws:(?:dynamodb|lambda|logs|sqs):([a-z0-9-]+):\d{12}:", resource)]
        if match
    }
    return regions.pop() if len(regions) == 1 else None


def _session_statements(session_policy: object) -> list[Any]:
    statements = session_policy.get("Statement") if isinstance(session_policy, dict) else None
    if (
        not isinstance(session_policy, dict)
        or session_policy.get("Version") != "2012-10-17"
        or not isinstance(statements, list)
        or not statements
    ):
        raise NovaApplyRoleProfileError("approved apply permission scope is invalid")
    return statements


def _context_entries(
    resource: str, context: dict[str, str | list[str]], account_id: str
) -> list[dict[str, Any]]:
    values: dict[str, str | list[str]] = dict(context)
    if resource.startswith("arn:aws:s3:::"):
        values["aws:ResourceAccount"] = account_id
    return [
        {"ContextKeyName": key, "ContextKeyValues": list(value), "ContextKeyType": "stringList"}
        if isinstance(value, list)
        else {"ContextKeyName": key, "ContextKeyValues": [value], "ContextKeyType": "string"}
        for key, value in sorted(values.items())
    ]


# For a "*" probe of a create action (acm:RequestCertificate), IAM reports the
# action's own resource template instead of "*".
_IAM_RESOURCE_TEMPLATE = re.compile(r"arn:\$\{Partition\}:[a-z0-9-]+:\$region:\$\{Account\}:[a-z-]+/\*")


def _same_resource(evaluated: object, resource: str) -> bool:
    return evaluated == resource or (
        resource == "*" and isinstance(evaluated, str) and _IAM_RESOURCE_TEMPLATE.fullmatch(evaluated) is not None
    )


def _record_simulation_result(
    result: dict[str, Any],
    resource: str,
    remaining: set[str],
    verified: list[tuple[str, str]],
    missing: list[dict[str, str]],
) -> None:
    """File one simulation result as verified or missing; keep going so every gap is reported."""
    action = result.get("EvalActionName")
    if not isinstance(action, str) or action not in remaining or not _same_resource(
        result.get("EvalResourceName"), resource
    ):
        raise NovaApplyRoleProfileError("IAM permission simulation response is invalid")
    remaining.remove(action)
    decision = result.get("EvalDecision")
    if decision != "allowed" or result.get("MissingContextValues") not in (None, []):
        missing.append({
            "action": action,
            "resource": resource,
            "decision": decision if isinstance(decision, str) else "unknown",
        })
        return
    verified.append((resource, action))


def _record_batch_result(
    result: dict[str, Any],
    needed: dict[str, set[str]],
    remaining: dict[str, set[str]],
    verified: list[tuple[str, str]],
    missing: list[dict[str, str]],
) -> None:
    """File one action's per-resource results from a simulation of several resources.

    IAM evaluates every action against every resource; only the pairs the plan needs count.
    """
    action = result.get("EvalActionName")
    specific = result.get("ResourceSpecificResults")
    if not isinstance(action, str) or not isinstance(specific, list):
        raise NovaApplyRoleProfileError("IAM permission simulation response is invalid")
    named = [item.get("EvalResourceName") if isinstance(item, dict) else None for item in specific]
    if sorted(map(str, named)) != sorted(needed) or len(set(named)) != len(named):
        raise NovaApplyRoleProfileError("IAM permission simulation response is invalid")
    # The action's own MissingContextValues combines every resource in the call; each
    # resource's list is its own (a single-resource simulation reports the same list).
    for item, resource in zip(specific, named, strict=True):
        if action not in needed[resource]:
            continue
        if action not in remaining[resource]:
            raise NovaApplyRoleProfileError("IAM permission simulation response is invalid")
        remaining[resource].remove(action)
        decision = item.get("EvalResourceDecision")
        if decision != "allowed" or item.get("MissingContextValues") not in (None, []):
            missing.append({
                "action": action,
                "resource": resource,
                "decision": decision if isinstance(decision, str) else "unknown",
            })
        else:
            verified.append((resource, action))


class _MixedAuthorization(Exception):
    """IAM refused to simulate these actions together; simulate them by action set."""


def _mixed_authorization(error: Exception) -> bool:
    response = getattr(error, "response", None)
    details = response.get("Error", {}) if isinstance(response, dict) else {}
    return details.get("Code") == "InvalidInput" and "different authorization" in str(details.get("Message", ""))


def _record_simulation_page(
    response: Any,
    needed: dict[str, set[str]],
    remaining: dict[str, set[str]],
    verified: list[tuple[str, str]],
    missing: list[dict[str, str]],
) -> None:
    """File one page of simulation results, for one resource or several."""
    results = response.get("EvaluationResults") if isinstance(response, dict) else None
    if not isinstance(results, list):
        raise NovaApplyRoleProfileError("IAM permission simulation response is invalid")
    for result in results:
        if not isinstance(result, dict):
            raise NovaApplyRoleProfileError("IAM permission simulation response is invalid")
        if len(needed) == 1:
            (resource,) = needed
            _record_simulation_result(result, resource, remaining[resource], verified, missing)
        else:
            _record_batch_result(result, needed, remaining, verified, missing)


def _simulation_batches(
    actions_by_resource: dict[str, set[str]],
    context_by_resource: dict[str, dict[str, Any]],
    account_id: str,
) -> list[tuple[list[str], list[dict[str, Any]]]]:
    """Group resources that share a context; "*" is always alone."""
    groups: dict[str, tuple[list[str], list[dict[str, Any]]]] = {}
    for resource in sorted(actions_by_resource):
        entries = _context_entries(resource, context_by_resource.get(resource, {}), account_id)
        key = resource if resource == "*" else json.dumps(entries, sort_keys=True)
        groups.setdefault(key, ([], entries))[0].append(resource)
    batches: list[tuple[list[str], list[dict[str, Any]]]] = []
    for resources, entries in groups.values():
        batch: list[str] = []
        actions: set[str] = set()
        for resource in resources:
            wanted = actions | actions_by_resource[resource]
            # IAM refuses a simulation whose actions times resources exceed 1,000.
            if batch and (len(batch) >= _SIMULATION_BATCH or len(wanted) * (len(batch) + 1) > _SIMULATION_PAIRS):
                batches.append((batch, entries))
                batch, wanted = [], set(actions_by_resource[resource])
            batch.append(resource)
            actions = wanted
        if batch:
            batches.append((batch, entries))
    return batches


def _seed_container_targets(
    session_policy: dict[str, Any],
    statements: list[Any],
    role_arn: str,
    layers: list[tuple[dict[str, set[str]], dict[str, dict[str, Any]]]],
) -> list[Any]:
    """Probe a container or static website session as a whole; return the statements left to probe.

    A resource probed under two contexts (a role passed to two services, say) goes into a
    further layer, simulated on its own, so neither context replaces the other.
    """
    container = container_simulation_targets(session_policy, role_arn=role_arn)
    if container is None:
        container = static_site_simulation_targets(session_policy, role_arn=role_arn)
    if container is None:
        container = vm_simulation_targets(session_policy, role_arn=role_arn)
    if container is None:
        container = kubernetes_simulation_targets(session_policy, role_arn=role_arn)
    if container is None:
        return statements
    for resource, concrete, context in container:
        layer = next((layer for layer in layers if _fits(layer[1].get(resource), context)), None)
        if layer is None:
            layer = ({}, {})
            layers.append(layer)
        layer[0].setdefault(resource, set()).update(concrete)
        layer[1].setdefault(resource, {}).update(context)
    return []


def _fits(known: dict[str, Any] | None, context: dict[str, Any]) -> bool:
    """Whether a probe's context agrees with the one its resource already has (or has none)."""
    return known is None or all(known.get(key, value) == value for key, value in context.items()) and all(
        context.get(key, value) == value for key, value in known.items())


@dataclass(frozen=True)
class _Simulator:
    """Simulate a plan's resources against the deploy role, a batch at a time."""

    simulate: Any
    role_arn: str
    boundary: str
    actions_by_resource: dict[str, set[str]]

    def batch(
        self, batch: tuple[list[str], list[dict[str, Any]]],
    ) -> tuple[list[tuple[str, str]], list[dict[str, str]]]:
        resources, entries = batch
        try:
            return self.resources(resources, entries)
        except _MixedAuthorization:
            pass
        # Some actions need different authorization information (API Gateway's path actions
        # and its tagging, for one): simulate each set of actions on its own.
        by_actions: dict[tuple[str, ...], list[str]] = {}
        for resource in resources:
            by_actions.setdefault(tuple(sorted(self.actions_by_resource[resource])), []).append(resource)
        verified: list[tuple[str, str]] = []
        missing: list[dict[str, str]] = []
        for group in by_actions.values():
            found, gaps = self.resources(group, entries)
            verified.extend(found)
            missing.extend(gaps)
        return verified, missing

    def resources(
        self, resources: list[str], entries: list[dict[str, Any]]
    ) -> tuple[list[tuple[str, str]], list[dict[str, str]]]:
        needed = {resource: set(self.actions_by_resource[resource]) for resource in resources}
        actions = sorted(set().union(*needed.values()))
        verified: list[tuple[str, str]] = []
        missing: list[dict[str, str]] = []
        marker: str | None = None
        seen_markers: set[str] = set()
        remaining = {resource: set(wanted) for resource, wanted in needed.items()}
        for _ in range(100):
            request: dict[str, Any] = {
                "PolicySourceArn": self.role_arn,
                "ActionNames": actions,
                "ResourceArns": resources,
                "PermissionsBoundaryPolicyInputList": [self.boundary],
                "MaxItems": 1000,
            }
            if entries:
                request["ContextEntries"] = entries
            if marker:
                request["Marker"] = marker
            try:
                response = self.simulate(**request)
            except Exception as error:
                if _mixed_authorization(error) and len({frozenset(item) for item in needed.values()}) > 1:
                    raise _MixedAuthorization from error
                raise NovaApplyRoleProfileError("IAM permission simulation failed") from error
            _record_simulation_page(response, needed, remaining, verified, missing)
            if response.get("IsTruncated") is not True:
                break
            marker = response.get("Marker")
            if not isinstance(marker, str) or not marker or marker in seen_markers:
                raise NovaApplyRoleProfileError("IAM permission simulation pagination is invalid")
            seen_markers.add(marker)
        else:
            raise NovaApplyRoleProfileError("IAM permission simulation exceeded its page limit")
        if any(remaining.values()):
            raise NovaApplyRoleProfileError("IAM permission simulation omitted plan actions")
        return verified, missing


def _simulate_plan_permissions(
    iam: Any, *, role_arn: str, account_id: str, session_policy: dict[str, Any]
) -> list[tuple[str, str]]:
    """Fail closed unless IAM simulates every plan-scoped allow as effective."""
    statements = _session_statements(session_policy)
    region = _session_region(statements)

    actions_by_resource: dict[str, set[str]] = {}
    context_by_resource: dict[str, dict[str, Any]] = {}
    layers = [(actions_by_resource, context_by_resource)]
    statements = _seed_container_targets(session_policy, statements, role_arn, layers)
    for statement in statements:
        if not isinstance(statement, dict):
            raise NovaApplyRoleProfileError("approved apply permission scope is invalid")
        if statement.get("Effect") != "Allow":
            continue
        if _add_prefix_scope_targets(
            statement, role_arn, actions_by_resource, context_by_resource, region=region
        ):
            continue
        action_value = statement.get("Action")
        resource_value = statement.get("Resource")
        actions = [action_value] if isinstance(action_value, str) else action_value
        resources = [resource_value] if isinstance(resource_value, str) else resource_value
        if not isinstance(actions, list) or not actions or not all(
            isinstance(action, str) and action and "*" not in action for action in actions
        ):
            raise NovaApplyRoleProfileError("approved apply action scope is invalid")
        if actions == ["sts:GetCallerIdentity"] and resources == ["*"]:
            continue
        if not isinstance(resources, list) or not resources or not all(
            isinstance(resource, str)
            and resource.startswith("arn:")
            and "*" not in resource
            for resource in resources
        ):
            raise NovaApplyRoleProfileError("approved apply resource scope is invalid")
        for resource in resources:
            actions_by_resource.setdefault(resource, set()).update(actions)
    if not actions_by_resource:
        raise NovaApplyRoleProfileError("approved apply permission scope has no resources")

    simulate = getattr(iam, "simulate_principal_policy", None)
    if not callable(simulate):
        raise NovaApplyRoleProfileError("IAM permission simulation is unavailable")
    boundary = json.dumps(session_policy, sort_keys=True, separators=(",", ":"))

    # Resources with the same context share a simulation (IAM reports each resource's
    # decision separately), and a few simulations run at once: a large plan
    # simulated one resource at a time took most of the API's 29-second limit.
    work = [
        (_Simulator(simulate, role_arn, boundary, actions), batch)
        for actions, contexts in layers
        for batch in _simulation_batches(actions, contexts, account_id)
    ]
    with ThreadPoolExecutor(max_workers=_SIMULATION_WORKERS) as pool:
        outcomes = list(pool.map(lambda job: job[0].batch(job[1]), work))
    verified = [entry for found, _ in outcomes for entry in found]
    missing = [entry for _, gaps in outcomes for entry in gaps]
    if missing:
        raise NovaApplyPermissionGapError(
            "customer apply role does not allow the exact approved plan scope",
            missing=sorted(missing, key=lambda item: (item["action"], item["resource"])),
        )
    return sorted(verified)


def _verify_container_policy(
    iam: Any, role_name: str, role_arn: str, account_id: str, connection_id: str
) -> None:
    """The only attached policies are the stack's container, virtual machine, Kubernetes, spend, secrets and
    sign-in policies, exactly."""
    if sorted(_policy_names(iam, "list_attached_role_policies", role_name)) != sorted(
        [CONTAINER_POLICY_PREFIX + connection_id, VM_POLICY_PREFIX + connection_id,
         KUBERNETES_POLICY_PREFIX + connection_id, SPEND_POLICY_PREFIX + connection_id,
         SECRETS_POLICY_PREFIX + connection_id, IDENTITY_POLICY_PREFIX + connection_id,
         BUILDS_POLICY_PREFIX + connection_id]
    ):
        raise NovaApplyRoleOutdatedError(
            "dedicated customer apply role managed policies differ from profile",
            missing_actions=[],
        )
    for arn, expected, kind in (
        (container_policy_arn(account_id, connection_id), build_nova_apply_container_policy(role_arn), "container"),
        (vm_policy_arn(account_id, connection_id), build_nova_apply_vm_policy(role_arn), "virtual machine"),
        (kubernetes_policy_arn(account_id, connection_id), build_nova_apply_kubernetes_policy(role_arn), "Kubernetes"),
        (spend_policy_arn(account_id, connection_id), build_nova_apply_spend_policy(role_arn), "spend alerts"),
        (secrets_policy_arn(account_id, connection_id), build_nova_apply_secrets_policy(role_arn), "application secrets"),
        (identity_policy_arn(account_id, connection_id), build_nova_apply_identity_policy(role_arn), "user sign-in"),
        (builds_policy_arn(account_id, connection_id), build_nova_apply_builds_policy(role_arn), "customer builds"),
    ):
        try:
            policy = iam.get_policy(PolicyArn=arn)["Policy"]
            version = iam.get_policy_version(PolicyArn=arn, VersionId=policy["DefaultVersionId"])
            document = _document(version["PolicyVersion"]["Document"])
        except NovaApplyRoleProfileError:
            raise
        except Exception as error:
            raise NovaApplyRoleProfileError(f"dedicated customer apply {kind} policy is unavailable") from error
        if _canonical(document) != _canonical(expected):
            raise NovaApplyRoleOutdatedError(
                f"dedicated customer apply {kind} policy differs from profile",
                missing_actions=sorted(_policy_actions(expected) - _policy_actions(document)),
            )


def verify_nova_apply_role_profile(
    iam: Any,
    *,
    account_id: str,
    connection_id: str,
    broker_role_arn: str,
    external_id: str,
    session_policy: dict[str, Any],
) -> NovaApplyRoleProfile:
    """Verify the exact trust, ownership tags, and fixed maximum role policy."""
    if (
        not isinstance(account_id, str)
        or re.fullmatch(r"\d{12}", account_id) is None
        or not isinstance(connection_id, str)
        or re.fullmatch(r"[A-Za-z0-9-]{8,40}", connection_id) is None
        or not isinstance(broker_role_arn, str)
        or re.fullmatch(r"arn:aws:iam::\d{12}:role/.+", broker_role_arn) is None
        or not isinstance(external_id, str)
        or not external_id
    ):
        raise NovaApplyRoleProfileError("trusted apply role verification input is invalid")
    expected_arn = f"arn:aws:iam::{account_id}:role/davdeployNovaApply-{connection_id}"
    expected_name = f"davdeployNovaApply-{connection_id}"
    try:
        role_response = iam.get_role(RoleName=expected_name)
    except Exception as error:
        raise NovaApplyRoleProfileError("dedicated customer apply role is unavailable") from error
    role = role_response.get("Role") if isinstance(role_response, dict) else None
    if not isinstance(role, dict):
        raise NovaApplyRoleProfileError("dedicated customer apply role response is invalid")
    if (
        role.get("Arn") != expected_arn
        or role.get("RoleName") != expected_name
        or role.get("Path") != "/"
        or role.get("MaxSessionDuration") != 3600
        or role.get("PermissionsBoundary") is not None
    ):
        raise NovaApplyRoleProfileError("dedicated customer apply role identity differs from profile")
    tags = role.get("Tags")
    if not isinstance(tags, list):
        raise NovaApplyRoleProfileError("dedicated customer apply role tags are invalid")
    tag_map = {
        item.get("Key"): item.get("Value")
        for item in tags
        if isinstance(item, dict)
    }
    expected_tags = {
        "ManagedBy": "davdeploy",
        "ConnectionId": connection_id,
        "Access": APPLY_ROLE_ACCESS_TAG,
    }
    if len(tags) != len(expected_tags) or tag_map != expected_tags:
        raise NovaApplyRoleProfileError("dedicated customer apply role ownership tags differ")

    trust = _document(role.get("AssumeRolePolicyDocument"))
    trust_statements = trust.get("Statement")
    if isinstance(trust_statements, dict):
        trust_statements = [trust_statements]
    expected_trust = {
        "Effect": "Allow",
        "Principal": {"AWS": broker_role_arn},
        "Action": "sts:AssumeRole",
        "Condition": {"StringEquals": {"sts:ExternalId": external_id}},
    }
    if (
        trust.get("Version") != "2012-10-17"
        or set(trust) != {"Version", "Statement"}
        or trust_statements != [expected_trust]
    ):
        raise NovaApplyRoleProfileError("dedicated customer apply role trust differs from profile")

    _verify_container_policy(iam, expected_name, expected_arn, account_id, connection_id)
    if _policy_names(iam, "list_role_policies", expected_name) != [APPLY_ROLE_POLICY_NAME]:
        raise NovaApplyRoleProfileError("dedicated customer apply role inline policy set differs")
    policy_response = iam.get_role_policy(
        RoleName=expected_name, PolicyName=APPLY_ROLE_POLICY_NAME
    )
    policy_document = _document(
        policy_response.get("PolicyDocument") if isinstance(policy_response, dict) else None
    )
    try:
        expected_policy = build_nova_apply_role_policy(expected_arn)
    except NovaApplyAccessPolicyError as error:
        raise NovaApplyRoleProfileError("dedicated apply policy profile is invalid") from error
    if _canonical(policy_document) != _canonical(expected_policy):
        raise NovaApplyRoleOutdatedError(
            "dedicated customer apply role policy differs from profile",
            missing_actions=sorted(_policy_actions(expected_policy) - _policy_actions(policy_document)),
        )

    simulated_pairs = _simulate_plan_permissions(
        iam,
        role_arn=expected_arn,
        account_id=account_id,
        session_policy=session_policy,
    )

    redacted_trust = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"AWS": broker_role_arn},
                "Action": "sts:AssumeRole",
                "Condition": {"StringEquals": {"sts:ExternalId": "<connection-external-id>"}},
            }
        ],
    }
    profile_digest = hashlib.sha256(
        json.dumps(
            {
                "version": NOVA_APPLY_ROLE_PROFILE_VERSION,
                "role_arn": expected_arn,
                "tags": expected_tags,
                "max_session_duration": 3600,
                "permissions_boundary": None,
                "managed_policy_arns": sorted([container_policy_arn(account_id, connection_id),
                                               vm_policy_arn(account_id, connection_id),
                                               kubernetes_policy_arn(account_id, connection_id)]),
                "kubernetes_policy": _canonical(build_nova_apply_kubernetes_policy(expected_arn)),
                "container_policy": _canonical(build_nova_apply_container_policy(expected_arn)),
                "vm_policy": _canonical(build_nova_apply_vm_policy(expected_arn)),
                "trust": _canonical(redacted_trust),
                "inline_policy_name": APPLY_ROLE_POLICY_NAME,
                "inline_policy": _canonical(policy_document),
                "simulated_action_resource_pairs": simulated_pairs,
                "session_policy_sha256": hashlib.sha256(
                    json.dumps(session_policy, sort_keys=True, separators=(",", ":")).encode()
                ).hexdigest(),
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    return NovaApplyRoleProfile(
        account_id=account_id,
        role_arn=expected_arn,
        version=NOVA_APPLY_ROLE_PROFILE_VERSION,
        sha256=profile_digest,
        simulated_action_resource_pairs=len(simulated_pairs),
    )
