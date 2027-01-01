"""Gate 6: tear down an applied Nova blueprint and prove nothing is left.

``terraform destroy`` alone cannot remove a blueprint:

- the DynamoDB table (key-value blueprint) or the Aurora cluster (PostgreSQL
  blueprint) has deletion protection enabled, and
- the uploads bucket is versioned with ``force_destroy = false``, so health
  probes and real uploads leave object versions and delete markers behind.

:func:`prepare_blueprint_teardown` clears both, using the apply session's
tenant-scoped credentials and only for resources inside the tenant's trusted
names. The saved destroy plan then runs as usual, and
:func:`verify_blueprint_teardown` confirms every recorded resource is gone.

The Aurora cluster is deleted with a final snapshot (the plan policy requires
one); the snapshot is the customer's backup, so it is reported as retained
rather than as a survivor. A customer who chose, at the teardown, to discard
the database instead (``discard_final_snapshot``) gets it deleted here, before
the destroy plan runs, without one: Terraform then finds it already gone. The
saved plan cannot skip the snapshot itself, because Terraform reads
``skip_final_snapshot`` from the applied state.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

_MAX_VERSION_PAGES = 200
# Deleting the database without a snapshot happens before the destroy plan,
# inside the apply session (an hour); an Aurora writer and cluster can take
# over 12 minutes, and the rest of the plan then no longer waits on Aurora.
DATABASE_DISCARD_TIMEOUT_SECONDS = 1500
_DATABASE_DISCARD_POLL_SECONDS = 15


class NovaTeardownError(RuntimeError):
    """The teardown could not be prepared or verified."""


@dataclass(frozen=True)
class BlueprintResources:
    tables: tuple[str, ...]
    buckets: tuple[str, ...]
    queues: tuple[str, ...]
    functions: tuple[str, ...]
    roles: tuple[str, ...]
    clusters: tuple[str, ...] = ()
    instances: tuple[str, ...] = ()
    subnet_groups: tuple[str, ...] = ()
    security_groups: tuple[str, ...] = ()
    vpcs: tuple[str, ...] = ()
    subnets: tuple[str, ...] = ()
    final_snapshots: tuple[str, ...] = ()
    # The container web service blueprint.
    services: tuple[str, ...] = ()
    repositories: tuple[str, ...] = ()
    log_groups: tuple[str, ...] = ()
    internet_gateways: tuple[str, ...] = ()
    route_tables: tuple[str, ...] = ()
    # The container cache add-on and, with a worker, its endpoint parameter.
    caches: tuple[str, ...] = ()
    parameters: tuple[str, ...] = ()
    # The static website blueprint, recorded by CloudFront ID.
    distributions: tuple[str, ...] = ()
    access_controls: tuple[str, ...] = ()
    # Its custom domain's certificate, recorded by ARN.
    certificates: tuple[str, ...] = ()
    # The virtual machine blueprint's instance and launch template, recorded by ID.
    vm_instances: tuple[str, ...] = ()
    launch_templates: tuple[str, ...] = ()
    # The Kubernetes blueprint's cluster (by name), and its balancer and target group (by ARN).
    kubernetes_clusters: tuple[str, ...] = ()
    load_balancers: tuple[str, ...] = ()
    target_groups: tuple[str, ...] = ()
    # The sign-in add-on's user pool, recorded by ID; its app client goes with it.
    user_pools: tuple[str, ...] = ()
    # Planned names the state does not record, looked for after the destroy (teardown_sweep).
    unrecorded: tuple[Any, ...] = ()


def blueprint_resources(
    state: dict[str, Any], *, account_id: str, name_suffix: str
) -> BlueprintResources:
    """Collect the tenant's resources from ``terraform show -json`` state; refuse foreign names."""
    if not re.fullmatch(r"\d{12}", account_id) or not re.fullmatch(r"[a-f0-9]{20}", name_suffix):
        raise NovaTeardownError("teardown scope is invalid")
    prefix = f"davdeploy-{name_suffix}-"
    bucket_name = f"davdeploy-{account_id}-{name_suffix}"
    found: dict[str, list[str]] = {key: [] for key in BlueprintResources.__dataclass_fields__}
    fields = {
        "aws_dynamodb_table": ("tables", "name"),
        "aws_s3_bucket": ("buckets", "bucket"),
        "aws_sqs_queue": ("queues", "name"),
        "aws_lambda_function": ("functions", "function_name"),
        "aws_iam_role": ("roles", "name"),
        "aws_rds_cluster": ("clusters", "cluster_identifier"),
        "aws_rds_cluster_instance": ("instances", "identifier"),
        "aws_db_subnet_group": ("subnet_groups", "name"),
    }
    # EC2 resources are recorded by ID; they must carry DavDeploy's management tag.
    by_id = {"aws_security_group": "security_groups", "aws_vpc": "vpcs", "aws_subnet": "subnets",
             "aws_internet_gateway": "internet_gateways", "aws_route_table": "route_tables",
             "aws_instance": "vm_instances", "aws_launch_template": "launch_templates"}
    # The container service is named exactly its tenant name, and so is its log group.
    service_name = f"davdeploy-{name_suffix}"
    module = (state.get("values") or {}).get("root_module") or {}
    for resource in module.get("resources") or ():
        if not isinstance(resource, dict) or resource.get("mode") != "managed":
            continue
        values = resource.get("values") or {}
        if resource.get("type") in by_id:
            identifier = values.get("id")
            tags = values.get("tags_all") or values.get("tags") or {}
            if not isinstance(identifier, str) or not re.fullmatch(r"(?:vpc|subnet|sg|igw|rtb|i|lt)-[a-f0-9]{8,17}", identifier) or (
                not isinstance(tags, dict) or tags.get("DavDeployManagedBy") != "davdeploy"
            ):
                raise NovaTeardownError("applied state holds a resource outside the tenant scope")
            if resource["type"] in {"aws_security_group", "aws_launch_template"} and not str(
                values.get("name", "")
            ).startswith(prefix):
                raise NovaTeardownError("applied state holds a resource outside the tenant scope")
            found[by_id[resource["type"]]].append(identifier)
            continue
        site_item = _static_site_item(str(resource.get("type")), values, service_name, account_id)
        if site_item is not None:
            found[site_item[0]].append(site_item[1])
            continue
        container_item = _container_item(str(resource.get("type")), values, service_name, prefix)
        if container_item is not None:
            found[container_item[0]].append(container_item[1])
            continue
        kind = fields.get(str(resource.get("type")))
        if kind is None:
            continue
        if resource.get("type") == "aws_rds_cluster":
            snapshot = values.get("final_snapshot_identifier")
            if values.get("skip_final_snapshot") is False:
                if not isinstance(snapshot, str) or not snapshot.startswith(prefix):
                    raise NovaTeardownError("applied state holds a resource outside the tenant scope")
                found["final_snapshots"].append(snapshot)
        name = values.get(kind[1])
        expected = name == bucket_name if kind[0] == "buckets" else (
            isinstance(name, str) and name.startswith(prefix)
        )
        if not expected:
            raise NovaTeardownError("applied state holds a resource outside the tenant scope")
        found[kind[0]].append(name)
    return BlueprintResources(**{key: tuple(sorted(value)) for key, value in found.items()})


