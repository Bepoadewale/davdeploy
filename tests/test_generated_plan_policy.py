from __future__ import annotations

import base64
import json

import pytest
from davdeploy.generated_deployment_contract import GeneratedDeploymentProposal
from davdeploy.generated_plan_ownership import PlanOwnershipScope, UntaggedResourceOwnershipRecord
from davdeploy.generated_plan_policy import (
    GeneratedPlanPolicyError,
    PlanPolicyVerdict,
    _allowed_policy_unknown_paths,
    _check_appconfig_bindings,
    _check_ecr_repositories,
    _check_ecs_express_pilot,
    _check_iam,
    _check_policy_critical_unknowns,
    _check_rds_final_snapshot_changes,
    _check_region,
    _check_vpc_topology,
    _configured_resources,
    _database_public_access_is_safe,
    _path_contains_unknown,
    _reference_targets_resource,
    evaluate_generated_plan_policy,
)

ACCOUNT = "654654474502"
REGION = "us-east-1"
_OMIT = object()


def ownership_scope():
    return PlanOwnershipScope(
        organization_id="org-test",
        workspace_id="workspace-test",
        project_id="project-test",
        environment_id="production",
        plan_id="plan-internal-id",
        revision_id="revision-internal-id",
    )


def s3_secure_transport_policy(bucket_name):
    bucket_arn = f"arn:aws:s3:::{bucket_name}"
    return json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Deny",
                    "Principal": "*",
                    "Action": "s3:*",
                    "Resource": [bucket_arn, f"{bucket_arn}/*"],
                    "Condition": {
                        "Bool": {
                            "aws:SecureTransport": "false",
                            "aws:PrincipalIsAWSService": "false",
                        }
                    },
                }
            ],
        }
    )


def s3_default_encryption(algorithm="AES256"):
    return [
        {
            "apply_server_side_encryption_by_default": [
                {"sse_algorithm": algorithm}
            ]
        }
    ]


def s3_ownership_control(object_ownership="BucketOwnerEnforced"):
    return [{"object_ownership": object_ownership}]


def proposal(resources=None, *, backup_required=False):
    resources = resources or [
        {
            "resource_id": "bucket",
            "resource_type": "aws_s3_bucket",
            "name": "bucket",
            "arguments": {"bucket": "private-plan-bucket"},
            "rationale": "Private application file storage.",
        },
        {
            "resource_id": "public-access",
            "resource_type": "aws_s3_bucket_public_access_block",
            "name": "public_access",
            "arguments": {
                "bucket": {
                    "kind": "resource_reference",
                    "resource_id": "bucket",
                    "output_name": "id",
                    "value_type": "string",
                },
                "block_public_acls": True,
                "block_public_policy": True,
                "ignore_public_acls": True,
                "restrict_public_buckets": True,
            },
            "rationale": "Keep customer files private.",
        },
        {
            "resource_id": "secure-transport-policy",
            "resource_type": "aws_s3_bucket_policy",
            "name": "transport_policy",
            "arguments": {
                "bucket": {
                    "kind": "resource_reference",
                    "resource_id": "bucket",
                    "output_name": "id",
                    "value_type": "string",
                },
                "policy": s3_secure_transport_policy("private-plan-bucket"),
            },
            "rationale": "Deny unencrypted requests while preserving AWS service access.",
        },
        {
            "resource_id": "bucket-encryption",
            "resource_type": "aws_s3_bucket_server_side_encryption_configuration",
            "name": "encryption",
            "arguments": {
                "bucket": {
                    "kind": "resource_reference",
                    "resource_id": "bucket",
                    "output_name": "id",
                    "value_type": "string",
                },
                "rule": s3_default_encryption(),
            },
            "rationale": "Declare the default server-side encryption mode for stored objects.",
        },
        {
            "resource_id": "bucket-ownership",
            "resource_type": "aws_s3_bucket_ownership_controls",
            "name": "ownership",
            "arguments": {
                "bucket": {
                    "kind": "resource_reference",
                    "resource_id": "bucket",
                    "output_name": "id",
                    "value_type": "string",
                },
                "rule": s3_ownership_control(),
            },
            "rationale": "Disable ACLs and make the bucket owner responsible for every stored object.",
        },
    ]
    if resources[0]["resource_type"] == "aws_s3_bucket":
        resources[0]["outputs"] = [{"name": "id", "value_type": "string"}]
    return GeneratedDeploymentProposal.model_validate(
        {
            "contract_version": "1.1",
            "source_revision": "test-revision",
            "context_digest": "a" * 64,
            "requirements": {"region": REGION},
            "recovery": {"backup_required": backup_required},
            "resources": resources,
        }
    )


def resource(address, kind, values):
    if kind.startswith("aws_"):
        values = {**values, "tags": {**ownership_scope().tags(), **values.get("tags", {})}}
    return {"address": address, "mode": "managed", "type": kind, "values": values}


def lambda_function_values(
    function_name="sample-function",
    role="arn:aws:iam::654654474502:role/sample-function",
    **overrides,
):
    values = {
        "function_name": function_name,
        "role": role,
        "filename": "./artifact.zip",
        "handler": "index.handler",
        "runtime": "python3.12",
        "package_type": "Zip",
        "source_code_hash": base64.b64encode(b"s" * 32).decode("ascii"),
        "architectures": ["x86_64"],
        "memory_size": 128,
        "timeout": 30,
        "ephemeral_storage": [{"size": 512}],
        "snap_start": [{"apply_on": "None"}],
        "vpc_config": [],
        "reserved_concurrent_executions": -1,
        "environment": [],
        "layers": [],
        "tracing_config": [{"mode": "PassThrough"}],
        "dead_letter_config": [],
        "file_system_config": [],
        "code_signing_config_arn": None,
        "kms_key_arn": None,
    }
    values.update(overrides)
    return values


def change(address, kind, actions=("create",), **metadata):
    before = {"tags": ownership_scope().tags()} if any(
        action in actions for action in ("delete", "update", "no-op")
    ) else None
    after = {"tags": ownership_scope().tags()} if any(
        action in actions for action in ("create", "update", "no-op")
    ) else None
    return {
        "address": address,
        "type": kind,
        "change": {
            "actions": list(actions),
            "before": before,
            "after": after,
            "before_sensitive": False,
            "after_sensitive": False,
            "after_unknown": {},
            **metadata,
        },
    }


def vpc_topology_plan():
    tags = ownership_scope().tags()
    resources = [
        resource(
            "aws_vpc.this",
            "aws_vpc",
            {
                "cidr_block": "10.40.0.0/16",
                "enable_dns_support": True,
                "enable_dns_hostnames": True,
                "assign_generated_ipv6_cidr_block": False,
            },
        ),
        resource(
            "aws_internet_gateway.this",
            "aws_internet_gateway",
            {"vpc_id": None},
        ),
        resource(
            "aws_eip.nat",
            "aws_eip",
            {"domain": "vpc", "allocation_id": "eipalloc-test"},
        ),
        resource(
            "aws_nat_gateway.this",
            "aws_nat_gateway",
            {"allocation_id": "eipalloc-test", "subnet_id": "subnet-public-0", "connectivity_type": "public"},
        ),
        resource(
            "aws_route_table.public",
            "aws_route_table",
            {"vpc_id": None, "route": [{"cidr_block": "0.0.0.0/0", "gateway_id": "igw-test", "nat_gateway_id": None}]},
        ),
        resource(
            "aws_route_table.private",
            "aws_route_table",
            {"vpc_id": None, "route": [{"cidr_block": "0.0.0.0/0", "gateway_id": None, "nat_gateway_id": "nat-test"}]},
        ),
    ]
    for index, az in enumerate(("us-east-1a", "us-east-1b")):
        resources.extend(
            [
                resource(
                    f'aws_subnet.public["{index}"]',
                    "aws_subnet",
                    {
                        "vpc_id": None,
                        "cidr_block": f"10.40.{128 + index * 16}.0/20",
                        "availability_zone": az,
                        "map_public_ip_on_launch": False,
                        "assign_ipv6_address_on_creation": False,
                        "tags": {**tags, "kubernetes.io/role/elb": "1"},
                    },
                ),
                resource(
                    f'aws_subnet.private["{index}"]',
                    "aws_subnet",
                    {
                        "vpc_id": None,
                        "cidr_block": f"10.40.{index * 16}.0/20",
                        "availability_zone": az,
                        "map_public_ip_on_launch": False,
                        "assign_ipv6_address_on_creation": False,
                        "tags": {**tags, "kubernetes.io/role/internal-elb": "1"},
                    },
                ),
                resource(
                    f'aws_route_table_association.public["{index}"]',
                    "aws_route_table_association",
                    {"subnet_id": None, "route_table_id": None},
                ),
                resource(
                    f'aws_route_table_association.private["{index}"]',
                    "aws_route_table_association",
                    {"subnet_id": None, "route_table_id": None},
                ),
            ]
        )
    references = {
        "aws_internet_gateway.this": {"vpc_id": ["aws_vpc.this.id"]},
        "aws_route_table.public": {
            "vpc_id": ["aws_vpc.this.id"],
            "route": ["aws_internet_gateway.this.id"],
        },
        "aws_route_table.private": {
            "vpc_id": ["aws_vpc.this.id"],
            "route": ["aws_nat_gateway.this.id"],
        },
        "aws_nat_gateway.this": {
            "allocation_id": ["aws_eip.nat.id"],
            "subnet_id": ["aws_subnet.public"],
        },
        "aws_subnet.public": {"vpc_id": ["aws_vpc.this.id"]},
        "aws_subnet.private": {"vpc_id": ["aws_vpc.this.id"]},
        "aws_route_table_association.public": {
            "subnet_id": ["aws_subnet.public"],
            "route_table_id": ["aws_route_table.public.id"],
        },
        "aws_route_table_association.private": {
            "subnet_id": ["aws_subnet.private"],
            "route_table_id": ["aws_route_table.private.id"],
        },
    }
    config_resources = []
    configured_addresses = set()
    for item in resources:
        address = item["address"]
        resource_name = address.split("[", 1)[0]
        if resource_name in configured_addresses:
            continue
        configured_addresses.add(resource_name)
        resource_expressions = references.get(resource_name, references.get(address, {}))
        config_resources.append(
            {
                "address": resource_name,
                "expressions": {
                    key: {"references": value}
                    for key, value in resource_expressions.items()
                },
            }
        )
    return resources, {"configuration": {"root_module": {"resources": config_resources}}}


def vpc_findings(resources, configuration):
    findings = []
    _check_vpc_topology({**configuration, "resource_changes": []}, tuple(resources), findings, REGION)
    return findings


def vpc_endpoint_case(endpoint_type="Interface", service="ecr.api"):
    resources, configuration = vpc_topology_plan()
    private_subnets = [item for item in resources if item["address"].startswith("aws_subnet.private[")]
    for index, subnet in enumerate(private_subnets):
        subnet["values"]["id"] = f"subnet-private-{index}"
    private_table = next(item for item in resources if item["address"] == "aws_route_table.private")
    private_table["values"]["id"] = "rtb-private"
    endpoint_sg = resource(
        "aws_security_group.endpoint",
        "aws_security_group",
        {"id": "sg-endpoint", "vpc_id": None, "ingress": [], "egress": []},
    )
    batch_sg = resource(
        "aws_security_group.batch",
        "aws_security_group",
        {"id": "sg-batch", "vpc_id": None, "ingress": [], "egress": []},
    )
    compute = resource(
        "aws_batch_compute_environment.jobs",
        "aws_batch_compute_environment",
        {"compute_resources": [{"security_group_ids": ["sg-batch"]}]},
    )
    ingress = resource(
        "aws_vpc_security_group_ingress_rule.endpoint_https",
        "aws_vpc_security_group_ingress_rule",
        {
            "security_group_id": "sg-endpoint",
            "referenced_security_group_id": "sg-batch",
            "ip_protocol": "tcp",
            "from_port": 443,
            "to_port": 443,
            "cidr_ipv4": None,
            "cidr_ipv6": None,
            "prefix_list_id": None,
        },
    )
    endpoint_values = {
        "id": "vpce-test",
        "vpc_id": None,
        "vpc_endpoint_type": endpoint_type,
        "service_name": f"com.amazonaws.{REGION}.{service}",
        "policy": None,
        "private_dns_enabled": endpoint_type == "Interface",
        "ip_address_type": "ipv4",
        "dns_options": [],
        "subnet_ids": ["subnet-private-0", "subnet-private-1"] if endpoint_type == "Interface" else [],
        "security_group_ids": ["sg-endpoint"] if endpoint_type == "Interface" else [],
        "route_table_ids": ["rtb-private"] if endpoint_type == "Gateway" else [],
    }
    endpoint = resource("aws_vpc_endpoint.test", "aws_vpc_endpoint", endpoint_values)
    resources.extend([endpoint_sg, batch_sg, compute, ingress, endpoint])
    configuration["configuration"]["root_module"]["resources"].extend(
        [
            {"address": "aws_security_group.endpoint", "expressions": {"vpc_id": {"references": ["aws_vpc.this.id"]}}},
            {"address": "aws_security_group.batch", "expressions": {"vpc_id": {"references": ["aws_vpc.this.id"]}}},
            {"address": "aws_batch_compute_environment.jobs", "expressions": {"compute_resources": [{"security_group_ids": {"references": ["aws_security_group.batch.id"]}}]}},
            {"address": "aws_vpc_security_group_ingress_rule.endpoint_https", "expressions": {
                "security_group_id": {"references": ["aws_security_group.endpoint.id"]},
                "referenced_security_group_id": {"references": ["aws_security_group.batch.id"]},
            }},
            {"address": "aws_vpc_endpoint.test", "expressions": {
                "vpc_id": {"references": ["aws_vpc.this.id"]},
                "subnet_ids": {"references": ["aws_subnet.private"]} if endpoint_type == "Interface" else {"constant_value": []},
                "security_group_ids": {"references": ["aws_security_group.endpoint.id"]} if endpoint_type == "Interface" else {"constant_value": []},
                "route_table_ids": {"references": ["aws_route_table.private.id"]} if endpoint_type == "Gateway" else {"constant_value": []},
            }},
        ]
    )
    return resources, configuration


def test_vpc_plan_accepts_module_topology_and_reviews_nat_cost():
    resources, configuration = vpc_topology_plan()

    findings = vpc_findings(resources, configuration)

    assert [(item.code, item.severity) for item in findings] == [
        ("vpc_nat_egress_cost_review", "review")
    ]


def test_vpc_plan_binds_module_resources_from_relative_configuration_references():
    resources, configuration = vpc_topology_plan()
    for item in resources:
        item["address"] = f"module.network.{item['address']}"
    for item in configuration["configuration"]["root_module"]["resources"]:
        item["address"] = f"module.network.{item['address']}"

    findings = vpc_findings(resources, configuration)

    assert [(item.code, item.severity) for item in findings] == [
        ("vpc_nat_egress_cost_review", "review")
    ]


def test_vpc_plan_rejects_public_ipv4_auto_assignment():
    resources, configuration = vpc_topology_plan()
    subnet = next(item for item in resources if item["type"] == "aws_subnet")
    subnet["values"]["map_public_ip_on_launch"] = True

    findings = vpc_findings(resources, configuration)

    assert "vpc_subnet_configuration_invalid" in {item.code for item in findings}


def test_vpc_plan_rejects_unknown_dns_and_ipv6_configuration():
    resources, configuration = vpc_topology_plan()
    vpc = next(item for item in resources if item["type"] == "aws_vpc")
    vpc["values"]["enable_dns_support"] = None

    findings = vpc_findings(resources, configuration)

    assert "vpc_configuration_unsupported" in {item.code for item in findings}


def test_vpc_plan_rejects_unbound_public_default_route():
    resources, configuration = vpc_topology_plan()
    route_table = next(
        item
        for item in resources
        if item["type"] == "aws_route_table" and item["address"].endswith("public")
    )
    route_table["values"]["route"][0]["gateway_id"] = None
    config_resource = next(
        item
        for item in configuration["configuration"]["root_module"]["resources"]
        if item["address"] == "aws_route_table.public"
    )
    config_resource["expressions"]["route"]["references"] = ["aws_nat_gateway.this.id"]

    findings = vpc_findings(resources, configuration)

    assert "vpc_public_private_route_tables_invalid" in {item.code for item in findings}


def test_vpc_plan_rejects_overlapping_subnet_cidr():
    resources, configuration = vpc_topology_plan()
    public_subnet = next(
        item for item in resources if item["address"] == 'aws_subnet.public["0"]'
    )
    private_subnet = next(
        item for item in resources if item["address"] == 'aws_subnet.private["0"]'
    )
    public_subnet["values"]["cidr_block"] = private_subnet["values"]["cidr_block"]

    findings = vpc_findings(resources, configuration)

    assert "vpc_subnet_cidr_overlap" in {item.code for item in findings}


def test_vpc_plan_rejects_association_to_wrong_subnet_key():
    resources, configuration = vpc_topology_plan()
    configured = next(
        item
        for item in configuration["configuration"]["root_module"]["resources"]
        if item["address"] == "aws_route_table_association.public"
    )
    configured["expressions"]["subnet_id"]["references"] = ['aws_subnet.public["1"].id']

    findings = vpc_findings(resources, configuration)

    assert "vpc_route_association_binding_invalid" in {item.code for item in findings}


def test_vpc_plan_rejects_separate_route_resource():
    resources, configuration = vpc_topology_plan()
    resources.append(resource("aws_route.extra", "aws_route", {"destination_cidr_block": "0.0.0.0/0"}))

    findings = vpc_findings(resources, configuration)

    assert "vpc_route_resource_unsupported" in {item.code for item in findings}


@pytest.mark.parametrize("service", ["ecr.api", "ecr.dkr", "logs"])
def test_vpc_plan_accepts_supported_interface_endpoint_on_private_subnets(service):
    resources, configuration = vpc_endpoint_case(service=service)

    findings = vpc_findings(resources, configuration)

    assert [(item.code, item.severity) for item in findings] == [
        ("vpc_nat_egress_cost_review", "review")
    ]


def test_vpc_plan_rejects_broad_interface_endpoint_security_group_ingress():
    resources, configuration = vpc_endpoint_case()
    ingress = next(item for item in resources if item["type"] == "aws_vpc_security_group_ingress_rule")
    ingress["values"]["cidr_ipv4"] = "10.0.0.0/8"
    ingress["values"]["referenced_security_group_id"] = None
    ingress_config = next(
        item for item in configuration["configuration"]["root_module"]["resources"]
        if item["address"] == "aws_vpc_security_group_ingress_rule.endpoint_https"
    )
    ingress_config["expressions"]["referenced_security_group_id"] = {"constant_value": None}

    findings = vpc_findings(resources, configuration)

    assert "vpc_interface_endpoint_ingress_invalid" in {item.code for item in findings}


def test_vpc_plan_rejects_interface_ingress_from_unbound_security_group():
    resources, configuration = vpc_endpoint_case()
    ingress_config = next(
        item for item in configuration["configuration"]["root_module"]["resources"]
        if item["address"] == "aws_vpc_security_group_ingress_rule.endpoint_https"
    )
    ingress_config["expressions"]["referenced_security_group_id"]["references"] = [
        "aws_security_group.endpoint.id"
    ]

    findings = vpc_findings(resources, configuration)

    assert "vpc_interface_endpoint_ingress_invalid" in {item.code for item in findings}


def test_vpc_plan_rejects_unbound_security_group_rule_when_interface_endpoint_exists():
    resources, configuration = vpc_endpoint_case()
    egress = resource(
        "aws_vpc_security_group_egress_rule.unknown",
        "aws_vpc_security_group_egress_rule",
        {
            "security_group_id": None,
            "ip_protocol": "-1",
            "from_port": None,
            "to_port": None,
            "cidr_ipv4": "0.0.0.0/0",
            "cidr_ipv6": None,
            "prefix_list_id": None,
        },
    )
    resources.append(egress)
    configuration["configuration"]["root_module"]["resources"].append(
        {
            "address": "aws_vpc_security_group_egress_rule.unknown",
            "expressions": {"security_group_id": {"references": ["var.unknown_group_id"]}},
        }
    )

    findings = vpc_findings(resources, configuration)

    assert "vpc_interface_endpoint_rule_binding_unknown" in {item.code for item in findings}


@pytest.mark.parametrize(
    ("service", "mutation", "finding"),
    [
        ("ec2", lambda endpoint, _: endpoint["values"].update(service_name=f"com.amazonaws.{REGION}.ec2"), "vpc_interface_endpoint_unsupported"),
        ("ecr.api", lambda endpoint, _: endpoint["values"].update(service_name="com.amazonaws.eu-west-1.ecr.api"), "vpc_interface_endpoint_unsupported"),
        ("ecr.api", lambda endpoint, config: endpoint["values"].update(private_dns_enabled=False), "vpc_interface_endpoint_configuration_invalid"),
        ("ecr.api", lambda endpoint, config: endpoint["values"].update(ip_address_type="dualstack"), "vpc_interface_endpoint_configuration_invalid"),
        ("ecr.api", lambda endpoint, config: config["configuration"]["root_module"]["resources"][-1]["expressions"]["subnet_ids"].update(references=["aws_subnet.public"]), "vpc_interface_endpoint_subnet_binding_invalid"),
    ],
)
def test_vpc_plan_rejects_unsupported_or_unsafe_interface_endpoint(service, mutation, finding):
    resources, configuration = vpc_endpoint_case(service=service)
    endpoint = next(item for item in resources if item["type"] == "aws_vpc_endpoint")
    mutation(endpoint, configuration)

    findings = vpc_findings(resources, configuration)

    assert finding in {item.code for item in findings}


@pytest.mark.parametrize("service", ["s3", "dynamodb"])
def test_vpc_plan_accepts_supported_gateway_endpoint_on_private_route_table(service):
    resources, configuration = vpc_endpoint_case("Gateway", service)

    findings = vpc_findings(resources, configuration)

    assert [(item.code, item.severity) for item in findings] == [
        ("vpc_nat_egress_cost_review", "review")
    ]


def test_vpc_plan_rejects_gateway_endpoint_on_public_route_table():
    resources, configuration = vpc_endpoint_case("Gateway", "dynamodb")
    endpoint_config = configuration["configuration"]["root_module"]["resources"][-1]
    endpoint_config["expressions"]["route_table_ids"]["references"] = ["aws_route_table.public.id"]

    findings = vpc_findings(resources, configuration)

    assert "vpc_gateway_endpoint_route_table_binding_invalid" in {item.code for item in findings}


def test_vpc_plan_rejects_ipv6_route():
    resources, configuration = vpc_topology_plan()
    route_table = next(
        item
        for item in resources
        if item["type"] == "aws_route_table" and item["address"].endswith("public")
    )
    route_table["values"]["route"][0]["ipv6_cidr_block"] = "::/0"

    findings = vpc_findings(resources, configuration)

    assert "vpc_route_shape_unsupported" in {item.code for item in findings}


def plan(resources=None, changes=None, **overrides):
    resources = resources or [
        resource(
            "aws_s3_bucket.bucket",
            "aws_s3_bucket",
            {"bucket": "private-plan-bucket", "arn": "arn:aws:s3:::private-plan-bucket"},
        ),
        resource(
            "aws_s3_bucket_public_access_block.public_access",
            "aws_s3_bucket_public_access_block",
            {
                "bucket": "private-plan-bucket",
                "block_public_acls": True,
                "block_public_policy": True,
                "ignore_public_acls": True,
                "restrict_public_buckets": True,
            },
        ),
        resource(
            "aws_s3_bucket_policy.transport_policy",
            "aws_s3_bucket_policy",
            {
                "bucket": "private-plan-bucket",
                "policy": s3_secure_transport_policy("private-plan-bucket"),
            },
        ),
        resource(
            "aws_s3_bucket_server_side_encryption_configuration.encryption",
            "aws_s3_bucket_server_side_encryption_configuration",
            {
                "bucket": "private-plan-bucket",
                "rule": s3_default_encryption(),
            },
        ),
        resource(
            "aws_s3_bucket_ownership_controls.ownership",
            "aws_s3_bucket_ownership_controls",
            {
                "bucket": "private-plan-bucket",
                "rule": s3_ownership_control(),
            },
        ),
        resource("terraform_data.account_guard", "terraform_data", {"input": None}),
    ]
    changes = changes or [
        change("aws_s3_bucket.bucket", "aws_s3_bucket"),
        change("aws_s3_bucket_public_access_block.public_access", "aws_s3_bucket_public_access_block"),
        change("aws_s3_bucket_policy.transport_policy", "aws_s3_bucket_policy"),
        change(
            "aws_s3_bucket_server_side_encryption_configuration.encryption",
            "aws_s3_bucket_server_side_encryption_configuration",
        ),
        change("aws_s3_bucket_ownership_controls.ownership", "aws_s3_bucket_ownership_controls"),
        change("terraform_data.account_guard", "terraform_data"),
    ]
    document = {
        "format_version": "1.2",
        "applyable": True,
        "errored": False,
        "complete": True,
        "configuration": {
            "provider_config": {"aws": {"expressions": {"region": {"constant_value": REGION}}}}
        },
        "planned_values": {"root_module": {"resources": resources}},
        "resource_changes": changes,
    }
    document.update(overrides)
    return document


def evaluate(document=None, proposal_value=None):
    return evaluate_generated_plan_policy(
        document or plan(),
        proposal_value or proposal(),
        expected_account_id=ACCOUNT,
        expected_region=REGION,
        ownership_scope=ownership_scope(),
        trusted_configuration={
            "data": {"aws_caller_identity": {"trusted": {}}},
            "resource": {
                "terraform_data": {
                    "account_guard": {
                        "lifecycle": {
                            "precondition": {
                                "condition": '${data.aws_caller_identity.trusted.account_id == "'
                                + ACCOUNT
                                + '"}'
                            }
                        }
                    }
                }
            },
        },
    )


def plan_with_s3_transport_policy(policy):
    document = plan()
    policy_resource = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item.get("address") == "aws_s3_bucket_policy.transport_policy"
    )
    policy_resource["values"]["policy"] = policy
    proposal_resources = [
        item.model_dump(mode="json") for item in proposal().resources
    ]
    proposal_policy = next(
        item for item in proposal_resources if item["resource_id"] == "secure-transport-policy"
    )
    proposal_policy["arguments"]["policy"] = policy
    return document, proposal(proposal_resources)


def plan_with_s3_default_encryption(rule, *, configured_bucket="private-plan-bucket"):
    document = plan()
    encryption_resource = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item.get("type") == "aws_s3_bucket_server_side_encryption_configuration"
    )
    encryption_resource["values"]["bucket"] = configured_bucket
    encryption_resource["values"]["rule"] = rule
    proposal_resources = [
        item.model_dump(mode="json") for item in proposal().resources
    ]
    proposal_encryption = next(
        item for item in proposal_resources if item["resource_id"] == "bucket-encryption"
    )
    proposal_encryption["arguments"]["bucket"] = configured_bucket
    proposal_encryption["arguments"]["rule"] = rule
    return document, proposal(proposal_resources)


def plan_with_s3_ownership_control(rule, *, configured_bucket="private-plan-bucket"):
    document = plan()
    control_resource = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item.get("type") == "aws_s3_bucket_ownership_controls"
    )
    control_resource["values"]["bucket"] = configured_bucket
    control_resource["values"]["rule"] = rule
    proposal_resources = [
        item.model_dump(mode="json") for item in proposal().resources
    ]
    proposal_control = next(
        item for item in proposal_resources if item["resource_id"] == "bucket-ownership"
    )
    proposal_control["arguments"]["bucket"] = configured_bucket
    proposal_control["arguments"]["rule"] = rule
    return document, proposal(proposal_resources)


def add_policy_resource(document, kind, name, arguments, *, after_unknown=None):
    address = f"{kind}.{name}"
    document["planned_values"]["root_module"]["resources"].append(
        resource(address, kind, arguments)
    )
    unknown = after_unknown if after_unknown is not None else {}
    document["resource_changes"].append(
        change(address, kind, after_unknown=unknown)
    )
    resources = [item.model_dump(mode="json") for item in proposal().resources]

    resources.append(
        {
            "resource_id": name.replace("_", "-"),
            "resource_type": kind,
            "name": name,
            "arguments": arguments,
            "rationale": "Apply the requested compute configuration with bounded metadata access.",
        }
    )
    return proposal(resources)


def add_network_resource(document, kind, name, arguments, *, after_unknown=None):
    address = f"{kind}.{name}"
    document["planned_values"]["root_module"]["resources"].append(
        resource(address, kind, arguments)
    )
    changes = {}
    if after_unknown is not None:
        changes["after_unknown"] = after_unknown
    document["resource_changes"].append(change(address, kind, **changes))
    proposal_resources = [item.model_dump(mode="json") for item in proposal().resources]
    proposal_resources.append(
        {
            "resource_id": name.replace("_", "-"),
            "resource_type": kind,
            "name": name,
            "arguments": arguments,
            "rationale": "Apply a bounded network access rule for the application.",
        }
    )
    return proposal(proposal_resources)


def dynamodb_case(point_in_time_recovery=_OMIT, *, backup_required=False, after_unknown=None):
    table_values = {
        "name": "app-records",
        "hash_key": "id",
        "billing_mode": "PAY_PER_REQUEST",
        "server_side_encryption": {"enabled": True},
        "deletion_protection_enabled": True,
    }
    if point_in_time_recovery is not _OMIT:
        table_values["point_in_time_recovery"] = point_in_time_recovery
    table_address = "aws_dynamodb_table.records"
    document = plan()
    document["planned_values"]["root_module"]["resources"] = [
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["type"] == "terraform_data"
    ]
    document["resource_changes"] = [
        item for item in document["resource_changes"] if item["type"] == "terraform_data"
    ]
    document["planned_values"]["root_module"]["resources"].append(
        resource(table_address, "aws_dynamodb_table", table_values)
    )
    metadata = {"after_unknown": after_unknown or {}}
    document["resource_changes"].append(
        change(table_address, "aws_dynamodb_table", **metadata)
    )
    proposal_value = proposal(
        [
            {
                "resource_id": "records",
                "resource_type": "aws_dynamodb_table",
                "name": "records",
                "arguments": {"name": "app-records"},
                "rationale": "Store application records.",
            }
        ],
        backup_required=backup_required,
    )
    return document, proposal_value


def kinesis_case(*, values=None, after_unknown=None):
    stream_values = {
        "name": "app-events",
        "shard_count": 1,
        "retention_period": 24,
        "encryption_type": "KMS",
        "kms_key_id": "alias/aws/kinesis",
        "stream_mode_details": {"stream_mode": "PROVISIONED"},
    }
    stream_values.update(values or {})
    address = "aws_kinesis_stream.events"
    document = plan()
    document["planned_values"]["root_module"]["resources"] = [
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["type"] == "terraform_data"
    ]
    document["resource_changes"] = [
        item for item in document["resource_changes"] if item["type"] == "terraform_data"
    ]
    document["planned_values"]["root_module"]["resources"].append(
        resource(address, "aws_kinesis_stream", stream_values)
    )
    document["resource_changes"].append(
        change(address, "aws_kinesis_stream", after_unknown=after_unknown or {})
    )
    proposal_value = proposal(
        [
            {
                "resource_id": "events",
                "resource_type": "aws_kinesis_stream",
                "name": "events",
                "arguments": {"name": "app-events", "shard_count": 1},
                "rationale": "Accept bounded event records for asynchronous processing.",
            }
        ]
    )
    return document, proposal_value


def batch_fargate_case(
    *,
    compute_values=None,
    queue_values=None,
    job_values=None,
    queue_references=None,
    unknowns=None,
):
    compute_address = "aws_batch_compute_environment.jobs"
    queue_address = "aws_batch_job_queue.jobs"
    job_address = "aws_batch_job_definition.jobs"
    compute_arn = f"arn:aws:batch:{REGION}:{ACCOUNT}:compute-environment/jobs"
    role_arn = f"arn:aws:iam::{ACCOUNT}:role/batch-execution"
    compute = {
        "arn": compute_arn,
        "type": "MANAGED",
        "state": "ENABLED",
        "service_role": f"arn:aws:iam::{ACCOUNT}:role/AWSServiceRoleForBatch",
        "compute_resources": [
            {
                "type": "FARGATE",
                "max_vcpus": 6,
                "subnets": ["subnet-private"],
                "security_group_ids": ["sg-batch"],
            }
        ],
    }
    compute.update(compute_values or {})
    queue = {
        "state": "ENABLED",
        "priority": 1,
        "compute_environment_order": [
            {"order": 1, "compute_environment": compute_arn}
        ],
    }
    queue.update(queue_values or {})
    properties = {
        "image": "public.ecr.aws/library/busybox@sha256:" + "a" * 64,
        "executionRoleArn": role_arn,
        "networkConfiguration": {"assignPublicIp": "DISABLED"},
        "resourceRequirements": [
            {"type": "VCPU", "value": "0.25"},
            {"type": "MEMORY", "value": "512"},
        ],
    }
    job = {
        "type": "container",
        "platform_capabilities": ["FARGATE"],
        "container_properties": json.dumps(properties),
        "retry_strategy": [{"attempts": 2}],
        "timeout": [{"attempt_duration_seconds": 600}],
    }
    job.update(job_values or {})

    document = plan()
    guard = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["type"] == "terraform_data"
    )
    resources = [
        guard,
        resource(compute_address, "aws_batch_compute_environment", compute),
        resource(queue_address, "aws_batch_job_queue", queue),
        resource(job_address, "aws_batch_job_definition", job),
    ]
    document["planned_values"]["root_module"]["resources"] = resources
    unknowns = unknowns or {}
    document["resource_changes"] = [
        change("terraform_data.account_guard", "terraform_data"),
        change(
            compute_address,
            "aws_batch_compute_environment",
            after_unknown=unknowns.get("aws_batch_compute_environment", {}),
        ),
        change(
            queue_address,
            "aws_batch_job_queue",
            after_unknown=unknowns.get("aws_batch_job_queue", {}),
        ),
        change(
            job_address,
            "aws_batch_job_definition",
            after_unknown=unknowns.get("aws_batch_job_definition", {}),
        ),
    ]
    references = queue_references if queue_references is not None else [f"{compute_address}.arn"]
    document["configuration"]["root_module"] = {
        "resources": [
            {
                "address": queue_address,
                "expressions": {
                    "compute_environment_order": [
                        {"compute_environment": {"references": references}}
                    ]
                },
            }
        ]
    }
    proposal_value = proposal(
        [
            {
                "resource_id": "batch-compute",
                "resource_type": "aws_batch_compute_environment",
                "name": "jobs",
                "arguments": {},
                "rationale": "Run bounded asynchronous Fargate work.",
            },
            {
                "resource_id": "batch-queue",
                "resource_type": "aws_batch_job_queue",
                "name": "jobs",
                "arguments": {},
                "rationale": "Route jobs to the same-plan Fargate capacity.",
            },
            {
                "resource_id": "batch-job",
                "resource_type": "aws_batch_job_definition",
                "name": "jobs",
                "arguments": {},
                "rationale": "Run one digest-pinned bounded container job.",
            },
        ]
    )
    return document, proposal_value


def efs_case(*, values=None, after_unknown=None, ingress_values=None, ingress_unknown=None):
    file_system_values = {
        "encrypted": True,
        "performance_mode": "generalPurpose",
        "throughput_mode": "bursting",
    }
    file_system_values.update(values or {})
    nfs_values = {
        "security_group_id": "sg-efs",
        "referenced_security_group_id": "sg-application",
        "ip_protocol": "tcp",
        "from_port": 2049,
        "to_port": 2049,
        "cidr_ipv4": None,
        "cidr_ipv6": None,
        "prefix_list_id": None,
    }
    nfs_values.update(ingress_values or {})
    security_group_address = "aws_security_group.efs"
    document = plan()
    document["planned_values"]["root_module"]["resources"] = [
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["type"] == "terraform_data"
    ]
    document["resource_changes"] = [
        item for item in document["resource_changes"] if item["type"] == "terraform_data"
    ]
    file_system_address = "aws_efs_file_system.shared"
    mount_target_address = "aws_efs_mount_target.target"
    nfs_address = "aws_vpc_security_group_ingress_rule.nfs"
    document["planned_values"]["root_module"]["resources"].extend(
        [
            resource(file_system_address, "aws_efs_file_system", file_system_values),
            resource(security_group_address, "aws_security_group", {"ingress": []}),
            resource(
                mount_target_address,
                "aws_efs_mount_target",
                {
                    "file_system_id": "fs-efs",
                    "subnet_id": "subnet-efs",
                    "security_groups": ["sg-efs"],
                },
            ),
            resource(nfs_address, "aws_vpc_security_group_ingress_rule", nfs_values),
        ]
    )
    document["resource_changes"].extend(
        [
            change(file_system_address, "aws_efs_file_system", after_unknown=after_unknown or {}),
            change(security_group_address, "aws_security_group"),
            change(mount_target_address, "aws_efs_mount_target"),
            change(
                nfs_address,
                "aws_vpc_security_group_ingress_rule",
                after_unknown=ingress_unknown or {},
            ),
        ]
    )
    document["configuration"] = {
        "provider_config": {"aws": {"expressions": {"region": {"constant_value": REGION}}}},
        "root_module": {
            "resources": [
                {
                    "address": mount_target_address,
                    "expressions": {
                        "file_system_id": {
                            "references": [f"{file_system_address}.id"]
                        },
                        "security_groups": {
                            "references": [f"{security_group_address}.id"]
                        },
                    },
                },
                {
                    "address": nfs_address,
                    "expressions": {
                        "security_group_id": {
                            "references": [f"{security_group_address}.id"]
                        }
                    },
                },
            ]
        },
    }
    proposal_value = proposal(
        [
            {
                "resource_id": "shared",
                "resource_type": "aws_efs_file_system",
                "name": "shared",
                "arguments": {},
                "rationale": "Store shared application files encrypted at rest.",
            },
            {
                "resource_id": "efs-security-group",
                "resource_type": "aws_security_group",
                "name": "efs",
                "arguments": {},
                "rationale": "Attach private NFS ingress to the EFS mount target.",
            },
            {
                "resource_id": "mount-target",
                "resource_type": "aws_efs_mount_target",
                "name": "target",
                "arguments": {},
                "rationale": "Provide private network access to the EFS file system.",
            },
            {
                "resource_id": "nfs",
                "resource_type": "aws_vpc_security_group_ingress_rule",
                "name": "nfs",
                "arguments": {"from_port": 2049, "to_port": 2049, "ip_protocol": "tcp"},
                "rationale": "Allow NFS only from the application security group.",
            },
        ]
    )
    return document, proposal_value


