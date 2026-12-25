"""Plan policy for the container web service blueprint (ECS Express).

Every value is checked against the blueprint's one shape: the plan creates its
own VPC, public route, image repository and log group; the service runs the
approved digest from that repository, with the two ECS roles from the
customer's apply-role stack and no AWS permissions of its own. The trusted
image push is checked against what the plan runner must have written.

Findings are returned as plain tuples so the main policy module can wrap them
without an import cycle.
"""

from __future__ import annotations

import re
from typing import Any

from davdeploy.generated_deployment_contract import GeneratedDeploymentProposal
from davdeploy.nova_container_blueprint import FARGATE_SIZES
from davdeploy.nova_container_image_push import container_image_push_block

SERVICE_ADDRESS = "aws_ecs_express_gateway_service.service"
IMAGE_PUSH_ADDRESS = "terraform_data.container_image_push"
Finding = tuple[str, str, str | None, str]
_GUARD_ADDRESS = "terraform_data.account_guard"
_EXPECTED_ADDRESSES = {
    SERVICE_ADDRESS, "aws_vpc.service_vpc", "aws_internet_gateway.service_gateway",
    "aws_subnet.service_subnet_a", "aws_subnet.service_subnet_b", "aws_route_table.service_routes",
    "aws_route.service_internet_route", "aws_route_table_association.service_route_a",
    "aws_route_table_association.service_route_b", "aws_ecr_repository.image_repository",
    "aws_cloudwatch_log_group.service_logs",
}
_NAME_RE = re.compile(r"davdeploy-[a-f0-9]{20}")
_HEALTH_RE = re.compile(r"/[A-Za-z0-9._~/-]{0,127}")
_ROLE_RE = r"arn:aws:iam::{account}:role/{prefix}-[A-Za-z0-9-]{{8,40}}"
_SUBNETS = {"10.206.0.0/24", "10.206.1.0/24"}


def is_container_blueprint_plan(resources: tuple[dict[str, Any], ...]) -> bool:
    return any(item.get("address") == SERVICE_ADDRESS for item in resources)


def container_unknown_paths(address: Any, document: dict[str, Any]) -> frozenset[tuple[str | int, ...]]:
    """Subnet IDs are unknown until apply; allow them only as this plan's own subnets."""
    if address != SERVICE_ADDRESS:
        return frozenset()
    expression = _configured(document).get(SERVICE_ADDRESS, {}).get("expressions", {}).get("network_configuration")
    references = set(expression.get("references", [])) if isinstance(expression, dict) else set()
    expected = {f"aws_subnet.service_subnet_{label}{suffix}" for label in ("a", "b") for suffix in ("", ".id")}
    if references != expected:
        return frozenset()
    return frozenset({("network_configuration", 0, "subnets", index) for index in (0, 1)})


