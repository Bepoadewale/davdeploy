"""The virtual machine blueprint: the customer's image on one EC2 instance.

For applications that need a whole host: long-running processes, local disk,
or software that does not fit a managed container service. The image is the
same verified build the container blueprints use, pushed during apply into an
ECR repository in the customer's own account. One Amazon Linux 2023 instance
runs it with Docker and restarts it if it stops.

CloudFront is the only way in: it gives the service an HTTPS endpoint, and the
instance's security group admits HTTP only from CloudFront's origin-facing
addresses. Nothing listens for SSH. The instance role and its instance profile
come from the customer's apply-role stack, never from the plan: they can pull
images from the tenant's repositories and write the tenant's logs, nothing else.

GPU inference is the same blueprint on one NVIDIA T4 instance (g4dn.xlarge),
from AWS's ECS GPU-optimized Amazon Linux 2023 image, which carries the NVIDIA
driver and container toolkit; the container runs with every GPU attached.
"""

from __future__ import annotations

import base64
import re
import shlex
from typing import Any

from davdeploy.app_settings import binding_of
from davdeploy.nova_container_blueprint import (
    ContainerImageBinding,
    image_repository_name,
    image_repository_url,
)
from davdeploy.nova_static_site_blueprint import custom_domain_edge, custom_domain_resources
from davdeploy.regions import CLOUDFRONT_ORIGIN_PREFIX_LISTS, require_supported

VM_BLUEPRINT = "vm-web-service-v1"
# Revisions DavDeploy deploys as the virtual machine blueprint.
GPU_PROFILE = "aws-gpu-inference"
VM_PROFILES = frozenset({"aws-ec2-managed", GPU_PROFILE})
# Instance type for the selected memory (MiB): burstable x86, the smallest that fits.
VM_SIZES = {512: "t3.micro", 1024: "t3.small", 2048: "t3.medium"}
VM_ROOT_VOLUME_GB = 20
# Amazon Linux 2023, resolved by EC2 at launch, so each new instance starts patched.
VM_IMAGE_PARAMETER = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
# One NVIDIA T4 (16 GB), 4 vCPUs and 16 GB: the smallest current GPU instance.
GPU_INSTANCE_TYPE = "g4dn.xlarge"
# The NVIDIA driver and container toolkit come with AWS's ECS GPU image; its own
# snapshot is 30 GB, and CUDA images and model weights need room beside it.
GPU_IMAGE_PARAMETER = "/aws/service/ecs/optimized-ami/amazon-linux-2023/gpu/recommended/image_id"
GPU_ROOT_VOLUME_GB = 60
VM_HTTP_PORT = 80
# CloudFront's origin-facing managed prefix list, per region.
# AWS managed CloudFront policies: no caching, and every viewer header except Host.
CACHING_DISABLED_POLICY_ID = "4135ea2d-6df8-44a3-9df3-4b5a84be39ad"
ALL_VIEWER_EXCEPT_HOST_POLICY_ID = "b689b0a8-53d0-40ab-baf2-68738e2966ac"
# Instance metadata needs IMDSv2 tokens; two hops so the container can reach it.
VM_METADATA_OPTIONS = {"http_endpoint": "enabled", "http_tokens": "required",
                     "http_put_response_hop_limit": 2, "instance_metadata_tags": "disabled"}
VM_VPC_CIDR = "10.207.0.0/16"
VM_SUBNET_CIDR = "10.207.0.0/24"
# The launch template's description names what the runner's boot script runs;
# proposals may not carry user_data, so the runner writes it from these facts.
_DESCRIPTION = re.compile(
    r"DavDeploy (?P<kind>virtual|GPU) machine: image (?P<image>\d{12}\.dkr\.ecr\.(?P<region>[a-z0-9-]+)\.amazonaws\.com/"
    r"[a-z0-9-]{1,200}@sha256:[a-f0-9]{64}), port (?P<port>\d{1,5}), logs (?P<logs>/davdeploy/vm/[a-z0-9-]{1,200})\Z"
)


def is_vm_revision(revision_content: object) -> bool:
    summary = revision_content.get("summary") if isinstance(revision_content, dict) else None
    return isinstance(summary, dict) and summary.get("selected_profile") in VM_PROFILES


