"""The runner's fixed Kubernetes step for the Kubernetes blueprint.

Run by Terraform during apply (``terraform_data.kubernetes_workload``) and
before destroy (``terraform_data.kubernetes_cleanup``), inside the apply
runner, with the apply session's credentials: the apply role is the cluster's
only administrator. It talks to the cluster's own API server with a token
signed for that role, never with stored credentials, and applies only
DavDeploy's own objects:

- the NodePool ``davdeploy``: on-demand m6i.large nodes, at most two (4 vCPUs);
- the Deployment and ClusterIP Service ``app`` running the approved image;
- the TargetGroupBinding ``app`` that registers the pods in the plan's own
  target group, admitting traffic only from the balancer's security group.

``delete`` removes them in reverse and waits until the NodePool's nodes are
gone, so the cluster is destroyed empty.
"""

from __future__ import annotations

import base64
import json
import os
import re
import ssl
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from davdeploy.app_settings import AppSettingsBinding, AppSettingsError, app_settings_binding
from davdeploy.nova_eks_blueprint import EKS_MAX_NODES, EKS_NODE_INSTANCE_TYPE

FIELD_MANAGER = "davdeploy"
NODE_POOL = "davdeploy"
APPLY_TIMEOUT_SECONDS = 900
DELETE_TIMEOUT_SECONDS = 900
_CLUSTER_RE = re.compile(r"davdeploy-[a-f0-9]{20}\Z")
_IMAGE_RE = re.compile(r"\d{12}\.dkr\.ecr\.[a-z0-9-]+\.amazonaws\.com/[a-z0-9-]{1,200}@sha256:[a-f0-9]{64}\Z")
_HEALTH_RE = re.compile(r"/[A-Za-z0-9._~/-]{0,200}\Z")
_TARGET_GROUP_RE = re.compile(
    r"arn:aws:elasticloadbalancing:[a-z0-9-]+:\d{12}:targetgroup/davdeploy-[a-f0-9]{20}/[a-f0-9]{16}\Z")
_GROUP_RE = re.compile(r"sg-[a-f0-9]{8,17}\Z")
_LABELS = {"app.kubernetes.io/name": "app", "app.kubernetes.io/managed-by": "davdeploy"}


class KubernetesWorkloadError(RuntimeError):
    """A fixed, secret-free reason the step stopped."""


def eks_token(session: Any, cluster: str, region: str) -> str:
    """A bearer token for the cluster: a presigned STS GetCallerIdentity bound to its name."""
    from botocore.signers import RequestSigner

    sts = session.client("sts", region_name=region)
    signer = RequestSigner(sts.meta.service_model.service_id, region, "sts", "v4",
                           session.get_credentials(), session.events)
    url = signer.generate_presigned_url(
        {"method": "GET", "url": f"https://sts.{region}.amazonaws.com/?Action=GetCallerIdentity&Version=2011-06-15",
         "body": {}, "headers": {"x-k8s-aws-id": cluster}, "context": {}},
        region_name=region, expires_in=60, operation_name="")
    return "k8s-aws-v1." + base64.urlsafe_b64encode(url.encode()).decode().rstrip("=")


class KubernetesApi:
    def __init__(self, session: Any, cluster: str, region: str) -> None:
        info = session.client("eks", region_name=region).describe_cluster(name=cluster)["cluster"]
        endpoint = info.get("endpoint")
        if not isinstance(endpoint, str) or not endpoint.startswith("https://"):
            raise KubernetesWorkloadError("the cluster has no API endpoint yet")
        with tempfile.NamedTemporaryFile("wb", delete=False, suffix=".pem") as handle:
            handle.write(base64.b64decode(info["certificateAuthority"]["data"]))
        self.context = ssl.create_default_context(cafile=handle.name)
        self.endpoint, self.session, self.cluster, self.region = endpoint, session, cluster, region

    def request(self, method: str, path: str, body: Any = None,
                content_type: str = "application/json") -> tuple[int, dict[str, Any]]:
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(self.endpoint + path, data=data, method=method, headers={
            "Authorization": "Bearer " + eks_token(self.session, self.cluster, self.region),
            "Content-Type": content_type, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(request, context=self.context, timeout=30) as response:
                return response.status, _json(response.read())
        except urllib.error.HTTPError as error:
            return error.code, _json(error.read())


def _json(raw: bytes) -> dict[str, Any]:
    try:
        value = json.loads(raw or b"{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


SETTINGS_SECRET = "app-settings"
_SECRET_PATH = f"/api/v1/namespaces/default/secrets/{SETTINGS_SECRET}"


def decode_settings(value: str) -> AppSettingsBinding:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40000}", value):
        raise KubernetesWorkloadError("the settings argument is not DavDeploy's own")
    try:
        document = json.loads(base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)))
        binding = app_settings_binding({"app_settings": document})
    except (ValueError, AppSettingsError) as error:
        raise KubernetesWorkloadError("the settings argument is not DavDeploy's own") from error
    if binding is None:
        raise KubernetesWorkloadError("the settings argument is not DavDeploy's own")
    return binding


