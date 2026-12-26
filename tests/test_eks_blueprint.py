"""The Kubernetes blueprint: one EKS Auto Mode cluster behind a load balancer and CloudFront.

The fixtures are a real Terraform 1.14.7 / AWS provider 5.100.0 plan of the
compiled blueprint (a local replay of the hosted plan runner).
"""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest
from davdeploy import kubernetes_workload as kube
from davdeploy.generated_deployment_contract import GeneratedDeploymentProposal
from davdeploy.generated_plan_eks_policy import (
    BALANCER_ADDRESS,
    EDGE_ADDRESS,
    FIREWALL_ADDRESS,
    REPOSITORY_ADDRESS,
    check_eks_blueprint,
    eks_blueprint_shape_valid,
    is_eks_blueprint_plan,
)
from davdeploy.nova_container_image_push import (
    KUBERNETES_CLEANUP,
    KUBERNETES_WORKLOAD,
    container_image_push_block,
    kubernetes_workload_blocks,
)
from davdeploy.nova_eks_blueprint import (
    CLUSTER_ADDRESS,
    EKS_NODE_INSTANCE_TYPE,
    TARGET_GROUP_ADDRESS,
    WORKLOAD_IMAGE_TAG,
    eks_workload,
    is_eks_revision,
)

FIXTURES = Path(__file__).parent / "fixtures" / "eks"
ACCOUNT = "654654474502"
CLUSTER = "davdeploy-c17534630b5dfcafebe9"


def plan() -> dict:
    return json.loads((FIXTURES / "plan.json").read_text())


def proposal() -> GeneratedDeploymentProposal:
    return GeneratedDeploymentProposal.model_validate_json((FIXTURES / "proposal.json").read_text())


def resources(document: dict) -> tuple[dict, ...]:
    return tuple(document["planned_values"]["root_module"]["resources"])


def values(document: dict, address: str) -> dict:
    return next(item for item in resources(document) if item["address"] == address)["values"]


def trusted(value: GeneratedDeploymentProposal) -> dict:
    push = container_image_push_block(value)
    assert push is not None
    steps = kubernetes_workload_blocks(value)
    assert steps is not None
    return {"resource": {"terraform_data": {"account_guard": {}, "container_image_push": push[0], **steps}}}


def _check(document: dict, configuration: dict | None = None):
    value = proposal()
    return check_eks_blueprint(document, resources(document), account_id=ACCOUNT, region="us-east-1",
                               proposal=value, trusted_configuration=configuration or trusted(value))


def _denials(document: dict, configuration: dict | None = None) -> set[str]:
    findings, _ = _check(document, configuration)
    return {code for severity, code, *_ in findings if severity == "deny"}


def test_the_real_plan_is_the_blueprint_shape_with_only_reviews():
    findings, repositories = _check(plan())
    assert {severity for severity, *_ in findings} == {"review"}
    assert repositories == frozenset({REPOSITORY_ADDRESS})
    assert eks_blueprint_shape_valid(plan(), resources(plan()), region="us-east-1")


def test_the_cluster_is_auto_mode_with_the_customer_stacks_roles_and_names_its_workload():
    cluster = values(plan(), CLUSTER_ADDRESS)
    assert cluster["compute_config"][0]["node_pools"] == ["system"]
    assert cluster["role_arn"].endswith("davdeployEksCluster-3964addb-9f00-4c87-b829-2c3cd3b0b48c")
    assert cluster["access_config"][0]["authentication_mode"] == "API"
    image, port, health = eks_workload(cluster["tags"])
    assert image.startswith(f"{ACCOUNT}.dkr.ecr.us-east-1.amazonaws.com/{CLUSTER}-app@sha256:")
    assert (port, health) == (8000, "/healthz")
    assert values(plan(), TARGET_GROUP_ADDRESS)["tags"]["eks:eks-cluster-name"] == CLUSTER


