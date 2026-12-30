"""Per-project spend limits: an AWS Budget in the customer's account, whose alerts AWS emails."""

import hashlib
import re
from pathlib import Path

import pytest
import yaml
from botocore.exceptions import ClientError as BotocoreClientError
from davdeploy.domain import SpendLimitRequest
from davdeploy.models import CloudConnection, ProjectSpendLimit
from davdeploy.spend_limits import (
    SPEND_SESSION_PREFIX,
    SpendLimitError,
    activate_cost_tag,
    budget_document,
    delete_budget,
    notifications,
    read_spend,
    sync_budget,
    validate_limit,
)
from pydantic import ValidationError
from test_product import founder as developer
from test_product import make_service
from test_product import workspace_admin as founder

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "11111111-2222-3333-4444-555555555555"
ACCOUNT = "123456789012"
CONNECTION_ID = "conn-1234-abcd"


class _Loader(yaml.SafeLoader):
    """CloudFormation short tags read as their plain value (``!Ref X`` is ``"X"``)."""


for _tag in ("!Ref", "!Sub", "!GetAtt"):
    _Loader.add_constructor(_tag, lambda loader, node: loader.construct_scalar(node))


def ClientError(code):
    return BotocoreClientError({"Error": {"Code": code, "Message": code}}, "Probe")


class FakeBudgets:
    def __init__(self, exists=False, refuse=None):
        self.budget = {"BudgetLimit": {"Amount": "100.0", "Unit": "USD"}} if exists else None
        old = {"NotificationType": "ACTUAL", "ComparisonOperator": "GREATER_THAN", "Threshold": 80.0}
        self.notes = [old] if exists else []
        self.subscribers = {id(old): [{"SubscriptionType": "EMAIL", "Address": "old@example.com"}]} if exists else {}
        self.calls, self.refuse = [], refuse

    def _check(self):
        if self.refuse:
            raise ClientError(self.refuse)

    def describe_budget(self, *, AccountId, BudgetName):
        self._check()
        if self.budget is None:
            raise ClientError("NotFoundException")
        return {"Budget": {**self.budget, "CalculatedSpend": {
            "ActualSpend": {"Amount": "12.3456", "Unit": "USD"},
            "ForecastedSpend": {"Amount": "38.1", "Unit": "USD"}}}}

    def create_budget(self, *, AccountId, Budget, NotificationsWithSubscribers):
        self.calls.append(("create", AccountId, Budget, NotificationsWithSubscribers))
        self.budget = Budget
        for item in NotificationsWithSubscribers:
            self.notes.append(item["Notification"])
            self.subscribers[id(item["Notification"])] = item["Subscribers"]

    def update_budget(self, *, AccountId, NewBudget):
        self.calls.append(("update", NewBudget))
        self.budget = NewBudget

    def describe_notifications_for_budget(self, **_):
        return {"Notifications": list(self.notes)}

    def describe_subscribers_for_notification(self, *, Notification, **_):
        return {"Subscribers": self.subscribers.get(id(Notification), [])}

    def delete_notification(self, *, Notification, **_):
        self.calls.append(("delete-notification", Notification))
        self.notes.remove(Notification)

    def create_notification(self, *, Notification, Subscribers, **_):
        self.calls.append(("create-notification", Notification, Subscribers))
        self.notes.append(Notification)
        self.subscribers[id(Notification)] = Subscribers

    def delete_budget(self, *, AccountId, BudgetName):
        self._check()
        self.calls.append(("delete", BudgetName))
        if self.budget is None:
            raise ClientError("NotFoundException")
        self.budget = None


class FakeCe:
    def __init__(self, active=False, errors=(), refuse=None):
        self.active, self.errors, self.refuse, self.updates = active, list(errors), refuse, []

    def list_cost_allocation_tags(self, **_):
        if self.refuse:
            raise ClientError(self.refuse)
        return {"CostAllocationTags": [{"TagKey": "DavDeployProject", "Status": "Active" if self.active else "Inactive"}]}

    def update_cost_allocation_tags_status(self, *, CostAllocationTagsStatus):
        self.updates.append(CostAllocationTagsStatus)
        return {"Errors": self.errors}


