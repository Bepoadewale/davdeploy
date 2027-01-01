"""Create or update DavDeploy's external uptime checks and their alarms (idempotent).

Route 53 health checkers in several regions request the public site and the API's
/healthz/deep every 30 seconds. After three failures in a row a check turns unhealthy, and a
CloudWatch alarm notifies the operations SNS topic (email, and SMS if subscribed).

Run as an operator: python scripts/ops/ensure_uptime_checks.py [--topic-arn ARN]
"""

from __future__ import annotations

import argparse
import uuid

import boto3

CHECKS = {
    "davdeploy-site": {
        "FullyQualifiedDomainName": "davdeploy.tech",
        "ResourcePath": "/",
        "SearchString": "DavDeploy",
    },
    "davdeploy-api": {
        "FullyQualifiedDomainName": "api.davdeploy.tech",
        # The deep check runs a real query and reads every secret: /healthz stayed
        # green through the 1 January 2027 outage while real requests failed.
        "ResourcePath": "/healthz/deep",
        "SearchString": '"status":"ok"',
    },
}
REGIONS = ["us-east-1", "us-west-2", "eu-west-1"]


def existing_checks(route53) -> dict[str, str]:
    found: dict[str, str] = {}
    for page in route53.get_paginator("list_health_checks").paginate():
        ids = [item["Id"] for item in page["HealthChecks"]]
        for start in range(0, len(ids), 10):
            tags = route53.list_tags_for_resources(
                ResourceType="healthcheck", ResourceIds=ids[start : start + 10]
            )
            for resource in tags["ResourceTagSets"]:
                for tag in resource["Tags"]:
                    if tag["Key"] == "Name" and tag["Value"] in CHECKS:
                        found[tag["Value"]] = resource["ResourceId"]
    return found


def ensure(topic_arn: str) -> None:
    route53 = boto3.client("route53")
    cloudwatch = boto3.client("cloudwatch", region_name="us-east-1")  # Route 53 metrics live here
    found = existing_checks(route53)
    for name, target in CHECKS.items():
        config = {
            "Port": 443,
            "Type": "HTTPS_STR_MATCH",
            "RequestInterval": 30,
            "FailureThreshold": 3,
            "EnableSNI": True,
            "Regions": REGIONS,
            **target,
        }
        if name in found:
            check_id = found[name]
            update = {
                key: value
                for key, value in config.items()
                if key not in {"Type", "RequestInterval"}
            }
            route53.update_health_check(HealthCheckId=check_id, **update)
        else:
            check_id = route53.create_health_check(
                CallerReference=str(uuid.uuid4()), HealthCheckConfig=config
            )["HealthCheck"]["Id"]
            route53.change_tags_for_resource(
                ResourceType="healthcheck",
                ResourceId=check_id,
                AddTags=[{"Key": "Name", "Value": name}, {"Key": "project", "Value": "davdeploy"}],
            )
        cloudwatch.put_metric_alarm(
            AlarmName=f"{name}-down",
            AlarmDescription=f"https://{target['FullyQualifiedDomainName']}{target['ResourcePath']} failed external checks from {len(REGIONS)} regions.",
            Namespace="AWS/Route53",
            MetricName="HealthCheckStatus",
            Dimensions=[{"Name": "HealthCheckId", "Value": check_id}],
            Statistic="Minimum",
            Period=60,
            EvaluationPeriods=2,
            Threshold=1,
            ComparisonOperator="LessThanThreshold",
            TreatMissingData="breaching",
            AlarmActions=[topic_arn],
            OKActions=[topic_arn],
        )
        print(f"{name}: health check {check_id}, alarm {name}-down")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--topic-arn", default="arn:aws:sns:us-east-1:654654474502:davdeploy-operations"
    )
    ensure(parser.parse_args().topic_arn)