def redis_case(
    *,
    values=None,
    after_unknown=None,
    ingress_values=None,
    ingress_unknown=None,
    auth_token_sensitive=True,
):
    replication_group_values = {
        "replication_group_id": "app-cache",
        "description": "Application cache",
        "engine": "redis",
        "engine_version": "7.1",
        "node_type": "cache.t4g.micro",
        "num_cache_clusters": 1,
        "port": 6379,
        "auth_token": "RedisToken123456789!",
        "auth_token_update_strategy": "SET",
        "subnet_group_name": "app-cache",
        "security_group_ids": None,
        "at_rest_encryption_enabled": True,
        "transit_encryption_enabled": True,
        "transit_encryption_mode": "required",
        "automatic_failover_enabled": False,
        "multi_az_enabled": False,
    }
    replication_group_values.update(values or {})
    ingress = {
        "security_group_id": "sg-redis",
        "referenced_security_group_id": "sg-application",
        "from_port": 6379,
        "to_port": 6379,
        "ip_protocol": "tcp",
        "cidr_ipv4": None,
        "cidr_ipv6": None,
        "prefix_list_id": None,
    }
    ingress.update(ingress_values or {})
    document = plan()
    document["planned_values"]["root_module"]["resources"] = [
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["type"] == "terraform_data"
    ]
    document["resource_changes"] = [
        item for item in document["resource_changes"] if item["type"] == "terraform_data"
    ]
    replication_group_address = "aws_elasticache_replication_group.cache"
    subnet_group_address = "aws_elasticache_subnet_group.cache"
    security_group_address = "aws_security_group.cache"
    ingress_address = "aws_vpc_security_group_ingress_rule.redis"
    document["planned_values"]["root_module"]["resources"].extend(
        [
            resource(
                replication_group_address,
                "aws_elasticache_replication_group",
                replication_group_values,
            ),
            resource(
                subnet_group_address,
                "aws_elasticache_subnet_group",
                {"name": "app-cache", "subnet_ids": ["subnet-a", "subnet-b"]},
            ),
            resource(
                security_group_address,
                "aws_security_group",
                {"name": "app-cache-redis", "vpc_id": "vpc-123", "ingress": [], "egress": []},
            ),
            resource(ingress_address, "aws_vpc_security_group_ingress_rule", ingress),
        ]
    )
    document["resource_changes"].extend(
        [
            change(
                replication_group_address,
                "aws_elasticache_replication_group",
                after_unknown=after_unknown or {},
                after_sensitive={"auth_token": True} if auth_token_sensitive else {},
            ),
            change(subnet_group_address, "aws_elasticache_subnet_group"),
            change(security_group_address, "aws_security_group"),
            change(
                ingress_address,
                "aws_vpc_security_group_ingress_rule",
                after_unknown=ingress_unknown or {},
            ),
        ]
    )
    document["configuration"]["root_module"] = {
        "resources": [
            {
                "address": replication_group_address,
                "expressions": {
                    "subnet_group_name": {"references": [f"{subnet_group_address}.name"]},
                    "security_group_ids": {"references": [f"{security_group_address}.id"]},
                    "auth_token": {"references": ["var.auth_token"]},
                },
            },
            {
                "address": ingress_address,
                "expressions": {
                    "security_group_id": {"references": [f"{security_group_address}.id"]},
                    "referenced_security_group_id": {
                        "references": ["var.application_security_group_ids[0]"]
                    },
                },
            },
        ]
    }
    proposal_value = proposal(
        [
            {
                "resource_id": "cache",
                "resource_type": "aws_elasticache_replication_group",
                "name": "cache",
                "arguments": {"engine": "redis", "port": 6379},
                "rationale": "Provide an encrypted, authenticated application cache.",
            },
            {
                "resource_id": "cache-subnets",
                "resource_type": "aws_elasticache_subnet_group",
                "name": "cache",
                "arguments": {"name": "app-cache"},
                "rationale": "Place the cache in application subnets.",
            },
            {
                "resource_id": "cache-security-group",
                "resource_type": "aws_security_group",
                "name": "cache",
                "arguments": {"name": "app-cache-redis"},
                "rationale": "Restrict the cache to approved application sources.",
            },
            {
                "resource_id": "redis-ingress",
                "resource_type": "aws_vpc_security_group_ingress_rule",
                "name": "redis",
                "arguments": {"from_port": 6379, "to_port": 6379, "ip_protocol": "tcp"},
                "rationale": "Allow Redis only from an application security group.",
            },
        ]
    )
    return document, proposal_value


def add_sqs_queue_policy(document, policy, **change_metadata):
    address = "aws_sqs_queue_policy.queue_access"
    document["planned_values"]["root_module"]["resources"].append(
        resource(address, "aws_sqs_queue_policy", {"policy": policy})
    )
    document["resource_changes"].append(
        change(address, "aws_sqs_queue_policy", **change_metadata)
    )
    return document


def sqs_queue_case(sqs_managed_sse_enabled, *, after_unknown=None):
    document = plan()
    address = "aws_sqs_queue.queue"
    queue_arn = f"arn:aws:sqs:{REGION}:{ACCOUNT}:async-work"
    dlq_arn = f"arn:aws:sqs:{REGION}:{ACCOUNT}:async-work-dlq"
    values = {
        "name": "async-work",
        "sqs_managed_sse_enabled": sqs_managed_sse_enabled,
        "visibility_timeout_seconds": 360,
        "message_retention_seconds": 345600,
        "redrive_policy": json.dumps(
            {"deadLetterTargetArn": dlq_arn, "maxReceiveCount": 5}
        ),
    }
    document["planned_values"]["root_module"]["resources"].append(
        resource(address, "aws_sqs_queue", values)
    )
    document["resource_changes"].append(
        change(address, "aws_sqs_queue", after_unknown=after_unknown or {})
    )
    dlq_address = "aws_sqs_queue.dead_letter"
    dlq_values = {
        "name": "async-work-dlq",
        "sqs_managed_sse_enabled": True,
        "visibility_timeout_seconds": 30,
        "message_retention_seconds": 1209600,
        "redrive_allow_policy": json.dumps(
            {"redrivePermission": "byQueue", "sourceQueueArns": [queue_arn]}
        ),
    }
    document["planned_values"]["root_module"]["resources"].append(
        resource(dlq_address, "aws_sqs_queue", dlq_values)
    )
    document["resource_changes"].append(change(dlq_address, "aws_sqs_queue"))
    resources = [item.model_dump(mode="json") for item in proposal().resources]
    resources.extend(
        [
            {
                "resource_id": "queue",
                "resource_type": "aws_sqs_queue",
                "name": "queue",
                "arguments": {
                    "name": "async-work",
                    "sqs_managed_sse_enabled": sqs_managed_sse_enabled,
                },
                "rationale": "Use an encrypted queue with bounded retries.",
            },
            {
                "resource_id": "dead-letter",
                "resource_type": "aws_sqs_queue",
                "name": "dead_letter",
                "arguments": {
                    "name": "async-work-dlq",
                    "sqs_managed_sse_enabled": True,
                },
                "rationale": "Keep failed queue messages in a scoped dead-letter queue.",
            },
        ]
    )
    return document, proposal(resources)


def ecr_repository_case(*, values=None, after_unknown=None):
    address = "aws_ecr_repository.repository"
    repository_values = {
        "name": "davdeploy-test-images",
        "image_tag_mutability": "IMMUTABLE",
        "image_scanning_configuration": [{"scan_on_push": True}],
        "encryption_configuration": [{"encryption_type": "AES256"}],
        "force_delete": False,
    }
    repository_values.update(values or {})
    document = plan(
        resources=[
            resource(address, "aws_ecr_repository", repository_values),
            resource("terraform_data.account_guard", "terraform_data", {"input": None}),
        ],
        changes=[
            change(address, "aws_ecr_repository", after_unknown=after_unknown or {}),
            change("terraform_data.account_guard", "terraform_data"),
        ],
    )
    proposal_value = proposal(
        [
            {
                "resource_id": "repository",
                "resource_type": "aws_ecr_repository",
                "name": "repository",
                "arguments": repository_values,
                "rationale": "Store versioned application images in an encrypted private registry.",
            }
        ]
    )
    return document, proposal_value


def lambda_function_case(*, values=None, after_unknown=None, role_in_plan=False, role_trust=None):
    address = "aws_lambda_function.function"
    role_arn = (values or {}).get(
        "role", "arn:aws:iam::654654474502:role/sample-function"
    )
    function_values = lambda_function_values(**(values or {}))
    function_resource = resource(address, "aws_lambda_function", function_values)
    resources = [function_resource, resource("terraform_data.account_guard", "terraform_data", {"input": None})]
    changes = [
        change(
            address,
            "aws_lambda_function",
            after=function_resource["values"],
            after_unknown=after_unknown or {},
        ),
        change("terraform_data.account_guard", "terraform_data"),
    ]
    proposal_resources = [
        {
            "resource_id": "function",
            "resource_type": "aws_lambda_function",
            "name": "function",
            "arguments": {"function_name": function_values["function_name"]},
            "rationale": "Run the bounded ZIP application function.",
        }
    ]
    if role_in_plan:
        trust = role_trust or {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Principal": {"Service": "lambda.amazonaws.com"},
                    "Action": "sts:AssumeRole",
                }
            ],
        }
        role_address = "aws_iam_role.lambda_execution"
        role_values = {
            "name": "sample-function",
            "arn": role_arn,
            "assume_role_policy": json.dumps(trust),
        }
        role_resource = resource(role_address, "aws_iam_role", role_values)
        resources.append(role_resource)
        changes.append(change(role_address, "aws_iam_role", after=role_resource["values"]))
        proposal_resources.append(
            {
                "resource_id": "lambda-role",
                "resource_type": "aws_iam_role",
                "name": "lambda_execution",
                "arguments": {"name": "sample-function"},
                "rationale": "Give the function a dedicated Lambda execution role.",
            }
        )
    document = plan(resources=resources, changes=changes)
    return document, proposal(proposal_resources)


def test_lambda_function_accepts_bounded_zip_shape_and_reviews_external_role():
    document, proposal_value = lambda_function_case()

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.REVIEW_REQUIRED
    assert not any(item.severity == "deny" and item.code.startswith("lambda_") for item in result.findings)
    assert "lambda_execution_role_permissions_unverified" in {item.code for item in result.findings}


@pytest.mark.parametrize(
    ("values", "finding"),
    [
        ({"runtime": "python3.10"}, "lambda_runtime_unsupported"),
        ({"runtime": {"invalid": "shape"}}, "lambda_runtime_unsupported"),
        ({"package_type": "Image", "image_uri": "example.invalid/image"}, "lambda_package_type_unsupported"),
        ({"source_code_hash": "not-a-sha256"}, "lambda_source_hash_invalid"),
        ({"role": "arn:aws:iam::111122223333:role/external"}, "lambda_execution_role_scope_invalid"),
        ({"architectures": ["riscv64"]}, "lambda_architecture_unsupported"),
        ({"architectures": [{"invalid": "shape"}]}, "lambda_architecture_unsupported"),
        ({"memory_size": 10_241}, "lambda_memory_out_of_bounds"),
        ({"timeout": 901}, "lambda_timeout_out_of_bounds"),
        ({"ephemeral_storage": [{"size": 1024}]}, "lambda_ephemeral_storage_unsupported"),
        ({"vpc_config": [{"subnet_ids": ["subnet-1"], "security_group_ids": ["sg-1"]}]}, "lambda_vpc_attachment_unsupported"),
        ({"layers": ["arn:aws:lambda:us-east-1:654654474502:layer:unverified:1"]}, "lambda_layers_unsupported"),
        ({"reserved_concurrent_executions": 5}, "lambda_reserved_concurrency_unsupported"),
        ({"tracing_config": [{"mode": "Active"}]}, "lambda_tracing_unsupported"),
        ({"dead_letter_config": [{"target_arn": "arn:aws:sqs:us-east-1:654654474502:dlq"}]}, "lambda_dead_letter_config_unsupported"),
        ({"file_system_config": [{"arn": "arn:aws:elasticfilesystem:us-east-1:654654474502:access-point/fsap-1"}]}, "lambda_file_system_config_unsupported"),
        ({"code_signing_config_arn": "arn:aws:lambda:us-east-1:654654474502:code-signing-config:csc-1"}, "lambda_code_signing_unsupported"),
    ],
)
def test_lambda_function_denies_unpriced_or_unsupported_shapes(values, finding):
    document, proposal_value = lambda_function_case(values=values)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert finding in {item.code for item in result.findings}


@pytest.mark.parametrize(
    "path", ["runtime", "role", "source_code_hash", "timeout", "kms_key_arn"]
)
def test_lambda_function_denies_unknown_safety_critical_settings(path):
    document, proposal_value = lambda_function_case(after_unknown={path: True})

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in {item.code for item in result.findings}


def test_ordinary_inline_role_policy_may_use_provider_generated_name():
    findings = []
    _check_policy_critical_unknowns(
        {
            "resource_changes": [
                {
                    "type": "aws_iam_role_policy",
                    "address": "aws_iam_role_policy.application",
                    "change": {
                        "after_unknown": {"name": True, "role": False, "policy": False}
                    },
                }
            ]
        },
        findings,
        proposal(),
    )

    assert "policy_critical_value_unknown" not in {item.code for item in findings}


@pytest.mark.parametrize("environment_key", ["DB_PASSWORD", "API_KEY", "CLIENT_SECRET", "AUTH_TOKEN"])
def test_lambda_environment_rejects_secret_like_names_without_echoing_values(environment_key):
    secret_marker = "must-not-appear-in-policy-output"
    document, proposal_value = lambda_function_case(
        values={"environment": [{"variables": {environment_key: secret_marker}}]}
    )

    result = evaluate(document, proposal_value)
    rendered = json.dumps([item.__dict__ for item in result.findings])

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "lambda_environment_secret_key_denied" in {item.code for item in result.findings}
    assert secret_marker not in rendered


def test_lambda_environment_accepts_scoped_managed_secret_arn():
    secret_arn = (
        "arn:aws:secretsmanager:us-east-1:654654474502:secret:rds-managed-AbCdEf"
    )
    document, proposal_value = lambda_function_case(
        values={"environment": [{"variables": {"DATABASE_SECRET_ARN": secret_arn}}]}
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.REVIEW_REQUIRED
    assert "lambda_environment_secret_key_denied" not in {
        item.code for item in result.findings
    }


@pytest.mark.parametrize(
    "secret_arn",
    [
        "plain-text-secret",
        "arn:aws:secretsmanager:us-east-1:111122223333:secret:outside-account",
        "arn:aws:secretsmanager:eu-west-1:654654474502:secret:outside-region",
    ],
)
def test_lambda_environment_denies_unscoped_secret_arn_references(secret_arn):
    document, proposal_value = lambda_function_case(
        values={"environment": [{"variables": {"DATABASE_SECRET_ARN": secret_arn}}]}
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "lambda_environment_secret_key_denied" in {
        item.code for item in result.findings
    }


def test_lambda_environment_rejects_values_over_aws_aggregate_size_limit():
    document, proposal_value = lambda_function_case(
        values={"environment": [{"variables": {"VALUE": "x" * 4092}}]}
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "lambda_environment_too_large" in {item.code for item in result.findings}


def test_lambda_same_plan_execution_role_requires_exact_lambda_service_trust():
    document, proposal_value = lambda_function_case(role_in_plan=True)
    result = evaluate(document, proposal_value)
    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert "lambda_execution_role_permissions_unverified" not in {item.code for item in result.findings}

    invalid_trust = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"Service": "states.amazonaws.com"},
                "Action": "sts:AssumeRole",
            }
        ],
    }
    document, proposal_value = lambda_function_case(role_in_plan=True, role_trust=invalid_trust)
    result = evaluate(document, proposal_value)
    assert result.verdict == PlanPolicyVerdict.DENY
    assert "lambda_execution_role_trust_invalid" in {item.code for item in result.findings}

    mixed_principal = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {
                    "Service": "lambda.amazonaws.com",
                    "AWS": "arn:aws:iam::654654474502:root",
                },
                "Action": "sts:AssumeRole",
            }
        ],
    }
    document, proposal_value = lambda_function_case(
        role_in_plan=True, role_trust=mixed_principal
    )
    result = evaluate(document, proposal_value)
    assert result.verdict == PlanPolicyVerdict.DENY
    assert "lambda_execution_role_trust_invalid" in {item.code for item in result.findings}


def kms_key_case(*, values=None, after_unknown=None):
    address = "aws_kms_key.this"
    key_values = {
        "description": "DavDeploy managed key: test",
        "customer_master_key_spec": "SYMMETRIC_DEFAULT",
        "key_usage": "ENCRYPT_DECRYPT",
        "deletion_window_in_days": 30,
        "enable_key_rotation": True,
        "multi_region": False,
        "tags": {"Product": "davdeploy"},
    }
    key_values.update(values or {})
    document = plan(
        resources=[
            resource(address, "aws_kms_key", key_values),
            resource("terraform_data.account_guard", "terraform_data", {"input": None}),
        ],
        changes=[
            change(address, "aws_kms_key", after_unknown=after_unknown or {}),
            change("terraform_data.account_guard", "terraform_data"),
        ],
    )
    proposal_value = proposal(
        [
            {
                "resource_id": "key",
                "resource_type": "aws_kms_key",
                "name": "this",
                "arguments": key_values,
                "rationale": "Use a rotating symmetric key with a bounded deletion wait.",
            }
        ]
    )
    return document, proposal_value


def ssm_parameter_case(*, values=None, after_unknown=None):
    address = "aws_ssm_parameter.this"
    parameter_values = {
        "name": "/davdeploy/test/setting",
        "type": "SecureString",
        "tier": "Standard",
        "key_id": None,
        "value": "synthetic-test-value",
        "tags": {"Product": "davdeploy"},
    }
    parameter_values.update(values or {})
    document = plan(
        resources=[
            resource(address, "aws_ssm_parameter", parameter_values),
            resource("terraform_data.account_guard", "terraform_data", {"input": None}),
        ],
        changes=[
            change(address, "aws_ssm_parameter", after_unknown=after_unknown or {}),
            change("terraform_data.account_guard", "terraform_data"),
        ],
    )
    proposal_value = proposal(
        [
            {
                "resource_id": "parameter",
                "resource_type": "aws_ssm_parameter",
                "name": "this",
                "arguments": parameter_values,
                "rationale": "Store an encrypted Standard-tier configuration value.",
            }
        ]
    )
    return document, proposal_value


def opensearch_domain_case(*, values=None, after_unknown=None):
    address = "aws_opensearch_domain.this"
    domain_values = {
        "domain_name": "davdeploy-search-test",
        "engine_version": "OpenSearch_2.11",
        "cluster_config": [
            {
                "instance_type": "t3.small.search",
                "instance_count": 1,
                "zone_awareness_enabled": False,
            }
        ],
        "ebs_options": [
            {"ebs_enabled": True, "volume_type": "gp3", "volume_size": 10}
        ],
        "vpc_options": [
            {"subnet_ids": ["subnet-private"], "security_group_ids": ["sg-search"]}
        ],
        "encrypt_at_rest": [{"enabled": True}],
        "node_to_node_encryption": [{"enabled": True}],
        "domain_endpoint_options": [
            {
                "enforce_https": True,
                "tls_security_policy": "Policy-Min-TLS-1-2-2019-07",
            }
        ],
        "tags": {"Product": "davdeploy"},
    }
    domain_values.update(values or {})
    document = plan(
        resources=[
            resource(address, "aws_opensearch_domain", domain_values),
            resource("terraform_data.account_guard", "terraform_data", {"input": None}),
        ],
        changes=[
            change(address, "aws_opensearch_domain", after_unknown=after_unknown or {}),
            change("terraform_data.account_guard", "terraform_data"),
        ],
    )
    proposal_value = proposal(
        [
            {
                "resource_id": "search",
                "resource_type": "aws_opensearch_domain",
                "name": "this",
                "arguments": domain_values,
                "rationale": "Use a bounded private encrypted search domain.",
            }
        ]
    )
    return document, proposal_value


def acm_certificate_case(*, values=None, after_unknown=None):
    address = "aws_acm_certificate.this"
    certificate_values = {
        "domain_name": "example.test",
        "validation_method": "DNS",
        "key_algorithm": "RSA_2048",
        "options": [{"export": "DISABLED"}],
        "tags": {"Product": "davdeploy"},
    }
    certificate_values.update(values or {})
    document = plan(
        resources=[
            resource(address, "aws_acm_certificate", certificate_values),
            resource("terraform_data.account_guard", "terraform_data", {"input": None}),
        ],
        changes=[
            change(address, "aws_acm_certificate", after_unknown=after_unknown or {}),
            change("terraform_data.account_guard", "terraform_data"),
        ],
    )
    proposal_value = proposal(
        [
            {
                "resource_id": "certificate",
                "resource_type": "aws_acm_certificate",
                "name": "this",
                "arguments": certificate_values,
                "rationale": "Request a non-exportable certificate with DNS validation.",
            }
        ]
    )
    return document, proposal_value


def route53_zone_case(*, values=None, after_unknown=None):
    address = "aws_route53_zone.this"
    zone_values = {
        "name": "test.example.test",
        "vpc": [],
        "force_destroy": False,
        "tags": {"Product": "davdeploy"},
    }
    zone_values.update(values or {})
    document = plan(
        resources=[
            resource(address, "aws_route53_zone", zone_values),
            resource("terraform_data.account_guard", "terraform_data", {"input": None}),
        ],
        changes=[
            change(address, "aws_route53_zone", after_unknown=after_unknown or {}),
            change("terraform_data.account_guard", "terraform_data"),
        ],
    )
    proposal_value = proposal(
        [
            {
                "resource_id": "zone",
                "resource_type": "aws_route53_zone",
                "name": "this",
                "arguments": zone_values,
                "rationale": "Create a named public DNS zone without deleting records implicitly.",
            }
        ]
    )
    return document, proposal_value


def appconfig_environment_case(*, reference="aws_appconfig_application.this.id"):
    application_address = "aws_appconfig_application.this"
    environment_address = "aws_appconfig_environment.this"
    application_values = {"id": None, "name": "service-flags"}
    environment_values = {
        "application_id": None,
        "environment_id": None,
        "name": "production",
    }
    document = plan(
        resources=[
            resource(application_address, "aws_appconfig_application", application_values),
            resource(environment_address, "aws_appconfig_environment", environment_values),
            resource("terraform_data.account_guard", "terraform_data", {"input": None}),
        ],
        changes=[
            change(application_address, "aws_appconfig_application"),
            change(environment_address, "aws_appconfig_environment"),
            change("terraform_data.account_guard", "terraform_data"),
        ],
    )
    document["configuration"]["root_module"] = {
        "resources": [
            {
                "address": application_address,
                "expressions": {"name": {"constant_value": "service-flags"}},
            },
            {
                "address": environment_address,
                "expressions": {
                    "application_id": {"references": [reference]},
                    "name": {"constant_value": "production"},
                },
            },
        ]
    }
    proposal_value = proposal(
        [
            {
                "resource_id": "application",
                "resource_type": "aws_appconfig_application",
                "name": "this",
                "arguments": application_values,
                "rationale": "Group related runtime feature configuration.",
                "outputs": [{"name": "id", "value_type": "string"}],
            },
            {
                "resource_id": "environment",
                "resource_type": "aws_appconfig_environment",
                "name": "this",
                "arguments": {
                    "application_id": {
                        "kind": "resource_reference",
                        "resource_id": "application",
                        "output_name": "id",
                        "value_type": "string",
                    },
                    "name": "production",
                },
                "rationale": "Bind the environment to its same-plan application.",
            },
        ]
    )
    return document, proposal_value


def appconfig_feature_rollout_case():
    app_address = "aws_appconfig_application.this"
    env_address = "aws_appconfig_environment.this"
    profile_address = "aws_appconfig_configuration_profile.this"
    version_address = "aws_appconfig_hosted_configuration_version.this"
    strategy_address = "aws_appconfig_deployment_strategy.this"
    deployment_address = "aws_appconfig_deployment.this"
    content = json.dumps(
        {
            "flags": {"davdeploy_demo": {"name": "davdeploy_demo"}},
            "values": {"davdeploy_demo": {"enabled": False}},
            "version": "1",
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    planned = [
        (app_address, "aws_appconfig_application", {"id": None, "name": "service-flags"}),
        (
            env_address,
            "aws_appconfig_environment",
            {"application_id": None, "environment_id": None, "name": "production"},
        ),
        (
            profile_address,
            "aws_appconfig_configuration_profile",
            {
                "application_id": None,
                "configuration_profile_id": None,
                "location_uri": "hosted",
                "name": "service-flags-flags",
                "type": "AWS.AppConfig.FeatureFlags",
            },
        ),
        (
            version_address,
            "aws_appconfig_hosted_configuration_version",
            {
                "application_id": None,
                "configuration_profile_id": None,
                "content": content,
                "content_type": "application/json",
                "version_number": None,
            },
        ),
        (
            strategy_address,
            "aws_appconfig_deployment_strategy",
            {
                "deployment_duration_in_minutes": 1,
                "final_bake_time_in_minutes": 1,
                "growth_factor": 50.0,
                "growth_type": "LINEAR",
                "id": None,
                "name": "service-flags-linear",
                "replicate_to": "NONE",
            },
        ),
        (
            deployment_address,
            "aws_appconfig_deployment",
            {
                "application_id": None,
                "configuration_profile_id": None,
                "configuration_version": None,
                "deployment_strategy_id": None,
                "deployment_number": None,
                "environment_id": None,
                "state": None,
            },
        ),
    ]
    document = plan(
        resources=[resource(address, kind, values) for address, kind, values in planned]
        + [resource("terraform_data.account_guard", "terraform_data", {"input": None})],
        changes=[change(address, kind) for address, kind, _ in planned]
        + [change("terraform_data.account_guard", "terraform_data")],
    )
    references = {
        app_address: {},
        env_address: {"application_id": [f"{app_address}.id"]},
        profile_address: {"application_id": [f"{app_address}.id"]},
        version_address: {
            "application_id": [f"{app_address}.id"],
            "configuration_profile_id": [f"{profile_address}.configuration_profile_id"],
        },
        strategy_address: {},
        deployment_address: {
            "application_id": [f"{app_address}.id"],
            "configuration_profile_id": [f"{profile_address}.configuration_profile_id"],
            "configuration_version": [f"{version_address}.version_number"],
            "deployment_strategy_id": [f"{strategy_address}.id"],
            "environment_id": [f"{env_address}.environment_id"],
        },
    }
    document["configuration"]["root_module"] = {
        "resources": [
            {
                "address": address,
                "expressions": {
                    field: (
                        {"references": ref}
                        if ref
                        else {"constant_value": next(v for a, k, v in planned if a == address).get(field)}
                    )
                    for field, ref in fields.items()
                },
            }
            for address, fields in references.items()
        ]
    }

    def output(name):
        return [{"name": name, "value_type": "string"}]

    def ref(resource_id, output_name):
        return {
            "kind": "resource_reference",
            "resource_id": resource_id,
            "output_name": output_name,
            "value_type": "string",
        }

    proposal_value = proposal(
        resources=[
            {
                "resource_id": "application",
                "resource_type": "aws_appconfig_application",
                "name": "this",
                "arguments": {"name": "service-flags"},
                "rationale": "Group the application feature flags.",
                "outputs": output("id"),
            },
            {
                "resource_id": "environment",
                "resource_type": "aws_appconfig_environment",
                "name": "this",
                "arguments": {"application_id": ref("application", "id"), "name": "production"},
                "rationale": "Deploy flags to the same-plan environment.",
                "outputs": output("environment_id"),
            },
            {
                "resource_id": "profile",
                "resource_type": "aws_appconfig_configuration_profile",
                "name": "this",
                "arguments": {
                    "application_id": ref("application", "id"),
                    "location_uri": "hosted",
                    "name": "service-flags-flags",
                    "type": "AWS.AppConfig.FeatureFlags",
                },
                "rationale": "Use AppConfig's hosted feature-flag format.",
                "outputs": output("configuration_profile_id"),
            },
            {
                "resource_id": "version",
                "resource_type": "aws_appconfig_hosted_configuration_version",
                "name": "this",
                "arguments": {
                    "application_id": ref("application", "id"),
                    "configuration_profile_id": ref("profile", "configuration_profile_id"),
                    "content": content,
                    "content_type": "application/json",
                },
                "rationale": "Publish one known boolean feature flag.",
                "outputs": output("version_number"),
            },
            {
                "resource_id": "strategy",
                "resource_type": "aws_appconfig_deployment_strategy",
                "name": "this",
                "arguments": {
                    "deployment_duration_in_minutes": 1,
                    "final_bake_time_in_minutes": 1,
                    "growth_factor": 50.0,
                    "growth_type": "LINEAR",
                    "name": "service-flags-linear",
                    "replicate_to": "NONE",
                },
                "rationale": "Use the bounded linear rollout.",
                "outputs": output("id"),
            },
            {
                "resource_id": "deployment",
                "resource_type": "aws_appconfig_deployment",
                "name": "this",
                "arguments": {
                    "application_id": ref("application", "id"),
                    "configuration_profile_id": ref("profile", "configuration_profile_id"),
                    "configuration_version": ref("version", "version_number"),
                    "deployment_strategy_id": ref("strategy", "id"),
                    "environment_id": ref("environment", "environment_id"),
                },
                "rationale": "Deploy the reviewed hosted flag version.",
            },
        ]
    )
    return document, proposal_value


def sns_sqs_case():
    document, base_proposal = sqs_queue_case(True)
    topic_arn = f"arn:aws:sns:{REGION}:{ACCOUNT}:notifications"
    queue_arn = f"arn:aws:sqs:{REGION}:{ACCOUNT}:async-work"
    queue_policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Sid": "AllowExactSnsTopic",
                "Effect": "Allow",
                "Principal": {"Service": "sns.amazonaws.com"},
                "Action": "sqs:SendMessage",
                "Resource": queue_arn,
                "Condition": {
                    "ArnEquals": {"aws:SourceArn": topic_arn},
                    "StringEquals": {"aws:SourceAccount": ACCOUNT},
                },
            }
        ],
    }
    planned = [
        (
            "aws_sns_topic.notifications",
            "aws_sns_topic",
            {"name": "notifications", "arn": topic_arn},
        ),
        (
            "aws_sqs_queue_policy.sns_publish",
            "aws_sqs_queue_policy",
            {
                "queue_url": f"https://sqs.{REGION}.amazonaws.com/{ACCOUNT}/async-work",
                "policy": json.dumps(queue_policy),
            },
        ),
        (
            "aws_sns_topic_subscription.to_queue",
            "aws_sns_topic_subscription",
            {
                "protocol": "sqs",
                "topic_arn": topic_arn,
                "endpoint": queue_arn,
                "raw_message_delivery": True,
            },
        ),
    ]
    proposal_resources = [item.model_dump(mode="json") for item in base_proposal.resources]
    for address, kind, values in planned:
        document["planned_values"]["root_module"]["resources"].append(
            resource(address, kind, values)
        )
        document["resource_changes"].append(change(address, kind))
        name = address.split(".", maxsplit=1)[1]
        proposal_resources.append(
            {
                "resource_id": name.replace("_", "-"),
                "resource_type": kind,
                "name": name,
                "arguments": values,
                "rationale": "Bind synthetic SNS notifications to the exact test queue.",
            }
        )
    return document, proposal(proposal_resources)


def eventbridge_sqs_case(*, include_source_account=False):
    document, base_proposal = sqs_queue_case(True)
    queue_arn = f"arn:aws:sqs:{REGION}:{ACCOUNT}:async-work"
    dead_letter_arn = f"arn:aws:sqs:{REGION}:{ACCOUNT}:eventbridge-delivery-dlq"
    rule_arn = f"arn:aws:events:{REGION}:{ACCOUNT}:rule/orders/route-orders"
    queue_policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Sid": "AllowExactEventBridgeRule",
                "Effect": "Allow",
                "Principal": {"Service": "events.amazonaws.com"},
                "Action": "sqs:SendMessage",
                "Resource": queue_arn,
                "Condition": {
                    "ArnEquals": {"aws:SourceArn": rule_arn},
                    **(
                        {"StringEquals": {"aws:SourceAccount": ACCOUNT}}
                        if include_source_account
                        else {}
                    ),
                },
            }
        ],
    }
    dead_letter_policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Sid": "AllowExactEventBridgeRule",
                "Effect": "Allow",
                "Principal": {"Service": "events.amazonaws.com"},
                "Action": "sqs:SendMessage",
                "Resource": dead_letter_arn,
                "Condition": {"ArnEquals": {"aws:SourceArn": rule_arn}},
            }
        ],
    }
    planned = [
        (
            "aws_cloudwatch_event_bus.orders",
            "aws_cloudwatch_event_bus",
            {"name": "orders"},
        ),
        (
            "aws_cloudwatch_event_rule.route_orders",
            "aws_cloudwatch_event_rule",
            {"name": "route-orders", "event_bus_name": "orders"},
        ),
        (
            "aws_cloudwatch_event_target.to_queue",
            "aws_cloudwatch_event_target",
            {
                "rule": "route-orders",
                "event_bus_name": "orders",
                "arn": queue_arn,
                "target_id": "orders-queue",
                "retry_policy": {
                    "maximum_retry_attempts": 0,
                    "maximum_event_age_in_seconds": 60,
                },
                "dead_letter_config": {"arn": dead_letter_arn},
            },
        ),
        (
            "aws_sqs_queue_policy.eventbridge_publish",
            "aws_sqs_queue_policy",
            {
                "queue_url": f"https://sqs.{REGION}.amazonaws.com/{ACCOUNT}/async-work",
                "policy": json.dumps(queue_policy),
            },
        ),
        (
            "aws_sqs_queue.eventbridge_dead_letter",
            "aws_sqs_queue",
            {
                "name": "eventbridge-delivery-dlq",
                "sqs_managed_sse_enabled": True,
                "visibility_timeout_seconds": 30,
                "message_retention_seconds": 1209600,
            },
        ),
        (
            "aws_sqs_queue_policy.eventbridge_dlq_publish",
            "aws_sqs_queue_policy",
            {
                "queue_url": f"https://sqs.{REGION}.amazonaws.com/{ACCOUNT}/eventbridge-delivery-dlq",
                "policy": json.dumps(dead_letter_policy),
            },
        ),
    ]
    proposal_resources = [item.model_dump(mode="json") for item in base_proposal.resources]
    for address, kind, values in planned:
        document["planned_values"]["root_module"]["resources"].append(
            resource(address, kind, values)
        )
        document["resource_changes"].append(change(address, kind))
        name = address.split(".", maxsplit=1)[1]
        proposal_resources.append(
            {
                "resource_id": name.replace("_", "-"),
                "resource_type": kind,
                "name": name,
                "arguments": values,
                "rationale": "Bind a planned EventBridge rule to its exact test queue.",
            }
        )
    return document, proposal(proposal_resources)


def test_ecr_repository_with_immutable_tags_encryption_and_scan_is_reviewable():
    document, proposal_value = ecr_repository_case()

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert not any(code.startswith("ecr_") for code in codes(result))


@pytest.mark.parametrize(
    ("values", "expected_code"),
    [
        ({"image_tag_mutability": "MUTABLE"}, "ecr_image_tags_must_be_immutable"),
        (
            {"image_scanning_configuration": [{"scan_on_push": False}]},
            "ecr_scan_on_push_required",
        ),
        (
            {"encryption_configuration": [{"encryption_type": "KMS"}]},
            "ecr_encryption_required",
        ),
        ({"force_delete": True}, "ecr_force_delete_denied"),
    ],
)
def test_ecr_repository_rejects_unsafe_configuration(values, expected_code):
    document, proposal_value = ecr_repository_case(values=values)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert expected_code in codes(result)


def test_ecr_repository_denies_unknown_safety_configuration():
    document, proposal_value = ecr_repository_case(
        values={"image_tag_mutability": None},
        after_unknown={"image_tag_mutability": True},
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)
    assert "ecr_image_tags_must_be_immutable" in codes(result)


@pytest.mark.parametrize(
    ("values", "after_unknown", "expected_code"),
    [
        (
            {"image_scanning_configuration": [{"scan_on_push": None}]},
            {"image_scanning_configuration": [{"scan_on_push": True}]},
            "ecr_scan_on_push_required",
        ),
        (
            {"encryption_configuration": [{"encryption_type": None}]},
            {"encryption_configuration": [{"encryption_type": True}]},
            "ecr_encryption_required",
        ),
        ({"force_delete": None}, {"force_delete": True}, "ecr_force_delete_denied"),
    ],
)
def test_ecr_repository_denies_unknown_scanning_encryption_or_force_delete(
    values, after_unknown, expected_code
):
    document, proposal_value = ecr_repository_case(
        values=values,
        after_unknown=after_unknown,
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)
    assert expected_code in codes(result)