def test_a_limit_is_whole_dollars_and_up_to_ten_distinct_emails():
    assert validate_limit(300, [" a@example.com", "A@example.com", "b@example.org"]) == (
        300, ["a@example.com", "b@example.org"])
    for limit in (0, -5, 1_000_001, 2.5, True, "300"):
        with pytest.raises(SpendLimitError):
            validate_limit(limit, ["a@example.com"])
    for emails in ([], ["not-an-email"], [f"u{i}@example.com" for i in range(11)], "a@example.com"):
        with pytest.raises(SpendLimitError):
            validate_limit(300, emails)
    with pytest.raises(ValidationError):
        SpendLimitRequest(monthly_limit_usd=0, alert_emails=["a@example.com"])


def test_the_budget_counts_only_this_projects_tag_and_aws_sends_five_alerts():
    tag = "sha256:" + hashlib.sha256(PROJECT.encode()).hexdigest()
    document = budget_document(PROJECT, 300)
    assert document == {
        "BudgetName": f"davdeploy-{PROJECT}",
        "BudgetLimit": {"Amount": "300", "Unit": "USD"},
        "TimeUnit": "MONTHLY",
        "BudgetType": "COST",
        "CostFilters": {"TagKeyValue": [f"user:DavDeployProject${tag}"]},
    }
    alerts = notifications(["a@example.com", "b@example.org"])
    assert [(n["Notification"]["NotificationType"], n["Notification"]["Threshold"]) for n in alerts] == [
        ("ACTUAL", 50.0), ("ACTUAL", 75.0), ("ACTUAL", 90.0), ("ACTUAL", 100.0), ("FORECASTED", 100.0)]
    # AWS emails the customer's addresses directly: no DavDeploy topic or sender.
    assert all(n["Subscribers"] == [{"SubscriptionType": "EMAIL", "Address": "a@example.com"},
                                    {"SubscriptionType": "EMAIL", "Address": "b@example.org"}] for n in alerts)
    assert all(n["Notification"]["ThresholdType"] == "PERCENTAGE" for n in alerts)


def test_sync_creates_the_budget_with_its_alerts_then_updates_it_in_place():
    budgets, ce = FakeBudgets(), FakeCe(errors=[{"TagKey": "DavDeployProject", "Code": "TagKeysNotFound"}])
    result = sync_budget(budgets, ce, account_id=ACCOUNT, project_id=PROJECT,
                         monthly_limit_usd=300, alert_emails=["a@example.com"])
    assert result.budget_state == "ACTIVE" and result.cost_tag_state == "WAITING_FOR_FIRST_USE"
    kind, account, budget, alerts = budgets.calls[0]
    assert (kind, account, budget["BudgetLimit"]["Amount"], len(alerts)) == ("create", ACCOUNT, "300", 5)
    budgets.calls.clear()
    result = sync_budget(budgets, FakeCe(active=True), account_id=ACCOUNT, project_id=PROJECT,
                         monthly_limit_usd=450, alert_emails=["b@example.org"])
    assert result.cost_tag_state == "ACTIVE"
    assert budgets.calls[0] == ("update", budget_document(PROJECT, 450))
    # The old alerts are replaced by exactly the five wanted ones.
    created = [call for call in budgets.calls if call[0] == "create-notification"]
    assert len(created) == 5 and all(call[2][0]["Address"] == "b@example.org" for call in created)
    assert len(budgets.notes) == 5


