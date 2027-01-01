"""Every survivor the teardown verifier can report is accepted in the teardown record.

The dispatcher rejects a whole build result whose record it cannot validate, as an
uncertain outcome; a survivor of a kind it did not know would then hide what is left.
"""

from __future__ import annotations

import dataclasses

from botocore.exceptions import ClientError
from davdeploy.nova_apply_dispatch import _valid_teardown_outcome, customer_teardown_outcome
from davdeploy.nova_teardown import BlueprintResources, verify_blueprint_teardown

SUFFIX = "0123456789abcdef0123"
ACCOUNT = "123456789012"
NAME = f"davdeploy-{SUFFIX}"
ELB = f"arn:aws:elasticloadbalancing:us-east-1:{ACCOUNT}"

# One recorded resource per field, in the form nova_teardown records it.
RECORDED = {
    "tables": f"{NAME}-records", "buckets": f"davdeploy-{ACCOUNT}-{SUFFIX}", "queues": f"{NAME}-jobs",
    "functions": f"{NAME}-handler", "roles": f"{NAME}-tasks", "clusters": f"{NAME}-db",
    "instances": f"{NAME}-db-writer", "subnet_groups": f"{NAME}-db", "security_groups": "sg-0123456789abcdef0",
    "vpcs": "vpc-0123456789abcdef0", "subnets": "subnet-0123456789abcdef0", "services": NAME,
    "repositories": f"{NAME}-image", "log_groups": f"/davdeploy/vm/{NAME}",
    "internet_gateways": "igw-0123456789abcdef0", "route_tables": "rtb-0123456789abcdef0",
    "caches": f"{NAME}-cache", "parameters": f"{NAME}-cache-host", "distributions": "E1ABCDEF2GHIJK",
    "access_controls": "E2ABCDEF2GHIJK",
    "certificates": f"arn:aws:acm:us-east-1:{ACCOUNT}:certificate/01234567-89ab-cdef-0123-456789abcdef",
    "vm_instances": "i-0123456789abcdef0", "launch_templates": "lt-0123456789abcdef0",
    "kubernetes_clusters": NAME, "load_balancers": f"{ELB}:loadbalancer/app/{NAME}/0123456789abcdef",
    "target_groups": f"{ELB}:targetgroup/{NAME}/0123456789abcdef", "user_pools": "us-east-1_AbC123xyz",
}


class _Unanswered:
    """Every AWS call fails with an unexpected error, so every resource is an UNVERIFIED survivor."""

    def __getattr__(self, operation):
        def call(**_kwargs):
            raise ClientError({"Error": {"Code": "ThrottlingException"}}, operation)
        return call


def test_every_field_the_verifier_checks_is_covered():
    fields = {field.name for field in dataclasses.fields(BlueprintResources)} - {"final_snapshots", "unrecorded"}
    assert fields == set(RECORDED)


def test_a_survivor_of_every_kind_is_a_valid_record():
    resources = BlueprintResources(**{
        field.name: (RECORDED[field.name],) if field.name in RECORDED else field.default
        for field in dataclasses.fields(BlueprintResources)
    })
    client = _Unanswered()
    teardown = verify_blueprint_teardown(
        resources, dynamodb=client, s3=client, sqs=client, lambda_client=client, iam=client,
        expected_bucket_owner=ACCOUNT, rds=client, ec2=client, ecs=client, ecr=client, logs=client,
        cloudfront=client, elasticache=client, ssm=client, acm=client, eks=client, elbv2=client, cognito=client)
    assert teardown["status"] == "TEARDOWN_INCOMPLETE" and len(teardown["survivors"]) == len(RECORDED)
    assert _valid_teardown_outcome("TEARDOWN_INCOMPLETE", teardown)
    assert customer_teardown_outcome("TEARDOWN_INCOMPLETE", teardown)["survivors"] == teardown["survivors"]
    # Still present, rather than unverified, is accepted too.
    present = {**teardown, "survivors": [{**item, "code": "STILL_PRESENT"} for item in teardown["survivors"]]}
    assert _valid_teardown_outcome("TEARDOWN_INCOMPLETE", present)


def test_a_name_outside_the_tenant_forms_is_still_refused():
    for item in ({"kind": "cache", "name": "someone-elses-cache"}, {"kind": "distribution", "name": "not-an-id"},
                 {"kind": "user_pool", "name": "pool"}, {"kind": "unknown", "name": NAME}):
        record = {"status": "TEARDOWN_INCOMPLETE", "checked": 1, "survivors": [{**item, "code": "STILL_PRESENT"}]}
        assert not _valid_teardown_outcome("TEARDOWN_INCOMPLETE", record), item
