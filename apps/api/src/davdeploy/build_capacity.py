"""Limits on build spending: per workspace, per GitHub account, and for DavDeploy as a whole.

- At most ``MAX_CONCURRENT_BUILDS_PER_WORKSPACE`` builds (packaging, plan or apply)
  are in flight per workspace.
- At most ``MAX_TRIALS_PER_GITHUB_ACCOUNT`` free-trial workspaces may build from one
  GitHub account, whether it connects the DavDeploy app or owns a public repository.
- DavDeploy's own CodeBuild minutes per UTC day are capped by
  ``DAVDEPLOY_DAILY_BUILD_MINUTE_CAP``. CloudWatch's account-level CodeBuild
  ``Duration`` is the measure. An AWS Budgets action also attaches
  ``DAVDEPLOY_CODEBUILD_PAUSE_POLICY_ARN`` to the API role when the month's CodeBuild
  spend passes its budget (Budgets actions do not support daily budgets). That denies
  packaging in IAM, and the API refuses new plans and applies while it is attached.
  The plan and apply runners stay startable, because teardowns run on them.

Customer packaging builds run in the customer's own account (customer_builds.py),
so only the workspace limits apply to them.
"""

from __future__ import annotations

import os
import re
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from davdeploy.models import (
    CloudExecutionRun,
    GeneratedPlanApplyRun,
    GeneratedPlanRun,
    GitHubAppInstallationState,
    WorkspaceSubscription,
)

MAX_CONCURRENT_BUILDS_PER_WORKSPACE = 2
MAX_TRIALS_PER_GITHUB_ACCOUNT = 2
DEFAULT_DAILY_BUILD_MINUTE_CAP = 300
CACHE_SECONDS = 60.0
CLOUD_IN_FLIGHT = ("QUEUED", "RUNNING", "SUBMITTED")
PLAN_IN_FLIGHT = ("QUEUED", "PREPARING", "BUILD_STARTED")
APPLY_IN_FLIGHT = ("QUEUED", "DISPATCHING", "BUILD_STARTED")
_GITHUB_OWNER = re.compile(r"^https://github\.com/([A-Za-z0-9_.-]+)/[A-Za-z0-9_.-]+$")


class BuildCapacityError(ValueError):
    """A build may not start now; the message says why and when it can."""


def concurrent_builds(db: Session, organization_id: str) -> int:
    """Builds of one workspace that are queued or running, of every kind."""
    total = 0
    for model, states in ((CloudExecutionRun, CLOUD_IN_FLIGHT), (GeneratedPlanRun, PLAN_IN_FLIGHT),
                          (GeneratedPlanApplyRun, APPLY_IN_FLIGHT)):
        total += int(db.scalar(select(func.count()).select_from(model).where(
            model.organization_id == organization_id, model.state.in_(states))) or 0)
    return total


def require_workspace_build_slot(db: Session, organization_id: str) -> None:
    if concurrent_builds(db, organization_id) >= MAX_CONCURRENT_BUILDS_PER_WORKSPACE:
        raise BuildCapacityError(
            f"This workspace already has {MAX_CONCURRENT_BUILDS_PER_WORKSPACE} builds running. "
            "Start another when one finishes."
        )


def github_owner(repository_url: str) -> str | None:
    match = _GITHUB_OWNER.match(str(repository_url or ""))
    return match.group(1).lower() if match else None


def _trial_workspaces(db: Session) -> set[str]:
    return set(db.scalars(select(WorkspaceSubscription.organization_id).where(
        func.upper(WorkspaceSubscription.state) == "TRIAL")))


def is_trial(db: Session, organization_id: str) -> bool:
    state = db.scalar(select(WorkspaceSubscription.state).where(
        WorkspaceSubscription.organization_id == organization_id))
    return (state or "TRIAL").upper() == "TRIAL"


