"""Operating a live service: its health history, logs and hourly requests and errors."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from botocore.exceptions import ClientError
from davdeploy.models import CloudConnection
from davdeploy.operations import (
    alarm_prefix,
    health_history,
    ops_session_policy,
    read_logs,
    read_metrics,
    remove_alarms,
    sync_alarms,
    workload_from_state,
)
from test_generated_plan_review import make_submitted_revision
from test_nova_lifecycle_updates import _apply
from test_nova_plan_runs import service_with_dispatcher
from test_product import founder

ACCOUNT = "654654474502"
CONNECTION = "3964addb-9f00-4c87-b829-2c3cd3b0b48c"
TAG = "sha256:" + "f" * 64
NAME = "davdeploy-56da7759b8ec51155ff8"
LB = f"arn:aws:elasticloadbalancing:us-east-1:{ACCOUNT}:loadbalancer/app/ecs-express-gateway-alb-97da9af7/b17a3612"
TG = f"arn:aws:elasticloadbalancing:us-east-1:{ACCOUNT}:targetgroup/ecs-gateway-tg-6540eda06f5475d93/57e045c4"


def _state(*resources) -> dict:
    return {"version": 4, "resources": [
        {"mode": "managed", "type": kind, "name": "x", "instances": [{"attributes": attributes}]}
        for kind, attributes in resources]}


CONTAINER_STATE = _state(
    ("aws_cloudwatch_log_group", {"name": f"/aws/ecs/{NAME}"}),
    ("aws_ecs_express_gateway_service", {"service_name": NAME, "tags_all": {"DavDeployProject": TAG},
                                         "ingress_paths": [{"endpoint": "https://da-1.ecs.us-east-1.on.aws"}]}),
)
LAMBDA_STATE = _state(
    ("aws_lambda_function", {"function_name": "davdeploy-abc-api", "tags_all": {"DavDeployProject": TAG}}),
    ("aws_cloudwatch_log_group", {"name": "/aws/lambda/davdeploy-abc-api"}),
    ("aws_cloudfront_distribution", {"id": "E123", "domain_name": "d1.cloudfront.net"}),
)


def test_the_workload_comes_from_the_deployments_own_state():
    container = workload_from_state(json.dumps(CONTAINER_STATE).encode())
    assert (container.kind, container.name, container.log_groups, container.project_tag, container.endpoint) == (
        "container", NAME, (f"/aws/ecs/{NAME}",), TAG, "https://da-1.ecs.us-east-1.on.aws")
    function = workload_from_state(LAMBDA_STATE)
    assert (function.kind, function.functions, function.distributions, function.endpoint) == (
        "serverless", ("davdeploy-abc-api",), ("E123",), "https://d1.cloudfront.net")
    # A log group that is not DavDeploy's is never read.
    foreign = workload_from_state(_state(("aws_cloudwatch_log_group", {"name": "/aws/lambda/other"}),
                                         ("aws_lambda_function", {"function_name": "davdeploy-abc-api"})))
    assert foreign.log_groups == ()
    assert workload_from_state(None) is None and workload_from_state(b"not json") is None
    assert workload_from_state(_state()) is None


def test_the_read_session_reaches_only_davdeploys_log_groups_and_metrics():
    policy = ops_session_policy(ACCOUNT, "eu-west-1")
    actions = {action for statement in policy["Statement"] for action in statement["Action"]}
    assert actions == {"logs:FilterLogEvents", "cloudwatch:GetMetricData", "elasticloadbalancing:DescribeTags",
                       "elasticloadbalancing:DescribeTargetGroups", "cloudwatch:DescribeAlarms"}
    assert policy["Statement"][0]["Resource"] == f"arn:aws:logs:eu-west-1:{ACCOUNT}:log-group:/aws/*/davdeploy-*"
    assert not any(action.split(":")[1].startswith(("Put", "Delete", "Create")) for action in actions)


class FakeLogs:
    def __init__(self):
        self.asked = []

    def filter_log_events(self, **kwargs):
        self.asked.append(kwargs)
        return {"events": [{"timestamp": 2, "message": "GET /home 200\n"}, {"timestamp": 1, "message": "x" * 5000}]}


class FakeSns:
    def __init__(self, subscriptions=()):
        self.subscriptions = list(subscriptions)
        self.calls = []

    def create_topic(self, Name, Tags):
        self.calls.append(("create_topic", Name))
        return {"TopicArn": f"arn:aws:sns:us-east-1:{ACCOUNT}:{Name}"}

    def get_paginator(self, name):
        assert name == "list_subscriptions_by_topic"
        subscriptions = self.subscriptions

        class Pages:
            @staticmethod
            def paginate(TopicArn):
                return [{"Subscriptions": subscriptions}]
        return Pages()

    def subscribe(self, **kwargs):
        self.calls.append(("subscribe", kwargs["Endpoint"]))

    def unsubscribe(self, SubscriptionArn):
        self.calls.append(("unsubscribe", SubscriptionArn))

    def delete_topic(self, TopicArn):
        self.calls.append(("delete_topic", TopicArn))


class FakeElb:
    def get_paginator(self, name):
        assert name == "describe_target_groups"

        class Pages:
            @staticmethod
            def paginate():
                return [{"TargetGroups": [{"TargetGroupArn": TG, "LoadBalancerArns": [LB]},
                                          {"TargetGroupArn": TG + "standby", "LoadBalancerArns": [LB]},
                                          {"TargetGroupArn": TG + "other", "LoadBalancerArns": [LB]}]}]
        return Pages()

    def describe_tags(self, ResourceArns):
        return {"TagDescriptions": [{"ResourceArn": TG, "Tags": [{"Key": "DavDeployProject", "Value": TAG}]},
                                    {"ResourceArn": TG + "standby",
                                     "Tags": [{"Key": "DavDeployProject", "Value": TAG}]},
                                    {"ResourceArn": TG + "other", "Tags": [{"Key": "DavDeployProject", "Value": "x"}]}]}


class FakeCloudWatch:
    def __init__(self, alarms=("davdeploy-ops-x-unhealthy-0",)):
        self.queries = []
        self.alarms = {name: {"AlarmName": name, "AlarmDescription": "d", "StateValue": "OK"} for name in alarms}
        self.deleted = []

    def get_paginator(self, name):
        assert name == "describe_alarms"
        alarms = self.alarms

        class Pages:
            @staticmethod
            def paginate(AlarmNamePrefix, AlarmTypes):
                return [{"MetricAlarms": list(alarms.values())}]
        return Pages()

    def put_metric_alarm(self, **kwargs):
        self.alarms[kwargs["AlarmName"]] = {**kwargs, "StateValue": "INSUFFICIENT_DATA"}

    def delete_alarms(self, AlarmNames):
        self.deleted += AlarmNames
        for name in AlarmNames:
            self.alarms.pop(name, None)

    def get_metric_data(self, **kwargs):
        self.queries = kwargs["MetricDataQueries"]
        hour = datetime(2026, 12, 27, 16, tzinfo=UTC)
        values = {"requests": 40.0, "errors": 2.0, "latency": 0.05}
        return {"MetricDataResults": [{"Id": query["Id"], "Timestamps": [hour],
                                       "Values": [values[query["Id"].split("_")[0]]]}
                                      for query in self.queries]}


def test_logs_are_the_newest_lines_bounded_in_length():
    logs = FakeLogs()
    events = read_logs(logs, (f"/aws/ecs/{NAME}",), since=datetime(2026, 12, 27, tzinfo=UTC))
    assert [event["timestamp"] for event in events] == [1, 2]
    assert len(events[0]["message"]) == 2000 and events[1]["message"] == "GET /home 200"
    assert logs.asked[0]["logGroupName"] == f"/aws/ecs/{NAME}"


def test_a_container_reports_its_own_target_groups_requests_errors_and_latency():
    cloudwatch = FakeCloudWatch()
    workload = workload_from_state(CONTAINER_STATE)
    metrics = read_metrics(cloudwatch, FakeElb(), workload, now=datetime(2026, 12, 27, 17, tzinfo=UTC))
    dimensions = {json.dumps(query["MetricStat"]["Metric"]["Dimensions"]) for query in cloudwatch.queries}
    assert dimensions == {json.dumps([{"Name": "TargetGroup", "Value": (TG + suffix).split(":", 5)[5]},
                                      {"Name": "LoadBalancer", "Value": LB.split(":loadbalancer/", 1)[1]}])
                          for suffix in ("", "standby")}
    assert metrics["source"] == "AWS/ApplicationELB"
    # Counts add across the serving and standby groups; latency is the slower one, not a sum.
    assert metrics["totals"] == {"requests": 80, "errors": 4}
    assert metrics["series"]["latency_ms"][0]["value"] == 50.0


def test_a_function_reports_its_invocations_errors_and_duration():
    cloudwatch = FakeCloudWatch()
    metrics = read_metrics(cloudwatch, FakeElb(), workload_from_state(LAMBDA_STATE),
                           now=datetime(2026, 12, 27, 17, tzinfo=UTC))
    assert {query["MetricStat"]["Metric"]["Namespace"] for query in cloudwatch.queries} == {"AWS/Lambda"}
    assert metrics["totals"] == {"requests": 40, "errors": 2}
    assert metrics["series"]["latency_ms"][0]["value"] == 0.05


def _deployed(state=CONTAINER_STATE, run_state="APPLIED_HEALTHY"):
    service, db, _, _ = service_with_dispatcher()
    project, _, revision = make_submitted_revision(service)
    revision.content = {**revision.content, "target": {"connection_id": CONNECTION, "account_id": ACCOUNT,
                                                       "region": "us-east-1", "environment_id": "env-1"}}
    db.add(CloudConnection(id=CONNECTION, organization_id=project.organization_id, display_name="aws",
                           account_id=ACCOUNT, external_id_secret_ref="ref", setup_state="VERIFIED"))
    db.commit()
    _apply(db, project, revision, None, state="RECONCILIATION_REQUIRED", minutes=-30, index=1)
    _apply(db, project, revision, None, state=run_state, minutes=-5, index=2)
    service._environment_state = lambda organization_id, project_id, target: json.dumps(state).encode()
    return service, project


def test_the_page_shows_health_history_logs_and_metrics_of_the_live_service():
    service, project = _deployed()
    sessions = []
    service.ops_client_factory = lambda connection, account, region, alarms: (
        sessions.append((connection.id, account, region, alarms))
        or {"logs": FakeLogs(), "cloudwatch": FakeCloudWatch(), "elb": FakeElb(), "sns": FakeSns()})
    detail = service.operations_detail(founder(), project.id)
    assert detail["deployed"] and detail["workload"]["kind"] == "container"
    assert [item["state"] for item in detail["health_history"]] == ["APPLIED_HEALTHY", "RECONCILIATION_REQUIRED"]
    assert detail["health_history"][0]["healthy"] is True
    assert len(detail["logs"]["events"]) == 2 and detail["metrics"]["totals"]["requests"] == 80
    assert sessions == [(CONNECTION, ACCOUNT, "us-east-1", False)] and detail["unavailable"] is None
    assert detail["alarms"] == [{"name": "davdeploy-ops-x-unhealthy-0", "description": "d", "state": "OK", "since": ""}]


def test_an_older_deploy_role_names_its_one_stack_update():
    service, project = _deployed()

    def refuse(connection, account, region, alarms):
        raise ClientError({"Error": {"Code": "AccessDenied", "Message": "no"}}, "AssumeRole")

    service.ops_client_factory = refuse
    service._deploy_role_update = lambda connection: {"stack": "davdeploy-connect"}
    detail = service.operations_detail(founder(), project.id)
    assert detail["unavailable"].startswith("role_update_required")
    assert detail["role_update"] == {"stack": "davdeploy-connect"}


def test_after_a_teardown_nothing_is_read():
    service, project = _deployed(run_state="DESTROYED_VERIFIED")
    service.ops_client_factory = lambda *args: (_ for _ in ()).throw(AssertionError("no read after teardown"))
    detail = service.operations_detail(founder(), project.id)
    assert detail["deployed"] is False and detail["health_history"][0]["state"] == "DESTROYED_VERIFIED"


def test_health_history_skips_unfinished_runs():
    class Run:
        def __init__(self, state):
            self.id, self.revision_id, self.state, self.error_code = "r", "v", state, None
            self.finished_at = self.updated_at = self.created_at = datetime(2026, 12, 27, tzinfo=UTC) - timedelta(1)

    assert [item["state"] for item in health_history([Run("BUILD_STARTED"), Run("APPLIED_HEALTHY")])] == [
        "APPLIED_HEALTHY"]


def test_the_alarm_session_writes_only_davdeploys_alarms_and_alert_topic():
    policy = ops_session_policy(ACCOUNT, "eu-west-1", alarms=True)
    writes = [statement for statement in policy["Statement"]
              if any(action.split(":")[1].startswith(("Put", "Delete", "Create", "Subscribe"))
                     for action in statement["Action"])]
    assert {statement["Resource"] for statement in writes} == {
        f"arn:aws:cloudwatch:eu-west-1:{ACCOUNT}:alarm:davdeploy-ops-*", f"arn:aws:sns:eu-west-1:{ACCOUNT}:davdeploy-ops-*"}
    assert not any("SetTopicAttributes" in action or "AddPermission" in action
                   for statement in policy["Statement"] for action in statement["Action"])


def test_a_container_gets_error_and_health_alarms_that_email_the_spend_recipients():
    cloudwatch, sns = FakeCloudWatch(alarms=(f"{alarm_prefix('p-1')}-server-errors-0",)), FakeSns(subscriptions=[
        {"Protocol": "email", "Endpoint": "old@example.com",
         "SubscriptionArn": f"arn:aws:sns:us-east-1:{ACCOUNT}:x:1"},
        {"Protocol": "email", "Endpoint": "pending@example.com", "SubscriptionArn": "PendingConfirmation"}])
    result = sync_alarms(cloudwatch, sns, FakeElb(), workload_from_state(CONTAINER_STATE), project_id="p-1",
                         account_id=ACCOUNT, region="us-east-1", emails=["Team@example.com"])
    prefix = alarm_prefix("p-1")
    assert result == {"state": "ACTIVE", "alarms": [f"{prefix}-server-errors", f"{prefix}-unhealthy"]}
    assert ("subscribe", "team@example.com") in sns.calls
    assert ("unsubscribe", f"arn:aws:sns:us-east-1:{ACCOUNT}:x:1") in sns.calls
    assert not any(call == ("unsubscribe", "PendingConfirmation") for call in sns.calls)
    alarm = cloudwatch.alarms[f"{prefix}-unhealthy"]
    assert alarm["AlarmActions"] == [f"arn:aws:sns:us-east-1:{ACCOUNT}:{prefix}-alerts"]
    # One series over every target group: the standby group never has a healthy task.
    groups = [query for query in alarm["Metrics"] if "MetricStat" in query]
    assert {query["MetricStat"]["Metric"]["MetricName"] for query in groups} == {"HealthyHostCount"}
    assert [query["Expression"] for query in alarm["Metrics"] if "Expression" in query] == [
        " + ".join(f"FILL(m{index}, 0)" for index in range(len(groups)))]
    assert "Period" not in alarm
    # The per-group alarms of #913 are removed.
    assert cloudwatch.deleted == [f"{prefix}-server-errors-0"]


def test_a_function_gets_an_errors_alarm_and_no_recipients_means_no_alarms():
    cloudwatch, sns = FakeCloudWatch(alarms=()), FakeSns()
    result = sync_alarms(cloudwatch, sns, FakeElb(), workload_from_state(LAMBDA_STATE), project_id="p-1",
                         account_id=ACCOUNT, region="us-east-1", emails=["team@example.com"])
    assert result["alarms"] == [f"{alarm_prefix('p-1')}-function-errors-0"]
    assert cloudwatch.alarms[result["alarms"][0]]["Dimensions"] == [
        {"Name": "FunctionName", "Value": "davdeploy-abc-api"}]
    none = sync_alarms(cloudwatch, sns, FakeElb(), workload_from_state(LAMBDA_STATE), project_id="p-1",
                       account_id=ACCOUNT, region="us-east-1", emails=[])
    assert none == {"state": "NO_RECIPIENTS", "alarms": []} and cloudwatch.alarms == {}


def test_a_teardown_removes_the_alarms_and_the_topic():
    cloudwatch, sns = FakeCloudWatch(alarms=(f"{alarm_prefix('p-1')}-unhealthy-0",)), FakeSns()
    remove_alarms(cloudwatch, sns, project_id="p-1", account_id=ACCOUNT, region="eu-west-1")
    assert cloudwatch.alarms == {}
    assert sns.calls == [("delete_topic", f"arn:aws:sns:eu-west-1:{ACCOUNT}:{alarm_prefix('p-1')}-alerts")]


def test_a_healthy_deploy_syncs_its_alarms_and_a_teardown_removes_them():
    service, project = _deployed()
    clients = {"logs": FakeLogs(), "cloudwatch": FakeCloudWatch(alarms=()), "elb": FakeElb(), "sns": FakeSns()}
    sessions = []
    service.ops_client_factory = lambda connection, account, region, alarms: sessions.append(alarms) or clients
    from davdeploy.models import ProjectSpendLimit

    service.db.add(ProjectSpendLimit(project_id=project.id, organization_id=project.organization_id,
                                     monthly_limit_usd=50, alert_emails=["team@example.com"],
                                     budget_name=f"davdeploy-{project.id}", updated_by_subject="owner"))
    service.db.commit()
    service.sync_alarms_for_project(project.organization_id, project.id)
    assert sessions[-1] is True
    assert sorted(clients["cloudwatch"].alarms) == [f"{alarm_prefix(project.id)}-server-errors",
                                                    f"{alarm_prefix(project.id)}-unhealthy"]
    from davdeploy.models import GeneratedPlanApplyRun
    from sqlalchemy import select

    run = service.db.scalars(select(GeneratedPlanApplyRun).where(
        GeneratedPlanApplyRun.project_id == project.id).order_by(GeneratedPlanApplyRun.created_at.desc())).first()
    run.state = "DESTROYED_VERIFIED"
    service.db.commit()
    service.sync_alarms_after_apply(run.id, "DESTROYED_VERIFIED")
    assert clients["cloudwatch"].alarms == {}
    assert clients["sns"].calls[-1][0] == "delete_topic"


def test_an_alarm_failure_never_fails_the_apply():
    service, project = _deployed()

    def broken(*args):
        raise ClientError({"Error": {"Code": "Throttling", "Message": "slow"}}, "PutMetricAlarm")

    service.ops_client_factory = broken
    service.sync_alarms_after_apply("missing-run", "APPLIED_HEALTHY")
    service.sync_alarms_for_project(project.organization_id, project.id)


def test_describe_alarms_is_a_resource_less_read_because_aws_checks_it_against_every_alarm():
    """Live: DescribeAlarms on ``alarm:davdeploy-ops-*`` was denied on ``alarm:*``."""
    from davdeploy.nova_apply_access import build_nova_apply_spend_policy

    for policy in (ops_session_policy(ACCOUNT, "us-east-1"), ops_session_policy(ACCOUNT, "us-east-1", alarms=True),
                   build_nova_apply_spend_policy(f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-{CONNECTION}")):
        grants = [statement["Resource"] for statement in policy["Statement"]
                  if "cloudwatch:DescribeAlarms" in statement["Action"]]
        assert grants == ["*"]
