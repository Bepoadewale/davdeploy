"""Build spending limits: per workspace, per GitHub account, and DavDeploy-wide (build_capacity.py)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from botocore.exceptions import ClientError
from davdeploy.build_capacity import (
    BuildCapacityError,
    DavDeployBuildBudget,
    require_trial_available,
)
from davdeploy.models import (
    CloudExecutionRun,
    GitHubAppInstallationState,
    Organization,
    WorkspaceSubscription,
)
from davdeploy.service import SubscriptionEntitlementExceeded
from test_github_workspace_binding import connect, live  # noqa: F401 - the fixture
from test_product import founder, make_service


def _workspace(db, organization_id, state="TRIAL"):
    if not db.get(Organization, organization_id):
        db.add(Organization(id=organization_id, name=organization_id))
    db.add(WorkspaceSubscription(organization_id=organization_id, state=state, limits={}))
    db.commit()


def _binding(db, organization_id, login="owner", authorized_by="owner"):
    db.add(GitHubAppInstallationState(organization_id=organization_id, installation_id="9",
                                      account_login=login, authorized_by=authorized_by))
    db.commit()


def _run(db, organization_id, state="QUEUED", repository="https://github.com/owner/app"):
    run = CloudExecutionRun(
        organization_id=organization_id, revision_id="revision-1", project_id="project-1",
        profile="aws-serverless-api", state=state, mode="AUTHENTICATED_SERVERLESS_CERTIFICATION", attempt=1,
        command={"operation": "build-artifact"},
        evidence={"execution_environment": {"DAVDEPLOY_CUSTOMER_SOURCE_REPOSITORY": repository}},
        outputs={}, content_digest="a" * 64, requested_by_subject="someone",
    )
    db.add(run)
    db.commit()
    return run


def test_a_third_trial_workspace_cannot_connect_the_same_github_account(live):  # noqa: F811
    service, db, _ = live
    _workspace(db, "trial-one")
    _workspace(db, "trial-two")
    _binding(db, "trial-one")
    _binding(db, "trial-two", login="some-org", authorized_by="OWNER")  # case does not matter

    with pytest.raises(PermissionError, match="2 free-trial workspaces"):
        connect(service, founder())
    assert service.github_app.installations(founder()) == []


def test_a_subscribed_workspace_does_not_use_up_a_trial(live):  # noqa: F811
    service, db, _ = live
    _workspace(db, "trial-one")
    _workspace(db, "paid-one", state="ACTIVE")
    _binding(db, "trial-one")
    _binding(db, "paid-one")
    assert [item["id"] for item in connect(service, founder())["installations"]] == ["700"]


def test_building_from_a_public_repository_counts_against_its_owner():
    service, _ = make_service()
    db = service.db
    for organization_id in ("trial-one", "trial-two"):
        _workspace(db, organization_id)
        _run(db, organization_id, state="ARTIFACT_READY", repository="https://github.com/Owner/site")
    with pytest.raises(BuildCapacityError, match="free-trial"):
        require_trial_available(db, founder().organization_id, {"owner"})
    require_trial_available(db, founder().organization_id, {"someone-else"})


def test_a_workspace_runs_at_most_two_builds_at_once():
    service, _ = make_service()
    _run(service.db, founder().organization_id, state="SUBMITTED", repository="https://github.com/a/one")
    service._require_build_capacity(founder())  # one running: a second may start
    _run(service.db, founder().organization_id, state="QUEUED", repository="https://github.com/a/two")
    with pytest.raises(SubscriptionEntitlementExceeded, match="2 builds running") as raised:
        service._require_build_capacity(founder())
    assert raised.value.status_code == 429


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


class Iam:
    def __init__(self, attached=()):
        self.attached, self.calls = list(attached), 0

    def list_attached_role_policies(self, **request):
        self.calls += 1
        assert request["RoleName"] == "davdeploy-api"
        return {"AttachedPolicies": [{"PolicyArn": arn} for arn in self.attached]}


class CloudWatch:
    def __init__(self, seconds=0.0, fail=False):
        self.seconds, self.fail = seconds, fail

    def get_metric_statistics(self, **request):
        if self.fail:
            raise ClientError({"Error": {"Code": "Throttling"}}, "GetMetricStatistics")
        assert request["Namespace"] == "AWS/CodeBuild" and request["MetricName"] == "Duration"
        assert "Dimensions" not in request  # the account-level total
        return {"Datapoints": [{"Sum": self.seconds}]}


PAUSE = "arn:aws:iam::654654474502:policy/davdeploy-runtime-codebuild-pause"


@pytest.fixture
def budget_settings(monkeypatch):
    monkeypatch.setenv("DAVDEPLOY_CODEBUILD_PAUSE_POLICY_ARN", PAUSE)
    monkeypatch.setenv("DAVDEPLOY_API_ROLE_NAME", "davdeploy-api")
    monkeypatch.setenv("DAVDEPLOY_DAILY_BUILD_MINUTE_CAP", "300")
    monkeypatch.setattr("davdeploy.build_capacity.datetime", _Noon)


class _Noon:
    @staticmethod
    def now(tz):
        from datetime import datetime

        return datetime(2027, 1, 1, 12, 0, tzinfo=tz)


def test_the_budget_action_pause_stops_davdeploy_builds(budget_settings):
    budget = DavDeployBuildBudget(cloudwatch=lambda: CloudWatch(0), iam=lambda: Iam([PAUSE]), clock=Clock())
    with pytest.raises(BuildCapacityError, match="paused new builds"):
        budget.require_capacity()


def test_the_daily_minute_cap_stops_davdeploy_builds_until_midnight_utc(budget_settings):
    clock, watch = Clock(), CloudWatch(299 * 60)
    budget = DavDeployBuildBudget(cloudwatch=lambda: watch, iam=lambda: Iam(), clock=clock)
    budget.require_capacity()
    watch.seconds = 300 * 60
    budget.require_capacity()  # cached for a minute
    clock.now = 61
    with pytest.raises(BuildCapacityError, match="00:00 UTC"):
        budget.require_capacity()


def test_a_failed_read_keeps_the_last_known_state(budget_settings):
    clock, watch = Clock(), CloudWatch(400 * 60)
    budget = DavDeployBuildBudget(cloudwatch=lambda: watch, iam=lambda: Iam(), clock=clock)
    with pytest.raises(BuildCapacityError):
        budget.require_capacity()
    clock.now, watch.fail = 61, True
    with pytest.raises(BuildCapacityError):
        budget.require_capacity()


def test_the_terraform_pauses_only_by_attaching_the_deny_policy_to_the_api_role():
    from pathlib import Path

    main = (Path(__file__).resolve().parents[1] / "infrastructure/terraform/serverless-control-plane/main.tf").read_text()
    action = main.split('resource "aws_budgets_budget_action" "codebuild_pause"', 1)[1].split("\nresource ", 1)[0]
    assert 'action_type        = "APPLY_IAM_POLICY"' in action and 'approval_model     = "AUTOMATIC"' in action
    assert "roles      = [aws_iam_role.api.name]" in action
    role_policy = main.split('resource "aws_iam_role_policy" "budgets_action"', 1)[1].split("\nresource ", 1)[0]
    assert '"iam:PolicyARN" = aws_iam_policy.codebuild_pause.arn' in role_policy
    assert "budget_name        = aws_budgets_budget.codebuild_monthly.name" in action
    # AWS Budgets actions refuse daily budgets (InvalidParameterException).
    budget = main.split('resource "aws_budgets_budget" "codebuild_monthly"', 1)[1].split("\nresource ", 1)[0]
    assert 'time_unit    = "MONTHLY"' in budget and 'values = ["CodeBuild"]' in budget


def test_the_pause_leaves_the_runners_that_run_teardowns_startable():
    from pathlib import Path

    main = (Path(__file__).resolve().parents[1] / "infrastructure/terraform/serverless-control-plane/main.tf").read_text()
    pause = main.split('resource "aws_iam_policy" "codebuild_pause"', 1)[1].split("\nresource ", 1)[0]
    assert 'for project in ["nova-plan-only", "nova-saved-plan-apply"]' in pause
    assert "NotResource" in pause and 'Resource = "*"' not in pause


def test_a_paused_workspace_can_still_tear_down(monkeypatch):
    service, _ = make_service()
    paused = DavDeployBuildBudget(clock=Clock())
    monkeypatch.setattr(paused, "state", lambda: (True, 0.0))
    monkeypatch.setattr("davdeploy.service.DAVDEPLOY_BUILD_BUDGET", paused)
    with pytest.raises(SubscriptionEntitlementExceeded, match="paused new builds"):
        service._require_build_capacity(founder())
    service._require_build_capacity(founder(), teardown=True)


def test_the_monthly_pause_defaults_to_five_dollars() -> None:
    variables = (Path(__file__).parents[1] / "infrastructure/terraform/serverless-control-plane/variables.tf").read_text()
    block = variables.split('variable "monthly_codebuild_budget_usd"', 1)[1].split("\n}\n", 1)[0]
    assert re.search(r"default\s+= 5\n", block)
