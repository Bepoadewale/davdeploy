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

import json
import re
from typing import Any

from davdeploy.generated_deployment_contract import GeneratedDeploymentProposal
from davdeploy.generated_plan_custom_domain_policy import CustomDomainCheck
from davdeploy.nova_container_blueprint import (
    ALL_VIEWER_EXCEPT_HOST_POLICY_ID,
    CACHING_DISABLED_POLICY_ID,
    FARGATE_SIZES,
    SERVICE_ENDPOINT_OUTPUT,
    worker_egress,
)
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
# The container + PostgreSQL blueprint adds its private database to the same VPC.
DATABASE_ADDRESS = "aws_rds_cluster.records"
_DATABASE_ADDRESSES = {
    "aws_subnet.database_subnet_a", "aws_subnet.database_subnet_b", "aws_security_group.database_security",
    "aws_db_subnet_group.database_subnet_group", DATABASE_ADDRESS, "aws_rds_cluster_instance.database_writer",
}
_DATABASE_SUBNETS = {"10.206.10.0/24", "10.206.11.0/24"}
_HOST_REFERENCES = {"aws_rds_cluster.records.endpoint", "aws_rds_cluster.records"}
_SECRET_REFERENCES = {"aws_rds_cluster.records.master_user_secret[0].secret_arn",
                      "aws_rds_cluster.records.master_user_secret[0]",
                      "aws_rds_cluster.records.master_user_secret", "aws_rds_cluster.records"}
# The cache add-on: serverless Valkey in its own private subnets, and (with a
# worker) a parameter holding its endpoint for the worker's task definition.
CACHE_ADDRESS = "aws_elasticache_serverless_cache.cache"
CACHE_PARAMETER_ADDRESS = "aws_ssm_parameter.cache_host"
_CACHE_ADDRESSES = {"aws_subnet.cache_subnet_a", "aws_subnet.cache_subnet_b", "aws_security_group.cache_security",
                    CACHE_ADDRESS}
_CACHE_SUBNETS = {"10.206.20.0/24", "10.206.21.0/24"}
_CACHE_HOST_REFERENCES = {f"{CACHE_ADDRESS}.endpoint[0].address", f"{CACHE_ADDRESS}.endpoint[0]",
                          f"{CACHE_ADDRESS}.endpoint", CACHE_ADDRESS}
# The sign-in add-on: a Cognito user pool for the app's users and its one public client.
POOL_ADDRESS = "aws_cognito_user_pool.users"
CLIENT_ADDRESS = "aws_cognito_user_pool_client.web_client"
_IDENTITY_ADDRESSES = {POOL_ADDRESS, CLIENT_ADDRESS}
UPLOAD_BUCKET_ADDRESS = "aws_s3_bucket.uploads"
UPLOAD_RESOURCE_ADDRESSES = {
    UPLOAD_BUCKET_ADDRESS, "aws_s3_bucket_ownership_controls.uploads_owner",
    "aws_s3_bucket_public_access_block.uploads_public_access",
    "aws_s3_bucket_server_side_encryption_configuration.uploads_encryption",
    "aws_s3_bucket_policy.uploads_policy",
}
# The worker reads the database endpoint and its managed secret's ARN (not the secret) from these.
_DATABASE_PARAMETER_REFERENCES = {
    "aws_ssm_parameter.database_host": {f"{DATABASE_ADDRESS}.endpoint", DATABASE_ADDRESS},
    "aws_ssm_parameter.database_secret_arn": {
        f"{DATABASE_ADDRESS}.master_user_secret[0].secret_arn", f"{DATABASE_ADDRESS}.master_user_secret[0]",
        f"{DATABASE_ADDRESS}.master_user_secret", DATABASE_ADDRESS},
}
_DATABASE_WORKER_PARAMETER_ADDRESSES = set(_DATABASE_PARAMETER_REFERENCES)
_UPLOAD_ROLE_POLICY_ADDRESS = "aws_iam_role_policy.task_upload_access"
_DATABASE_ROLE_POLICY_ADDRESS = "aws_iam_role_policy.task_db_secret_access"
_POOL_REFERENCES = {f"{POOL_ADDRESS}.id", POOL_ADDRESS}
_CLIENT_REFERENCES = {f"{CLIENT_ADDRESS}.id", CLIENT_ADDRESS}
_POOL_SETTINGS = {
    "username_attributes": ["email"], "auto_verified_attributes": ["email"], "alias_attributes": None,
    "user_pool_tier": "LITE", "deletion_protection": "INACTIVE", "mfa_configuration": "OFF",
    "account_recovery_setting": [{"recovery_mechanism": [{"name": "verified_email", "priority": 1}]}],
    "admin_create_user_config": [{"allow_admin_create_user_only": False, "invite_message_template": []}],
    "email_configuration": [{"configuration_set": None, "email_sending_account": "COGNITO_DEFAULT",
                             "from_email_address": None, "reply_to_email_address": None, "source_arn": None}],
    "lambda_config": [], "schema": [], "device_configuration": [], "user_pool_add_ons": [],
    "email_mfa_configuration": [], "software_token_mfa_configuration": [], "web_authn_configuration": [],
}
_CLIENT_SETTINGS = {
    "generate_secret": False, "prevent_user_existence_errors": "ENABLED", "enable_token_revocation": True,
    "explicit_auth_flows": ["ALLOW_REFRESH_TOKEN_AUTH", "ALLOW_USER_PASSWORD_AUTH", "ALLOW_USER_SRP_AUTH"],
    "access_token_validity": 60, "id_token_validity": 60, "refresh_token_validity": 30,
    "token_validity_units": [{"access_token": "minutes", "id_token": "minutes", "refresh_token": "days"}],
    "analytics_configuration": [], "refresh_token_rotation": [],
}
# Settings AWS reports back once the pool exists: the values the blueprint's pool has.
_POOL_DEFAULTS = {"alias_attributes": ([], None), "admin_create_user_config": (
    [{"allow_admin_create_user_only": False, "invite_message_template": []}],),
    # A refreshed pool reports its unset email settings as empty strings.
    "email_configuration": ([{"configuration_set": "", "email_sending_account": "COGNITO_DEFAULT",
                              "from_email_address": "", "reply_to_email_address": "", "source_arn": ""}],)}
# The container worker blueprint adds a job queue and a Fargate worker.
EDGE_ADDRESS = "aws_cloudfront_distribution.service_edge"
CERTIFICATE_ADDRESS = "aws_acm_certificate.edge_certificate"
_ENDPOINT = f"{SERVICE_ADDRESS}.{SERVICE_ENDPOINT_OUTPUT}"
# The origin is the service's own endpoint, without its scheme: exactly this expression.
_ORIGIN_EXPRESSION = "${trimprefix(" + _ENDPOINT + ', "https://")}'
_ORIGIN_REFERENCES = {_ENDPOINT, f"{SERVICE_ADDRESS}.ingress_paths[0]", f"{SERVICE_ADDRESS}.ingress_paths",
                      SERVICE_ADDRESS}
WORKER_ADDRESS = "aws_ecs_service.worker"
_WORKER_ADDRESSES = {
    "aws_sqs_queue.jobs", "aws_sqs_queue.jobs_dead_letter", "aws_iam_role.task_role",
    "aws_iam_role_policy.task_queue_access", "aws_security_group.worker_security",
    "aws_ecs_task_definition.worker_task", WORKER_ADDRESS,
}
_RUNTIME_ROLE_ADDRESSES = {"aws_iam_role.task_role", "aws_iam_role_policy.task_polly_access"}
_QUEUE_ACTIONS = ["sqs:DeleteMessage", "sqs:GetQueueAttributes", "sqs:ReceiveMessage", "sqs:SendMessage"]
_NAME_RE = re.compile(r"davdeploy-[a-f0-9]{20}")
_HEALTH_RE = re.compile(r"/[A-Za-z0-9._~/-]{0,127}")
_ROLE_RE = r"arn:aws:iam::{account}:role/{prefix}-[A-Za-z0-9-]{{8,40}}"
_SUBNETS = {"10.206.0.0/24", "10.206.1.0/24"}


