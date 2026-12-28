"""What a failed apply's diagnostics mean for the customer, and what they can do about it.

The apply build reduces Terraform's output to fixed-vocabulary lines
("<service> <operation> <status> <AWS error code>"). Most first-run failures in
a fresh account are account limits or account setup, not DavDeploy faults; this
names the fix so the customer can act without asking anyone.
"""

from __future__ import annotations

import re
from typing import Any

# AWS error code -> (category, what the customer can do).
_GUIDANCE: dict[str, tuple[str, str]] = {
    "VcpuLimitExceeded": (
        "ACCOUNT_QUOTA",
        ("The target account's EC2 vCPU quota for this instance family is too low. In Service Quotas, request an "
            "increase for the matching 'Running On-Demand ... instances' quota (G and VT for GPU instances), then plan "
            "again."),
    ),
    "InstanceLimitExceeded": (
        "ACCOUNT_QUOTA",
        "The target account's EC2 instance quota is reached. Request an increase in Service Quotas, then plan again.",
    ),
    "InsufficientInstanceCapacity": (
        "PROVIDER_CAPACITY",
        "AWS has no capacity for this instance type in the chosen zone right now. Plan again later.",
    ),
    "LimitExceeded": (
        "ACCOUNT_QUOTA",
        "A service quota in the target account is reached. Check Service Quotas for the service named here.",
    ),
    "LimitExceededException": (
        "ACCOUNT_QUOTA",
        "A service quota in the target account is reached. Check Service Quotas for the service named here.",
    ),
    "ServiceQuotaExceededException": (
        "ACCOUNT_QUOTA",
        "A service quota in the target account is reached. Check Service Quotas for the service named here.",
    ),
    "TooManyDistributions": (
        "ACCOUNT_QUOTA",
        ("The target account has reached its CloudFront distribution quota. Delete unused distributions or "
            "request an increase."),
    ),
    "AddressLimitExceeded": (
        "ACCOUNT_QUOTA",
        "The target account has reached its Elastic IP quota in this region.",
    ),
    "VpcLimitExceeded": (
        "ACCOUNT_QUOTA",
        "The target account has reached its VPC quota in this region. Delete an unused VPC or request an increase.",
    ),
    "OptInRequired": (
        "ACCOUNT_SETUP",
        ("The target account has not finished activating this service or region. Complete the account's "
            "activation (or opt in to the region), then plan again."),
    ),
    "PendingVerification": (
        "ACCOUNT_SETUP",
        "AWS is still verifying the target account. Wait for verification to finish, then plan again.",
    ),
    "AccessDenied": (
        "PERMISSION",
        ("The DavDeploy apply role was refused. Run the permission preflight; if it passes, the refusal is an "
            "account-level control (an SCP, or CloudFront not yet enabled for a new account)."),
    ),
    "AccessDeniedException": (
        "PERMISSION",
        ("The DavDeploy apply role was refused. Run the permission preflight; if it passes, the refusal is an "
            "account-level control such as an SCP."),
    ),
    "UnauthorizedOperation": (
        "PERMISSION",
        ("The DavDeploy apply role was refused. Run the permission preflight; if it passes, the refusal is an "
            "account-level control such as an SCP."),
    ),
}


_HEALTH_FAILURE = re.compile(
    r"ECS service tasks failed health checks path=(\S+) port=(\S+) (codes=([0-9,]+)|timeout|unknown|container)"
)
_SERVICE_CREATE_FAILURE = re.compile(r"Terraform aws_ecs_(?:express_gateway_)?service\.[a-z0-9_]+ ")
_SET_HEALTH_PATH = (
    "Set the health-check path to one your app answers with a 2xx or 3xx status (the plan page's App settings, "
    "or `davdeploy set-health-path`), then plan and deploy again: the new plan replaces the failed service."
)


def _health_guidance(line: str) -> dict[str, str] | None:
    """What a failed container service's own events said, in the customer's words."""
    health = _HEALTH_FAILURE.fullmatch(line)
    if health:
        path, port, result, codes = health.groups()
        where = (path if path != "unknown" else "its health-check path") + (
            f" on port {port}" if port != "unknown" else "")
        if codes:
            said = f"the app answered HTTP {codes.replace(',', ', ')}"
        elif result == "timeout":
            said = "the app did not answer in time"
        else:
            said = "the check failed"
        return {"code": "APP_HEALTH_CHECK_FAILED", "category": "APPLICATION",
                "action": (f"Your app started, but it failed DavDeploy's health check: GET {where}, and {said}. "
                           + (f"If {port} is not the port your app listens on, set EXPOSE in its Dockerfile. "
                              if port != "unknown" else "")
                           + _SET_HEALTH_PATH)}
    if line == "ECS service tasks failed to start":
        return {"code": "APP_FAILED_TO_START", "category": "APPLICATION",
                "action": ("Your app's container stopped before it could serve requests. Check that it starts "
                           "without arguments, reads its settings from environment variables, and listens on the "
                           "port its Dockerfile exposes; the plan page's Operations show recent logs. Then plan and "
                           "deploy again.")}
    return None


def apply_failure_view(result_metadata: Any) -> dict[str, Any]:
    """The run detail's failure fields: diagnostics and guidance, or nothing without diagnostics."""
    lines = result_metadata.get("failure_diagnostics") if isinstance(result_metadata, dict) else None
    if not isinstance(lines, list) or not lines:
        return {}
    guidance: list[dict[str, str]] = []
    for line in (str(item) for item in lines):
        found = _health_guidance(line)
        code = found["code"] if found else line.rsplit(" ", 1)[-1]
        if found is None and code in _GUIDANCE:
            category, action = _GUIDANCE[code]
            found = {"code": code, "category": category, "action": action}
        if found and all(item["code"] != found["code"] for item in guidance):
            guidance.append(found)
    if not guidance and any(_SERVICE_CREATE_FAILURE.match(str(line)) for line in lines):
        # The service never became healthy and its events said nothing more specific.
        guidance.append({"code": "APP_NOT_HEALTHY", "category": "APPLICATION",
                         "action": ("Your app's container service never became healthy: most often the app does "
                                    "not answer its health-check path (DavDeploy uses /healthz unless the image "
                                    "names another), or listens on a port its Dockerfile does not EXPOSE. "
                                    + _SET_HEALTH_PATH)})
    return {"failure_diagnostics": [str(line) for line in lines], "failure_guidance": guidance}
