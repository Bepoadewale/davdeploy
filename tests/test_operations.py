"""Operating a live service: its health history, logs and hourly requests and errors."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from botocore.exceptions import ClientError
from davdeploy.models import CloudConnection
from davdeploy.operations import (
    health_history,
    ops_session_policy,
    read_logs,
    read_metrics,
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
                       "elasticloadbalancing:DescribeTargetGroups"}
    assert policy["Statement"][0]["Resource"] == f"arn:aws:logs:eu-west-1:{ACCOUNT}:log-group:/aws/*/davdeploy-*"
    assert not any(action.split(":")[1].startswith(("Put", "Delete", "Create")) for action in actions)


class FakeLogs:
    def __init__(self):
        self.asked = []

    def filter_log_events(self, **kwargs):
        self.asked.append(kwargs)
        return {"events": [{"timestamp": 2, "message": "GET /home 200\n"}, {"timestamp": 1, "message": "x" * 5000}]}


class FakeElb:
    def get_paginator(self, name):
        assert name == "describe_target_groups"

        class Pages:
            @staticmethod
            def paginate():
                return [{"TargetGroups": [{"TargetGroupArn": TG, "LoadBalancerArns": [LB]},
                                          {"TargetGroupArn": TG + "other", "LoadBalancerArns": [LB]}]}]
        return Pages()

    def describe_tags(self, ResourceArns):
        return {"TagDescriptions": [{"ResourceArn": TG, "Tags": [{"Key": "DavDeployProject", "Value": TAG}]},
                                    {"ResourceArn": TG + "other", "Tags": [{"Key": "DavDeployProject", "Value": "x"}]}]}


class FakeCloudWatch:
    def __init__(self):
        self.queries = []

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
    assert dimensions == {json.dumps([{"Name": "TargetGroup", "Value": TG.split(":", 5)[5]},
                                      {"Name": "LoadBalancer", "Value": LB.split(":loadbalancer/", 1)[1]}])}
    assert metrics["source"] == "AWS/ApplicationELB"
    assert metrics["totals"] == {"requests": 40, "errors": 2}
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
    service.ops_client_factory = lambda connection, account, region: (
        sessions.append((connection.id, account, region)) or (FakeLogs(), FakeCloudWatch(), FakeElb()))
    detail = service.operations_detail(founder(), project.id)
    assert detail["deployed"] and detail["workload"]["kind"] == "container"
    assert [item["state"] for item in detail["health_history"]] == ["APPLIED_HEALTHY", "RECONCILIATION_REQUIRED"]
    assert detail["health_history"][0]["healthy"] is True
    assert len(detail["logs"]["events"]) == 2 and detail["metrics"]["totals"]["requests"] == 40
    assert sessions == [(CONNECTION, ACCOUNT, "us-east-1")] and detail["unavailable"] is None


def test_an_older_deploy_role_names_its_one_stack_update():
    service, project = _deployed()

    def refuse(connection, account, region):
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