@pytest.mark.parametrize(("address", "mutate", "code"), [
    (CLUSTER_ADDRESS, lambda v: v["compute_config"][0].update(node_pools=["system", "general-purpose"]),
     "eks_cluster_invalid"),
    (CLUSTER_ADDRESS, lambda v: v["compute_config"][0].update(
        node_role_arn=f"arn:aws:iam::{ACCOUNT}:role/Admin"), "eks_cluster_invalid"),
    (CLUSTER_ADDRESS, lambda v: v["access_config"][0].update(authentication_mode="API_AND_CONFIG_MAP"),
     "eks_cluster_invalid"),
    (CLUSTER_ADDRESS, lambda v: v["tags"].update({
        WORKLOAD_IMAGE_TAG: "123456789012.dkr.ecr.us-east-1.amazonaws.com/other@sha256:" + "a" * 64}),
     "eks_cluster_invalid"),
    (TARGET_GROUP_ADDRESS, lambda v: v.update(port=22), "eks_target_group_invalid"),
    (FIREWALL_ADDRESS, lambda v: v["ingress"][0].update(cidr_blocks=["0.0.0.0/0"]), "eks_firewall_invalid"),
    (BALANCER_ADDRESS, lambda v: v.update(internal=True), "eks_balancer_invalid"),
    (EDGE_ADDRESS, lambda v: v["default_cache_behavior"][0].update(viewer_protocol_policy="allow-all"),
     "eks_edge_invalid"),
])
def test_any_change_to_the_shape_is_denied(address, mutate, code):
    document = deepcopy(plan())
    mutate(values(document, address))
    assert code in _denials(document)
    assert not eks_blueprint_shape_valid(document, resources(document), region="us-east-1")


def test_an_extra_resource_or_a_tampered_runner_step_is_denied():
    document = deepcopy(plan())
    document["planned_values"]["root_module"]["resources"].append(
        {"address": "aws_eks_node_group.extra", "type": "aws_eks_node_group", "values": {}})
    assert "eks_inventory_unsupported" in _denials(document)
    configuration = trusted(proposal())
    configuration["resource"]["terraform_data"][KUBERNETES_WORKLOAD]["provisioner"][0]["local-exec"][
        "command"] += " ; curl evil"
    assert "eks_runner_steps_invalid" in _denials(plan(), configuration)


def test_only_a_cluster_naming_a_workload_is_the_blueprints():
    assert is_eks_blueprint_plan(resources(plan()))
    legacy = deepcopy(plan())
    values(legacy, CLUSTER_ADDRESS)["tags"].pop(WORKLOAD_IMAGE_TAG)
    assert not is_eks_blueprint_plan(resources(legacy))
    assert is_eks_revision({"summary": {"selected_profile": "aws-eks-governed"}})


def test_the_runner_steps_apply_the_approved_digest_and_clean_up_before_the_cluster_goes():
    steps = kubernetes_workload_blocks(proposal())
    image = eks_workload(values(plan(), CLUSTER_ADDRESS)["tags"])[0]
    apply = steps[KUBERNETES_WORKLOAD]
    assert apply["provisioner"][0]["local-exec"]["command"].startswith(
        f"python3.12 -m davdeploy.kubernetes_workload apply ${{aws_eks_cluster.cluster.name}} {image} 8000 /healthz")
    assert "terraform_data.container_image_push" in apply["depends_on"]
    cleanup = steps[KUBERNETES_CLEANUP]
    assert cleanup["provisioner"][0]["local-exec"]["when"] == "destroy"
    assert CLUSTER_ADDRESS in cleanup["depends_on"]


class FakeApi:
    def __init__(self, responses):
        self.calls, self.responses = [], responses

    def request(self, method, path, body=None, content_type="application/json"):
        self.calls.append((method, path, body, content_type))
        return self.responses(method, path)


TARGET = f"arn:aws:elasticloadbalancing:us-east-1:{ACCOUNT}:targetgroup/{CLUSTER}/0123456789abcdef"
IMAGE = f"{ACCOUNT}.dkr.ecr.us-east-1.amazonaws.com/{CLUSTER}-app@sha256:" + "b" * 64


