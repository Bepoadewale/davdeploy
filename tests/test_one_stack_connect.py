"""One stack connects an account: the discovery, plan and apply roles together."""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import yaml
from davdeploy.models import AuditEvent
from sqlalchemy import select
from test_product import founder, make_service, workspace_admin

ROOT = Path(__file__).resolve().parents[1] / "infrastructure" / "cloudformation"
BUCKET = "https://davdeploy-customer-templates-111122223333.s3.us-east-1.amazonaws.com/cloudformation"


class _Loader(yaml.SafeLoader):
    pass


for _tag in ("!Ref", "!Sub", "!GetAtt", "!Equals", "!Not", "!If", "!Join", "!Select", "!Split"):
    _Loader.add_constructor(_tag, lambda loader, node: loader.construct_scalar(node)
                            if isinstance(node, yaml.ScalarNode) else loader.construct_sequence(node))


def _template(name):
    return yaml.load((ROOT / name).read_text(encoding="utf-8"), Loader=_Loader)


def _configure(monkeypatch):
    monkeypatch.setenv("DAVDEPLOY_NOVA_PLAN_ROLE_VERIFY_ENABLED", "true")
    monkeypatch.setenv("DAVDEPLOY_NOVA_APPLY_ROLE_SETUP_ENABLED", "true")
    monkeypatch.setenv("DAVDEPLOY_DISCOVERY_BROKER_ROLE_ARN", "arn:aws:iam::111122223333:role/davdeploy-api")
    monkeypatch.setenv("DAVDEPLOY_NOVA_APPLY_BROKER_ROLE_ARN", "arn:aws:iam::111122223333:role/davdeploy-api")
    monkeypatch.setenv("DAVDEPLOY_AWS_CONNECT_TEMPLATE_URL", f"{BUCKET}/customer-connect-{'c' * 64}.yaml")
    monkeypatch.setenv("DAVDEPLOY_AWS_CONNECTION_TEMPLATE_URL", f"{BUCKET}/customer-discovery-role-{'d' * 64}.yaml")
    monkeypatch.setenv("DAVDEPLOY_NOVA_APPLY_ROLE_TEMPLATE_URL", f"{BUCKET}/customer-nova-apply-role-{'a' * 64}.yaml")


def test_one_link_sets_up_discovery_plan_and_apply_roles(monkeypatch):
    _configure(monkeypatch)
    service, _ = make_service()
    connection = service.create_cloud_connection(founder(), "Customer AWS", "aws", "byoc_role_contract")

    setup = service.aws_quick_create_setup(workspace_admin(), connection.id, "123456789012", access_mode="connect")

    url = urlsplit(setup["quick_create_url"])
    query = parse_qs(url.fragment.split("?", 1)[1])
    assert query["templateURL"] == [f"{BUCKET}/customer-connect-{'c' * 64}.yaml"]
    assert query["stackName"] == [f"davdeploy-Connect-{connection.id}"]
    assert query["param_ConnectionTemplateUrl"] == [f"{BUCKET}/customer-discovery-role-{'d' * 64}.yaml"]
    assert query["param_ApplyTemplateUrl"] == [f"{BUCKET}/customer-nova-apply-role-{'a' * 64}.yaml"]
    saved = service.db.get(type(connection), connection.id)
    external_id = service.connection_secrets.get_external_id(saved.external_id_secret_ref)
    assert query["param_ExternalId"] == [external_id] and saved.external_id is None
    assert saved.setup_state == "SETUP_LINK_GENERATED" and saved.account_id == "123456789012"
    assert saved.discovery_role_arn == f"arn:aws:iam::123456789012:role/davdeployDiscovery-{connection.id}"
    assert saved.plan_role_arn == f"arn:aws:iam::123456789012:role/davdeployPlan-{connection.id}"
    assert saved.plan_role_setup_state == "SETUP_LINK_GENERATED"
    assert setup["apply_role_arn"].endswith(f":role/davdeployNovaApply-{connection.id}")
    assert "external_id" not in setup
    event = service.db.scalar(select(AuditEvent).where(AuditEvent.action == "cloud_connection.aws_quick_create_generated"))
    assert event.detail["access_mode"] == "connect" and external_id not in json.dumps(event.detail)

    # The connection now has its roles; the one-stack link is for new connections only.
    with pytest.raises(ValueError, match="new connection"):
        service.aws_quick_create_setup(workspace_admin(), connection.id, "123456789012", access_mode="connect")

    # Its deploy role is in that stack: the separate deploy-role link is neither offered nor allowed.
    assert saved.connection_mode == "byoc_one_stack"
    saved.setup_state = "VERIFIED"
    saved.plan_role_setup_state = "PROFILE_VERIFIED"
    service.db.commit()
    assert service.apply_role_setup_available(saved) is False
    with pytest.raises(ValueError, match="one-stack setup"):
        service.aws_quick_create_setup(workspace_admin(), connection.id, "123456789012", access_mode="nova-apply")