def _static_site_item(
    kind: str, values: dict[str, Any], tenant_name: str, account_id: str = "",
) -> tuple[str, str] | None:
    """The static website's distribution (tagged, naming a DavDeploy site), access control and certificate."""
    if kind == "aws_acm_certificate":
        tags = values.get("tags_all") or values.get("tags") or {}
        arn = values.get("arn")
        if not isinstance(arn, str) or not re.fullmatch(
            rf"arn:aws:acm:[a-z0-9-]+:{account_id}:certificate/[a-f0-9-]{{36}}", arn
        ) or not isinstance(tags, dict) or tags.get("DavDeployManagedBy") != "davdeploy":
            raise NovaTeardownError("applied state holds a resource outside the tenant scope")
        return "certificates", arn
    if kind == "aws_cloudfront_distribution":
        tags = values.get("tags_all") or values.get("tags") or {}
        identifier = values.get("id")
        if not isinstance(identifier, str) or not re.fullmatch(r"E[A-Z0-9]{8,20}", identifier) or (
            not isinstance(tags, dict) or tags.get("DavDeployManagedBy") != "davdeploy"
            or not (str(values.get("comment") or "").startswith("DavDeploy static site ")
                    or values.get("comment") in {f"{tenant_name} virtual machine", f"{tenant_name} Kubernetes",
                                                f"{tenant_name} container service"})
        ):
            raise NovaTeardownError("applied state holds a resource outside the tenant scope")
        return "distributions", identifier
    if kind == "aws_cloudfront_origin_access_control":
        identifier = values.get("id")
        if values.get("name") != tenant_name or not isinstance(identifier, str) or not re.fullmatch(
            r"E[A-Z0-9]{8,20}", identifier
        ):
            raise NovaTeardownError("applied state holds a resource outside the tenant scope")
        return "access_controls", identifier
    return None