def test_the_node_pool_is_pinned_and_the_binding_admits_only_the_balancer():
    objects = dict(kube.workload_objects(IMAGE, 8000, "/healthz", TARGET, "sg-0123456789abcdef0"))
    pool = objects["/apis/karpenter.sh/v1/nodepools/davdeploy"]["spec"]
    assert pool["template"]["spec"]["requirements"][0]["values"] == [EKS_NODE_INSTANCE_TYPE]
    assert pool["limits"] == {"cpu": "4"}
    binding = objects["/apis/eks.amazonaws.com/v1/namespaces/default/targetgroupbindings/app"]["spec"]
    assert binding["targetGroupARN"] == TARGET
    assert binding["networking"]["ingress"][0]["from"] == [{"securityGroup": {"groupID": "sg-0123456789abcdef0"}}]
    pod = objects["/apis/apps/v1/namespaces/default/deployments/app"]["spec"]["template"]["spec"]
    assert pod["nodeSelector"] == {"karpenter.sh/nodepool": "davdeploy"}
    assert pod["containers"][0]["image"] == IMAGE


def test_apply_server_side_applies_then_waits_for_an_available_pod():
    ready = iter([{}, {"status": {"updatedReplicas": 1, "availableReplicas": 1}}])
    api = FakeApi(lambda method, path: (200, next(ready) if method == "GET" else {}))
    kube.apply_workload(api, IMAGE, 8000, "/healthz", TARGET, "sg-0123456789abcdef0", sleep=lambda _: None)
    patches = [call for call in api.calls if call[0] == "PATCH"]
    assert len(patches) == 4 and all("fieldManager=davdeploy&force=true" in call[1] for call in patches)
    assert {call[3] for call in patches} == {"application/apply-patch+yaml"}


def test_delete_removes_in_reverse_and_waits_for_the_nodes_to_go():
    nodes = iter([{"items": [{}]}, {"items": []}])
    api = FakeApi(lambda method, path: (404, {}) if method == "DELETE" else (200, next(nodes)))
    kube.delete_workload(api, sleep=lambda _: None)
    deletes = [call[1] for call in api.calls if call[0] == "DELETE"]
    assert deletes[0].endswith("/targetgroupbindings/app") and deletes[-1].endswith("/nodepools/davdeploy")


def test_the_step_takes_only_davdeploys_own_arguments(monkeypatch):
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    with pytest.raises(kube.KubernetesWorkloadError):
        kube.main(["apply", "kube-system", IMAGE, "8000", "/healthz", TARGET, "sg-0123456789abcdef0"])
    with pytest.raises(kube.KubernetesWorkloadError):
        kube.main(["apply", CLUSTER, "nginx:latest", "8000", "/healthz", TARGET, "sg-0123456789abcdef0"])
    with pytest.raises(kube.KubernetesWorkloadError):
        kube.main(["delete", CLUSTER, "extra"])


def test_deleting_from_a_cluster_that_never_existed_succeeds(monkeypatch):
    monkeypatch.setenv("AWS_REGION", "us-east-1")

    class ResourceNotFoundException(Exception):
        pass

    class Session:
        def client(self, *_args, **_kwargs):
            class Eks:
                def describe_cluster(self, name):
                    raise ResourceNotFoundException(name)
            return Eks()

    assert kube.main(["delete", CLUSTER], session_factory=Session) == 0


ROLE = f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-3964addb-9f00-4c87-b829-2c3cd3b0b48c"


def _apply_access(document: dict):
    from davdeploy.nova_apply_access import BlueprintApplyScope, build_nova_apply_access_policy

    tag = values(plan(), CLUSTER_ADDRESS)["tags"]["DavDeployProject"]
    scope = BlueprintApplyScope(name_suffix=CLUSTER.removeprefix("davdeploy-"), project_tag=tag, kubernetes=True)
    return build_nova_apply_access_policy(document, account_id=ACCOUNT, region="us-east-1", blueprint_scope=scope)


