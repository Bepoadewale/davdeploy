"""A project's application settings: plain environment variables and secrets.

Variables are ordinary configuration. They are stored by DavDeploy and appear in
the plan, the task definition and Terraform state, so they must not hold secrets.

Secrets never stay with DavDeploy. The customer enters a value once; DavDeploy
writes it straight into AWS Secrets Manager in the project's own account, as
``davdeploy-<workload>/app/<NAME>``, and keeps only the secret's ARN and version.
Plans bind that typed reference (the ARN), never the value, so the value is
never in a Nova prompt, a plan, an artifact or Terraform state. The workload
reads it when it starts:

* containers on ECS: ECS injects it as the environment variable ``NAME``;
* virtual machines: the boot script reads it with the instance role and passes
  it to the container as ``NAME``;
* Kubernetes: the deploy step copies it into a Kubernetes Secret that the
  Deployment exposes as ``NAME``;
* serverless APIs: Lambda gets ``NAME_SECRET_ARN`` and reads the value with the
  AWS SDK (Lambda cannot inject a secret into its environment).

DavDeploy writes through the connection's deploy role, in a session whose
policy allows only these application secrets.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

SECRETS_SESSION_PREFIX = "davdeploy-secrets-"
MAX_VARIABLES = 50
MAX_SECRETS = 20
MAX_VARIABLE_VALUE = 4096
MAX_TOTAL_VARIABLE_BYTES = 16_384
MAX_SECRET_VALUE = 16_384
SECRET_WRITE_ACTIONS = (
    "secretsmanager:CreateSecret",
    "secretsmanager:DeleteSecret",
    "secretsmanager:DescribeSecret",
    "secretsmanager:PutSecretValue",
    "secretsmanager:TagResource",
)
# The suffix Lambda's variable gets: the function reads the secret itself.
LAMBDA_SECRET_SUFFIX = "_SECRET_ARN"

_NAME = re.compile(r"[A-Z_][A-Z0-9_]{0,63}")
_WORKLOAD = re.compile(r"davdeploy-[a-f0-9]{20}")
_SECRET_ARN = re.compile(
    r"arn:aws:secretsmanager:(?P<region>[a-z]{2}(?:-[a-z]+)+-\d):(?P<account>\d{12}):"
    r"secret:(?P<workload>davdeploy-[a-f0-9]{20})/app/(?P<name>[A-Z_][A-Z0-9_]{0,63})-[A-Za-z0-9]{6}"
)
# Names the blueprints set themselves, and names the runtimes own.
_RESERVED = frozenset({
    "PORT", "QUEUE_URL", "UPLOADS_BUCKET_NAME", "DYNAMODB_TABLE_NAME", "HOME", "PATH", "HOSTNAME",
    "BEDROCK_MODEL_ID", "UPLOADS_BUCKET", "CLUSTER_ARN",
})
_RESERVED_PREFIXES = ("AWS_", "DATABASE_", "REDIS_", "ECS_", "LAMBDA_", "_", "KUBERNETES_", "DAVDEPLOY_")


class AppSettingsError(ValueError):
    """An application setting is invalid."""


def validate_name(name: object) -> str:
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise AppSettingsError(
            "a setting name uses capital letters, digits and underscores, starts with a letter or underscore, "
            "and is at most 64 characters"
        )
    if name in _RESERVED or name.startswith(_RESERVED_PREFIXES) or name.endswith(LAMBDA_SECRET_SUFFIX):
        raise AppSettingsError(f"{name} is set by DavDeploy or the runtime; choose another name")
    return name


def validate_variables(variables: object) -> dict[str, str]:
    """1 to 50 plain variables, at most 4 KiB each and 16 KiB in all, sorted by name."""
    if not isinstance(variables, dict):
        raise AppSettingsError("variables are a map of names to values")
    if len(variables) > MAX_VARIABLES:
        raise AppSettingsError(f"a project has at most {MAX_VARIABLES} variables")
    result: dict[str, str] = {}
    for name, value in variables.items():
        validate_name(name)
        if _looks_secret(name):
            raise AppSettingsError(f"{name} looks like a secret; add it as a secret so its value stays in your AWS account")
        if not isinstance(value, str) or len(value) > MAX_VARIABLE_VALUE or "\x00" in value:
            raise AppSettingsError(f"the value of {name} must be text of at most {MAX_VARIABLE_VALUE} characters")
        result[name] = value
    if sum(len(name) + len(value.encode()) for name, value in result.items()) > MAX_TOTAL_VARIABLE_BYTES:
        raise AppSettingsError("the variables are larger than 16 KiB in all")
    return dict(sorted(result.items()))


def _looks_secret(name: str) -> bool:
    normalized = name.replace("_", "").casefold()
    return any(marker in normalized for marker in (
        "password", "passwd", "secret", "token", "apikey", "credential", "privatekey", "accesskey", "authorization"))


def validate_secret_value(value: object) -> str:
    if not isinstance(value, str) or not value or len(value.encode()) > MAX_SECRET_VALUE:
        raise AppSettingsError("a secret value is text of 1 byte to 16 KiB")
    return value


def secret_name(workload: str, name: str) -> str:
    """The secret's name in the customer's Secrets Manager."""
    if not _WORKLOAD.fullmatch(workload):
        raise AppSettingsError("the workload name is invalid")
    return f"{workload}/app/{validate_name(name)}"


def parse_secret_arn(arn: object) -> dict[str, str] | None:
    """The region, account, workload and setting name of a DavDeploy application secret's ARN."""
    match = _SECRET_ARN.fullmatch(arn) if isinstance(arn, str) else None
    return match.groupdict() if match else None


