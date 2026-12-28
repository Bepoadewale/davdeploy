"""Plan policy for the virtual machine blueprint (one EC2 instance behind CloudFront).

Every value is checked against the blueprint's one shape: the plan creates its
own VPC, public subnet and route, a security group admitting HTTP only from
CloudFront's origin-facing prefix list, the image repository and log group, a
launch template naming the instance profile from the customer's apply-role
stack, one instance, and the CloudFront distribution in front of it. The boot
script must be exactly the runner's fixed script for the template's description,
and the image push the runner's own step for the approved digest.

Findings are plain tuples so the main policy module can wrap them without an
import cycle.
"""

from __future__ import annotations

import re
from typing import Any

from davdeploy.app_settings import app_secrets_owned
from davdeploy.generated_deployment_contract import GeneratedDeploymentProposal
from davdeploy.generated_plan_custom_domain_policy import CustomDomainCheck
from davdeploy.nova_container_image_push import container_image_push_block
from davdeploy.nova_vm_blueprint import (
    ALL_VIEWER_EXCEPT_HOST_POLICY_ID,
    CACHING_DISABLED_POLICY_ID,
    CLOUDFRONT_ORIGIN_PREFIX_LISTS,
    GPU_IMAGE_PARAMETER,
    GPU_INSTANCE_TYPE,
    GPU_ROOT_VOLUME_GB,
    VM_ADDRESSES,
    VM_HTTP_PORT,
    VM_IMAGE_PARAMETER,
    VM_METADATA_OPTIONS,
    VM_ROOT_VOLUME_GB,
    VM_SIZES,
    VM_SUBNET_CIDR,
    VM_VPC_CIDR,
    vm_launch,
    vm_log_group,
    vm_runs_gpu,
    vm_user_data,
)

