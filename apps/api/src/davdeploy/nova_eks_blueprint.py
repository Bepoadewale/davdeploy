"""The Kubernetes blueprint: the customer's image on an EKS Auto Mode cluster.

For applications that need Kubernetes itself. One EKS cluster in Auto Mode runs
the verified image as a Deployment on nodes from DavDeploy's own NodePool
(on-demand m6i.large, at most two), so the bill is the cluster, those nodes and
the load balancer. The cluster role and node role come from the customer's
apply-role stack, never from the plan.

CloudFront is the only way in, as with the virtual machine: it gives the
service an HTTPS endpoint and reaches an internet-facing Application Load
Balancer over HTTP; the balancer's security group admits only CloudFront's
origin-facing addresses. The balancer's target group is Terraform's own, and a
TargetGroupBinding registers the pods in it, so CloudFront's origin is known at
plan time. Only the runner's fixed step talks to the Kubernetes API: it applies
the NodePool, Deployment, Service and binding after the cluster exists, and
removes them (and so the nodes) before the cluster is destroyed.
"""

from __future__ import annotations

import re
from typing import Any

from davdeploy.nova_container_blueprint import (
    ContainerImageBinding,
    image_repository_name,
    image_repository_url,
)
from davdeploy.nova_static_site_blueprint import custom_domain_edge, custom_domain_resources
from davdeploy.nova_vm_blueprint import (
    ALL_VIEWER_EXCEPT_HOST_POLICY_ID,
    CACHING_DISABLED_POLICY_ID,
    CLOUDFRONT_ORIGIN_PREFIX_LISTS,
)
from davdeploy.regions import require_supported

EKS_BLUEPRINT = "eks-web-service-v1"
EKS_PROFILE = "aws-eks-governed"
EKS_PROFILES = frozenset({EKS_PROFILE})
# DavDeploy's NodePool: one instance type, so the plan can be priced exactly.
EKS_NODE_INSTANCE_TYPE = "m6i.large"
EKS_MAX_NODES = 2
# Auto Mode's built-in NodeClass gives each node an 80 GiB gp3 disk.
EKS_NODE_VOLUME_GB = 80
EKS_HTTP_PORT = 80
EKS_VPC_CIDR = "10.208.0.0/16"
EKS_SUBNETS = {"a": "10.208.0.0/20", "b": "10.208.16.0/20"}
# The workload the runner's step applies, named on the cluster (tags are not
# reserved ownership tags, and a new image is an in-place tag change).
WORKLOAD_IMAGE_TAG = "workload:image"
WORKLOAD_PORT_TAG = "workload:port"
WORKLOAD_HEALTH_TAG = "workload:health"
# Auto Mode's controller may act on a target group only with this tag.
EKS_TARGET_GROUP_CLUSTER_TAG = "eks:eks-cluster-name"
CLUSTER_ADDRESS = "aws_eks_cluster.cluster"
TARGET_GROUP_ADDRESS = "aws_lb_target_group.pods"
_IMAGE_RE = re.compile(
    r"\d{12}\.dkr\.ecr\.[a-z0-9-]+\.amazonaws\.com/[a-z0-9-]{1,200}@sha256:[a-f0-9]{64}\Z"
)
_HEALTH_RE = re.compile(r"/[A-Za-z0-9._~/-]{0,200}\Z")

EKS_ADDRESSES = frozenset({
    "aws_vpc.eks_vpc", "aws_internet_gateway.eks_gateway", "aws_subnet.eks_subnet_a", "aws_subnet.eks_subnet_b",
    "aws_route_table.eks_routes", "aws_route.eks_internet_route", "aws_route_table_association.eks_route_a",
    "aws_route_table_association.eks_route_b", "aws_security_group.lb_firewall", "aws_ecr_repository.image_repository",
    CLUSTER_ADDRESS, "aws_lb.edge_balancer", TARGET_GROUP_ADDRESS, "aws_lb_listener.http",
    "aws_cloudfront_distribution.eks_edge",
})


def is_eks_revision(revision_content: object) -> bool:
    summary = revision_content.get("summary") if isinstance(revision_content, dict) else None
    return isinstance(summary, dict) and summary.get("selected_profile") in EKS_PROFILES


def eks_cluster_role_name(connection_id: str) -> str:
    return f"davdeployEksCluster-{connection_id}"