def test_ecr_force_delete_needs_an_exact_pilot_allowlist_entry():
    repository = resource(
        "aws_ecr_repository.workload", "aws_ecr_repository",
        {
            "name": "davdeploy-ecs-0123456789abcdef01234567",
            "image_tag_mutability": "IMMUTABLE",
            "image_scanning_configuration": [{"scan_on_push": True}],
            "encryption_configuration": [{"encryption_type": "AES256"}],
            "force_delete": True,
        },
    )
    findings = []
    _check_ecr_repositories((repository,), findings)
    assert "ecr_force_delete_denied" in {item.code for item in findings}

    findings = []
    _check_ecr_repositories(
        (repository,), findings,
        allowed_force_delete_addresses=frozenset({"aws_ecr_repository.workload"}),
    )
    assert "ecr_force_delete_denied" not in {item.code for item in findings}
    assert "ecr_force_delete_pilot_review" in {item.code for item in findings}


def ecs_express_pilot_resources(*, network_subnets=None, unknown_create_ids=False):
    name = "davdeploy-ecs-0123456789abcdef01234567"
    execution = f"arn:aws:iam::{ACCOUNT}:role/{name}-execution"
    infrastructure = f"arn:aws:iam::{ACCOUNT}:role/{name}-infrastructure"
    repo = f"{ACCOUNT}.dkr.ecr.{REGION}.amazonaws.com/{name}"
    vpc, igw, rtb = "vpc-0123456789abcdef0", "igw-0123456789abcdef0", "rtb-0123456789abcdef0"
    subnets = [
        {"id": "subnet-0123456789abcdef0", "cidr_block": "10.84.10.0/24", "availability_zone": "us-east-1a"},
        {"id": "subnet-1123456789abcdef0", "cidr_block": "10.84.11.0/24", "availability_zone": "us-east-1b"},
    ]
    role = lambda suffix, arn, principal: resource(
        f"aws_iam_role.{suffix}", "aws_iam_role", {
            "name": f"{name}-{suffix}", "arn": arn,
            "assume_role_policy": json.dumps({"Statement": [{
                "Effect": "Allow", "Action": "sts:AssumeRole",
                "Principal": {"Service": principal},
            }]}),
        },
    )
    resources = [
        resource("terraform_data.account_guard", "terraform_data", {"input": ACCOUNT}),
        resource("aws_ecs_express_gateway_service.workload[0]", "aws_ecs_express_gateway_service", {
            "service_name": name, "cpu": "256", "memory": "512", "health_check_path": "/healthz",
            "wait_for_steady_state": True, "task_role_arn": None, "cluster": "default", "region": REGION,
            "execution_role_arn": execution, "infrastructure_role_arn": infrastructure,
            "primary_container": [{
                "image": f"{repo}@sha256:{'a' * 64}", "container_port": 8000,
                "environment": [{"name": "DAVDEPLOY_TEST_SCOPE", "value": "same-account-customer-sandbox"}],
                "secret": [], "repository_credentials": [], "command": [],
                "aws_logs_configuration": [{"log_group": f"/aws/ecs/{name}", "log_stream_prefix": "customer-test"}],
            }],
            "network_configuration": [{"subnets": network_subnets or [item["id"] for item in subnets], "security_groups": []}],
            "scaling_target": [{"min_task_count": 1, "max_task_count": 1, "auto_scaling_metric": "AVERAGE_CPU", "auto_scaling_target_value": 70}],
        }),
        role("execution", execution, "ecs-tasks.amazonaws.com"),
        role("infrastructure", infrastructure, "ecs.amazonaws.com"),
        resource("aws_iam_role_policy_attachment.execution", "aws_iam_role_policy_attachment", {
            "role": f"{name}-execution", "policy_arn": "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy",
        }),
        resource("aws_iam_role_policy_attachment.infrastructure", "aws_iam_role_policy_attachment", {
            "role": f"{name}-infrastructure", "policy_arn": "arn:aws:iam::aws:policy/service-role/AmazonECSInfrastructureRoleforExpressGatewayServices",
        }),
        resource("aws_vpc.customer", "aws_vpc", {
            "id": vpc, "cidr_block": "10.84.0.0/16", "enable_dns_support": True,
            "enable_dns_hostnames": True, "assign_generated_ipv6_cidr_block": False,
        }),
        resource("aws_internet_gateway.customer", "aws_internet_gateway", {"id": igw, "vpc_id": vpc}),
        *[resource(f"aws_subnet.public[{i}]", "aws_subnet", {
            **item, "vpc_id": vpc, "map_public_ip_on_launch": True,
            "assign_ipv6_address_on_creation": False,
        }) for i, item in enumerate(subnets)],
        resource("aws_route_table.public", "aws_route_table", {
            "id": rtb, "vpc_id": vpc, "route": [{"cidr_block": "0.0.0.0/0", "gateway_id": igw}],
        }),
        *[resource(f"aws_route_table_association.public[{i}]", "aws_route_table_association", {
            "route_table_id": rtb, "subnet_id": item["id"],
        }) for i, item in enumerate(subnets)],
        resource("aws_ecr_repository.workload", "aws_ecr_repository", {
            "name": name, "repository_url": repo, "registry_id": ACCOUNT, "force_delete": True,
        }),
        resource("aws_cloudwatch_log_group.workload", "aws_cloudwatch_log_group", {
            "name": f"/aws/ecs/{name}", "retention_in_days": 3,
        }),
    ]
    if unknown_create_ids:
        by_address = {item["address"]: item for item in resources}
        for address, fields in {
            "aws_vpc.customer": ("id",),
            "aws_internet_gateway.customer": ("id", "vpc_id"),
            "aws_subnet.public[0]": ("id", "vpc_id"),
            "aws_subnet.public[1]": ("id", "vpc_id"),
            "aws_route_table.public": ("id", "vpc_id"),
            "aws_route_table_association.public[0]": ("route_table_id", "subnet_id"),
            "aws_route_table_association.public[1]": ("route_table_id", "subnet_id"),
            "aws_iam_role.execution": ("arn",),
            "aws_iam_role.infrastructure": ("arn",),
            "aws_ecr_repository.workload": ("registry_id", "repository_url"),
        }.items():
            for field in fields:
                by_address[address]["values"][field] = None
        by_address["aws_route_table.public"]["values"]["route"][0]["gateway_id"] = None
        service_values = by_address[
            "aws_ecs_express_gateway_service.workload[0]"
        ]["values"]
        service_values["execution_role_arn"] = None
        service_values["infrastructure_role_arn"] = None
        service_values["network_configuration"][0]["subnets"] = [None, None]
    return tuple(resources)


def ecs_express_configuration_references():
    def configured(address, resource_type, **references_by_field):
        return {
            "address": address,
            "mode": "managed",
            "type": resource_type,
            "expressions": {
                field: {"references": references}
                for field, references in references_by_field.items()
            },
        }

    return [
        configured(
            "aws_ecs_express_gateway_service.workload",
            "aws_ecs_express_gateway_service",
            execution_role_arn=["aws_iam_role.execution.arn"],
            infrastructure_role_arn=["aws_iam_role.infrastructure.arn"],
            network_configuration=["aws_subnet.public"],
        ),
        configured("aws_internet_gateway.customer", "aws_internet_gateway", vpc_id=["aws_vpc.customer.id"]),
        configured(
            "aws_route_table.public", "aws_route_table",
            vpc_id=["aws_vpc.customer.id"],
            route=["aws_internet_gateway.customer.id"],
        ),
        configured(
            "aws_route_table_association.public", "aws_route_table_association",
            subnet_id=["aws_subnet.public", "count.index"],
            route_table_id=["aws_route_table.public.id"],
        ),
        configured("aws_subnet.public", "aws_subnet", vpc_id=["aws_vpc.customer.id"]),
    ]


def test_ecs_express_exact_plan_shape_is_reviewable_and_binds_ecr():
    findings = []
    allowed = _check_ecs_express_pilot(
        {}, ecs_express_pilot_resources(), findings, ACCOUNT, REGION,
    )
    assert allowed == frozenset({"aws_ecr_repository.workload"})
    assert {item.code for item in findings} == {
        "ecs_express_managed_resources_review",
        "ecs_express_public_task_ip_review",
        "ecs_express_managed_policy_review",
    }


def test_ecs_express_create_plan_binds_unknown_ids_through_configuration_references():
    findings = []
    document = {
        "configuration": {
            "root_module": {"resources": ecs_express_configuration_references()}
        }
    }
    allowed = _check_ecs_express_pilot(
        document,
        ecs_express_pilot_resources(unknown_create_ids=True),
        findings,
        ACCOUNT,
        REGION,
    )
    assert allowed == frozenset({"aws_ecr_repository.workload"})
    assert {item.code for item in findings} == {
        "ecs_express_managed_resources_review",
        "ecs_express_public_task_ip_review",
        "ecs_express_managed_policy_review",
    }


def test_ecs_express_unknown_vpc_id_rejects_reference_in_unrelated_field():
    findings = []
    config = ecs_express_configuration_references()
    subnet_config = next(item for item in config if item["address"] == "aws_subnet.public")
    subnet_config["expressions"] = {
        "vpc_id": {"references": ["var.untrusted_vpc"]},
        "tags": {"references": ["aws_vpc.customer.id"]},
    }
    document = {"configuration": {"root_module": {"resources": config}}}
    _check_ecs_express_pilot(
        document,
        ecs_express_pilot_resources(unknown_create_ids=True),
        findings,
        ACCOUNT,
        REGION,
    )

    assert "ecs_express_subnet_invalid" in {item.code for item in findings}


def test_ecs_express_unknown_vpc_id_rejects_mixed_same_field_references():
    findings = []
    config = ecs_express_configuration_references()
    subnet_config = next(item for item in config if item["address"] == "aws_subnet.public")
    subnet_config["expressions"] = {
        "vpc_id": {"references": ["aws_vpc.customer.id", "var.untrusted_vpc"]},
    }
    document = {"configuration": {"root_module": {"resources": config}}}
    _check_ecs_express_pilot(
        document,
        ecs_express_pilot_resources(unknown_create_ids=True),
        findings,
        ACCOUNT,
        REGION,
    )

    assert "ecs_express_subnet_invalid" in {item.code for item in findings}


def test_plan_region_accepts_only_the_expected_explicit_region_variable():
    document = {
        "configuration": {
            "provider_config": {
                "aws": {"expressions": {"region": {"references": ["var.region"]}}}
            }
        },
        "variables": {"region": {"value": REGION}},
    }
    _check_region(document, REGION)
    document["variables"]["region"]["value"] = "eu-west-1"
    with pytest.raises(GeneratedPlanPolicyError):
        _check_region(document, REGION)


def test_ecs_express_rejects_network_subnets_outside_its_plan():
    findings = []
    _check_ecs_express_pilot(
        {}, ecs_express_pilot_resources(network_subnets=["subnet-unrelated"]),
        findings, ACCOUNT, REGION,
    )
    assert "ecs_express_network_binding_invalid" in {item.code for item in findings}


def test_kms_key_with_supported_safety_settings_is_reviewable():
    document, proposal_value = kms_key_case()

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert not any(code.startswith("kms_") for code in codes(result))


@pytest.mark.parametrize(
    ("values", "expected_code"),
    [
        (
            {"customer_master_key_spec": "RSA_2048"},
            "kms_key_must_be_symmetric",
        ),
        ({"key_usage": "SIGN_VERIFY"}, "kms_key_usage_invalid"),
        ({"enable_key_rotation": False}, "kms_key_rotation_required"),
        ({"deletion_window_in_days": 7}, "kms_key_deletion_window_too_short"),
        ({"multi_region": True}, "kms_multi_region_unsupported"),
    ],
)
def test_kms_key_rejects_unsupported_or_weakened_settings(values, expected_code):
    document, proposal_value = kms_key_case(values=values)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert expected_code in codes(result)


@pytest.mark.parametrize(
    ("attribute", "expected_code", "unknown_value"),
    [
        ("customer_master_key_spec", "kms_key_must_be_symmetric", True),
        ("key_usage", "kms_key_usage_invalid", True),
        ("enable_key_rotation", "kms_key_rotation_required", True),
        ("deletion_window_in_days", "kms_key_deletion_window_too_short", True),
        ("multi_region", "kms_multi_region_unsupported", True),
    ],
)
def test_kms_key_denies_unknown_safety_settings(attribute, expected_code, unknown_value):
    document, proposal_value = kms_key_case(
        values={attribute: None},
        after_unknown={attribute: unknown_value},
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)
    assert expected_code in codes(result)


def test_ssm_parameter_with_secure_standard_configuration_is_reviewable():
    document, proposal_value = ssm_parameter_case()

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert not any(code.startswith("ssm_parameter_") for code in codes(result))


@pytest.mark.parametrize(
    ("values", "expected_code"),
    [
        ({"type": "String"}, "ssm_parameter_secure_string_required"),
        ({"tier": "Advanced"}, "ssm_parameter_standard_tier_required"),
        ({"tier": "Intelligent-Tiering"}, "ssm_parameter_standard_tier_required"),
        ({"key_id": "  "}, "ssm_parameter_kms_key_invalid"),
    ],
)
def test_ssm_parameter_rejects_unsupported_encryption_or_tier(values, expected_code):
    document, proposal_value = ssm_parameter_case(values=values)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert expected_code in codes(result)


@pytest.mark.parametrize("attribute", ["type", "tier", "key_id"])
def test_ssm_parameter_denies_unknown_encryption_or_tier_settings(attribute):
    document, proposal_value = ssm_parameter_case(
        values={attribute: None},
        after_unknown={attribute: True},
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)


def test_opensearch_domain_with_supported_private_shape_is_reviewable():
    document, proposal_value = opensearch_domain_case()

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert not any(code.startswith("opensearch_") for code in codes(result))


@pytest.mark.parametrize(
    ("values", "expected_code"),
    [
        ({"engine_version": "OpenSearch_1.0"}, "opensearch_engine_version_unsupported"),
        (
            {"cluster_config": [{"instance_type": "m6g.large.search", "instance_count": 1, "zone_awareness_enabled": False}]},
            "opensearch_instance_type_unsupported",
        ),
        (
            {"cluster_config": [{"instance_type": "t3.small.search", "instance_count": 2, "zone_awareness_enabled": False}]},
            "opensearch_instance_count_unsupported",
        ),
        (
            {"ebs_options": [{"ebs_enabled": True, "volume_type": "gp2", "volume_size": 10}]},
            "opensearch_volume_type_unsupported",
        ),
        ({"encrypt_at_rest": [{"enabled": False}]}, "opensearch_at_rest_encryption_required"),
        ({"node_to_node_encryption": [{"enabled": False}]}, "opensearch_node_encryption_required"),
        (
            {"domain_endpoint_options": [{"enforce_https": False, "tls_security_policy": "Policy-Min-TLS-1-0-2019-07"}]},
            "opensearch_https_required",
        ),
    ],
)
def test_opensearch_domain_rejects_unsupported_or_unsafe_settings(values, expected_code):
    document, proposal_value = opensearch_domain_case(values=values)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert expected_code in codes(result)


@pytest.mark.parametrize(
    ("values", "after_unknown"),
    [
        ({"engine_version": None}, {"engine_version": True}),
        (
            {"cluster_config": [{"instance_type": None}]},
            {"cluster_config": [{"instance_type": True}]},
        ),
        ({"ebs_options": [{"volume_size": None}]}, {"ebs_options": [{"volume_size": True}]}),
        ({"encrypt_at_rest": [{"enabled": None}]}, {"encrypt_at_rest": [{"enabled": True}]}),
        (
            {"domain_endpoint_options": [{"tls_security_policy": None}]},
            {"domain_endpoint_options": [{"tls_security_policy": True}]},
        ),
    ],
)
def test_opensearch_domain_denies_unknown_safety_settings(values, after_unknown):
    document, proposal_value = opensearch_domain_case(
        values=values,
        after_unknown=after_unknown,
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)


def test_acm_certificate_with_reviewed_request_settings_is_reviewable():
    document, proposal_value = acm_certificate_case()

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert not any(code.startswith("acm_certificate_") for code in codes(result))


@pytest.mark.parametrize(
    ("values", "expected_code"),
    [
        ({"domain_name": ""}, "acm_certificate_domain_unknown"),
        ({"validation_method": "EMAIL"}, "acm_certificate_dns_validation_required"),
        ({"key_algorithm": "EC_secp384r1"}, "acm_certificate_key_algorithm_unsupported"),
        ({"options": [{"export": "ENABLED"}]}, "acm_certificate_export_denied"),
    ],
)
def test_acm_certificate_rejects_unsupported_request_settings(values, expected_code):
    document, proposal_value = acm_certificate_case(values=values)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert expected_code in codes(result)


@pytest.mark.parametrize(
    ("values", "after_unknown"),
    [
        ({"domain_name": None}, {"domain_name": True}),
        ({"validation_method": None}, {"validation_method": True}),
        ({"key_algorithm": None}, {"key_algorithm": True}),
        ({"options": [{"export": None}]}, {"options": [{"export": True}]}),
    ],
)
def test_acm_certificate_denies_unknown_request_settings(values, after_unknown):
    document, proposal_value = acm_certificate_case(
        values=values,
        after_unknown=after_unknown,
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)


def test_route53_zone_with_reviewed_settings_is_reviewable():
    document, proposal_value = route53_zone_case()

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert not any(code.startswith("route53_zone_") for code in codes(result))


@pytest.mark.parametrize(
    ("values", "expected_code"),
    [
        ({"name": "  "}, "route53_zone_name_unknown"),
        ({"vpc": [{"vpc_id": "vpc-private"}]}, "route53_private_zone_unsupported"),
        ({"force_destroy": True}, "route53_zone_force_destroy_denied"),
    ],
)
def test_route53_zone_rejects_unknown_or_destructive_settings(values, expected_code):
    document, proposal_value = route53_zone_case(values=values)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert expected_code in codes(result)


@pytest.mark.parametrize("attribute", ["name", "vpc", "force_destroy"])
def test_route53_zone_denies_unknown_identity_or_deletion_setting(attribute):
    document, proposal_value = route53_zone_case(
        values={attribute: None},
        after_unknown={attribute: True},
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)


def test_appconfig_environment_binds_to_same_plan_application():
    document, proposal_value = appconfig_environment_case()

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert "appconfig_environment_application_binding_invalid" not in codes(result)


def test_appconfig_environment_rejects_unplanned_application_reference():
    document, proposal_value = appconfig_environment_case(
        reference="aws_appconfig_application.unplanned.id"
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "appconfig_environment_application_binding_invalid" in codes(result)


def test_appconfig_feature_rollout_binds_profile_version_strategy_and_deployment():
    document, proposal_value = appconfig_feature_rollout_case()

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert not any(code.startswith("appconfig_") for code in codes(result))


def test_appconfig_feature_rollout_keeps_prior_version_and_publishes_new_revision():
    document, _proposal_value = appconfig_feature_rollout_case()
    baseline_address = "aws_appconfig_hosted_configuration_version.this"
    rollout_address = 'aws_appconfig_hosted_configuration_version.this["rollout"]'
    deployment_address = "aws_appconfig_deployment.this"
    content = json.dumps(
        {
            "flags": {"davdeploy_demo": {"name": "davdeploy_demo"}},
            "values": {"davdeploy_demo": {"enabled": True}},
            "version": "1",
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    baseline = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["address"] == baseline_address
    )
    rollout = json.loads(json.dumps(baseline))
    rollout["address"] = rollout_address
    rollout["values"]["content"] = content
    document["planned_values"]["root_module"]["resources"].append(rollout)
    document["resource_changes"].append(
        change(rollout_address, "aws_appconfig_hosted_configuration_version")
    )

    configuration = document["configuration"]["root_module"]["resources"]
    baseline_configuration = next(
        item for item in configuration if item["address"] == baseline_address
    )
    rollout_configuration = json.loads(json.dumps(baseline_configuration))
    rollout_configuration["address"] = rollout_address
    configuration.append(rollout_configuration)
    deployment = next(item for item in configuration if item["address"] == deployment_address)
    deployment["expressions"]["configuration_version"]["references"] = [
        f"{rollout_address}.version_number"
    ]

    findings = []
    _check_appconfig_bindings(
        document,
        tuple(document["planned_values"]["root_module"]["resources"]),
        findings,
    )

    assert not findings, [finding.code for finding in findings]


def test_appconfig_hosted_version_replacement_is_denied_while_application_remains():
    document, proposal_value = appconfig_feature_rollout_case()
    version_change = next(
        item
        for item in document["resource_changes"]
        if item["type"] == "aws_appconfig_hosted_configuration_version"
    )
    version_change["change"]["actions"] = ["delete", "create"]

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "appconfig_hosted_version_delete_forbidden" in codes(result)


def test_appconfig_hosted_version_delete_requires_its_application_teardown():
    document, _proposal_value = appconfig_feature_rollout_case()
    version_address = "aws_appconfig_hosted_configuration_version.this"
    application_address = "aws_appconfig_application.this"
    version_change = next(
        item for item in document["resource_changes"] if item["address"] == version_address
    )
    version_change["change"].update(
        actions=["delete"], before={"application_id": "app-1"}, after=None
    )
    application_change = next(
        item for item in document["resource_changes"] if item["address"] == application_address
    )
    application_change["change"].update(
        actions=["delete"], before={"id": "different-app"}, after=None
    )

    findings = []
    _check_appconfig_bindings(
        document,
        tuple(document["planned_values"]["root_module"]["resources"]),
        findings,
    )

    assert "appconfig_hosted_version_delete_forbidden" in {
        finding.code for finding in findings
    }


def test_appconfig_feature_profile_rejects_unplanned_application():
    document, proposal_value = appconfig_feature_rollout_case()
    profile = next(
        item
        for item in document["configuration"]["root_module"]["resources"]
        if item["address"] == "aws_appconfig_configuration_profile.this"
    )
    profile["expressions"]["application_id"]["references"] = [
        "aws_appconfig_application.unplanned.id"
    ]

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "appconfig_profile_application_binding_invalid" in codes(result)


@pytest.mark.parametrize(
    "content",
    [
        "not-json",
        json.dumps({"flags": {}, "values": {}, "version": "1"}),
        json.dumps(
            {
                "flags": {"first": {"name": "first"}, "second": {"name": "second"}},
                "values": {
                    "first": {"enabled": False},
                    "second": {"enabled": True},
                },
                "version": "1",
            }
        ),
        json.dumps(
            {
                "flags": {"davdeploy_demo": {"name": "davdeploy_demo"}},
                "values": {"davdeploy_demo": {"enabled": "true"}},
                "version": "1",
            }
        ),
        json.dumps(
            {
                "flags": {"davdeploy_demo": {"name": "davdeploy_demo"}},
                "values": {"davdeploy_demo": {"enabled": False}},
                "version": "2",
            }
        ),
    ],
)
def test_appconfig_feature_version_rejects_invalid_flag_content(content):
    document, proposal_value = appconfig_feature_rollout_case()
    version = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["address"] == "aws_appconfig_hosted_configuration_version.this"
    )
    version["values"]["content"] = content

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "appconfig_feature_flag_content_invalid" in codes(result)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("growth_factor", 100),
        ("growth_type", "EXPONENTIAL"),
        ("deployment_duration_in_minutes", 30),
        ("final_bake_time_in_minutes", 0),
        ("replicate_to", "SSM_DOCUMENT"),
    ],
)
def test_appconfig_rollout_strategy_rejects_unsafe_values(field, value):
    document, proposal_value = appconfig_feature_rollout_case()
    strategy = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["address"] == "aws_appconfig_deployment_strategy.this"
    )
    strategy["values"][field] = value

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "appconfig_rollout_strategy_unsafe" in codes(result)


def test_appconfig_deployment_rejects_unplanned_version_reference():
    document, proposal_value = appconfig_feature_rollout_case()
    deployment = next(
        item
        for item in document["configuration"]["root_module"]["resources"]
        if item["address"] == "aws_appconfig_deployment.this"
    )
    deployment["expressions"]["configuration_version"]["references"] = [
        "aws_appconfig_hosted_configuration_version.unplanned.version_number"
    ]

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "appconfig_deployment_binding_invalid" in codes(result)


def test_appconfig_deployment_rejects_environment_for_another_application():
    document, proposal_value = appconfig_feature_rollout_case()
    environment = next(
        item
        for item in document["configuration"]["root_module"]["resources"]
        if item["address"] == "aws_appconfig_environment.this"
    )
    environment["expressions"]["application_id"]["references"] = [
        "aws_appconfig_application.other.id"
    ]

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "appconfig_deployment_target_mismatch" in codes(result)


@pytest.mark.parametrize(
    ("kind", "address", "field"),
    [
        (
            "aws_appconfig_configuration_profile",
            "aws_appconfig_configuration_profile.this",
            "type",
        ),
        (
            "aws_appconfig_hosted_configuration_version",
            "aws_appconfig_hosted_configuration_version.this",
            "content",
        ),
        (
            "aws_appconfig_deployment_strategy",
            "aws_appconfig_deployment_strategy.this",
            "growth_factor",
        ),
    ],
)
def test_appconfig_feature_rollout_denies_unknown_critical_values(kind, address, field):
    document, proposal_value = appconfig_feature_rollout_case()
    update = next(
        item for item in document["resource_changes"] if item["address"] == address
    )
    update["change"]["after_unknown"][field] = True

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)


@pytest.mark.parametrize(
    ("kind", "address", "values", "after_unknown", "expected_code"),
    [
        (
            "aws_appconfig_application",
            "aws_appconfig_application.this",
            {"name": None},
            {"name": True},
            "appconfig_application_name_unknown",
        ),
        (
            "aws_appconfig_environment",
            "aws_appconfig_environment.this",
            {"name": None},
            {"name": True},
            "appconfig_environment_name_unknown",
        ),
    ],
)
def test_appconfig_names_must_be_known(kind, address, values, after_unknown, expected_code):
    document, proposal_value = appconfig_environment_case()
    planned = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["address"] == address
    )
    planned["values"].update(values)
    update = next(item for item in document["resource_changes"] if item["address"] == address)
    update["change"]["after_unknown"].update(after_unknown)
    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)
    assert expected_code in codes(result)


def test_sqs_queue_requires_sqs_managed_encryption():
    document, proposal_value = sqs_queue_case(False)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "sqs_queue_encryption_required" in codes(result)


def test_sqs_queue_unknown_encryption_is_denied():
    document, proposal_value = sqs_queue_case(
        None,
        after_unknown={"sqs_managed_sse_enabled": True},
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)
    assert "sqs_queue_encryption_required" in codes(result)


def test_sqs_queue_with_sqs_managed_encryption_remains_reviewable():
    document, proposal_value = sqs_queue_case(True)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert "sqs_queue_encryption_required" not in codes(result)


def test_sns_sqs_subscription_with_exact_queue_policy_is_reviewable():
    document, proposal_value = sns_sqs_case()

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert "sns_sqs_policy_binding_invalid" not in codes(result)


@pytest.mark.parametrize(
    "mutation",
    [
        "wrong_principal",
        "broad_action",
        "wildcard_queue",
        "wrong_source",
        "wrong_account",
        "extra_send_grant",
        "queue_url_mismatch",
        "queue_url_malformed",
    ],
)
def test_sns_sqs_subscription_denies_unscoped_queue_send_policy(mutation):
    document, proposal_value = sns_sqs_case()
    policy_item = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["type"] == "aws_sqs_queue_policy"
    )
    policy = json.loads(policy_item["values"]["policy"])
    statement = policy["Statement"][0]
    if mutation == "wrong_principal":
        statement["Principal"] = {"Service": "events.amazonaws.com"}
    elif mutation == "broad_action":
        statement["Action"] = "sqs:*"
    elif mutation == "wildcard_queue":
        statement["Resource"] = "arn:aws:sqs:us-east-1:654654474502:*"
    elif mutation == "wrong_source":
        statement["Condition"]["ArnEquals"]["aws:SourceArn"] = (
            "arn:aws:sns:us-east-1:654654474502:another-topic"
        )
    elif mutation == "wrong_account":
        statement["Condition"]["StringEquals"]["aws:SourceAccount"] = "111111111111"
    elif mutation == "queue_url_mismatch":
        policy_item["values"]["queue_url"] = (
            f"https://sqs.{REGION}.amazonaws.com/{ACCOUNT}/another-queue"
        )
    elif mutation == "queue_url_malformed":
        policy_item["values"]["queue_url"] = {"unexpected": "object"}
    else:
        policy["Statement"].append(
            {
                "Effect": "Allow",
                "Principal": {"Service": "sns.amazonaws.com"},
                "Action": "sqs:SendMessage",
                "Resource": "arn:aws:sqs:us-east-1:654654474502:async-work",
            }
        )
    policy_item["values"]["policy"] = json.dumps(policy)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "sns_sqs_policy_binding_invalid" in codes(result)


@pytest.mark.parametrize(
    "field,value,expected_code",
    [
        ("protocol", "email", "sns_subscription_protocol_unsupported"),
        ("topic_arn", "arn:aws:sns:us-east-1:654654474502:other", "sns_subscription_topic_unplanned"),
        ("endpoint", "arn:aws:sqs:us-east-1:654654474502:other", "sns_subscription_queue_unplanned"),
    ],
)
def test_sns_sqs_subscription_requires_exact_planned_topic_and_queue(field, value, expected_code):
    document, proposal_value = sns_sqs_case()
    subscription = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["type"] == "aws_sns_topic_subscription"
    )
    subscription["values"][field] = value

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert expected_code in codes(result)


def test_sns_sqs_subscription_rejects_duplicate_topic_queue_pair():
    document, proposal_value = sns_sqs_case()
    subscription = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["type"] == "aws_sns_topic_subscription"
    )
    address = "aws_sns_topic_subscription.duplicate"
    document["planned_values"]["root_module"]["resources"].append(
        resource(address, "aws_sns_topic_subscription", subscription["values"])
    )
    document["resource_changes"].append(change(address, "aws_sns_topic_subscription"))
    resources = [item.model_dump(mode="json") for item in proposal_value.resources]
    resources.append(
        {
            "resource_id": "duplicate",
            "resource_type": "aws_sns_topic_subscription",
            "name": "duplicate",
            "arguments": {
                key: value
                for key, value in subscription["values"].items()
                if key != "tags"
            },
            "rationale": "Duplicate notification route regression.",
        }
    )

    result = evaluate(document, proposal(resources))

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "sns_subscription_duplicate" in codes(result)


def test_sns_sqs_send_policy_requires_a_same_plan_subscription():
    document, proposal_value = sns_sqs_case()
    address = "aws_sns_topic_subscription.to_queue"
    document["planned_values"]["root_module"]["resources"] = [
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["address"] != address
    ]
    document["resource_changes"] = [
        item for item in document["resource_changes"] if item["address"] != address
    ]
    proposal_resources = [
        item.model_dump(mode="json")
        for item in proposal_value.resources
        if item.name != "to_queue"
    ]

    result = evaluate(document, proposal(proposal_resources))

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "sns_sqs_policy_binding_invalid" in codes(result)


def test_sns_sqs_policy_finding_does_not_echo_policy_values():
    marker = "private-sns-source-arn-marker"
    document, proposal_value = sns_sqs_case()
    policy_item = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["type"] == "aws_sqs_queue_policy"
    )
    policy = json.loads(policy_item["values"]["policy"])
    policy["Statement"][0]["Condition"]["ArnEquals"]["aws:SourceArn"] = marker
    policy_item["values"]["policy"] = json.dumps(policy)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "sns_sqs_policy_binding_invalid" in codes(result)
    assert marker not in repr(result)


@pytest.mark.parametrize("include_source_account", [False, True])
def test_eventbridge_sqs_target_requires_exact_planned_rule_and_queue_grant(
    include_source_account,
):
    document, proposal_value = eventbridge_sqs_case(
        include_source_account=include_source_account
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert "eventbridge_sqs_policy_binding_invalid" not in codes(result)


@pytest.mark.parametrize(
    "mutation",
    [
        "wrong_principal",
        "broad_action",
        "wildcard_queue",
        "wrong_source",
        "wrong_account",
        "extra_send_grant",
        "queue_url_mismatch",
        "queue_url_malformed",
    ],
)
def test_eventbridge_sqs_target_denies_unscoped_queue_send_policy(mutation):
    document, proposal_value = eventbridge_sqs_case()
    policy_item = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["type"] == "aws_sqs_queue_policy"
    )
    policy = json.loads(policy_item["values"]["policy"])
    statement = policy["Statement"][0]
    if mutation == "wrong_principal":
        statement["Principal"] = {"Service": "sns.amazonaws.com"}
    elif mutation == "broad_action":
        statement["Action"] = "sqs:*"
    elif mutation == "wildcard_queue":
        statement["Resource"] = f"arn:aws:sqs:{REGION}:{ACCOUNT}:*"
    elif mutation == "wrong_source":
        statement["Condition"]["ArnEquals"]["aws:SourceArn"] = (
            f"arn:aws:events:{REGION}:{ACCOUNT}:rule/orders/other"
        )
    elif mutation == "wrong_account":
        statement["Condition"]["StringEquals"] = {"aws:SourceAccount": "111111111111"}
    elif mutation == "queue_url_mismatch":
        policy_item["values"]["queue_url"] = (
            f"https://sqs.{REGION}.amazonaws.com/{ACCOUNT}/another-queue"
        )
    elif mutation == "queue_url_malformed":
        policy_item["values"]["queue_url"] = {"unexpected": "object"}
    else:
        policy["Statement"].append(
            {
                "Effect": "Allow",
                "Principal": {"Service": "events.amazonaws.com"},
                "Action": "sqs:SendMessage",
                "Resource": f"arn:aws:sqs:{REGION}:{ACCOUNT}:async-work",
                "Condition": {
                    "ArnEquals": {
                        "aws:SourceArn": f"arn:aws:events:{REGION}:{ACCOUNT}:rule/orders/other"
                    }
                },
            }
        )
    policy_item["values"]["policy"] = json.dumps(policy)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "eventbridge_sqs_policy_binding_invalid" in codes(result)


@pytest.mark.parametrize(
    "target_mutation,expected_code",
    [
        ("rule", "eventbridge_target_rule_unplanned"),
        ("bus", "eventbridge_target_rule_unplanned"),
        ("queue", "eventbridge_sqs_queue_unplanned"),
        ("role", "eventbridge_sqs_role_unsupported"),
    ],
)
def test_eventbridge_sqs_target_requires_supported_planned_identity(
    target_mutation, expected_code
):
    document, proposal_value = eventbridge_sqs_case()
    target = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["type"] == "aws_cloudwatch_event_target"
    )
    if target_mutation == "rule":
        target["values"]["rule"] = "unplanned-rule"
    elif target_mutation == "bus":
        target["values"]["event_bus_name"] = "unplanned-bus"
    elif target_mutation == "queue":
        target["values"]["arn"] = f"arn:aws:sqs:{REGION}:111111111111:external"
    else:
        target["values"]["role_arn"] = f"arn:aws:iam::{ACCOUNT}:role/target-role"

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert expected_code in codes(result)


@pytest.mark.parametrize(
    "field,value",
    [
        ("maximum_retry_attempts", -1),
        ("maximum_retry_attempts", 186),
        ("maximum_event_age_in_seconds", 59),
        ("maximum_event_age_in_seconds", 86401),
    ],
)
def test_eventbridge_sqs_target_requires_bounded_retry_values(field, value):
    document, proposal_value = eventbridge_sqs_case()
    target = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["type"] == "aws_cloudwatch_event_target"
    )
    target["values"]["retry_policy"][field] = value

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "eventbridge_retry_policy_invalid" in codes(result)


def test_eventbridge_sqs_target_denies_missing_retry_policy():
    document, proposal_value = eventbridge_sqs_case()
    target = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["type"] == "aws_cloudwatch_event_target"
    )
    del target["values"]["retry_policy"]

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "eventbridge_retry_policy_invalid" in codes(result)


@pytest.mark.parametrize("dead_letter_mode", ["missing", "unplanned", "same_queue", "fifo"])
def test_eventbridge_sqs_target_requires_planned_standard_dead_letter_queue(
    dead_letter_mode,
):
    document, proposal_value = eventbridge_sqs_case()
    target = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["type"] == "aws_cloudwatch_event_target"
    )
    if dead_letter_mode == "missing":
        del target["values"]["dead_letter_config"]
    elif dead_letter_mode == "unplanned":
        target["values"]["dead_letter_config"]["arn"] = (
            f"arn:aws:sqs:{REGION}:{ACCOUNT}:unplanned-dlq"
        )
    elif dead_letter_mode == "same_queue":
        target["values"]["dead_letter_config"]["arn"] = (
            f"arn:aws:sqs:{REGION}:{ACCOUNT}:async-work"
        )
    else:
        dead_letter_arn = f"arn:aws:sqs:{REGION}:{ACCOUNT}:eventbridge-fifo.fifo"
        target["values"]["dead_letter_config"]["arn"] = dead_letter_arn
        address = "aws_sqs_queue.eventbridge_fifo"
        values = {
            "name": "eventbridge-fifo.fifo",
            "sqs_managed_sse_enabled": True,
            "visibility_timeout_seconds": 30,
            "message_retention_seconds": 1209600,
        }
        document["planned_values"]["root_module"]["resources"].append(
            resource(address, "aws_sqs_queue", values)
        )
        document["resource_changes"].append(change(address, "aws_sqs_queue"))
        resources = [item.model_dump(mode="json") for item in proposal_value.resources]
        resources.append(
            {
                "resource_id": "eventbridge-fifo",
                "resource_type": "aws_sqs_queue",
                "name": "eventbridge_fifo",
                "arguments": {
                    "name": values["name"],
                    "sqs_managed_sse_enabled": True,
                },
                "rationale": "Regression case for unsupported EventBridge FIFO DLQ.",
            }
        )
        proposal_value = proposal(resources)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "eventbridge_dlq_invalid" in codes(result)