def test_the_apply_session_fits_sts_and_is_probed_as_a_kubernetes_session():
    from davdeploy.nova_apply_access import kubernetes_simulation_targets

    access = _apply_access(plan())
    assert len(json.dumps(access.document, separators=(",", ":"))) <= 2048
    targets = kubernetes_simulation_targets(access.document, role_arn=ROLE)
    assert targets is not None
    probed = {(resource, action) for resource, actions, _ in targets for action in actions}
    assert ("*", "eks:CreateCluster") in probed
    assert (f"arn:aws:eks:us-east-1:{ACCOUNT}:cluster/{CLUSTER}", "eks:DeleteCluster") in probed
    assert (f"arn:aws:iam::{ACCOUNT}:role/davdeployEksNode-3964addb-9f00-4c87-b829-2c3cd3b0b48c",
            "iam:PassRole") in probed


def test_a_plan_naming_another_tenants_cluster_gets_no_session():
    from davdeploy.nova_apply_access import NovaApplyAccessPolicyError

    document = deepcopy(plan())
    for change in document["resource_changes"]:
        if change["type"] == "aws_eks_cluster":
            change["change"]["after"]["name"] = "davdeploy-ffffffffffffffffffff"
    with pytest.raises(NovaApplyAccessPolicyError, match="outside its tenant prefix"):
        _apply_access(document)


def test_the_ceiling_passes_only_the_stacks_roles_and_requires_the_tag():
    from davdeploy.nova_apply_access import build_nova_apply_kubernetes_policy

    statements = build_nova_apply_kubernetes_policy(ROLE)["Statement"]
    passes = [item for item in statements if item.get("Action") == "iam:PassRole"]
    assert [item["Condition"]["StringEquals"]["iam:PassedToService"] for item in passes] == [
        "eks.amazonaws.com", "ec2.amazonaws.com"]
    assert passes[1]["Resource"].endswith("davdeployEksNode-3964addb-9f00-4c87-b829-2c3cd3b0b48c")
    owned_only = next(item for item in statements if item["Effect"] == "Deny"
                      and "aws:ResourceTag/DavDeployProject" in item["Condition"]["Null"])
    assert "eks:TagResource" not in owned_only["Action"]
    denies = [item for item in statements if item["Effect"] == "Deny"]
    assert any("eks:CreateCluster" in item["Action"] and "aws:RequestTag/DavDeployProject" in item["Condition"]["Null"]
               for item in denies)


def test_the_plan_role_reads_only_this_cluster():
    from davdeploy.nova_plan_access import build_nova_plan_access_policy

    document = build_nova_plan_access_policy(proposal(), account_id=ACCOUNT, region="us-east-1").document
    scoped = next(item for item in document["Statement"] if "NotResource" in item)
    assert f"arn:aws:eks:us-east-1:{ACCOUNT}:cluster/{CLUSTER}" in scoped["NotResource"]
    assert len(json.dumps(document, separators=(",", ":"))) <= 2048


