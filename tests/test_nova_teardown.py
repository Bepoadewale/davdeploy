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


def relational_state(snapshot_prefix=PREFIX):
    tags = {"DavDeployManagedBy": "davdeploy"}
    return state(
        ("aws_rds_cluster", {"cluster_identifier": f"{PREFIX}-database", "skip_final_snapshot": False,
                             "final_snapshot_identifier": f"{snapshot_prefix}-final"}),
        ("aws_rds_cluster_instance", {"identifier": f"{PREFIX}-writer"}),
        ("aws_db_subnet_group", {"name": f"{PREFIX}-database"}),
        ("aws_vpc", {"id": "vpc-0123456789abcdef0", "tags_all": tags}),
        ("aws_subnet", {"id": "subnet-0123456789abcdef0", "tags_all": tags}),
        ("aws_security_group", {"id": "sg-0123456789abcdef0", "name": f"{PREFIX}-database", "tags_all": tags}),
    )


class FakeRds:
    def __init__(self, *, protected=True, snapshot=False, gone=False):
        self.protected, self.snapshot, self.gone, self.modified = protected, snapshot, gone, []

    def describe_db_clusters(self, *, DBClusterIdentifier):
        if self.gone:
            raise ClientError("DBClusterNotFoundFault")
        return {"DBClusters": [{"DeletionProtection": self.protected}]}

    def modify_db_cluster(self, **kwargs):
        self.modified.append(kwargs)
        self.protected = False

    def describe_db_cluster_snapshots(self, *, DBClusterSnapshotIdentifier):
        if not self.snapshot:
            raise ClientError("DBClusterSnapshotNotFoundFault")
        return {"DBClusterSnapshots": [{}]}

    def describe_db_instances(self, **_):
        raise ClientError("DBInstanceNotFound")

    def describe_db_subnet_groups(self, **_):
        raise ClientError("DBSubnetGroupNotFoundFault")


class FakeEc2:
    def __init__(self, survivors=()):
        self.survivors = set(survivors)

    def _probe(self, kind, code):
        if kind in self.survivors:
            return {}
        raise ClientError(code)

    def describe_vpcs(self, **_):
        return self._probe("vpc", "InvalidVpcID.NotFound")

    def describe_subnets(self, **_):
        return self._probe("subnet", "InvalidSubnetID.NotFound")

    def describe_security_groups(self, **_):
        return self._probe("security_group", "InvalidGroup.NotFound")


def test_relational_resources_are_collected_with_their_final_snapshot():
    resources = blueprint_resources(relational_state(), account_id=ACCOUNT, name_suffix=SUFFIX)
    assert resources.clusters == (f"{PREFIX}-database",)
    assert resources.vpcs == ("vpc-0123456789abcdef0",) and resources.security_groups == ("sg-0123456789abcdef0",)
    assert resources.final_snapshots == (f"{PREFIX}-final",)


def test_relational_state_refuses_untagged_network_or_foreign_snapshot():
    with pytest.raises(NovaTeardownError):
        blueprint_resources(relational_state("davdeploy-other"), account_id=ACCOUNT, name_suffix=SUFFIX)
    untagged = state(("aws_vpc", {"id": "vpc-0123456789abcdef0", "tags_all": {}}))
    with pytest.raises(NovaTeardownError):
        blueprint_resources(untagged, account_id=ACCOUNT, name_suffix=SUFFIX)


def test_prepare_unprotects_the_cluster_and_refuses_a_leftover_snapshot():
    resources = blueprint_resources(relational_state(), account_id=ACCOUNT, name_suffix=SUFFIX)
    rds = FakeRds()
    prepare_blueprint_teardown(resources, dynamodb=FakeDynamo(), s3=FakeS3(versions=0),
                               expected_bucket_owner=ACCOUNT, rds=rds, sleep=lambda _: None)
    assert rds.modified == [{"DBClusterIdentifier": f"{PREFIX}-database", "DeletionProtection": False,
                             "ApplyImmediately": True}]
    with pytest.raises(NovaTeardownError):
        prepare_blueprint_teardown(resources, dynamodb=FakeDynamo(), s3=FakeS3(versions=0),
                                   expected_bucket_owner=ACCOUNT, rds=FakeRds(snapshot=True),
                                   sleep=lambda _: None)


def test_prepare_finishes_a_teardown_cut_off_after_the_cluster_was_deleted():
    """The hosted case: the cluster is gone but still in state, its final snapshot kept.
    Nothing can take a new snapshot, so the kept one is no collision."""
    resources = blueprint_resources(relational_state(), account_id=ACCOUNT, name_suffix=SUFFIX)
    rds = FakeRds(snapshot=True, gone=True)
    prepare_blueprint_teardown(resources, dynamodb=FakeDynamo(), s3=FakeS3(versions=0),
                               expected_bucket_owner=ACCOUNT, rds=rds, sleep=lambda _: None)
    assert rds.modified == []


def _gone_clients():
    class Gone:
        def __getattr__(self, name):
            def call(**_):
                raise ClientError({"get_queue_url": "AWS.SimpleQueueService.NonExistentQueue",
                                   "get_function": "ResourceNotFoundException",
                                   "get_role": "NoSuchEntity"}.get(name, "ResourceNotFoundException"))
            return call
    return Gone()


@pytest.mark.parametrize("ec2_survivors, snapshot, status", [
    ((), True, "DESTROYED_VERIFIED"),
    (("vpc",), True, "TEARDOWN_INCOMPLETE"),
    ((), False, "TEARDOWN_INCOMPLETE"),
])
def test_relational_verification_checks_network_and_keeps_the_snapshot(ec2_survivors, snapshot, status):
    resources = blueprint_resources(relational_state(), account_id=ACCOUNT, name_suffix=SUFFIX)
    result = verify_blueprint_teardown(
        resources, dynamodb=FakeDynamo(gone=True), s3=FakeS3(gone=True), sqs=_gone_clients(),
        lambda_client=_gone_clients(), iam=_gone_clients(), expected_bucket_owner=ACCOUNT,
        rds=FakeRds(gone=True, snapshot=snapshot), ec2=FakeEc2(ec2_survivors),
    )
    assert result["status"] == status
    if snapshot:
        assert result["retained"] == [{"kind": "final_snapshot", "name": f"{PREFIX}-final", "code": "RETAINED"}]