def test_eventbridge_sqs_target_requires_exact_dlq_queue_policy():
    document, proposal_value = eventbridge_sqs_case()
    policy_item = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["address"] == "aws_sqs_queue_policy.eventbridge_dlq_publish"
    )
    policy = json.loads(policy_item["values"]["policy"])
    policy["Statement"][0]["Condition"]["ArnEquals"]["aws:SourceArn"] = (
        f"arn:aws:events:{REGION}:{ACCOUNT}:rule/orders/another"
    )
    policy_item["values"]["policy"] = json.dumps(policy)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "eventbridge_dlq_policy_binding_invalid" in codes(result)


def test_eventbridge_sqs_policy_requires_same_plan_target():
    document, proposal_value = eventbridge_sqs_case()
    address = "aws_cloudwatch_event_target.to_queue"
    document["planned_values"]["root_module"]["resources"] = [
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["address"] != address
    ]
    document["resource_changes"] = [
        item for item in document["resource_changes"] if item["address"] != address
    ]
    proposal_resources = [
        item.model_dump(mode="json")
        for item in proposal_value.resources
        if item.name != "to_queue"
    ]

    result = evaluate(document, proposal(proposal_resources))

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "eventbridge_sqs_policy_binding_invalid" in codes(result)


def test_eventbridge_sqs_target_requires_its_custom_bus_in_the_plan():
    document, proposal_value = eventbridge_sqs_case()
    address = "aws_cloudwatch_event_bus.orders"
    document["planned_values"]["root_module"]["resources"] = [
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["address"] != address
    ]
    document["resource_changes"] = [
        item for item in document["resource_changes"] if item["address"] != address
    ]
    proposal_resources = [
        item.model_dump(mode="json")
        for item in proposal_value.resources
        if item.name != "orders"
    ]

    result = evaluate(document, proposal(proposal_resources))

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "eventbridge_target_rule_unplanned" in codes(result)


def test_eventbridge_and_sns_grants_can_share_an_exact_queue_policy():
    document, proposal_value = eventbridge_sqs_case()
    topic_arn = f"arn:aws:sns:{REGION}:{ACCOUNT}:notifications"
    queue_arn = f"arn:aws:sqs:{REGION}:{ACCOUNT}:async-work"
    policy_item = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["type"] == "aws_sqs_queue_policy"
    )
    policy = json.loads(policy_item["values"]["policy"])
    policy["Statement"].append(
        {
            "Effect": "Allow",
            "Principal": {"Service": "sns.amazonaws.com"},
            "Action": "sqs:SendMessage",
            "Resource": queue_arn,
            "Condition": {
                "ArnEquals": {"aws:SourceArn": topic_arn},
                "StringEquals": {"aws:SourceAccount": ACCOUNT},
            },
        }
    )
    policy_item["values"]["policy"] = json.dumps(policy)
    address = "aws_sns_topic.notifications"
    subscription_address = "aws_sns_topic_subscription.to_queue"
    planned = [
        (
            address,
            "aws_sns_topic",
            {"name": "notifications", "arn": topic_arn},
        ),
        (
            subscription_address,
            "aws_sns_topic_subscription",
            {
                "protocol": "sqs",
                "topic_arn": topic_arn,
                "endpoint": queue_arn,
            },
        ),
    ]
    proposal_resources = [item.model_dump(mode="json") for item in proposal_value.resources]
    for proposal_resource in proposal_resources:
        if proposal_resource["name"] == "eventbridge_publish":
            proposal_resource["arguments"]["policy"] = policy_item["values"]["policy"]
    for resource_address, kind, values in planned:
        document["planned_values"]["root_module"]["resources"].append(
            resource(resource_address, kind, values)
        )
        document["resource_changes"].append(change(resource_address, kind))
        name = resource_address.split(".", maxsplit=1)[1]
        proposal_resources.append(
            {
                "resource_id": f"sns-{name.replace('_', '-')}",
                "resource_type": kind,
                "name": name,
                "arguments": values,
                "rationale": "Bind a separate notification topic to the same test queue.",
            }
        )

    result = evaluate(document, proposal(proposal_resources))

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW


def sqs_lambda_consumer_case(
    *, permissions=None, visibility=360, timeout=60, batch_window=0,
    unknown_timeout=False,
):
    document, proposal_value = sqs_queue_case(True)
    root_resources = document["planned_values"]["root_module"]["resources"]
    queue_arn = f"arn:aws:sqs:{REGION}:{ACCOUNT}:async-work"
    source_queue = next(item for item in root_resources if item["address"] == "aws_sqs_queue.queue")
    source_queue["values"]["visibility_timeout_seconds"] = visibility
    role_arn = f"arn:aws:iam::{ACCOUNT}:role/queue-consumer"
    role_trust = json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Principal": {"Service": "lambda.amazonaws.com"},
                    "Action": "sts:AssumeRole",
                }
            ],
        }
    )
    consumer_policy = json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": permissions
                    or [
                        "sqs:ReceiveMessage",
                        "sqs:DeleteMessage",
                        "sqs:GetQueueAttributes",
                    ],
                    "Resource": queue_arn,
                }
            ],
        }
    )
    role_address = "aws_iam_role.queue_consumer"
    policy_address = "aws_iam_role_policy.queue_consumer"
    function_address = "aws_lambda_function.queue_consumer"
    mapping_address = "aws_lambda_event_source_mapping.queue_consumer"
    values_by_resource = [
        resource(
            role_address,
            "aws_iam_role",
            {"name": "queue-consumer", "arn": role_arn, "assume_role_policy": role_trust},
        ),
        resource(
            policy_address,
            "aws_iam_role_policy",
            {"name": "queue-consumer-sqs", "role": "queue-consumer", "policy": consumer_policy},
        ),
        resource(
            function_address,
            "aws_lambda_function",
            lambda_function_values(
                function_name="queue-consumer", role=role_arn, timeout=timeout
            ),
        ),
        resource(
            mapping_address,
            "aws_lambda_event_source_mapping",
            {
                "event_source_arn": queue_arn,
                "function_name": "queue-consumer",
                "enabled": True,
                "batch_size": 1,
                "maximum_batching_window_in_seconds": batch_window,
            },
        ),
    ]
    for item in values_by_resource:
        root_resources.append(item)
        metadata = (
            {"after_unknown": {"timeout": True}}
            if unknown_timeout and item["type"] == "aws_lambda_function"
            else {}
        )
        if item["type"] == "aws_lambda_function":
            document["resource_changes"].append(
                change(item["address"], item["type"], after=item["values"], **metadata)
            )
        else:
            document["resource_changes"].append(change(item["address"], item["type"], **metadata))

    document["configuration"]["root_module"] = {
        "resources": [
            {
                "address": function_address,
                "expressions": {"role": {"references": [f"{role_address}.arn"]}},
            },
            {
                "address": policy_address,
                "expressions": {"role": {"references": [f"{role_address}.name"]}},
            },
            {
                "address": mapping_address,
                "expressions": {
                    "event_source_arn": {"references": ["aws_sqs_queue.queue.arn"]},
                    "function_name": {"references": [f"{function_address}.arn"]},
                },
            },
        ]
    }
    proposal_resources = [item.model_dump(mode="json") for item in proposal_value.resources]
    proposal_resources.extend(
        [
            {
                "resource_id": "queue-consumer-role",
                "resource_type": "aws_iam_role",
                "name": "queue_consumer",
                "arguments": {"name": "queue-consumer"},
                "rationale": "Run the queue consumer with a dedicated execution role.",
            },
            {
                "resource_id": "queue-consumer-policy",
                "resource_type": "aws_iam_role_policy",
                "name": "queue_consumer",
                "arguments": {"role": "queue-consumer"},
                "rationale": "Limit the consumer to its planned SQS queue.",
            },
            {
                "resource_id": "queue-consumer-function",
                "resource_type": "aws_lambda_function",
                "name": "queue_consumer",
                "arguments": {"function_name": "queue-consumer", "timeout": timeout},
                "rationale": "Process messages from the planned SQS queue.",
            },
            {
                "resource_id": "queue-consumer-mapping",
                "resource_type": "aws_lambda_event_source_mapping",
                "name": "queue_consumer",
                "arguments": {"batch_size": 1},
                "rationale": "Connect the queue to its same-plan consumer.",
            },
        ]
    )
    dlq_resource = next(item for item in proposal_resources if item["resource_id"] == "dead-letter")
    dlq_resource["arguments"]["name"] = "async-work-dlq"
    source_resource = next(item for item in proposal_resources if item["resource_id"] == "queue")
    source_resource["arguments"]["name"] = "async-work"
    source_resource["arguments"]["visibility_timeout_seconds"] = visibility
    return document, proposal(proposal_resources)


def test_sqs_lambda_consumer_requires_bounded_queue_retry_and_exact_role_scope():
    document, proposal_value = sqs_lambda_consumer_case()

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert not any(item.code.startswith("sqs_lambda_") for item in result.findings)


def test_sqs_lambda_consumer_can_send_to_the_same_exact_queue():
    document, proposal_value = sqs_lambda_consumer_case(permissions=[
        "sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes", "sqs:SendMessage",
    ])
    assert "sqs_lambda_consumer_scope_invalid" not in codes(evaluate(document, proposal_value))


def test_sqs_lambda_consumer_accepts_exact_planned_literal_role_only():
    document, proposal_value = sqs_lambda_consumer_case()
    function = document["configuration"]["root_module"]["resources"][0]
    role_arn = f"arn:aws:iam::{ACCOUNT}:role/queue-consumer"
    function["expressions"]["role"] = {"constant_value": role_arn}
    assert "sqs_lambda_role_unbound" not in codes(evaluate(document, proposal_value))
    function["expressions"]["role"] = {"constant_value": role_arn + "-other"}
    assert "sqs_lambda_role_unbound" in codes(evaluate(document, proposal_value))


def test_sqs_lambda_consumer_visibility_accounts_for_batch_window():
    document, proposal_value = sqs_lambda_consumer_case(
        visibility=360, timeout=60, batch_window=1
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "sqs_lambda_visibility_timeout_insufficient" in codes(result)


def test_sqs_lambda_consumer_unknown_function_timeout_fails_closed():
    document, proposal_value = sqs_lambda_consumer_case(unknown_timeout=True)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)


@pytest.mark.parametrize("visibility,timeout", [(359, 60), (0, 1), (43201, 60)])
def test_sqs_lambda_consumer_denies_insufficient_or_invalid_visibility(visibility, timeout):
    document, proposal_value = sqs_lambda_consumer_case(
        visibility=visibility, timeout=timeout
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "sqs_visibility_timeout_invalid" in codes(result) or (
        "sqs_lambda_visibility_timeout_insufficient" in codes(result)
    )


def test_sqs_lambda_consumer_denies_missing_required_permission():
    document, proposal_value = sqs_lambda_consumer_case(
        permissions=["sqs:ReceiveMessage", "sqs:GetQueueAttributes"]
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "sqs_lambda_consumer_permission_missing" in codes(result)


def test_sqs_lambda_consumer_denies_wildcard_permission_resource():
    document, proposal_value = sqs_lambda_consumer_case()
    policy = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["type"] == "aws_iam_role_policy"
    )
    policy_document = json.loads(policy["values"]["policy"])
    policy_document["Statement"][0]["Resource"] = "*"
    policy["values"]["policy"] = json.dumps(policy_document)
    change_item = next(
        item
        for item in document["resource_changes"]
        if item["type"] == "aws_iam_role_policy"
    )
    change_item["change"]["after"]["policy"] = policy["values"]["policy"]

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "sqs_lambda_consumer_scope_invalid" in codes(result)


def test_sqs_lambda_consumer_denies_unbound_mapping_references():
    document, proposal_value = sqs_lambda_consumer_case()
    mapping = document["configuration"]["root_module"]["resources"][-1]
    mapping["expressions"]["event_source_arn"]["references"] = []

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "sqs_lambda_mapping_unbound" in codes(result)


def test_sqs_redrive_policy_requires_bounded_retries_and_planned_dlq():
    document, proposal_value = sqs_queue_case(True)
    queue = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["address"] == "aws_sqs_queue.queue"
    )
    queue["values"]["redrive_policy"] = json.dumps(
        {
            "deadLetterTargetArn": f"arn:aws:sqs:{REGION}:{ACCOUNT}:outside-dlq",
            "maxReceiveCount": 3,
        }
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "sqs_redrive_policy_invalid" in codes(result)


def test_sqs_dlq_must_allow_only_its_exact_source_and_have_longer_retention():
    document, proposal_value = sqs_queue_case(True)
    dlq = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["address"] == "aws_sqs_queue.dead_letter"
    )
    dlq["values"]["redrive_allow_policy"] = json.dumps(
        {
            "redrivePermission": "byQueue",
            "sourceQueueArns": [f"arn:aws:sqs:{REGION}:{ACCOUNT}:another-source"],
        }
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "sqs_redrive_allow_source_mismatch" in codes(result)


def test_sqs_dlq_retention_must_exceed_source_retention():
    document, proposal_value = sqs_queue_case(True)
    dlq = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["address"] == "aws_sqs_queue.dead_letter"
    )
    dlq["values"]["message_retention_seconds"] = 345600

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "sqs_dlq_retention_not_longer" in codes(result)


def test_sqs_redrive_unknown_value_fails_closed():
    document, proposal_value = sqs_queue_case(
        True, after_unknown={"redrive_policy": True}
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)


def test_sqs_queue_must_belong_to_a_bounded_redrive_pair():
    document, proposal_value = sqs_queue_case(True)
    queue = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["address"] == "aws_sqs_queue.queue"
    )
    queue["values"]["redrive_policy"] = None

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "sqs_redrive_contract_missing" in codes(result)


def test_sqs_redrive_cycle_is_denied():
    document, proposal_value = sqs_queue_case(True)
    dlq = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["address"] == "aws_sqs_queue.dead_letter"
    )
    dlq["values"]["redrive_policy"] = json.dumps(
        {
            "deadLetterTargetArn": f"arn:aws:sqs:{REGION}:{ACCOUNT}:async-work",
            "maxReceiveCount": 5,
        }
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "sqs_redrive_cycle_denied" in codes(result)


@pytest.mark.parametrize(
    "unknown",
    [
        {"visibility_timeout_seconds": True},
        {"message_retention_seconds": True},
    ],
)
def test_sqs_queue_unknown_delivery_values_fail_closed(unknown):
    document, proposal_value = sqs_queue_case(True, after_unknown=unknown)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)


def cloudfront_case(
    default_behavior, ordered_behaviors=None, *, origins=None, after_unknown=None
):
    document = plan()
    arguments = {
        "default_cache_behavior": default_behavior,
        "ordered_cache_behavior": []
        if ordered_behaviors is None
        else ordered_behaviors,
        "origin": origins
        if origins is not None
        else [
            {
                "domain_name": "origin.example.com",
                "origin_id": "origin",
                "custom_origin_config": [
                    {
                        "origin_protocol_policy": "https-only",
                        "origin_ssl_protocols": ["TLSv1.2"],
                    }
                ],
            }
        ],
    }
    proposal_value = add_policy_resource(
        document,
        "aws_cloudfront_distribution",
        "cdn",
        arguments,
        after_unknown=after_unknown,
    )
    return document, proposal_value


def add_lambda_permission(document, values, **change_metadata):
    address = "aws_lambda_permission.function_access"
    document["planned_values"]["root_module"]["resources"].append(
        resource(address, "aws_lambda_permission", values)
    )
    document["resource_changes"].append(
        change(address, "aws_lambda_permission", **change_metadata)
    )
    return document


def add_api_gateway_route(document, authorization_type=_OMIT, *, after_unknown=None):
    address = "aws_apigatewayv2_route.application"
    api_address = "aws_apigatewayv2_api.application"
    integration_address = "aws_apigatewayv2_integration.application"
    document["planned_values"]["root_module"]["resources"].append(
        resource(api_address, "aws_apigatewayv2_api", {"name": "application-api", "protocol_type": "HTTP", "id": "api-123"})
    )
    document["resource_changes"].append(change(api_address, "aws_apigatewayv2_api"))
    integration_values = {
        "api_id": "api-123",
        "integration_type": "AWS_PROXY",
        "integration_uri": "arn:aws:lambda:us-east-1:123456789012:function:application",
        "id": "integration-123",
    }
    document["planned_values"]["root_module"]["resources"].append(
        resource(integration_address, "aws_apigatewayv2_integration", integration_values)
    )
    document["resource_changes"].append(
        change(integration_address, "aws_apigatewayv2_integration")
    )
    values = {
        "api_id": "api-123",
        "route_key": "GET /items",
        "target": "integrations/integration-123",
    }
    if authorization_type is not _OMIT:
        values["authorization_type"] = authorization_type
    document["planned_values"]["root_module"]["resources"].append(
        {"address": address, "mode": "managed", "type": "aws_apigatewayv2_route", "values": values}
    )
    planned_after = values.copy()
    document["resource_changes"].append(
        change(
            address,
            "aws_apigatewayv2_route",
            after=planned_after,
            after_unknown=after_unknown or {},
        )
    )
    document["configuration"]["root_module"] = {
        "resources": [
            {
                "address": address,
                "expressions": {
                    "api_id": {"references": [f"{api_address}.id"]},
                    "target": {"references": [f"{integration_address}.id"]},
                },
            }
        ]
    }
    proposal_resources = [item.model_dump(mode="json") for item in proposal().resources]
    proposal_resources.append(
        {
            "resource_id": "application-api",
            "resource_type": "aws_apigatewayv2_api",
            "name": "application",
            "arguments": {"name": "application-api", "protocol_type": "HTTP"},
            "outputs": [{"name": "id", "value_type": "string"}],
            "rationale": "Provide the API that owns the application route.",
        }
    )
    proposal_resources.append(
        {
            "resource_id": "application-integration",
            "resource_type": "aws_apigatewayv2_integration",
            "name": "application",
            "arguments": {},
            "outputs": [{"name": "id", "value_type": "resource_name"}],
            "rationale": "Connect the API route to its application handler.",
        }
    )
    proposal_resources.append(
        {
            "resource_id": "application-route",
            "resource_type": "aws_apigatewayv2_route",
            "name": "application",
            "arguments": {
                **values,
                "api_id": {
                    "kind": "resource_reference",
                    "resource_id": "application-api",
                    "output_name": "id",
                    "value_type": "string",
                },
                "target": {
                    "kind": "resource_reference",
                    "resource_id": "application-integration",
                    "output_name": "id",
                    "value_type": "resource_name",
                },
            },
            "rationale": "Route API requests to the application.",
        }
    )
    return document, proposal(proposal_resources)


def codes(result):
    return {finding.code for finding in result.findings}


def ebs_volume_policy_case(encryption_state):
    address = "aws_ebs_volume.data"
    tags = ownership_scope().tags()
    values = {"tags": tags}
    planned_after = {"tags": tags}
    after_unknown = {}
    if encryption_state == "false":
        values["encrypted"] = False
        planned_after["encrypted"] = False
    elif encryption_state == "true":
        values["encrypted"] = True
        planned_after["encrypted"] = True
    elif encryption_state == "unknown":
        values["encrypted"] = None
        planned_after["encrypted"] = None
        after_unknown = {"encrypted": True}

    resources = [
        resource(address, "aws_ebs_volume", values),
        resource("terraform_data.account_guard", "terraform_data", {"input": None}),
    ]
    changes = [
        change(
            address,
            "aws_ebs_volume",
            after=planned_after,
            after_unknown=after_unknown,
        ),
        change("terraform_data.account_guard", "terraform_data"),
    ]
    proposal_value = proposal(
        [
            {
                "resource_id": "data-volume",
                "resource_type": "aws_ebs_volume",
                "name": "data",
                "arguments": {"type": "gp3", "size": 8, "encrypted": encryption_state == "true"},
                "rationale": "Store application data on an encrypted EBS volume.",
            }
        ]
    )
    return evaluate(plan(resources, changes), proposal_value)


@pytest.mark.parametrize(
    "encryption_state,expected_finding",
    [
        ("false", "ebs_encryption_required"),
        ("missing", "ebs_encryption_required"),
        ("unknown", "policy_critical_value_unknown"),
        ("true", None),
    ],
)
def test_ebs_volume_requires_known_encryption_enabled(encryption_state, expected_finding):
    result = ebs_volume_policy_case(encryption_state)

    if expected_finding is None:
        assert "ebs_encryption_required" not in codes(result)
        assert result.verdict != PlanPolicyVerdict.DENY
    else:
        assert result.verdict == PlanPolicyVerdict.DENY
        assert expected_finding in codes(result)
        if expected_finding == "ebs_encryption_required":
            finding = next(item for item in result.findings if item.code == expected_finding)
            assert finding.message == "EBS volumes must have encryption enabled."


def test_resource_ownership_tags_are_required_for_every_aws_resource():
    document = plan()
    document["planned_values"]["root_module"]["resources"][0]["values"]["tags"].pop(
        "DavDeployWorkspace"
    )

    result = evaluate(document)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "resource_ownership_tags_missing" in codes(result)


def test_resource_ownership_mismatch_is_denied():
    document = plan()
    document["planned_values"]["root_module"]["resources"][0]["values"]["tags"][
        "DavDeployProject"
    ] = "another-project"

    result = evaluate(document)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "resource_ownership_tags_mismatch" in codes(result)


def test_unknown_resource_ownership_tag_is_denied():
    document = plan()
    document["resource_changes"][0]["change"]["after_unknown"] = {
        "tags": {"DavDeployWorkspace": True}
    }

    result = evaluate(document)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "resource_ownership_unknown" in codes(result)


def test_missing_trusted_ownership_scope_is_denied():
    result = evaluate_generated_plan_policy(
        plan(),
        proposal(),
        expected_account_id=ACCOUNT,
        expected_region=REGION,
        ownership_scope=None,
    )

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "plan_policy_input_invalid" in codes(result)


def test_secure_composed_s3_plan_is_eligible_only_for_human_review():
    result = evaluate()
    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert result.human_approval_required is True
    assert result.findings == ()


@pytest.mark.parametrize("algorithm", ["AES256", "aws:kms", "aws:kms:dsse"])
def test_s3_default_encryption_accepts_supported_algorithms(algorithm):
    document, proposal_value = plan_with_s3_default_encryption(
        s3_default_encryption(algorithm)
    )

    result = evaluate(document, proposal_value)

    assert "s3_default_encryption_algorithm_unsupported" not in codes(result)
    assert "s3_default_encryption_algorithm_unknown" not in codes(result)


def test_planned_s3_bucket_requires_one_same_plan_encryption_configuration():
    document = plan()
    document["planned_values"]["root_module"]["resources"] = [
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item.get("type") != "aws_s3_bucket_server_side_encryption_configuration"
    ]
    document["resource_changes"] = [
        item
        for item in document["resource_changes"]
        if item.get("type") != "aws_s3_bucket_server_side_encryption_configuration"
    ]
    proposal_resources = [
        item.model_dump(mode="json")
        for item in proposal().resources
        if item.resource_id != "bucket-encryption"
    ]

    result = evaluate(document, proposal(proposal_resources))

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "s3_default_encryption_configuration_missing" in codes(result)


@pytest.mark.parametrize(
    "rule",
    [
        [],
        [{"apply_server_side_encryption_by_default": []}],
        [
            {"apply_server_side_encryption_by_default": [{"sse_algorithm": "AES256"}]},
            {"apply_server_side_encryption_by_default": [{"sse_algorithm": "aws:kms"}]},
        ],
        [{"apply_server_side_encryption_by_default": [{"sse_algorithm": None}]}],
    ],
)
def test_s3_default_encryption_requires_one_complete_known_rule(rule):
    document, proposal_value = plan_with_s3_default_encryption(rule)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert {
        "s3_default_encryption_configuration_incomplete",
        "s3_default_encryption_algorithm_unknown",
    } & codes(result)


def test_s3_default_encryption_rejects_unsupported_algorithm_without_echoing_value():
    marker = "private-unapproved-encryption-marker"
    document, proposal_value = plan_with_s3_default_encryption(
        s3_default_encryption(marker)
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "s3_default_encryption_algorithm_unsupported" in codes(result)
    assert marker not in repr(result)


def test_s3_default_encryption_rejects_duplicate_configurations():
    document = plan()
    duplicate_address = (
        "aws_s3_bucket_server_side_encryption_configuration.duplicate"
    )
    document["planned_values"]["root_module"]["resources"].append(
        resource(
            duplicate_address,
            "aws_s3_bucket_server_side_encryption_configuration",
            {"bucket": "private-plan-bucket", "rule": s3_default_encryption()},
        )
    )
    document["resource_changes"].append(
        change(duplicate_address, "aws_s3_bucket_server_side_encryption_configuration")
    )
    proposal_resources = [
        item.model_dump(mode="json") for item in proposal().resources
    ]
    proposal_resources.append(
        {
            "resource_id": "duplicate-encryption",
            "resource_type": "aws_s3_bucket_server_side_encryption_configuration",
            "name": "duplicate",
            "arguments": {
                "bucket": "private-plan-bucket",
                "rule": s3_default_encryption(),
            },
            "rationale": "Duplicate encryption configuration regression.",
        }
    )

    result = evaluate(document, proposal(proposal_resources))

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "s3_default_encryption_configuration_ambiguous" in codes(result)


def test_s3_default_encryption_reference_cannot_override_conflicting_bucket_identity():
    document, proposal_value = plan_with_s3_default_encryption(
        s3_default_encryption(), configured_bucket="another-plan-bucket"
    )
    document["configuration"]["root_module"] = {
        "resources": [
            {
                "address": "aws_s3_bucket_server_side_encryption_configuration.encryption",
                "expressions": {"bucket": {"references": ["aws_s3_bucket.bucket.id"]}},
            }
        ]
    }

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "s3_default_encryption_configuration_missing" in codes(result)


def test_planned_s3_bucket_requires_bucket_owner_enforced_controls():
    result = evaluate()

    assert "s3_ownership_controls_missing" not in codes(result)
    assert "s3_object_ownership_unsupported" not in codes(result)


def test_s3_ownership_controls_require_one_same_plan_resource():
    document = plan()
    document["planned_values"]["root_module"]["resources"] = [
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item.get("type") != "aws_s3_bucket_ownership_controls"
    ]
    document["resource_changes"] = [
        item
        for item in document["resource_changes"]
        if item.get("type") != "aws_s3_bucket_ownership_controls"
    ]
    proposal_resources = [
        item.model_dump(mode="json")
        for item in proposal().resources
        if item.resource_id != "bucket-ownership"
    ]

    result = evaluate(document, proposal(proposal_resources))

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "s3_ownership_controls_missing" in codes(result)


@pytest.mark.parametrize("ownership", ["BucketOwnerPreferred", "ObjectWriter"])
def test_s3_ownership_controls_reject_acl_enabled_modes(ownership):
    document, proposal_value = plan_with_s3_ownership_control(
        s3_ownership_control(ownership)
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "s3_object_ownership_unsupported" in codes(result)


@pytest.mark.parametrize("rule", [[], [{"object_ownership": None}], [{"object_ownership": "BucketOwnerEnforced"}, {"object_ownership": "ObjectWriter"}]])
def test_s3_ownership_controls_reject_incomplete_or_unknown_rules(rule):
    document, proposal_value = plan_with_s3_ownership_control(rule)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert {
        "s3_ownership_controls_incomplete",
        "s3_object_ownership_unknown",
    } & codes(result)


def test_s3_ownership_controls_reject_duplicate_resources():
    document = plan()
    duplicate_address = "aws_s3_bucket_ownership_controls.duplicate"
    document["planned_values"]["root_module"]["resources"].append(
        resource(
            duplicate_address,
            "aws_s3_bucket_ownership_controls",
            {"bucket": "private-plan-bucket", "rule": s3_ownership_control()},
        )
    )
    document["resource_changes"].append(
        change(duplicate_address, "aws_s3_bucket_ownership_controls")
    )
    proposal_resources = [
        item.model_dump(mode="json") for item in proposal().resources
    ]
    proposal_resources.append(
        {
            "resource_id": "duplicate-ownership",
            "resource_type": "aws_s3_bucket_ownership_controls",
            "name": "duplicate",
            "arguments": {
                "bucket": "private-plan-bucket",
                "rule": s3_ownership_control(),
            },
            "rationale": "Duplicate ownership-controls regression.",
        }
    )

    result = evaluate(document, proposal(proposal_resources))

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "s3_ownership_controls_ambiguous" in codes(result)


def test_s3_ownership_reference_cannot_override_conflicting_bucket_identity():
    document, proposal_value = plan_with_s3_ownership_control(
        s3_ownership_control(), configured_bucket="another-plan-bucket"
    )
    document["configuration"]["root_module"] = {
        "resources": [
            {
                "address": "aws_s3_bucket_ownership_controls.ownership",
                "expressions": {"bucket": {"references": ["aws_s3_bucket.bucket.id"]}},
            }
        ]
    }

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "s3_ownership_controls_missing" in codes(result)


def test_unknown_s3_ownership_rule_is_denied():
    document = plan()
    ownership_change = next(
        item
        for item in document["resource_changes"]
        if item.get("type") == "aws_s3_bucket_ownership_controls"
    )
    ownership_change["change"]["after_unknown"] = {"rule": True}

    result = evaluate(document)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)


@pytest.mark.parametrize(
    ("kind", "options"),
    [
        (
            "aws_instance",
            {"http_endpoint": "enabled", "http_tokens": "required"},
        ),
        (
            "aws_launch_template",
            [{"http_endpoint": "enabled", "http_tokens": "required"}],
        ),
        (
            "aws_launch_configuration",
            [{"http_endpoint": "enabled", "http_tokens": "required"}],
        ),
    ],
)
def test_ec2_metadata_access_requires_imdsv2_tokens(kind, options):
    document = plan()
    proposal_value = add_policy_resource(
        document, kind, "secure_compute", {"metadata_options": options}
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert not any(code.startswith("instance_metadata_") for code in codes(result))


@pytest.mark.parametrize("kind", ["aws_instance", "aws_launch_template"])
def test_ec2_metadata_endpoint_may_be_explicitly_disabled(kind):
    document = plan()
    proposal_value = add_policy_resource(
        document,
        kind,
        "metadata_disabled",
        {
            "metadata_options": {
                "http_endpoint": "disabled",
                "http_tokens": "optional",
            }
        },
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert not any(code.startswith("instance_metadata_") for code in codes(result))


@pytest.mark.parametrize("kind", ["aws_instance", "aws_launch_template"])
def test_ec2_metadata_endpoint_with_optional_tokens_is_denied(kind):
    document = plan()
    proposal_value = add_policy_resource(
        document,
        kind,
        "imdsv1_compatible",
        {
            "metadata_options": {
                "http_endpoint": "enabled",
                "http_tokens": "optional",
            }
        },
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "instance_metadata_v2_required" in codes(result)


def test_regional_ec2_metadata_defaults_must_require_imdsv2():
    document = plan()
    proposal_value = add_policy_resource(
        document,
        "aws_ec2_instance_metadata_defaults",
        "regional_defaults",
        {"region": REGION, "http_tokens": "required"},
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert "instance_metadata_defaults_require_v2" not in codes(result)


@pytest.mark.parametrize("tokens", ["optional", "no_preference"])
def test_regional_ec2_metadata_defaults_that_do_not_require_imdsv2_are_denied(tokens):
    document = plan()
    proposal_value = add_policy_resource(
        document,
        "aws_ec2_instance_metadata_defaults",
        "regional_defaults",
        {"region": REGION, "http_tokens": tokens},
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "instance_metadata_defaults_require_v2" in codes(result)


def eks_node_group_case(*, metadata_tokens="required", launch_template_references=None):
    document = plan()
    template_address = "aws_launch_template.eks_nodes"
    node_group_address = "aws_eks_node_group.app_nodes"
    template_values = {
        "name": "app-nodes",
        "metadata_options": [
            {"http_endpoint": "enabled", "http_tokens": metadata_tokens}
        ],
    }
    node_group_values = {
        "cluster_name": "app-cluster",
        "node_group_name": "app-nodes",
        "launch_template": [{"id": "lt-0123456789abcdef0", "version": "1"}],
    }
    document["planned_values"]["root_module"]["resources"].extend(
        [
            resource(template_address, "aws_launch_template", template_values),
            resource(node_group_address, "aws_eks_node_group", node_group_values),
        ]
    )
    document["resource_changes"].extend(
        [
            change(template_address, "aws_launch_template"),
            change(node_group_address, "aws_eks_node_group"),
        ]
    )
    references = (
        [f"{template_address}.id", template_address]
        if launch_template_references is None
        else launch_template_references
    )
    document["configuration"]["root_module"] = {
        "resources": [
            {"address": template_address, "expressions": {}},
            {
                "address": node_group_address,
                "expressions": {"launch_template": {"references": references}},
            },
        ]
    }
    resources = [item.model_dump(mode="json") for item in proposal().resources]
    resources.extend(
        [
            {
                "resource_id": "eks-nodes-template",
                "resource_type": "aws_launch_template",
                "name": "eks_nodes",
                "arguments": template_values,
                "rationale": "Use IMDSv2 for managed Kubernetes nodes.",
            },
            {
                "resource_id": "eks-node-group",
                "resource_type": "aws_eks_node_group",
                "name": "app_nodes",
                "arguments": node_group_values,
                "rationale": "Run the application on managed Kubernetes nodes.",
            },
        ]
    )
    return document, proposal(resources)


def test_eks_node_group_requires_same_plan_launch_template_with_imdsv2():
    document, proposal_value = eks_node_group_case()

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "eks_supported_shape_incomplete" in codes(result)
    assert "eks_node_metadata_unverifiable" not in codes(result)
    assert "instance_metadata_v2_required" not in codes(result)


@pytest.mark.parametrize(
    "references",
    [[], ["aws_launch_template.external.id"], ["aws_launch_template.eks_nodes.id", "aws_launch_template.other.id"]],
)
def test_eks_node_group_without_one_same_plan_template_reference_is_denied(references):
    document, proposal_value = eks_node_group_case(launch_template_references=references)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "eks_supported_shape_incomplete" in codes(result)
    assert "eks_node_metadata_unverifiable" in codes(result)


def test_eks_node_group_with_launch_template_that_allows_imdsv1_is_denied():
    document, proposal_value = eks_node_group_case(metadata_tokens="optional")

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "instance_metadata_v2_required" in codes(result)


def eks_cluster_case(*, cluster_updates=None, node_updates=None, references=None, unknowns=None):
    document = plan()
    cluster_address = "aws_eks_cluster.app"
    node_address = "aws_eks_node_group.system"
    cluster_role_address = "aws_iam_role.cluster"
    node_role_address = "aws_iam_role.nodes"
    template_address = "aws_launch_template.nodes"
    cluster_role_arn = f"arn:aws:iam::{ACCOUNT}:role/eks-cluster"
    node_role_arn = f"arn:aws:iam::{ACCOUNT}:role/eks-nodes"
    subnets = ["subnet-11111111", "subnet-22222222"]
    cluster_values = {
        "name": "app-cluster",
        "role_arn": cluster_role_arn,
        "version": "1.36",
        "enabled_cluster_log_types": [
            "api",
            "audit",
            "authenticator",
            "controllerManager",
            "scheduler",
        ],
        "vpc_config": [
            {
                "subnet_ids": subnets,
                "endpoint_public_access": False,
                "endpoint_private_access": True,
                "public_access_cidrs": [],
            }
        ],
    }
    cluster_values.update(cluster_updates or {})
    node_values = {
        "cluster_name": "app-cluster",
        "node_role_arn": node_role_arn,
        "subnet_ids": subnets,
        "instance_types": ["t3.medium"],
        "capacity_type": "ON_DEMAND",
        "scaling_config": [{"min_size": 2, "desired_size": 2, "max_size": 3}],
        "launch_template": [{"id": "lt-0123456789abcdef0", "version": "1"}],
        "remote_access": [],
    }
    node_values.update(node_updates or {})
    cluster_trust = json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": "sts:AssumeRole",
                    "Principal": {"Service": "eks.amazonaws.com"},
                }
            ],
        }
    )
    node_trust = json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": "sts:AssumeRole",
                    "Principal": {"Service": "ec2.amazonaws.com"},
                }
            ],
        }
    )
    template_values = {
        "name_prefix": "app-nodes-",
        "metadata_options": [
            {
                "http_endpoint": "enabled",
                "http_tokens": "required",
                "http_put_response_hop_limit": 1,
            }
        ],
    }
    planned = [
        resource(cluster_address, "aws_eks_cluster", cluster_values),
        resource(node_address, "aws_eks_node_group", node_values),
        resource(
            cluster_role_address,
            "aws_iam_role",
            {"name": "eks-cluster", "arn": cluster_role_arn, "assume_role_policy": cluster_trust},
        ),
        resource(
            node_role_address,
            "aws_iam_role",
            {"name": "eks-nodes", "arn": node_role_arn, "assume_role_policy": node_trust},
        ),
        resource(template_address, "aws_launch_template", template_values),
    ]
    changes = [
        change(cluster_address, "aws_eks_cluster", after_unknown=(unknowns or {}).get("cluster", {})),
        change(node_address, "aws_eks_node_group", after_unknown=(unknowns or {}).get("node", {})),
        change(cluster_role_address, "aws_iam_role"),
        change(node_role_address, "aws_iam_role"),
        change(template_address, "aws_launch_template"),
    ]
    document["planned_values"]["root_module"]["resources"].extend(planned)
    document["resource_changes"].extend(changes)
    refs = references or {
        "cluster_role": [f"{cluster_role_address}.arn"],
        "cluster_name": [f"{cluster_address}.name"],
        "node_role": [f"{node_role_address}.arn"],
        "launch_template": [f"{template_address}.id"],
    }
    document["configuration"]["root_module"] = {
        "resources": [
            {"address": cluster_address, "expressions": {"role_arn": {"references": refs["cluster_role"]}}},
            {
                "address": node_address,
                "expressions": {
                    "cluster_name": {"references": refs["cluster_name"]},
                    "node_role_arn": {"references": refs["node_role"]},
                    "launch_template": {"references": refs["launch_template"]},
                },
            },
            {"address": cluster_role_address, "expressions": {}},
            {"address": node_role_address, "expressions": {}},
            {"address": template_address, "expressions": {}},
        ]
    }
    proposal_resources = [
        {
            "resource_id": resource_id,
            "resource_type": resource_type,
            "name": name,
            "arguments": values,
            "rationale": rationale,
        }
        for resource_id, resource_type, name, values, rationale in (
            ("eks-cluster", "aws_eks_cluster", "app", cluster_values, "Private Kubernetes control plane."),
            ("eks-nodes", "aws_eks_node_group", "system", node_values, "Bounded managed worker nodes."),
            ("eks-cluster-role", "aws_iam_role", "cluster", {"name": "eks-cluster"}, "EKS control-plane role."),
            ("eks-node-role", "aws_iam_role", "nodes", {"name": "eks-nodes"}, "EKS worker role."),
            ("eks-node-template", "aws_launch_template", "nodes", template_values, "Require IMDSv2 on worker nodes."),
        )
    ]
    proposal_resources = proposal().model_dump(mode="json")["resources"] + proposal_resources
    return document, proposal(proposal_resources)