def test_teardown_records_the_cluster_balancer_and_target_group_and_waits_for_the_nodes():
    from botocore.exceptions import ClientError
    from davdeploy.nova_teardown import blueprint_resources, verify_blueprint_teardown

    balancer = f"arn:aws:elasticloadbalancing:us-east-1:{ACCOUNT}:loadbalancer/app/{CLUSTER}/0123456789abcdef"
    state = {"values": {"root_module": {"resources": [
        {"mode": "managed", "type": "aws_eks_cluster", "values": {"name": CLUSTER}},
        {"mode": "managed", "type": "aws_lb", "values": {"name": CLUSTER, "arn": balancer}},
        {"mode": "managed", "type": "aws_lb_target_group", "values": {"name": CLUSTER, "arn": TARGET}},
    ]}}}
    resources = blueprint_resources(state, account_id=ACCOUNT, name_suffix=CLUSTER.removeprefix("davdeploy-"))
    assert resources.kubernetes_clusters == (CLUSTER,)
    assert (resources.load_balancers, resources.target_groups) == ((balancer,), (TARGET,))

    def missing(code):
        def raise_it(**_kwargs):
            raise ClientError({"Error": {"Code": code}}, "Describe")
        return raise_it

    class Client:
        def __init__(self, **methods):
            self.__dict__.update(methods)

    nodes = {"Reservations": [{"Instances": [{"InstanceId": "i-0123456789abcdef0"}]}]}
    clients = {"dynamodb": None, "s3": None, "sqs": None, "lambda_client": None, "iam": None,
               "expected_bucket_owner": ACCOUNT, "eks": Client(describe_cluster=missing("ResourceNotFoundException")),
               "elbv2": Client(describe_load_balancers=missing("LoadBalancerNotFound"),
                               describe_target_groups=missing("TargetGroupNotFound"))}
    report = verify_blueprint_teardown(resources, ec2=Client(describe_instances=lambda **_: nodes), **clients)
    assert report["status"] == "TEARDOWN_INCOMPLETE"
    assert report["survivors"] == [{"kind": "kubernetes_cluster", "name": CLUSTER, "code": "STILL_PRESENT"}]
    report = verify_blueprint_teardown(resources, ec2=Client(describe_instances=lambda **_: {}), **clients)
    assert report["status"] == "DESTROYED_VERIFIED"

    foreign = deepcopy(state)
    foreign["values"]["root_module"]["resources"][0]["values"]["name"] = "davdeploy-ffffffffffffffffffff"
    with pytest.raises(Exception, match="outside the tenant scope"):
        blueprint_resources(foreign, account_id=ACCOUNT, name_suffix=CLUSTER.removeprefix("davdeploy-"))


def test_the_role_inspection_session_can_read_the_kubernetes_ceiling():
    from davdeploy.nova_apply_access import (
        build_nova_apply_role_inspection_policy,
        kubernetes_policy_arn,
    )

    statements = build_nova_apply_role_inspection_policy(ROLE)["Statement"]
    readable = {arn for item in statements if isinstance(item["Resource"], list) for arn in item["Resource"]}
    assert kubernetes_policy_arn(ACCOUNT, "3964addb-9f00-4c87-b829-2c3cd3b0b48c") in readable


def test_teardown_scope_records_every_kubernetes_resource():
    from davdeploy.nova_teardown import NovaTeardownError, blueprint_resources

    plan = json.loads((FIXTURES / "plan.json").read_text())
    planned = plan["planned_values"]["root_module"]["resources"]
    cluster = next(item for item in planned if item["type"] == "aws_eks_cluster")["values"]
    name, account = cluster["name"], cluster["role_arn"].split(":")[4]
    prefixes = {"aws_vpc": "vpc", "aws_subnet": "subnet", "aws_security_group": "sg",
                "aws_internet_gateway": "igw", "aws_route_table": "rtb"}
    state = []
    for index, item in enumerate(planned):
        values = {**item["values"], "tags_all": item["values"].get("tags")}
        if item["type"] in prefixes:
            values["id"] = f"{prefixes[item['type']]}-{index:017x}"
        if item["type"] == "aws_cloudfront_distribution":
            values["id"] = "E2ABCDEFGHIJKL"
        if item["type"] in {"aws_lb", "aws_lb_target_group"}:
            kind = "loadbalancer/app" if item["type"] == "aws_lb" else "targetgroup"
            values["arn"] = f"arn:aws:elasticloadbalancing:us-east-1:{account}:{kind}/{name}/0123456789abcdef"
        state.append({"mode": "managed", "type": item["type"], "values": values})
    shown = {"values": {"root_module": {"resources": state}}}
    resources = blueprint_resources(shown, account_id=account, name_suffix=name.split("-", 1)[1])
    assert resources.kubernetes_clusters == (name,)
    assert resources.distributions == ("E2ABCDEFGHIJKL",)
    assert len(resources.load_balancers) == len(resources.target_groups) == 1
    edge = next(item for item in state if item["type"] == "aws_cloudfront_distribution")
    edge["values"]["comment"] = "someone else's distribution"
    with pytest.raises(NovaTeardownError):
        blueprint_resources(shown, account_id=account, name_suffix=name.split("-", 1)[1])
