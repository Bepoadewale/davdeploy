"""Operating a live service: what DavDeploy reads to show its logs, requests and errors.

Everything is read from the customer's own account in a session of the deploy role
narrowed to reads (``davdeploy-ops-*``). The workload's resources come from the Terraform
state DavDeploy stores for the deployment, never from a search of the account.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from davdeploy.nova_apply_access import (
    OPS_ALARM_ACTIONS,
    OPS_LOG_ACTIONS,
    OPS_METRIC_ACTIONS,
    OPS_TARGET_ACTIONS,
    OPS_TOPIC_ACTIONS,
)

OPS_SESSION_PREFIX = "davdeploy-ops-"
MAX_LOG_EVENTS = 100
MAX_LOG_MESSAGE = 2_000
_NAME = re.compile(r"davdeploy-[a-z0-9-]{1,60}")


@dataclass(frozen=True)
class Workload:
    """The deployed resources whose logs and metrics a customer sees."""

    kind: str
    name: str | None = None
    log_groups: tuple[str, ...] = ()
    functions: tuple[str, ...] = ()
    distributions: tuple[str, ...] = ()
    project_tag: str | None = None
    endpoint: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def _instances(state: dict[str, Any], resource_type: str) -> list[dict[str, Any]]:
    found = []
    for resource in state.get("resources") or ():
        if isinstance(resource, dict) and resource.get("type") == resource_type and resource.get("mode") == "managed":
            found += [item.get("attributes") or {} for item in resource.get("instances") or () if isinstance(item, dict)]
    return found


def workload_from_state(raw: bytes | str | dict[str, Any] | None) -> Workload | None:
    """The workload a deployment's Terraform state holds, or None when nothing is deployed."""
    if raw is None:
        return None
    try:
        state = raw if isinstance(raw, dict) else json.loads(raw)
    except (ValueError, TypeError):
        return None
    if not isinstance(state, dict):
        return None
    groups = tuple(sorted(name for item in _instances(state, "aws_cloudwatch_log_group")
                          if isinstance(name := item.get("name"), str) and _NAME.search(name)))
    functions = tuple(sorted(name for item in _instances(state, "aws_lambda_function")
                             if isinstance(name := item.get("function_name"), str) and _NAME.fullmatch(name)))
    distributions = tuple(sorted(item["id"] for item in _instances(state, "aws_cloudfront_distribution")
                                 if isinstance(item.get("id"), str)))
    services = _instances(state, "aws_ecs_express_gateway_service")
    tags = next((item.get("tags_all") or item.get("tags") for item in [*services, *_instances(state, "aws_vpc")]
                 if isinstance(item.get("tags_all") or item.get("tags"), dict)), {}) or {}
    project_tag = tags.get("DavDeployProject") if isinstance(tags.get("DavDeployProject"), str) else None
    if services:
        service = services[0]
        paths = service.get("ingress_paths") or [{}]
        endpoint = paths[0].get("endpoint") if isinstance(paths, list) and isinstance(paths[0], dict) else None
        return Workload("container", service.get("service_name"), groups, functions, distributions, project_tag,
                        endpoint if isinstance(endpoint, str) else None)
    kind = ("serverless" if functions else "virtual_machine" if _instances(state, "aws_instance")
            else "kubernetes" if _instances(state, "aws_eks_cluster") else "static_site" if distributions else None)
    if kind is None:
        return None
    endpoint = next((f"https://{item['domain_name']}" for item in _instances(state, "aws_cloudfront_distribution")
                     if isinstance(item.get("domain_name"), str)), None)
    return Workload(kind, functions[0] if functions else None, groups, functions, distributions, project_tag, endpoint)


def ops_session_policy(account_id: str, region: str, *, alarms: bool = False) -> dict[str, Any]:
    """The operations session: reads of DavDeploy's own log groups, metrics, target group tags
    and alarms; with ``alarms``, also writes of DavDeploy's own alarms and alert topic."""
    statements: list[dict[str, Any]] = [
        {"Effect": "Allow", "Action": list(OPS_LOG_ACTIONS),
         "Resource": f"arn:aws:logs:{region}:{account_id}:log-group:/aws/*/davdeploy-*"},
        {"Effect": "Allow", "Action": [*OPS_METRIC_ACTIONS, *OPS_TARGET_ACTIONS], "Resource": "*"},
    ]
    if alarms:
        statements += [
            {"Effect": "Allow", "Action": list(OPS_ALARM_ACTIONS),
             "Resource": f"arn:aws:cloudwatch:{region}:{account_id}:alarm:davdeploy-ops-*"},
            {"Effect": "Allow", "Action": list(OPS_TOPIC_ACTIONS),
             "Resource": f"arn:aws:sns:{region}:{account_id}:davdeploy-ops-*"},
        ]
    return {"Version": "2012-10-17", "Statement": statements}