def eks_node_role_name(connection_id: str) -> str:
    return f"davdeployEksNode-{connection_id}"


def eks_workload(tags: object) -> tuple[str, int, str] | None:
    """(image, container port, health path) a cluster's tags name, or None."""
    if not isinstance(tags, dict):
        return None
    image, port, health = (tags.get(key) for key in (WORKLOAD_IMAGE_TAG, WORKLOAD_PORT_TAG, WORKLOAD_HEALTH_TAG))
    if not (isinstance(image, str) and _IMAGE_RE.fullmatch(image) and isinstance(port, str) and port.isdigit()
            and 1 <= int(port) <= 65535 and isinstance(health, str) and _HEALTH_RE.fullmatch(health)):
        return None
    return image, int(port), health


def _ref(resource_id: str, output_name: str, value_type: str = "resource_name") -> dict[str, str]:
    return {"kind": "resource_reference", "resource_id": resource_id,
            "output_name": output_name, "value_type": value_type}


def _resource(resource_id: str, kind: str, arguments: dict, *, depends_on=(), outputs=()) -> dict:
    return {
        "resource_id": resource_id, "resource_type": kind,
        "name": resource_id.replace("-", "_"), "arguments": arguments,
        "depends_on": list(depends_on), "outputs": [{"name": item, "value_type": "resource_name"}
                                                    for item in outputs],
        "rationale": "Implements the selected Kubernetes web service.",
    }


def _network(region: str) -> list[dict[str, Any]]:
    vpc = _ref("eks-vpc", "id")
    routes = _ref("eks-routes", "id")
    resources = [
        _resource("eks-vpc", "aws_vpc", {
            "cidr_block": EKS_VPC_CIDR, "enable_dns_support": True, "enable_dns_hostnames": True,
        }, outputs=["id"]),
        _resource("eks-gateway", "aws_internet_gateway", {"vpc_id": vpc}, outputs=["id"]),
        _resource("eks-routes", "aws_route_table", {"vpc_id": vpc}, outputs=["id"]),
        _resource("eks-internet-route", "aws_route", {
            "route_table_id": routes, "destination_cidr_block": "0.0.0.0/0",
            "gateway_id": _ref("eks-gateway", "id"),
        }),
    ]
    for zone, cidr in EKS_SUBNETS.items():
        resources.append(_resource(f"eks-subnet-{zone}", "aws_subnet", {
            "vpc_id": vpc, "cidr_block": cidr, "availability_zone": f"{region}{zone}",
            # Nodes pull images over the internet; nothing reaches them but the balancer.
            "map_public_ip_on_launch": True,
        }, outputs=["id"]))
        resources.append(_resource(f"eks-route-{zone}", "aws_route_table_association", {
            "subnet_id": _ref(f"eks-subnet-{zone}", "id"), "route_table_id": routes,
        }))
    return resources


