"""GPU inference: the virtual machine blueprint on one NVIDIA T4 instance.

The fixtures are a real Terraform 1.14.7 / AWS provider 5.100.0 plan of the
compiled GPU blueprint (a local replay of the hosted plan runner).
"""

from __future__ import annotations

import base64
import json
from copy import deepcopy
from pathlib import Path

import pytest
from davdeploy.generated_deployment_contract import GeneratedDeploymentProposal
from davdeploy.generated_plan_vm_policy import (
    INSTANCE_ADDRESS,
    TEMPLATE_ADDRESS,
    check_vm_blueprint,
    vm_usage,
)
from davdeploy.nova_apply_access import (
    BlueprintApplyScope,
    build_nova_apply_access_policy,
    vm_simulation_targets,
)
from davdeploy.nova_container_image_push import container_image_push_block
from davdeploy.nova_vm_blueprint import (
    GPU_IMAGE_PARAMETER,
    GPU_INSTANCE_TYPE,
    GPU_ROOT_VOLUME_GB,
    is_gpu_revision,
    is_vm_revision,
    vm_runs_gpu,
    vm_user_data,
)

FIXTURES = Path(__file__).parent / "fixtures" / "vm-gpu"
ACCOUNT = "654654474502"
SUFFIX = "c17534630b5dfcafebe9"
ROLE = f"arn:aws:iam::{ACCOUNT}:role/davdeployNovaApply-3964addb-9f00-4c87-b829-2c3cd3b0b48c"


def plan() -> dict:
    return json.loads((FIXTURES / "plan.json").read_text())


def proposal() -> GeneratedDeploymentProposal:
    return GeneratedDeploymentProposal.model_validate_json((FIXTURES / "proposal.json").read_text())


def resources(document: dict) -> tuple[dict, ...]:
    return tuple(document["planned_values"]["root_module"]["resources"])


def values(document: dict, address: str) -> dict:
    return next(item for item in resources(document) if item["address"] == address)["values"]


def _check(document: dict):
    value = proposal()
    block = container_image_push_block(value)
    assert block is not None
    configuration = {"resource": {"terraform_data": {"container_image_push": block[0]}}}
    return check_vm_blueprint(document, resources(document), region="us-east-1", proposal=value,
                              trusted_configuration=configuration)


def _severities(document: dict) -> set[str]:
    findings, _ = _check(document)
    return {severity for severity, *_ in findings}


def test_the_gpu_template_runs_aws_gpu_image_on_a_t4_with_room_for_weights():
    template = values(plan(), TEMPLATE_ADDRESS)
    assert vm_runs_gpu(template["description"]) and len(template["description"]) <= 255
    assert template["image_id"] == f"resolve:ssm:{GPU_IMAGE_PARAMETER}"
    assert template["credit_specification"] in (None, [])
    assert template["block_device_mappings"][0]["ebs"][0]["volume_size"] == GPU_ROOT_VOLUME_GB
    assert values(plan(), INSTANCE_ADDRESS)["instance_type"] == GPU_INSTANCE_TYPE


def test_the_boot_script_attaches_every_gpu_and_stops_the_unused_ecs_agent():
    template = values(plan(), TEMPLATE_ADDRESS)
    script = base64.b64decode(vm_user_data(template["description"])).decode()
    assert "--gpus all" in script and "systemctl disable --now ecs" in script
    assert "dnf install -y docker" not in script
    assert values(plan(), INSTANCE_ADDRESS)["user_data_base64"] == vm_user_data(template["description"])
    plain = template["description"].replace("DavDeploy GPU machine:", "DavDeploy virtual machine:")
    assert "--gpus" not in base64.b64decode(vm_user_data(plain)).decode()


def test_policy_leaves_only_reviews_for_the_exact_gpu_plan():
    assert _severities(plan()) == {"review"}


@pytest.mark.parametrize(("address", "field", "value"), [
    (INSTANCE_ADDRESS, "instance_type", "t3.micro"),
    (INSTANCE_ADDRESS, "instance_type", "p4d.24xlarge"),
    (TEMPLATE_ADDRESS, "image_id", "resolve:ssm:/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"),
    (TEMPLATE_ADDRESS, "credit_specification", [{"cpu_credits": "standard"}]),
])
def test_policy_denies_a_gpu_plan_off_its_shape(address, field, value):
    document = deepcopy(plan())
    values(document, address)[field] = value
    assert "deny" in _severities(document)


def test_policy_denies_a_t3_description_on_a_gpu_instance():
    document = deepcopy(plan())
    template = values(document, TEMPLATE_ADDRESS)
    template["description"] = template["description"].replace("DavDeploy GPU machine:", "DavDeploy virtual machine:")
    assert "deny" in _severities(document)


def test_the_gpu_root_volume_is_priced_at_its_size():
    assert vm_usage(GPU_ROOT_VOLUME_GB)["monthly_root_volume_gb_month"] == {
        "minimum": GPU_ROOT_VOLUME_GB, "maximum": GPU_ROOT_VOLUME_GB}


def test_apply_access_probes_the_gpu_image_parameter():
    document = plan()
    tag = next(((change["change"].get("after") or {}).get("tags") or {}).get("DavDeployProject")
               for change in document["resource_changes"]
               if ((change["change"].get("after") or {}).get("tags") or {}).get("DavDeployProject"))
    access = build_nova_apply_access_policy(document, account_id=ACCOUNT, region="us-east-1",
                                            blueprint_scope=BlueprintApplyScope(name_suffix=SUFFIX, project_tag=tag,
                                                                                vm=True))
    assert len(json.dumps(access.document, separators=(",", ":"))) <= 2048
    probed = {resource for resource, _, _ in vm_simulation_targets(access.document, role_arn=ROLE)}
    assert f"arn:aws:ssm:us-east-1::parameter{GPU_IMAGE_PARAMETER}" in probed


def test_a_gpu_revision_is_a_virtual_machine_revision():
    content = {"summary": {"selected_profile": "aws-gpu-inference"}}
    assert is_gpu_revision(content) and is_vm_revision(content)
    assert not is_gpu_revision({"summary": {"selected_profile": "aws-ec2-managed"}})


def test_the_blueprint_selection_describes_the_gpu_host():
    from davdeploy import nova_blueprint_selection as selection

    assert "g4dn.xlarge" in selection._GPU_SELECTION_TASK and "GPU" in selection._GPU_SELECTION_TASK
    assert len(selection._GPU_SELECTION_TASK) < 1200