def test_one_stack_setup_needs_both_role_paths_configured(monkeypatch):
    _configure(monkeypatch)
    monkeypatch.delenv("DAVDEPLOY_AWS_CONNECT_TEMPLATE_URL")
    service, _ = make_service()
    connection = service.create_cloud_connection(founder(), "Customer AWS", "aws", "byoc_role_contract")
    with pytest.raises(RuntimeError, match="not configured"):
        service.aws_quick_create_setup(workspace_admin(), connection.id, "123456789012", access_mode="connect")
    _configure(monkeypatch)
    monkeypatch.setenv("DAVDEPLOY_NOVA_APPLY_ROLE_SETUP_ENABLED", "false")
    with pytest.raises(RuntimeError, match="apply-role onboarding"):
        service.aws_quick_create_setup(workspace_admin(), connection.id, "123456789012", access_mode="connect")


def test_the_parent_template_installs_each_role_from_its_own_template():
    parent = _template("customer-connect.yaml")
    discovery = _template("customer-discovery-role.yaml")
    apply = _template("customer-nova-apply-role.yaml")
    spend = _template("customer-spend-role.yaml")
    stacks = parent["Resources"]
    assert {name: item["Type"] for name, item in stacks.items()} == {
        "Discovery": "AWS::CloudFormation::Stack", "Plan": "AWS::CloudFormation::Stack",
        "Apply": "AWS::CloudFormation::Stack", "Spend": "AWS::CloudFormation::Stack"}
    assert stacks["Discovery"]["Properties"]["Parameters"]["AccessMode"] == "discovery"
    assert stacks["Plan"]["Properties"]["Parameters"]["AccessMode"] == "plan-only"
    # Every nested stack passes exactly its child template's parameters.
    assert set(stacks["Discovery"]["Properties"]["Parameters"]) == set(discovery["Parameters"])
    assert set(stacks["Plan"]["Properties"]["Parameters"]) == set(discovery["Parameters"])
    assert set(stacks["Apply"]["Properties"]["Parameters"]) == set(apply["Parameters"])
    assert set(stacks["Spend"]["Properties"]["Parameters"]) == set(spend["Parameters"])
    assert "customer-spend-role-[a-f0-9]{64}" in parent["Parameters"]["SpendTemplateUrl"]["AllowedPattern"]
    # Only DavDeploy's content-hash templates can be nested.
    assert "customer-discovery-role-[a-f0-9]{64}" in parent["Parameters"]["ConnectionTemplateUrl"]["AllowedPattern"]
    assert "customer-nova-apply-role-[a-f0-9]{64}" in parent["Parameters"]["ApplyTemplateUrl"]["AllowedPattern"]
    assert parent["Parameters"]["ExternalId"]["NoEcho"] is True


def test_the_one_link_also_installs_the_spend_alerts_role_once_its_template_is_published(monkeypatch):
    _configure(monkeypatch)
    service, _ = make_service()
    first = service.create_cloud_connection(founder(), "Customer AWS", "aws", "byoc_role_contract")
    setup = service.aws_quick_create_setup(workspace_admin(), first.id, "123456789012", access_mode="connect")
    assert "param_SpendTemplateUrl" not in parse_qs(urlsplit(setup["quick_create_url"]).fragment.split("?", 1)[1])

    monkeypatch.setenv("DAVDEPLOY_AWS_SPEND_TEMPLATE_URL", f"{BUCKET}/customer-spend-role-{'e' * 64}.yaml")
    second = service.create_cloud_connection(founder(), "Customer AWS 2", "aws", "byoc_role_contract")
    setup = service.aws_quick_create_setup(workspace_admin(), second.id, "123456789012", access_mode="connect")
    query = parse_qs(urlsplit(setup["quick_create_url"]).fragment.split("?", 1)[1])
    assert query["param_SpendTemplateUrl"] == [f"{BUCKET}/customer-spend-role-{'e' * 64}.yaml"]