def read_logs(logs: Any, groups: tuple[str, ...], *, since: datetime, limit: int = MAX_LOG_EVENTS) -> list[dict]:
    """The newest log lines across the workload's log groups, oldest first, each bounded in length."""
    events: list[dict[str, Any]] = []
    start = int(since.timestamp() * 1000)
    for group in groups:
        response = logs.filter_log_events(logGroupName=group, startTime=start, limit=limit)
        for item in response.get("events") or ():
            message = str(item.get("message") or "").rstrip("\n")
            events.append({"timestamp": int(item.get("timestamp") or 0), "log_group": group,
                           "message": message[:MAX_LOG_MESSAGE]})
    return sorted(events, key=lambda item: item["timestamp"])[-limit:]


def _target_groups(elb: Any, project_tag: str) -> list[tuple[str, str]]:
    """(TargetGroup, LoadBalancer) metric dimensions of the target groups tagged with the project."""
    groups = []
    for page in elb.get_paginator("describe_target_groups").paginate():
        groups += [item for item in page.get("TargetGroups") or () if item.get("LoadBalancerArns")]
    found = []
    for start in range(0, len(groups), 20):
        batch = groups[start:start + 20]
        described = elb.describe_tags(ResourceArns=[item["TargetGroupArn"] for item in batch])
        tagged = {item["ResourceArn"] for item in described.get("TagDescriptions") or ()
                  if {"Key": "DavDeployProject", "Value": project_tag} in (item.get("Tags") or [])}
        for item in batch:
            if item["TargetGroupArn"] in tagged:
                found.append((item["TargetGroupArn"].split(":", 5)[5],
                              item["LoadBalancerArns"][0].split(":loadbalancer/", 1)[1]))
    return found


def _queries(workload: Workload, targets: list[tuple[str, str]]) -> list[tuple[str, str, dict]]:
    """(series id, label, metric) for the workload: requests, errors and latency."""
    queries: list[tuple[str, str, dict]] = []
    for index, (group, balancer) in enumerate(targets):
        dimensions = [{"Name": "TargetGroup", "Value": group}, {"Name": "LoadBalancer", "Value": balancer}]
        for key, metric, stat in (("requests", "RequestCount", "Sum"), ("errors", "HTTPCode_Target_5XX_Count", "Sum"),
                                  ("latency_ms", "TargetResponseTime", "Average")):
            queries.append((f"{key}_{index}", key, {"Namespace": "AWS/ApplicationELB", "MetricName": metric,
                                                    "Dimensions": dimensions, "Stat": stat}))
    for index, function in enumerate(workload.functions):
        dimensions = [{"Name": "FunctionName", "Value": function}]
        for key, metric, stat in (("requests", "Invocations", "Sum"), ("errors", "Errors", "Sum"),
                                  ("latency_ms", "Duration", "Average")):
            queries.append((f"{key}_f{index}", key, {"Namespace": "AWS/Lambda", "MetricName": metric,
                                                     "Dimensions": dimensions, "Stat": stat}))
    return queries


def read_metrics(cloudwatch: Any, elb: Any, workload: Workload, *, now: datetime, hours: int = 24) -> dict[str, Any]:
    """Hourly requests, server errors and average latency for the last ``hours``."""
    targets = _target_groups(elb, workload.project_tag) if workload.kind == "container" and workload.project_tag else []
    queries = _queries(workload, targets)
    series: dict[str, dict[int, float]] = {"requests": {}, "errors": {}, "latency_ms": {}}
    if queries:
        response = cloudwatch.get_metric_data(
            MetricDataQueries=[{"Id": query_id, "ReturnData": True,
                                "MetricStat": {"Metric": {key: metric[key] for key in ("Namespace", "MetricName",
                                                                                       "Dimensions")},
                                               "Period": 3600, "Stat": metric["Stat"]}}
                               for query_id, _label, metric in queries],
            StartTime=now - timedelta(hours=hours), EndTime=now, ScanBy="TimestampAscending",
        )
        labels = {query_id: label for query_id, label, _metric in queries}
        for result in response.get("MetricDataResults") or ():
            label = labels.get(result.get("Id"))
            for stamp, value in zip(result.get("Timestamps") or (), result.get("Values") or (), strict=False):
                hour = int(stamp.timestamp()) // 3600 * 3600
                scale = 1000.0 if label == "latency_ms" and workload.kind == "container" else 1.0
                value = float(value) * scale
                # Counts add up across target groups; an average latency does not.
                combined = max if label == "latency_ms" else (lambda left, right: left + right)
                series[label][hour] = combined(series[label].get(hour, 0.0), value)
    return {
        "period_seconds": 3600,
        "source": "AWS/ApplicationELB" if targets else "AWS/Lambda" if workload.functions else None,
        "series": {label: [{"hour": hour, "value": round(value, 3)} for hour, value in sorted(points.items())]
                   for label, points in series.items()},
        "totals": {"requests": round(sum(series["requests"].values())), "errors": round(sum(series["errors"].values()))},
    }


