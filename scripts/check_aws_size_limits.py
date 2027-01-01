#!/usr/bin/env python3
"""Fail a saved Terraform plan that would hit an AWS size limit during apply.

Reads ``terraform show -json`` output on stdin. It checks, from the planned
values:

- each IAM role's inline policies together, against IAM's 10,240-byte
  aggregate limit (with headroom, because the next grant must still fit);
- each managed policy, against IAM's 6,144-character limit;
- each Lambda function's environment, against Lambda's 4 KB limit.

An apply that overflowed the inline limit took the API down on 1 January 2027
(#1015): the Lambdas had already been updated when the policy write failed.
Only addresses and sizes are printed, never policy text or values.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from typing import Any

INLINE_AGGREGATE_LIMIT = 10_240
INLINE_HEADROOM = 1_024
MANAGED_POLICY_LIMIT = 6_144
LAMBDA_ENVIRONMENT_LIMIT = 4_096
LAMBDA_ENVIRONMENT_HEADROOM = 96


def _size(document: str) -> int:
    """IAM counts a policy without insignificant whitespace."""
    return len(json.dumps(json.loads(document), separators=(",", ":")))


def _planned(plan: dict[str, Any]) -> list[dict[str, Any]]:
    """Every resource as it will exist after apply, with what is still unknown."""
    resources = []
    for change in plan.get("resource_changes") or []:
        actions = (change.get("change") or {}).get("actions") or []
        if actions == ["delete"]:
            continue
        resources.append(change)
    return resources


def check(plan: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    inline: dict[str, int] = defaultdict(int)
    unknown_inline: dict[str, list[str]] = defaultdict(list)
    for change in _planned(plan):
        kind = change.get("type")
        after = (change.get("change") or {}).get("after") or {}
        unknown = (change.get("change") or {}).get("after_unknown") or {}
        address = str(change.get("address"))
        if kind == "aws_iam_role_policy":
            role = str(after.get("role") or address)
            if unknown.get("policy") or not isinstance(after.get("policy"), str):
                unknown_inline[role].append(address)
                continue
            inline[role] += _size(after["policy"])
        elif kind == "aws_iam_policy":
            if isinstance(after.get("policy"), str) and not unknown.get("policy"):
                size = _size(after["policy"])
                if size > MANAGED_POLICY_LIMIT:
                    problems.append(
                        f"{address}: managed policy is {size} of {MANAGED_POLICY_LIMIT} characters"
                    )
        elif kind == "aws_lambda_function":
            environment = after.get("environment") or [{}]
            variables = (environment[0] or {}).get("variables") if environment else None
            env_unknown = unknown.get("environment")
            if isinstance(variables, dict) and not env_unknown:
                size = len(json.dumps(variables, separators=(",", ":")))
                limit = LAMBDA_ENVIRONMENT_LIMIT - LAMBDA_ENVIRONMENT_HEADROOM
                if size > limit:
                    problems.append(
                        f"{address}: environment is {size} bytes; keep it under {limit}"
                    )
    limit = INLINE_AGGREGATE_LIMIT - INLINE_HEADROOM
    for role, size in sorted(inline.items()):
        if size > limit:
            problems.append(
                f"role {role}: inline policies total {size} bytes; keep them under {limit} "
                f"(IAM's limit is {INLINE_AGGREGATE_LIMIT}). Put new grants in a davdeploy-runtime-* managed policy."
            )
    for role, addresses in sorted(unknown_inline.items()):
        if inline.get(role, 0) > limit - 2_048:
            problems.append(
                f"role {role}: {len(addresses)} inline policies are only known at apply time, "
                f"and the known ones already total {inline[role]} bytes"
            )
    return problems


def main() -> int:
    try:
        plan = json.load(sys.stdin)
    except json.JSONDecodeError:
        print("AWS size-limit check failed closed: the plan is not JSON.", file=sys.stderr)
        return 1
    problems = check(plan)
    for problem in problems:
        print(f"AWS size limit: {problem}", file=sys.stderr)
    if problems:
        return 1
    print("AWS size limits: inline policies, managed policies and Lambda environments fit.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