def is_gpu_revision(revision_content: object) -> bool:
    summary = revision_content.get("summary") if isinstance(revision_content, dict) else None
    return isinstance(summary, dict) and summary.get("selected_profile") == GPU_PROFILE


def vm_instance_profile_name(connection_id: str) -> str:
    """The instance profile (and role) the customer's apply-role stack provides."""
    return f"davdeployEc2Instance-{connection_id}"


def vm_log_group(name: str) -> str:
    return f"/davdeploy/vm/{name}"


def vm_description(*, account_id: str, region: str, name: str, image: ContainerImageBinding,
                   gpu: bool = False) -> str:
    # EC2 keeps at most 255 characters; the GPU host is named in the prefix.
    return (f"DavDeploy {'GPU' if gpu else 'virtual'} machine: image {image_repository_url(account_id, region, name)}@"
            f"{image.manifest_digest}, port {image.container_port}, logs {vm_log_group(name)}")


def vm_runs_gpu(description: object) -> bool:
    """Whether a launch template description is for the GPU instance."""
    match = _DESCRIPTION.fullmatch(description) if isinstance(description, str) else None
    return match is not None and match["kind"] == "GPU"


def vm_launch(description: object) -> tuple[str, str, int, str] | None:
    """(image, region, container port, log group) from a launch template description, or None."""
    match = _DESCRIPTION.fullmatch(description) if isinstance(description, str) else None
    if match is None or not 1 <= int(match["port"]) <= 65535:
        return None
    return match["image"], match["region"], int(match["port"]), match["logs"]


def vm_user_data(description: object, settings: Any = None) -> str:
    """The boot script for a launch template description, base64 encoded as EC2 expects.

    With ``settings`` (the proposal's ``app_settings``), the container also gets the
    customer's variables, and each secret, which the script reads with the instance
    role when it boots: the value is never in the boot script, the plan or state.
    """
    launch = vm_launch(description)
    if launch is None:
        raise ValueError("the launch template does not describe a DavDeploy virtual machine")
    image, region, port, logs = launch
    gpu = vm_runs_gpu(description)
    registry = image.split("/", 1)[0]
    script = "\n".join([
        "#!/bin/bash",
        "# Written by DavDeploy: run the approved image and keep it running.",
        "set -euo pipefail",
        f"IMAGE='{image}'",
        # The GPU image has Docker and the NVIDIA runtime; its ECS agent has no cluster here.
        *(["systemctl disable --now ecs || true", "command -v aws >/dev/null || dnf install -y awscli-2"]
          if gpu else ["dnf install -y docker"]),
        "systemctl enable --now docker",
        "until aws ecr get-login-password --region " + region
        + f" | docker login --username AWS --password-stdin {registry}; do sleep 5; done",
        'until docker pull "$IMAGE"; do sleep 5; done',
        *_settings_lines(settings, region),
        ("docker run --detach --restart=always --name app"
         + (" --gpus all" if gpu else "") +
         f" --publish {VM_HTTP_PORT}:{port} --env PORT={port}"
         + "".join(f" --env {name}" for name in _settings_names(settings))
         + f" --log-driver=awslogs --log-opt awslogs-region={region}"
         f" --log-opt awslogs-group={logs} --log-opt awslogs-stream=app"
         ' "$IMAGE"'),
        "",
    ])
    if len(script.encode("utf-8")) > VM_USER_DATA_LIMIT:
        raise ValueError("the settings are too large for a virtual machine's boot script (16 KB)")
    return base64.b64encode(script.encode("utf-8")).decode("ascii")


# EC2 accepts at most 16 KB of user data.
VM_USER_DATA_LIMIT = 16_384


def _settings_names(settings: Any) -> list[str]:
    binding = binding_of(settings)
    if binding is None:
        return []
    return sorted([name for name, _value in binding.variables] + [item.name for item in binding.secrets])


def _settings_lines(settings: Any, region: str) -> list[str]:
    """Export each variable, and each secret read with the instance role, for ``docker run --env NAME``."""
    binding = binding_of(settings)
    if binding is None:
        return []
    lines = [f"export {name}={shlex.quote(value)}" for name, value in binding.variables]
    for item in binding.secrets:
        lines.append(
            f"until {item.name}=\"$(aws secretsmanager get-secret-value --region {region}"
            f" --secret-id {shlex.quote(item.secret_arn)} --query SecretString --output text)\"; do sleep 5; done")
        lines.append(f"export {item.name}")
    return lines