def test_repeating_a_sync_changes_nothing_so_aws_never_resends_an_alert():
    budgets = FakeBudgets()
    sync_budget(budgets, FakeCe(active=True), account_id=ACCOUNT, project_id=PROJECT,
                monthly_limit_usd=300, alert_emails=["a@example.com"])
    budgets.calls.clear()
    sync_budget(budgets, FakeCe(active=True), account_id=ACCOUNT, project_id=PROJECT,
                monthly_limit_usd=300, alert_emails=["A@example.com"])
    assert budgets.calls == []
    # Only a changed limit updates the budget; the alerts stay as they are.
    sync_budget(budgets, FakeCe(active=True), account_id=ACCOUNT, project_id=PROJECT,
                monthly_limit_usd=400, alert_emails=["a@example.com"])
    assert [call[0] for call in budgets.calls] == ["update"]


@pytest.mark.parametrize("ce, state", [
    (FakeCe(active=True), "ACTIVE"),
    (FakeCe(), "ACTIVE"),
    (FakeCe(errors=[{"Code": "TagKeysNotFound"}]), "WAITING_FOR_FIRST_USE"),
    (FakeCe(refuse="AccessDeniedException"), "NEEDS_MANAGEMENT_ACCOUNT"),
])
def test_the_cost_tag_is_turned_on_once_aws_has_seen_it(ce, state):
    assert activate_cost_tag(ce) == state


def test_a_budget_already_gone_is_deleted_and_spend_reads_as_aws_calculated_it():
    budgets = FakeBudgets(exists=True)
    assert read_spend(budgets, account_id=ACCOUNT, project_id=PROJECT) == {
        "actual_usd": "12.35", "forecast_usd": "38.10"}
    delete_budget(budgets, account_id=ACCOUNT, project_id=PROJECT)
    delete_budget(budgets, account_id=ACCOUNT, project_id=PROJECT)
    with pytest.raises(BotocoreClientError):
        delete_budget(FakeBudgets(refuse="AccessDeniedException"), account_id=ACCOUNT, project_id=PROJECT)


def test_the_deploy_role_stack_carries_spend_alerts_for_davdeploy_budgets_only():
    """One customer stack: the deploy role's own stack holds the spend alerts policy."""
    template = yaml.load((ROOT / "infrastructure/cloudformation/customer-nova-apply-role.yaml").read_text(),
                         Loader=_Loader)
    policy = template["Resources"]["NovaApplySpendPolicy"]["Properties"]
    assert policy["ManagedPolicyName"] == "davdeployNovaApplySpend-${ConnectionId}"
    assert policy["Roles"] == ["NovaApplyRole"]
    statements = policy["PolicyDocument"]["Statement"]
    actions = {action for statement in statements for action in statement["Action"]}
    from davdeploy.nova_apply_access import (
        OPS_ALARM_ACTIONS,
        OPS_LOG_ACTIONS,
        OPS_METRIC_ACTIONS,
        OPS_TARGET_ACTIONS,
        OPS_TOPIC_ACTIONS,
    )

    assert actions == {"budgets:ModifyBudget", "budgets:ViewBudget",
                       "ce:ListCostAllocationTags", "ce:UpdateCostAllocationTagsStatus",
                       "iam:GetPolicy", "iam:GetPolicyVersion",
                       *OPS_LOG_ACTIONS, *OPS_METRIC_ACTIONS, *OPS_TARGET_ACTIONS, *OPS_ALARM_ACTIONS,
                       *OPS_TOPIC_ACTIONS}
    budget_statement = next(s for s in statements if "budgets:ModifyBudget" in s["Action"])
    assert budget_statement["Resource"] == "arn:${AWS::Partition}:budgets::${AWS::AccountId}:budget/davdeploy-*"
    read_statement = next(s for s in statements if "iam:GetPolicy" in s["Action"])
    assert read_statement["Resource"] == (
        "arn:${AWS::Partition}:iam::${AWS::AccountId}:policy/davdeployNovaApplySpend-${ConnectionId}")
    assert not (ROOT / "infrastructure/cloudformation/customer-spend-role.yaml").exists()
    connect = (ROOT / "infrastructure/cloudformation/customer-connect.yaml").read_text()
    assert "Spend" not in connect


