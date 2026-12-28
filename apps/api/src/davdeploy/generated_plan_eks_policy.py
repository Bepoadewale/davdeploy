"""Plan policy for the Kubernetes blueprint (one EKS Auto Mode cluster behind CloudFront).

Every value is checked against the blueprint's one shape: the plan creates its
own VPC with two public subnets and one default route, the balancer's security
group (HTTP from CloudFront's origin-facing addresses in, the pods' port in the
VPC out), the image repository, one Auto Mode cluster whose cluster and node
roles are the customer stack's, an internet-facing Application Load Balancer
forwarding to the plan's own IP target group, and the CloudFront distribution
in front of it. The image push and both Kubernetes steps must be exactly the
runner's own blocks for the workload the cluster's tags name.

Findings are plain tuples so the main policy module can wrap them without an
import cycle.
"""

from __future__ import annotations

import re
from typing import Any

from davdeploy.app_settings import app_secrets_owned
from davdeploy.generated_deployment_contract import GeneratedDeploymentProposal
from davdeploy.generated_plan_custom_domain_policy import CustomDomainCheck
from davdeploy.generated_plan_vm_policy import _configured, _one, _references
from davdeploy.nova_container_image_push import (
    KUBERNETES_CLEANUP,
    KUBERNETES_WORKLOAD,
    container_image_push_block,
    kubernetes_workload_blocks,
)
from davdeploy.nova_eks_blueprint import (
    ALL_VIEWER_EXCEPT_HOST_POLICY_ID,
    CACHING_DISABLED_POLICY_ID,
    CLOUDFRONT_ORIGIN_PREFIX_LISTS,
    CLUSTER_ADDRESS,
    EKS_ADDRESSES,
    EKS_HTTP_PORT,
    EKS_SUBNETS,
    EKS_TARGET_GROUP_CLUSTER_TAG,
    EKS_VPC_CIDR,
    TARGET_GROUP_ADDRESS,
    WORKLOAD_IMAGE_TAG,
    eks_workload,
)

EDGE_ADDRESS = "aws_cloudfront_distribution.eks_edge"
CERTIFICATE_ADDRESS = "aws_acm_certificate.edge_certificate"
BALANCER_ADDRESS = "aws_lb.edge_balancer"
LISTENER_ADDRESS = "aws_lb_listener.http"
FIREWALL_ADDRESS = "aws_security_group.lb_firewall"
REPOSITORY_ADDRESS = "aws_ecr_repository.image_repository"
VPC_ADDRESS = "aws_vpc.eks_vpc"
IMAGE_PUSH_ADDRESS = "terraform_data.container_image_push"
TRUSTED_STEPS = frozenset({"terraform_data.account_guard", IMAGE_PUSH_ADDRESS,
                           f"terraform_data.{KUBERNETES_WORKLOAD}", f"terraform_data.{KUBERNETES_CLEANUP}"})
Finding = tuple[str, str, str | None, str]
_NAME_RE = re.compile(r"davdeploy-[a-f0-9]{20}")
_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_SUBNETS = {f"aws_subnet.eks_subnet_{zone}": cidr for zone, cidr in EKS_SUBNETS.items()}

# Bounds for the cluster, one or two always-on nodes and the balancer.
DEFAULT_EKS_USAGE = {
    "monthly_cluster_hours": {"minimum": 720, "maximum": 744},
    "monthly_node_hours": {"minimum": 720, "maximum": 1488},
    "monthly_node_volume_gb_month": {"minimum": 80, "maximum": 160},
    "monthly_balancer_hours": {"minimum": 720, "maximum": 744},
    "monthly_balancer_lcu_hours": {"minimum": 0, "maximum": 744},
    "monthly_public_ipv4_hours": {"minimum": 2160, "maximum": 2976},
    "monthly_transfer_gb": {"minimum": 0, "maximum": 50},
    "monthly_https_requests": {"minimum": 0, "maximum": 2_000_000},
}