def test_eks_cluster_accepts_private_logged_bounded_supported_shape():
    document, proposal_value = eks_cluster_case()

    result = evaluate(document, proposal_value)

    assert result.verdict != PlanPolicyVerdict.DENY
    assert not any(code.startswith("eks_") for code in codes(result))
    assert "eks_node_metadata_unverifiable" not in codes(result)
    assert "instance_metadata_v2_required" not in codes(result)


@pytest.mark.parametrize(
    ("cluster_updates", "expected_code"),
    [
        ({"version": "1.31"}, "eks_kubernetes_version_out_of_support_window"),
        ({"version": "not-a-version"}, "eks_kubernetes_version_out_of_support_window"),
        ({"enabled_cluster_log_types": ["api"]}, "eks_control_plane_logging_incomplete"),
        (
            {"vpc_config": [{"subnet_ids": ["subnet-11111111"], "endpoint_public_access": False, "endpoint_private_access": True, "public_access_cidrs": []}]},
            "eks_subnet_set_invalid",
        ),
        (
            {"vpc_config": [{"subnet_ids": ["subnet-11111111", "subnet-22222222"], "endpoint_public_access": True, "endpoint_private_access": True, "public_access_cidrs": ["203.0.113.1/32"]}]},
            "eks_public_endpoint_denied",
        ),
    ],
)
def test_eks_cluster_rejects_unsupported_control_plane_settings(cluster_updates, expected_code):
    document, proposal_value = eks_cluster_case(cluster_updates=cluster_updates)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert expected_code in codes(result)


@pytest.mark.parametrize(
    ("node_updates", "expected_code"),
    [
        ({"scaling_config": [{"min_size": 1, "desired_size": 4, "max_size": 4}]}, "eks_node_scaling_out_of_bounds"),
        ({"instance_types": ["m7i.large"]}, "eks_node_instance_type_unsupported"),
        ({"capacity_type": "SPOT"}, "eks_node_capacity_type_unsupported"),
        ({"remote_access": [{"ec2_ssh_key": "unsafe"}]}, "eks_node_remote_access_denied"),
        ({"subnet_ids": ["subnet-other"]}, "eks_node_subnet_binding_invalid"),
    ],
)
def test_eks_node_group_rejects_unbounded_or_unsupported_settings(node_updates, expected_code):
    document, proposal_value = eks_cluster_case(node_updates=node_updates)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert expected_code in codes(result)


@pytest.mark.parametrize(
    ("references", "expected_code"),
    [
        ({"cluster_name": [], "cluster_role": ["aws_iam_role.external.arn"], "node_role": ["aws_iam_role.nodes.arn"], "launch_template": ["aws_launch_template.nodes.id"]}, "eks_node_cluster_unbound"),
        ({"cluster_name": ["aws_eks_cluster.other.name"], "cluster_role": ["aws_iam_role.cluster.arn"], "node_role": ["aws_iam_role.nodes.arn"], "launch_template": ["aws_launch_template.nodes.id"]}, "eks_node_cluster_unbound"),
        ({"cluster_name": ["aws_eks_cluster.app.name"], "cluster_role": ["aws_iam_role.external.arn"], "node_role": ["aws_iam_role.nodes.arn"], "launch_template": ["aws_launch_template.nodes.id"]}, "eks_cluster_role_unbound"),
        ({"cluster_name": ["aws_eks_cluster.app.name"], "cluster_role": ["aws_iam_role.cluster.arn"], "node_role": ["aws_iam_role.external.arn"], "launch_template": ["aws_launch_template.nodes.id"]}, "eks_node_role_unbound"),
        ({"cluster_name": ["aws_eks_cluster.app.name"], "cluster_role": ["aws_iam_role.cluster.arn"], "node_role": ["aws_iam_role.nodes.arn"], "launch_template": []}, "eks_node_launch_template_unbound"),
    ],
)
def test_eks_cluster_requires_same_plan_resource_bindings(references, expected_code):
    document, proposal_value = eks_cluster_case(references=references)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert expected_code in codes(result)


def test_eks_cluster_unknown_version_is_denied_without_echoing_values():
    document, proposal_value = eks_cluster_case(
        unknowns={"cluster": {"version": True}},
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "eks_plan_value_unknown" in codes(result)


def test_eks_cluster_findings_do_not_echo_customer_values():
    document, proposal_value = eks_cluster_case(cluster_updates={"version": "customer-version-marker"})

    result = evaluate(document, proposal_value)

    assert "eks_kubernetes_version_out_of_support_window" in codes(result)
    assert "customer-version-marker" not in repr(result)


def autoscaling_case(
    *,
    group_values=None,
    template_values=None,
    launch_template_references=None,
    include_second_template=False,
):
    document = plan()
    template_address = "aws_launch_template.web"
    second_template_address = "aws_launch_template.worker"
    group_address = "aws_autoscaling_group.web"
    ami_address = "data.aws_ami.al2023"
    template = {
        "image_id": "ami-0123456789abcdef0",
        "instance_type": "t3.micro",
        "instance_market_options": None,
        "block_device_mappings": [
            {
                "device_name": "/dev/xvda",
                "ebs": [
                    {
                        "delete_on_termination": "true",
                        "encrypted": "true",
                        "volume_size": 8,
                        "volume_type": "gp3",
                    }
                ],
            }
        ],
        "metadata_options": [
            {"http_endpoint": "enabled", "http_tokens": "required"}
        ],
    }
    template.update(template_values or {})
    group = {
        "min_size": 1,
        "desired_capacity": 1,
        "max_size": 3,
        "launch_template": [{"id": "lt-0123456789abcdef0", "version": "1"}],
        "launch_configuration": None,
        "mixed_instances_policy": None,
    }
    group.update(group_values or {})
    ami_source = {
        "address": ami_address,
        "mode": "data",
        "type": "aws_ami",
        "values": {"id": template["image_id"], "root_device_name": "/dev/xvda"},
    }
    ami_change = change(ami_address, "aws_ami", actions=("read",))
    ami_change["mode"] = "data"
    planned_templates = [resource(template_address, "aws_launch_template", template)]
    template_changes = [change(template_address, "aws_launch_template")]
    if include_second_template:
        planned_templates.append(
            resource(second_template_address, "aws_launch_template", template)
        )
        template_changes.append(change(second_template_address, "aws_launch_template"))
    document["planned_values"]["root_module"]["resources"].extend(
        [ami_source, *planned_templates, resource(group_address, "aws_autoscaling_group", group)]
    )
    document["resource_changes"].extend(
        [ami_change, *template_changes, change(group_address, "aws_autoscaling_group")]
    )
    references = (
        [f"{template_address}.id", f"{template_address}.latest_version"]
        + (
            [f"{second_template_address}.id", f"{second_template_address}.latest_version"]
            if include_second_template
            else []
        )
        if launch_template_references is None
        else launch_template_references
    )
    configured_template_resources = [
        {
            "address": template_address,
            "expressions": {
                "image_id": {"references": [f"{ami_address}.id"]},
                "block_device_mappings": [
                    {"device_name": {"references": [f"{ami_address}.root_device_name"]}}
                ],
            },
        },
        {"address": ami_address, "mode": "data", "type": "aws_ami", "expressions": {}},
    ]
    if include_second_template:
        configured_template_resources.append(
            {
                "address": second_template_address,
                "expressions": {
                    "image_id": {"references": [f"{ami_address}.id"]},
                    "block_device_mappings": [
                        {"device_name": {"references": [f"{ami_address}.root_device_name"]}}
                    ],
                },
            }
        )
    document["configuration"]["root_module"] = {
        "resources": [
            *configured_template_resources,
            {
                "address": group_address,
                "expressions": {"launch_template": {"references": references}},
            },
        ],
        "module_calls": {},
    }
    proposal_resources = [item.model_dump(mode="json") for item in proposal().resources]
    proposal_resources.append(
        {
            "resource_id": "web-template",
            "resource_type": "aws_launch_template",
            "name": "web",
            "arguments": template,
            "rationale": "Use a bounded, metadata-protected web instance profile.",
        }
    )
    if include_second_template:
        proposal_resources.append(
            {
                "resource_id": "worker-template",
                "resource_type": "aws_launch_template",
                "name": "worker",
                "arguments": template,
                "rationale": "Provide a second template for the negative binding test.",
            }
        )
    proposal_resources.append(
        {
            "resource_id": "web-asg",
            "resource_type": "aws_autoscaling_group",
            "name": "web",
            "arguments": group,
            "rationale": "Keep web capacity within the reviewed small-instance limit.",
        }
    )
    return document, proposal(proposal_resources)


def test_autoscaling_group_accepts_bounded_same_plan_latest_version_template():
    document, proposal_value = autoscaling_case()

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert not any(code.startswith("autoscaling_") for code in codes(result))


@pytest.mark.parametrize(
    "group_values",
    [
        {"min_size": -1},
        {"min_size": 2, "desired_capacity": 1},
        {"max_size": 4},
        {"desired_capacity": 4, "max_size": 4},
        {"min_size": None},
        {"desired_capacity": None},
        {"max_size": None},
    ],
)
def test_autoscaling_capacity_must_be_known_and_at_most_three(group_values):
    document, proposal_value = autoscaling_case(group_values=group_values)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "autoscaling_capacity_out_of_bounds" in codes(result)


@pytest.mark.parametrize(
    "references",
    [
        [],
        ["aws_launch_template.external.id", "aws_launch_template.external.latest_version"],
        ["aws_launch_template.web.id"],
        ["aws_launch_template.web.id", "aws_launch_template.web.latest_version", "aws_launch_template.other.id"],
    ],
)
def test_autoscaling_requires_exact_same_plan_launch_template_version(references):
    document, proposal_value = autoscaling_case(launch_template_references=references)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "autoscaling_launch_template_unverifiable" in codes(result)


def test_autoscaling_rejects_multiple_same_plan_launch_templates():
    document, proposal_value = autoscaling_case(include_second_template=True)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "autoscaling_launch_template_unverifiable" in codes(result)


@pytest.mark.parametrize("version", ["$Latest", "$Default"])
def test_autoscaling_rejects_dynamic_launch_template_versions(version):
    document, proposal_value = autoscaling_case(
        group_values={"launch_template": [{"id": "lt-0123456789abcdef0", "version": version}]}
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "autoscaling_launch_template_unverifiable" in codes(result)


@pytest.mark.parametrize(
    ("template_values", "expected_code"),
    [
        ({"image_id": "unknown"}, "autoscaling_ami_unknown"),
        ({"instance_type": "t3.small"}, "autoscaling_instance_type_unsupported"),
        ({"metadata_options": [{"http_endpoint": "enabled", "http_tokens": "optional"}]}, "instance_metadata_v2_required"),
    ],
)
def test_autoscaling_template_requires_known_ami_t3_micro_and_imdsv2(
    template_values, expected_code
):
    document, proposal_value = autoscaling_case(template_values=template_values)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert expected_code in codes(result)


@pytest.mark.parametrize(
    "mappings",
    [
        None,
        [],
        [{"device_name": "/dev/xvda", "ebs": [{"encrypted": "true"}]}] * 2,
        [{"device_name": "/dev/xvda", "ebs": [{"encrypted": "true"}] * 2}],
        [{"device_name": "/dev/sda1", "ebs": [{"encrypted": "true"}]}],
    ],
)
def test_autoscaling_root_volume_requires_one_verifiable_root_mapping(mappings):
    document, proposal_value = autoscaling_case(
        template_values={"block_device_mappings": mappings}
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "autoscaling_root_volume_unverifiable" in codes(result)


def test_autoscaling_root_volume_unknown_is_denied():
    document, proposal_value = autoscaling_case(
        template_values={"block_device_mappings": None}
    )
    template_change = next(
        item
        for item in document["resource_changes"]
        if item.get("type") == "aws_launch_template"
    )
    template_change["change"]["after_unknown"]["block_device_mappings"] = True

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "autoscaling_root_volume_unverifiable" in codes(result)


def test_autoscaling_root_volume_critical_unknown_metadata_is_denied():
    document, proposal_value = autoscaling_case()
    template_change = next(
        item
        for item in document["resource_changes"]
        if item.get("type") == "aws_launch_template"
    )
    template_change["change"]["after_unknown"]["block_device_mappings"] = [
        {"ebs": [{"encrypted": True}]}
    ]

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "autoscaling_root_volume_unverifiable" in codes(result)


def test_autoscaling_root_device_must_match_same_plan_ami_metadata():
    document, proposal_value = autoscaling_case()
    ami_source = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item.get("type") == "aws_ami"
    )
    ami_source["values"]["root_device_name"] = "/dev/sda1"

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "autoscaling_root_device_unverifiable" in codes(result)


def test_autoscaling_root_device_uses_refreshed_prior_state_ami_metadata():
    document, proposal_value = autoscaling_case()
    planned_resources = document["planned_values"]["root_module"]["resources"]
    ami_source = next(item for item in planned_resources if item.get("type") == "aws_ami")
    planned_resources.remove(ami_source)
    document["prior_state"] = {
        "values": {"root_module": {"resources": [ami_source], "child_modules": []}}
    }
    document["resource_changes"] = [
        item for item in document["resource_changes"] if item.get("type") != "aws_ami"
    ]

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert not any(code.startswith("autoscaling_") for code in codes(result))


def test_autoscaling_planned_ami_metadata_takes_precedence_over_prior_state():
    document, proposal_value = autoscaling_case()
    planned_ami = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item.get("type") == "aws_ami"
    )
    stale_ami = {**planned_ami, "values": dict(planned_ami["values"])}
    stale_ami["values"]["root_device_name"] = "/dev/sda1"
    document["prior_state"] = {
        "values": {"root_module": {"resources": [stale_ami], "child_modules": []}}
    }

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert not any(code.startswith("autoscaling_") for code in codes(result))


def test_autoscaling_image_and_root_mapping_must_share_ami_source():
    document, proposal_value = autoscaling_case()
    template_config = next(
        item
        for item in document["configuration"]["root_module"]["resources"]
        if item.get("address") == "aws_launch_template.web"
    )
    template_config["expressions"]["image_id"] = {"references": ["var.ami_id"]}

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "autoscaling_root_device_unverifiable" in codes(result)


def test_autoscaling_root_device_unknown_ami_metadata_is_denied():
    document, proposal_value = autoscaling_case()
    ami_change = next(
        item
        for item in document["resource_changes"]
        if item.get("type") == "aws_ami"
    )
    ami_change["change"]["after_unknown"]["root_device_name"] = True

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "autoscaling_root_device_unverifiable" in codes(result)


def test_autoscaling_root_volume_allows_unknown_optional_provider_defaults():
    document, proposal_value = autoscaling_case()
    template_change = next(
        item
        for item in document["resource_changes"]
        if item.get("type") == "aws_launch_template"
    )
    template_change["change"]["after_unknown"]["block_device_mappings"] = [
        {
            "ebs": [
                {
                    "iops": True,
                    "throughput": True,
                    "volume_initialization_rate": True,
                }
            ]
        }
    ]

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert not any(code.startswith("autoscaling_") for code in codes(result))


@pytest.mark.parametrize(
    "ebs_overrides",
    [
        {"encrypted": "false"},
        {"delete_on_termination": "false"},
        {"volume_type": "gp2"},
        {"volume_size": 9},
    ],
)
def test_autoscaling_root_volume_requires_encryption_and_bounded_storage(ebs_overrides):
    mapping = {
        "device_name": "/dev/xvda",
        "ebs": [
            {
                "delete_on_termination": "true",
                "encrypted": "true",
                "volume_size": 8,
                "volume_type": "gp3",
                **ebs_overrides,
            }
        ],
    }
    document, proposal_value = autoscaling_case(
        template_values={"block_device_mappings": [mapping]}
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "autoscaling_root_volume_unsafe" in codes(result)


@pytest.mark.parametrize("field", ["encrypted", "delete_on_termination", "volume_type", "volume_size"])
def test_autoscaling_root_volume_rejects_unknown_critical_settings(field):
    mapping = {
        "device_name": "/dev/xvda",
        "ebs": [
            {
                "delete_on_termination": "true",
                "encrypted": "true",
                "volume_size": 8,
                "volume_type": "gp3",
            }
        ],
    }
    mapping["ebs"][0][field] = None
    document, proposal_value = autoscaling_case(
        template_values={"block_device_mappings": [mapping]}
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "autoscaling_root_volume_unverifiable" in codes(result)


@pytest.mark.parametrize(
    "group_values",
    [
        {"launch_configuration": "legacy-config"},
        {"mixed_instances_policy": [{"instances_distribution": {}}]},
    ],
)
def test_autoscaling_rejects_unsupported_launch_shapes(group_values):
    document, proposal_value = autoscaling_case(group_values=group_values)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "autoscaling_profile_unsupported" in codes(result)


def test_autoscaling_findings_do_not_echo_plan_values():
    private_value = "ami-private-marker"
    document, proposal_value = autoscaling_case(
        template_values={"image_id": private_value, "instance_type": "private-type-marker"}
    )

    result = evaluate(document, proposal_value)
    finding_text = json.dumps([finding.__dict__ for finding in result.findings])

    assert result.verdict == PlanPolicyVerdict.DENY
    assert private_value not in finding_text
    assert "private-type-marker" not in finding_text


def test_configured_resource_lookup_includes_child_modules():
    document = plan(
        configuration={
            "root_module": {
                "resources": [],
                "module_calls": {
                    "eks": {
                        "module": {
                            "resources": [
                                {
                                    "address": "module.eks.aws_eks_node_group.nodes",
                                    "expressions": {},
                                }
                            ],
                            "module_calls": {},
                        }
                    }
                },
            }
        }
    )

    assert "module.eks.aws_eks_node_group.nodes" in _configured_resources(document)
    assert _reference_targets_resource(
        "aws_launch_template.nodes.id",
        "module.eks.aws_launch_template.nodes",
        "aws_launch_template",
    )
    assert _reference_targets_resource(
        "aws_launch_template.nodes",
        "module.eks.aws_launch_template.nodes",
        "aws_launch_template",
    )


@pytest.mark.parametrize(
    "options",
    [None, [], [{"http_endpoint": "enabled"}, {"http_endpoint": "disabled"}]],
)
def test_malformed_or_missing_ec2_metadata_options_are_denied(options):
    document = plan()
    proposal_value = add_policy_resource(
        document,
        "aws_instance",
        "unknown_metadata",
        {"metadata_options": options},
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "instance_metadata_options_unknown" in codes(result)


@pytest.mark.parametrize(
    "kind",
    [
        "aws_instance",
        "aws_launch_template",
        "aws_launch_configuration",
        "aws_ec2_instance_metadata_defaults",
    ],
)
def test_unknown_ec2_metadata_token_requirement_is_denied(kind):
    document = plan()
    options = (
        {"http_tokens": "required"}
        if kind == "aws_ec2_instance_metadata_defaults"
        else {
            "metadata_options": [
                {"http_endpoint": "enabled", "http_tokens": "required"}
            ]
        }
    )
    unknown = (
        {"http_tokens": True}
        if kind == "aws_ec2_instance_metadata_defaults"
        else {"metadata_options": [{"http_tokens": True}]}
    )
    proposal_value = add_policy_resource(
        document,
        kind,
        "unknown_tokens",
        options,
        after_unknown=unknown,
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)


@pytest.mark.parametrize(
    "flag",
    ["block_public_acls", "block_public_policy", "ignore_public_acls", "restrict_public_buckets"],
)
def test_s3_public_access_must_be_blocked_in_all_four_settings(flag):
    document = plan()
    document["planned_values"]["root_module"]["resources"][1]["values"][flag] = False
    assert "s3_public_access_block_incomplete" in codes(evaluate(document))


def test_missing_s3_public_access_block_is_denied():
    document = plan()
    document["planned_values"]["root_module"]["resources"].pop(1)
    document["resource_changes"].pop(1)
    result = evaluate(document)
    assert result.verdict == PlanPolicyVerdict.DENY
    assert "s3_public_access_block_missing" in codes(result)
    assert "plan_resource_inventory_mismatch" in codes(result)


@pytest.mark.parametrize("acl", ["public-read", "public-read-write", "authenticated-read"])
def test_public_s3_acl_is_denied(acl):
    document = plan()
    document["planned_values"]["root_module"]["resources"].append(
        resource("aws_s3_bucket_acl.bucket_acl", "aws_s3_bucket_acl", {"acl": acl})
    )
    return_resource = change("aws_s3_bucket_acl.bucket_acl", "aws_s3_bucket_acl")
    document["resource_changes"].append(return_resource)
    result = evaluate(document)
    assert "s3_public_acl" in codes(result)


def test_public_s3_policy_is_denied():
    document = plan()
    policy = {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": "*", "Action": "s3:GetObject", "Resource": "*"}]}
    document["planned_values"]["root_module"]["resources"].append(
        resource("aws_s3_bucket_policy.policy", "aws_s3_bucket_policy", {"policy": json.dumps(policy)})
    )
    document["resource_changes"].append(change("aws_s3_bucket_policy.policy", "aws_s3_bucket_policy"))
    proposal_value = proposal(
        [
            *(item.model_dump(mode="json") for item in proposal().resources),
            {
                "resource_id": "bucket-policy",
                "resource_type": "aws_s3_bucket_policy",
                "name": "policy",
                "arguments": {"bucket": "private-plan-bucket", "policy": json.dumps(policy)},
                "rationale": "Public delivery requires review.",
            },
        ]
    )
    result = evaluate(document, proposal_value)
    assert result.verdict == PlanPolicyVerdict.DENY
    assert "s3_public_policy_denied" in codes(result)


def test_s3_policy_allow_with_not_resource_is_denied_for_specific_principal():
    document = plan()
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"AWS": "arn:aws:iam::654654474502:role/app"},
                "Action": "s3:GetObject",
                "NotResource": "arn:aws:s3:::private-plan-bucket/private.json",
            }
        ],
    }
    document["planned_values"]["root_module"]["resources"].append(
        resource("aws_s3_bucket_policy.policy", "aws_s3_bucket_policy", {"policy": json.dumps(policy)})
    )
    document["resource_changes"].append(change("aws_s3_bucket_policy.policy", "aws_s3_bucket_policy"))
    proposal_value = proposal(
        [
            *(item.model_dump(mode="json") for item in proposal().resources),
            {
                "resource_id": "bucket-policy",
                "resource_type": "aws_s3_bucket_policy",
                "name": "policy",
                "arguments": {"bucket": "private-plan-bucket", "policy": json.dumps(policy)},
                "rationale": "Scoped access for the application role.",
            },
        ]
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "s3_not_resource_policy_denied" in codes(result)


def test_s3_policy_allow_with_not_action_is_denied_for_specific_principal():
    document = plan()
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"AWS": "arn:aws:iam::654654474502:role/app"},
                "NotAction": "s3:DeleteObject",
                "Resource": "arn:aws:s3:::private-plan-bucket/*",
            }
        ],
    }
    document["planned_values"]["root_module"]["resources"].append(
        resource("aws_s3_bucket_policy.policy", "aws_s3_bucket_policy", {"policy": json.dumps(policy)})
    )
    document["resource_changes"].append(change("aws_s3_bucket_policy.policy", "aws_s3_bucket_policy"))
    proposal_value = proposal(
        [
            *(item.model_dump(mode="json") for item in proposal().resources),
            {
                "resource_id": "bucket-policy",
                "resource_type": "aws_s3_bucket_policy",
                "name": "policy",
                "arguments": {"bucket": "private-plan-bucket", "policy": json.dumps(policy)},
                "rationale": "Scoped access for the application role.",
            },
        ]
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "s3_not_action_policy_denied" in codes(result)


def test_s3_policy_external_aws_principal_is_denied():
    document = plan()
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"AWS": "arn:aws:iam::999999999999:root"},
                "Action": "s3:GetObject",
                "Resource": "arn:aws:s3:::private-plan-bucket/*",
            }
        ],
    }
    document["planned_values"]["root_module"]["resources"].append(
        resource("aws_s3_bucket_policy.policy", "aws_s3_bucket_policy", {"policy": json.dumps(policy)})
    )
    document["resource_changes"].append(change("aws_s3_bucket_policy.policy", "aws_s3_bucket_policy"))
    proposal_value = proposal(
        [
            *(item.model_dump(mode="json") for item in proposal().resources),
            {
                "resource_id": "bucket-policy",
                "resource_type": "aws_s3_bucket_policy",
                "name": "policy",
                "arguments": {"bucket": "private-plan-bucket", "policy": json.dumps(policy)},
                "rationale": "Share storage with a separate account.",
            },
        ]
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "s3_unverified_policy_principal_denied" in codes(result)


def test_s3_policy_unbounded_resource_arn_is_denied():
    document = plan()
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"AWS": "arn:aws:iam::654654474502:role/app"},
                "Action": "s3:GetObject",
                "Resource": "*",
            }
        ],
    }
    document["planned_values"]["root_module"]["resources"].append(
        resource("aws_s3_bucket_policy.policy", "aws_s3_bucket_policy", {"policy": json.dumps(policy)})
    )
    document["resource_changes"].append(change("aws_s3_bucket_policy.policy", "aws_s3_bucket_policy"))
    proposal_value = proposal(
        [
            *(item.model_dump(mode="json") for item in proposal().resources),
            {
                "resource_id": "bucket-policy",
                "resource_type": "aws_s3_bucket_policy",
                "name": "policy",
                "arguments": {"bucket": "private-plan-bucket", "policy": json.dumps(policy)},
                "rationale": "Scope application access to one bucket.",
            },
        ]
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "s3_resource_arn_unbounded" in codes(result)


def test_planned_s3_bucket_requires_one_same_plan_transport_policy():
    document = plan()
    document["planned_values"]["root_module"]["resources"] = [
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item.get("address") != "aws_s3_bucket_policy.transport_policy"
    ]
    document["resource_changes"] = [
        item
        for item in document["resource_changes"]
        if item.get("address") != "aws_s3_bucket_policy.transport_policy"
    ]
    proposal_resources = [
        item.model_dump(mode="json")
        for item in proposal().resources
        if item.resource_id != "secure-transport-policy"
    ]

    result = evaluate(document, proposal(proposal_resources))

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "s3_secure_transport_policy_missing" in codes(result)


@pytest.mark.parametrize(
    "bucket_arn",
    [
        "arn:aws:s3:::different-plan-bucket",
        "arn:aws-cn:s3:::private-plan-bucket",
    ],
)
def test_s3_transport_policy_rejects_bucket_arn_identity_mismatch(bucket_arn):
    document = plan()
    document["planned_values"]["root_module"]["resources"][0]["values"]["arn"] = bucket_arn

    result = evaluate(document)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "s3_secure_transport_bucket_unknown" in codes(result)


def test_s3_transport_policy_reference_cannot_override_conflicting_bucket_identity():
    document = plan()
    policy = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item.get("type") == "aws_s3_bucket_policy"
    )
    policy["values"]["bucket"] = "another-plan-bucket"
    document["configuration"]["root_module"] = {
        "resources": [
            {
                "address": "aws_s3_bucket_policy.transport_policy",
                "expressions": {"bucket": {"references": ["aws_s3_bucket.bucket.id"]}},
            }
        ]
    }

    result = evaluate(document)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "s3_secure_transport_policy_missing" in codes(result)


@pytest.mark.parametrize(
    "mutation",
    [
        "missing_service_exclusion",
        "secure_transport_true",
        "narrow_action",
        "missing_bucket_resource",
        "missing_object_resource",
        "narrow_principal",
        "conditional_scope",
    ],
)
def test_s3_transport_policy_must_cover_tls_bucket_and_object_requests(mutation):
    policy = json.loads(s3_secure_transport_policy("private-plan-bucket"))
    statement = policy["Statement"][0]
    if mutation == "missing_service_exclusion":
        statement["Condition"]["Bool"].pop("aws:PrincipalIsAWSService")
    elif mutation == "secure_transport_true":
        statement["Condition"]["Bool"]["aws:SecureTransport"] = "true"
    elif mutation == "narrow_action":
        statement["Action"] = "s3:GetObject"
    elif mutation == "missing_bucket_resource":
        statement["Resource"] = ["arn:aws:s3:::private-plan-bucket/*"]
    elif mutation == "missing_object_resource":
        statement["Resource"] = ["arn:aws:s3:::private-plan-bucket"]
    elif mutation == "narrow_principal":
        statement["Principal"] = {"AWS": "arn:aws:iam::654654474502:root"}
    else:
        statement["Condition"]["IpAddress"] = {"aws:SourceIp": "192.0.2.0/24"}
    document, proposal_value = plan_with_s3_transport_policy(json.dumps(policy))

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "s3_secure_transport_policy_incomplete" in codes(result)


def test_s3_transport_policy_can_split_bucket_and_object_arns_across_statements():
    policy = json.loads(s3_secure_transport_policy("private-plan-bucket"))
    statement = policy["Statement"][0]
    first = {**statement, "Resource": ["arn:aws:s3:::private-plan-bucket"]}
    second = {**statement, "Resource": ["arn:aws:s3:::private-plan-bucket/*"]}
    policy["Statement"] = [first, second]
    document, proposal_value = plan_with_s3_transport_policy(json.dumps(policy))

    result = evaluate(document, proposal_value)

    assert "s3_secure_transport_policy_incomplete" not in codes(result)


def test_s3_transport_policy_rejects_duplicate_bucket_policies():
    document = plan()
    duplicate_address = "aws_s3_bucket_policy.duplicate"
    policy = s3_secure_transport_policy("private-plan-bucket")
    document["planned_values"]["root_module"]["resources"].append(
        resource(
            duplicate_address,
            "aws_s3_bucket_policy",
            {"bucket": "private-plan-bucket", "policy": policy},
        )
    )
    document["resource_changes"].append(
        change(duplicate_address, "aws_s3_bucket_policy")
    )
    proposal_resources = [
        item.model_dump(mode="json") for item in proposal().resources
    ]
    proposal_resources.append(
        {
            "resource_id": "duplicate-policy",
            "resource_type": "aws_s3_bucket_policy",
            "name": "duplicate",
            "arguments": {"bucket": "private-plan-bucket", "policy": policy},
            "rationale": "Duplicate policy regression.",
        }
    )

    result = evaluate(document, proposal(proposal_resources))

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "s3_secure_transport_policy_ambiguous" in codes(result)


def test_s3_transport_policy_findings_do_not_echo_policy_values():
    marker = "s3-policy-sensitive-transport-marker"
    policy = json.loads(s3_secure_transport_policy("private-plan-bucket"))
    policy["Statement"][0]["Condition"]["Bool"]["aws:SecureTransport"] = marker
    document, proposal_value = plan_with_s3_transport_policy(json.dumps(policy))

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert marker not in repr(result)

@pytest.mark.parametrize("principal", ["*", {"AWS": "*"}, {"AWS": ["*"]}])
def test_public_sqs_queue_policy_is_denied(principal):
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": principal,
                "Action": "sqs:ReceiveMessage",
                "Resource": "arn:aws:sqs:us-east-1:654654474502:async-work",
            }
        ],
    }
    document = add_sqs_queue_policy(plan(), json.dumps(policy))

    assert "sqs_public_policy_denied" in codes(evaluate(document))


def test_sqs_queue_policy_allow_with_not_resource_is_denied_for_specific_principal():
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"Service": "sns.amazonaws.com"},
                "Action": "sqs:SendMessage",
                "NotResource": "arn:aws:sqs:us-east-1:654654474502:excluded-queue",
            }
        ],
    }
    document = add_sqs_queue_policy(plan(), json.dumps(policy))

    assert "sqs_not_resource_policy_denied" in codes(evaluate(document))


def test_sqs_queue_policy_allow_with_not_action_is_denied_for_specific_principal():
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"Service": "sns.amazonaws.com"},
                "NotAction": "sqs:DeleteMessage",
                "Resource": "arn:aws:sqs:us-east-1:654654474502:async-work",
            }
        ],
    }
    document = add_sqs_queue_policy(plan(), json.dumps(policy))

    assert "sqs_not_action_policy_denied" in codes(evaluate(document))


def test_sqs_queue_policy_external_aws_principal_is_denied():
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"AWS": "arn:aws:iam::999999999999:root"},
                "Action": "sqs:SendMessage",
                "Resource": "arn:aws:sqs:us-east-1:654654474502:async-work",
            }
        ],
    }
    document = add_sqs_queue_policy(plan(), json.dumps(policy))

    assert "sqs_unverified_policy_principal_denied" in codes(evaluate(document))


def test_sqs_queue_policy_unbounded_resource_arn_is_denied():
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"Service": "sns.amazonaws.com"},
                "Action": "sqs:SendMessage",
                "Resource": "*",
            }
        ],
    }
    document = add_sqs_queue_policy(plan(), json.dumps(policy))

    assert "sqs_resource_arn_unbounded" in codes(evaluate(document))


def test_sqs_queue_policy_allow_with_not_principal_is_denied():
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "NotPrincipal": {"AWS": "arn:aws:iam::654654474502:root"},
                "Action": "sqs:ReceiveMessage",
                "Resource": "arn:aws:sqs:us-east-1:654654474502:async-work",
            }
        ],
    }
    document = add_sqs_queue_policy(plan(), json.dumps(policy))

    assert "sqs_public_policy_denied" in codes(evaluate(document))


def test_specific_sqs_queue_policy_principal_does_not_trigger_public_policy_denial():
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"Service": "sns.amazonaws.com"},
                "Action": "sqs:SendMessage",
                "Resource": "arn:aws:sqs:us-east-1:654654474502:async-work",
            }
        ],
    }
    document = add_sqs_queue_policy(plan(), json.dumps(policy))

    assert "sqs_public_policy_denied" not in codes(evaluate(document))


def test_unknown_sqs_queue_policy_is_denied_even_if_after_value_looks_safe():
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"Service": "sns.amazonaws.com"},
                "Action": "sqs:SendMessage",
                "Resource": "arn:aws:sqs:us-east-1:654654474502:async-work",
            }
        ],
    }
    document = add_sqs_queue_policy(plan(), json.dumps(policy), after_unknown={"policy": True})

    assert "policy_critical_value_unknown" in codes(evaluate(document))


def test_malformed_sqs_queue_policy_is_denied_without_echoing_policy_text():
    secret_text = "private-policy-secret"
    document = add_sqs_queue_policy(plan(), f"{{{secret_text}")

    result = evaluate(document)

    assert "policy_document_invalid" in codes(result)
    assert secret_text not in repr(result)


def test_public_sqs_queue_policy_finding_does_not_echo_policy_values():
    secret_action = "sqs:SendMessage-private-policy-secret"
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": "*",
                "Action": secret_action,
                "Resource": "arn:aws:sqs:us-east-1:654654474502:async-work",
            }
        ],
    }
    document = add_sqs_queue_policy(plan(), json.dumps(policy))

    result = evaluate(document)

    assert "sqs_public_policy_denied" in codes(result)
    assert secret_action not in repr(result)


@pytest.mark.parametrize("source_arn", [None, "", "*"])
def test_unscoped_lambda_wildcard_principal_is_denied(source_arn):
    values = {
        "action": "lambda:InvokeFunction",
        "function_name": "application-handler",
        "principal": "*",
    }
    if source_arn is not None:
        values["source_arn"] = source_arn
    document = add_lambda_permission(plan(), values)

    assert "lambda_unscoped_public_invoke_denied" in codes(evaluate(document))


def test_scoped_lambda_wildcard_principal_requires_human_review():
    document = add_lambda_permission(
        plan(),
        {
            "action": "lambda:InvokeFunction",
            "function_name": "application-handler",
            "principal": "*",
            "source_arn": "arn:aws:execute-api:us-east-1:654654474502:api-id/*/*/*",
        },
    )

    result = evaluate(document)

    assert "lambda_public_invoke_review" in codes(result)
    assert result.human_approval_required


def test_specific_lambda_service_principal_is_not_public_invoke():
    document = add_lambda_permission(
        plan(),
        {
            "action": "lambda:InvokeFunction",
            "function_name": "application-handler",
            "principal": "apigateway.amazonaws.com",
            "source_arn": "arn:aws:execute-api:us-east-1:654654474502:api-id/*/*/*",
        },
    )

    assert "lambda_unscoped_public_invoke_denied" not in codes(evaluate(document))
    assert "lambda_public_invoke_review" not in codes(evaluate(document))


def test_open_api_gateway_route_requires_human_review():
    document, proposal_value = add_api_gateway_route(plan(), "NONE")

    result = evaluate(document, proposal_value)

    # This provider resource has no tags argument, so ownership fails closed
    # until exact ownership records for untaggable resources are implemented.
    assert result.verdict == PlanPolicyVerdict.DENY
    assert "api_gateway_open_route_review" in codes(result)
    finding = next(item for item in result.findings if item.code == "api_gateway_open_route_review")
    assert "GET /items" not in repr(finding)


