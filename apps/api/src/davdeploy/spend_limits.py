"""Per-project spend limits, kept as AWS Budgets in the customer's own account.

DavDeploy never sends these alerts. Each project gets one AWS Budget, named
``davdeploy-<project id>``, filtered to the project's ``DavDeployProject`` cost
allocation tag. AWS itself emails the customer's chosen addresses at 50%, 75%,
90% and 100% of the monthly limit, and when spend is forecast to pass it.

DavDeploy acts through the connection's deploy role, whose stack carries a
spend alerts policy (``davdeployNovaApplySpend-<connection id>``), in a session
narrowed to budgets named ``davdeploy-*`` and the cost allocation tag: that
session cannot deploy or read workload data.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

ACTUAL_THRESHOLDS = (50, 75, 90, 100)
FORECAST_THRESHOLD = 100
COST_TAG_KEY = "DavDeployProject"
MAX_ALERT_EMAILS = 10
MAX_MONTHLY_LIMIT_USD = 1_000_000
SPEND_SESSION_PREFIX = "davdeploy-spend-"
_EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+")


class SpendLimitError(ValueError):
    """A spend limit request is invalid."""


def project_cost_tag(project_id: str) -> str:
    """The ``DavDeployProject`` tag value every resource of this project carries."""
    return "sha256:" + hashlib.sha256(project_id.encode("utf-8")).hexdigest()


def budget_name(project_id: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9-]{8,40}", project_id):
        raise SpendLimitError("project identifier is invalid")
    return f"davdeploy-{project_id}"


def deploy_role_arn(account_id: str, connection_id: str) -> str:
    """The connection's deploy role, whose stack also holds the spend alerts permissions."""
    if not re.fullmatch(r"\d{12}", account_id) or not re.fullmatch(r"[A-Za-z0-9-]{8,40}", connection_id):
        raise SpendLimitError("deploy role scope is invalid")
    return f"arn:aws:iam::{account_id}:role/davdeployNovaApply-{connection_id}"


def validate_limit(monthly_limit_usd: object, alert_emails: object) -> tuple[int, list[str]]:
    """A whole-dollar monthly limit, and 1 to 10 distinct email addresses, normalized."""
    if (
        not isinstance(monthly_limit_usd, int)
        or isinstance(monthly_limit_usd, bool)
        or not 1 <= monthly_limit_usd <= MAX_MONTHLY_LIMIT_USD
    ):
        raise SpendLimitError(f"the monthly limit must be a whole number of dollars from 1 to {MAX_MONTHLY_LIMIT_USD}")
    if not isinstance(alert_emails, list) or not alert_emails:
        raise SpendLimitError("give at least one email address for the alerts")
    emails: list[str] = []
    for item in alert_emails:
        address = item.strip() if isinstance(item, str) else ""
        if len(address) > 254 or not _EMAIL.fullmatch(address):
            raise SpendLimitError("an alert email address is invalid")
        if address.lower() not in {existing.lower() for existing in emails}:
            emails.append(address)
    if len(emails) > MAX_ALERT_EMAILS:
        raise SpendLimitError(f"AWS sends each alert to at most {MAX_ALERT_EMAILS} email addresses")
    return monthly_limit_usd, emails


def budget_document(project_id: str, monthly_limit_usd: int) -> dict[str, Any]:
    """The project's monthly cost budget, counting only resources with its tag."""
    return {
        "BudgetName": budget_name(project_id),
        "BudgetLimit": {"Amount": str(monthly_limit_usd), "Unit": "USD"},
        "TimeUnit": "MONTHLY",
        "BudgetType": "COST",
        "CostFilters": {"TagKeyValue": [f"user:{COST_TAG_KEY}${project_cost_tag(project_id)}"]},
    }


def notifications(alert_emails: list[str]) -> list[dict[str, Any]]:
    """AWS emails at each actual threshold, and once spend is forecast to pass the limit."""
    subscribers = [{"SubscriptionType": "EMAIL", "Address": address} for address in alert_emails]
    kinds = [("ACTUAL", threshold) for threshold in ACTUAL_THRESHOLDS] + [("FORECASTED", FORECAST_THRESHOLD)]
    return [
        {
            "Notification": {
                "NotificationType": kind,
                "ComparisonOperator": "GREATER_THAN",
                "Threshold": float(threshold),
                "ThresholdType": "PERCENTAGE",
            },
            "Subscribers": subscribers,
        }
        for kind, threshold in kinds
    ]


def _code(error: ClientError) -> str:
    return str(error.response.get("Error", {}).get("Code", ""))


@dataclass(frozen=True)
class SyncResult:
    budget_state: str
    cost_tag_state: str


def _notification_key(notification: dict[str, Any]) -> tuple[str, float]:
    return str(notification.get("NotificationType")), float(notification.get("Threshold", 0))