def is_eks_blueprint_plan(resources: tuple[dict[str, Any], ...]) -> bool:
    """A cluster naming a workload is the blueprint's, and held to its exact shape."""
    return any(item.get("type") == "aws_eks_cluster"
               and WORKLOAD_IMAGE_TAG in ((item.get("values") or {}).get("tags") or {}) for item in resources)


class _Checker:
    def __init__(self, document: dict[str, Any], resources: tuple[dict[str, Any], ...], *,
                 account_id: str, region: str) -> None:
        self.document, self.account_id, self.region = document, account_id, region
        self.by_address = {item.get("address"): item for item in resources}
        self.configured = _configured(document)
        self.findings: list[Finding] = []
        self.domain = CustomDomainCheck(document, self.by_address, certificate_address=CERTIFICATE_ADDRESS,
                                        distribution_address=EDGE_ADDRESS)

    def deny(self, code: str, address: str | None, message: str) -> None:
        self.findings.append(("deny", code, address, message))

    def values(self, address: str) -> dict[str, Any]:
        values = (self.by_address.get(address) or {}).get("values")
        return values if isinstance(values, dict) else {}

    def refs(self, address: str, field: str) -> set[str]:
        expressions = (self.configured.get(address) or {}).get("expressions") or {}
        return _references(expressions.get(field))

    def refers(self, address: str, field: str, target: str, output: str = "id") -> bool:
        return self.refs(address, field) == {target, f"{target}.{output}"}

    def subnets_referenced(self, address: str, field: str) -> bool:
        return self.refs(address, field) == {*_SUBNETS, *(f"{item}.id" for item in _SUBNETS)}

    def inventory(self) -> bool:
        addresses = set(self.by_address)
        data = {address for address in addresses if str(address).startswith("terraform_data.")}
        if addresses - data != EKS_ADDRESSES | self.domain.addresses() or not data <= TRUSTED_STEPS:
            self.deny("eks_inventory_unsupported", CLUSTER_ADDRESS,
                      "The Kubernetes blueprint supports only its exact single-cluster inventory.")
            return False
        return True

    def name(self) -> str | None:
        name = str(self.values(CLUSTER_ADDRESS).get("name", ""))
        return name if _NAME_RE.fullmatch(name) else None

    def network(self) -> None:
        vpc = self.values(VPC_ADDRESS)
        if (vpc.get("cidr_block") != EKS_VPC_CIDR or vpc.get("enable_dns_support") is not True
                or vpc.get("enable_dns_hostnames") is not True or vpc.get("assign_generated_ipv6_cidr_block") is True):
            self.deny("eks_vpc_invalid", VPC_ADDRESS, "The cluster VPC is the blueprint's IPv4 VPC.")
        zones = set()
        for address, cidr in _SUBNETS.items():
            subnet = self.values(address)
            zones.add(subnet.get("availability_zone"))
            if (subnet.get("cidr_block") != cidr or not self.refers(address, "vpc_id", VPC_ADDRESS)
                    or subnet.get("map_public_ip_on_launch") is not True
                    or subnet.get("assign_ipv6_address_on_creation") is True
                    or not str(subnet.get("availability_zone", "")).startswith(self.region)):
                self.deny("eks_subnet_invalid", address, "The cluster subnets belong to the plan's VPC.")
        if len(zones) != len(_SUBNETS):
            self.deny("eks_subnet_invalid", None, "The cluster subnets are in two availability zones.")
        route = self.values("aws_route.eks_internet_route")
        associations = all(
            self.refers(f"aws_route_table_association.eks_route_{zone}", "subnet_id", f"aws_subnet.eks_subnet_{zone}")
            and self.refers(f"aws_route_table_association.eks_route_{zone}", "route_table_id",
                            "aws_route_table.eks_routes")
            for zone in EKS_SUBNETS)
        if not (associations and self.refers("aws_internet_gateway.eks_gateway", "vpc_id", VPC_ADDRESS)
                and self.refers("aws_route_table.eks_routes", "vpc_id", VPC_ADDRESS)
                and self.refers("aws_route.eks_internet_route", "route_table_id", "aws_route_table.eks_routes")
                and self.refers("aws_route.eks_internet_route", "gateway_id", "aws_internet_gateway.eks_gateway")
                and route.get("destination_cidr_block") == "0.0.0.0/0"
                and not route.get("nat_gateway_id") and not route.get("destination_ipv6_cidr_block")):
            self.deny("eks_route_invalid", "aws_route.eks_internet_route",
                      "The only route is the default route to the plan's own internet gateway.")

    def firewall(self, name: str, port: int) -> None:
        firewall = self.values(FIREWALL_ADDRESS)
        rule = {"ipv6_cidr_blocks": [], "security_groups": [], "self": False, "protocol": "tcp"}
        ingress = [{**rule, "description": "HTTP from CloudFront", "from_port": EKS_HTTP_PORT,
                    "to_port": EKS_HTTP_PORT, "cidr_blocks": [],
                    "prefix_list_ids": [CLOUDFRONT_ORIGIN_PREFIX_LISTS.get(self.region)]}]
        egress = [{**rule, "description": "To the pods", "from_port": port, "to_port": port,
                   "cidr_blocks": [EKS_VPC_CIDR], "prefix_list_ids": []}]
        if (firewall.get("name") != f"{name}-lb" or firewall.get("ingress") != ingress
                or firewall.get("egress") != egress or not self.refers(FIREWALL_ADDRESS, "vpc_id", VPC_ADDRESS)):
            self.deny("eks_firewall_invalid", FIREWALL_ADDRESS,
                      "The balancer admits only HTTP from CloudFront and sends only to the pods' port.")

    def repository(self, name: str) -> bool:
        repository = self.values(REPOSITORY_ADDRESS)
        if (repository.get("name") != f"{name}-app" or repository.get("image_tag_mutability") != "IMMUTABLE"
                or _one(repository.get("image_scanning_configuration")).get("scan_on_push") is not True
                or _one(repository.get("encryption_configuration")).get("encryption_type") != "AES256"
                or repository.get("force_delete") is not True):
            self.deny("eks_repository_invalid", REPOSITORY_ADDRESS,
                      "The image repository must be the plan's immutable, scanned, encrypted repository.")
            return False
        return True

    def cluster(self, name: str) -> tuple[str, int, str] | None:
        """Check the cluster; return the workload its tags name when it is this plan's image."""
        values = self.values(CLUSTER_ADDRESS)
        workload = eks_workload(values.get("tags"))
        access = _one(values.get("access_config"))
        compute = _one(values.get("compute_config"))
        network = _one(values.get("kubernetes_network_config"))
        storage = _one(_one(values.get("storage_config")).get("block_storage"))
        vpc = _one(values.get("vpc_config"))
        roles = re.fullmatch(
            rf"arn:aws:iam::{self.account_id}:role/davdeployEksCluster-({_UUID})", str(values.get("role_arn", "")))
        image_ok = workload is not None and workload[0].startswith(
            f"{self.account_id}.dkr.ecr.{self.region}.amazonaws.com/{name}-app@")
        if (not image_ok or roles is None
                or compute.get("node_role_arn") != f"arn:aws:iam::{self.account_id}:role/davdeployEksNode-{roles[1]}"
                or compute.get("enabled") is not True or compute.get("node_pools") != ["system"]
                or access.get("authentication_mode") != "API"
                or access.get("bootstrap_cluster_creator_admin_permissions") is not True
                or values.get("bootstrap_self_managed_addons") is not False
                or _one(network.get("elastic_load_balancing")).get("enabled") is not True
                or storage.get("enabled") is not True
                or values.get("remote_network_config") not in (None, [])
                or values.get("outpost_config") not in (None, [])
                or vpc.get("endpoint_public_access") is not True or vpc.get("endpoint_private_access") is not True
                or vpc.get("public_access_cidrs") not in (None, ["0.0.0.0/0"])
                or vpc.get("security_group_ids") not in (None, [])
                or not self.subnets_referenced(CLUSTER_ADDRESS, "vpc_config")):
            self.deny("eks_cluster_invalid", CLUSTER_ADDRESS,
                      "The cluster must be one Auto Mode cluster in the plan's subnets, with the customer stack's "
                      "cluster and node roles, only its creator as administrator, and this plan's image.")
            return None
        return workload

    def balancer(self, name: str, port: int, health: str) -> None:
        balancer = self.values(BALANCER_ADDRESS)
        if (balancer.get("name") != name or balancer.get("load_balancer_type") != "application"
                or balancer.get("internal") is not False or balancer.get("drop_invalid_header_fields") is not True
                or not self.refers(BALANCER_ADDRESS, "security_groups", FIREWALL_ADDRESS)
                or not self.subnets_referenced(BALANCER_ADDRESS, "subnets")
                or _one(balancer.get("access_logs")).get("enabled") is True):
            self.deny("eks_balancer_invalid", BALANCER_ADDRESS,
                      "The balancer is the plan's internet-facing balancer in its own subnets and security group.")
        group = self.values(TARGET_GROUP_ADDRESS)
        check = _one(group.get("health_check"))
        tags = group.get("tags") if isinstance(group.get("tags"), dict) else {}
        if (group.get("name") != name or group.get("target_type") != "ip" or group.get("port") != port
                or group.get("protocol") != "HTTP" or check.get("path") != health
                or tags.get(EKS_TARGET_GROUP_CLUSTER_TAG) != name
                or not self.refers(TARGET_GROUP_ADDRESS, "vpc_id", VPC_ADDRESS)):
            self.deny("eks_target_group_invalid", TARGET_GROUP_ADDRESS,
                      "The target group holds only this cluster's pods, on their port and health path.")
        listener = self.values(LISTENER_ADDRESS)
        action = _one(listener.get("default_action"))
        if (listener.get("port") != EKS_HTTP_PORT or listener.get("protocol") != "HTTP"
                or len(listener.get("default_action") or []) != 1 or action.get("type") != "forward"
                or not self.refers(LISTENER_ADDRESS, "load_balancer_arn", BALANCER_ADDRESS, "arn")
                or not self.refers(LISTENER_ADDRESS, "default_action", TARGET_GROUP_ADDRESS, "arn")):
            self.deny("eks_listener_invalid", LISTENER_ADDRESS,
                      "The balancer's one listener forwards HTTP to the plan's target group.")

    def edge(self, name: str) -> None:
        values = self.values(EDGE_ADDRESS)
        origin = _one(values.get("origin"))
        custom = _one(origin.get("custom_origin_config"))
        behavior = _one(values.get("default_cache_behavior"))
        certificate = _one(values.get("viewer_certificate"))
        if (values.get("comment") != f"{name} Kubernetes" or values.get("enabled") is not True
                or not self.domain.aliases_ok(values.get("aliases")) or values.get("web_acl_id") not in (None, "")
                or values.get("ordered_cache_behavior") not in (None, [])
                or values.get("logging_config") not in (None, [])
                or len(values.get("origin") or []) != 1 or origin.get("origin_id") != "cluster"
                or origin.get("origin_path") not in (None, "") or origin.get("custom_header") not in (None, [])
                or self.refs(EDGE_ADDRESS, "origin") != {f"{BALANCER_ADDRESS}.dns_name", BALANCER_ADDRESS}
                or custom.get("http_port") != EKS_HTTP_PORT or custom.get("origin_protocol_policy") != "http-only"
                or behavior.get("target_origin_id") != "cluster"
                or behavior.get("viewer_protocol_policy") != "redirect-to-https"
                or behavior.get("cache_policy_id") != CACHING_DISABLED_POLICY_ID
                or behavior.get("origin_request_policy_id") != ALL_VIEWER_EXCEPT_HOST_POLICY_ID
                or behavior.get("function_association") not in (None, [])
                or behavior.get("lambda_function_association") not in (None, [])
                or not self.domain.viewer_certificate_ok(certificate)):
            self.deny("eks_edge_invalid", EDGE_ADDRESS,
                      "CloudFront must send every request, uncached, to this plan's balancer only, over its "
                      "default HTTPS certificate or, once attached, the plan's own certificate for the approved "
                      "hostname.")
        self.domain.check_certificate(self.deny, "eks", "service")

    def run(self) -> bool:
        """Check the whole shape; True when the repository may force-delete its images."""
        if not self.inventory():
            return False
        name = self.name()
        if name is None:
            self.deny("eks_name_invalid", CLUSTER_ADDRESS, "The plan's resources must carry its own DavDeploy name.")
            return False
        self.network()
        repository_ok = self.repository(name)
        workload = self.cluster(name)
        if workload is not None:
            self.firewall(name, workload[1])
            self.balancer(name, workload[1], workload[2])
        self.edge(name)
        return repository_ok


