"""Gate 6: blueprint teardown preparation and verification."""

import pytest
from botocore.exceptions import ClientError as BotocoreClientError
from davdeploy.nova_teardown import (
    NovaTeardownError,
    blueprint_resources,
    prepare_blueprint_teardown,
    verify_blueprint_teardown,
)

ACCOUNT, SUFFIX = "123456789012", "a" * 20
PREFIX = f"davdeploy-{SUFFIX}"
BUCKET = f"davdeploy-{ACCOUNT}-{SUFFIX}"


def state(*extra):
    rows = [
        ("aws_dynamodb_table", {"name": f"{PREFIX}-records"}),
        ("aws_s3_bucket", {"bucket": BUCKET}),
        ("aws_sqs_queue", {"name": f"{PREFIX}-jobs"}),
        ("aws_lambda_function", {"function_name": f"{PREFIX}-api"}),
        ("aws_iam_role", {"name": f"{PREFIX}-runtime"}),
        ("aws_apigatewayv2_api", {"name": f"{PREFIX}-http"}),
        *extra,
    ]
    return {"values": {"root_module": {"resources": [
        {"mode": "managed", "type": kind, "values": values} for kind, values in rows
    ]}}}


def ClientError(code):
    return BotocoreClientError({"Error": {"Code": code, "Message": code}}, "Probe")


class Exceptions:
    ResourceNotFoundException = type("ResourceNotFoundException", (Exception,), {})
    NoSuchBucket = type("NoSuchBucket", (Exception,), {})


class FakeDynamo:
    exceptions = Exceptions

    def __init__(self, protected=True, gone=False):
        self.protected, self.gone, self.updates = protected, gone, []

    def describe_table(self, *, TableName):
        if self.gone:
            raise ClientError("ResourceNotFoundException")
        return {"Table": {"DeletionProtectionEnabled": self.protected}}

    def update_table(self, **kwargs):
        self.updates.append(kwargs)
        self.protected = False


class FakeS3:
    exceptions = Exceptions

    def __init__(self, versions=2500, gone=False):
        self.versions, self.gone, self.owners = versions, gone, set()

    def list_object_versions(self, *, Bucket, ExpectedBucketOwner, MaxKeys):
        self.owners.add(ExpectedBucketOwner)
        batch = min(self.versions, MaxKeys)
        return {"Versions": [{"Key": f"k{i}", "VersionId": f"v{i}"} for i in range(batch)]}

    def delete_objects(self, *, Bucket, ExpectedBucketOwner, Delete):
        self.versions -= len(Delete["Objects"])
        return {}

    def head_bucket(self, **_):
        if self.gone:
            raise ClientError("404")
        return {}


def test_resources_are_collected_only_inside_the_tenant_scope():
    resources = blueprint_resources(state(), account_id=ACCOUNT, name_suffix=SUFFIX)
    assert resources.tables == (f"{PREFIX}-records",) and resources.buckets == (BUCKET,)
    for foreign in (("aws_dynamodb_table", {"name": "someone-else"}), ("aws_s3_bucket", {"bucket": "other"})):
        with pytest.raises(NovaTeardownError):
            blueprint_resources(state(foreign), account_id=ACCOUNT, name_suffix=SUFFIX)


def test_prepare_turns_off_protection_and_empties_every_version_page():
    dynamo, s3 = FakeDynamo(), FakeS3(versions=2500)
    resources = blueprint_resources(state(), account_id=ACCOUNT, name_suffix=SUFFIX)
    summary = prepare_blueprint_teardown(resources, dynamodb=dynamo, s3=s3, expected_bucket_owner=ACCOUNT)
    assert dynamo.updates == [{"TableName": f"{PREFIX}-records", "DeletionProtectionEnabled": False}]
    assert summary["object_versions_deleted"] == 2500 and s3.versions == 0
    assert s3.owners == {ACCOUNT}
    # Repeating is safe.
    assert prepare_blueprint_teardown(resources, dynamodb=dynamo, s3=s3, expected_bucket_owner=ACCOUNT)[
        "object_versions_deleted"
    ] == 0


class Absent:
    def __init__(self, code):
        self.code = code

    def __getattr__(self, _name):
        def call(**_kwargs):
            raise ClientError(self.code)
        return call


def test_verification_reports_destroyed_or_the_survivors():
    resources = blueprint_resources(state(), account_id=ACCOUNT, name_suffix=SUFFIX)
    clients = {
        "dynamodb": FakeDynamo(gone=True), "s3": FakeS3(gone=True),
        "sqs": Absent("AWS.SimpleQueueService.NonExistentQueue"),
        "lambda_client": Absent("ResourceNotFoundException"), "iam": Absent("NoSuchEntity"),
    }
    assert verify_blueprint_teardown(resources, expected_bucket_owner=ACCOUNT, **clients) == {
        "status": "DESTROYED_VERIFIED", "checked": 5, "survivors": [],
    }
    clients["dynamodb"] = FakeDynamo(gone=False)
    clients["iam"] = Absent("AccessDenied")
    report = verify_blueprint_teardown(resources, expected_bucket_owner=ACCOUNT, **clients)
    assert report["status"] == "TEARDOWN_INCOMPLETE"
    assert {(s["kind"], s["code"]) for s in report["survivors"]} == {("table", "STILL_PRESENT"), ("role", "UNVERIFIED")}