_KUBERNETES_KINDS = {
    "aws_eks_cluster": ("kubernetes_clusters", "{name}"),
    "aws_lb": ("load_balancers", r"arn:aws:elasticloadbalancing:[a-z0-9-]+:\d{{12}}:loadbalancer/app/{name}/[a-f0-9]{{16}}"),
    "aws_lb_target_group": ("target_groups",
                            r"arn:aws:elasticloadbalancing:[a-z0-9-]+:\d{{12}}:targetgroup/{name}/[a-f0-9]{{16}}"),
}


def _express_service_name(values: dict[str, Any]) -> str | None:
    """The service's name, or, for one tainted by a failed create, the name in its recorded ARN.

    A create that times out leaves the service in state with only ``service_arn``; that ARN
    still names the exact service, in the default cluster, that the teardown must remove.
    """
    name = values.get("service_name")
    if name is not None:
        return name
    match = re.fullmatch(r"arn:aws:ecs:[a-z0-9-]+:\d{12}:service/default/([A-Za-z0-9_-]{1,255})",
                         str(values.get("service_arn") or ""))
    return match.group(1) if match else None


def _container_cognito_pool(values: dict[str, Any], service_name: str) -> tuple[str, str]:
    identifier = values.get("id")
    tags = values.get("tags_all") or values.get("tags") or {}
    valid_identifier = isinstance(identifier, str) and re.fullmatch(
        r"[a-z]{2}(?:-[a-z]+)+-\d_[A-Za-z0-9]{1,40}", identifier
    )
    if (values.get("name") != f"{service_name}-users" or not valid_identifier
            or not isinstance(tags, dict) or tags.get("DavDeployManagedBy") != "davdeploy"):
        raise NovaTeardownError("applied state holds a resource outside the tenant scope")
    return "user_pools", identifier


def _container_item(kind: str, values: dict[str, Any], service_name: str, prefix: str) -> tuple[str, str] | None:
    """The container blueprint's named resources: the service, its log group and repository."""
    if kind == "aws_ecs_express_gateway_service":
        cluster = str(values.get("cluster") or "default")
        if _express_service_name(values) != service_name or not (
            cluster == "default" or cluster.endswith(":cluster/default")
        ):
            raise NovaTeardownError("applied state holds a resource outside the tenant scope")
        return "services", service_name
    if kind == "aws_ecs_service":
        # The worker beside the web service. Its task definitions stay
        # describable as INACTIVE after deregistration and cost nothing.
        cluster = str(values.get("cluster") or "default")
        if values.get("name") != f"{service_name}-worker" or not (
            cluster == "default" or cluster.endswith(":cluster/default")
        ):
            raise NovaTeardownError("applied state holds a resource outside the tenant scope")
        return "services", values["name"]
    if kind == "aws_cognito_user_pool":
        return _container_cognito_pool(values, service_name)
    if kind == "aws_elasticache_serverless_cache":
        if values.get("name") != f"{service_name}-cache":
            raise NovaTeardownError("applied state holds a resource outside the tenant scope")
        return "caches", values["name"]
    if kind == "aws_ssm_parameter":
        name = values.get("name")
        parameters = {
            f"{service_name}-cache-host",
            f"{service_name}-database-host",
            f"{service_name}-database-secret-arn",
        }
        if not isinstance(name, str) or name not in parameters:
            raise NovaTeardownError("applied state holds a resource outside the tenant scope")
        return "parameters", name
    if kind == "aws_cloudwatch_log_group" and values.get("name") in {
        f"/aws/ecs/{service_name}", f"/davdeploy/vm/{service_name}"
    }:
        return "log_groups", values["name"]
    if kind in _KUBERNETES_KINDS:
        field, pattern = _KUBERNETES_KINDS[kind]
        identifier = values.get("name") if field == "kubernetes_clusters" else values.get("arn")
        if values.get("name") != service_name or not isinstance(identifier, str) or not re.fullmatch(
                pattern.format(name=re.escape(service_name)), identifier):
            raise NovaTeardownError("applied state holds a resource outside the tenant scope")
        return field, identifier
    if kind == "aws_ecr_repository":
        if not str(values.get("name", "")).startswith(prefix):
            raise NovaTeardownError("applied state holds a resource outside the tenant scope")
        return "repositories", values["name"]
    return None