def secrets_session_policy(account_id: str, region: str, workload: str) -> dict[str, Any]:
    """The secrets session's ceiling: only this workload's application secrets."""
    return {
        "Version": "2012-10-17",
        "Statement": [{
            "Effect": "Allow",
            "Action": list(SECRET_WRITE_ACTIONS),
            "Resource": f"arn:aws:secretsmanager:{region}:{account_id}:secret:{workload}/app/*",
        }],
    }


@dataclass(frozen=True)
class AppSecretReference:
    """A typed reference to one application secret: the value stays in the customer's account."""

    name: str
    secret_arn: str

    def __post_init__(self) -> None:
        parsed = parse_secret_arn(self.secret_arn)
        if parsed is None or parsed["name"] != validate_name(self.name):
            raise AppSettingsError("the secret reference is not this setting's own application secret")


@dataclass(frozen=True)
class AppSettingsBinding:
    """The variables and secret references one plan compiles, bound into its request."""

    variables: tuple[tuple[str, str], ...] = ()
    secrets: tuple[AppSecretReference, ...] = ()
    # The path the load balancer probes, when the customer set one (else the image's own).
    health_path: str | None = None

    @property
    def empty(self) -> bool:
        return not self.variables and not self.secrets and self.health_path is None

    def document(self) -> dict[str, Any]:
        document: dict[str, Any] = {
            "variables": dict(self.variables),
            "secrets": [{"name": item.name, "secret_arn": item.secret_arn} for item in self.secrets],
        }
        if self.health_path is not None:
            document["health_path"] = self.health_path
        return document

    def check_target(self, account_id: str, region: str, workload: str) -> None:
        """Every secret lives in the plan's own account and region, under its workload's name."""
        for item in self.secrets:
            parsed = parse_secret_arn(item.secret_arn) or {}
            if (parsed.get("account"), parsed.get("region"), parsed.get("workload")) != (account_id, region, workload):
                raise AppSettingsError(
                    f"the secret {item.name} was saved for another AWS account, region or environment; save it again"
                )


def app_settings_binding(document: object) -> AppSettingsBinding | None:
    """The binding a plan request recorded, validated again; None when the request has none."""
    if not isinstance(document, dict) or "app_settings" not in document:
        return None
    value = document["app_settings"]
    if not isinstance(value, dict) or set(value) - {"health_path"} != {"variables", "secrets"} \
            or not isinstance(value["secrets"], list):
        raise AppSettingsError("the plan request's application settings are invalid")
    health_path = validate_health_path(value["health_path"]) if "health_path" in value else None
    variables = validate_variables(value["variables"])
    secrets: list[AppSecretReference] = []
    for item in value["secrets"]:
        if not isinstance(item, dict) or set(item) != {"name", "secret_arn"}:
            raise AppSettingsError("the plan request's application settings are invalid")
        secrets.append(AppSecretReference(item["name"], item["secret_arn"]))
    names = [item.name for item in secrets]
    if len(secrets) > MAX_SECRETS or names != sorted(set(names)) or set(names) & set(variables):
        raise AppSettingsError("the plan request's application settings are invalid")
    binding = AppSettingsBinding(tuple(variables.items()), tuple(secrets), health_path)
    if binding.empty:
        raise AppSettingsError("the plan request's application settings are invalid")
    return binding


_HEALTH_PATH = re.compile(r"/[A-Za-z0-9._~/-]{0,127}")


def validate_health_path(value: object) -> str:
    """A path the load balancer's health check requests: absolute, plain, at most 128 characters."""
    if not isinstance(value, str) or not _HEALTH_PATH.fullmatch(value) or "//" in value or "/../" in f"{value}/":
        raise AppSettingsError("the health check path must start with / and use only letters, digits and ._~-/")
    return value


def settings_document(binding: AppSettingsBinding | None) -> dict[str, Any] | None:
    """The proposal's ``app_settings`` for a binding, or None when there is nothing to set."""
    return None if binding is None or binding.empty else binding.document()


def binding_of(document: Any) -> AppSettingsBinding | None:
    """The binding back from a proposal's ``app_settings`` (a model or a plain document)."""
    if document is None:
        return None
    value = document.model_dump(mode="json") if hasattr(document, "model_dump") else document
    return app_settings_binding({"app_settings": value})


def app_secrets_owned(settings: Any, workload: str, region: str, account_id: str | None = None) -> bool:
    """Each secret a proposal binds is the workload's own application secret, in its region (and account)."""
    binding = binding_of(settings)
    for item in binding.secrets if binding is not None else ():
        parsed = parse_secret_arn(item.secret_arn) or {}
        if parsed.get("workload") != workload or parsed.get("region") != region or (
                account_id is not None and parsed.get("account") != account_id):
            return False
    return True


def encode_settings(document: dict[str, Any]) -> str:
    """Settings as one command-line word: URL-safe base64 of canonical JSON (references only)."""
    import base64
    import json

    raw = json.dumps(document, sort_keys=True, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")

