"""The container web service's public health gate and its verified teardown."""

from __future__ import annotations

import pytest
from botocore.exceptions import ClientError
from davdeploy.nova_apply_dispatch import _valid_teardown_item
from davdeploy.nova_health_probes import (
    NovaHealthProbeError,
    container_endpoint,
    public_sender,
    run_container_health,
)
from davdeploy.nova_teardown import (
    NovaTeardownError,
    blueprint_resources,
    verify_blueprint_teardown,
)

SUFFIX = "c17534630b5dfcafebe9"
NAME = f"davdeploy-{SUFFIX}"
ENDPOINT = "https://da-71493f13674f45dca2fb77ad1b9a8508.ecs.us-east-1.on.aws"
TAGS = {"DavDeployManagedBy": "davdeploy"}


def _resource(kind: str, **values) -> dict:
    return {"mode": "managed", "type": kind, "values": values}


def state(*extra: dict, service: dict | None = None) -> dict:
    resources = [
        _resource("aws_ecs_express_gateway_service", **{
            "service_name": NAME, "cluster": "default",
            "ingress_paths": [{"access_type": "PUBLIC", "endpoint": ENDPOINT}], **(service or {}),
        }),
        _resource("aws_ecr_repository", name=f"{NAME}-app"),
        _resource("aws_cloudwatch_log_group", name=f"/aws/ecs/{NAME}"),
        _resource("aws_vpc", id="vpc-0123456789abcdef0", tags_all=TAGS),
        _resource("aws_subnet", id="subnet-0123456789abcdef0", tags_all=TAGS),
        _resource("aws_internet_gateway", id="igw-0123456789abcdef0", tags_all=TAGS),
        _resource("aws_route_table", id="rtb-0123456789abcdef0", tags_all=TAGS),
        _resource("aws_route", id="r-rtb-0123456789abcdef01080289494"),
        *extra,
    ]
    return {"values": {"root_module": {"resources": resources}}}


def test_the_health_gate_probes_the_services_one_public_endpoint():
    assert container_endpoint(state(), region="us-east-1") == ENDPOINT


@pytest.mark.parametrize("document,region", [
    (state(_resource("aws_ecs_express_gateway_service", service_name=NAME)), "us-east-1"),
    (state(service={"ingress_paths": [{"access_type": "PUBLIC", "endpoint": "https://example.com"}]}), "us-east-1"),
    (state(service={"ingress_paths": []}), "us-east-1"),
    (state(), "us-west-2"),
])
def test_the_health_gate_refuses_any_other_endpoint(document, region):
    with pytest.raises(NovaHealthProbeError):
        container_endpoint(document, region=region)


class Clock:
    def __init__(self):
        self.now = 0.0

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def monotonic(self) -> float:
        return self.now


ASSERTION = {"kind": "http_response", "target_resource_id": "service", "path": "/healthz"}


def test_a_starting_service_is_probed_until_it_answers():
    answers = iter([OSError("refused"), (503, None), (200, None)])
    seen: list[str] = []

    def send(method, url, headers, body):
        seen.append(url)
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    clock = Clock()
    [result] = run_container_health([ASSERTION], endpoint=ENDPOINT, send=send, sleep=clock.sleep, monotonic=clock.monotonic)
    assert result.passed and result.code == "PASSED"
    assert seen == [f"{ENDPOINT}/healthz"] * 3


def test_a_service_that_never_answers_fails_after_its_warm_up_window():
    clock = Clock()
    [result] = run_container_health([ASSERTION], endpoint=ENDPOINT, send=lambda *a: (502, None),
                                    sleep=clock.sleep, monotonic=clock.monotonic)
    assert (result.passed, result.code) == (False, "HTTP_502")
    assert 590 <= clock.now <= 600


def test_only_http_health_is_offered_for_a_container():
    results = run_container_health(
        [{"kind": "database_roundtrip", "target_resource_id": "records"}, {**ASSERTION, "path": "healthz"}],
        endpoint=ENDPOINT, send=lambda *a: (200, None),
    )
    assert [result.code for result in results] == ["UNSUPPORTED_ASSERTION", "UNSUPPORTED_ASSERTION"]
    with pytest.raises(ValueError):
        public_sender()("GET", "http://example.com/", {}, None)


def test_teardown_records_every_container_resource_it_must_prove_absent():
    resources = blueprint_resources(state(), account_id="654654474502", name_suffix=SUFFIX)
    assert resources.services == (NAME,)
    assert resources.repositories == (f"{NAME}-app",)
    assert resources.log_groups == (f"/aws/ecs/{NAME}",)
    assert resources.internet_gateways == ("igw-0123456789abcdef0",)
    assert resources.route_tables == ("rtb-0123456789abcdef0",)


