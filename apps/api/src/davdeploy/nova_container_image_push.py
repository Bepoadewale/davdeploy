"""The trusted plan step that pushes the approved image before its service exists.

The plan runner adds this ``terraform_data`` resource itself; a proposal can
never declare one. It runs only during apply, inside the apply runner, with the
apply session's credentials. Its command is fixed: it verifies the staged image
archive against the approved digest and uploads it to the plan's own
repository, so the service it precedes always starts the exact approved image.
"""

from __future__ import annotations

import re
from typing import Any

from davdeploy.app_settings import encode_settings
from davdeploy.generated_deployment_contract import GeneratedDeploymentProposal
from davdeploy.nova_container_blueprint import IMAGE_ARCHIVE_FILENAME
from davdeploy.nova_eks_blueprint import eks_workload
from davdeploy.nova_vm_blueprint import vm_launch, vm_user_data

PUSH_COMMAND_PREFIX = "python3.12 -m davdeploy.container_image_archive"
KUBERNETES_COMMAND_PREFIX = "python3.12 -m davdeploy.kubernetes_workload"
KUBERNETES_WORKLOAD = "kubernetes_workload"
KUBERNETES_CLEANUP = "kubernetes_cleanup"
_IMAGE_RE = re.compile(
    r"(?P<account>\d{12})\.dkr\.ecr\.(?P<region>[a-z0-9-]+)\.amazonaws\.com/(?P<repository>[a-z0-9-]{1,200})"
    r"@(?P<digest>sha256:[a-f0-9]{64})\Z"
)


def container_image_digest(proposal: GeneratedDeploymentProposal) -> str | None:
    """The one image digest an ECS Express proposal runs, or None without a service."""
    pushed = _pushed_image(proposal)
    return pushed[1] if pushed else None


def _vm_image(proposal: GeneratedDeploymentProposal) -> tuple[str, str, str, str] | None:
    """A virtual machine proposal's image: the one its launch template's boot script runs."""
    templates = [r for r in proposal.resources if r.resource_type == "aws_launch_template"]
    if not templates:
        return None
    instances = [r for r in proposal.resources if r.resource_type == "aws_instance"]
    repositories = [r for r in proposal.resources if r.resource_type == "aws_ecr_repository"]
    if len(templates) != 1 or len(instances) != 1 or len(repositories) != 1:
        raise ValueError("a virtual machine proposal must hold one launch template, instance and repository")
    launch = vm_launch(templates[0].arguments.get("description"))
    match = _IMAGE_RE.fullmatch(launch[0]) if launch else None
    if match is None or match["repository"] != repositories[0].arguments.get("name"):
        raise ValueError("the instance image must be a digest in the plan's own repository")
    return repositories[0].name, match["digest"], "aws_instance", instances[0].name


def _eks_parts(proposal: GeneratedDeploymentProposal) -> dict[str, Any] | None:
    """A Kubernetes proposal's cluster, repository, target group and balancer group, or None."""
    clusters = [r for r in proposal.resources if r.resource_type == "aws_eks_cluster"]
    if not clusters:
        return None
    parts = {kind: [r for r in proposal.resources if r.resource_type == kind]
             for kind in ("aws_ecr_repository", "aws_lb_target_group", "aws_security_group")}
    if len(clusters) != 1 or any(len(items) != 1 for items in parts.values()):
        raise ValueError("a Kubernetes proposal must hold one cluster, repository, target group and balancer group")
    workload = eks_workload(clusters[0].arguments.get("tags"))
    match = _IMAGE_RE.fullmatch(workload[0]) if workload else None
    if match is None or match["repository"] != parts["aws_ecr_repository"][0].arguments.get("name"):
        raise ValueError("the cluster's workload image must be a digest in the plan's own repository")
    return {"cluster": clusters[0].name, "repository": parts["aws_ecr_repository"][0].name,
            "target_group": parts["aws_lb_target_group"][0].name, "firewall": parts["aws_security_group"][0].name,
            "digest": match["digest"], "workload": workload}


def _eks_image(proposal: GeneratedDeploymentProposal) -> tuple[str, str, str, str] | None:
    parts = _eks_parts(proposal)
    if parts is None:
        return None
    return parts["repository"], parts["digest"], "terraform_data", KUBERNETES_WORKLOAD