def is_container_blueprint_plan(resources: tuple[dict[str, Any], ...]) -> bool:
    return any(item.get("address") == SERVICE_ADDRESS for item in resources)


def container_unknown_paths(address: Any, document: dict[str, Any]) -> frozenset[tuple[str | int, ...]]:
    """Subnet IDs are unknown until apply; allow them only as this plan's own subnets."""
    if address == WORKER_ADDRESS:
        return _worker_unknown_paths(document)
    if address != SERVICE_ADDRESS:
        return frozenset()
    expression = _configured(document).get(SERVICE_ADDRESS, {}).get("expressions", {}).get("network_configuration")
    references = set(expression.get("references", [])) if isinstance(expression, dict) else set()
    expected = {f"aws_subnet.service_subnet_{label}{suffix}" for label in ("a", "b") for suffix in ("", ".id")}
    if references != expected:
        return frozenset()
    allowed = {("network_configuration", 0, "subnets", index) for index in (0, 1)}
    if _environment_bindings_proven(document):
        allowed |= {("primary_container", 0, "environment", index, "value")
                    for index, (_name, references) in enumerate(_environment_shape(document)) if references}
        if DATABASE_ADDRESS in _configured(document):
            allowed.add(("primary_container", 0, "secret", 0, "value_from"))
    if UPLOAD_BUCKET_ADDRESS in _configured(document):
        allowed |= {("primary_container", 0, "environment", index, "value")
                    for index, (name, refs) in enumerate(_environment_shape(document))
                    if name == "UPLOADS_BUCKET_NAME" and not refs}
    return frozenset(allowed)


def worker_parameter_references() -> dict[str, set[str]]:
    """Each worker parameter's address and the references its value must have: endpoints and an ARN, no secret."""
    return {CACHE_PARAMETER_ADDRESS: _CACHE_HOST_REFERENCES, **_DATABASE_PARAMETER_REFERENCES}


def worker_parameter_unknown_paths(document: dict[str, Any], address: Any) -> frozenset[tuple[str | int, ...]]:
    """A worker parameter holds exactly its plan resource's own computed value."""
    expected = worker_parameter_references().get(address)
    # A plain String parameter has no key; the provider leaves key_id computed.
    return frozenset({("value",), ("key_id",)}) if expected is not None and _references(
        document, address, "value") == expected else frozenset()


def _upload_grant(account_id: str, name: str) -> dict[str, Any]:
    from davdeploy.nova_container_blueprint import uploads_bucket_name

    return {"Version": "2012-10-17", "Statement": [{
        "Effect": "Allow", "Action": ["s3:DeleteObject", "s3:GetObject", "s3:PutObject"],
        "Resource": f"arn:aws:s3:::{uploads_bucket_name(account_id, name)}/users/*/uploads/*",
    }]}


def _database_secret_grant(account_id: str, region: str, name: str) -> dict[str, Any]:
    return {"Version": "2012-10-17", "Statement": [{
        "Effect": "Allow", "Action": "secretsmanager:GetSecretValue",
        "Resource": f"arn:aws:secretsmanager:{region}:{account_id}:secret:rds!cluster-*",
        "Condition": {"StringEquals": {
            "aws:ResourceTag/aws:secretsmanager:owningService": "rds",
            "aws:ResourceTag/aws:rds:primaryDBClusterArn": f"arn:aws:rds:{region}:{account_id}:cluster:{name}-database",
        }},
    }]}


def exact_task_role_grants(resources: tuple[dict[str, Any], ...], account_id: str,
                           region: str) -> dict[str, tuple[str, dict[str, Any]]]:
    """The task role's uploads grant and the worker's database-secret read, by address: (role, policy).

    Each is this plan's one exact grant, which the container checks prove in full, so the
    general IAM rules, written for model-generated policies, do not judge them again.
    """
    by_address = {item.get("address"): item for item in resources}
    values = (by_address.get(SERVICE_ADDRESS) or {}).get("values")
    name = values.get("service_name") if isinstance(values, dict) else None
    if not isinstance(name, str) or not name:
        return {}
    grants: dict[str, tuple[str, dict[str, Any]]] = {}
    if UPLOAD_BUCKET_ADDRESS in by_address:
        grants[_UPLOAD_ROLE_POLICY_ADDRESS] = (f"{name}-tasks", _upload_grant(account_id, name))
    if DATABASE_ADDRESS in by_address and WORKER_ADDRESS in by_address:
        grants[_DATABASE_ROLE_POLICY_ADDRESS] = (f"{name}-tasks", _database_secret_grant(account_id, region, name))
    return grants


def _worker_unknown_paths(document: dict[str, Any]) -> frozenset[tuple[str | int, ...]]:
    """The worker's subnets, security group and task revision exist only after apply."""
    if _block_references(document, WORKER_ADDRESS, "network_configuration") != _WORKER_NETWORK_REFERENCES or _references(
            document, WORKER_ADDRESS, "task_definition") != {
            "aws_ecs_task_definition.worker_task.arn", "aws_ecs_task_definition.worker_task"}:
        return frozenset()
    return frozenset({("network_configuration", 0, "subnets"), ("network_configuration", 0, "security_groups"),
                      ("task_definition",)})


def _container_expression(document: dict[str, Any]) -> dict[str, Any]:
    expression = _configured(document).get(SERVICE_ADDRESS, {}).get("expressions", {}).get("primary_container")
    return expression[0] if isinstance(expression, list) and len(expression) == 1 and isinstance(expression[0], dict) else {}


def _environment_shape(document: dict[str, Any]) -> list[tuple[str, frozenset[str]]]:
    """The service's environment, in order: each name and the references its value must have."""
    configured = _configured(document)
    shape: list[tuple[str, frozenset[str]]] = []
    if DATABASE_ADDRESS in configured:
        shape += [("DATABASE_HOST", frozenset(_HOST_REFERENCES)), ("DATABASE_PORT", frozenset()),
                  ("DATABASE_NAME", frozenset()), ("DATABASE_USER", frozenset())]
    if CACHE_ADDRESS in configured:
        shape += [("REDIS_HOST", frozenset(_CACHE_HOST_REFERENCES)), ("REDIS_PORT", frozenset()),
                  ("REDIS_TLS", frozenset())]
    if POOL_ADDRESS in configured:
        shape += [("COGNITO_USER_POOL_ID", frozenset(_POOL_REFERENCES)),
                  ("COGNITO_CLIENT_ID", frozenset(_CLIENT_REFERENCES)), ("COGNITO_REGION", frozenset())]
    if UPLOAD_BUCKET_ADDRESS in configured:
        shape.append(("UPLOADS_BUCKET_NAME", frozenset()))
    if WORKER_ADDRESS in configured:
        shape.append(("QUEUE_URL", frozenset()))
    return shape


def _environment_bindings_proven(document: dict[str, Any]) -> bool:
    """Each computed container value is this plan's own database or cache endpoint, or its secret.

    The customer's own settings follow the blueprint's and are constants: plain values,
    and secrets named by a literal ARN (their exact values are checked against the proposal).
    """
    container = _container_expression(document)
    environment, secrets = container.get("environment") or [], container.get("secret") or []
    shape = _environment_shape(document)
    database = DATABASE_ADDRESS in _configured(document)
    if not (isinstance(environment, list) and len(environment) >= len(shape)
            and isinstance(secrets, list) and len(secrets) >= (1 if database else 0)):
        return False
    for index, item in enumerate(environment):
        name, references = shape[index] if index < len(shape) else (None, frozenset())
        if not isinstance(item, dict) or not isinstance((item.get("name") or {}).get("constant_value"), str) or (
                name is not None and item["name"]["constant_value"] != name) or set(
                (item.get("value") or {}).get("references") or ()) != references:
            return False
    for index, item in enumerate(secrets):
        if not isinstance(item, dict) or not isinstance((item.get("name") or {}).get("constant_value"), str):
            return False
        if database and index == 0:
            if item["name"]["constant_value"] != "DATABASE_SECRET" or set(
                    (item.get("value_from") or {}).get("references") or ()) != _SECRET_REFERENCES:
                return False
        elif (item.get("value_from") or {}).get("references"):
            return False
    return True