VM_ADDRESSES = frozenset({
    "aws_vpc.vm_vpc", "aws_internet_gateway.vm_gateway", "aws_subnet.vm_subnet", "aws_route_table.vm_routes",
    "aws_route.vm_internet_route", "aws_route_table_association.vm_route", "aws_security_group.vm_firewall",
    "aws_ecr_repository.image_repository", "aws_cloudwatch_log_group.vm_logs",
    "aws_launch_template.vm_template", "aws_instance.vm", "aws_cloudfront_distribution.vm_edge",
})


def _ref(resource_id: str, output_name: str, value_type: str) -> dict[str, str]:
    return {"kind": "resource_reference", "resource_id": resource_id,
            "output_name": output_name, "value_type": value_type}


def _resource(resource_id: str, kind: str, arguments: dict, *, depends_on=(), outputs=()) -> dict:
    return {
        "resource_id": resource_id, "resource_type": kind,
        "name": resource_id.replace("-", "_"), "arguments": arguments,
        "depends_on": list(depends_on), "outputs": list(outputs),
        "rationale": "Implements the selected virtual machine web service.",
    }


def _output(name: str, value_type: str) -> dict:
    return {"name": name, "value_type": value_type}


def vm_resources(*, account_id: str, region: str, connection_id: str, name: str,
                 image: ContainerImageBinding, memory_mb: int, gpu: bool = False,
                 custom_domain: Any = None) -> list[dict[str, Any]]:
    """The network, the instance and the CloudFront distribution in front of it (with the
    customer's own hostname, when one is approved)."""
    edge_domain, edge_waits = custom_domain_edge(custom_domain, "edge-certificate")
    require_supported(region, "virtual machine")
    if not gpu and memory_mb not in VM_SIZES:
        raise ValueError("virtual machine memory is not a supported size")
    host = ({"image_id": f"resolve:ssm:{GPU_IMAGE_PARAMETER}"} if gpu else {
        "image_id": f"resolve:ssm:{VM_IMAGE_PARAMETER}",
        # Standard T3 credits: the instance slows when it runs out, and never bills surplus credits.
        "credit_specification": [{"cpu_credits": "standard"}],
    })
    vpc = _ref("vm-vpc", "id", "resource_name")
    subnet = _ref("vm-subnet", "id", "resource_name")
    routes = _ref("vm-routes", "id", "resource_name")
    rule = {"ipv6_cidr_blocks": [], "security_groups": [], "self": False, "protocol": "tcp"}
    return [
        _resource("vm-vpc", "aws_vpc", {
            "cidr_block": VM_VPC_CIDR, "enable_dns_support": True, "enable_dns_hostnames": True,
        }, outputs=[_output("id", "resource_name")]),
        _resource("vm-gateway", "aws_internet_gateway", {"vpc_id": vpc}, outputs=[_output("id", "resource_name")]),
        _resource("vm-subnet", "aws_subnet", {
            "vpc_id": vpc, "cidr_block": VM_SUBNET_CIDR, "availability_zone": f"{region}a",
            "map_public_ip_on_launch": False,
        }, outputs=[_output("id", "resource_name")]),
        _resource("vm-routes", "aws_route_table", {"vpc_id": vpc}, outputs=[_output("id", "resource_name")]),
        _resource("vm-internet-route", "aws_route", {
            "route_table_id": routes, "destination_cidr_block": "0.0.0.0/0",
            "gateway_id": _ref("vm-gateway", "id", "resource_name"),
        }),
        _resource("vm-route", "aws_route_table_association", {"subnet_id": subnet, "route_table_id": routes}),
        _resource("vm-firewall", "aws_security_group", {
            "name": f"{name}-vm", "description": "HTTP from CloudFront only; HTTPS out to AWS and package mirrors.",
            "vpc_id": vpc,
            "ingress": [{**rule, "description": "HTTP from CloudFront", "from_port": VM_HTTP_PORT,
                         "to_port": VM_HTTP_PORT, "cidr_blocks": [],
                         "prefix_list_ids": [CLOUDFRONT_ORIGIN_PREFIX_LISTS[region]]}],
            "egress": [{**rule, "description": "HTTPS out", "from_port": 443, "to_port": 443,
                        "cidr_blocks": ["0.0.0.0/0"], "prefix_list_ids": []}],
        }, outputs=[_output("id", "resource_name")]),
        _resource("image-repository", "aws_ecr_repository", {
            "name": image_repository_name(name), "image_tag_mutability": "IMMUTABLE",
            # Teardown removes the images DavDeploy pushed with the repository.
            "force_delete": True,
            "image_scanning_configuration": [{"scan_on_push": True}],
            "encryption_configuration": [{"encryption_type": "AES256"}],
        }, outputs=[_output("repository_url", "resource_name")]),
        _resource("vm-logs", "aws_cloudwatch_log_group", {
            "name": vm_log_group(name), "retention_in_days": 30, "log_group_class": "STANDARD",
        }),
        _resource("vm-template", "aws_launch_template", {
            "name": f"{name}-vm", **host,
            "update_default_version": True,
            # Names what the instance runs; the runner writes the boot script from it.
            "description": vm_description(account_id=account_id, region=region, name=name, image=image, gpu=gpu),
            "iam_instance_profile": [{"name": vm_instance_profile_name(connection_id)}],
            "metadata_options": [VM_METADATA_OPTIONS],
            "block_device_mappings": [{"device_name": "/dev/xvda", "ebs": [{
                "volume_size": GPU_ROOT_VOLUME_GB if gpu else VM_ROOT_VOLUME_GB, "volume_type": "gp3", "encrypted": "true",
                "delete_on_termination": "true",
            }]}],
            "network_interfaces": [{
                "device_index": 0, "subnet_id": subnet, "associate_public_ip_address": "true",
                "security_groups": [_ref("vm-firewall", "id", "resource_name")], "delete_on_termination": "true",
            }],
        }, outputs=[_output("id", "resource_name")]),
        _resource("vm", "aws_instance", {
            "launch_template": [{"id": _ref("vm-template", "id", "resource_name"), "version": "$Latest"}],
            "instance_type": GPU_INSTANCE_TYPE if gpu else VM_SIZES[memory_mb],
            # The same IMDSv2-only settings as the template, so the plan shows them.
            "metadata_options": [VM_METADATA_OPTIONS],
            # The runner adds user_data: the fixed boot script for the template's
            # description. A new image is a new script, which replaces the instance.
            "user_data_replace_on_change": True,
        }, depends_on=("image-repository", "vm-logs", "vm-internet-route", "vm-route"),
            outputs=[_output("id", "resource_name"), _output("public_dns", "resource_name")]),
        _resource("vm-edge", "aws_cloudfront_distribution", {
            "enabled": True, "is_ipv6_enabled": True, "comment": f"{name} virtual machine",
            "price_class": "PriceClass_100", "http_version": "http2and3",
            "wait_for_deployment": True, "retain_on_delete": False,
            "origin": [{
                "origin_id": "vm", "domain_name": _ref("vm", "public_dns", "resource_name"),
                "connection_attempts": 3, "connection_timeout": 10,
                "custom_origin_config": [{"http_port": VM_HTTP_PORT, "https_port": 443,
                                          "origin_protocol_policy": "http-only",
                                          "origin_ssl_protocols": ["TLSv1.2"],
                                          "origin_read_timeout": 60, "origin_keepalive_timeout": 5}],
            }],
            "default_cache_behavior": [{
                "target_origin_id": "vm", "viewer_protocol_policy": "redirect-to-https",
                "allowed_methods": ["DELETE", "GET", "HEAD", "OPTIONS", "PATCH", "POST", "PUT"],
                "cached_methods": ["GET", "HEAD"],
                "cache_policy_id": CACHING_DISABLED_POLICY_ID,
                "origin_request_policy_id": ALL_VIEWER_EXCEPT_HOST_POLICY_ID, "compress": True,
            }],
            "restrictions": [{"geo_restriction": [{"restriction_type": "none", "locations": []}]}],
            **edge_domain,
        }, depends_on=edge_waits, outputs=[_output("id", "resource_name"), _output("domain_name", "resource_name")]),
        *custom_domain_resources(custom_domain, "edge-certificate",
                                 rationale="Implements the selected virtual machine web service."),
    ]