HEALTH_STATES = frozenset({"APPLIED_HEALTHY", "APPLIED_UNHEALTHY", "DESTROYED_VERIFIED", "RECONCILIATION_REQUIRED",
                           "TEARDOWN_INCOMPLETE", "FAILED"})


def health_history(apply_runs: list[Any]) -> list[dict[str, Any]]:
    """Each finished deploy or teardown, newest first: when, what it did, and how it ended."""
    history = []
    for run in apply_runs:
        if run.state not in HEALTH_STATES:
            continue
        history.append({
            "apply_run_id": run.id, "revision_id": run.revision_id, "state": run.state,
            "healthy": run.state == "APPLIED_HEALTHY", "error_code": run.error_code,
            "at": (run.finished_at or run.updated_at or run.created_at).isoformat(),
        })
    return history


# --- alarms -----------------------------------------------------------------------
# CloudWatch alarms in the customer's account, sent by SNS email to the project's
# spend-alert recipients: AWS sends every email, never DavDeploy.

ALARM_PERIOD_SECONDS = 300
ERROR_THRESHOLD = 5


def alarm_prefix(project_id: str) -> str:
    """``davdeploy-ops-<20 hex>``: every alarm and the topic of one project start with it."""
    import hashlib

    return f"davdeploy-ops-{hashlib.sha256(project_id.encode()).hexdigest()[:20]}"


def _target_sum(targets: list[tuple[str, str]], metric: str, stat: str) -> list[dict[str, Any]]:
    """One series: ``metric`` summed over every target group of the service.

    ECS Express keeps a standby target group beside the serving one, so an alarm on
    each group alone would fire for the standby, which never has a healthy task.
    """
    queries: list[dict[str, Any]] = [
        {"Id": f"m{index}", "ReturnData": False, "MetricStat": {
            "Metric": {"Namespace": "AWS/ApplicationELB", "MetricName": metric,
                       "Dimensions": [{"Name": "TargetGroup", "Value": group},
                                      {"Name": "LoadBalancer", "Value": balancer}]},
            "Period": ALARM_PERIOD_SECONDS, "Stat": stat}}
        for index, (group, balancer) in enumerate(targets)]
    expression = " + ".join(f"FILL(m{index}, 0)" for index in range(len(targets)))
    return [*queries, {"Id": "total", "ReturnData": True, "Expression": expression, "Label": metric}]


def alarm_specs(prefix: str, workload: Workload, targets: list[tuple[str, str]]) -> list[dict[str, Any]]:
    """The alarms a workload gets: server errors, and (for containers) no healthy task."""
    specs: list[dict[str, Any]] = []
    if targets:
        specs.append({"AlarmName": f"{prefix}-server-errors", "Metrics": _target_sum(
                          targets, "HTTPCode_Target_5XX_Count", "Sum"),
                      "Threshold": ERROR_THRESHOLD, "ComparisonOperator": "GreaterThanOrEqualToThreshold",
                      "EvaluationPeriods": 1, "TreatMissingData": "notBreaching",
                      "AlarmDescription": f"{workload.name}: {ERROR_THRESHOLD} or more server errors in 5 minutes"})
        specs.append({"AlarmName": f"{prefix}-unhealthy", "Metrics": _target_sum(targets, "HealthyHostCount",
                                                                                 "Minimum"),
                      "Threshold": 1, "ComparisonOperator": "LessThanThreshold", "EvaluationPeriods": 2,
                      "TreatMissingData": "breaching",
                      "AlarmDescription": f"{workload.name}: no healthy task for 10 minutes"})
    for index, function in enumerate(workload.functions):
        specs.append({"AlarmName": f"{prefix}-function-errors-{index}", "Namespace": "AWS/Lambda",
                      "MetricName": "Errors", "Statistic": "Sum", "Period": ALARM_PERIOD_SECONDS,
                      "Dimensions": [{"Name": "FunctionName", "Value": function}],
                      "Threshold": ERROR_THRESHOLD, "ComparisonOperator": "GreaterThanOrEqualToThreshold",
                      "EvaluationPeriods": 1, "TreatMissingData": "notBreaching",
                      "AlarmDescription": f"{function}: {ERROR_THRESHOLD} or more errors in 5 minutes"})
    return specs


