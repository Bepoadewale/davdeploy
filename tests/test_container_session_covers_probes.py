"""Every probe the permission check runs for a container session is allowed by that session.

Push 3 of the deploy-on-push live check (artifact ecd1210c) failed its permission check with
PERMISSION_GAP for sts:GetCallerIdentity: #968 dropped the action from the container session
while the probe list kept asking for it, so every container deploy waited on a gap no role update
could close. This evaluates the probes against the session offline, for each add-on combination.
"""
from __future__ import annotations

import fnmatch
import itertools

import pytest
from davdeploy.nova_apply_access import (
    BlueprintApplyScope,
    _container_scope_policy,
    container_simulation_targets,
)

ACCOUNT = "654654474502"
ROLE = f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-3964addb-9f00-4c87-b829-2c3cd3b0b48c"
SUFFIX = "c17534630b5dfcafebe9"


def _listed(value) -> list[str]:
    return value if isinstance(value, list) else [value]


def _matches(patterns, value: str) -> bool:
    return any(fnmatch.fnmatchcase(value.lower(), pattern.lower()) for pattern in _listed(patterns))


def _condition_holds(condition: dict, context: dict[str, str]) -> bool:
    for operator, clauses in condition.items():
        if_exists = operator.endswith("IfExists")
        base = operator.removesuffix("IfExists")
        for key, expected in clauses.items():
            if key not in context:
                if not if_exists:
                    return False
                continue
            actual = context[key]
            if base in ("StringEquals", "ArnEquals"):
                ok = actual in _listed(expected)
            elif base in ("StringLike", "ArnLike"):
                ok = _matches(expected, actual)
            else:
                raise AssertionError(f"the evaluator does not know {operator}")
            if not ok:
                return False
    return True


def _allows(policy: dict, action: str, resource: str, context: dict[str, str]) -> bool:
    allowed = False
    for statement in policy["Statement"]:
        if "Action" in statement:
            hit = _matches(statement["Action"], action)
        else:
            hit = not _matches(statement["NotAction"], action)
        if not hit or not _matches(statement.get("Resource", "*"), resource):
            continue
        if not _condition_holds(statement.get("Condition", {}), context):
            continue
        if statement["Effect"] == "Deny":
            return False
        allowed = True
    return allowed


ADD_ONS = ("container_database", "container_worker", "container_cache", "container_identity",
           "container_file_storage", "domain_certificate")


def _offered(flags: dict[str, bool]) -> bool:
    # Mirrors the product's refusals: sign-in is not offered with jobs, and a custom domain is not
    # offered with sign-in or jobs (their sessions would not fit STS's 2,048 characters).
    if flags["container_identity"] and flags["container_worker"]:
        return False
    return not (flags["domain_certificate"] and (flags["container_identity"] or flags["container_worker"]))


def _scope(flags: dict[str, bool]) -> BlueprintApplyScope | None:
    try:
        return BlueprintApplyScope(name_suffix=SUFFIX, project_tag="sha256:" + "b" * 64, container=True, **flags)
    except ValueError:
        return None


COMBINATIONS = [flags for flags in (dict(zip(ADD_ONS, values))
                                    for values in itertools.product([False, True], repeat=len(ADD_ONS)))
                if _scope(flags) is not None]


@pytest.mark.parametrize("flags", COMBINATIONS, ids=lambda flags: "+".join(k for k, v in flags.items() if v) or "plain")
def test_every_probe_is_allowed_by_its_session(flags):
    scope = _scope(flags)
    session = _container_scope_policy(account_id=ACCOUNT, region="us-east-1", scope=scope)
    probes = container_simulation_targets(session, role_arn=ROLE)
    if probes is None:
        assert not _offered(flags), "an offered combination has no probe list"
        return
    gaps = [(action, resource) for resource, actions, context in probes for action in sorted(actions)
            if not _allows(session, action, resource, context)]
    assert gaps == []