def eks_resources(*, account_id: str, region: str, connection_id: str, name: str,
                  image: ContainerImageBinding, custom_domain: Any = None) -> list[dict[str, Any]]:
    """The network, the cluster, the balancer and the CloudFront distribution in front of it (with the
    customer's own hostname, when one is approved)."""
    edge_domain, edge_waits = custom_domain_edge(custom_domain, "edge-certificate")
    require_supported(region, "Kubernetes")
    vpc = _ref("eks-vpc", "id")
    subnets = [_ref("eks-subnet-a", "id"), _ref("eks-subnet-b", "id")]
    firewall = _ref("lb-firewall", "id")
    port = image.container_port
    rule = {"ipv6_cidr_blocks": [], "security_groups": [], "self": False, "protocol": "tcp"}
    partition_iam = f"arn:aws:iam::{account_id}:role"
    return [
        *_network(region),
        _resource("lb-firewall", "aws_security_group", {
            "name": f"{name}-lb", "description": "HTTP from CloudFront only; to the pods on their port.",
            "vpc_id": vpc,
            "ingress": [{**rule, "description": "HTTP from CloudFront", "from_port": EKS_HTTP_PORT,
                         "to_port": EKS_HTTP_PORT, "cidr_blocks": [],
                         "prefix_list_ids": [CLOUDFRONT_ORIGIN_PREFIX_LISTS[region]]}],
            "egress": [{**rule, "description": "To the pods", "from_port": port, "to_port": port,
                        "cidr_blocks": [EKS_VPC_CIDR], "prefix_list_ids": []}],
        }, outputs=["id"]),
        _resource("image-repository", "aws_ecr_repository", {
            "name": image_repository_name(name), "image_tag_mutability": "IMMUTABLE",
            # Teardown removes the images DavDeploy pushed with the repository.
            "force_delete": True,
            "image_scanning_configuration": [{"scan_on_push": True}],
            "encryption_configuration": [{"encryption_type": "AES256"}],
        }, outputs=["repository_url"]),
        _resource("cluster", "aws_eks_cluster", {
            "name": name, "role_arn": f"{partition_iam}/{eks_cluster_role_name(connection_id)}",
            "bootstrap_self_managed_addons": False,
            # Only the apply role administers the cluster; nothing else is mapped in.
            "access_config": [{"authentication_mode": "API", "bootstrap_cluster_creator_admin_permissions": True}],
            # Auto Mode: AWS runs the nodes; only the system pool is built in, the
            # workload runs on DavDeploy's NodePool.
            "compute_config": [{"enabled": True, "node_pools": ["system"],
                                "node_role_arn": f"{partition_iam}/{eks_node_role_name(connection_id)}"}],
            "kubernetes_network_config": [{"elastic_load_balancing": [{"enabled": True}]}],
            "storage_config": [{"block_storage": [{"enabled": True}]}],
            "vpc_config": [{"subnet_ids": subnets, "endpoint_public_access": True,
                            "endpoint_private_access": True}],
            # What the runner's step runs, read back from the plan.
            "tags": {WORKLOAD_IMAGE_TAG: f"{image_repository_url(account_id, region, name)}@{image.manifest_digest}",
                     WORKLOAD_PORT_TAG: str(port), WORKLOAD_HEALTH_TAG: image.health_path},
        }, depends_on=("eks-internet-route", "eks-route-a", "eks-route-b"), outputs=["arn"]),
        _resource("edge-balancer", "aws_lb", {
            "name": name, "load_balancer_type": "application", "internal": False,
            "security_groups": [firewall], "subnets": subnets, "drop_invalid_header_fields": True,
        }, outputs=["arn", "dns_name"]),
        _resource("pods", "aws_lb_target_group", {
            "name": name, "port": port, "protocol": "HTTP", "target_type": "ip", "vpc_id": vpc,
            "health_check": [{"path": image.health_path, "matcher": "200-399"}],
            "tags": {EKS_TARGET_GROUP_CLUSTER_TAG: name},
        }, outputs=["arn"]),
        _resource("http", "aws_lb_listener", {
            "load_balancer_arn": _ref("edge-balancer", "arn"), "port": EKS_HTTP_PORT, "protocol": "HTTP",
            "default_action": [{"type": "forward", "target_group_arn": _ref("pods", "arn")}],
        }),
        _resource("eks-edge", "aws_cloudfront_distribution", {
            "enabled": True, "is_ipv6_enabled": True, "comment": f"{name} Kubernetes",
            "price_class": "PriceClass_100", "http_version": "http2and3",
            "wait_for_deployment": True, "retain_on_delete": False,
            "origin": [{
                "origin_id": "cluster", "domain_name": _ref("edge-balancer", "dns_name"),
                "connection_attempts": 3, "connection_timeout": 10,
                "custom_origin_config": [{"http_port": EKS_HTTP_PORT, "https_port": 443,
                                          "origin_protocol_policy": "http-only",
                                          "origin_ssl_protocols": ["TLSv1.2"],
                                          "origin_read_timeout": 60, "origin_keepalive_timeout": 5}],
            }],
            "default_cache_behavior": [{
                "target_origin_id": "cluster", "viewer_protocol_policy": "redirect-to-https",
                "allowed_methods": ["DELETE", "GET", "HEAD", "OPTIONS", "PATCH", "POST", "PUT"],
                "cached_methods": ["GET", "HEAD"],
                "cache_policy_id": CACHING_DISABLED_POLICY_ID,
                "origin_request_policy_id": ALL_VIEWER_EXCEPT_HOST_POLICY_ID, "compress": True,
            }],
            "restrictions": [{"geo_restriction": [{"restriction_type": "none", "locations": []}]}],
            **edge_domain,
        }, depends_on=("http", *edge_waits), outputs=["id", "domain_name"]),
        *custom_domain_resources(custom_domain, "edge-certificate",
                                 rationale="Implements the selected Kubernetes web service."),
    ]