def prepare_blueprint_teardown(
    resources: BlueprintResources, *, dynamodb: Any, s3: Any, expected_bucket_owner: str,
    rds: Any = None, sleep: Callable[[float], None] = time.sleep,
    discard_final_snapshot: bool = False,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, int]:
    """Turn off deletion protection and empty versioned buckets. Safe to repeat.

    With ``discard_final_snapshot``, also delete the database without a final
    snapshot and wait until it is gone.
    """
    if resources.clusters and rds is None:
        raise NovaTeardownError("the Aurora cluster cannot be prepared without an RDS client")
    # A teardown cut off after its cluster was deleted leaves that cluster in
    # state; with no live cluster there is no new final snapshot to collide.
    live_clusters = [cluster for cluster in resources.clusters if _cluster_exists(rds, cluster)]
    for snapshot in resources.final_snapshots if live_clusters and not discard_final_snapshot else ():
        # A snapshot left by an earlier teardown would make this one fail midway.
        try:
            rds.describe_db_cluster_snapshots(DBClusterSnapshotIdentifier=snapshot)
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") != "DBClusterSnapshotNotFoundFault":
                raise
        else:
            raise NovaTeardownError("a final snapshot from an earlier teardown already exists")
    for cluster in live_clusters:
        _unprotect_cluster(rds, cluster, sleep)
    if discard_final_snapshot and resources.clusters:
        _discard_databases(rds, resources, sleep, clock)
    for table in resources.tables:
        try:
            described = dynamodb.describe_table(TableName=table)["Table"]
        except dynamodb.exceptions.ResourceNotFoundException:
            continue
        if described.get("DeletionProtectionEnabled"):
            dynamodb.update_table(TableName=table, DeletionProtectionEnabled=False)
    deleted = 0
    for bucket in resources.buckets:
        deleted += _empty_versioned_bucket(s3, bucket, expected_bucket_owner)
    return {"tables_unprotected": len(resources.tables), "object_versions_deleted": deleted}


def _cluster_exists(rds: Any, cluster: str) -> bool:
    try:
        rds.describe_db_clusters(DBClusterIdentifier=cluster)
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") == "DBClusterNotFoundFault":
            return False
        raise
    return True


def _unprotect_cluster(rds: Any, cluster: str, sleep: Callable[[float], None]) -> None:
    for attempt in range(30):
        try:
            described = rds.describe_db_clusters(DBClusterIdentifier=cluster)["DBClusters"][0]
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") == "DBClusterNotFoundFault":
                return
            raise
        if not described.get("DeletionProtection"):
            return
        if attempt == 0:
            rds.modify_db_cluster(DBClusterIdentifier=cluster, DeletionProtection=False, ApplyImmediately=True)
        sleep(10)
    raise NovaTeardownError("Aurora cluster deletion protection could not be turned off")