def sync_budget(
    budgets: Any, ce: Any, *, account_id: str, project_id: str, monthly_limit_usd: int, alert_emails: list[str]
) -> SyncResult:
    """Create or update the project's budget and its alerts, then make sure its tag counts.

    Safe to repeat. Only what differs is changed: an alert that is already as
    asked is left alone, so AWS never re-sends one it has already sent.
    """
    document = budget_document(project_id, monthly_limit_usd)
    name = document["BudgetName"]
    wanted = {_notification_key(item["Notification"]): item for item in notifications(alert_emails)}
    try:
        current = budgets.describe_budget(AccountId=account_id, BudgetName=name).get("Budget") or {}
    except ClientError as error:
        if _code(error) != "NotFoundException":
            raise
        budgets.create_budget(AccountId=account_id, Budget=document, NotificationsWithSubscribers=list(wanted.values()))
        return SyncResult("ACTIVE", activate_cost_tag(ce))
    limit = (current.get("BudgetLimit") or {}).get("Amount")
    if (
        limit is None
        or Decimal(str(limit)) != Decimal(monthly_limit_usd)
        or current.get("CostFilters") != document["CostFilters"]
        or current.get("TimeUnit") != document["TimeUnit"]
    ):
        budgets.update_budget(AccountId=account_id, NewBudget=document)
    existing = budgets.describe_notifications_for_budget(
        AccountId=account_id, BudgetName=name, MaxResults=100
    ).get("Notifications") or []
    kept: set[tuple[str, float]] = set()
    for notification in existing:
        key = _notification_key(notification)
        item = wanted.get(key)
        if item is not None and key not in kept and notification.get("ComparisonOperator") == "GREATER_THAN" and (
            notification.get("ThresholdType", "PERCENTAGE") == "PERCENTAGE"
        ):
            subscribers = budgets.describe_subscribers_for_notification(
                AccountId=account_id, BudgetName=name, Notification=notification, MaxResults=100
            ).get("Subscribers") or []
            have = {(sub.get("SubscriptionType"), str(sub.get("Address", "")).lower()) for sub in subscribers}
            want = {(sub["SubscriptionType"], sub["Address"].lower()) for sub in item["Subscribers"]}
            if have == want:
                kept.add(key)
                continue
        budgets.delete_notification(AccountId=account_id, BudgetName=name, Notification=notification)
    for key, item in wanted.items():
        if key not in kept:
            budgets.create_notification(AccountId=account_id, BudgetName=name, **item)
    return SyncResult("ACTIVE", activate_cost_tag(ce))


def activate_cost_tag(ce: Any) -> str:
    """Turn on the ``DavDeployProject`` cost allocation tag, which every budget filters by.

    AWS accepts it only once the tag has appeared in billing data (within about
    a day of the first deploy), and in an organization only from its management
    account; either way the budget exists and starts counting once it is active.
    """
    try:
        listed = ce.list_cost_allocation_tags(TagKeys=[COST_TAG_KEY], Type="UserDefined")
        if any(tag.get("Status") == "Active" for tag in listed.get("CostAllocationTags") or ()):
            return "ACTIVE"
        result = ce.update_cost_allocation_tags_status(
            CostAllocationTagsStatus=[{"TagKey": COST_TAG_KEY, "Status": "Active"}]
        )
    except ClientError as error:
        if _code(error) in {"AccessDeniedException", "AccessDenied", "UnauthorizedOperation"}:
            return "NEEDS_MANAGEMENT_ACCOUNT"
        return "WAITING_FOR_FIRST_USE"
    except BotoCoreError:
        return "WAITING_FOR_FIRST_USE"
    return "WAITING_FOR_FIRST_USE" if result.get("Errors") else "ACTIVE"


def delete_budget(budgets: Any, *, account_id: str, project_id: str) -> None:
    try:
        budgets.delete_budget(AccountId=account_id, BudgetName=budget_name(project_id))
    except ClientError as error:
        if _code(error) != "NotFoundException":
            raise


def _amount(spend: Any) -> str | None:
    if not isinstance(spend, dict) or spend.get("Unit") != "USD":
        return None
    try:
        return str(Decimal(str(spend.get("Amount"))).quantize(Decimal("0.01")))
    except (InvalidOperation, ValueError):
        return None


def read_spend(budgets: Any, *, account_id: str, project_id: str) -> dict[str, str | None]:
    """This month's spend and forecast as AWS calculated them for the budget."""
    budget = budgets.describe_budget(AccountId=account_id, BudgetName=budget_name(project_id)).get("Budget") or {}
    calculated = budget.get("CalculatedSpend") or {}
    return {
        "actual_usd": _amount(calculated.get("ActualSpend")),
        "forecast_usd": _amount(calculated.get("ForecastedSpend")),
    }