INSTANCE_ADDRESS = "aws_instance.vm"
TEMPLATE_ADDRESS = "aws_launch_template.vm_template"
EDGE_ADDRESS = "aws_cloudfront_distribution.vm_edge"
CERTIFICATE_ADDRESS = "aws_acm_certificate.edge_certificate"
REPOSITORY_ADDRESS = "aws_ecr_repository.image_repository"
LOGS_ADDRESS = "aws_cloudwatch_log_group.vm_logs"
IMAGE_PUSH_ADDRESS = "terraform_data.container_image_push"
_GUARD_ADDRESS = "terraform_data.account_guard"
Finding = tuple[str, str, str | None, str]
_NAME_RE = re.compile(r"davdeploy-[a-f0-9]{20}")
_PROFILE_RE = re.compile(r"davdeployEc2Instance-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
# Instance fields that would add a key, another network path or a second disk outside the template.
_INSTANCE_FORBIDDEN = ("key_name", "iam_instance_profile", "subnet_id", "vpc_security_group_ids",
                       "security_groups", "associate_public_ip_address", "ebs_block_device",
                       "network_interface", "user_data", "source_dest_check_disabled")


# Bounds for one always-on instance; generous at the top so the maximum is not optimistic.
DEFAULT_VM_USAGE = {
    "monthly_instance_hours": {"minimum": 720, "maximum": 744},
    "monthly_root_volume_gb_month": {"minimum": VM_ROOT_VOLUME_GB, "maximum": VM_ROOT_VOLUME_GB},
    "monthly_transfer_gb": {"minimum": 0, "maximum": 50},
    "monthly_https_requests": {"minimum": 0, "maximum": 2_000_000},
    "monthly_log_ingestion_gb": {"minimum": 0, "maximum": 5},
    "monthly_log_storage_gb_month": {"minimum": 0, "maximum": 5},
}


def vm_usage(root_volume_gb: int) -> dict[str, dict[str, int]]:
    """The usage bounds, with the root volume the plan's template sets (checked by policy)."""
    return {**DEFAULT_VM_USAGE,
            "monthly_root_volume_gb_month": {"minimum": root_volume_gb, "maximum": root_volume_gb}}


def is_vm_blueprint_plan(resources: tuple[dict[str, Any], ...]) -> bool:
    return any(item.get("address") == TEMPLATE_ADDRESS for item in resources)


def _configured(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    root = (document.get("configuration") or {}).get("root_module")
    resources = root.get("resources") if isinstance(root, dict) else None
    return {item["address"]: item for item in resources or [] if isinstance(item, dict) and "address" in item}


def _references(expression: Any) -> set[str]:
    found: set[str] = set()
    pending = [expression]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            refs = value.get("references")
            if isinstance(refs, list):
                found.update(item for item in refs if isinstance(item, str))
            pending.extend(child for key, child in value.items() if key != "references")
        elif isinstance(value, list):
            pending.extend(value)
    return found


def _one(values: Any) -> dict[str, Any]:
    return values[0] if isinstance(values, list) and len(values) == 1 and isinstance(values[0], dict) else {}


def _metadata_is_imdsv2_only(options: dict[str, Any]) -> bool:
    """The blueprint's IMDSv2 settings; the provider may add IPv6 access, which must stay off.

    A refreshed launch template reports the unset IPv6 endpoint as "" (off)."""
    rest = {key: value for key, value in options.items() if key != "http_protocol_ipv6"}
    return rest == VM_METADATA_OPTIONS and options.get("http_protocol_ipv6") in (None, "", "disabled")


class _Checker:
    def __init__(self, document: dict[str, Any], resources: tuple[dict[str, Any], ...], region: str) -> None:
        self.document, self.region = document, region
        self.by_address = {item.get("address"): item for item in resources}
        self.configured = _configured(document)
        self.findings: list[Finding] = []
        self.app_settings: Any = None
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

    def refers(self, address: str, field: str, target: str) -> bool:
        return self.refs(address, field) == {target, f"{target}.id"}

    def inventory(self, *, require_push: bool) -> bool:
        addresses = set(self.by_address)
        data = {address for address in addresses if str(address).startswith("terraform_data.")}
        pushes = {_GUARD_ADDRESS, IMAGE_PUSH_ADDRESS}
        if addresses - data != VM_ADDRESSES | self.domain.addresses() or not (
                data == pushes if require_push else data <= pushes):
            self.deny("vm_inventory_unsupported", INSTANCE_ADDRESS,
                      "The virtual machine blueprint supports only its exact single-instance inventory.")
            return False
        return True

    def name(self) -> str | None:
        name = str(self.values("aws_security_group.vm_firewall").get("name", "")).removesuffix("-vm")
        return name if _NAME_RE.fullmatch(name) else None

    def network(self, name: str) -> None:
        vpc = self.values("aws_vpc.vm_vpc")
        if (vpc.get("cidr_block") != VM_VPC_CIDR or vpc.get("enable_dns_support") is not True
                or vpc.get("enable_dns_hostnames") is not True or vpc.get("assign_generated_ipv6_cidr_block") is True):
            self.deny("vm_vpc_invalid", "aws_vpc.vm_vpc", "The instance VPC is the blueprint's IPv4 VPC.")
        subnet = self.values("aws_subnet.vm_subnet")
        if (subnet.get("cidr_block") != VM_SUBNET_CIDR or not self.refers("aws_subnet.vm_subnet", "vpc_id", "aws_vpc.vm_vpc")
                or subnet.get("map_public_ip_on_launch") is not False
                or subnet.get("assign_ipv6_address_on_creation") is True
                or not str(subnet.get("availability_zone", "")).startswith(self.region)):
            self.deny("vm_subnet_invalid", "aws_subnet.vm_subnet", "The instance subnet belongs to the plan's VPC.")
        route = self.values("aws_route.vm_internet_route")
        if not (self.refers("aws_internet_gateway.vm_gateway", "vpc_id", "aws_vpc.vm_vpc")
                and self.refers("aws_route_table.vm_routes", "vpc_id", "aws_vpc.vm_vpc")
                and self.refers("aws_route.vm_internet_route", "route_table_id", "aws_route_table.vm_routes")
                and self.refers("aws_route.vm_internet_route", "gateway_id", "aws_internet_gateway.vm_gateway")
                and self.refers("aws_route_table_association.vm_route", "subnet_id", "aws_subnet.vm_subnet")
                and self.refers("aws_route_table_association.vm_route", "route_table_id", "aws_route_table.vm_routes")
                and route.get("destination_cidr_block") == "0.0.0.0/0"
                and not route.get("nat_gateway_id") and not route.get("destination_ipv6_cidr_block")):
            self.deny("vm_route_invalid", "aws_route.vm_internet_route",
                      "The only route is the default route to the plan's own internet gateway.")
        firewall = self.values("aws_security_group.vm_firewall")
        rule = {"ipv6_cidr_blocks": [], "security_groups": [], "self": False, "protocol": "tcp"}
        ingress = [{**rule, "description": "HTTP from CloudFront", "from_port": VM_HTTP_PORT, "to_port": VM_HTTP_PORT,
                    "cidr_blocks": [], "prefix_list_ids": [CLOUDFRONT_ORIGIN_PREFIX_LISTS.get(self.region)]}]
        egress = [{**rule, "description": "HTTPS out", "from_port": 443, "to_port": 443,
                   "cidr_blocks": ["0.0.0.0/0"], "prefix_list_ids": []}]
        if (firewall.get("name") != f"{name}-vm" or firewall.get("ingress") != ingress
                or firewall.get("egress") != egress
                or not self.refers("aws_security_group.vm_firewall", "vpc_id", "aws_vpc.vm_vpc")):
            self.deny("vm_firewall_invalid", "aws_security_group.vm_firewall",
                      "The instance admits only HTTP from CloudFront and sends only HTTPS.")

    def storage(self, name: str) -> bool:
        repository = self.values(REPOSITORY_ADDRESS)
        logs = self.values(LOGS_ADDRESS)
        ok = True
        if (repository.get("name") != f"{name}-app" or repository.get("image_tag_mutability") != "IMMUTABLE"
                or _one(repository.get("image_scanning_configuration")).get("scan_on_push") is not True
                or _one(repository.get("encryption_configuration")).get("encryption_type") != "AES256"
                or repository.get("force_delete") is not True):
            self.deny("vm_repository_invalid", REPOSITORY_ADDRESS,
                      "The image repository must be the plan's immutable, scanned, encrypted repository.")
            ok = False
        if (logs.get("name") != vm_log_group(name) or logs.get("retention_in_days") != 30
                or logs.get("log_group_class") not in (None, "STANDARD") or logs.get("kms_key_id") not in (None, "")):
            self.deny("vm_log_group_invalid", LOGS_ADDRESS, "The instance logs to its own 30-day log group.")
        return ok

    def template(self, name: str) -> str | None:
        """Check the launch template; return its description when it names this plan's image and logs."""
        values = self.values(TEMPLATE_ADDRESS)
        description = values.get("description")
        launch = vm_launch(description)
        gpu = vm_runs_gpu(description)
        # The GPU host is not burstable: it has no credit setting.
        image, volume, credits = ((GPU_IMAGE_PARAMETER, GPU_ROOT_VOLUME_GB, None) if gpu
                                  else (VM_IMAGE_PARAMETER, VM_ROOT_VOLUME_GB, "standard"))
        disk = _one(_one(values.get("block_device_mappings")).get("ebs"))
        interface = _one(values.get("network_interfaces"))
        options = _one(values.get("metadata_options"))
        profile = _one(values.get("iam_instance_profile"))
        if (launch is None or launch[1] != self.region or launch[3] != vm_log_group(name)
                or launch[0].split("/", 1)[1].split("@", 1)[0] != f"{name}-app"
                or values.get("name") != f"{name}-vm"
                or values.get("image_id") != f"resolve:ssm:{image}"
                or values.get("user_data") not in (None, "") or values.get("key_name") not in (None, "")
                or _one(values.get("credit_specification")).get("cpu_credits") != credits
                or (gpu and values.get("credit_specification") not in (None, []))
                or not isinstance(profile.get("name"), str) or _PROFILE_RE.fullmatch(profile["name"]) is None
                or profile.get("arn") not in (None, "")
                or not _metadata_is_imdsv2_only(options)
                or len(values.get("block_device_mappings") or []) != 1
                or _one(values.get("block_device_mappings")).get("device_name") != "/dev/xvda"
                or disk.get("volume_size") != volume or disk.get("volume_type") != "gp3"
                or disk.get("encrypted") != "true" or disk.get("delete_on_termination") != "true"
                or disk.get("snapshot_id") not in (None, "") or disk.get("kms_key_id") not in (None, "")
                or interface.get("device_index") != 0 or interface.get("associate_public_ip_address") != "true"
                or interface.get("delete_on_termination") != "true"
                or interface.get("network_interface_id") not in (None, "")
                or self.refs(TEMPLATE_ADDRESS, "network_interfaces") != {
                    "aws_subnet.vm_subnet", "aws_subnet.vm_subnet.id",
                    "aws_security_group.vm_firewall", "aws_security_group.vm_firewall.id"}):
            self.deny("vm_launch_template_invalid", TEMPLATE_ADDRESS,
                      "The launch template must run this plan's image on Amazon Linux with an encrypted disk, "
                      "IMDSv2, the customer stack's instance profile, and the plan's subnet and security group.")
            return None
        return str(description)

    def instance(self, description: str | None) -> None:
        values = self.values(INSTANCE_ADDRESS)
        options = _one(values.get("metadata_options"))
        launch = _one(values.get("launch_template"))
        sizes = {GPU_INSTANCE_TYPE} if vm_runs_gpu(description) else set(VM_SIZES.values())
        if (values.get("instance_type") not in sizes
                or description is None
                or values.get("user_data_base64") != vm_user_data(description, self.app_settings)
                or values.get("user_data_replace_on_change") is not True
                or launch.get("version") != "$Latest"
                or self.refs(INSTANCE_ADDRESS, "launch_template") != {TEMPLATE_ADDRESS, f"{TEMPLATE_ADDRESS}.id"}
                or not _metadata_is_imdsv2_only(options)
                or any(values.get(field) not in (None, "", [], False) for field in _INSTANCE_FORBIDDEN)):
            self.deny("vm_instance_invalid", INSTANCE_ADDRESS,
                      "The instance must launch from the plan's template with DavDeploy's own boot script "
                      "for the approved image, a supported size, and nothing the template does not set.")

    def edge(self, name: str) -> None:
        values = self.values(EDGE_ADDRESS)
        origin = _one(values.get("origin"))
        custom = _one(origin.get("custom_origin_config"))
        behavior = _one(values.get("default_cache_behavior"))
        certificate = _one(values.get("viewer_certificate"))
        if (values.get("comment") != f"{name} virtual machine" or values.get("enabled") is not True
                or not self.domain.aliases_ok(values.get("aliases")) or values.get("web_acl_id") not in (None, "")
                or values.get("ordered_cache_behavior") not in (None, [])
                or values.get("logging_config") not in (None, [])
                or len(values.get("origin") or []) != 1 or origin.get("origin_id") != "vm"
                or origin.get("origin_path") not in (None, "") or origin.get("custom_header") not in (None, [])
                or self.refs(EDGE_ADDRESS, "origin") != {f"{INSTANCE_ADDRESS}.public_dns", INSTANCE_ADDRESS}
                or custom.get("http_port") != VM_HTTP_PORT or custom.get("origin_protocol_policy") != "http-only"
                or behavior.get("target_origin_id") != "vm"
                or behavior.get("viewer_protocol_policy") != "redirect-to-https"
                or behavior.get("cache_policy_id") != CACHING_DISABLED_POLICY_ID
                or behavior.get("origin_request_policy_id") != ALL_VIEWER_EXCEPT_HOST_POLICY_ID
                or behavior.get("function_association") not in (None, [])
                or behavior.get("lambda_function_association") not in (None, [])
                or not self.domain.viewer_certificate_ok(certificate)):
            self.deny("vm_edge_invalid", EDGE_ADDRESS,
                      "CloudFront must send every request, uncached, to this plan's instance only, over its "
                      "default HTTPS certificate or, once attached, the plan's own certificate for the approved "
                      "hostname.")
        self.domain.check_certificate(self.deny, "vm", "service")


def vm_blueprint_shape_valid(document: dict[str, Any], resources: tuple[dict[str, Any], ...], *, region: str) -> bool:
    """For pricing: the plan is exactly the blueprint's shape (the push is policy's to check)."""
    checker = _Checker(document, resources, region)
    if not checker.inventory(require_push=False):
        return False
    name = checker.name()
    if name is None:
        return False
    checker.network(name)
    checker.storage(name)
    checker.instance(checker.template(name))
    checker.edge(name)
    return not checker.findings


def check_vm_blueprint(
    document: dict[str, Any], resources: tuple[dict[str, Any], ...], *, region: str,
    proposal: GeneratedDeploymentProposal, trusted_configuration: dict[str, Any] | None,
) -> tuple[list[Finding], frozenset[str]]:
    """Return policy findings and the one repository allowed to force-delete its images."""
    checker = _Checker(document, resources, region)
    # The boot script runs exactly the settings the trusted proposal binds.
    checker.app_settings = proposal.app_settings
    if not checker.inventory(require_push=True):
        return checker.findings, frozenset()
    name = checker.name()
    if name is None:
        checker.deny("vm_name_invalid", "aws_security_group.vm_firewall",
                     "The plan's resources must carry its own DavDeploy name.")
        return checker.findings, frozenset()
    if not app_secrets_owned(proposal.app_settings, name, region):
        checker.deny("vm_app_settings_invalid", INSTANCE_ADDRESS,
                     "Every application secret must be this workload's own, in this plan's region.")
    checker.network(name)
    repository_ok = checker.storage(name)
    checker.instance(checker.template(name))
    checker.edge(name)
    if not checker.domain.matches(proposal):
        checker.deny("vm_custom_domain_invalid", CERTIFICATE_ADDRESS,
                     "The plan's custom domain is exactly the approved hostname, attached only when approved.")
    expected_push = container_image_push_block(proposal)
    configured = ((trusted_configuration or {}).get("resource") or {}).get("terraform_data", {})
    if expected_push is None or configured.get("container_image_push") != expected_push[0]:
        checker.deny("vm_image_push_invalid", IMAGE_PUSH_ADDRESS,
                     "The image push must be the runner's own fixed step for the approved digest.")
    checker.findings.extend([
        ("review", "vm_origin_http_review", EDGE_ADDRESS,
         ("Viewers reach the service over HTTPS. CloudFront reaches the instance over plain HTTP on port 80, "
          "and the instance's security group admits only CloudFront's origin-facing addresses.")),
        ("review", "vm_public_address_review", INSTANCE_ADDRESS,
         ("The instance has a public IPv4 address for outbound HTTPS (image pulls, logs, updates); nothing "
          "but CloudFront can reach it, and nothing listens for SSH.")),
    ])
    return checker.findings, frozenset({REPOSITORY_ADDRESS} if repository_ok else set())