def proposal_app_settings(proposal: GeneratedDeploymentProposal) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """The customer's variables and secret ARNs that DavDeploy compiled into the service."""
    service = next((item for item in proposal.resources if item.resource_type == "aws_ecs_express_gateway_service"), None)
    containers = service.arguments.get("primary_container") if service is not None else None
    container = containers[0] if isinstance(containers, list) and containers and isinstance(containers[0], dict) else {}
    variables = [(item["name"], item["value"]) for item in container.get("environment") or ()
                 if isinstance(item, dict) and isinstance(item.get("value"), str)
                 and not _system_name(item.get("name"))]
    secrets = [(item["name"], item["value_from"]) for item in container.get("secret") or ()
               if isinstance(item, dict) and isinstance(item.get("value_from"), str) and item.get("name") != "DATABASE_SECRET"]
    return variables, secrets


def _system_name(name: Any) -> bool:
    return (not isinstance(name, str) or name in {"QUEUE_URL", "UPLOADS_BUCKET_NAME"}
            or name.startswith(("DATABASE_", "REDIS_", "COGNITO_")))


def _known_or_unknown(item: dict[str, Any], field: str, known: Any) -> bool:
    """A computed value is unknown at plan time (new target) or equals the target's own value."""
    return field not in item or (isinstance(item[field], str) and item[field] == known)


def _environment_matches(container: dict[str, Any], expected: list[tuple[str, Any, bool]],
                         secret: tuple[Any] | None, customer_secrets: list[tuple[str, str]] = ()) -> bool:
    """The planned environment is exactly ``expected``: (name, value, computed) in order;
    with ``secret``, also the one database secret, whose ARN is ``secret[0]`` once known;
    then exactly the customer's secrets, by name and ARN."""
    environment, secrets = container.get("environment") or [], container.get("secret") or []
    if not isinstance(environment, list) or len(environment) != len(expected):
        return False
    for item, (name, value, computed) in zip(environment, expected, strict=True):
        if not isinstance(item, dict) or set(item) - {"name", "value"} or item.get("name") != name or not (
                _known_or_unknown(item, "value", value) if computed else item.get("value") == value):
            return False
    secrets = secrets if isinstance(secrets, list) else []
    if len(secrets) != (1 if secret is not None else 0) + len(customer_secrets):
        return False
    if secret is not None:
        item = secrets[0] if isinstance(secrets[0], dict) else {}
        if not (set(item) - {"name", "value_from"} == set() and item.get("name") == "DATABASE_SECRET"
                and _known_or_unknown(item, "value_from", secret[0])):
            return False
    customer = secrets[1:] if secret is not None else secrets
    return all(isinstance(item, dict) and item == {"name": name, "value_from": arn}
               for item, (name, arn) in zip(customer, customer_secrets, strict=True))