def _environment(port: int, settings: AppSettingsBinding | None) -> list[dict[str, Any]]:
    """PORT, then the customer's variables, then each secret from the settings Secret, by name."""
    environment: list[dict[str, Any]] = [{"name": "PORT", "value": str(port)}]
    if settings is not None:
        entries = [{"name": name, "value": value} for name, value in settings.variables] + [
            {"name": item.name, "valueFrom": {"secretKeyRef": {"name": SETTINGS_SECRET, "key": item.name}}}
            for item in settings.secrets]
        environment += sorted(entries, key=lambda item: item["name"])
    return environment


def workload_objects(image: str, port: int, health: str, target_group: str,
                     group: str, settings: AppSettingsBinding | None = None) -> list[tuple[str, dict[str, Any]]]:
    """(API path, object) for each object, in apply order."""
    return [
        (f"/apis/karpenter.sh/v1/nodepools/{NODE_POOL}", {
            "apiVersion": "karpenter.sh/v1", "kind": "NodePool", "metadata": {"name": NODE_POOL},
            "spec": {
                "template": {"spec": {
                    "nodeClassRef": {"group": "eks.amazonaws.com", "kind": "NodeClass", "name": "default"},
                    "requirements": [
                        {"key": "node.kubernetes.io/instance-type", "operator": "In",
                         "values": [EKS_NODE_INSTANCE_TYPE]},
                        {"key": "karpenter.sh/capacity-type", "operator": "In", "values": ["on-demand"]},
                    ]}},
                "limits": {"cpu": str(2 * EKS_MAX_NODES)},
                "disruption": {"consolidationPolicy": "WhenEmptyOrUnderutilized", "consolidateAfter": "1m"},
            }}),
        ("/apis/apps/v1/namespaces/default/deployments/app", {
            "apiVersion": "apps/v1", "kind": "Deployment", "metadata": {"name": "app", "labels": _LABELS},
            "spec": {"replicas": 1, "selector": {"matchLabels": _LABELS}, "template": {
                "metadata": {"labels": _LABELS},
                "spec": {
                    "nodeSelector": {"karpenter.sh/nodepool": NODE_POOL},
                    "automountServiceAccountToken": False,
                    "containers": [{
                        "name": "app", "image": image, "ports": [{"containerPort": port}],
                        "env": _environment(port, settings),
                        "resources": {"requests": {"cpu": "500m", "memory": "1Gi"}},
                        "readinessProbe": {"httpGet": {"path": health, "port": port}, "periodSeconds": 10},
                        "securityContext": {"allowPrivilegeEscalation": False},
                    }]}}}}),
        ("/api/v1/namespaces/default/services/app", {
            "apiVersion": "v1", "kind": "Service", "metadata": {"name": "app", "labels": _LABELS},
            "spec": {"type": "ClusterIP", "selector": _LABELS, "ports": [{"port": port, "targetPort": port}]}}),
        ("/apis/eks.amazonaws.com/v1/namespaces/default/targetgroupbindings/app", {
            "apiVersion": "eks.amazonaws.com/v1", "kind": "TargetGroupBinding", "metadata": {"name": "app"},
            "spec": {"serviceRef": {"name": "app", "port": port}, "targetGroupARN": target_group,
                     "targetType": "ip",
                     "networking": {"ingress": [{"from": [{"securityGroup": {"groupID": group}}],
                                                 "ports": [{"protocol": "TCP", "port": port}]}]}}}),
    ]


def _paths() -> list[str]:
    return [path for path, _ in workload_objects("x", 1, "/", "x", "x")]


def apply_settings_secret(api: KubernetesApi, settings: AppSettingsBinding | None, read_secret: Callable[[str], str]) -> None:
    """Copy each application secret into the settings Secret (or remove it when there are none).

    The values go straight from Secrets Manager to the cluster: never to a log, the plan or state.
    """
    if settings is None or not settings.secrets:
        status, _ = api.request("DELETE", _SECRET_PATH)
        if status >= 300 and status != 404:
            raise KubernetesWorkloadError(f"the cluster refused to remove the settings Secret ({status})")
        return
    data = {item.name: base64.b64encode(read_secret(item.secret_arn).encode()).decode() for item in settings.secrets}
    status, _ = api.request("PATCH", f"{_SECRET_PATH}?fieldManager={FIELD_MANAGER}&force=true", {
        "apiVersion": "v1", "kind": "Secret", "type": "Opaque",
        "metadata": {"name": SETTINGS_SECRET, "labels": _LABELS}, "data": data,
    }, "application/apply-patch+yaml")
    if status >= 300:
        raise KubernetesWorkloadError(f"the cluster refused the settings Secret ({status})")


