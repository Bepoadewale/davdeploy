"""An earlier three-stack connection moves into one connect stack, keeping its roles and ExternalId."""

from __future__ import annotations

import os
import stat
import subprocess

import pytest
from davdeploy import lifecycle_client
from davdeploy.connection_migration import import_template, migration_script
from test_one_stack_connect import BUCKET, _configure, _Loader, _template
from test_product import founder, make_service, workspace_admin

ARGS = {"connection_id": "c-1", "account_id": "123456789012", "external_id": "ext-'quoted' value",
        "broker_role_arn": "arn:aws:iam::111122223333:role/davdeploy-api", "discovery_template_url": "https://d",
        "apply_template_url": "https://a", "connect_template_url": "https://c"}


def test_the_import_template_is_the_connect_template_with_each_stack_kept():
    import yaml

    connect = _template("customer-connect.yaml")
    imported = yaml.load(import_template(), Loader=_Loader)
    assert set(imported["Parameters"]) == set(connect["Parameters"])
    assert "Outputs" not in imported
    for name, resource in connect["Resources"].items():
        assert imported["Resources"][name] == {**resource, "DeletionPolicy": "Retain", "UpdateReplacePolicy": "Retain"}


def test_the_script_is_valid_bash_and_quotes_every_value():
    script = migration_script(**ARGS)
    subprocess.run(["bash", "-n"], input=script, text=True, check=True)
    assert "EXTERNAL_ID='ext-'\"'\"'quoted'\"'\"' value'" in script
    assert "Run this in AWS account 123456789012" in script
    assert "--change-set-type IMPORT" in script and "UsePreviousValue=true" in script


def _verified_three_stack_connection(service):
    connection = service.create_cloud_connection(founder(), "Customer AWS", "aws", "byoc_role_contract")
    connection.external_id_secret_ref = service.connection_secrets.put_external_id(
        connection.organization_id, connection.id, "kept-external-id-" + "x" * 20)
    connection.setup_state, connection.account_id = "VERIFIED", "123456789012"
    connection.plan_role_arn = f"arn:aws:iam::123456789012:role/davdeployPlan-{connection.id}"
    service.db.commit()
    return connection


def test_an_administrator_gets_the_script_then_the_connection_updates_its_one_stack(monkeypatch):
    _configure(monkeypatch)
    service, _ = make_service()
    connection = _verified_three_stack_connection(service)
    with pytest.raises(PermissionError):
        service.one_stack_migration(founder(), connection.id)
    with pytest.raises(PermissionError):
        service.complete_one_stack_migration(founder(), connection.id)
    migration = service.one_stack_migration(workspace_admin(), connection.id)
    assert migration["stack_name"] == f"davdeploy-Connect-{connection.id}"
    assert "EXTERNAL_ID=kept-external-id-" + "x" * 20 in migration["script"]
    assert f"{BUCKET}/customer-connect-{'c' * 64}.yaml" in migration["script"]
    assert service._deploy_role_update(connection)["stack_name"] == f"davdeploy-NovaApply-{connection.id}"

    done = service.complete_one_stack_migration(workspace_admin(), connection.id)
    assert done["connection_mode"] == "byoc_one_stack"
    update = service._deploy_role_update(service.db.get(type(connection), connection.id))
    assert update["stack_name"] == f"davdeploy-Connect-{connection.id}"
    assert update["parameters"] == {"ApplyTemplateUrl": f"{BUCKET}/customer-nova-apply-role-{'a' * 64}.yaml"}
    with pytest.raises(ValueError, match="already one stack"):
        service.one_stack_migration(workspace_admin(), connection.id)


def test_an_unverified_connection_cannot_move(monkeypatch):
    _configure(monkeypatch)
    service, _ = make_service()
    connection = service.create_cloud_connection(founder(), "Customer AWS", "aws", "byoc_role_contract")
    with pytest.raises(ValueError, match="only a verified connection"):
        service.one_stack_migration(workspace_admin(), connection.id)


def test_the_cli_saves_the_script_readable_only_by_you_and_never_prints_it(tmp_path):
    class Client:
        def request(self, method, path, payload=None, **_):
            assert (method, path) == ("POST", "/api/v1/cloud-connections/c-1/one-stack-migration")
            return {"connection_id": "c-1", "stack_name": "davdeploy-Connect-c-1",
                    "filename": "../davdeploy-one-stack-c-1.sh", "script": "#!/bin/bash\nEXTERNAL_ID=secret\n"}

    result = lifecycle_client.write_one_stack_migration(Client(), "c-1", str(tmp_path))
    path = tmp_path / "davdeploy-one-stack-c-1.sh"
    assert result["script_path"] == str(path) and "secret" not in str(result)
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert path.read_text().endswith("EXTERNAL_ID=secret\n")
