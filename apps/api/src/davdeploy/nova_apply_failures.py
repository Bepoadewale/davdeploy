"""What a failed apply's diagnostics mean for the customer, and what they can do about it.

The apply build reduces Terraform's output to fixed-vocabulary lines
("<service> <operation> <status> <AWS error code>"). Most first-run failures in
a fresh account are account limits or account setup, not DavDeploy faults; this
names the fix so the customer can act without asking anyone.
"""

from __future__ import annotations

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


def apply_failure_view(result_metadata: Any) -> dict[str, Any]:
    """The run detail's failure fields: diagnostics and guidance, or nothing without diagnostics."""
    lines = result_metadata.get("failure_diagnostics") if isinstance(result_metadata, dict) else None
    if not isinstance(lines, list) or not lines:
        return {}
    guidance: list[dict[str, str]] = []
    for line in lines:
        code = str(line).rsplit(" ", 1)[-1]
        if code in _GUIDANCE and all(item["code"] != code for item in guidance):
            category, action = _GUIDANCE[code]
            guidance.append({"code": code, "category": category, "action": action})
    return {"failure_diagnostics": [str(line) for line in lines], "failure_guidance": guidance}