def _discard_databases(
    rds: Any, resources: BlueprintResources, sleep: Callable[[float], None], clock: Callable[[], float],
) -> None:
    """Delete the tenant's Aurora instances and clusters without a final snapshot.

    A cluster can be deleted once its instances are deleting, so both start at
    once; the destroy plan runs only after both are gone.
    """
    deadline = clock() + DATABASE_DISCARD_TIMEOUT_SECONDS
    for instance in resources.instances:
        _start_delete(lambda i=instance: rds.delete_db_instance(DBInstanceIdentifier=i),
                      ("DBInstanceNotFound", "DBInstanceNotFoundFault"), "InvalidDBInstanceState")
    for cluster in resources.clusters:
        for attempt in range(8):
            try:
                rds.delete_db_cluster(DBClusterIdentifier=cluster, SkipFinalSnapshot=True)
                break
            except ClientError as error:
                code = error.response.get("Error", {}).get("Code")
                if code == "DBClusterNotFoundFault":
                    break
                # Its instances may not show as deleting yet, or it is already deleting.
                if code != "InvalidDBClusterStateFault" or attempt == 7:
                    raise
                if _cluster_deleting(rds, cluster):
                    break
                sleep(_DATABASE_DISCARD_POLL_SECONDS)
    while True:
        remaining = [name for name in resources.instances if _instance_exists(rds, name)] + [
            name for name in resources.clusters if _cluster_exists(rds, name)]
        if not remaining:
            return
        if clock() >= deadline:
            raise NovaTeardownError("the database could not be deleted in time")
        sleep(_DATABASE_DISCARD_POLL_SECONDS)


def _start_delete(call: Callable[[], Any], absent: tuple[str, ...], deleting: str) -> None:
    try:
        call()
    except ClientError as error:
        code = error.response.get("Error", {}).get("Code")
        # Gone, or already deleting: either way the wait below covers it.
        if code not in absent and code != deleting:
            raise


def _instance_exists(rds: Any, instance: str) -> bool:
    try:
        rds.describe_db_instances(DBInstanceIdentifier=instance)
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") in {"DBInstanceNotFound", "DBInstanceNotFoundFault"}:
            return False
        raise
    return True


def _cluster_deleting(rds: Any, cluster: str) -> bool:
    try:
        described = rds.describe_db_clusters(DBClusterIdentifier=cluster)["DBClusters"][0]
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") == "DBClusterNotFoundFault":
            return True
        raise
    return described.get("Status") == "deleting"


def _empty_versioned_bucket(s3: Any, bucket: str, owner: str) -> int:
    deleted = 0
    for _ in range(_MAX_VERSION_PAGES):
        try:
            page = s3.list_object_versions(Bucket=bucket, ExpectedBucketOwner=owner, MaxKeys=1000)
        except s3.exceptions.NoSuchBucket:
            return deleted
        objects = [
            {"Key": item["Key"], "VersionId": item["VersionId"]}
            for group in ("Versions", "DeleteMarkers")
            for item in page.get(group) or ()
        ]
        if not objects:
            return deleted
        response = s3.delete_objects(
            Bucket=bucket, ExpectedBucketOwner=owner, Delete={"Objects": objects, "Quiet": True}
        )
        if response.get("Errors"):
            raise NovaTeardownError("bucket object versions could not be deleted")
        deleted += len(objects)
    raise NovaTeardownError("bucket still holds object versions after the page limit")


_ABSENT = "DavDeployResourceAbsent"


def _absent(operation: str) -> ClientError:
    return ClientError({"Error": {"Code": _ABSENT, "Message": "absent"}}, operation)


def _require_live_service(ecs: Any, name: str) -> None:
    """A deleted ECS service stays describable as INACTIVE; only that, or none, is absent."""
    services = ecs.describe_services(cluster="default", services=[name]).get("services") or []
    if not any(item.get("serviceName") == name and item.get("status") != "INACTIVE" for item in services):
        raise _absent("DescribeServices")


def _require_log_group(logs: Any, name: str) -> None:
    groups = logs.describe_log_groups(logGroupNamePrefix=name).get("logGroups") or []
    if not any(group.get("logGroupName") == name for group in groups):
        raise _absent("DescribeLogGroups")


def _require_live_instance(ec2: Any, identifier: str) -> None:
    """A terminated instance stays describable for a while; only that, or none, is absent."""
    reservations = ec2.describe_instances(InstanceIds=[identifier]).get("Reservations") or []
    if not any(item.get("InstanceId") == identifier and (item.get("State") or {}).get("Name") != "terminated"
               for reservation in reservations for item in reservation.get("Instances") or ()):
        raise _absent("DescribeInstances")