def _alarm_names(cloudwatch: Any, prefix: str) -> set[str]:
    names: set[str] = set()
    for page in cloudwatch.get_paginator("describe_alarms").paginate(AlarmNamePrefix=f"{prefix}-",
                                                                      AlarmTypes=["MetricAlarm"]):
        names |= {item["AlarmName"] for item in page.get("MetricAlarms") or ()}
    return names


def _sync_subscriptions(sns: Any, topic_arn: str, emails: list[str]) -> None:
    """Subscribe each address once; drop confirmed subscriptions of addresses no longer listed."""
    current: dict[str, str] = {}
    for page in sns.get_paginator("list_subscriptions_by_topic").paginate(TopicArn=topic_arn):
        for item in page.get("Subscriptions") or ():
            if item.get("Protocol") == "email":
                current[str(item.get("Endpoint", "")).lower()] = str(item.get("SubscriptionArn", ""))
    wanted = {email.lower() for email in emails}
    for email in sorted(wanted - set(current)):
        sns.subscribe(TopicArn=topic_arn, Protocol="email", Endpoint=email)
    for email, arn in current.items():
        # A pending subscription has no ARN yet and lapses by itself.
        if email not in wanted and arn.startswith("arn:"):
            sns.unsubscribe(SubscriptionArn=arn)


def sync_alarms(cloudwatch: Any, sns: Any, elb: Any, workload: Workload, *, project_id: str, account_id: str,
                region: str, emails: list[str]) -> dict[str, Any]:
    """Make the project's alarms and topic match the workload and the recipients."""
    prefix = alarm_prefix(project_id)
    targets = _target_groups(elb, workload.project_tag) if workload.kind == "container" and workload.project_tag else []
    specs = alarm_specs(prefix, workload, targets)
    if not specs or not emails:
        remove_alarms(cloudwatch, sns, project_id=project_id, account_id=account_id, region=region)
        return {"state": "NO_RECIPIENTS" if specs else "NOT_SUPPORTED", "alarms": []}
    tags = [{"Key": "ManagedBy", "Value": "davdeploy"}]
    topic = sns.create_topic(Name=f"{prefix}-alerts", Tags=tags)["TopicArn"]
    _sync_subscriptions(sns, topic, emails)
    for spec in specs:
        cloudwatch.put_metric_alarm(**spec, ActionsEnabled=True,
                                    AlarmActions=[topic], OKActions=[topic], Tags=tags)
    stale = sorted(_alarm_names(cloudwatch, prefix) - {spec["AlarmName"] for spec in specs})
    if stale:
        cloudwatch.delete_alarms(AlarmNames=stale)
    return {"state": "ACTIVE", "alarms": [spec["AlarmName"] for spec in specs]}


def topic_arn(project_id: str, *, account_id: str, region: str) -> str:
    return f"arn:aws:sns:{region}:{account_id}:{alarm_prefix(project_id)}-alerts"


def remove_alarms(cloudwatch: Any, sns: Any, *, project_id: str, account_id: str, region: str) -> None:
    """Delete the project's alarms and its topic (and with it every subscription)."""
    names = sorted(_alarm_names(cloudwatch, alarm_prefix(project_id)))
    if names:
        cloudwatch.delete_alarms(AlarmNames=names)
    # DeleteTopic succeeds for a topic that does not exist.
    sns.delete_topic(TopicArn=topic_arn(project_id, account_id=account_id, region=region))


def read_alarms(cloudwatch: Any, project_id: str) -> list[dict[str, Any]]:
    """Each alarm's name, what it watches and whether it is firing."""
    alarms = []
    for page in cloudwatch.get_paginator("describe_alarms").paginate(AlarmNamePrefix=f"{alarm_prefix(project_id)}-",
                                                                      AlarmTypes=["MetricAlarm"]):
        for item in page.get("MetricAlarms") or ():
            alarms.append({"name": item["AlarmName"], "description": item.get("AlarmDescription"),
                           "state": item.get("StateValue"), "since": str(item.get("StateUpdatedTimestamp") or "")})
    return sorted(alarms, key=lambda item: item["name"])
