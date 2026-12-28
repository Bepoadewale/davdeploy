"""A virtual machine's or Kubernetes service's own hostname, served by its CloudFront distribution.

The fixtures are real Terraform 1.14.0 / AWS provider 5.x plans of the VM and EKS
fixture proposals with a custom domain: first the certificate request, then the
hostname attached once its validation record is published.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from davdeploy.generated_deployment_contract import GeneratedDeploymentProposal
from davdeploy.generated_plan_eks_policy import check_eks_blueprint, eks_blueprint_shape_valid
from davdeploy.generated_plan_vm_policy import check_vm_blueprint, vm_blueprint_shape_valid
from davdeploy.nova_apply_access import (
    BlueprintApplyScope,
    NovaApplyAccessPolicyError,
    build_nova_apply_access_policy,
    kubernetes_simulation_targets,
    proposal_blueprint_flags,
    vm_simulation_targets,
)
from davdeploy.nova_container_image_push import (
    container_image_push_block,
    kubernetes_workload_blocks,
)
from davdeploy.nova_custom_domain import CustomDomainBinding, custom_domain_state
from davdeploy.nova_eks_blueprint import eks_resources
from davdeploy.nova_vm_blueprint import vm_resources

FIXTURES = Path(__file__).parent / "fixtures"
ACCOUNT = "654654474502"
ROLE = f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-3964addb-9f00-4c87-b829-2c3cd3b0b48c"
HOST = "app.davdeploy.tech"
KINDS = {
    "vm": ("vm-web-service-domain", "aws_cloudfront_distribution.vm_edge", "aws_vpc.vm_vpc"),
    "eks": ("eks-domain", "aws_cloudfront_distribution.eks_edge", "aws_eks_cluster.cluster"),
}
CERTIFICATE = "aws_acm_certificate.edge_certificate"
CASES = [(kind, phase) for kind in KINDS for phase in ("request", "attach")]


def plan(kind: str, phase: str) -> dict:
    return json.loads((FIXTURES / KINDS[kind][0] / f"{phase}-plan.json").read_text())


def proposal(kind: str, phase: str) -> GeneratedDeploymentProposal:
    return GeneratedDeploymentProposal.model_validate_json(
        (FIXTURES / KINDS[kind][0] / f"{phase}-proposal.json").read_text())


def resources(document: dict) -> tuple[dict, ...]:
    return tuple(document["planned_values"]["root_module"]["resources"])


def values(document: dict, address: str) -> dict:
    return next(item for item in resources(document) if item["address"] == address)["values"]


def change(document: dict, address: str) -> dict:
    return next(item for item in document["resource_changes"] if item["address"] == address)


def denials(kind: str, document: dict, value: GeneratedDeploymentProposal) -> set[str]:
    push = container_image_push_block(value)
    assert push is not None
    if kind == "vm":
        findings, _ = check_vm_blueprint(
            document, resources(document), region="us-east-1", proposal=value,
            trusted_configuration={"resource": {"terraform_data": {"container_image_push": push[0]}}})
    else:
        steps = kubernetes_workload_blocks(value)
        assert steps is not None
        findings, _ = check_eks_blueprint(
            document, resources(document), account_id=ACCOUNT, region="us-east-1", proposal=value,
            trusted_configuration={"resource": {"terraform_data": {
                "account_guard": {}, "container_image_push": push[0], **steps}}})
    return {code for severity, code, *_ in findings if severity == "deny"}


def scope(kind: str, document: dict) -> BlueprintApplyScope:
    tagged = values(document, KINDS[kind][2])
    tag = (tagged.get("tags") or {})["DavDeployProject"]
    name = values(document, KINDS[kind][1])["comment"].split(" ", 1)[0]
    return BlueprintApplyScope(name_suffix=name.removeprefix("davdeploy-"), project_tag=tag,
                               vm=kind == "vm", kubernetes=kind == "eks")


@pytest.mark.parametrize(("kind", "phase"), CASES)
def test_the_real_plan_is_the_blueprint_shape(kind, phase):
    document = plan(kind, phase)
    assert denials(kind, document, proposal(kind, phase)) == set()
    shape = vm_blueprint_shape_valid if kind == "vm" else eks_blueprint_shape_valid
    assert shape(document, resources(document), region="us-east-1")


@pytest.mark.parametrize(("kind", "phase"), CASES)
def test_the_certificate_is_requested_then_attached_after_it_issues(kind, phase):
    edge = values(plan(kind, phase), KINDS[kind][1])
    certificate = values(plan(kind, phase), CERTIFICATE)
    assert certificate["domain_name"] == HOST and certificate["validation_method"] == "DNS"
    if phase == "request":
        assert edge["aliases"] in (None, []) and edge["viewer_certificate"][0]["cloudfront_default_certificate"]
    else:
        assert edge["aliases"] == [HOST]
        assert edge["viewer_certificate"][0]["ssl_support_method"] == "sni-only"


@pytest.mark.parametrize("kind", KINDS)
def test_another_hostname_or_an_early_attach_is_denied(kind):
    document = plan(kind, "attach")
    for item in resources(document):
        if item["address"] == KINDS[kind][1]:
            item["values"]["aliases"] = ["shop.example.com"]
    assert f"{kind}_edge_invalid" in denials(kind, document, proposal(kind, "attach"))
    # The plan attaches the hostname the approved proposal only requested a certificate for.
    assert f"{kind}_custom_domain_invalid" in denials(kind, plan(kind, "attach"), proposal(kind, "request"))


@pytest.mark.parametrize("kind", KINDS)
def test_a_certificate_for_more_than_the_hostname_is_denied(kind):
    document = plan(kind, "request")
    for item in resources(document):
        if item["address"] == CERTIFICATE:
            item["values"]["subject_alternative_names"] = [HOST, "*.davdeploy.tech"]
    assert f"{kind}_certificate_invalid" in denials(kind, document, proposal(kind, "request"))


@pytest.mark.parametrize(("kind", "phase"), CASES)
def test_the_session_may_request_and_use_only_the_tenants_certificates(kind, phase):
    document = plan(kind, phase)
    flags = proposal_blueprint_flags({item.resource_type for item in proposal(kind, phase).resources})
    assert flags["domain_certificate"]
    access = build_nova_apply_access_policy(document, account_id=ACCOUNT, region="us-east-1",
                                            blueprint_scope=scope(kind, document))
    assert len(json.dumps(access.document, separators=(",", ":"))) <= 2048
    text = json.dumps(access.document)
    assert f"arn:aws:acm:us-east-1:{ACCOUNT}:certificate/*" in text and "acm:RequestCertificate" in text
    targets = (vm_simulation_targets if kind == "vm" else kubernetes_simulation_targets)(access.document, role_arn=ROLE)
    assert targets is not None
    probed = {(resource, action) for resource, actions, _ in targets for action in actions}
    assert ("*", "acm:RequestCertificate") in probed
    assert any(action == "acm:DeleteCertificate" for _resource, action in probed)


@pytest.mark.parametrize("kind", KINDS)
def test_the_session_refuses_an_alias_its_certificate_does_not_cover(kind):
    document = plan(kind, "attach")
    change(document, KINDS[kind][1])["change"]["after"]["aliases"] = ["shop.example.com"]
    with pytest.raises(NovaApplyAccessPolicyError):
        build_nova_apply_access_policy(document, account_id=ACCOUNT, region="us-east-1",
                                       blueprint_scope=scope(kind, document))


@pytest.mark.parametrize("kind", KINDS)
def test_without_a_domain_the_session_has_no_certificate_access(kind):
    fixture = "vm-web-service" if kind == "vm" else "eks"
    document = json.loads((FIXTURES / fixture / "plan.json").read_text())
    access = build_nova_apply_access_policy(document, account_id=ACCOUNT, region="us-east-1",
                                            blueprint_scope=scope(kind, document))
    assert "acm:" not in json.dumps(access.document)


def test_the_blueprints_add_the_certificate_and_alias_only_when_attached():
    for attach in (False, True):
        domain = CustomDomainBinding(HOST, attach=attach)
        for built in (
            vm_resources(account_id=ACCOUNT, region="us-east-1", connection_id="3964addb-9f00-4c87-b829-2c3cd3b0b48c",
                         name="davdeploy-" + "a" * 20, image=_image(), memory_mb=1024, custom_domain=domain),
            eks_resources(account_id=ACCOUNT, region="us-east-1", connection_id="3964addb-9f00-4c87-b829-2c3cd3b0b48c",
                          name="davdeploy-" + "a" * 20, image=_image(), custom_domain=domain),
        ):
            ids = {item["resource_id"] for item in built}
            edge = next(item for item in built if item["resource_type"] == "aws_cloudfront_distribution")
            assert "edge-certificate" in ids and ("edge-certificate-ready" in ids) is attach
            assert (edge["arguments"].get("aliases") == [HOST]) is attach
            assert ("edge-certificate-ready" in edge["depends_on"]) is attach


@pytest.mark.parametrize("kind", KINDS)
def test_the_dns_records_come_from_the_deployments_state(kind):
    """After the first deploy, the customer is shown the validation record and the distribution."""
    state = {"resources": [
        {"mode": "managed", "type": "aws_acm_certificate", "instances": [{"attributes": {
            "domain_name": HOST, "status": "PENDING_VALIDATION", "domain_validation_options": [{
                "domain_name": HOST, "resource_record_name": "_x.app.davdeploy.tech.",
                "resource_record_type": "CNAME", "resource_record_value": "_y.acm-validations.aws."}]}}]},
        {"mode": "managed", "type": "aws_cloudfront_distribution", "instances": [{"attributes": {
            "domain_name": "d111111abcdef8.cloudfront.net", "aliases": []}}]},
    ]}
    status = custom_domain_state(json.dumps(state), HOST)
    assert [record.type for record in status.records()] == ["CNAME", "CNAME"]
    assert status.distribution_domain == "d111111abcdef8.cloudfront.net" and not status.attached


def _image():
    from davdeploy.nova_container_blueprint import ContainerImageBinding

    return ContainerImageBinding(manifest_digest="sha256:" + "c" * 64, container_port=8080, health_path="/healthz")


@pytest.mark.parametrize("profile,served", [
    ("aws-ec2-managed", True), ("aws-gpu-inference", True), ("aws-eks-governed", True),
    ("aws-ecs-express", False), ("aws-lambda-api", False),
])
def test_the_hostname_reaches_only_services_behind_cloudfront(profile, served):
    from davdeploy.service import served_custom_domain

    domain = CustomDomainBinding(HOST, attach=False)
    content = {"summary": {"selected_profile": profile}}
    assert served_custom_domain(domain, content, static_site=False) == (domain if served else None)
    assert served_custom_domain(domain, content, static_site=True) == domain