def _require_cluster_or_nodes(eks: Any, ec2: Any, name: str) -> None:
    """The cluster, or any node it launched that is not yet terminated, still exists."""
    try:
        eks.describe_cluster(name=name)
        return
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") != "ResourceNotFoundException":
            raise
    reservations = ec2.describe_instances(Filters=[
        {"Name": "tag:eks:eks-cluster-name", "Values": [name]},
        {"Name": "instance-state-name", "Values": ["pending", "running", "shutting-down", "stopping", "stopped"]},
    ]).get("Reservations") or []
    if not any(reservation.get("Instances") for reservation in reservations):
        raise _absent("DescribeCluster")


def verify_blueprint_teardown(
    resources: BlueprintResources,
    *,
    dynamodb: Any,
    s3: Any,
    sqs: Any,
    lambda_client: Any,
    iam: Any,
    expected_bucket_owner: str,
    rds: Any = None,
    ec2: Any = None,
    ecs: Any = None,
    ecr: Any = None,
    logs: Any = None,
    cloudfront: Any = None,
    elasticache: Any = None,
    ssm: Any = None,
    acm: Any = None,
    eks: Any = None,
    elbv2: Any = None,
    cognito: Any = None,
    discard_final_snapshot: bool = False,
) -> dict[str, Any]:
    """Confirm every recorded resource is absent; report the survivors, never raise for them.

    A kept final snapshot is ``retained``; one the customer chose to discard is
    ``discarded`` once it is confirmed absent.
    """
    checks: list[tuple[str, str, Callable[[], Any], tuple[str, ...]]] = [
        *[("table", name, lambda n=name: dynamodb.describe_table(TableName=n), ("ResourceNotFoundException",))
          for name in resources.tables],
        *[("bucket", name, lambda n=name: s3.head_bucket(Bucket=n, ExpectedBucketOwner=expected_bucket_owner),
           ("404", "NoSuchBucket", "NotFound")) for name in resources.buckets],
        *[("queue", name, lambda n=name: sqs.get_queue_url(QueueName=n),
           ("AWS.SimpleQueueService.NonExistentQueue", "QueueDoesNotExist")) for name in resources.queues],
        *[("function", name, lambda n=name: lambda_client.get_function(FunctionName=n),
           ("ResourceNotFoundException",)) for name in resources.functions],
        *[("role", name, lambda n=name: iam.get_role(RoleName=n), ("NoSuchEntity",)) for name in resources.roles],
        *[("database_cluster", name, lambda n=name: rds.describe_db_clusters(DBClusterIdentifier=n),
           ("DBClusterNotFoundFault",)) for name in resources.clusters],
        *[("database_instance", name, lambda n=name: rds.describe_db_instances(DBInstanceIdentifier=n),
           ("DBInstanceNotFound", "DBInstanceNotFoundFault")) for name in resources.instances],
        *[("database_subnet_group", name, lambda n=name: rds.describe_db_subnet_groups(DBSubnetGroupName=n),
           ("DBSubnetGroupNotFoundFault",)) for name in resources.subnet_groups],
        *[("security_group", name, lambda n=name: ec2.describe_security_groups(GroupIds=[n]),
           ("InvalidGroup.NotFound", "InvalidGroupId.NotFound")) for name in resources.security_groups],
        *[("subnet", name, lambda n=name: ec2.describe_subnets(SubnetIds=[n]),
           ("InvalidSubnetID.NotFound",)) for name in resources.subnets],
        *[("vpc", name, lambda n=name: ec2.describe_vpcs(VpcIds=[n]),
           ("InvalidVpcID.NotFound",)) for name in resources.vpcs],
        *[("internet_gateway", name, lambda n=name: ec2.describe_internet_gateways(InternetGatewayIds=[n]),
           ("InvalidInternetGatewayID.NotFound",)) for name in resources.internet_gateways],
        *[("route_table", name, lambda n=name: ec2.describe_route_tables(RouteTableIds=[n]),
           ("InvalidRouteTableID.NotFound",)) for name in resources.route_tables],
        *[("service", name, lambda n=name: _require_live_service(ecs, n), (_ABSENT,))
          for name in resources.services],
        *[("repository", name, lambda n=name: ecr.describe_repositories(repositoryNames=[n]),
           ("RepositoryNotFoundException",)) for name in resources.repositories],
        *[("log_group", name, lambda n=name: _require_log_group(logs, n), (_ABSENT,))
          for name in resources.log_groups],
        *[("cache", name, lambda n=name: elasticache.describe_serverless_caches(ServerlessCacheName=n),
           ("ServerlessCacheNotFoundFault",)) for name in resources.caches],
        *[("parameter", name, lambda n=name: ssm.get_parameter(Name=n), ("ParameterNotFound",))
          for name in resources.parameters],
        *[("distribution", name, lambda n=name: cloudfront.get_distribution(Id=n), ("NoSuchDistribution",))
          for name in resources.distributions],
        *[("origin_access_control", name, lambda n=name: cloudfront.get_origin_access_control(Id=n),
           ("NoSuchOriginAccessControl",)) for name in resources.access_controls],
        *[("certificate", name, lambda n=name: acm.describe_certificate(CertificateArn=n),
           ("ResourceNotFoundException",)) for name in resources.certificates],
        *[("instance", name, lambda n=name: _require_live_instance(ec2, n),
           (_ABSENT, "InvalidInstanceID.NotFound")) for name in resources.vm_instances],
        *[("launch_template", name, lambda n=name: ec2.describe_launch_templates(LaunchTemplateIds=[n]),
           ("InvalidLaunchTemplateId.NotFound",)) for name in resources.launch_templates],
        *[("kubernetes_cluster", name, lambda n=name: _require_cluster_or_nodes(eks, ec2, n), (_ABSENT,))
          for name in resources.kubernetes_clusters],
        *[("load_balancer", arn, lambda a=arn: elbv2.describe_load_balancers(LoadBalancerArns=[a]),
           ("LoadBalancerNotFound",)) for arn in resources.load_balancers],
        *[("target_group", arn, lambda a=arn: elbv2.describe_target_groups(TargetGroupArns=[a]),
           ("TargetGroupNotFound",)) for arn in resources.target_groups],
        # Listed, not described: the session reads a pool only while it carries its tag.
        *[("user_pool", pool, lambda p=pool: _require_user_pool(cognito, p), (_ABSENT,))
          for pool in resources.user_pools],
    ]
    survivors: list[dict[str, str]] = []
    for kind, name, probe, absent_codes in checks:
        try:
            probe()
        except ClientError as error:
            if str(error.response.get("Error", {}).get("Code", "")) in absent_codes:
                continue
            survivors.append({"kind": kind, "name": name, "code": "UNVERIFIED"})
            continue
        except BotoCoreError:
            survivors.append({"kind": kind, "name": name, "code": "UNVERIFIED"})
            continue
        survivors.append({"kind": kind, "name": name, "code": "STILL_PRESENT"})
    retained: list[dict[str, str]] = []
    discarded: list[dict[str, str]] = []
    for snapshot in resources.final_snapshots:
        try:
            rds.describe_db_cluster_snapshots(DBClusterSnapshotIdentifier=snapshot)
        except ClientError as error:
            absent = error.response.get("Error", {}).get("Code") == "DBClusterSnapshotNotFoundFault"
            if discard_final_snapshot and absent:
                discarded.append({"kind": "final_snapshot", "name": snapshot, "code": "DISCARDED"})
                continue
            # The final snapshot is the customer's last backup: its absence is a failure.
            survivors.append({"kind": "final_snapshot", "name": snapshot, "code": "NOT_RETAINED"})
            continue
        except BotoCoreError:
            survivors.append({"kind": "final_snapshot", "name": snapshot, "code": "NOT_RETAINED"})
            continue
        # A snapshot that exists is reported as kept, even if it was to be discarded.
        retained.append({"kind": "final_snapshot", "name": snapshot, "code": "RETAINED"})
    return {
        "status": "DESTROYED_VERIFIED" if not survivors else "TEARDOWN_INCOMPLETE",
        "checked": len(checks),
        "survivors": survivors,
        **({"retained": retained} if retained else {}),
        **({"discarded": discarded} if discarded else {}),
    }


def _require_user_pool(cognito: Any, pool_id: str) -> None:
    """Raise the absent marker unless the account still lists this user pool."""
    token = None
    while True:
        page = cognito.list_user_pools(MaxResults=60, **({"NextToken": token} if token else {}))
        if any(item.get("Id") == pool_id for item in page.get("UserPools") or ()):
            return
        token = page.get("NextToken")
        if not token:
            raise ClientError({"Error": {"Code": _ABSENT}}, "ListUserPools")