def eks_blueprint_shape_valid(document: dict[str, Any], resources: tuple[dict[str, Any], ...], *,
                              region: str) -> bool:
    """For pricing: the plan is exactly the blueprint's shape (its account and the runner's steps are
    policy's to check)."""
    cluster = next((item for item in resources if item.get("address") == CLUSTER_ADDRESS), {})
    account = re.match(r"arn:aws:iam::(\d{12}):", str((cluster.get("values") or {}).get("role_arn", "")))
    if account is None:
        return False
    checker = _Checker(document, resources, account_id=account[1], region=region)
    checker.run()
    return not checker.findings


def check_eks_blueprint(
    document: dict[str, Any], resources: tuple[dict[str, Any], ...], *, account_id: str, region: str,
    proposal: GeneratedDeploymentProposal, trusted_configuration: dict[str, Any] | None,
) -> tuple[list[Finding], frozenset[str]]:
    """Return policy findings and the one repository allowed to force-delete its images."""
    checker = _Checker(document, resources, account_id=account_id, region=region)
    repository_ok = checker.run()
    if not checker.domain.matches(proposal):
        checker.deny("eks_custom_domain_invalid", CERTIFICATE_ADDRESS,
                     "The plan's custom domain is exactly the approved hostname, attached only when approved.")
    configured = ((trusted_configuration or {}).get("resource") or {}).get("terraform_data", {})
    push = container_image_push_block(proposal)
    steps = kubernetes_workload_blocks(proposal)
    if (push is None or steps is None or configured.get("container_image_push") != push[0]
            or any(configured.get(key) != block for key, block in steps.items())
            or {f"terraform_data.{key}" for key in configured} != TRUSTED_STEPS):
        checker.deny("eks_runner_steps_invalid", IMAGE_PUSH_ADDRESS,
                     "The image push and Kubernetes steps must be the runner's own fixed steps for the "
                     "approved digest.")
    cluster = next((item.arguments.get("name") for item in proposal.resources
                    if item.resource_type == "aws_eks_cluster"), None)
    if not app_secrets_owned(proposal.app_settings, str(cluster), region, account_id):
        checker.deny("eks_app_settings_invalid", CLUSTER_ADDRESS,
                     "Every application secret must be this workload's own, in this plan's account and region.")
    checker.findings.extend([
        ("review", "eks_origin_http_review", EDGE_ADDRESS,
         ("Viewers reach the service over HTTPS. CloudFront reaches the load balancer over plain HTTP on port 80, "
          "and the balancer's security group admits only CloudFront's origin-facing addresses.")),
        ("review", "eks_public_endpoint_review", CLUSTER_ADDRESS,
         ("The cluster's Kubernetes API endpoint is public, so DavDeploy's runner can reach it; only the apply "
          "role is mapped into the cluster, and nodes have public IPv4 addresses for image pulls.")),
    ])
    return checker.findings, frozenset({REPOSITORY_ADDRESS} if repository_ok else set())