@pytest.mark.parametrize("authorization_type", ["JWT", "AWS_IAM", "CUSTOM"])
def test_authenticated_api_gateway_routes_do_not_trigger_open_route_review(authorization_type):
    document, proposal_value = add_api_gateway_route(plan(), authorization_type)

    result = evaluate(document, proposal_value)

    assert "api_gateway_open_route_review" not in codes(result)
    # Route authorization is recognized, while untaggable ownership remains denied.
    assert result.verdict == PlanPolicyVerdict.DENY


def test_authenticated_route_with_exact_remote_state_record_passes_ownership_check():
    document, proposal_value = add_api_gateway_route(plan(), "AWS_IAM")

    result = evaluate_generated_plan_policy(
        document,
        proposal_value,
        expected_account_id=ACCOUNT,
        expected_region=REGION,
        ownership_scope=ownership_scope(),
        trusted_configuration={
            "data": {"aws_caller_identity": {"trusted": {}}},
            "resource": {
                "terraform_data": {
                    "account_guard": {
                        "lifecycle": {
                            "precondition": {
                                "condition": '${data.aws_caller_identity.trusted.account_id == "'
                                + ACCOUNT
                                + '"}'
                            }
                        }
                    }
                }
            },
        },
        untagged_resource_ownership=(
            UntaggedResourceOwnershipRecord(
                address="aws_apigatewayv2_route.application",
                resource_type="aws_apigatewayv2_route",
            ),
        ),
    )

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert "resource_ownership_tags_missing" not in codes(result)
    assert "api_gateway_open_route_review" not in codes(result)


def test_api_gateway_route_cannot_target_api_outside_deployment():
    document, proposal_value = add_api_gateway_route(plan(), "AWS_IAM")
    document["configuration"]["root_module"]["resources"][0]["expressions"]["api_id"][
        "references"
    ] = ["aws_apigatewayv2_api.external.id"]

    result = evaluate_generated_plan_policy(
        document,
        proposal_value,
        expected_account_id=ACCOUNT,
        expected_region=REGION,
        ownership_scope=ownership_scope(),
        trusted_configuration={
            "data": {"aws_caller_identity": {"trusted": {}}},
            "resource": {
                "terraform_data": {
                    "account_guard": {
                        "lifecycle": {
                            "precondition": {
                                "condition": '${data.aws_caller_identity.trusted.account_id == "'
                                + ACCOUNT
                                + '"}'
                            }
                        }
                    }
                }
            },
        },
        untagged_resource_ownership=(
            UntaggedResourceOwnershipRecord(
                address="aws_apigatewayv2_route.application",
                resource_type="aws_apigatewayv2_route",
            ),
        ),
    )

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "api_gateway_route_target_not_owned" in codes(result)


@pytest.mark.parametrize("authorization_type", [_OMIT, None, "", "INVALID", ["JWT"]])
def test_missing_or_invalid_api_gateway_route_authorization_is_denied(authorization_type):
    document, proposal_value = add_api_gateway_route(plan(), authorization_type)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "api_gateway_route_authorization_unknown" in codes(result)


def test_unknown_api_gateway_route_authorization_is_denied():
    document, proposal_value = add_api_gateway_route(
        plan(), "JWT", after_unknown={"authorization_type": True}
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)


def test_api_gateway_permission_matches_lambda_reference_and_known_plan_value():
    proposal_value = proposal(
        [
            {
                "resource_id": "api-function",
                "resource_type": "aws_lambda_function",
                "name": "api",
                "arguments": {"function_name": "application-api"},
                "outputs": [{"name": "function_name", "value_type": "resource_name"}],
                "rationale": "Run the application API.",
            },
            {
                "resource_id": "http-api",
                "resource_type": "aws_apigatewayv2_api",
                "name": "http",
                "arguments": {"name": "application-api"},
                "outputs": [{"name": "execution_arn", "value_type": "aws_arn"}],
                "rationale": "Expose the application API.",
            },
            {
                "resource_id": "api-permission",
                "resource_type": "aws_lambda_permission",
                "name": "api",
                "arguments": {
                    "action": "lambda:InvokeFunction",
                    "function_name": {
                        "kind": "resource_reference",
                        "resource_id": "api-function",
                        "output_name": "function_name",
                        "value_type": "resource_name",
                    },
                    "principal": "apigateway.amazonaws.com",
                    "source_arn": {
                        "kind": "resource_reference",
                        "resource_id": "http-api",
                        "output_name": "execution_arn",
                        "value_type": "aws_arn",
                    },
                },
                "depends_on": ["api-function"],
                "rationale": "Allow only the owned API to invoke its function.",
            },
        ]
    )
    permission_address = "aws_lambda_permission.api"
    api_address = "aws_apigatewayv2_api.http"
    function_reference = "${aws_lambda_function.api.function_name}"
    source_reference = "${aws_apigatewayv2_api.http.execution_arn}/*/*"
    document = {
        "configuration": {
            "root_module": {
                "resources": [
                    {
                        "address": permission_address,
                        "expressions": {
                            "source_arn": {
                                "references": [api_address, f"{api_address}.execution_arn"]
                            }
                        },
                    },
                    {"address": api_address, "expressions": {}},
                ]
            }
        }
    }
    trusted_configuration = {
        "resource": {
            "aws_lambda_function": {"api": {"function_name": "application-api"}},
            "aws_apigatewayv2_api": {"http": {"name": "application-api"}},
            "aws_lambda_permission": {
                "api": {
                    "action": "lambda:InvokeFunction",
                    "function_name": function_reference,
                    "principal": "apigateway.amazonaws.com",
                    "source_arn": source_reference,
                }
            },
        }
    }
    change_value = {
        "after": {
            "action": "lambda:InvokeFunction",
            "function_name": "application-api",
            "principal": "apigateway.amazonaws.com",
            "source_arn": None,
        }
    }

    assert _allowed_policy_unknown_paths(
        "aws_lambda_permission",
        permission_address,
        change_value,
        proposal_value,
        document,
        trusted_configuration,
    ) == frozenset({("source_arn",)})
    change_value["after"]["function_name"] = "different-api"
    assert not _allowed_policy_unknown_paths(
        "aws_lambda_permission",
        permission_address,
        change_value,
        proposal_value,
        document,
        trusted_configuration,
    )
    change_value["after"]["function_name"] = "application-api"
    trusted_configuration["resource"]["aws_lambda_permission"]["api"][
        "function_name"
    ] = "${aws_lambda_function.other.function_name}"
    assert not _allowed_policy_unknown_paths(
        "aws_lambda_permission",
        permission_address,
        change_value,
        proposal_value,
        document,
        trusted_configuration,
    )


@pytest.mark.parametrize(
    "unknown_field",
    ["principal", "source_arn", "source_account", "principal_org_id", "function_url_auth_type"],
)
def test_unknown_lambda_permission_security_fields_are_denied(unknown_field):
    document = add_lambda_permission(
        plan(),
        {
            "action": "lambda:InvokeFunction",
            "function_name": "application-handler",
            "principal": "apigateway.amazonaws.com",
        },
        after_unknown={unknown_field: True},
    )

    assert "policy_critical_value_unknown" in codes(evaluate(document))


@pytest.mark.parametrize(
    "policy",
    [
        {"Statement": "malformed"},
        {"Statement": ["malformed"]},
        {"Statement": {"Effect": "Allow", "Action": 7, "Principal": "*", "Resource": "*"}},
        {"Statement": {"Effect": "Allow", "Action": "s3:GetObject", "Principal": [], "Resource": "*"}},
    ],
)
def test_malformed_public_bucket_policy_fails_closed(policy):
    document = plan()
    document["planned_values"]["root_module"]["resources"].append(
        resource("aws_s3_bucket_policy.policy", "aws_s3_bucket_policy", {"policy": json.dumps(policy)})
    )
    document["resource_changes"].append(change("aws_s3_bucket_policy.policy", "aws_s3_bucket_policy"))
    proposal_value = proposal(
        [
            *(item.model_dump(mode="json") for item in proposal().resources),
            {"resource_id": "bucket-policy", "resource_type": "aws_s3_bucket_policy", "name": "policy",
             "arguments": {"bucket": "private-plan-bucket", "policy": json.dumps(policy)},
             "rationale": "Malformed policy regression."},
        ]
    )
    assert evaluate(document, proposal_value).verdict == PlanPolicyVerdict.DENY


@pytest.mark.parametrize("port", [22, 3306, 5432, 6379])
def test_public_admin_or_database_ingress_is_denied(port):
    document = plan()
    document["planned_values"]["root_module"]["resources"].append(
        resource(
            "aws_security_group_rule.ingress",
            "aws_security_group_rule",
            {"protocol": "tcp", "from_port": port, "to_port": port, "cidr_blocks": ["0.0.0.0/0"]},
        )
    )
    document["resource_changes"].append(change("aws_security_group_rule.ingress", "aws_security_group_rule"))
    assert "public_sensitive_port" in codes(evaluate(document))


def test_public_web_ingress_is_flagged_for_review():
    document = plan()
    document["planned_values"]["root_module"]["resources"].append(
        resource(
            "aws_security_group_rule.web",
            "aws_security_group_rule",
            {"protocol": "tcp", "from_port": 443, "to_port": 443, "cidr_blocks": ["0.0.0.0/0"]},
        )
    )
    document["resource_changes"].append(change("aws_security_group_rule.web", "aws_security_group_rule"))
    assert "public_web_ingress_review" in codes(evaluate(document))


def test_unknown_ingress_source_fails_closed():
    document = plan()
    document["planned_values"]["root_module"]["resources"].append(
        resource("aws_security_group_rule.unknown", "aws_security_group_rule", {"from_port": 8080, "to_port": 8080})
    )
    document["resource_changes"].append(change("aws_security_group_rule.unknown", "aws_security_group_rule"))
    assert "security_group_ingress_unknown" in codes(evaluate(document))


def test_unknown_s3_public_access_setting_is_denied_from_plan_unknowns():
    document = plan()
    document["resource_changes"][1]["change"]["after_unknown"] = {"block_public_acls": True}
    result = evaluate(document)
    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)


def test_unknown_iam_policy_document_is_denied_even_when_after_values_look_safe():
    policy = json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [
                {"Effect": "Allow", "Action": "s3:GetObject", "Resource": "arn:aws:s3:::private-plan-bucket/*"}
            ],
        }
    )
    document = plan()
    document["planned_values"]["root_module"]["resources"].append(
        resource("aws_iam_policy.app", "aws_iam_policy", {"policy": policy})
    )
    document["resource_changes"].append(
        change(
            "aws_iam_policy.app",
            "aws_iam_policy",
            after_unknown={"policy": True},
        )
    )
    proposal_value = proposal(
        [
            *(item.model_dump(mode="json") for item in proposal().resources),
            {
                "resource_id": "app-policy",
                "resource_type": "aws_iam_policy",
                "name": "app",
                "arguments": {"policy": policy},
                "rationale": "Limit application access to its own files.",
            },
        ]
    )
    result = evaluate(document, proposal_value)
    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)


def test_unknown_database_encryption_is_denied_even_when_after_values_look_safe():
    document = plan()
    document["planned_values"]["root_module"]["resources"].append(
        resource(
            "aws_db_instance.database",
            "aws_db_instance",
            {"publicly_accessible": False, "storage_encrypted": True, "backup_retention_period": 7},
        )
    )
    document["resource_changes"].append(
        change(
            "aws_db_instance.database",
            "aws_db_instance",
            after_unknown={"storage_encrypted": True},
        )
    )
    proposal_value = proposal(
        [
            *(item.model_dump(mode="json") for item in proposal().resources),
            {
                "resource_id": "database",
                "resource_type": "aws_db_instance",
                "name": "database",
                "arguments": {"publicly_accessible": False, "storage_encrypted": True, "backup_retention_period": 7},
                "rationale": "Keep application data private and encrypted.",
            },
        ]
    )
    result = evaluate(document, proposal_value)
    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)


def test_unknown_rds_backup_retention_is_denied_even_when_after_values_look_safe():
    document = plan()
    document["planned_values"]["root_module"]["resources"].append(
        resource(
            "aws_db_instance.database",
            "aws_db_instance",
            {"publicly_accessible": False, "storage_encrypted": True, "backup_retention_period": 7},
        )
    )
    document["resource_changes"].append(
        change(
            "aws_db_instance.database",
            "aws_db_instance",
            after_unknown={"backup_retention_period": True},
        )
    )
    proposal_value = proposal(
        [
            *(item.model_dump(mode="json") for item in proposal().resources),
            {
                "resource_id": "database",
                "resource_type": "aws_db_instance",
                "name": "database",
                "arguments": {"publicly_accessible": False, "storage_encrypted": True, "backup_retention_period": 7},
                "rationale": "Keep application data private, encrypted, and recoverable.",
            },
        ]
    )
    result = evaluate(document, proposal_value)
    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)


def test_unknown_computed_identifier_does_not_block_policy_review():
    document = plan()
    document["resource_changes"][1]["change"]["after_unknown"] = {"id": True}
    result = evaluate(document)
    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW


def test_unresolved_kms_key_reference_is_outside_encryption_algorithm_unknown_gate():
    unknowns = {
        "rule": [
            {"apply_server_side_encryption_by_default": {"kms_master_key_id": True}}
        ]
    }
    assert not _path_contains_unknown(
        unknowns,
        ("rule", "apply_server_side_encryption_by_default", "sse_algorithm"),
    )


def test_unknown_s3_default_encryption_rule_is_denied():
    document = plan()
    encryption_change = next(
        item
        for item in document["resource_changes"]
        if item.get("type")
        == "aws_s3_bucket_server_side_encryption_configuration"
    )
    encryption_change["change"]["after_unknown"] = {"rule": True}

    result = evaluate(document)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)


def test_malformed_unknown_metadata_fails_closed():
    document = plan()
    document["resource_changes"][1]["change"]["after_unknown"] = ["invalid"]
    result = evaluate(document)
    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_unknown_structure_invalid" in codes(result)


def test_non_boolean_unknown_leaf_fails_closed():
    document = plan()
    document["resource_changes"][1]["change"]["after_unknown"] = {"block_public_acls": False}
    result = evaluate(document)
    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_unknown_structure_invalid" in codes(result)