def _configured(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    root = (document.get("configuration") or {}).get("root_module")
    resources = root.get("resources") if isinstance(root, dict) else None
    return {item["address"]: item for item in resources or [] if isinstance(item, dict) and "address" in item}


def _references(document: dict[str, Any], address: str, field: str) -> set[str]:
    expression = _configured(document).get(address, {}).get("expressions", {}).get(field)
    return set(expression.get("references", [])) if isinstance(expression, dict) else set()


_WORKER_NETWORK_REFERENCES = {
    *{f"aws_subnet.service_subnet_{label}{suffix}" for label in ("a", "b") for suffix in ("", ".id")},
    "aws_security_group.worker_security.id", "aws_security_group.worker_security",
}


def _block_references(document: dict[str, Any], address: str, field: str) -> set[str]:
    """Every reference inside the one nested block ``field`` of ``address``."""
    blocks = _configured(document).get(address, {}).get("expressions", {}).get(field)
    block = blocks[0] if isinstance(blocks, list) and len(blocks) == 1 and isinstance(blocks[0], dict) else {}
    return {reference for value in block.values() if isinstance(value, dict)
            for reference in value.get("references", [])}


def _json_value(value: Any) -> Any:
    if not isinstance(value, str):
        return None
    try:
        return json.loads(value)
    except ValueError:
        return None


def _one(values: Any) -> dict[str, Any]:
    return values[0] if isinstance(values, list) and len(values) == 1 and isinstance(values[0], dict) else {}




def _sorted_rules(rules: object) -> object:
    """Security group rules in a fixed order (Terraform plans a set)."""
    if not isinstance(rules, list) or not all(isinstance(rule, dict) for rule in rules):
        return rules
    return sorted(rules, key=lambda rule: json.dumps(rule, sort_keys=True))

def _ecs_linked_role(account_id: str) -> tuple[str, str]:
    """How ECS reports its own service-linked role on a created service (no role the plan chose)."""
    path = "/aws-service-role/ecs.amazonaws.com/AWSServiceRoleForECS"
    return path, f"arn:aws:iam::{account_id}:role{path}"


# Container definition fields ECS fills in as empty lists after registration.
_ECS_EMPTY_DEFAULT_FIELDS = frozenset({"mountPoints", "portMappings", "systemControls", "volumesFrom"})


# A refreshed bucket reports disabled versioning rather than none.
_UNVERSIONED = (None, [], [{"enabled": False, "mfa_delete": False}])

class _Checker:
    def __init__(self, document: dict[str, Any], resources: tuple[dict[str, Any], ...],
                 account_id: str, region: str, runtime_capabilities: tuple[str, ...] | None = None) -> None:
        self.document, self.account_id, self.region = document, account_id, region
        self.by_address = {item.get("address"): item for item in resources}
        self.by_type: dict[str, list[dict[str, Any]]] = {}
        for item in resources:
            self.by_type.setdefault(str(item.get("type")), []).append(item)
        self.findings: list[Finding] = []
        self.database = DATABASE_ADDRESS in self.by_address
        self.worker = WORKER_ADDRESS in self.by_address
        self.polly = ("aws_iam_role_policy.task_polly_access" in self.by_address if runtime_capabilities is None
                      else "polly-synthesize-speech" in runtime_capabilities)
        self.cache = CACHE_ADDRESS in self.by_address
        self.identity = POOL_ADDRESS in self.by_address
        self.file_storage = UPLOAD_BUCKET_ADDRESS in self.by_address
        # A custom domain: a distribution in front of the service, and the hostname's certificate.
        self.edge = EDGE_ADDRESS in self.by_address
        self.domain = CustomDomainCheck(document, self.by_address, certificate_address=CERTIFICATE_ADDRESS,
                                        distribution_address=EDGE_ADDRESS)
        # The customer's settings, as DavDeploy compiled them into the trusted proposal.
        self.customer_variables: list[tuple[str, str]] = []
        self.customer_secrets: list[tuple[str, str]] = []

    def deny(self, code: str, address: str | None, message: str) -> None:
        self.findings.append(("deny", code, address, message))

    def values(self, address: str) -> dict[str, Any]:
        values = (self.by_address.get(address) or {}).get("values")
        return values if isinstance(values, dict) else {}

    def only_own_grants(self, inline_policy: object, role_name: str) -> bool:
        """No inline policy but the plan's own role policies for this role, which a refreshed
        role reports back; each of those is checked for its exact grant on its own."""
        if inline_policy in (None, [], {}):
            return True
        own = {str(values.get("name")): _json_value(values.get("policy"))
               for values in (item.get("values") for item in self.by_type.get("aws_iam_role_policy", []))
               if isinstance(values, dict) and values.get("role") == role_name}
        names = [entry.get("name") for entry in inline_policy if isinstance(entry, dict)] if isinstance(
            inline_policy, list) else []
        return (len(names) == len(inline_policy) == len(set(names)) and all(
            entry["name"] in own and _json_value(entry.get("policy")) == own[entry["name"]] for entry in inline_policy))

    def refers(self, address: str, field: str, target: str) -> bool:
        return _references(self.document, address, field) == {target, f"{target}.id"}

    def inventory(self, *, require_push: bool = True) -> bool:
        addresses = set(self.by_address)
        data = {address for address in addresses if str(address).startswith("terraform_data.")}
        expected = (_EXPECTED_ADDRESSES | (_DATABASE_ADDRESSES if self.database else set())
                    | (_WORKER_ADDRESSES if self.worker else set())
                    | (_RUNTIME_ROLE_ADDRESSES if self.polly and not self.worker else set())
                    | ({"aws_iam_role_policy.task_polly_access"} if self.polly and self.worker else set())
                    | (_CACHE_ADDRESSES if self.cache else set())
                    | ({CACHE_PARAMETER_ADDRESS} if self.cache and self.worker else set())
                    | (_IDENTITY_ADDRESSES if self.identity else set())
                    | (UPLOAD_RESOURCE_ADDRESSES if self.file_storage else set())
                    | ({"aws_iam_role.task_role"} if self.file_storage and not self.worker else set())
                    | (_DATABASE_WORKER_PARAMETER_ADDRESSES if self.database and self.worker else set())
                    | ({_UPLOAD_ROLE_POLICY_ADDRESS} if self.file_storage else set())
                    | ({_DATABASE_ROLE_POLICY_ADDRESS} if self.database and self.worker else set())
                    | ({EDGE_ADDRESS, *self.domain.addresses()} if self.edge else set()))
        if self.edge and (self.domain.hostname is None or self.identity or self.worker):
            expected = set()  # Not offered together yet.
        if addresses - data != expected or not (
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
        task_role_required = self.worker or self.polly or self.file_storage
        task_role_invalid = (
            values.get("task_role_arn") != self.task_role(name)
            if task_role_required
            else values.get("task_role_arn") not in (None, "")
        )
        if (not isinstance(name, str) or _NAME_RE.fullmatch(name) is None or sizes is None
                or not isinstance(memory, str) or not memory.isdigit() or int(memory) not in sizes
                or not isinstance(values.get("health_check_path"), str)
                or _HEALTH_RE.fullmatch(values["health_check_path"]) is None
                or values.get("wait_for_steady_state") is not True
                or task_role_invalid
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

    def task_role(self, name: Any) -> str:
        return f"arn:aws:iam::{self.account_id}:role/{name}-tasks"

    def runtime_role(self, name: str) -> None:
        """Only the verified Polly capability may add speech synthesis to the task role."""
        role = self.values("aws_iam_role.task_role")
        access = self.values("aws_iam_role_policy.task_polly_access")
        execution = str(self.values(SERVICE_ADDRESS).get("execution_role_arn") or "")
        connection = execution.removeprefix(f"arn:aws:iam::{self.account_id}:role/davdeployEcsTaskExecution-")
        trust = {"Version": "2012-10-17", "Statement": [{
            "Effect": "Allow", "Action": "sts:AssumeRole", "Principal": {"Service": "ecs-tasks.amazonaws.com"},
            "Condition": {"StringEquals": {"aws:SourceAccount": self.account_id}},
        }]}
        grant = {"Version": "2012-10-17", "Statement": [{
            "Effect": "Allow", "Action": "polly:SynthesizeSpeech", "Resource": "*",
        }]}
        tags = role.get("tags") if isinstance(role.get("tags"), dict) else {}
        if (role.get("name") != f"{name}-tasks" or role.get("path") not in (None, "/")
                or role.get("permissions_boundary")
                != f"arn:aws:iam::{self.account_id}:policy/davdeployNovaWorkloadBoundary-{connection}"
                or re.fullmatch(r"[A-Za-z0-9-]{8,40}", connection) is None
                or _json_value(role.get("assume_role_policy")) != trust
                or role.get("managed_policy_arns") not in (None, [])
                or tags.get("DavDeployRuntimeCapability") != "polly-synthesize-speech"
                or not self.only_own_grants(role.get("inline_policy"), f"{name}-tasks")
                or access.get("name") != f"{name}-tasks-polly" or access.get("role") != f"{name}-tasks"
                or _json_value(access.get("policy")) != grant):
            self.deny("container_runtime_role_invalid", "aws_iam_role.task_role",
                      "The plan grants Polly only to the boundary-limited task role tagged for the verified capability.")

    def queue_url(self, name: str) -> str:
        return f"https://sqs.{self.region}.amazonaws.com/{self.account_id}/{name}-jobs"

    def container(self, name: str) -> None:
        values = self.values(SERVICE_ADDRESS)
        container = _one(values.get("primary_container"))
        image = container.get("image")
        image_re = (rf"{self.account_id}\.dkr\.ecr\.{re.escape(self.region)}\.amazonaws\.com/"
                    rf"{name}-app@sha256:[a-f0-9]{{64}}")
        port = container.get("container_port")
        cluster = self.values(DATABASE_ADDRESS)
        environment_ok = _environment_matches(
            container, self.expected_environment(name),
            (_one(cluster.get("master_user_secret")).get("secret_arn"),) if self.database else None,
            self.customer_secrets,
        ) and _environment_bindings_proven(self.document) and self.customer_secrets_owned(name)
        if (not isinstance(image, str) or re.fullmatch(image_re, image) is None
                or not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535
                or not environment_ok
                or container.get("repository_credentials") not in (None, [])
                or container.get("command") not in (None, [])
                or _one(container.get("aws_logs_configuration")) != {
                    "log_group": f"/aws/ecs/{name}", "log_stream_prefix": "app"}):
            self.deny("container_definition_invalid", SERVICE_ADDRESS,
                      "The container must run the approved digest from the plan's own repository, with no "
                      "environment or secrets beyond its own database's connection settings, no command override "
                      "or registry credentials, logging to its own group.")

    def expected_environment(self, name: str) -> list[tuple[str, Any, bool]]:
        """The service's environment: (name, value, computed), in the order the blueprint writes it."""
        cluster, cache = self.values(DATABASE_ADDRESS), self.values(CACHE_ADDRESS)
        expected: list[tuple[str, Any, bool]] = []
        if self.database:
            expected += [("DATABASE_HOST", cluster.get("endpoint"), True), ("DATABASE_PORT", "5432", False),
                         ("DATABASE_NAME", "application", False), ("DATABASE_USER", "davdeploy", False)]
        if self.cache:
            expected += [("REDIS_HOST", _one(cache.get("endpoint")).get("address"), True),
                         ("REDIS_PORT", "6379", False), ("REDIS_TLS", "true", False)]
        if self.identity:
            expected += [("COGNITO_USER_POOL_ID", self.values(POOL_ADDRESS).get("id"), True),
                         ("COGNITO_CLIENT_ID", self.values(CLIENT_ADDRESS).get("id"), True),
                         ("COGNITO_REGION", self.region, False)]
        if self.file_storage:
            from davdeploy.nova_container_blueprint import uploads_bucket_name

            expected.append(("UPLOADS_BUCKET_NAME", uploads_bucket_name(self.account_id, name), False))
        if self.worker:
            expected.append(("QUEUE_URL", self.queue_url(name), False))
        return expected + [(key, value, False) for key, value in self.customer_variables]

    def upload_storage(self, name: str) -> None:
        """The only storage add-on is one encrypted, private, TLS-only tenant bucket."""
        from davdeploy.nova_container_blueprint import uploads_bucket_name

        bucket = uploads_bucket_name(self.account_id, name)
        arn = f"arn:aws:s3:::{bucket}"
        values = self.values(UPLOAD_BUCKET_ADDRESS)
        if (values.get("bucket") != bucket or values.get("force_destroy") is not True
                or values.get("acl") not in (None, "") or values.get("object_lock_enabled") is True
                or values.get("versioning") not in _UNVERSIONED):
            self.deny("container_upload_bucket_invalid", UPLOAD_BUCKET_ADDRESS,
                      "Uploads use only the plan's force-deletable private bucket with no ACL or versioning.")
        owner = self.values("aws_s3_bucket_ownership_controls.uploads_owner")
        if (not self.refers("aws_s3_bucket_ownership_controls.uploads_owner", "bucket", UPLOAD_BUCKET_ADDRESS)
                or owner.get("rule") != [{"object_ownership": "BucketOwnerEnforced"}]):
            self.deny("container_upload_ownership_invalid", "aws_s3_bucket_ownership_controls.uploads_owner",
                      "The uploads bucket enforces bucket-owner object ownership.")
        public = self.values("aws_s3_bucket_public_access_block.uploads_public_access")
        if (not self.refers("aws_s3_bucket_public_access_block.uploads_public_access", "bucket", UPLOAD_BUCKET_ADDRESS)
                or any(public.get(key) is not True for key in (
                    "block_public_acls", "block_public_policy", "ignore_public_acls", "restrict_public_buckets"))):
            self.deny("container_upload_public_access_invalid", "aws_s3_bucket_public_access_block.uploads_public_access",
                      "All four S3 public-access blocks must be enabled.")
        encryption = self.values("aws_s3_bucket_server_side_encryption_configuration.uploads_encryption")
        if (not self.refers("aws_s3_bucket_server_side_encryption_configuration.uploads_encryption", "bucket",
                            UPLOAD_BUCKET_ADDRESS)
                or _one(_one(encryption.get("rule")).get("apply_server_side_encryption_by_default"))
                not in ({"sse_algorithm": "AES256"}, {"sse_algorithm": "AES256", "kms_master_key_id": ""})):
            self.deny("container_upload_encryption_invalid",
                      "aws_s3_bucket_server_side_encryption_configuration.uploads_encryption",
                      "The uploads bucket uses server-side AES-256 encryption.")
        policy = self.values("aws_s3_bucket_policy.uploads_policy")
        expected = {"Version": "2012-10-17", "Statement": [{
            "Sid": "DenyInsecureTransport", "Effect": "Deny", "Principal": "*", "Action": "s3:*",
            "Resource": [arn, f"{arn}/*"],
            "Condition": {"Bool": {"aws:SecureTransport": "false", "aws:PrincipalIsAWSService": "false"}},
        }]}
        if (not self.refers("aws_s3_bucket_policy.uploads_policy", "bucket", UPLOAD_BUCKET_ADDRESS)
                or _json_value(policy.get("policy")) != expected):
            self.deny("container_upload_policy_invalid", "aws_s3_bucket_policy.uploads_policy",
                      "The uploads bucket policy denies every insecure transport request.")
        access = self.values(_UPLOAD_ROLE_POLICY_ADDRESS)
        grant = _upload_grant(self.account_id, name)
        if (access.get("name") != f"{name}-tasks-uploads" or access.get("role") != f"{name}-tasks"
                or _json_value(access.get("policy")) != grant):
            self.deny("container_upload_role_invalid", _UPLOAD_ROLE_POLICY_ADDRESS,
                      "The task role can access only user upload objects in this plan's bucket.")
        role = self.values("aws_iam_role.task_role")
        execution = str(self.values(SERVICE_ADDRESS).get("execution_role_arn") or "")
        connection = execution.removeprefix(f"arn:aws:iam::{self.account_id}:role/davdeployEcsTaskExecution-")
        trust = {"Version": "2012-10-17", "Statement": [{
            "Effect": "Allow", "Action": "sts:AssumeRole", "Principal": {"Service": "ecs-tasks.amazonaws.com"},
            "Condition": {"StringEquals": {"aws:SourceAccount": self.account_id}},
        }]}
        tags = role.get("tags") if isinstance(role.get("tags"), dict) else {}
        if (role.get("name") != f"{name}-tasks" or role.get("path") not in (None, "/")
                or role.get("permissions_boundary")
                != f"arn:aws:iam::{self.account_id}:policy/davdeployNovaWorkloadBoundary-{connection}"
                or _json_value(role.get("assume_role_policy")) != trust
                or role.get("managed_policy_arns") not in (None, [])
                or not self.only_own_grants(role.get("inline_policy"), f"{name}-tasks")
                or tags.get("DavDeployPrivateUploads") != "true"):
            self.deny("container_upload_task_role_invalid", "aws_iam_role.task_role",
                      "The task role is the plan's boundary-limited role tagged for private uploads.")

    def customer_secrets_owned(self, name: str) -> bool:
        """Each customer secret is one of this workload's own application secrets, in this account and region."""
        from davdeploy.app_settings import parse_secret_arn

        for key, arn in self.customer_secrets:
            parsed = parse_secret_arn(arn) or {}
            if (parsed.get("name"), parsed.get("account"), parsed.get("region"), parsed.get("workload")) != (
                    key, self.account_id, self.region, name):
                return False
        return True

    def cache_network(self, name: str) -> None:
        """Private subnets on the VPC's local-only main route table; Valkey over TLS from the VPC only."""
        zones, cidrs = set(), set()
        for label in ("a", "b"):
            address = f"aws_subnet.cache_subnet_{label}"
            subnet = self.values(address)
            zones.add(subnet.get("availability_zone"))
            cidrs.add(subnet.get("cidr_block"))
            if (not self.refers(address, "vpc_id", "aws_vpc.service_vpc")
                    or subnet.get("map_public_ip_on_launch") is not False
                    or subnet.get("assign_ipv6_address_on_creation") is True
                    or not str(subnet.get("availability_zone", "")).startswith(self.region)):
                self.deny("container_cache_subnet_invalid", address, "Each cache subnet is a private subnet of the service VPC.")
        security = self.values("aws_security_group.cache_security")
        if (len(zones) != 2 or cidrs != _CACHE_SUBNETS or security.get("name") != f"{name}-cache"
                or not self.refers("aws_security_group.cache_security", "vpc_id", "aws_vpc.service_vpc")
                or security.get("egress") not in (None, [])
                or security.get("ingress") != [{
                    "cidr_blocks": ["10.206.0.0/16"], "description": "Valkey from the service VPC",
                    "from_port": 6379, "ipv6_cidr_blocks": [], "prefix_list_ids": [], "protocol": "tcp",
                    "security_groups": [], "self": False, "to_port": 6380}]):
            self.deny("container_cache_network_invalid", "aws_security_group.cache_security",
                      "The cache uses two private subnets and accepts only Valkey from the service VPC.")
        cache = self.values(CACHE_ADDRESS)
        limits = _one(cache.get("cache_usage_limits"))
        if (cache.get("name") != f"{name}-cache" or cache.get("engine") != "valkey"
                or cache.get("major_engine_version") != "8" or cache.get("snapshot_retention_limit") != 0
                or cache.get("kms_key_id") not in (None, "") or cache.get("user_group_id") not in (None, "")
                or cache.get("snapshot_arns_to_restore") not in (None, [])
                or _one(limits.get("data_storage")).get("maximum") != 1
                or _one(limits.get("data_storage")).get("unit") != "GB"
                or _one(limits.get("ecpu_per_second")).get("maximum") != 1000
                or _references(self.document, CACHE_ADDRESS, "subnet_ids") != {
                    f"aws_subnet.cache_subnet_{label}{suffix}" for label in ("a", "b") for suffix in ("", ".id")}
                or _references(self.document, CACHE_ADDRESS, "security_group_ids") != {
                    "aws_security_group.cache_security.id", "aws_security_group.cache_security"}):
            self.deny("container_cache_invalid", CACHE_ADDRESS,
                      "The cache is the plan's own serverless Valkey in its private subnets, with bounded "
                      "usage limits and no backups.")
        if self.worker:
            parameter = self.values(CACHE_PARAMETER_ADDRESS)
            if (parameter.get("name") != f"{name}-cache-host" or parameter.get("type") != "String"
                    or parameter.get("tier") != "Standard" or parameter.get("key_id") not in (None, "")
                    or parameter.get("allowed_pattern") not in (None, "")
                    or not _known_or_unknown(parameter, "value", _one(cache.get("endpoint")).get("address"))
                    or _references(self.document, CACHE_PARAMETER_ADDRESS, "value") != _CACHE_HOST_REFERENCES):
                self.deny("container_cache_parameter_invalid", CACHE_PARAMETER_ADDRESS,
                          "The worker's parameter holds only the plan's own cache endpoint.")

    def service_edge(self, name: str) -> None:
        """CloudFront sends every request, uncached, to this plan's service, over HTTPS."""
        values = self.values(EDGE_ADDRESS)
        origin = _one(values.get("origin"))
        custom = _one(origin.get("custom_origin_config"))
        behavior = _one(values.get("default_cache_behavior"))
        configured = _one((_configured(self.document).get(EDGE_ADDRESS, {}).get("expressions") or {}).get("origin"))
        domain_name = configured.get("domain_name") if isinstance(configured.get("domain_name"), dict) else {}
        if (values.get("comment") != f"{name} container service" or values.get("enabled") is not True
                or not self.domain.aliases_ok(values.get("aliases")) or values.get("web_acl_id") not in (None, "")
                or values.get("ordered_cache_behavior") not in (None, [])
                or values.get("logging_config") not in (None, [])
                or len(values.get("origin") or []) != 1 or origin.get("origin_id") != "service"
                or origin.get("origin_path") not in (None, "") or origin.get("custom_header") not in (None, [])
                or origin.get("origin_access_control_id") not in (None, "")
                or domain_name.get("constant_value") != _ORIGIN_EXPRESSION
                or set(domain_name.get("references") or []) != _ORIGIN_REFERENCES
                or custom.get("https_port") != 443 or custom.get("origin_protocol_policy") != "https-only"
                or custom.get("origin_ssl_protocols") != ["TLSv1.2"]
                or behavior.get("target_origin_id") != "service"
                or behavior.get("viewer_protocol_policy") != "redirect-to-https"
                or behavior.get("cache_policy_id") != CACHING_DISABLED_POLICY_ID
                or behavior.get("origin_request_policy_id") != ALL_VIEWER_EXCEPT_HOST_POLICY_ID
                or behavior.get("function_association") not in (None, [])
                or behavior.get("lambda_function_association") not in (None, [])
                or behavior.get("trusted_key_groups") not in (None, [])
                or not self.domain.viewer_certificate_ok(_one(values.get("viewer_certificate")))):
            self.deny("container_edge_invalid", EDGE_ADDRESS,
                      "CloudFront must send every request, uncached, to this plan's service only, over HTTPS, with "
                      "its default certificate or, once attached, the plan's own certificate for the approved "
                      "hostname.")
        self.domain.check_certificate(self.deny, "container", "service")

    def identity_pool(self, name: str) -> None:
        """The plan's own user pool, with the blueprint's exact sign-up and sign-in settings, and its
        one public client: no secret, no OAuth or hosted page, only the three app sign-in flows."""
        pool, client = self.values(POOL_ADDRESS), self.values(CLIENT_ADDRESS)
        if pool.get("name") != f"{name}-users" or any(
                pool.get(key) != value and pool.get(key) not in _POOL_DEFAULTS.get(key, ())
                for key, value in _POOL_SETTINGS.items()) or pool.get("region") not in (None, self.region) or (
                _one(pool.get("password_policy")).get("minimum_length") != 8):
            self.deny("container_identity_pool_invalid", POOL_ADDRESS,
                      "The user pool signs users up by email with the blueprint's settings: no triggers, "
                      "custom attributes, custom sender or deletion protection.")
        if (client.get("name") != f"{name}-web" or any(client.get(key) != value for key, value in _CLIENT_SETTINGS.items())
                or client.get("allowed_oauth_flows") not in (None, [])
                or client.get("allowed_oauth_flows_user_pool_client") not in (None, False)
                or client.get("callback_urls") not in (None, []) or client.get("logout_urls") not in (None, [])
                or client.get("region") not in (None, self.region)
                or not _known_or_unknown(client, "user_pool_id", pool.get("id"))
                or _references(self.document, CLIENT_ADDRESS, "user_pool_id") != _POOL_REFERENCES):
            self.deny("container_identity_client_invalid", CLIENT_ADDRESS,
                      "The app client belongs to the plan's own pool and has no secret, OAuth flows or redirects.")

    def worker_queue(self, name: str) -> None:
        """The job queue and its dead-letter queue: encrypted, the plan's own, redriving after five receives."""
        queue_arn = f"arn:aws:sqs:{self.region}:{self.account_id}:{name}-jobs"
        jobs, dead = self.values("aws_sqs_queue.jobs"), self.values("aws_sqs_queue.jobs_dead_letter")
        if (jobs.get("name") != f"{name}-jobs" or jobs.get("sqs_managed_sse_enabled") is not True
                or jobs.get("fifo_queue") is True or jobs.get("kms_master_key_id")
                or jobs.get("visibility_timeout_seconds") != 300 or jobs.get("message_retention_seconds") != 345600
                or _json_value(jobs.get("redrive_policy")) != {"deadLetterTargetArn": f"{queue_arn}-dlq",
                                                               "maxReceiveCount": 5}
                or jobs.get("policy") not in (None, "")
                or dead.get("name") != f"{name}-jobs-dlq" or dead.get("sqs_managed_sse_enabled") is not True
                or dead.get("fifo_queue") is True or dead.get("kms_master_key_id")
                or dead.get("message_retention_seconds") != 1209600 or dead.get("policy") not in (None, "")
                or _json_value(dead.get("redrive_allow_policy")) != {"redrivePermission": "byQueue",
                                                                     "sourceQueueArns": [queue_arn]}):
            self.deny("container_worker_queue_invalid", "aws_sqs_queue.jobs",
                      "The job queue and its dead-letter queue are the plan's own encrypted queues.")
        role, access = self.values("aws_iam_role.task_role"), self.values("aws_iam_role_policy.task_queue_access")
        execution = str(self.values(SERVICE_ADDRESS).get("execution_role_arn") or "")
        connection = execution.removeprefix(f"arn:aws:iam::{self.account_id}:role/davdeployEcsTaskExecution-")
        trust = {"Version": "2012-10-17", "Statement": [{
            "Effect": "Allow", "Action": "sts:AssumeRole", "Principal": {"Service": "ecs-tasks.amazonaws.com"},
            "Condition": {"StringEquals": {"aws:SourceAccount": self.account_id}}}]}
        grant = {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Action": _QUEUE_ACTIONS,
                                                          "Resource": queue_arn}]}
        if (role.get("name") != f"{name}-tasks" or role.get("path") not in (None, "/")
                or role.get("permissions_boundary")
                != f"arn:aws:iam::{self.account_id}:policy/davdeployNovaWorkloadBoundary-{connection}"
                or connection == execution or _json_value(role.get("assume_role_policy")) != trust
                or role.get("managed_policy_arns") not in (None, [])
                or (self.file_storage and (role.get("tags") or {}).get("DavDeployPrivateUploads") != "true")
                or not self.only_own_grants(role.get("inline_policy"), f"{name}-tasks")
                or access.get("name") != f"{name}-tasks-queue" or access.get("role") != f"{name}-tasks"
                or _json_value(access.get("policy")) != grant):
            self.deny("container_worker_role_invalid", "aws_iam_role.task_role",
                      "The task role is the plan's own boundary-limited role that may use only the job queue.")
        if self.database:
            database_access = self.values(_DATABASE_ROLE_POLICY_ADDRESS)
            database_grant = _database_secret_grant(self.account_id, self.region, name)
            if (database_access.get("name") != f"{name}-tasks-database-secret"
                    or database_access.get("role") != f"{name}-tasks"
                    or _json_value(database_access.get("policy")) != database_grant):
                self.deny("container_worker_database_secret_invalid", _DATABASE_ROLE_POLICY_ADDRESS,
                          "The worker can read only this plan's RDS-managed database secret.")
            cluster = self.values(DATABASE_ADDRESS)
            for address, suffix, known in (
                    ("aws_ssm_parameter.database_host", "database-host", cluster.get("endpoint")),
                    ("aws_ssm_parameter.database_secret_arn", "database-secret-arn",
                     _one(cluster.get("master_user_secret")).get("secret_arn"))):
                parameter = self.values(address)
                if (parameter.get("name") != f"{name}-{suffix}" or parameter.get("type") != "String"
                        or parameter.get("tier") != "Standard" or parameter.get("key_id") not in (None, "")
                        or parameter.get("allowed_pattern") not in (None, "")
                        or not _known_or_unknown(parameter, "value", known)
                        or _references(self.document, address, "value") != _DATABASE_PARAMETER_REFERENCES[address]):
                    self.deny("container_database_parameter_invalid", address,
                              "The worker's parameters hold only the plan's own database endpoint and secret ARN.")

    def worker_task(self, name: str) -> None:
        """One worker container from the approved image, with the queue's URL, logging to the service's group."""
        task, service = self.values("aws_ecs_task_definition.worker_task"), self.values(SERVICE_ADDRESS)
        definitions = _json_value(task.get("container_definitions"))
        definition = definitions[0] if isinstance(definitions, list) and len(definitions) == 1 else {}
        if isinstance(definition, dict):
            # Once registered, ECS reports these as empty lists.
            definition = {key: value for key, value in definition.items()
                          if not (key in _ECS_EMPTY_DEFAULT_FIELDS and value == [])}
        image = _one(service.get("primary_container")).get("image")
        command = definition.get("command") if isinstance(definition, dict) else None
        from davdeploy.container_image_archive import valid_worker_command

        if (task.get("family") != f"{name}-worker" or task.get("cpu") != "256" or task.get("memory") != "512"
                or task.get("network_mode") != "awsvpc" or task.get("requires_compatibilities") != ["FARGATE"]
                or task.get("execution_role_arn") != service.get("execution_role_arn")
                or task.get("task_role_arn") != self.task_role(name)
                or task.get("runtime_platform") != [{"cpu_architecture": "X86_64", "operating_system_family": "LINUX"}]
                or task.get("volume") not in (None, []) or task.get("pid_mode") or task.get("ipc_mode")
                or not isinstance(definition, dict) or set(definition) != {
                    "name", "essential", "image", "command", "environment", "logConfiguration",
                    *(("secrets",) if self.cache or self.database or self.customer_secrets else ())}
                # The provider reports the worker's secrets sorted by name.
                or definition.get("secrets", None) != (sorted([*([{
                    "name": "REDIS_HOST", "valueFrom":
                    f"arn:aws:ssm:{self.region}:{self.account_id}:parameter/{name}-cache-host"}] if self.cache else []),
                    *([{"name": "DATABASE_HOST", "valueFrom":
                        f"arn:aws:ssm:{self.region}:{self.account_id}:parameter/{name}-database-host"},
                       {"name": "DATABASE_SECRET_ARN", "valueFrom":
                        f"arn:aws:ssm:{self.region}:{self.account_id}:parameter/{name}-database-secret-arn"}]
                      if self.database else []),
                    *({"name": key, "valueFrom": arn} for key, arn in self.customer_secrets),
                ], key=lambda item: item["name"]) if self.cache or self.database or self.customer_secrets else None)
                or definition.get("name") != "worker" or definition.get("essential") is not True
                or not isinstance(image, str) or definition.get("image") != image
                or not valid_worker_command(command)
                or definition.get("environment") != sorted((
                    {"name": key, "value": value} for key, value, computed in self.expected_environment(name)
                    if not computed), key=lambda item: item["name"])
                or definition.get("logConfiguration") != {"logDriver": "awslogs", "options": {
                    "awslogs-group": f"/aws/ecs/{name}", "awslogs-region": self.region,
                    "awslogs-stream-prefix": "worker"}}):
            self.deny("container_worker_task_invalid", "aws_ecs_task_definition.worker_task",
                      "The worker runs the approved image's own command with only the queue's URL, "
                      "the customer stack's execution role and the plan's task role.")
        worker = self.values(WORKER_ADDRESS)
        network = _one(worker.get("network_configuration"))
        security = self.values("aws_security_group.worker_security")
        if (worker.get("name") != f"{name}-worker" or worker.get("cluster") != "default"
                or worker.get("launch_type") != "FARGATE" or worker.get("desired_count") != 1
                or worker.get("enable_execute_command") is not False or worker.get("wait_for_steady_state") is not True
                or worker.get("propagate_tags") != "SERVICE" or worker.get("enable_ecs_managed_tags") is not True
                or worker.get("load_balancer") not in (None, []) or worker.get("service_registries") not in (None, [])
                or worker.get("service_connect_configuration") not in (None, [])
                or worker.get("iam_role") not in (None, "", *_ecs_linked_role(self.account_id))
                or network.get("assign_public_ip") is not True
                or _references(self.document, WORKER_ADDRESS, "task_definition") != {
                    "aws_ecs_task_definition.worker_task.arn", "aws_ecs_task_definition.worker_task"}
                or _block_references(self.document, WORKER_ADDRESS, "network_configuration") != _WORKER_NETWORK_REFERENCES
                or security.get("name") != f"{name}-worker" or security.get("ingress") not in (None, [])
                or not self.refers("aws_security_group.worker_security", "vpc_id", "aws_vpc.service_vpc")
                or _sorted_rules(security.get("egress")) != _sorted_rules(
                    worker_egress(cache=self.cache, database=self.database))):
            self.deny("container_worker_service_invalid", WORKER_ADDRESS,
                      "The worker is one Fargate task in the plan's subnets, behind its own egress-only "
                      "security group, with no load balancer, command execution or other role.")

    def database_worker_bindings(self, name: str) -> None:
        """The worker receives the endpoint and secret ARN through two plain SSM parameters."""
        cluster = self.values(DATABASE_ADDRESS)
        host = self.values("aws_ssm_parameter.database_host")
        secret = self.values("aws_ssm_parameter.database_secret_arn")
        if (host.get("name") != f"{name}-database-host" or host.get("type") != "String"
                or host.get("tier") != "Standard" or host.get("data_type") not in (None, "text")
                or not _known_or_unknown(host, "value", cluster.get("endpoint"))
                or _references(self.document, "aws_ssm_parameter.database_host", "value") != _HOST_REFERENCES):
            self.deny("container_worker_database_host_invalid", "aws_ssm_parameter.database_host",
                      "The worker's host parameter contains only this plan's private database endpoint.")
        if (secret.get("name") != f"{name}-database-secret-arn" or secret.get("type") != "String"
                or secret.get("tier") != "Standard" or secret.get("data_type") not in (None, "text")
                or _references(self.document, "aws_ssm_parameter.database_secret_arn", "value")
                != _SECRET_REFERENCES):
            self.deny("container_worker_database_secret_parameter_invalid",
                      "aws_ssm_parameter.database_secret_arn",
                      "The worker's parameter contains only this plan's managed secret ARN.")

    def database_network(self, name: str) -> None:
        """Private subnets on the VPC's local-only main route table; PostgreSQL from the VPC only."""
        zones, cidrs = set(), set()
        for label in ("a", "b"):
            address = f"aws_subnet.database_subnet_{label}"
            subnet = self.values(address)
            zones.add(subnet.get("availability_zone"))
            cidrs.add(subnet.get("cidr_block"))
            if (not self.refers(address, "vpc_id", "aws_vpc.service_vpc")
                    or subnet.get("map_public_ip_on_launch") is not False
                    or subnet.get("assign_ipv6_address_on_creation") is True
                    or not str(subnet.get("availability_zone", "")).startswith(self.region)):
                self.deny("container_database_subnet_invalid", address,
                          "Each database subnet is a private subnet of the service VPC.")
        if len(zones) != 2 or cidrs != _DATABASE_SUBNETS:
            self.deny("container_database_subnet_set_invalid", DATABASE_ADDRESS,
                      "The database uses two private subnets in distinct Availability Zones.")
        security = self.values("aws_security_group.database_security")
        if (security.get("name") != f"{name}-database"
                or not self.refers("aws_security_group.database_security", "vpc_id", "aws_vpc.service_vpc")
                or security.get("egress") not in (None, [])
                or security.get("ingress") != [{
                    "cidr_blocks": ["10.206.0.0/16"], "description": "PostgreSQL from the service VPC",
                    "from_port": 5432, "ipv6_cidr_blocks": [], "prefix_list_ids": [], "protocol": "tcp",
                    "security_groups": [], "self": False, "to_port": 5432}]):
            self.deny("container_database_security_invalid", "aws_security_group.database_security",
                      "The database accepts only PostgreSQL from the service VPC and sends nothing out.")
        group = self.values("aws_db_subnet_group.database_subnet_group")
        if group.get("name") != f"{name}-database" or _references(
                self.document, "aws_db_subnet_group.database_subnet_group", "subnet_ids") != {
                f"aws_subnet.database_subnet_{label}{suffix}" for label in ("a", "b") for suffix in ("", ".id")}:
            self.deny("container_database_subnet_group_invalid", "aws_db_subnet_group.database_subnet_group",
                      "The database subnet group holds exactly the plan's two private subnets.")
        cluster = self.values(DATABASE_ADDRESS)
        writer = self.values("aws_rds_cluster_instance.database_writer")
        if (cluster.get("cluster_identifier") != f"{name}-database" or cluster.get("publicly_accessible") not in (None, False)
                or cluster.get("enable_http_endpoint") is not False or cluster.get("port") != 5432
                or cluster.get("manage_master_user_password") is not True
                or not str(cluster.get("final_snapshot_identifier") or "").startswith(f"{name}-final-")
                or _references(self.document, DATABASE_ADDRESS, "vpc_security_group_ids") != {
                    "aws_security_group.database_security.id", "aws_security_group.database_security"}
                or _references(self.document, DATABASE_ADDRESS, "db_subnet_group_name") != {
                    "aws_db_subnet_group.database_subnet_group.name", "aws_db_subnet_group.database_subnet_group"}
                or writer.get("identifier") != f"{name}-writer" or writer.get("publicly_accessible") is not False):
            self.deny("container_database_invalid", DATABASE_ADDRESS,
                      "The database is the plan's own private cluster in its private subnets, with a managed "
                      "password, no Data API and a final snapshot named for this deployment.")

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


def _planned_app_settings(
    document: dict[str, Any], service: dict[str, Any] | None,
) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """For pricing only: the customer's settings as the plan has them, after the blueprint's own.
    They cost nothing to run; policy checks them against the proposal before approval."""
    containers = ((service or {}).get("values") or {}).get("primary_container") or [{}]
    container = containers[0] if isinstance(containers[0], dict) else {}
    environment, secrets = container.get("environment") or [], container.get("secret") or []
    skip_secrets = 1 if DATABASE_ADDRESS in _configured(document) else 0
    variables = [(item.get("name"), item.get("value")) for item in environment[len(_environment_shape(document)):]
                 if isinstance(item, dict)]
    customer = [(item.get("name"), item.get("value_from")) for item in secrets[skip_secrets:]
                if isinstance(item, dict)]
    return variables, customer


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
    checker.customer_variables, checker.customer_secrets = _planned_app_settings(document, service)
    name = checker.service()
    if name is None:
        return False
    checker.container(name)
    checker.storage(name)
    checker.network()
    if checker.database:
        checker.database_network(name)
    if checker.worker:
        checker.worker_queue(name)
        checker.worker_task(name)
    if checker.polly:
        checker.runtime_role(name)
    if checker.cache:
        checker.cache_network(name)
    if checker.identity:
        checker.identity_pool(name)
    if checker.edge:
        checker.service_edge(name)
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
# Bounds for the container + PostgreSQL blueprint's small cluster when the
# customer has set none; it has no Data API, so none of its usage is priced.
DEFAULT_CONTAINER_RDS_USAGE = {
    "monthly_backup_storage_gb_month": None,
    "aurora_monthly_storage_gb_month": {"minimum": 0, "maximum": 5},
    "aurora_monthly_io_requests": {"minimum": 0, "maximum": 10_000_000},
    "aurora_monthly_backup_overage_gb_month": {"minimum": 0, "maximum": 5},
    "aurora_monthly_secret_api_requests": {"minimum": 0, "maximum": 50_000},
    "aurora_monthly_inter_az_transfer_gb": {"minimum": 0, "maximum": 0},
    "aurora_monthly_cross_region_transfer_gb": {"minimum": 0, "maximum": 0},
    "aurora_monthly_internet_egress_gb": {"minimum": 0, "maximum": 0},
}
# The worker long-polls (about 130,000 receives a month) and the web service
# sends; generous so the estimate's maximum is not optimistic.
DEFAULT_CONTAINER_SQS_USAGE = {
    "monthly_standard_request_units": {"minimum": 0, "maximum": 2_000_000},
    "monthly_fifo_request_units": {"minimum": 0, "maximum": 0},
    "monthly_fair_queue_request_units": {"minimum": 0, "maximum": 0},
    "monthly_cross_region_transfer_gb": {"minimum": 0, "maximum": 0},
    "monthly_internet_egress_gb": {"minimum": 0, "maximum": 0},
}
# The private uploads bucket when the customer has set none: users' files, fetched
# through the app or presigned links; generous so the estimate's maximum is not optimistic.
DEFAULT_CONTAINER_UPLOADS_S3_USAGE = {
    "monthly_storage_gb": {"minimum": 0, "maximum": 10},
    "monthly_put_copy_post_list_requests": {"minimum": 0, "maximum": 200_000},
    "monthly_get_requests": {"minimum": 0, "maximum": 2_000_000},
    "monthly_internet_egress_gb": {"minimum": 0, "maximum": 20},
}
DEFAULT_CONTAINER_ECR_USAGE = {
    "repositories": {"aws_ecr_repository.image_repository": {"monthly_stored_gb": {"minimum": 0, "maximum": 5}}},
}


def check_container_blueprint(
    document: dict[str, Any], resources: tuple[dict[str, Any], ...], *, account_id: str, region: str,
    proposal: GeneratedDeploymentProposal, trusted_configuration: dict[str, Any] | None,
) -> tuple[list[Finding], frozenset[str]]:
    """Return policy findings and the one repository allowed to force-delete its images."""
    runtime_capabilities = ("polly-synthesize-speech",) if any(
        item.resource_id == "task-polly-access" for item in proposal.resources
    ) else ()
    checker = _Checker(document, resources, account_id, region, runtime_capabilities=runtime_capabilities)
    checker.customer_variables, checker.customer_secrets = proposal_app_settings(proposal)
    if not checker.inventory():
        return checker.findings, frozenset()
    name = checker.service()
    repository = None
    if name is not None:
        checker.container(name)
        repository = checker.storage(name)
        if checker.database:
            checker.database_network(name)
            if checker.worker:
                checker.database_worker_bindings(name)
        if checker.worker:
            checker.worker_queue(name)
            checker.worker_task(name)
        if checker.polly:
            checker.runtime_role(name)
        if checker.cache:
            checker.cache_network(name)
        if checker.identity:
            checker.identity_pool(name)
        if checker.file_storage:
            checker.upload_storage(name)
        if checker.edge:
            checker.service_edge(name)
    checker.network()
    if not checker.domain.matches(proposal):
        checker.deny("container_custom_domain_invalid", CERTIFICATE_ADDRESS,
                     "The plan's custom domain is exactly the approved hostname, attached only when approved.")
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
    if checker.polly:
        checker.findings.append(("review", "container_polly_usage_review", "aws_iam_role_policy.task_polly_access",
                                 ("The image can synthesize speech with Amazon Polly. The estimate allows up to 500,000 "
                                  "characters a month at the costliest voice rate in the region; more use costs more.")))
    return checker.findings, frozenset({repository} if repository else set())