def trial_workspaces_for_github(db: Session, accounts: set[str], *, excluding: str) -> set[str]:
    """Other free-trial workspaces that already use any of these GitHub accounts.

    A workspace uses an account when it connected an installation of the DavDeploy
    app that account owns or authorized, or built from a repository it owns.
    """
    wanted = {account.lower() for account in accounts if account}
    if not wanted:
        return set()
    trials = _trial_workspaces(db) - {excluding}
    if not trials:
        return set()
    found: set[str] = set()
    for organization_id, login, authorized_by in db.execute(
        select(GitHubAppInstallationState.organization_id, GitHubAppInstallationState.account_login,
               GitHubAppInstallationState.authorized_by).where(
            GitHubAppInstallationState.organization_id.in_(trials))):
        if {str(login or "").lower(), str(authorized_by or "").lower()} & wanted:
            found.add(organization_id)
    for organization_id, evidence in db.execute(
        select(CloudExecutionRun.organization_id, CloudExecutionRun.evidence).where(
            CloudExecutionRun.organization_id.in_(trials - found))):
        environment = (evidence or {}).get("execution_environment") if isinstance(evidence, dict) else None
        owner = github_owner((environment or {}).get("DAVDEPLOY_CUSTOMER_SOURCE_REPOSITORY", ""))
        if owner and owner in wanted:
            found.add(organization_id)
    return found


def require_trial_available(db: Session, organization_id: str, accounts: set[str]) -> None:
    """Refuse a trial workspace's use of a GitHub account that two other trials already use."""
    if not is_trial(db, organization_id):
        return
    if len(trial_workspaces_for_github(db, accounts, excluding=organization_id)) >= MAX_TRIALS_PER_GITHUB_ACCOUNT:
        raise BuildCapacityError(
            f"This GitHub account is already used by {MAX_TRIALS_PER_GITHUB_ACCOUNT} free-trial workspaces. "
            "Subscribe to continue, or use one of those workspaces."
        )


class DavDeployBuildBudget:
    """DavDeploy's own CodeBuild minutes today, and whether AWS Budgets has paused builds."""

    def __init__(self, cloudwatch: Callable[[], Any] | None = None, iam: Callable[[], Any] | None = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._cloudwatch, self._iam, self._clock = cloudwatch, iam, clock
        self._cached_at = -CACHE_SECONDS
        self._state: tuple[bool, float] = (False, 0.0)
        self._lock = threading.Lock()

    def _client(self, factory: Callable[[], Any] | None, service: str) -> Any:
        return factory() if factory is not None else boto3.client(service)

    def _paused(self) -> bool:
        policy = os.getenv("DAVDEPLOY_CODEBUILD_PAUSE_POLICY_ARN", "")
        role = os.getenv("DAVDEPLOY_API_ROLE_NAME", "")
        if not policy or not role:
            return False
        attached = self._client(self._iam, "iam").list_attached_role_policies(RoleName=role, MaxItems=100)
        return any(item.get("PolicyArn") == policy for item in attached.get("AttachedPolicies") or [])

    def _minutes_today(self) -> float:
        now = datetime.now(UTC)
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        if (now - start).total_seconds() < 60:
            return 0.0
        response = self._client(self._cloudwatch, "cloudwatch").get_metric_statistics(
            Namespace="AWS/CodeBuild", MetricName="Duration", StartTime=start, EndTime=now,
            Period=86400, Statistics=["Sum"],
        )
        return sum(float(point.get("Sum") or 0) for point in response.get("Datapoints") or []) / 60.0

    def state(self) -> tuple[bool, float]:
        """(paused, minutes used today), read at most once a minute per instance.

        A failed read keeps the last known state: the Budgets action still stops builds.
        """
        if self._clock() - self._cached_at < CACHE_SECONDS:
            return self._state
        with self._lock:
            if self._clock() - self._cached_at < CACHE_SECONDS:
                return self._state
            try:
                self._state = (self._paused(), self._minutes_today())
            except (BotoCoreError, ClientError):
                pass
            self._cached_at = self._clock()
            return self._state

    def require_capacity(self) -> None:
        paused, minutes = self.state()
        if paused:
            raise BuildCapacityError(
                "DavDeploy has paused new builds because this month's build spending reached its limit. "
                "Builds resume once an operator reviews the spend."
            )
        cap = _daily_cap()
        if cap and minutes >= cap:
            raise BuildCapacityError(
                "DavDeploy's build capacity for today is used up. New builds can start after 00:00 UTC."
            )


def _daily_cap() -> int:
    try:
        return max(0, int(os.getenv("DAVDEPLOY_DAILY_BUILD_MINUTE_CAP", str(DEFAULT_DAILY_BUILD_MINUTE_CAP))))
    except ValueError:
        return DEFAULT_DAILY_BUILD_MINUTE_CAP


DAVDEPLOY_BUILD_BUDGET = DavDeployBuildBudget()