def _configured(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    root = (document.get("configuration") or {}).get("root_module")
    resources = root.get("resources") if isinstance(root, dict) else None
    return {item["address"]: item for item in resources or [] if isinstance(item, dict) and "address" in item}


def _references(document: dict[str, Any], address: str, field: str) -> set[str]:
    expression = _configured(document).get(address, {}).get("expressions", {}).get(field)
    return set(expression.get("references", [])) if isinstance(expression, dict) else set()


def _one(values: Any) -> dict[str, Any]:
    return values[0] if isinstance(values, list) and len(values) == 1 and isinstance(values[0], dict) else {}


class _Checker:
    def __init__(self, document: dict[str, Any], resources: tuple[dict[str, Any], ...],
                 account_id: str, region: str) -> None:
        self.document, self.account_id, self.region = document, account_id, region
        self.by_address = {item.get("address"): item for item in resources}
        self.by_type: dict[str, list[dict[str, Any]]] = {}
        for item in resources:
            self.by_type.setdefault(str(item.get("type")), []).append(item)
        self.findings: list[Finding] = []

    def deny(self, code: str, address: str | None, message: str) -> None:
        self.findings.append(("deny", code, address, message))

    def values(self, address: str) -> dict[str, Any]:
        values = (self.by_address.get(address) or {}).get("values")
        return values if isinstance(values, dict) else {}

    def refers(self, address: str, field: str, target: str) -> bool:
        return _references(self.document, address, field) == {target, f"{target}.id"}

    def inventory(self, *, require_push: bool = True) -> bool:
        addresses = set(self.by_address)
        data = {address for address in addresses if str(address).startswith("terraform_data.")}
        if addresses - data != _EXPECTED_ADDRESSES or not (
            data == {_GUARD_ADDRESS, IMAGE_PUSH_ADDRESS} if require_push else data <= {_GUARD_ADDRESS, IMAGE_PUSH_ADDRESS}
        ):
            self.deny("container_inventory_unsupported", SERVICE_ADDRESS,
                      "The container blueprint supports only its exact single-service inventory.")
            return False
        return True

    def service(self) -> str | None:
        values = self.values(SERVICE_ADDRESS)
        name = values.get("service_name")
        cpu, memory = values.get("cpu"), values.get("memory")
        sizes = FARGATE_SIZES.get(int(cpu)) if isinstance(cpu, str) and cpu.isdigit() else None
        roles_ok = all(
            isinstance(values.get(field), str) and re.fullmatch(
                _ROLE_RE.format(account=self.account_id, prefix=prefix), values[field]) is not None
            for field, prefix in (("execution_role_arn", "davdeployEcsTaskExecution"),
                                  ("infrastructure_role_arn", "davdeployEcsInfrastructure"))
        ) and values["execution_role_arn"].rsplit("-", 5)[1:] == values["infrastructure_role_arn"].rsplit("-", 5)[1:]
        if (not isinstance(name, str) or _NAME_RE.fullmatch(name) is None or sizes is None
                or not isinstance(memory, str) or not memory.isdigit() or int(memory) not in sizes
                or not isinstance(values.get("health_check_path"), str)
                or _HEALTH_RE.fullmatch(values["health_check_path"]) is None
                or values.get("wait_for_steady_state") is not True
                or values.get("task_role_arn") not in (None, "")
                or values.get("cluster") not in (None, "default")
                or values.get("cpu_architecture") not in (None, "X86_64")
                or values.get("region") not in (None, self.region) or not roles_ok):
            self.deny("container_service_configuration_invalid", SERVICE_ADDRESS,
                      "The service must use a supported size, a plain health path, the customer stack's two "
                      "ECS roles, no task role, and wait for a steady state.")
        scaling = _one(values.get("scaling_target"))
        if scaling != {"auto_scaling_metric": "AVERAGE_CPU", "auto_scaling_target_value": 70,
                       "min_task_count": 1, "max_task_count": 1}:
            self.deny("container_scaling_invalid", SERVICE_ADDRESS, "The service runs exactly one task.")
        return name if isinstance(name, str) and _NAME_RE.fullmatch(name) else None

    def container(self, name: str) -> None:
        values = self.values(SERVICE_ADDRESS)
        container = _one(values.get("primary_container"))
        image = container.get("image")
        image_re = (rf"{self.account_id}\.dkr\.ecr\.{re.escape(self.region)}\.amazonaws\.com/"
                    rf"{name}-app@sha256:[a-f0-9]{{64}}")
        port = container.get("container_port")
        if (not isinstance(image, str) or re.fullmatch(image_re, image) is None
                or not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535
                or container.get("environment") not in (None, []) or container.get("secret") not in (None, [])
                or container.get("repository_credentials") not in (None, [])
                or container.get("command") not in (None, [])
                or _one(container.get("aws_logs_configuration")) != {
                    "log_group": f"/aws/ecs/{name}", "log_stream_prefix": "app"}):
            self.deny("container_definition_invalid", SERVICE_ADDRESS,
                      "The container must run the approved digest from the plan's own repository, with no "
                      "environment, secrets, command override or registry credentials, logging to its own group.")

    def storage(self, name: str) -> str | None:
        repository = self.values("aws_ecr_repository.image_repository")
        logs = self.values("aws_cloudwatch_log_group.service_logs")
        if (repository.get("name") != f"{name}-app" or repository.get("image_tag_mutability") != "IMMUTABLE"
                or _one(repository.get("image_scanning_configuration")).get("scan_on_push") is not True
                or _one(repository.get("encryption_configuration")).get("encryption_type") != "AES256"
                or repository.get("force_delete") is not True):
            self.deny("container_repository_invalid", "aws_ecr_repository.image_repository",
                      "The image repository must be the plan's immutable, scanned, encrypted repository.")
            return None
        if (logs.get("name") != f"/aws/ecs/{name}" or logs.get("retention_in_days") != 30
                or logs.get("log_group_class") not in (None, "STANDARD") or logs.get("kms_key_id") not in (None, "")):
            self.deny("container_log_group_invalid", "aws_cloudwatch_log_group.service_logs",
                      "The service logs to its own 30-day log group.")
        return "aws_ecr_repository.image_repository"

    def network(self) -> None:
        vpc = self.values("aws_vpc.service_vpc")
        if (vpc.get("cidr_block") != "10.206.0.0/16" or vpc.get("enable_dns_support") is not True
                or vpc.get("enable_dns_hostnames") is not True or vpc.get("assign_generated_ipv6_cidr_block") is True
                or vpc.get("ipv6_cidr_block")):
            self.deny("container_vpc_invalid", "aws_vpc.service_vpc", "The service VPC is the blueprint's IPv4 VPC.")
        zones, cidrs = set(), set()
        for label in ("a", "b"):
            address = f"aws_subnet.service_subnet_{label}"
            subnet = self.values(address)
            zones.add(subnet.get("availability_zone"))
            cidrs.add(subnet.get("cidr_block"))
            if (not self.refers(address, "vpc_id", "aws_vpc.service_vpc")
                    or subnet.get("map_public_ip_on_launch") is not False
                    or subnet.get("assign_ipv6_address_on_creation") is True
                    or not str(subnet.get("availability_zone", "")).startswith(self.region)):
                self.deny("container_subnet_invalid", address, "Each subnet belongs to the service VPC.")
            association = f"aws_route_table_association.service_route_{label}"
            if not (self.refers(association, "subnet_id", address)
                    and self.refers(association, "route_table_id", "aws_route_table.service_routes")):
                self.deny("container_route_association_invalid", association,
                          "Each subnet uses the plan's own route table.")
        if len(zones) != 2 or cidrs != _SUBNETS:
            self.deny("container_subnet_set_invalid", SERVICE_ADDRESS,
                      "The service uses two subnets in distinct Availability Zones.")
        route = self.values("aws_route.service_internet_route")
        if not (self.refers("aws_internet_gateway.service_gateway", "vpc_id", "aws_vpc.service_vpc")
                and self.refers("aws_route_table.service_routes", "vpc_id", "aws_vpc.service_vpc")
                and self.refers("aws_route.service_internet_route", "route_table_id", "aws_route_table.service_routes")
                and self.refers("aws_route.service_internet_route", "gateway_id", "aws_internet_gateway.service_gateway")
                and route.get("destination_cidr_block") == "0.0.0.0/0"
                and not route.get("nat_gateway_id") and not route.get("destination_ipv6_cidr_block")):
            self.deny("container_route_invalid", "aws_route.service_internet_route",
                      "The only route is the default route to the plan's own internet gateway.")
        if _references(self.document, SERVICE_ADDRESS, "network_configuration") != {
            f"aws_subnet.service_subnet_{label}{suffix}" for label in ("a", "b") for suffix in ("", ".id")
        } or _one(self.values(SERVICE_ADDRESS).get("network_configuration")).get("security_groups") not in (None, []):
            self.deny("container_network_binding_invalid", SERVICE_ADDRESS,
                      "The service uses exactly the plan's two subnets and ECS Express's own security group.")


def container_blueprint_shape_valid(
    document: dict[str, Any], resources: tuple[dict[str, Any], ...], *, region: str,
) -> bool:
    """For pricing: the plan is exactly the blueprint's shape (the push is policy's to check)."""
    service = next((item for item in resources if item.get("address") == SERVICE_ADDRESS), None)
    role = (service or {}).get("values", {}).get("execution_role_arn") if isinstance(service, dict) else None
    match = re.fullmatch(r"arn:aws:iam::(\d{12}):role/.+", role) if isinstance(role, str) else None
    if match is None:
        return False
    checker = _Checker(document, resources, match[1], region)
    if not checker.inventory(require_push=False):
        return False
    name = checker.service()
    if name is None:
        return False
    checker.container(name)
    checker.storage(name)
    checker.network()
    return not any(severity == "deny" for severity, *_rest in checker.findings)


# Bounds for one always-on task when the customer has set none. They are
# deliberately generous at the top so the estimate's maximum is not optimistic.
DEFAULT_CONTAINER_USAGE = {
    "service_address": SERVICE_ADDRESS,
    "log_group_address": "aws_cloudwatch_log_group.service_logs",
    "monthly_task_starts": {"minimum": 1, "maximum": 2},
    "average_billed_task_runtime_seconds": {"minimum": 2_592_000, "maximum": 2_678_400},
    "average_task_public_ipv4_address_seconds": {"minimum": 2_592_000, "maximum": 2_678_400},
    "monthly_alb_billed_hours": {"minimum": 720, "maximum": 744},
    "monthly_alb_lcu_hours": {"minimum": 0, "maximum": 744},
    "monthly_alb_public_ipv4_address_seconds": {"minimum": 5_184_000, "maximum": 8_035_200},
    "cloudwatch_logs": {"monthly_ingested_gb": {"minimum": 0, "maximum": 5},
                        "monthly_retained_gb_month": {"minimum": 0, "maximum": 5}},
    "monthly_internet_egress_gb": {"minimum": 0, "maximum": 20},
    "monthly_cross_az_transfer_gb": {"minimum": 0, "maximum": 20},
}
DEFAULT_CONTAINER_ECR_USAGE = {
    "repositories": {"aws_ecr_repository.image_repository": {"monthly_stored_gb": {"minimum": 0, "maximum": 5}}},
}


def check_container_blueprint(
    document: dict[str, Any], resources: tuple[dict[str, Any], ...], *, account_id: str, region: str,
    proposal: GeneratedDeploymentProposal, trusted_configuration: dict[str, Any] | None,
) -> tuple[list[Finding], frozenset[str]]:
    """Return policy findings and the one repository allowed to force-delete its images."""
    checker = _Checker(document, resources, account_id, region)
    if not checker.inventory():
        return checker.findings, frozenset()
    name = checker.service()
    repository = None
    if name is not None:
        checker.container(name)
        repository = checker.storage(name)
    checker.network()
    expected_push = container_image_push_block(proposal)
    configured = ((trusted_configuration or {}).get("resource") or {}).get("terraform_data", {})
    if expected_push is None or configured.get("container_image_push") != expected_push[0]:
        checker.deny("container_image_push_invalid", IMAGE_PUSH_ADDRESS,
                     "The image push must be the runner's own fixed step for the approved digest.")
    checker.findings.extend([
        ("review", "container_managed_resources_review", SERVICE_ADDRESS,
         ("ECS Express creates the load balancer, security groups, certificate and scaling for this service; "
         "they are not separate Terraform resources and are removed with the service.")),
        ("review", "container_public_endpoint_review", SERVICE_ADDRESS,
         "The service gets a public HTTPS endpoint, and its task a public address for outbound traffic."),
    ])
    return checker.findings, frozenset({repository} if repository else set())