@pytest.mark.parametrize("service", [{"service_name": "someone-else"}, {"cluster": "production"}])
def test_teardown_refuses_a_service_outside_the_tenant(service):
    with pytest.raises(NovaTeardownError):
        blueprint_resources(state(service=service), account_id="654654474502", name_suffix=SUFFIX)


def _missing(code: str):
    def raise_missing(*args, **kwargs):
        raise ClientError({"Error": {"Code": code}}, "Describe")
    return raise_missing


class Absent:
    def __init__(self, service_status: str = "INACTIVE", log_groups: tuple = ()):
        self.service_status, self.groups = service_status, log_groups
        self.describe_vpcs = _missing("InvalidVpcID.NotFound")
        self.describe_subnets = _missing("InvalidSubnetID.NotFound")
        self.describe_internet_gateways = _missing("InvalidInternetGatewayID.NotFound")
        self.describe_route_tables = _missing("InvalidRouteTableID.NotFound")
        self.describe_repositories = _missing("RepositoryNotFoundException")

    def describe_services(self, cluster, services):
        return {"services": [{"serviceName": services[0], "status": self.service_status}]}

    def describe_log_groups(self, logGroupNamePrefix):
        return {"logGroups": [{"logGroupName": name} for name in self.groups]}


def _verify(client: Absent) -> dict:
    resources = blueprint_resources(state(), account_id="654654474502", name_suffix=SUFFIX)
    return verify_blueprint_teardown(
        resources, dynamodb=None, s3=None, sqs=None, lambda_client=None, iam=None,
        expected_bucket_owner="654654474502", ec2=client, ecs=client, ecr=client, logs=client,
    )


def test_a_destroyed_container_service_is_verified_absent():
    outcome = _verify(Absent())
    assert outcome["status"] == "DESTROYED_VERIFIED" and outcome["checked"] == 7
    assert all(_valid_teardown_item({**item, "code": "STILL_PRESENT"}, frozenset({"STILL_PRESENT"}))
               for item in _survivor_items())


def _survivor_items() -> list[dict]:
    return _verify(Absent(service_status="DRAINING", log_groups=(f"/aws/ecs/{NAME}",)))["survivors"]


def test_a_draining_service_or_a_kept_log_group_is_a_survivor():
    assert {(item["kind"], item["code"]) for item in _survivor_items()} == {
        ("service", "STILL_PRESENT"), ("log_group", "STILL_PRESENT"),
    }


def test_teardown_records_the_worker_service_its_queues_and_task_role():
    worker = [
        _resource("aws_ecs_service", name=f"{NAME}-worker", cluster="arn:aws:ecs:us-east-1:654654474502:cluster/default"),
        _resource("aws_sqs_queue", name=f"{NAME}-jobs"),
        _resource("aws_sqs_queue", name=f"{NAME}-jobs-dead-letter"),
        _resource("aws_iam_role", name=f"{NAME}-tasks"),
        _resource("aws_ecs_task_definition", family=f"{NAME}-worker"),
    ]
    resources = blueprint_resources(state(*worker), account_id="654654474502", name_suffix=SUFFIX)
    assert resources.services == (NAME, f"{NAME}-worker")
    assert resources.queues == (f"{NAME}-jobs", f"{NAME}-jobs-dead-letter")
    assert resources.roles == (f"{NAME}-tasks",)
    with pytest.raises(NovaTeardownError):
        blueprint_resources(state(_resource("aws_ecs_service", name="someone-else-worker", cluster="default")),
                            account_id="654654474502", name_suffix=SUFFIX)


def test_a_service_tainted_by_a_failed_create_is_torn_down_by_its_recorded_arn():
    # A create that timed out leaves only service_arn in state; the teardown still removes it.
    tainted = {"service_name": None, "cluster": None,
               "service_arn": f"arn:aws:ecs:eu-west-1:123456789012:service/default/{NAME}"}
    resources = blueprint_resources(state(service=tainted), account_id="123456789012", name_suffix=SUFFIX)
    assert resources.services == (NAME,)
    for foreign in (f"arn:aws:ecs:eu-west-1:123456789012:service/default/davdeploy-{'0' * 20}",
                    f"arn:aws:ecs:eu-west-1:123456789012:service/other/{NAME}", None):
        with pytest.raises(NovaTeardownError, match="outside the tenant scope"):
            blueprint_resources(state(service={**tainted, "service_arn": foreign}), account_id="123456789012",
                                name_suffix=SUFFIX)
