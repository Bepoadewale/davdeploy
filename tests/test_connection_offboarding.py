"""Disconnecting an AWS account leaves DavDeploy holding nothing for it (Release 4, B11)."""
from __future__ import annotations

import pytest
from botocore.stub import Stubber
from davdeploy.connection_secrets import AwsSecretsManagerConnectionSecretStore
from davdeploy.models import AuditEvent
from sqlalchemy import select
from test_product import founder, make_service


class RecordingSecrets:
    def __init__(self, fail: bool = False):
        self.deleted: list[str] = []
        self.fail = fail

    def delete_external_id(self, reference: str) -> None:
        if self.fail:
            raise RuntimeError("secrets manager unavailable")
        self.deleted.append(reference)


def _connected(service):
    connection = service.create_cloud_connection(founder(), "Customer account", "aws", "byoc_role_contract")
    connection.external_id_secret_ref = "arn:aws:secretsmanager:us-east-1:111122223333:secret:x/external-id-AbCdEf"
    service.db.commit()
    return connection


def test_disconnect_deletes_the_external_id_and_records_it():
    service, _ = make_service()
    connection = _connected(service)
    service.connection_secrets = RecordingSecrets()
    service.disconnect_cloud_connection(founder(), connection.id)
    assert service.connection_secrets.deleted == [
        "arn:aws:secretsmanager:us-east-1:111122223333:secret:x/external-id-AbCdEf"]
    assert service.cloud_connections(founder()) == []
    event = service.db.scalars(select(AuditEvent).where(AuditEvent.action == "cloud_connection.disconnected")).one()
    assert event.detail["external_id_deleted"] is True


def test_a_failed_secret_deletion_keeps_the_connection_so_disconnect_can_be_repeated():
    service, _ = make_service()
    connection = _connected(service)
    service.connection_secrets = RecordingSecrets(fail=True)
    with pytest.raises(RuntimeError):
        service.disconnect_cloud_connection(founder(), connection.id)
    assert [item.id for item in service.cloud_connections(founder())] == [connection.id]
    service.connection_secrets = RecordingSecrets()
    service.disconnect_cloud_connection(founder(), connection.id)
    assert service.cloud_connections(founder()) == []


@pytest.mark.parametrize("missing", [False, True])
def test_the_aws_store_deletes_without_a_recovery_window(missing, monkeypatch):
    for name, value in (("AWS_DEFAULT_REGION", "us-east-1"), ("AWS_ACCESS_KEY_ID", "test"),
                        ("AWS_SECRET_ACCESS_KEY", "test")):
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    store = AwsSecretsManagerConnectionSecretStore()
    stub = Stubber(store.client)
    params = {"SecretId": "ref", "ForceDeleteWithoutRecovery": True}
    if missing:
        stub.add_client_error("delete_secret", "ResourceNotFoundException", expected_params=params)
    else:
        stub.add_response("delete_secret", {"Name": "ref"}, params)
    with stub:
        store.delete_external_id("ref")
    stub.assert_no_pending_responses()