def kubernetes_workload_blocks(proposal: GeneratedDeploymentProposal) -> dict[str, dict[str, Any]] | None:
    """The runner's two fixed Kubernetes steps: apply the workload, and remove it before the cluster goes."""
    parts = _eks_parts(proposal)
    if parts is None:
        return None
    image, port, health = parts["workload"]
    cluster = f"aws_eks_cluster.{parts['cluster']}"
    target_group = f"aws_lb_target_group.{parts['target_group']}"
    firewall = f"aws_security_group.{parts['firewall']}"
    # The customer's settings (references, never secret values), when the plan binds any.
    settings = ([encode_settings(proposal.app_settings.model_dump(mode="json"))]
                if proposal.app_settings is not None else [])
    return {
        KUBERNETES_WORKLOAD: {
            # A new image, cluster, target group or settings applies the workload again.
            "triggers_replace": [image, str(port), health, f"${{{cluster}.name}}", f"${{{target_group}.arn}}",
                                 *settings],
            # The image is pushed first (the push names this step as its waiter).
            "depends_on": sorted([cluster, target_group, firewall, "terraform_data.container_image_push"]),
            "provisioner": [{"local-exec": {
                "command": (f"{KUBERNETES_COMMAND_PREFIX} apply ${{{cluster}.name}} {image} {port} {health}"
                            f" ${{{target_group}.arn}} ${{{firewall}.id}}" + "".join(f" {item}" for item in settings)),
            }}],
        },
        KUBERNETES_CLEANUP: {
            # Created once per cluster; destroyed first, it removes the workload and its nodes.
            "input": f"${{{cluster}.name}}",
            # The binding's rule names the balancer's group: remove it before the group goes.
            "depends_on": [cluster, target_group, firewall],
            "provisioner": [{"local-exec": {
                "when": "destroy", "command": f"{KUBERNETES_COMMAND_PREFIX} delete ${{self.input}}",
            }}],
        },
    }


def _pushed_image(proposal: GeneratedDeploymentProposal) -> tuple[str, str, str, str] | None:
    services = [r for r in proposal.resources if r.resource_type == "aws_ecs_express_gateway_service"]
    if not services:
        return _vm_image(proposal) or _eks_image(proposal)
    repositories = [r for r in proposal.resources if r.resource_type == "aws_ecr_repository"]
    if len(services) != 1 or len(repositories) != 1:
        raise ValueError("an ECS Express proposal must hold exactly one service and one repository")
    containers = services[0].arguments.get("primary_container")
    image = containers[0].get("image") if isinstance(containers, list) and len(containers) == 1 \
        and isinstance(containers[0], dict) else None
    match = _IMAGE_RE.fullmatch(image) if isinstance(image, str) else None
    repository = repositories[0].arguments.get("name")
    if match is None or match["repository"] != repository:
        raise ValueError("the service image must be a digest in the plan's own repository")
    return repositories[0].name, match["digest"], "aws_ecs_express_gateway_service", services[0].name


def container_image_push_block(
    proposal: GeneratedDeploymentProposal,
) -> tuple[dict[str, Any], tuple[tuple[str, str], ...]] | None:
    """The trusted push resource and the (type, name) of what must wait for it: the service or instance."""
    pushed = _pushed_image(proposal)
    if pushed is None:
        return None
    repository_resource, digest, waiter_type, waiter_name = pushed
    repository_ref = f"aws_ecr_repository.{repository_resource}"
    # A virtual machine's push also waits until EC2 authorizes a launch from its new template.
    templates = [r.name for r in proposal.resources if r.resource_type == "aws_launch_template"] \
        if waiter_type == "aws_instance" else []
    template_ref = f"aws_launch_template.{templates[0]}" if templates else None
    block = {
        # A new digest replaces this resource, which pushes the new image first.
        "triggers_replace": [digest, f"${{{repository_ref}.name}}"],
        "depends_on": [repository_ref, *([template_ref] if template_ref else [])],
        "provisioner": [{"local-exec": {
            "command": f"{PUSH_COMMAND_PREFIX} {IMAGE_ARCHIVE_FILENAME} ${{{repository_ref}.name}} {digest}"
                       + (f" ${{{template_ref}.id}}" if template_ref else ""),
        }}],
    }
    return block, ((waiter_type, waiter_name),)


def vm_user_data_block(proposal: GeneratedDeploymentProposal) -> tuple[str, str] | None:
    """The instance name and the runner's fixed boot script for its template's description, or None."""
    pushed = _vm_image(proposal)
    if pushed is None:
        return None
    template = next(r for r in proposal.resources if r.resource_type == "aws_launch_template")
    return pushed[3], vm_user_data(template.arguments.get("description"), proposal.app_settings)