@pytest.mark.parametrize("viewer_policy", ["https-only", "redirect-to-https"])
def test_cloudfront_all_cache_behaviors_require_https(viewer_policy):
    document, proposal_value = cloudfront_case(
        [{"viewer_protocol_policy": viewer_policy}],
        [{"viewer_protocol_policy": viewer_policy}],
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert not {
        "cloudfront_cleartext_viewer_access",
        "cloudfront_viewer_protocol_unknown",
        "cloudfront_viewer_behavior_unknown",
        "policy_critical_value_unknown",
    } & codes(result)


@pytest.mark.parametrize("field", ["default", "ordered"])
def test_cloudfront_allow_all_viewer_policy_is_denied(field):
    default_behaviors = [{"viewer_protocol_policy": "https-only"}]
    ordered_behaviors = [{"viewer_protocol_policy": "https-only"}]
    if field == "default":
        default_behaviors[0]["viewer_protocol_policy"] = "allow-all"
    else:
        ordered_behaviors[0]["viewer_protocol_policy"] = "allow-all"
    document, proposal_value = cloudfront_case(default_behaviors, ordered_behaviors)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "cloudfront_cleartext_viewer_access" in codes(result)


@pytest.mark.parametrize(
    ("default_behaviors", "ordered_behaviors"),
    [
        ([], []),
        ([{"viewer_protocol_policy": "future-value"}], []),
        ([{"viewer_protocol_policy": ["https-only"]}], []),
        ([{"viewer_protocol_policy": "https-only"}], [{"viewer_protocol_policy": None}]),
    ],
)
def test_cloudfront_missing_or_unrecognized_viewer_policy_is_denied(
    default_behaviors, ordered_behaviors
):
    document, proposal_value = cloudfront_case(default_behaviors, ordered_behaviors)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert {
        "cloudfront_viewer_protocol_unknown",
        "cloudfront_viewer_behavior_unknown",
    } & codes(result)


def test_cloudfront_unknown_viewer_policy_fails_closed_without_echoing_values():
    document, proposal_value = cloudfront_case(
        [{"viewer_protocol_policy": "https-only"}],
        after_unknown={
            "default_cache_behavior": [{"viewer_protocol_policy": True}],
        },
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)
    assert "viewer_protocol_policy" not in repr(result)


@pytest.mark.parametrize("origin_policy", ["https-only", "match-viewer"])
def test_cloudfront_custom_origin_requires_https(origin_policy):
    origins = [
        {
            "domain_name": "origin.example.com",
            "origin_id": "origin",
            "custom_origin_config": [
                {
                    "origin_protocol_policy": origin_policy,
                    "origin_ssl_protocols": ["TLSv1.2"],
                }
            ],
        }
    ]
    document, proposal_value = cloudfront_case(
        [{"viewer_protocol_policy": "redirect-to-https"}], origins=origins
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert not {
        "cloudfront_cleartext_origin_access",
        "cloudfront_origin_protocol_unknown",
        "cloudfront_origin_tls_protocol_weak_or_unknown",
        "cloudfront_origin_settings_unknown",
    } & codes(result)


@pytest.mark.parametrize(
    ("origin_policy", "expected_code"),
    [
        ("http-only", "cloudfront_cleartext_origin_access"),
        ("future-value", "cloudfront_origin_protocol_unknown"),
        (["https-only"], "cloudfront_origin_protocol_unknown"),
        (None, "cloudfront_origin_protocol_unknown"),
    ],
)
def test_cloudfront_custom_origin_cleartext_or_unknown_protocol_is_denied(
    origin_policy, expected_code
):
    origins = [
        {
            "domain_name": "origin.example.com",
            "origin_id": "origin",
            "custom_origin_config": [
                {
                    "origin_protocol_policy": origin_policy,
                    "origin_ssl_protocols": ["TLSv1.2"],
                }
            ],
        }
    ]
    document, proposal_value = cloudfront_case(
        [{"viewer_protocol_policy": "https-only"}], origins=origins
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert expected_code in codes(result)
    if isinstance(origin_policy, str):
        assert origin_policy not in repr(result)


@pytest.mark.parametrize(
    "ssl_protocols", [[], ["TLSv1.1"], ["TLSv1.1", "TLSv1.2"], None]
)
def test_cloudfront_custom_origin_rejects_weak_or_unknown_tls(ssl_protocols):
    origins = [
        {
            "domain_name": "origin.example.com",
            "origin_id": "origin",
            "custom_origin_config": [
                {
                    "origin_protocol_policy": "https-only",
                    "origin_ssl_protocols": ssl_protocols,
                }
            ],
        }
    ]
    document, proposal_value = cloudfront_case(
        [{"viewer_protocol_policy": "https-only"}], origins=origins
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "cloudfront_origin_tls_protocol_weak_or_unknown" in codes(result)


@pytest.mark.parametrize("origins", [[], [{}], [None]])
def test_cloudfront_origin_inventory_must_be_complete(origins):
    document, proposal_value = cloudfront_case(
        [{"viewer_protocol_policy": "https-only"}], origins=origins
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "cloudfront_origin_settings_unknown" in codes(result)


def test_cloudfront_standard_s3_origin_uses_enforced_viewer_https():
    origins = [
        {
            "domain_name": "private-bucket.s3.us-east-1.amazonaws.com",
            "origin_id": "private-bucket",
            "s3_origin_config": [{"origin_access_identity": ""}],
        }
    ]
    document, proposal_value = cloudfront_case(
        [{"viewer_protocol_policy": "https-only"}], origins=origins
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert "cloudfront_origin_settings_unknown" not in codes(result)


def test_cloudfront_match_viewer_origin_still_requires_secure_viewer_policy():
    origins = [
        {
            "domain_name": "origin.example.com",
            "origin_id": "origin",
            "custom_origin_config": [
                {
                    "origin_protocol_policy": "match-viewer",
                    "origin_ssl_protocols": ["TLSv1.2"],
                }
            ],
        }
    ]
    document, proposal_value = cloudfront_case(
        [{"viewer_protocol_policy": "allow-all"}], origins=origins
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "cloudfront_cleartext_viewer_access" in codes(result)


def test_cloudfront_unknown_origin_tls_settings_fail_closed_without_echoing_values():
    document, proposal_value = cloudfront_case(
        [{"viewer_protocol_policy": "https-only"}],
        after_unknown={
            "origin": [
                {
                    "custom_origin_config": [
                        {"origin_ssl_protocols": True},
                    ]
                }
            ]
        },
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)
    assert "origin_ssl_protocols" not in repr(result)


@pytest.mark.parametrize("metadata", [None, "missing"])
def test_missing_unknown_metadata_fails_closed_for_monitored_resource(metadata):
    document = plan()
    change_document = document["resource_changes"][1]["change"]
    if metadata == "missing":
        change_document.pop("after_unknown")
    else:
        change_document["after_unknown"] = metadata
    result = evaluate(document)
    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_unknown_structure_invalid" in codes(result)


def test_malformed_ingress_cidr_fails_closed():
    document = plan()
    document["planned_values"]["root_module"]["resources"].append(
        resource(
            "aws_security_group_rule.bad_cidr", "aws_security_group_rule",
            {"from_port": 8080, "to_port": 8080, "cidr_blocks": ["not-a-cidr"]},
        )
    )
    document["resource_changes"].append(change("aws_security_group_rule.bad_cidr", "aws_security_group_rule"))
    assert "security_group_ingress_unknown" in codes(evaluate(document))


def test_scoped_security_group_source_is_not_treated_as_unknown_or_public():
    ingress = resource(
        "aws_security_group_rule.internal", "aws_security_group_rule",
        {"from_port": 8080, "to_port": 8080, "protocol": "tcp", "source_security_group_id": "sg-0123456789abcdef0"},
    )
    document = plan()
    document["planned_values"]["root_module"]["resources"].append(ingress)
    document["resource_changes"].append(change("aws_security_group_rule.internal", "aws_security_group_rule"))
    proposal_value = proposal(
        [
            *(item.model_dump(mode="json") for item in proposal().resources),
            {"resource_id": "internal-ingress", "resource_type": "aws_security_group_rule", "name": "internal",
             "arguments": {"from_port": 8080, "to_port": 8080, "protocol": "tcp", "source_security_group_id": "sg-0123456789abcdef0"},
             "rationale": "Allow traffic from a scoped application security group."},
        ]
    )
    result = evaluate(document, proposal_value)
    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert result.findings == ()


@pytest.mark.parametrize(
    ("source_key", "source", "port"),
    [
        ("cidr_block", "8.0.0.0/8", 22),
        ("cidr_block", "1.1.1.1/32", 5432),
        ("ipv6_cidr_block", "2606:4700::/32", 3306),
    ],
)
def test_public_network_acl_admin_and_data_ports_are_denied(source_key, source, port):
    document = plan()
    other_source_key = "ipv6_cidr_block" if source_key == "cidr_block" else "cidr_block"
    arguments = {
        "egress": False,
        "protocol": "6",
        "rule_action": "allow",
        "rule_number": 100,
        "from_port": port,
        "to_port": port,
        source_key: source,
        other_source_key: None,
    }
    proposal_value = add_network_resource(document, "aws_network_acl_rule", "public", arguments)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "network_acl_public_sensitive_port_denied" in codes(result)


def test_public_network_acl_all_protocols_is_denied():
    document = plan()
    proposal_value = add_network_resource(
        document,
        "aws_network_acl_rule",
        "all_protocols",
        {
            "egress": False,
            "protocol": "-1",
            "rule_action": "allow",
            "rule_number": 100,
            "cidr_block": "1.1.1.0/24",
        },
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "network_acl_public_all_protocols_denied" in codes(result)


def test_public_network_acl_web_ingress_requires_review():
    document = plan()
    proposal_value = add_network_resource(
        document,
        "aws_network_acl_rule",
        "public_web",
        {
            "egress": False,
            "protocol": "6",
            "rule_action": "allow",
            "rule_number": 100,
            "from_port": 443,
            "to_port": 443,
            "cidr_block": "1.1.1.0/24",
        },
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.REVIEW_REQUIRED
    assert "network_acl_public_web_ingress_review" in codes(result)


def test_private_network_acl_ingress_and_public_egress_are_not_public_ingress():
    document = plan()
    proposal_resources = add_network_resource(
        document,
        "aws_network_acl_rule",
        "private_ingress",
        {
            "egress": False,
            "protocol": "6",
            "rule_action": "allow",
            "rule_number": 100,
            "from_port": 8080,
            "to_port": 8080,
            "cidr_block": "10.0.0.0/8",
        },
    )
    proposal_value = add_network_resource(
        document,
        "aws_network_acl_rule",
        "public_egress",
        {
            "egress": True,
            "protocol": "-1",
            "rule_action": "allow",
            "rule_number": 101,
            "cidr_block": "0.0.0.0/0",
        },
    )
    # Retain both proposed resources in the test contract.
    proposal_value = proposal(
        [item.model_dump(mode="json") for item in proposal_resources.resources]
        + [item.model_dump(mode="json") for item in proposal_value.resources if item.resource_id == "public-egress"]
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert not any(code.startswith("network_acl_public_") for code in codes(result))


def test_network_acl_malformed_and_unknown_values_fail_closed():
    document = plan()
    proposal_value = add_network_resource(
        document,
        "aws_network_acl_rule",
        "unknown_source",
        {
            "egress": False,
            "protocol": "6",
            "rule_action": "allow",
            "rule_number": 100,
            "from_port": 80,
            "to_port": 80,
            "cidr_block": "not-a-cidr",
        },
    )
    assert "network_acl_ingress_unknown" in codes(evaluate(document, proposal_value))

    document = plan()
    proposal_value = add_network_resource(
        document,
        "aws_network_acl_rule",
        "unknown_port",
        {
            "egress": False,
            "protocol": "6",
            "rule_action": "allow",
            "rule_number": 100,
            "from_port": 80,
            "to_port": 80,
            "cidr_block": "1.1.1.0/24",
        },
        after_unknown={"to_port": True},
    )
    result = evaluate(document, proposal_value)
    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)


def test_inline_network_acl_public_sensitive_ingress_is_denied():
    document = plan()
    proposal_value = add_network_resource(
        document,
        "aws_network_acl",
        "application",
        {
            "vpc_id": "vpc-0123456789abcdef0",
            "ingress": [
                {
                    "protocol": "6",
                    "rule_action": "allow",
                    "rule_no": 100,
                    "from_port": 22,
                    "to_port": 22,
                    "cidr_block": "1.1.1.0/24",
                }
            ],
            "egress": [],
        },
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "network_acl_public_sensitive_port_denied" in codes(result)


def test_default_network_acl_public_data_ingress_is_denied():
    document = plan()
    proposal_value = add_network_resource(
        document,
        "aws_default_network_acl",
        "default",
        {
            "default_network_acl_id": "acl-0123456789abcdef0",
            "ingress": [
                {
                    "protocol": "6",
                    "rule_action": "allow",
                    "rule_no": 100,
                    "from_port": 27017,
                    "to_port": 27017,
                    "cidr_block": "8.8.8.0/24",
                }
            ],
            "egress": [],
        },
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "network_acl_public_sensitive_port_denied" in codes(result)


def test_publicly_routable_security_group_cidr_is_not_limited_to_world_open_cidr():
    document = plan()
    document["planned_values"]["root_module"]["resources"].append(
        resource(
            "aws_security_group_rule.public_database",
            "aws_security_group_rule",
            {
                "protocol": "tcp",
                "from_port": 5432,
                "to_port": 5432,
                "cidr_blocks": ["1.1.1.0/24"],
            },
        )
    )
    document["resource_changes"].append(
        change("aws_security_group_rule.public_database", "aws_security_group_rule")
    )
    proposal_value = proposal(
        [
            *(item.model_dump(mode="json") for item in proposal().resources),
            {
                "resource_id": "public-database",
                "resource_type": "aws_security_group_rule",
                "name": "public_database",
                "arguments": {
                    "protocol": "tcp",
                    "from_port": 5432,
                    "to_port": 5432,
                    "cidr_blocks": ["1.1.1.0/24"],
                },
                "rationale": "This fixture verifies non-default public CIDRs are recognized.",
            },
        ]
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "public_sensitive_port" in codes(result)


@pytest.mark.parametrize(
    "policy,expected_code",
    [
        (
            {"Statement": {"Effect": "Allow", "Action": "*", "Resource": "*"}},
            "iam_privileged_wildcard",
        ),
        (
            {
                "Statement": {
                    "Effect": "Allow",
                    "Action": "s3:GetObject",
                    "NotResource": "arn:aws:s3:::excluded-bucket/*",
                }
            },
            "iam_not_resource_policy_denied",
        ),
        (
            {"Statement": {"Effect": "Allow", "Action": "iam:PassRole", "Resource": "*"}},
            "iam_passrole_unbounded_denied",
        ),
        (
            {"Statement": {"Effect": "Allow", "Action": "sts:AssumeRole", "Resource": "*"}},
            "sts_assume_role_unbounded_denied",
        ),
        (
            {
                "Statement": {
                    "Effect": "Allow",
                    "Action": "sts:Assume*",
                    "Resource": "arn:aws:iam::654654474502:role/app",
                }
            },
            "sts_assume_role_unbounded_denied",
        ),
        (
            {
                "Statement": {
                    "Effect": "Allow",
                    "Action": "iam:CreateRole",
                    "Resource": "arn:aws:iam::654654474502:role/*",
                }
            },
            "iam_permission_management_denied",
        ),
    ],
)
def test_privileged_iam_is_denied(policy, expected_code):
    result = evaluate(
        plan(
            resources=[
                resource(
                    "aws_iam_policy.application", "aws_iam_policy", {"policy": json.dumps(policy)}
                ),
                resource("terraform_data.account_guard", "terraform_data", {"input": None}),
            ],
            changes=[
                change("aws_iam_policy.application", "aws_iam_policy"),
                change("terraform_data.account_guard", "terraform_data"),
            ],
        ),
        proposal(
            [
                {
                    "resource_id": "application",
                    "resource_type": "aws_iam_policy",
                    "name": "application",
                    "arguments": {"name": "application", "policy": json.dumps(policy)},
                    "rationale": "Application permissions.",
                }
            ]
        ),
    )
    assert result.verdict == PlanPolicyVerdict.DENY
    assert expected_code in codes(result)


def evaluate_application_policy(policy_document):
    encoded = json.dumps(policy_document)
    resource_address = "aws_iam_policy.application"
    resources = [
        resource(resource_address, "aws_iam_policy", {"name": "application", "policy": encoded}),
        resource("terraform_data.account_guard", "terraform_data", {"input": None}),
    ]
    generated = proposal(
        [
            {
                "resource_id": "application",
                "resource_type": "aws_iam_policy",
                "name": "application",
                "arguments": {"name": "application", "policy": encoded},
                "rationale": "Application permissions.",
            }
        ]
    )
    return evaluate(
        plan(
            resources,
            [
                change(resource_address, "aws_iam_policy"),
                change("terraform_data.account_guard", "terraform_data"),
            ],
        ),
        generated,
    )


@pytest.mark.parametrize("action", ["s3:*", "dynamodb:Put*", "sqs:*"])
def test_application_data_policies_deny_service_action_wildcards(action):
    result = evaluate_application_policy(
        {
            "Statement": {
                "Effect": "Allow",
                "Action": action,
                "Resource": "arn:aws:s3:::pilot-uploads",
            }
        }
    )

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "iam_privileged_wildcard" in codes(result)


@pytest.mark.parametrize(
    ("action", "resource_arn"),
    [
        ("s3:GetObject", "*"),
        ("s3:GetObject", "arn:aws:s3:::*"),
        ("dynamodb:PutItem", "arn:aws:dynamodb:us-east-1:654654474502:table/*"),
        (
            "sqs:SendMessage",
            "arn:aws:sqs:us-east-1:654654474502:*",
        ),
    ],
)
def test_application_data_policies_deny_unbounded_resource_patterns(action, resource_arn):
    result = evaluate_application_policy(
        {
            "Statement": {
                "Effect": "Allow",
                "Action": action,
                "Resource": resource_arn,
            }
        }
    )

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "iam_data_resource_unbounded" in codes(result)


@pytest.mark.parametrize(
    ("action", "resource_arn"),
    [
        ("s3:GetObject", "arn:aws:s3"),
        ("sqs:SendMessage", "arn:aws:sqs"),
        ("dynamodb:PutItem", "arn:aws:dynamodb:us-east-1:654654474502"),
    ],
)
def test_application_data_policies_deny_incomplete_resource_arns(action, resource_arn):
    result = evaluate_application_policy(
        {
            "Statement": {
                "Effect": "Allow",
                "Action": action,
                "Resource": resource_arn,
            }
        }
    )

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "iam_data_resource_unbounded" in codes(result)


@pytest.mark.parametrize(
    ("action", "resource_arn"),
    [
        ("s3:GetObject", "arn:aws:s3:::pilot-uploads"),
        ("s3:GetObject", "arn:aws:s3:::pilot-uploads/*"),
        ("s3:GetObject", "arn:aws:s3:::pilot-uploads/inbox/item.json"),
        ("sqs:SendMessage", "arn:aws:sqs:us-east-1:654654474502:pilot-queue"),
        (
            "dynamodb:PutItem",
            "arn:aws:dynamodb:us-east-1:654654474502:table/pilot-table",
        ),
        (
            "dynamodb:Query",
            "arn:aws:dynamodb:us-east-1:654654474502:table/pilot-table/index/*",
        ),
    ],
)
def test_application_data_policies_allow_exact_child_resource_scopes(action, resource_arn):
    result = evaluate_application_policy(
        {
            "Statement": {
                "Effect": "Allow",
                "Action": action,
                "Resource": resource_arn,
            }
        }
    )

    assert "iam_data_resource_unbounded" not in codes(result)


def evaluate_role_trust(trust_document):
    encoded = json.dumps(trust_document)
    role_address = "aws_iam_role.application"
    resources = [
        resource(role_address, "aws_iam_role", {"name": "application", "assume_role_policy": encoded}),
        resource("terraform_data.account_guard", "terraform_data", {"input": None}),
    ]
    generated = proposal(
        [
            {
                "resource_id": "application",
                "resource_type": "aws_iam_role",
                "name": "application",
                "arguments": {"name": "application", "assume_role_policy": trust_document},
                "rationale": "Application runtime role.",
            }
        ]
    )
    return evaluate(
        plan(
            resources,
            [change(role_address, "aws_iam_role"), change("terraform_data.account_guard", "terraform_data")],
        ),
        generated,
    )


@pytest.mark.parametrize(
    "policy",
    [
        {
            "Statement": {
                "Effect": "Allow",
                "NotAction": "iam:DeleteRole",
                "Resource": "arn:aws:iam::654654474502:role/app",
            }
        },
        {
            "Statement": {
                "Effect": "Allow",
                "Action": "iam:CreatePolicyVersion",
                "Resource": "arn:aws:iam::654654474502:policy/app",
            }
        },
        {
            "Statement": {
                "Effect": "Allow",
                "Action": "iam:AttachRolePolicy",
                "Resource": "arn:aws:iam::654654474502:role/app",
            }
        },
    ],
)
def test_exact_resource_iam_management_and_not_action_are_denied(policy):
    result = evaluate_application_policy(policy)
    assert result.verdict == PlanPolicyVerdict.DENY
    assert {"iam_not_action_policy_denied", "iam_permission_management_denied"} & codes(result)


@pytest.mark.parametrize(
    "resource_arn,condition",
    [
        ("*", {"StringEquals": {"iam:PassedToService": "lambda.amazonaws.com"}}),
        ("arn:aws:iam::654654474502:role/app", None),
        (
            "arn:aws:iam::654654474502:role/app",
            {"StringNotEquals": {"iam:PassedToService": "lambda.amazonaws.com"}},
        ),
        (
            "arn:aws:iam::654654474502:role/*",
            {"StringEquals": {"iam:PassedToService": "lambda.amazonaws.com"}},
        ),
        (
            "arn:aws:iam::654654474502:role/app",
            {"StringEquals": {"iam:PassedToService": "*.amazonaws.com"}},
        ),
    ],
)
def test_unbounded_or_malformed_passrole_is_denied(resource_arn, condition):
    statement = {"Effect": "Allow", "Action": "iam:PassRole", "Resource": resource_arn}
    if condition is not None:
        statement["Condition"] = condition
    result = evaluate_application_policy({"Statement": statement})
    assert result.verdict == PlanPolicyVerdict.DENY
    assert "iam_passrole_unbounded_denied" in codes(result)


def test_exact_passrole_with_literal_service_condition_requires_human_review():
    result = evaluate_application_policy(
        {
            "Statement": {
                "Effect": "Allow",
                "Action": "iam:PassRole",
                "Resource": "arn:aws:iam::654654474502:role/app/runtime",
                "Condition": {"StringEquals": {"iam:PassedToService": ["lambda.amazonaws.com"]}},
            }
        }
    )
    assert result.verdict == PlanPolicyVerdict.REVIEW_REQUIRED
    assert "iam_passrole_requires_review" in codes(result)


def test_scoped_read_only_iam_policy_remains_eligible():
    result = evaluate_application_policy(
        {
            "Statement": {
                "Effect": "Allow",
                "Action": ["s3:GetObject", "s3:GetObjectVersion"],
                "Resource": "arn:aws:s3:::application-files/*",
            }
        }
    )
    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert result.findings == ()


@pytest.mark.parametrize(
    "action,resource_arn",
    [
        (
            "secretsmanager:GetSecretValue",
            "arn:aws:secretsmanager:us-east-1:654654474502:secret:application-password-AbCdEf",
        ),
        ("secretsmanager:BatchGetSecretValue", "*"),
        ("secretsmanager:Get*", "arn:aws:secretsmanager:us-east-1:654654474502:secret:app-*"),
        ("secretsmanager:*", "*"),
        ("SecretsManager:GETSECRETVALUE", "arn:aws:secretsmanager:us-east-1:654654474502:secret:app-AbCdEf"),
    ],
)
def test_unbound_secrets_manager_value_reads_are_denied(action, resource_arn):
    result = evaluate_application_policy(
        {
            "Statement": {
                "Effect": "Allow",
                "Action": action,
                "Resource": resource_arn,
            }
        }
    )
    assert result.verdict == PlanPolicyVerdict.DENY
    finding = next(
        item for item in result.findings if item.code == "iam_secret_value_read_unbound"
    )
    assert resource_arn not in finding.message
    assert "SecretValue" not in finding.message


def test_only_exact_compiled_rds_secret_grant_avoids_generic_secret_read_denial():
    from davdeploy.generated_deployment_contract import terraform_resource_blocks

    secret = {
        "kind": "resource_reference",
        "resource_id": "database",
        "output_name": "master_user_secret[0].secret_arn",
        "value_type": "secret_reference",
    }
    role = {
        "kind": "resource_reference",
        "resource_id": "role",
        "output_name": "arn",
        "value_type": "aws_arn",
    }
    generated = GeneratedDeploymentProposal.model_validate(
        {
            "contract_version": "1.1",
            "source_revision": "test-revision",
            "context_digest": "a" * 64,
            "requirements": {"region": REGION},
            "resources": [
                {
                    "resource_id": "database",
                    "resource_type": "aws_rds_cluster",
                    "name": "database",
                    "arguments": {"cluster_identifier": "app-database", "manage_master_user_password": True},
                    "outputs": [{"name": "master_user_secret[0].secret_arn", "value_type": "secret_reference", "sensitive": True}],
                    "rationale": "Stores application records.",
                },
                {
                    "resource_id": "role",
                    "resource_type": "aws_iam_role",
                    "name": "role",
                    "arguments": {"name": "app-role"},
                    "outputs": [{"name": "arn", "value_type": "aws_arn"}],
                    "rationale": "Runs the application.",
                },
                {
                    "resource_id": "api",
                    "resource_type": "aws_lambda_function",
                    "name": "api",
                    "arguments": {"role": role, "environment": [{"variables": {"DATABASE_SECRET_ARN": secret}}]},
                    "rationale": "Reads its database credential.",
                },
                {
                    "resource_id": "secret-access",
                    "resource_type": "aws_iam_role_policy",
                    "name": "secret_access",
                    "arguments": {"role": role, "policy": {"kind": "rds_managed_secret_access", "secret_reference": secret}},
                    "rationale": "Allows the API to retrieve its database credential.",
                },
            ],
        }
    )
    compiled = terraform_resource_blocks(
        generated, expected_account_id=ACCOUNT, region=REGION
    )["aws_iam_role_policy"]["secret_access"]["policy"]
    plan_resource = {
        "address": "aws_iam_role_policy.secret_access",
        "type": "aws_iam_role_policy",
        "values": {"policy": compiled, "role": "app-role"},
    }
    role_resource = {
        "address": "aws_iam_role.role",
        "type": "aws_iam_role",
        "values": {"name": "app-role"},
    }
    findings = []
    new_role_plan = {
        "resource_changes": [
            {"address": "aws_iam_role.role", "change": {"actions": ["create"]}}
        ],
        "configuration": {
            "root_module": {
                "resources": [
                    {
                        "address": "aws_iam_role_policy.secret_access",
                        "expressions": {"role": {"constant_value": "app-role"}},
                    }
                ]
            }
        },
    }
    _check_iam(
        (role_resource, plan_resource), findings, ACCOUNT, REGION, generated, new_role_plan
    )
    assert "iam_secret_value_read_unbound" not in {item.code for item in findings}

    plan_resource["values"]["role"] = "different-role"
    findings = []
    _check_iam(
        (role_resource, plan_resource), findings, ACCOUNT, REGION, generated, new_role_plan
    )
    assert "iam_secret_value_read_unbound" in {item.code for item in findings}
    plan_resource["values"]["role"] = "app-role"

    wrong_configuration = json.loads(json.dumps(new_role_plan))
    wrong_configuration["configuration"]["root_module"]["resources"][0]["expressions"]["role"]["constant_value"] = "different-role"
    findings = []
    _check_iam(
        (role_resource, plan_resource),
        findings,
        ACCOUNT,
        REGION,
        generated,
        wrong_configuration,
    )
    assert "iam_secret_value_read_unbound" in {item.code for item in findings}

    changed_policy = json.loads(compiled)
    changed_policy["Statement"][0]["Action"] = [
        "secretsmanager:GetSecretValue",
        "secretsmanager:BatchGetSecretValue",
    ]
    plan_resource["values"]["policy"] = json.dumps(changed_policy)
    findings = []
    _check_iam(
        (role_resource, plan_resource), findings, ACCOUNT, REGION, generated, new_role_plan
    )
    assert "iam_secret_value_read_unbound" in {item.code for item in findings}

    findings = []
    _check_iam(
        (
            role_resource,
            {
                "address": "aws_iam_role_policy_attachment.extra",
                "type": "aws_iam_role_policy_attachment",
                "values": {
                    "role": "app-role",
                    "policy_arn": "arn:aws:iam::aws:policy/SecretsManagerReadWrite",
                },
            },
        ),
        findings,
        ACCOUNT,
        REGION,
        generated,
        new_role_plan,
    )
    assert "iam_secret_grant_role_managed_attachment_denied" in {
        item.code for item in findings
    }

    findings = []
    _check_iam(
        (role_resource, plan_resource),
        findings,
        ACCOUNT,
        REGION,
        generated,
        {
            "resource_changes": [
                {"address": "aws_iam_role.role", "change": {"actions": ["update"]}}
            ]
        },
    )
    assert "iam_secret_grant_role_must_be_new" in {item.code for item in findings}


def rds_managed_secret_lambda_proposal(extra_variables=None):
    role = {
        "kind": "resource_reference",
        "resource_id": "role",
        "output_name": "arn",
        "value_type": "aws_arn",
    }
    secret = {
        "kind": "resource_reference",
        "resource_id": "database",
        "output_name": "master_user_secret[0].secret_arn",
        "value_type": "secret_reference",
    }
    trust = json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [{
                "Effect": "Allow",
                "Principal": {"Service": "lambda.amazonaws.com"},
                "Action": "sts:AssumeRole",
            }],
        }
    )
    return GeneratedDeploymentProposal.model_validate(
        {
            "contract_version": "1.1",
            "source_revision": "test-revision",
            "context_digest": "a" * 64,
            "requirements": {"region": REGION},
            "resources": [
                {
                    "resource_id": "database",
                    "resource_type": "aws_rds_cluster",
                    "name": "database",
                    "arguments": {
                        "cluster_identifier": "app-database",
                        "manage_master_user_password": True,
                        "publicly_accessible": False,
                        "storage_encrypted": True,
                        "backup_retention_period": 7,
                    },
                    "outputs": [{
                        "name": "master_user_secret[0].secret_arn",
                        "value_type": "secret_reference",
                        "sensitive": True,
                    }],
                    "rationale": "Stores application records.",
                },
                {
                    "resource_id": "role",
                    "resource_type": "aws_iam_role",
                    "name": "role",
                    "arguments": {"name": "app-role", "assume_role_policy": trust},
                    "outputs": [{"name": "arn", "value_type": "aws_arn"}],
                    "rationale": "Runs the application.",
                },
                {
                    "resource_id": "api",
                    "resource_type": "aws_lambda_function",
                    "name": "api",
                    "arguments": {
                        **lambda_function_values(role=role),
                        "environment": [{"variables": {
                            "DATABASE_SECRET_ARN": secret,
                            **(extra_variables(role) if extra_variables else {}),
                        }}],
                    },
                    "rationale": "Reads its database credential.",
                },
                {
                    "resource_id": "secret-access",
                    "resource_type": "aws_iam_role_policy",
                    "name": "secret_access",
                    "arguments": {
                        "role": role,
                        "policy": {"kind": "rds_managed_secret_access", "secret_reference": secret},
                    },
                    "rationale": "Allows the API to retrieve its database credential.",
                },
            ],
        }
    )


def rds_managed_secret_lambda_plan(proposal_value):
    from davdeploy.generated_deployment_contract import terraform_resource_blocks

    role_trust = proposal_value.resources[1].arguments["assume_role_policy"]
    compiled_policy = terraform_resource_blocks(
        proposal_value, expected_account_id=ACCOUNT, region=REGION
    )["aws_iam_role_policy"]["secret_access"]["policy"]
    lambda_values = lambda_function_values(
        role=None,
        environment=[{"variables": {"DATABASE_SECRET_ARN": None}}],
    )
    resources = [
        resource(
            "aws_rds_cluster.database",
            "aws_rds_cluster",
            {
                "cluster_identifier": "app-database",
                "publicly_accessible": False,
                "storage_encrypted": True,
                "backup_retention_period": 7,
                "master_user_secret": None,
            },
        ),
        resource(
            "aws_iam_role.role",
            "aws_iam_role",
            {"name": "app-role", "arn": None, "assume_role_policy": role_trust},
        ),
        resource("aws_lambda_function.api", "aws_lambda_function", lambda_values),
        {
            "address": "aws_iam_role_policy.secret_access",
            "mode": "managed",
            "type": "aws_iam_role_policy",
            "values": {"name": "secret_access", "role": "app-role", "policy": compiled_policy},
        },
    ]
    changes = [
        change("aws_rds_cluster.database", "aws_rds_cluster"),
        change("aws_iam_role.role", "aws_iam_role"),
        change("aws_lambda_function.api", "aws_lambda_function", after=lambda_values,
               after_unknown={"role": True, "environment": [{"variables": {"DATABASE_SECRET_ARN": True}}]}),
        change("aws_iam_role_policy.secret_access", "aws_iam_role_policy"),
    ]
    document = plan(resources=resources, changes=changes)
    document["configuration"].setdefault("root_module", {})["resources"] = [
        {
            "address": "aws_lambda_function.api",
            "expressions": {
                "role": {
                    "references": ["aws_iam_role.role.arn", "aws_iam_role.role"]
                },
                "environment": {
                    "references": [
                        "aws_rds_cluster.database.master_user_secret[0].secret_arn",
                        "aws_rds_cluster.database.master_user_secret[0]",
                        "aws_rds_cluster.database.master_user_secret",
                        "aws_rds_cluster.database",
                    ]
                },
            },
        },
        {
            "address": "aws_iam_role_policy.secret_access",
            "expressions": {"role": {"constant_value": "app-role"}},
        },
    ]
    return document


def test_full_plan_evaluator_accepts_only_typed_new_role_and_rds_secret_unknowns():
    proposal_value = rds_managed_secret_lambda_proposal()
    document = rds_managed_secret_lambda_plan(proposal_value)

    result = evaluate(document, proposal_value)

    assert not {
        "lambda_configuration_unknown",
        "lambda_execution_role_scope_invalid",
        "lambda_execution_role_binding_invalid",
        "lambda_execution_role_trust_invalid",
        "lambda_environment_unknown",
        "lambda_environment_secret_key_denied",
        "iam_secret_value_read_unbound",
        "iam_secret_grant_role_must_be_new",
    } & codes(result)


@pytest.mark.parametrize(
    "mutation",
    ["wrong_role_reference", "wrong_secret_reference", "extra_unknown_environment"],
)
def test_full_plan_evaluator_rejects_unbound_lambda_unknowns(mutation):
    proposal_value = rds_managed_secret_lambda_proposal()
    document = rds_managed_secret_lambda_plan(proposal_value)
    lambda_config = document["configuration"]["root_module"]["resources"][0]
    unknown = next(
        item for item in document["resource_changes"]
        if item["address"] == "aws_lambda_function.api"
    )["change"]["after_unknown"]
    if mutation == "wrong_role_reference":
        lambda_config["expressions"]["role"]["references"] = ["aws_iam_role.other.arn"]
    elif mutation == "wrong_secret_reference":
        lambda_config["expressions"]["environment"]["references"] = [
            "aws_rds_cluster.other.master_user_secret"
        ]
    else:
        unknown["environment"][0]["variables"]["UNRELATED_TOKEN"] = True

    result = evaluate(document, proposal_value)

    assert "lambda_configuration_unknown" in codes(result)


def _whole_variables_map_unknown(document):
    """The AWS provider marks the whole map unknown when one value is unknown."""
    lambda_change = next(
        item for item in document["resource_changes"] if item["address"] == "aws_lambda_function.api"
    )["change"]
    lambda_change["after_unknown"]["environment"] = [{"variables": True}]
    lambda_change["after"]["environment"] = [{}]
    planned = next(
        item for item in document["planned_values"]["root_module"]["resources"]
        if item["address"] == "aws_lambda_function.api"
    )
    planned["values"]["environment"] = [{}]


def test_full_plan_evaluator_accepts_a_wholly_unknown_map_beside_literal_variables():
    proposal_value = rds_managed_secret_lambda_proposal(lambda _role: {"STAGE": "prod"})
    document = rds_managed_secret_lambda_plan(proposal_value)
    _whole_variables_map_unknown(document)

    result = evaluate(document, proposal_value)

    assert "lambda_configuration_unknown" not in codes(result)
    assert "policy_critical_value_unknown" not in codes(result)


def test_full_plan_evaluator_rejects_a_wholly_unknown_map_hiding_another_reference():
    proposal_value = rds_managed_secret_lambda_proposal(lambda role: {"ROLE_ARN": role})
    document = rds_managed_secret_lambda_plan(proposal_value)
    _whole_variables_map_unknown(document)

    result = evaluate(document, proposal_value)

    assert "lambda_configuration_unknown" in codes(result)


def test_full_plan_evaluator_rejects_bound_role_trusted_by_another_service():
    proposal_value = rds_managed_secret_lambda_proposal()
    document = rds_managed_secret_lambda_plan(proposal_value)
    role = next(
        item for item in document["planned_values"]["root_module"]["resources"]
        if item["address"] == "aws_iam_role.role"
    )
    role["values"]["assume_role_policy"] = json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [{
                "Effect": "Allow",
                "Principal": {"Service": ["lambda.amazonaws.com", "ec2.amazonaws.com"]},
                "Action": "sts:AssumeRole",
            }],
        }
    )

    result = evaluate(document, proposal_value)

    assert "lambda_execution_role_trust_invalid" in codes(result)


def test_secrets_manager_metadata_read_remains_eligible():
    result = evaluate_application_policy(
        {
            "Statement": {
                "Effect": "Allow",
                "Action": "secretsmanager:DescribeSecret",
                "Resource": "arn:aws:secretsmanager:us-east-1:654654474502:secret:app-AbCdEf",
            }
        }
    )
    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert result.findings == ()


def test_specific_same_account_assume_role_requires_human_review():
    result = evaluate_application_policy(
        {
            "Statement": {
                "Effect": "Allow",
                "Action": "sts:AssumeRole",
                "Resource": "arn:aws:iam::654654474502:role/app/reader",
            }
        }
    )
    assert result.verdict == PlanPolicyVerdict.REVIEW_REQUIRED
    assert "sts_assume_role_requires_review" in codes(result)


def test_external_assume_role_is_denied():
    result = evaluate_application_policy(
        {
            "Statement": {
                "Effect": "Allow",
                "Action": "sts:AssumeRole",
                "Resource": "arn:aws:iam::111122223333:role/external",
            }
        }
    )
    assert result.verdict == PlanPolicyVerdict.DENY
    assert "sts_assume_role_unbounded_denied" in codes(result)


def test_external_account_role_trust_is_denied():
    result = evaluate_role_trust(
        {
            "Statement": {
                "Effect": "Allow",
                "Principal": {"AWS": "arn:aws:iam::111122223333:root"},
                "Action": "sts:AssumeRole",
            }
        }
    )
    assert result.verdict == PlanPolicyVerdict.DENY
    assert "iam_external_trust_denied" in codes(result)


def test_same_account_role_trust_requires_human_review():
    result = evaluate_role_trust(
        {
            "Statement": {
                "Effect": "Allow",
                "Principal": {"AWS": f"arn:aws:iam::{ACCOUNT}:root"},
                "Action": "sts:AssumeRole",
            }
        }
    )
    assert result.verdict == PlanPolicyVerdict.REVIEW_REQUIRED
    assert "iam_same_account_trust_requires_review" in codes(result)


def test_allow_not_principal_trust_is_denied():
    result = evaluate_role_trust(
        {
            "Statement": {
                "Effect": "Allow",
                "NotPrincipal": {"AWS": f"arn:aws:iam::{ACCOUNT}:role/blocked"},
                "Action": "sts:AssumeRole",
            }
        }
    )
    assert result.verdict == PlanPolicyVerdict.DENY
    assert "iam_not_principal_trust_denied" in codes(result)


def test_exact_aws_service_trust_is_accepted_without_extra_review():
    result = evaluate_role_trust(
        {
            "Statement": {
                "Effect": "Allow",
                "Principal": {"Service": "lambda.amazonaws.com"},
                "Action": "sts:AssumeRole",
            }
        }
    )
    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert result.findings == ()


def test_non_admin_managed_policy_attachment_requires_human_review():
    resources = [
        resource(
            "aws_iam_role.application",
            "aws_iam_role",
            {
                "name": "application",
                "assume_role_policy": json.dumps(
                    {
                        "Statement": {
                            "Effect": "Allow",
                            "Principal": {"Service": "lambda.amazonaws.com"},
                            "Action": "sts:AssumeRole",
                        }
                    }
                ),
            },
        ),
        resource(
            "aws_iam_role_policy_attachment.runtime",
            "aws_iam_role_policy_attachment",
            {"policy_arn": "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"},
        ),
        resource("terraform_data.account_guard", "terraform_data", {"input": None}),
    ]
    generated = proposal(
        [
            {
                "resource_id": "application",
                "resource_type": "aws_iam_role",
                "name": "application",
                "arguments": {
                    "name": "application",
                    "assume_role_policy": {
                        "Version": "2012-10-17",
                        "Statement": {
                            "Effect": "Allow",
                            "Principal": {"Service": "lambda.amazonaws.com"},
                            "Action": "sts:AssumeRole",
                        },
                    },
                },
                "outputs": [{"name": "name", "value_type": "string"}],
                "rationale": "Lambda runtime role.",
            },
            {
                "resource_id": "runtime",
                "resource_type": "aws_iam_role_policy_attachment",
                "name": "runtime",
                "arguments": {
                    "role": {
                        "kind": "resource_reference",
                        "resource_id": "application",
                        "output_name": "name",
                        "value_type": "string",
                    },
                    "policy_arn": "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole",
                },
                "rationale": "Permit application logging.",
            },
        ]
    )
    document = plan(resources, [change(item["address"], item["type"]) for item in resources])
    result = evaluate(document, generated)
    assert result.verdict == PlanPolicyVerdict.REVIEW_REQUIRED
    assert "iam_managed_policy_contents_unverified" in codes(result)


def test_wildcard_role_trust_and_administrator_attachment_are_denied():
    resources = [
        resource("aws_iam_role.application", "aws_iam_role", {"assume_role_policy": json.dumps({"Statement": {"Effect": "Allow", "Principal": "*", "Action": "sts:AssumeRole"}})}),
        resource("aws_iam_role_policy_attachment.admin", "aws_iam_role_policy_attachment", {"policy_arn": "arn:aws:iam::aws:policy/AdministratorAccess"}),
        resource("terraform_data.account_guard", "terraform_data", {"input": None}),
    ]
    generated = [
        {"resource_id": "application", "resource_type": "aws_iam_role", "name": "application", "arguments": {"name": "application", "assume_role_policy": json.dumps({"Statement": {"Effect": "Allow", "Principal": "*", "Action": "sts:AssumeRole"}})}, "rationale": "Application role."},
        {"resource_id": "admin", "resource_type": "aws_iam_role_policy_attachment", "name": "admin", "arguments": {"role": "application", "policy_arn": "arn:aws:iam::aws:policy/AdministratorAccess"}, "rationale": "Test denied attachment."},
    ]
    document = plan(resources, [change(item["address"], item["type"]) for item in resources])
    result = evaluate(document, proposal(generated))
    assert {"iam_wildcard_trust", "iam_administrator_access_attached"}.issubset(codes(result))


@pytest.mark.parametrize(
    "kind,values,expected",
    [
        ("aws_db_instance", {"publicly_accessible": True, "storage_encrypted": True, "backup_retention_period": 7}, "database_publicly_accessible"),
        ("aws_db_instance", {"publicly_accessible": False, "storage_encrypted": False, "backup_retention_period": 7}, "database_encryption_required"),
        ("aws_db_instance", {"storage_encrypted": True, "backup_retention_period": 7}, "database_publicly_accessible"),
    ],
)
def test_database_publicness_and_encryption_fail_closed(kind, values, expected):
    address = f"{kind}.database"
    resources = [resource(address, kind, values), resource("terraform_data.account_guard", "terraform_data", {"input": None})]
    proposal_value = proposal([{"resource_id": "database", "resource_type": kind, "name": "database", "arguments": {"identifier": "database", **values}, "rationale": "Database."}])
    result = evaluate(plan(resources, [change(address, kind), change("terraform_data.account_guard", "terraform_data")]), proposal_value)
    assert expected in codes(result)


def test_new_aurora_cluster_requires_same_plan_private_instance():
    cluster = resource("aws_rds_cluster.database", "aws_rds_cluster", {"storage_encrypted": True})
    instance = resource("aws_rds_cluster_instance.writer", "aws_rds_cluster_instance", {"publicly_accessible": False})
    cluster_change = change(cluster["address"], cluster["type"])
    instance_change = change(instance["address"], instance["type"], after={"publicly_accessible": False})
    document = {"resource_changes": [cluster_change, instance_change], "configuration": {"root_module": {
        "resources": [{"address": instance["address"], "expressions": {"cluster_identifier": {
            "references": ["aws_rds_cluster.database", "aws_rds_cluster.database.id"]}}}],
    }}}
    resources = (cluster, instance)
    assert _database_public_access_is_safe(document, resources, cluster, cluster["values"])
    instance["values"]["publicly_accessible"] = True
    assert not _database_public_access_is_safe(document, resources, cluster, cluster["values"])
    instance["values"]["publicly_accessible"] = False
    instance_change["change"]["after_unknown"] = {"publicly_accessible": True}
    assert not _database_public_access_is_safe(document, resources, cluster, cluster["values"])
    instance_change["change"]["after_unknown"] = {}
    cluster_change["change"]["actions"] = ["update"]
    assert not _database_public_access_is_safe(document, resources, cluster, cluster["values"])


@pytest.mark.parametrize(
    "kind,retention",
    [
        ("aws_db_instance", _OMIT),
        ("aws_db_instance", "seven"),
        ("aws_rds_cluster", _OMIT),
        ("aws_rds_cluster", 1.5),
    ],
)
def test_rds_backup_retention_must_be_explicit_and_well_formed(kind, retention):
    values = {"publicly_accessible": False, "storage_encrypted": True}
    if retention is not _OMIT:
        values["backup_retention_period"] = retention
    address = f"{kind}.database"
    resources = [
        resource(address, kind, values),
        resource("terraform_data.account_guard", "terraform_data", {"input": None}),
    ]
    proposal_value = proposal(
        [
            {
                "resource_id": "database",
                "resource_type": kind,
                "name": "database",
                "arguments": {"identifier": "database", **values},
                "rationale": "Database with an explicit backup policy.",
            }
        ]
    )
    result = evaluate(
        plan(resources, [change(address, kind), change("terraform_data.account_guard", "terraform_data")]),
        proposal_value,
    )
    assert "database_backup_retention_invalid" in codes(result)


@pytest.mark.parametrize(
    "kind,retention,expected",
    [
        ("aws_db_instance", 0, "database_backup_retention_disabled"),
        ("aws_db_instance", -1, "database_backup_retention_invalid"),
        ("aws_db_instance", 36, "database_backup_retention_invalid"),
        ("aws_db_instance", True, "database_backup_retention_invalid"),
        ("aws_rds_cluster", 0, "database_backup_retention_invalid"),
        ("aws_rds_cluster", 7, None),
    ],
)
def test_rds_backup_retention_is_bounded_and_disabled_instance_backups_require_review(kind, retention, expected):
    values = {
        "publicly_accessible": False,
        "storage_encrypted": True,
        "backup_retention_period": retention,
    }
    address = f"{kind}.database"
    resources = [
        resource(address, kind, values),
        resource("terraform_data.account_guard", "terraform_data", {"input": None}),
    ]
    proposal_value = proposal(
        [
            {
                "resource_id": "database",
                "resource_type": kind,
                "name": "database",
                "arguments": {"identifier": "database", **values},
                "rationale": "Database with an explicit backup policy.",
            }
        ]
    )
    result = evaluate(
        plan(resources, [change(address, kind), change("terraform_data.account_guard", "terraform_data")]),
        proposal_value,
    )
    if expected is None:
        assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
        assert "database_backup_retention_invalid" not in codes(result)
    else:
        assert expected in codes(result)


@pytest.mark.parametrize(
    "skip_snapshot,identifier,expected",
    [
        (True, None, "rds_final_snapshot_skipped"),
        (False, "final-database-snapshot", None),
        (False, None, "rds_final_snapshot_identifier_missing"),
    ],
)
def test_rds_replacement_requires_valid_final_snapshot_or_explicit_review(skip_snapshot, identifier, expected):
    address = "aws_db_instance.database"
    before = {
        "tags": ownership_scope().tags(),
        "skip_final_snapshot": skip_snapshot,
        "final_snapshot_identifier": identifier,
    }
    values = {
        "publicly_accessible": False,
        "storage_encrypted": True,
        "backup_retention_period": 7,
    }
    document = plan(
        [
            resource(address, "aws_db_instance", values),
            resource("terraform_data.account_guard", "terraform_data", {"input": None}),
        ],
        [
            change(
                address,
                "aws_db_instance",
                ("delete", "create"),
                before=before,
                after={"tags": ownership_scope().tags()},
            ),
            change("terraform_data.account_guard", "terraform_data"),
        ],
    )
    proposal_value = proposal(
        [
            {
                "resource_id": "database",
                "resource_type": "aws_db_instance",
                "name": "database",
                "arguments": {"identifier": "database", **values},
                "rationale": "Database with explicit retention and encryption.",
            }
        ]
    )
    result = evaluate(document, proposal_value)
    if expected is None:
        assert result.verdict == PlanPolicyVerdict.REVIEW_REQUIRED
        assert "rds_final_snapshot_skipped" not in codes(result)
        assert "destructive_change_requires_review" in codes(result)
    else:
        assert expected in codes(result)


@pytest.mark.parametrize(
    "before,expected",
    [
        ({"skip_final_snapshot": True}, "rds_final_snapshot_skipped"),
        ({"skip_final_snapshot": False, "final_snapshot_identifier": "final-db"}, None),
        ({"skip_final_snapshot": False}, "rds_final_snapshot_identifier_missing"),
        ({"skip_final_snapshot": "unknown"}, "rds_final_snapshot_setting_unknown"),
    ],
)
def test_rds_delete_final_snapshot_policy(before, expected):
    findings = []
    _check_rds_final_snapshot_changes(
        {
            "resource_changes": [
                {
                    "address": "aws_db_instance.database",
                    "type": "aws_db_instance",
                    "change": {"actions": ["delete"], "before": before},
                }
            ]
        },
        findings,
    )
    codes_found = {finding.code for finding in findings}
    if expected is None:
        assert "rds_final_snapshot_skipped" not in codes_found
        assert "rds_final_snapshot_identifier_missing" not in codes_found
    else:
        assert expected in codes_found


def test_unexpected_region_or_resource_inventory_is_denied():
    wrong_region = plan()
    wrong_region["configuration"]["provider_config"]["aws"]["expressions"]["region"]["constant_value"] = "eu-west-1"
    assert evaluate(wrong_region).verdict == PlanPolicyVerdict.DENY
    extra = plan()
    extra["planned_values"]["root_module"]["resources"].append(resource("aws_s3_bucket.extra", "aws_s3_bucket", {"bucket": "unapproved"}))
    assert "plan_resource_inventory_mismatch" in codes(evaluate(extra))


@pytest.mark.parametrize("guard", [None, "${true}", '${data.aws_caller_identity.trusted.account_id == "111111111111"}'])
def test_missing_or_mismatched_trusted_account_guard_is_denied(guard):
    trusted = {
        "data": {"aws_caller_identity": {"trusted": {}}},
        "resource": {"terraform_data": {"account_guard": {"lifecycle": {"precondition": {"condition": guard}}}}},
    }
    result = evaluate_generated_plan_policy(
        plan(),
        proposal(),
        expected_account_id=ACCOUNT,
        expected_region=REGION,
        ownership_scope=ownership_scope(),
        trusted_configuration=trusted,
    )
    assert result.verdict == PlanPolicyVerdict.DENY
    assert "plan_policy_input_invalid" in codes(result)


def test_nested_unproposed_resource_is_not_hidden_from_inventory():
    document = plan()
    document["planned_values"]["root_module"]["child_modules"] = [
        {"resources": [resource("module.hidden.aws_s3_bucket.extra", "aws_s3_bucket", {"bucket": "extra"})]}
    ]
    result = evaluate(document)
    assert result.verdict == PlanPolicyVerdict.DENY
    assert "plan_resource_inventory_mismatch" in codes(result)


def test_unexplained_unknown_plan_shape_fails_closed_without_echoing_values():
    secret = "super-secret-plan-value"
    document = plan()
    document["planned_values"]["root_module"]["resources"] = secret
    result = evaluate(document)
    assert result.verdict == PlanPolicyVerdict.DENY
    assert secret not in repr(result)


def test_delete_replacement_and_sensitive_change_require_human_review():
    document = plan()
    document["resource_changes"] = [
        change("aws_s3_bucket.bucket", "aws_s3_bucket", ("delete",), before_sensitive={"secret": True}),
        change("aws_s3_bucket_public_access_block.public_access", "aws_s3_bucket_public_access_block"),
        change("aws_s3_bucket_policy.transport_policy", "aws_s3_bucket_policy", ("delete",)),
        change(
            "aws_s3_bucket_server_side_encryption_configuration.encryption",
            "aws_s3_bucket_server_side_encryption_configuration",
            ("delete",),
        ),
        change(
            "aws_s3_bucket_ownership_controls.ownership",
            "aws_s3_bucket_ownership_controls",
            ("delete",),
        ),
        change("terraform_data.account_guard", "terraform_data"),
    ]
    result = evaluate(document)
    assert result.verdict == PlanPolicyVerdict.REVIEW_REQUIRED
    assert {"destructive_change_requires_review", "sensitive_change_requires_review"}.issubset(codes(result))


def test_delete_requires_matching_ownership_on_the_existing_resource():
    document = plan()
    document["resource_changes"][0] = change(
        "aws_s3_bucket.bucket",
        "aws_s3_bucket",
        ("delete",),
        before={"tags": {**ownership_scope().tags(), "DavDeployPlanId": "another-plan"}},
    )

    result = evaluate(document)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "resource_ownership_tags_mismatch" in codes(result)


def test_replacement_with_matching_ownership_on_both_sides_requires_review():
    document = plan()
    document["resource_changes"][0] = change(
        "aws_s3_bucket.bucket",
        "aws_s3_bucket",
        ("delete", "create"),
    )

    result = evaluate(document)

    assert result.verdict == PlanPolicyVerdict.REVIEW_REQUIRED
    assert "destructive_change_requires_review" in codes(result)
    assert "resource_ownership_tags_mismatch" not in codes(result)


def test_replacement_requires_matching_ownership_before_and_after():
    document = plan()
    document["resource_changes"][0] = change(
        "aws_s3_bucket.bucket",
        "aws_s3_bucket",
        ("delete", "create"),
        before={"tags": {**ownership_scope().tags(), "DavDeployPlanId": "another-plan"}},
        after={"tags": ownership_scope().tags()},
    )

    result = evaluate(document)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "resource_ownership_tags_mismatch" in codes(result)


@pytest.mark.parametrize("actions", [("update",), ("delete",), ("delete", "create")])
def test_existing_resource_accepts_prior_source_revision_for_same_plan(actions):
    document = plan()
    existing = change("aws_s3_bucket.bucket", "aws_s3_bucket", actions)
    existing["change"]["before"]["tags"]["DavDeploySourceRevision"] = (
        "sha256:" + "a" * 64
    )
    document["resource_changes"][0] = existing
    if actions == ("delete",):
        # Deleted resources may not appear in planned_values. Their before
        # values still need to prove stable ownership and a valid prior revision.
        document["planned_values"]["root_module"]["resources"] = document[
            "planned_values"
        ]["root_module"]["resources"][1:]

    result = evaluate(document)

    assert "resource_ownership_tags_mismatch" not in codes(result)
    assert "resource_ownership_tags_missing" not in codes(result)
    if actions in (("delete",), ("delete", "create")):
        assert "destructive_change_requires_review" in codes(result)


def test_existing_resource_requires_well_formed_prior_source_revision():
    document = plan()
    existing = change("aws_s3_bucket.bucket", "aws_s3_bucket", ("update",))
    existing["change"]["before"]["tags"]["DavDeploySourceRevision"] = "old-revision"
    document["resource_changes"][0] = existing

    result = evaluate(document)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "resource_ownership_tags_mismatch" in codes(result)


def test_desired_resource_requires_exact_current_source_revision():
    document = plan()
    document["resource_changes"][0]["change"]["after"]["tags"][
        "DavDeploySourceRevision"
    ] = "sha256:" + "a" * 64

    result = evaluate(document)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "resource_ownership_tags_mismatch" in codes(result)


@pytest.mark.parametrize("actions", [("forget",), ("update", "forget")])
def test_unknown_managed_aws_actions_are_denied(actions):
    document = plan()
    document["resource_changes"][0] = change("aws_s3_bucket.bucket", "aws_s3_bucket", actions)

    result = evaluate(document)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "plan_policy_input_invalid" in codes(result)


def test_delete_of_resource_outside_proposal_is_denied():
    document = plan()
    document["resource_changes"].append(change("aws_s3_bucket.unowned", "aws_s3_bucket", ("delete",)))
    result = evaluate(document)
    assert result.verdict == PlanPolicyVerdict.DENY
    assert "unproposed_resource_change" in codes(result)


def test_dynamodb_pitr_enabled_with_valid_recovery_period_passes_recovery_policy():
    document, proposal_value = dynamodb_case(
        [{"enabled": True, "recovery_period_in_days": 35}], backup_required=True
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert not {"dynamodb_pitr_required", "dynamodb_pitr_recovery_period_invalid"} & codes(result)


def test_dynamodb_pitr_disabled_is_denied_even_when_backups_are_not_requested():
    document, proposal_value = dynamodb_case(
        [{"enabled": False, "recovery_period_in_days": 35}]
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "dynamodb_pitr_required" in codes(result)


@pytest.mark.parametrize(
    "pitr",
    [None, [{"enabled": False, "recovery_period_in_days": 35}]],
)
def test_dynamodb_backup_requirement_denies_missing_or_disabled_pitr(pitr):
    document, proposal_value = dynamodb_case(pitr, backup_required=True)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "dynamodb_pitr_required" in codes(result)


@pytest.mark.parametrize("unknown_path", ["enabled", "recovery_period_in_days"])
def test_unknown_dynamodb_pitr_values_are_denied(unknown_path):
    document, proposal_value = dynamodb_case(
        [{"enabled": True, "recovery_period_in_days": 30}],
        after_unknown={"point_in_time_recovery": {unknown_path: True}},
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)


@pytest.mark.parametrize("recovery_period", [None, 0, 36, True, "30"])
def test_dynamodb_pitr_enabled_requires_bounded_integer_recovery_period(recovery_period):
    document, proposal_value = dynamodb_case(
        [{"enabled": True, "recovery_period_in_days": recovery_period}],
        backup_required=True,
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "dynamodb_pitr_recovery_period_invalid" in codes(result)


def test_dynamodb_pitr_policy_findings_do_not_include_plan_values():
    document, proposal_value = dynamodb_case(
        [{"enabled": False, "recovery_period_in_days": 35}]
    )
    document["planned_values"]["root_module"]["resources"][-1]["values"][
        "sensitive_customer_value"
    ] = "private-data-marker"

    result = evaluate(document, proposal_value)

    assert "dynamodb_pitr_required" in codes(result)
    assert "private-data-marker" not in repr(result)


@pytest.mark.parametrize(
    ("field", "value", "expected_code"),
    [
        ("name", "", "dynamodb_table_identity_invalid"),
        ("hash_key", None, "dynamodb_table_identity_invalid"),
        ("billing_mode", "PROVISIONED", "dynamodb_billing_mode_unsupported"),
        ("deletion_protection_enabled", False, "dynamodb_deletion_protection_required"),
        ("server_side_encryption", {"enabled": False}, "dynamodb_encryption_required"),
    ],
)
def test_dynamodb_unsafe_table_settings_are_denied(field, value, expected_code):
    document, proposal_value = dynamodb_case(
        [{"enabled": True, "recovery_period_in_days": 35}]
    )
    table = document["planned_values"]["root_module"]["resources"][-1]["values"]
    table[field] = value

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert expected_code in codes(result)


def test_dynamodb_plan_requires_known_identity_and_on_demand_settings():
    document, proposal_value = dynamodb_case(
        [{"enabled": True, "recovery_period_in_days": 35}],
        after_unknown={"name": True, "billing_mode": True},
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)


def test_kinesis_safe_module_shape_is_eligible_for_review():
    document, proposal_value = kinesis_case()

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert not any(code.startswith("kinesis_") for code in codes(result))


@pytest.mark.parametrize(
    ("field", "value", "expected_code"),
    [
        ("name", "", "kinesis_stream_name_invalid"),
        ("shard_count", 2, "kinesis_shard_count_unsupported"),
        ("retention_period", 48, "kinesis_retention_period_unsupported"),
        ("encryption_type", "NONE", "kinesis_encryption_required"),
        ("kms_key_id", "customer-key-id", "kinesis_key_unsupported"),
        (
            "stream_mode_details",
            {"stream_mode": "ON_DEMAND"},
            "kinesis_stream_mode_unsupported",
        ),
    ],
)
def test_kinesis_unsafe_stream_settings_are_denied(field, value, expected_code):
    document, proposal_value = kinesis_case(values={field: value})

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert expected_code in codes(result)


@pytest.mark.parametrize(
    "unknown_path",
    [
        "name",
        "shard_count",
        "retention_period",
        "encryption_type",
        "kms_key_id",
        "stream_mode_details",
    ],
)
def test_unknown_kinesis_safety_values_are_denied(unknown_path):
    document, proposal_value = kinesis_case(after_unknown={unknown_path: True})

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)


def test_kinesis_policy_findings_do_not_echo_plan_values():
    document, proposal_value = kinesis_case(
        values={"kms_key_id": "sensitive-customer-key-marker"}
    )

    result = evaluate(document, proposal_value)

    assert "kinesis_key_unsupported" in codes(result)
    assert "sensitive-customer-key-marker" not in repr(result)


def _batch_container_properties(document):
    job = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["type"] == "aws_batch_job_definition"
    )
    return job["values"]["container_properties"]


def _set_batch_container_properties(document, **updates):
    job = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["type"] == "aws_batch_job_definition"
    )
    properties = json.loads(job["values"]["container_properties"])
    properties.update(updates)
    job["values"]["container_properties"] = json.dumps(properties)


def test_batch_fargate_supported_shape_is_eligible_for_human_review():
    document, proposal_value = batch_fargate_case()

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.REVIEW_REQUIRED
    assert set(codes(result)) == {"batch_role_permissions_unverified"}


@pytest.mark.parametrize(
    ("compute_values", "expected_code"),
    [
        ({"type": "UNMANAGED"}, "batch_compute_environment_unsupported"),
        (
            {
                "compute_resources": [
                    {
                        "type": "EC2",
                        "max_vcpus": 6,
                        "subnets": ["subnet-private"],
                        "security_group_ids": ["sg-batch"],
                    }
                ]
            },
            "batch_compute_type_unsupported",
        ),
        (
            {
                "compute_resources": [
                    {
                        "type": "FARGATE",
                        "max_vcpus": 7,
                        "subnets": ["subnet-private"],
                        "security_group_ids": ["sg-batch"],
                    }
                ]
            },
            "batch_capacity_limit_exceeded",
        ),
    ],
)
def test_batch_compute_environment_requires_managed_bounded_fargate(
    compute_values, expected_code
):
    document, proposal_value = batch_fargate_case(compute_values=compute_values)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert expected_code in codes(result)


def test_batch_queue_must_bind_one_same_plan_compute_environment():
    document, proposal_value = batch_fargate_case(queue_references=[])

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "batch_job_queue_compute_environment_unbound" in codes(result)


def test_batch_queue_accepts_unknown_environment_arn_with_exact_same_plan_reference():
    document, proposal_value = batch_fargate_case(
        queue_values={
            "compute_environment_order": [
                {"order": 1, "compute_environment": None}
            ]
        },
        unknowns={
            "aws_batch_job_queue": {
                "compute_environment_order": [{"compute_environment": True}]
            }
        },
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.REVIEW_REQUIRED
    assert "batch_job_queue_compute_environment_unbound" not in codes(result)
    assert "batch_role_permissions_unverified" in codes(result)


def test_batch_queue_rejects_multiple_compute_environment_bindings():
    document, proposal_value = batch_fargate_case(
        queue_values={
            "compute_environment_order": [
                {"order": 1, "compute_environment": "first"},
                {"order": 2, "compute_environment": "second"},
            ]
        }
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "batch_job_queue_order_invalid" in codes(result)


@pytest.mark.parametrize(
    ("job_values", "property_updates", "expected_code"),
    [
        ({"type": "multinode"}, {}, "batch_job_definition_unsupported"),
        ({"platform_capabilities": ["EC2"]}, {}, "batch_job_definition_unsupported"),
        (
            {},
            {"image": "public.ecr.aws/library/busybox:latest"},
            "batch_image_digest_required",
        ),
        ({}, {"privileged": True}, "batch_privileged_container_denied"),
        (
            {},
            {
                "resourceRequirements": [
                    {"type": "VCPU", "value": "0.25"},
                    {"type": "MEMORY", "value": "4096"},
                ]
            },
            "batch_job_resource_requirements_unsupported",
        ),
        (
            {},
            {"executionRoleArn": "arn:aws:iam::111111111111:role/execution"},
            "batch_execution_role_scope_invalid",
        ),
    ],
)
def test_batch_job_definition_rejects_unsafe_or_unpinned_settings(
    job_values, property_updates, expected_code
):
    document, proposal_value = batch_fargate_case(job_values=job_values)
    _set_batch_container_properties(document, **property_updates)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert expected_code in codes(result)


@pytest.mark.parametrize(
    ("job_values", "expected_code"),
    [
        ({"retry_strategy": [{"attempts": 4}]}, "batch_retry_attempts_invalid"),
        ({"retry_strategy": []}, "batch_retry_strategy_invalid"),
        ({"timeout": [{"attempt_duration_seconds": 3601}]}, "batch_timeout_out_of_bounds"),
        ({"timeout": []}, "batch_timeout_required"),
    ],
)
def test_batch_job_definition_requires_bounded_retries_and_timeout(job_values, expected_code):
    document, proposal_value = batch_fargate_case(job_values=job_values)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert expected_code in codes(result)


def test_batch_job_rejects_plaintext_secret_environment_names():
    document, proposal_value = batch_fargate_case()
    _set_batch_container_properties(
        document,
        environment=[{"name": "API_TOKEN", "value": "sensitive-value-marker"}],
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "batch_plaintext_secret_environment_denied" in codes(result)
    assert "sensitive-value-marker" not in repr(result)


def test_batch_job_rejects_batch_reserved_environment_names():
    document, proposal_value = batch_fargate_case()
    _set_batch_container_properties(
        document,
        environment=[{"name": "AWS_BATCH_JOB_ATTEMPT", "value": "override"}],
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "batch_reserved_environment_name_denied" in codes(result)


def test_batch_public_ip_assignment_is_a_review_finding():
    document, proposal_value = batch_fargate_case()
    _set_batch_container_properties(
        document,
        networkConfiguration={"assignPublicIp": "ENABLED"},
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.REVIEW_REQUIRED
    assert "batch_public_ip_enabled_review" in codes(result)


def test_batch_private_ip_assignment_does_not_add_public_ip_review():
    document, proposal_value = batch_fargate_case()
    _set_batch_container_properties(
        document,
        networkConfiguration={"assignPublicIp": "DISABLED"},
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.REVIEW_REQUIRED
    assert "batch_role_permissions_unverified" in codes(result)
    assert "batch_public_ip_enabled_review" not in codes(result)


def test_batch_unknown_capacity_is_denied_without_echoing_values():
    document, proposal_value = batch_fargate_case(
        unknowns={
            "aws_batch_compute_environment": {
                "compute_resources": [{"max_vcpus": True}]
            }
        }
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "batch_plan_values_unknown" in codes(result)


def test_efs_safe_module_shape_and_security_group_nfs_ingress_pass():
    document, proposal_value = efs_case()

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert not any(code.startswith("efs_") for code in codes(result))


def test_efs_nfs_ingress_must_target_the_mount_target_security_group():
    document, proposal_value = efs_case()
    nfs = next(
        item
        for item in document["configuration"]["root_module"]["resources"]
        if item["address"] == "aws_vpc_security_group_ingress_rule.nfs"
    )
    nfs["expressions"]["security_group_id"]["references"] = [
        "aws_security_group.unattached.id"
    ]

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "efs_nfs_ingress_target_binding_invalid" in codes(result)


def test_efs_mount_target_requires_a_same_plan_security_group_reference():
    document, proposal_value = efs_case()
    mount_target = document["configuration"]["root_module"]["resources"][0]
    mount_target["expressions"]["security_groups"]["references"] = [
        "aws_security_group.unattached.id"
    ]

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "efs_mount_target_security_group_binding_invalid" in codes(result)


def test_efs_file_system_requires_a_same_plan_mount_target():
    document, proposal_value = efs_case()
    document["planned_values"]["root_module"]["resources"] = [
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["type"] != "aws_efs_mount_target"
    ]
    document["resource_changes"] = [
        item
        for item in document["resource_changes"]
        if item["type"] != "aws_efs_mount_target"
    ]
    proposal_value = proposal(
        [
            item.model_dump(mode="json", exclude_none=True)
            for item in proposal_value.resources
            if item.resource_type != "aws_efs_mount_target"
        ]
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "efs_mount_target_missing" in codes(result)


def test_efs_mount_target_security_group_requires_same_plan_nfs_ingress():
    document, proposal_value = efs_case()
    document["planned_values"]["root_module"]["resources"] = [
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["type"] != "aws_vpc_security_group_ingress_rule"
    ]
    document["resource_changes"] = [
        item
        for item in document["resource_changes"]
        if item["type"] != "aws_vpc_security_group_ingress_rule"
    ]
    document["configuration"]["root_module"]["resources"] = [
        item
        for item in document["configuration"]["root_module"]["resources"]
        if item["address"] != "aws_vpc_security_group_ingress_rule.nfs"
    ]
    proposal_value = proposal(
        [
            item.model_dump(mode="json", exclude_none=True)
            for item in proposal_value.resources
            if item.resource_type != "aws_vpc_security_group_ingress_rule"
        ]
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "efs_nfs_ingress_missing" in codes(result)


def test_efs_mount_target_must_reference_exactly_one_same_plan_file_system():
    document, proposal_value = efs_case()
    mount_target = document["configuration"]["root_module"]["resources"][0]
    mount_target["expressions"]["file_system_id"]["references"] = [
        "aws_efs_file_system.other.id"
    ]

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "efs_mount_target_file_system_binding_invalid" in codes(result)


@pytest.mark.parametrize(
    ("field", "value", "expected_code"),
    [
        ("encrypted", False, "efs_encryption_required"),
        ("performance_mode", "maxIO", "efs_performance_mode_unsupported"),
        ("throughput_mode", "elastic", "efs_throughput_mode_unsupported"),
    ],
)
def test_efs_unsafe_file_system_settings_are_denied(field, value, expected_code):
    document, proposal_value = efs_case(values={field: value})

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert expected_code in codes(result)


@pytest.mark.parametrize("unknown_path", ["encrypted", "performance_mode", "throughput_mode"])
def test_unknown_efs_file_system_settings_are_denied(unknown_path):
    document, proposal_value = efs_case(after_unknown={unknown_path: True})

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)


@pytest.mark.parametrize(
    "ingress_values",
    [
        {"cidr_ipv4": "10.0.0.0/8", "referenced_security_group_id": None},
        {"from_port": 2048},
        {"to_port": 2050},
        {"ip_protocol": "-1"},
        {"referenced_security_group_id": None},
        {"prefix_list_id": "pl-private", "referenced_security_group_id": None},
    ],
)
def test_efs_nfs_ingress_must_be_exact_port_from_security_group(ingress_values):
    document, proposal_value = efs_case(ingress_values=ingress_values)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "efs_nfs_ingress_unsupported" in codes(result)


def test_unknown_efs_nfs_ingress_is_denied():
    document, proposal_value = efs_case(
        ingress_values={"referenced_security_group_id": None},
        ingress_unknown={"referenced_security_group_id": True},
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)


def test_efs_nfs_ingress_without_known_protocol_is_denied():
    document, proposal_value = efs_case(ingress_values={"ip_protocol": None})

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "efs_nfs_ingress_unknown" in codes(result)


def test_efs_policy_findings_do_not_echo_plan_values():
    document, proposal_value = efs_case(
        values={"throughput_mode": "private-mode-marker"}
    )

    result = evaluate(document, proposal_value)

    assert "efs_throughput_mode_unsupported" in codes(result)
    assert "private-mode-marker" not in repr(result)


def test_redis_safe_authenticated_module_shape_passes():
    document, proposal_value = redis_case(
        after_unknown={"security_group_ids": True}
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.REVIEW_REQUIRED
    assert "sensitive_change_requires_review" in codes(result)
    assert not any(code.startswith("redis_") for code in codes(result))


@pytest.mark.parametrize(
    ("field", "value", "expected_code"),
    [
        ("replication_group_id", "", "redis_identity_invalid"),
        ("engine", "valkey", "redis_engine_unsupported"),
        ("engine_version", "6.2", "redis_engine_version_unsupported"),
        ("node_type", "cache.r7g.large", "redis_node_type_unsupported"),
        ("num_cache_clusters", 2, "redis_cluster_size_unsupported"),
        ("port", 6380, "redis_port_unsupported"),
        ("auth_token_update_strategy", "ROTATE", "redis_auth_strategy_unsupported"),
        ("transit_encryption_mode", "preferred", "redis_tls_mode_unsupported"),
        ("automatic_failover_enabled", True, "redis_failover_shape_unsupported"),
        ("multi_az_enabled", True, "redis_multi_az_shape_unsupported"),
        ("at_rest_encryption_enabled", False, "redis_at_rest_encryption_required"),
        ("transit_encryption_enabled", False, "redis_transit_encryption_required"),
        ("auth_token", "short", "redis_auth_token_invalid"),
        ("subnet_group_name", "", "redis_network_binding_invalid"),
    ],
)
def test_unsafe_redis_replication_group_settings_are_denied(field, value, expected_code):
    document, proposal_value = redis_case(values={field: value})

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert expected_code in codes(result)


@pytest.mark.parametrize(
    "unknown_path",
    [
        "replication_group_id",
        "engine",
        "engine_version",
        "node_type",
        "num_cache_clusters",
        "port",
        "auth_token",
        "auth_token_update_strategy",
        "subnet_group_name",
        "at_rest_encryption_enabled",
        "transit_encryption_enabled",
        "transit_encryption_mode",
        "automatic_failover_enabled",
        "multi_az_enabled",
    ],
)
def test_unknown_redis_replication_group_settings_are_denied(unknown_path):
    document, proposal_value = redis_case(after_unknown={unknown_path: True})

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)


def test_redis_auth_token_must_be_marked_sensitive():
    document, proposal_value = redis_case(auth_token_sensitive=False)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "redis_auth_token_not_sensitive" in codes(result)


def test_redis_invalid_auth_token_is_never_echoed_in_findings():
    token = "Redis token value with spaces"
    document, proposal_value = redis_case(values={"auth_token": token})

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "redis_auth_token_invalid" in codes(result)
    assert token not in repr(result)


@pytest.mark.parametrize(
    "ingress_values",
    [
        {"cidr_ipv4": "10.0.0.0/8", "referenced_security_group_id": None},
        {"from_port": 6378},
        {"to_port": 6380},
        {"ip_protocol": "-1"},
        {"referenced_security_group_id": None},
        {"prefix_list_id": "pl-private", "referenced_security_group_id": None},
    ],
)
def test_redis_ingress_requires_exact_tcp_port_from_security_group(ingress_values):
    document, proposal_value = redis_case(ingress_values=ingress_values)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "redis_ingress_unsupported" in codes(result)


def test_unknown_redis_ingress_source_is_denied():
    document, proposal_value = redis_case(
        ingress_values={"referenced_security_group_id": None},
        ingress_unknown={"referenced_security_group_id": True},
    )

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "policy_critical_value_unknown" in codes(result)


def test_redis_ingress_must_bind_to_replication_group_security_group():
    document, proposal_value = redis_case()
    ingress_configuration = next(
        resource
        for resource in document["configuration"]["root_module"]["resources"]
        if resource["address"] == "aws_vpc_security_group_ingress_rule.redis"
    )
    ingress_configuration["expressions"]["security_group_id"]["references"] = [
        "aws_security_group.unrelated.id"
    ]

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "redis_ingress_group_binding_invalid" in codes(result)


def test_redis_inline_ingress_on_bound_replication_group_security_group_passes():
    document, proposal_value = redis_case()
    security_group = next(
        resource
        for resource in document["planned_values"]["root_module"]["resources"]
        if resource["type"] == "aws_security_group"
    )
    security_group["values"]["ingress"] = [
        {
            "protocol": "tcp",
            "from_port": 6379,
            "to_port": 6379,
            "security_groups": ["sg-application"],
            "cidr_blocks": [],
            "ipv6_cidr_blocks": [],
            "prefix_list_ids": [],
            "self": False,
        }
    ]

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.REVIEW_REQUIRED
    assert "redis_ingress_group_binding_invalid" not in codes(result)


def step_functions_lambda_case():
    document = plan()
    root_resources = document["planned_values"]["root_module"]["resources"]
    worker_arn = f"arn:aws:lambda:{REGION}:{ACCOUNT}:function:workflow-worker"
    role_arn = f"arn:aws:iam::{ACCOUNT}:role/workflow"
    lambda_role_arn = f"arn:aws:iam::{ACCOUNT}:role/lambda-execution"
    role_trust = json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Principal": {"Service": "states.amazonaws.com"},
                    "Action": "sts:AssumeRole",
                    "Condition": {
                        "ArnEquals": {
                            "aws:SourceArn": f"arn:aws:states:{REGION}:{ACCOUNT}:stateMachine:workflow"
                        },
                        "StringEquals": {"aws:SourceAccount": ACCOUNT},
                    },
                }
            ],
        }
    )
    lambda_role_trust = json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Principal": {"Service": "lambda.amazonaws.com"},
                    "Action": "sts:AssumeRole",
                }
            ],
        }
    )
    role_policy = json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": "lambda:InvokeFunction",
                    "Resource": worker_arn,
                }
            ],
        }
    )
    state_machine_arn = f"arn:aws:states:{REGION}:{ACCOUNT}:stateMachine:workflow"
    definition = json.dumps(
        {
            "StartAt": "Invoke",
            "States": {"Invoke": {"Type": "Task", "Resource": worker_arn, "End": True}},
        }
    )
    additions = [
        resource(
            "aws_iam_role.workflow",
            "aws_iam_role",
            {
                "name": "workflow",
                "arn": role_arn,
                "assume_role_policy": role_trust,
            },
        ),
        resource(
            "aws_iam_role.lambda_execution",
            "aws_iam_role",
            {
                "name": "lambda-execution",
                "arn": lambda_role_arn,
                "assume_role_policy": lambda_role_trust,
            },
        ),
        resource(
            "aws_iam_role_policy.workflow",
            "aws_iam_role_policy",
            {
                "name": "workflow-invoke",
                "role": "workflow",
                "policy": role_policy,
            },
        ),
        resource(
            "aws_lambda_function.workflow",
            "aws_lambda_function",
            lambda_function_values(
                function_name="workflow-worker", role=lambda_role_arn, timeout=10, arn=worker_arn
            ),
        ),
        resource(
            "aws_sfn_state_machine.workflow",
            "aws_sfn_state_machine",
            {
                "name": "workflow",
                "arn": state_machine_arn,
                "role_arn": role_arn,
                "type": "STANDARD",
                "definition": definition,
            },
        ),
    ]
    for item in additions:
        root_resources.append(item)
        if item["type"] == "aws_lambda_function":
            document["resource_changes"].append(
                change(item["address"], item["type"], after=item["values"])
            )
        else:
            document["resource_changes"].append(change(item["address"], item["type"]))
    document["configuration"]["root_module"] = {
        "resources": [
            {
                "address": "aws_iam_role_policy.workflow",
                "expressions": {"role": {"references": ["aws_iam_role.workflow.name"]}},
            },
            {
                "address": "aws_sfn_state_machine.workflow",
                "expressions": {
                    "role_arn": {"references": ["aws_iam_role.workflow.arn"]},
                    "definition": {"references": ["aws_lambda_function.workflow.arn"]},
                },
            },
        ]
    }
    proposal_resources = [item.model_dump(mode="json") for item in proposal().resources]
    proposal_resources.extend(
        [
            {
                "resource_id": "workflow-role",
                "resource_type": "aws_iam_role",
                "name": "workflow",
                "arguments": {"name": "workflow"},
                "rationale": "Give the workflow a dedicated execution role.",
            },
            {
                "resource_id": "workflow-policy",
                "resource_type": "aws_iam_role_policy",
                "name": "workflow",
                "arguments": {"role": "workflow"},
                "rationale": "Limit workflow access to its planned Lambda task.",
            },
            {
                "resource_id": "lambda-execution-role",
                "resource_type": "aws_iam_role",
                "name": "lambda_execution",
                "arguments": {"name": "lambda-execution"},
                "rationale": "Give the Lambda worker its own execution identity.",
            },
            {
                "resource_id": "workflow-worker",
                "resource_type": "aws_lambda_function",
                "name": "workflow",
                "arguments": {"function_name": "workflow-worker"},
                "rationale": "Run the workflow's bounded task.",
            },
            {
                "resource_id": "workflow-machine",
                "resource_type": "aws_sfn_state_machine",
                "name": "workflow",
                "arguments": {"name": "workflow", "type": "STANDARD"},
                "rationale": "Coordinate the planned Lambda task.",
            },
        ]
    )
    return document, proposal(proposal_resources)


def test_step_functions_requires_exact_same_plan_lambda_role_permissions():
    document, proposal_value = step_functions_lambda_case()

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.ELIGIBLE_FOR_HUMAN_REVIEW
    assert not any(item.code.startswith("step_functions_") for item in result.findings)


@pytest.mark.parametrize(
    "action,resource_arn",
    [
        ("lambda:*", f"arn:aws:lambda:{REGION}:{ACCOUNT}:function:workflow-worker"),
        ("lambda:InvokeFunction", "*"),
        ("s3:GetObject", "arn:aws:s3:::unrelated/*"),
    ],
)
def test_step_functions_denies_broad_or_unrelated_role_permissions(action, resource_arn):
    document, proposal_value = step_functions_lambda_case()
    policy = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["type"] == "aws_iam_role_policy"
    )
    policy_doc = json.loads(policy["values"]["policy"])
    policy_doc["Statement"][0]["Action"] = action
    policy_doc["Statement"][0]["Resource"] = resource_arn
    policy["values"]["policy"] = json.dumps(policy_doc)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "step_functions_role_scope_invalid" in codes(result)


def test_step_functions_denies_unplanned_lambda():
    document, proposal_value = step_functions_lambda_case()
    machine = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["type"] == "aws_sfn_state_machine"
    )
    asl = json.loads(machine["values"]["definition"])
    asl["States"]["Invoke"]["Resource"] = f"arn:aws:lambda:{REGION}:{ACCOUNT}:function:outside"
    machine["values"]["definition"] = json.dumps(asl)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "step_functions_task_unplanned" in codes(result)


def test_step_functions_requires_confused_deputy_trust_conditions():
    document, proposal_value = step_functions_lambda_case()
    role = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["type"] == "aws_iam_role"
    )
    trust = json.loads(role["values"]["assume_role_policy"])
    trust["Statement"][0]["Condition"]["ArnEquals"]["aws:SourceArn"] = (
        f"arn:aws:states:{REGION}:{ACCOUNT}:stateMachine:*"
    )
    role["values"]["assume_role_policy"] = json.dumps(trust)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "step_functions_role_trust_invalid" in codes(result)


def test_step_functions_rejects_express_and_service_integrations():
    document, proposal_value = step_functions_lambda_case()
    machine = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["type"] == "aws_sfn_state_machine"
    )
    machine["values"]["type"] = "EXPRESS"

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "step_functions_type_unsupported" in codes(result)