def test_the_spend_session_can_do_nothing_but_the_budgets_and_cost_tag():
    """The deploy role allows deploys; DavDeploy's spend session is narrowed to the spend policy."""
    from davdeploy.nova_apply_access import build_nova_apply_spend_policy
    from davdeploy.spend_limit_service import spend_session_policy

    role = build_nova_apply_spend_policy(f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-{CONNECTION_ID}")
    read_back = {"Effect": "Allow", "Action": ["iam:GetPolicy", "iam:GetPolicyVersion"],
                 "Resource": f"arn:aws:iam::{ACCOUNT}:policy/davdeployNovaApplySpend-{CONNECTION_ID}"}
    # The role's policy also lets its own inspection read it back; the spend session cannot.
    assert role["Statement"][-1] == read_back
    # The same policy holds the operations allows; the spend session gets only the budgets'.
    assert spend_session_policy(ACCOUNT) == {**role, "Statement": role["Statement"][:2]}


def test_the_role_inspection_may_read_the_spend_alerts_policy():
    """The role check reads every attached policy; the spend one must be readable too."""
    from davdeploy.nova_apply_access import build_nova_apply_role_inspection_policy

    arn = f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-{CONNECTION_ID}"
    reads = [statement for statement in build_nova_apply_role_inspection_policy(arn)["Statement"]
             if "iam:GetPolicyVersion" in statement["Action"]]
    assert any(f"policy/davdeployNovaApplySpend-{CONNECTION_ID}" in str(statement["Resource"]) for statement in reads)


def test_the_broker_may_assume_the_deploy_role_for_spend_only_with_the_spend_session_name():
    """Cross-account, the broker's own policy must allow the session name (see #888)."""
    bootstrap = (ROOT / "infrastructure/terraform/terraform-operations-bootstrap/main.tf").read_text()
    block = bootstrap[bootstrap.index('resource "aws_iam_policy" "api_spend_alerts"'):][:1200]
    assert ':role/davdeployNovaApply-*"' in block and ':role/davdeploySpend-' not in block
    patterns = re.findall(r'"(davdeploy-[a-z]+-\*)"', block[block.index('"sts:RoleSessionName"'):])
    assert SPEND_SESSION_PREFIX + "*" in patterns
    # The control plane only attaches it: davdeploy-api's inline policies are at AWS's size limit.
    main = (ROOT / "infrastructure/terraform/serverless-control-plane/main.tf").read_text()
    assert "davdeploySpend" not in main
    assert 'policy_arn = data.aws_iam_policy.api_spend_alerts.arn' in main


def _service_with_project(target, clients=None):
    service, db = make_service()
    project = service.create_project(founder(), "spend-project", "https://github.com/acme/app")
    service._spend_target = lambda _limit: target
    db.add(CloudConnection(id=CONNECTION_ID, organization_id=project.organization_id,
                           display_name="aws", account_id=ACCOUNT, external_id_secret_ref="ref",
                           setup_state="VERIFIED"))
    db.commit()
    service.spend_client_factory = clients
    return service, db, project




def Connection():
    return type("C", (), {"id": CONNECTION_ID, "external_id_secret_ref": "ref"})()


def test_a_limit_waits_for_the_first_deployment_then_becomes_a_budget():
    budgets, ce = FakeBudgets(), FakeCe(active=True)
    service, db, project = _service_with_project(("NOT_DEPLOYED", None, None), lambda *_: (budgets, ce))
    detail = service.set_spend_limit(founder(), project.id, 300, ["owner@example.com"])
    assert detail["budget"]["state"] == "WAITING_FOR_DEPLOYMENT" and detail["spend"] is None
    assert detail["alerts_sent_by"] == "AWS Budgets" and budgets.calls == []

    service._spend_target = lambda _limit: ("DEPLOYED", Connection(), ACCOUNT)
    limit = db.get(ProjectSpendLimit, project.id)
    service._sync_spend_limit(limit)
    detail = service.spend_limit_detail(founder(), project.id)
    assert detail["budget"]["state"] == "ACTIVE" and detail["budget"]["account_id"] == ACCOUNT
    assert detail["spend"]["actual_usd"] == "12.35"
    assert detail["spend"]["forecast_usd"] == "38.10"
    assert detail["spend"]["source"] == "AWS Budgets calculated spend"
    assert detail["spend"]["period"] == "current_month"
    assert detail["spend"]["retrieved_at"]
    assert budgets.calls[0][0] == "create"

    service._spend_target = lambda _limit: ("TORN_DOWN", Connection(), ACCOUNT)
    service._sync_spend_limit(limit)
    assert limit.budget_state == "REMOVED" and budgets.budget is None


def test_missing_aws_calculated_spend_is_unavailable_not_zero():
    class BudgetWithoutCalculatedAmounts:
        def describe_budget(self, **_):
            return {"Budget": {"CalculatedSpend": {}}}

    assert read_spend(
        BudgetWithoutCalculatedAmounts(), account_id=ACCOUNT, project_id=PROJECT
    ) == {"actual_usd": None, "forecast_usd": None}


def test_an_earlier_deploy_role_stack_names_its_one_update_and_is_retried(monkeypatch):
    monkeypatch.setenv("DAVDEPLOY_NOVA_APPLY_ROLE_TEMPLATE_URL", "https://templates.example/role-v6.yaml")
    service, db, project = _service_with_project(
        ("DEPLOYED", Connection(), ACCOUNT), lambda *_: (FakeBudgets(refuse="AccessDenied"), FakeCe()))
    detail = service.set_spend_limit(founder(), project.id, 300, ["owner@example.com"])
    assert detail["budget"]["state"] == "ROLE_UPDATE_REQUIRED"
    assert "deploy role stack" in detail["budget"]["last_error"]
    assert detail["budget"]["role_update"] == {
        "stack_name": f"davdeploy-NovaApply-{CONNECTION_ID}",
        "template_url": "https://templates.example/role-v6.yaml",
        "parameters": {},
    }
    # Once the customer updates the stack, the next read (after the retry pause) creates the budget.
    budgets = FakeBudgets()
    service.spend_client_factory = lambda *_: (budgets, FakeCe(active=True))
    db.get(ProjectSpendLimit, project.id).synced_at = None
    detail = service.spend_limit_detail(founder(), project.id)
    assert detail["budget"]["state"] == "ACTIVE" and detail["budget"]["role_update"] is None


def test_only_an_administrator_sets_a_limit_and_an_unset_limit_says_so():
    service, _, project = _service_with_project(("NOT_DEPLOYED", None, None))
    assert service.spend_limit_detail(founder(), project.id)["configured"] is False
    with pytest.raises(PermissionError):
        service.set_spend_limit(developer(), project.id, 300, ["owner@example.com"])


def test_a_failing_budget_never_fails_the_apply_it_follows():
    service, _, _ = _service_with_project(("DEPLOYED", Connection(), ACCOUNT))
    service.db.get = lambda *_: (_ for _ in ()).throw(RuntimeError("database gone"))
    service.sync_spend_limit_after_apply("run-1", "DESTROYED_VERIFIED")


def test_the_hook_acts_on_the_final_state_even_when_the_sessions_copy_is_stale():
    """The reconcile writes the state with a bulk update; the session's run still says BUILD_STARTED."""
    synced = []
    service, db, project = _service_with_project(("TORN_DOWN", Connection(), ACCOUNT))
    service.set_spend_limit(founder(), project.id, 300, ["owner@example.com"])
    stale = type("Run", (), {"project_id": project.id, "state": "BUILD_STARTED"})()
    real_get = db.get
    db.get = lambda model, key: stale if key == "run-1" else real_get(model, key)
    service._sync_spend_limit = lambda limit: synced.append(limit.project_id)
    service.sync_spend_limit_after_apply("run-1", "DESTROYED_VERIFIED")
    assert synced == [project.id]
    service.sync_spend_limit_after_apply("run-1", "RECONCILIATION_REQUIRED")
    assert synced == [project.id]


def test_the_budget_follows_the_projects_latest_finished_deployment():
    from davdeploy.service import ProductService

    service, _ = make_service()
    project = service.create_project(founder(), "spend-project", "https://github.com/acme/app")
    limit = ProjectSpendLimit(project_id=project.id, organization_id=project.organization_id,
                              budget_name=f"davdeploy-{project.id}", monthly_limit_usd=10,
                              alert_emails=["a@example.com"], updated_by_subject="x")
    # No finished apply run yet: the budget waits for the first deployment.
    assert ProductService._spend_target(service, limit) == ("NOT_DEPLOYED", None, None)



def test_the_budget_target_reads_the_state_a_bulk_update_just_wrote():
    """Live: a teardown left the budget because the session still held the run as BUILD_STARTED."""
    from datetime import UTC, datetime

    from davdeploy.models import GeneratedPlanApplyRun
    from davdeploy.service import ProductService
    from sqlalchemy import update

    service, db = make_service()
    project = service.create_project(founder(), "spend-project", "https://github.com/acme/app")
    fields = {"organization_id": project.organization_id, "project_id": project.id, "revision_id": "r",
              "source_plan_run_id": "p", "requester_subject": "s",
              "request_sha256": "0" * 64, "manifest_sha256": "0" * 64,
              "codebuild_project": "c", "request_document": {}}
    db.add(GeneratedPlanApplyRun(id="deploy", artifact_id="art-1", approval_id="a1", idempotency_key_sha256="1" * 64, runner_run_id="r1", codebuild_idempotency_token="t1",
                                 state="APPLIED_HEALTHY", finished_at=datetime(2026, 1, 1, tzinfo=UTC), **fields))
    teardown = GeneratedPlanApplyRun(id="teardown", artifact_id="art-2", approval_id="a2", idempotency_key_sha256="2" * 64, runner_run_id="r2",
                                     codebuild_idempotency_token="t2", state="BUILD_STARTED", **fields)
    db.add(teardown)
    db.commit()
    assert teardown.state == "BUILD_STARTED"  # loaded in this session
    db.execute(update(GeneratedPlanApplyRun).where(GeneratedPlanApplyRun.id == "teardown")
               .values(state="DESTROYED_VERIFIED", finished_at=datetime(2026, 1, 2, tzinfo=UTC))
               .execution_options(synchronize_session=False))
    db.commit()
    assert teardown.state == "BUILD_STARTED"  # the session's copy is stale, as in the reconcile
    limit = ProjectSpendLimit(project_id=project.id, organization_id=project.organization_id,
                              budget_name=f"davdeploy-{project.id}", monthly_limit_usd=10,
                              alert_emails=["a@example.com"], updated_by_subject="x")
    assert ProductService._spend_target(service, limit)[0] == "TORN_DOWN"


def test_the_deploy_roles_ceiling_lets_the_spend_session_reach_budgets_and_cost_tags():
    """The inline Deny NotAction caps every session of the role, the spend one included."""
    import fnmatch

    from davdeploy.nova_apply_access import build_nova_apply_role_policy

    document = build_nova_apply_role_policy(f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-{CONNECTION_ID}")
    ceiling = next(statement for statement in document["Statement"] if "NotAction" in statement)["NotAction"]
    for action in ("budgets:ModifyBudget", "budgets:ViewBudget",
                   "ce:ListCostAllocationTags", "ce:UpdateCostAllocationTagsStatus"):
        assert any(fnmatch.fnmatchcase(action, pattern) for pattern in ceiling), action
    # The IAM patterns that made room match exactly the actions they replaced.
    iam = ["iam:GetRole", "iam:GetRolePolicy", "iam:ListRolePolicies",
           "iam:ListAttachedRolePolicies", "iam:ListRoleTags", "iam:GetRoleTags"]
    allowed = [action for action in iam if any(fnmatch.fnmatchcase(action, p) for p in ceiling)]
    assert set(allowed) >= {"iam:GetRole", "iam:GetRolePolicy", "iam:ListRolePolicies", "iam:ListAttachedRolePolicies"}
    assert "iam:ListRoleTags" not in allowed