def apply_workload(api: KubernetesApi, image: str, port: int, health: str, target_group: str, group: str, *,
                   settings: AppSettingsBinding | None = None,
                   read_secret: Callable[[str], str] | None = None,
                   sleep: Callable[[float], None] = time.sleep,
                   monotonic: Callable[[], float] = time.monotonic) -> None:
    apply_settings_secret(api, settings, read_secret or (lambda _arn: ""))
    for path, obj in workload_objects(image, port, health, target_group, group, settings):
        status, _ = api.request("PATCH", f"{path}?fieldManager={FIELD_MANAGER}&force=true", obj,
                                "application/apply-patch+yaml")
        if status >= 300:
            raise KubernetesWorkloadError(f"the cluster refused {path.rsplit('/', 2)[-2]} ({status})")
    deadline = monotonic() + APPLY_TIMEOUT_SECONDS
    while monotonic() < deadline:
        _, deployment = api.request("GET", "/apis/apps/v1/namespaces/default/deployments/app")
        status = deployment.get("status") if isinstance(deployment.get("status"), dict) else {}
        if (status.get("updatedReplicas") or 0) >= 1 and (status.get("availableReplicas") or 0) >= 1 \
                and (status.get("unavailableReplicas") or 0) == 0:
            return
        sleep(15)
    raise KubernetesWorkloadError("the Deployment did not become available")


def delete_workload(api: KubernetesApi, *, sleep: Callable[[float], None] = time.sleep,
                    monotonic: Callable[[], float] = time.monotonic) -> None:
    # The settings Secret goes with the Deployment, before the node pool.
    for path in [*reversed(_paths()[1:]), _SECRET_PATH, _paths()[0]]:
        status, _ = api.request("DELETE", path)
        if status >= 300 and status != 404:
            raise KubernetesWorkloadError(f"the cluster refused to delete {path.rsplit('/', 2)[-2]} ({status})")
    deadline = monotonic() + DELETE_TIMEOUT_SECONDS
    while monotonic() < deadline:
        status, nodes = api.request("GET", f"/api/v1/nodes?labelSelector=karpenter.sh%2Fnodepool%3D{NODE_POOL}")
        if status < 300 and not nodes.get("items"):
            return
        sleep(15)
    raise KubernetesWorkloadError("the node pool's nodes were not removed")


def main(argv: list[str], *, session_factory: Callable[[], Any] | None = None) -> int:
    region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION")
    action, cluster = (argv + ["", ""])[:2]
    if not region or not _CLUSTER_RE.fullmatch(cluster) or action not in {"apply", "delete"}:
        raise KubernetesWorkloadError("usage: apply|delete <davdeploy cluster> [...]")
    settings = None
    if action == "apply":
        if len(argv) not in (7, 8):
            raise KubernetesWorkloadError("apply takes image, port, health path, target group and security group")
        image, port, health, target_group, group = argv[2:7]
        settings = decode_settings(argv[7]) if len(argv) == 8 else None
        if not (_IMAGE_RE.fullmatch(image) and port.isdigit() and 1 <= int(port) <= 65535
                and _HEALTH_RE.fullmatch(health) and _TARGET_GROUP_RE.fullmatch(target_group)
                and _GROUP_RE.fullmatch(group)):
            raise KubernetesWorkloadError("the workload arguments are not DavDeploy's own")
    elif len(argv) != 2:
        raise KubernetesWorkloadError("delete takes only the cluster")
    if session_factory is None:
        import boto3

        session_factory = boto3.Session
    try:
        api = KubernetesApi(session_factory(), cluster, region)
    except Exception as error:
        if action == "delete" and type(error).__name__ == "ResourceNotFoundException":
            return 0  # nothing ran on a cluster that was never created
        raise
    if action == "apply":
        session = session_factory()
        secrets = session.client("secretsmanager", region_name=region) if settings and settings.secrets else None
        apply_workload(api, image, int(port), health, target_group, group, settings=settings,
                       read_secret=lambda arn: secrets.get_secret_value(SecretId=arn)["SecretString"])
    else:
        delete_workload(api)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KubernetesWorkloadError as error:
        print(f"DavDeploy Kubernetes step failed: {error}", file=sys.stderr)
        sys.exit(1)