def test_step_functions_rejects_task_credentials_role_overrides():
    document, proposal_value = step_functions_lambda_case()
    machine = next(
        item
        for item in document["planned_values"]["root_module"]["resources"]
        if item["type"] == "aws_sfn_state_machine"
    )
    definition = json.loads(machine["values"]["definition"])
    definition["States"]["Invoke"]["Credentials"] = {
        "RoleArn": f"arn:aws:iam::{ACCOUNT}:role/other"
    }
    machine["values"]["definition"] = json.dumps(definition)

    result = evaluate(document, proposal_value)

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "step_functions_definition_unsupported" in codes(result)


def test_step_functions_denies_unverified_managed_policy_attachment():
    document, proposal_value = step_functions_lambda_case()
    attachment = resource(
        "aws_iam_role_policy_attachment.workflow_admin",
        "aws_iam_role_policy_attachment",
        {
            "role": "workflow",
            "policy_arn": "arn:aws:iam::aws:policy/ReadOnlyAccess",
        },
    )
    document["planned_values"]["root_module"]["resources"].append(attachment)
    document["resource_changes"].append(change(attachment["address"], attachment["type"]))
    proposal_resources = [item.model_dump(mode="json") for item in proposal_value.resources]
    proposal_resources.append(
        {
            "resource_id": "workflow-managed-policy",
            "resource_type": "aws_iam_role_policy_attachment",
            "name": "workflow_admin",
            "arguments": {"role": "workflow", "policy_arn": "ReadOnlyAccess"},
            "rationale": "Regression case for an unverified workflow managed policy.",
        }
    )

    result = evaluate(document, proposal(proposal_resources))

    assert result.verdict == PlanPolicyVerdict.DENY
    assert "step_functions_managed_policy_unverified" in codes(result)


def isolated_aurora_network_case():
    vpc = resource("aws_vpc.database", "aws_vpc", {"cidr_block": "10.204.0.0/16",
        "enable_dns_support": True, "enable_dns_hostnames": True})
    first = resource("aws_subnet.a", "aws_subnet", {"cidr_block": "10.204.0.0/24",
        "availability_zone": "us-east-1a", "map_public_ip_on_launch": False})
    second = resource("aws_subnet.b", "aws_subnet", {"cidr_block": "10.204.1.0/24",
        "availability_zone": "us-east-1b", "map_public_ip_on_launch": False})
    security = resource("aws_security_group.db", "aws_security_group", {"ingress": [], "egress": []})
    group = resource("aws_db_subnet_group.db", "aws_db_subnet_group", {})
    cluster = resource("aws_rds_cluster.db", "aws_rds_cluster", {})
    resources = (vpc, first, second, security, group, cluster)
    changes = [change(item["address"], item["type"], after=item["values"]) for item in resources]
    def ref(address, output="id"):
        return {"references": [address, f"{address}.{output}"]}
    configured = [
        {"address": item["address"], "expressions": {"vpc_id": ref(vpc["address"])}}
        for item in (first, second, security)
    ]
    configured.extend([
        {"address": group["address"], "expressions": {"subnet_ids": {"references": [
            first["address"], first["address"] + ".id", second["address"], second["address"] + ".id"]}}},
        {"address": cluster["address"], "expressions": {
            "vpc_security_group_ids": ref(security["address"]), "db_subnet_group_name": ref(group["address"], "name")}},
    ])
    document = {"resource_changes": changes, "configuration": {"root_module": {"resources": configured}}}
    return document, resources


def test_isolated_aurora_network_requires_new_private_resources_and_exact_bindings():
    document, resources = isolated_aurora_network_case()
    findings = []
    _check_vpc_topology(document, resources, findings, REGION)
    assert not findings
    resources[1]["values"]["map_public_ip_on_launch"] = True
    findings = []
    _check_vpc_topology(document, resources, findings, REGION)
    assert "isolated_aurora_network_invalid" in {finding.code for finding in findings}
    resources[1]["values"]["map_public_ip_on_launch"] = False
    document["configuration"]["root_module"]["resources"][-1]["expressions"]["vpc_security_group_ids"] = {"references": ["aws_security_group.other.id"]}
    findings = []
    _check_vpc_topology(document, resources, findings, REGION)
    assert "isolated_aurora_bindings_invalid" in {finding.code for finding in findings}
    document["resource_changes"][0]["change"]["actions"] = ["update"]
    findings = []
    _check_vpc_topology(document, resources, findings, REGION)
    assert "isolated_aurora_network_not_new" in {finding.code for finding in findings}


def _as_existing(document, resources, *, change_tags=True, extra_change=None):
    """Re-plan the same network after it was applied: in place, with known read-back values."""
    for item, planned in zip(document["resource_changes"], resources):
        values = dict(planned["values"])
        after = {**values, "tags": {**values.get("tags", {}), "DavDeployRevision": "b"}} if change_tags else values
        if extra_change and item["address"] == extra_change[0]:
            after = {**after, **extra_change[1]}
        item["change"] = {"actions": ["update"] if after != values else ["no-op"], "before": values,
                          "after": after, "after_unknown": {}}
        planned["values"] = after


def test_isolated_aurora_network_may_be_retagged_in_place_but_not_otherwise_changed():
    """An in-place update of tags or the final snapshot name cannot widen access."""
    document, resources = isolated_aurora_network_case()
    # An existing VPC without IPv6 reads its netmask length back as 0.
    resources[0]["values"]["ipv6_netmask_length"] = 0
    _as_existing(document, resources)
    findings = []
    _check_vpc_topology(document, resources, findings, REGION)
    assert not findings, findings
    document, resources = isolated_aurora_network_case()
    _as_existing(document, resources, change_tags=False)
    findings = []
    _check_vpc_topology(document, resources, findings, REGION)
    assert not findings, findings
    for address, change_values in (("aws_subnet.a", {"map_public_ip_on_launch": True}),
                                   ("aws_vpc.database", {"cidr_block": "10.205.0.0/16"}),
                                   ("aws_security_group.db", {"ingress": [{"cidr_blocks": ["0.0.0.0/0"]}]})):
        document, resources = isolated_aurora_network_case()
        _as_existing(document, resources, extra_change=(address, change_values))
        findings = []
        _check_vpc_topology(document, resources, findings, REGION)
        assert "isolated_aurora_network_not_new" in {finding.code for finding in findings}, address
    document, resources = isolated_aurora_network_case()
    _as_existing(document, resources)
    document["resource_changes"][0]["change"]["after_unknown"] = {"tags_all": True}
    findings = []
    _check_vpc_topology(document, resources, findings, REGION)
    assert "isolated_aurora_network_not_new" in {finding.code for finding in findings}


def test_isolated_aurora_network_rejects_unknown_security_rules():
    document, resources = isolated_aurora_network_case()
    document["resource_changes"][3]["change"]["after_unknown"] = {"egress": True}
    findings = []
    _check_vpc_topology(document, resources, findings, REGION)
    assert "isolated_aurora_network_invalid" in {finding.code for finding in findings}


def test_refreshed_sqs_mapping_may_record_the_referenced_function_arn():
    document, proposal_value = sqs_lambda_consumer_case()
    resources = document["planned_values"]["root_module"]["resources"]
    function_name = next(item for item in resources if item["type"] == "aws_lambda_function")["values"]["function_name"]

    def mapping_function(value):
        for item in resources:
            if item["type"] == "aws_lambda_event_source_mapping":
                item["values"]["function_name"] = value
        for change in document["resource_changes"]:
            if change["type"] == "aws_lambda_event_source_mapping":
                change["change"]["after"]["function_name"] = value
        return codes(evaluate(document, proposal_value))

    # A refresh of an existing mapping records the function's exact ARN.
    assert "sqs_lambda_function_reference_mismatch" not in mapping_function(
        f"arn:aws:lambda:{REGION}:{ACCOUNT}:function:{function_name}"
    )
    for other in (
        f"arn:aws:lambda:{REGION}:{ACCOUNT}:function:{function_name}-other",
        f"arn:aws:lambda:{REGION}:000000000000:function:{function_name}",
        f"{function_name}-other",
    ):
        assert "sqs_lambda_function_reference_mismatch" in mapping_function(other)


def destroy_only_plan():
    kept = plan()
    resources = kept["planned_values"]["root_module"]["resources"]
    return {
        **kept,
        "planned_values": {"root_module": {}},
        "prior_state": {"values": {"root_module": {"resources": resources}}},
        "resource_changes": [
            change(item["address"], item["type"], actions=("delete",)) for item in resources
        ],
    }


def test_destroy_only_plan_is_judged_against_the_resources_it_deletes():
    result = evaluate(destroy_only_plan())

    assert result.verdict == PlanPolicyVerdict.REVIEW_REQUIRED
    assert codes(result) == {"destructive_change_requires_review"}


def test_destroy_only_plan_must_delete_exactly_the_prior_state():
    document = destroy_only_plan()
    document["resource_changes"].pop()
    assert codes(evaluate(document)) == {"plan_policy_input_invalid"}



def test_destroy_after_an_interrupted_teardown_may_remove_a_subset_of_the_proposal():
    remaining = destroy_only_plan()
    remaining["prior_state"]["values"]["root_module"]["resources"].pop(0)
    remaining["resource_changes"].pop(0)
    assert codes(evaluate(remaining)) == {"destructive_change_requires_review"}

    foreign = destroy_only_plan()
    extra = resource("aws_s3_bucket.other", "aws_s3_bucket", {"bucket": "other-bucket"})
    foreign["prior_state"]["values"]["root_module"]["resources"].append(extra)
    foreign["resource_changes"].append(change("aws_s3_bucket.other", "aws_s3_bucket", actions=("delete",)))
    assert "plan_resource_inventory_mismatch" in codes(evaluate(foreign))


def test_destroy_ignores_ownership_records_of_resources_already_removed():
    def evaluate_with_records(document, *records):
        return evaluate_generated_plan_policy(
            document,
            proposal(),
            expected_account_id=ACCOUNT,
            expected_region=REGION,
            ownership_scope=ownership_scope(),
            trusted_configuration={
                "data": {"aws_caller_identity": {"trusted": {}}},
                "resource": {"terraform_data": {"account_guard": {"lifecycle": {"precondition": {
                    "condition": '${data.aws_caller_identity.trusted.account_id == "' + ACCOUNT + '"}'
                }}}}},
            },
            untagged_resource_ownership=tuple(
                UntaggedResourceOwnershipRecord(address=address, resource_type=kind)
                for address, kind in records
            ),
        )

    gone = ("aws_s3_bucket_public_access_block.public_access", "aws_s3_bucket_public_access_block")
    document = destroy_only_plan()
    document["prior_state"]["values"]["root_module"]["resources"] = [
        item for item in document["prior_state"]["values"]["root_module"]["resources"]
        if item["address"] != gone[0]
    ]
    document["resource_changes"] = [
        item for item in document["resource_changes"] if item["address"] != gone[0]
    ]
    assert "resource_ownership_record_invalid" not in codes(evaluate_with_records(document, gone))
    # A record outside the approved proposal is still refused.
    outside = ("aws_s3_bucket_public_access_block.other", "aws_s3_bucket_public_access_block")
    assert "resource_ownership_record_invalid" in codes(evaluate_with_records(document, outside))
    # A plan that keeps resources still needs every record to name a planned one.
    assert "resource_ownership_record_invalid" in codes(evaluate_with_records(
        plan(resources=[
            item for item in plan()["planned_values"]["root_module"]["resources"]
            if item["address"] != gone[0]
        ]), gone,
    ))


def _as_destroy_only(kept, *, drop=()):
    resources = [item for item in kept["planned_values"]["root_module"]["resources"] if item["address"] not in drop]
    return {
        **kept,
        "planned_values": {"root_module": {}},
        "prior_state": {"values": {"root_module": {"resources": resources}}},
        "resource_changes": [
            change(item["address"], item["type"], actions=("delete",)) for item in resources
        ],
    }


def test_destroy_only_plan_may_remove_a_database_secret_grant_and_its_role():
    proposal_value = rds_managed_secret_lambda_proposal()
    kept = rds_managed_secret_lambda_plan(proposal_value)
    assert "iam_secret_grant_role_must_be_new" not in codes(evaluate(kept, proposal_value))
    # After an interrupted apply the grant may never have been created.
    for drop in ((), ("aws_iam_role_policy.secret_access",)):
        result = evaluate(_as_destroy_only(kept, drop=drop), proposal_value)
        assert "iam_secret_grant_role_must_be_new" not in codes(result)


def test_apply_plan_still_requires_a_new_role_for_a_database_secret_grant():
    proposal_value = rds_managed_secret_lambda_proposal()
    document = rds_managed_secret_lambda_plan(proposal_value)
    role_change = next(item for item in document["resource_changes"] if item["address"] == "aws_iam_role.role")
    role_change["change"]["actions"] = ["no-op"]
    assert "iam_secret_grant_role_must_be_new" in codes(evaluate(document, proposal_value))
    # The role an earlier apply created, re-planned in place: retagging it is fine,
    # any other change to it is not.
    known = {**(role_change["change"].get("after") or {}), "name": "role"}
    for after, allowed in (({**known, "tags": {**known.get("tags", {}), "DavDeployRevision": "b"}}, True),
                           ({**known, "assume_role_policy": "{}"}, False)):
        role_change["change"].update({"actions": ["update"], "before": known, "after": after, "after_unknown": {}})
        assert ("iam_secret_grant_role_must_be_new" not in codes(evaluate(document, proposal_value))) is allowed


def test_destroy_only_plan_of_a_partial_network_skips_the_creation_shape():
    # An interrupted PostgreSQL apply can leave a VPC without its subnets.
    base = rds_managed_secret_lambda_proposal().model_dump(mode="json")
    base["resources"].append({
        "resource_id": "database-vpc", "resource_type": "aws_vpc", "name": "database_vpc",
        "arguments": {"cidr_block": "10.204.0.0/16"}, "rationale": "Isolates the database.",
    })
    proposal_value = GeneratedDeploymentProposal.model_validate(base)
    kept = rds_managed_secret_lambda_plan(proposal_value)
    kept["planned_values"]["root_module"]["resources"].append(
        resource("aws_vpc.database_vpc", "aws_vpc", {"cidr_block": "10.204.0.0/16"})
    )
    destroyed = _as_destroy_only(kept, drop=("aws_rds_cluster.database",))
    assert not {"vpc_supported_shape_incomplete", "vpc_subnet_count_unsupported"} & codes(
        evaluate(destroyed, proposal_value)
    )
