"""Product logic for a project's application settings (see :mod:`davdeploy.app_settings`).

Variables are stored here. A secret's value passes through this service once,
straight to Secrets Manager in the customer's account, and is never stored,
logged or audited; DavDeploy keeps only its ARN and version. Each plan binds the
settings as they are when it is requested, so changing a setting makes the next
plan (and its apply) roll it out.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import select

from davdeploy.app_settings import (
    MAX_SECRETS,
    SECRETS_SESSION_PREFIX,
    AppSecretReference,
    AppSettingsBinding,
    AppSettingsError,
    secret_name,
    secrets_session_policy,
    validate_health_path,
    validate_name,
    validate_secret_value,
    validate_variables,
)
from davdeploy.models import (
    CloudConnection,
    InfrastructurePlan,
    InfrastructurePlanRevision,
    ProjectAppSettings,
)
from davdeploy.nova_blueprints import blueprint_name_suffix
from davdeploy.spend_limits import deploy_role_arn

_LOG = logging.getLogger("davdeploy.app_settings")
_ROLE_UPDATE_CODES = frozenset({"AccessDenied", "AccessDeniedException"})


class AppSettingsRoleUpdateRequired(PermissionError):
    """The connection's deploy role stack predates application secrets."""

    def __init__(self, role_update: dict[str, Any] | None) -> None:
        super().__init__("the connection's deploy role stack needs its latest update to store secrets")
        self.role_update = role_update


class AppSettingsMixin:
    """Mixed into ProductService, which supplies db, audit, secrets and project lookups."""

    db: Any
    connection_secrets: Any

    # --- reading -------------------------------------------------------------------

    def app_settings_detail(self, principal: Any, project_id: str) -> dict[str, Any]:
        project = self._project(principal, project_id)  # type: ignore[attr-defined]
        payload = self._app_settings_payload(project.id, self.db.get(ProjectAppSettings, project.id))
        # The one stack update that lets DavDeploy store secrets, shown when a save
        # is refused with role_update_required.
        try:
            connection = self._app_secret_target(principal, project)[0]
        except AppSettingsError:
            connection = None
        payload["role_update"] = self._deploy_role_update(connection) if connection is not None else None  # type: ignore[attr-defined]
        return payload

    # --- variables -----------------------------------------------------------------

    def set_app_variables(self, principal: Any, project_id: str, variables: object) -> dict[str, Any]:
        self._require_workspace_admin(principal)  # type: ignore[attr-defined]
        project = self._project(principal, project_id)  # type: ignore[attr-defined]
        values = validate_variables(variables)
        settings = self._app_settings_row(project, principal)
        clash = sorted(set(values) & {item["name"] for item in settings.secrets or ()})
        if clash:
            raise AppSettingsError(f"{clash[0]} is already a secret; remove the secret first")
        settings.variables = values
        settings.updated_by_subject = principal.subject
        self.audit(  # type: ignore[attr-defined]
            principal, "project.app_variables_set", "project", project.id,
            {"variable_names": sorted(values)},
        )
        self.db.commit()
        return self._app_settings_payload(project.id, settings)

    def set_app_health_path(self, principal: Any, project_id: str, health_path: object) -> dict[str, Any]:
        """The path the load balancer's health check requests, or None for the image's own."""
        self._require_workspace_admin(principal)  # type: ignore[attr-defined]
        project = self._project(principal, project_id)  # type: ignore[attr-defined]
        value = None if health_path in (None, "") else validate_health_path(health_path)
        settings = self._app_settings_row(project, principal)
        settings.health_path = value
        settings.updated_by_subject = principal.subject
        self.audit(  # type: ignore[attr-defined]
            principal, "project.app_health_path_set", "project", project.id, {"health_path": value},
        )
        self.db.commit()
        return self._app_settings_payload(project.id, settings)

    # --- secrets -------------------------------------------------------------------

    def put_app_secret(self, principal: Any, project_id: str, name: object, value: object) -> dict[str, Any]:
        """Store one secret in the customer's Secrets Manager; DavDeploy keeps its reference only."""
        self._require_workspace_admin(principal)  # type: ignore[attr-defined]
        project = self._project(principal, project_id)  # type: ignore[attr-defined]
        name = validate_name(name)
        value = validate_secret_value(value)
        settings = self._app_settings_row(project, principal)
        if name in (settings.variables or {}):
            raise AppSettingsError(f"{name} is already a plain variable; remove it first")
        existing = [item for item in settings.secrets or () if item.get("name") != name]
        if len(existing) >= MAX_SECRETS:
            raise AppSettingsError(f"a project has at most {MAX_SECRETS} secrets")
        connection, account_id, region, workload = self._app_secret_target(principal, project)
        client = self._secrets_client(connection, account_id, region, workload)
        secret_id = secret_name(workload, name)
        try:
            try:
                result = client.put_secret_value(SecretId=secret_id, SecretString=value)
            except ClientError as error:
                if error.response.get("Error", {}).get("Code") != "ResourceNotFoundException":
                    raise
                result = client.create_secret(
                    Name=secret_id,
                    SecretString=value,
                    Description="Application secret set in DavDeploy; the workload reads it when it starts.",
                    Tags=[
                        {"Key": "ManagedBy", "Value": "davdeploy"},
                        {"Key": "DavDeployWorkload", "Value": workload},
                    ],
                )
        except ClientError as error:
            code = str(error.response.get("Error", {}).get("Code", ""))
            if code in _ROLE_UPDATE_CODES:
                raise AppSettingsRoleUpdateRequired(self._deploy_role_update(connection)) from None  # type: ignore[attr-defined]
            raise AppSettingsError(f"AWS refused to store the secret ({code or 'error'})") from None
        except BotoCoreError:
            raise AppSettingsError("AWS could not be reached to store the secret") from None
        reference = {
            "name": name,
            "secret_arn": result["ARN"],
            "version_id": result.get("VersionId"),
            "account_id": account_id,
            "region": region,
            "connection_id": connection.id,
            "updated_at": datetime.now(UTC).isoformat(),
        }
        AppSecretReference(name, reference["secret_arn"])  # the ARN is the one this name owns
        settings.secrets = sorted([*existing, reference], key=lambda item: item["name"])
        settings.updated_by_subject = principal.subject
        self.audit(  # type: ignore[attr-defined]
            principal, "project.app_secret_set", "project", project.id,
            {"secret_name": name, "secret_arn": reference["secret_arn"]},
        )
        self.db.commit()
        return self._app_settings_payload(project.id, settings)

    def delete_app_secret(self, principal: Any, project_id: str, name: object) -> dict[str, Any]:
        """Forget the secret and delete it from the customer's account; the next plan drops it."""
        self._require_workspace_admin(principal)  # type: ignore[attr-defined]
        project = self._project(principal, project_id)  # type: ignore[attr-defined]
        name = validate_name(name)
        settings = self.db.get(ProjectAppSettings, project.id)
        entry = next((item for item in (settings.secrets if settings else ()) or () if item.get("name") == name), None)
        if settings is None or entry is None:
            raise KeyError("secret not found")
        connection = self.db.get(CloudConnection, entry.get("connection_id"))
        if connection is not None and connection.organization_id == project.organization_id:
            workload = entry["secret_arn"].split(":secret:", 1)[1].split("/", 1)[0]
            try:
                client = self._secrets_client(connection, entry["account_id"], entry["region"], workload)
                client.delete_secret(SecretId=entry["secret_arn"], ForceDeleteWithoutRecovery=True)
            except ClientError as error:
                if error.response.get("Error", {}).get("Code") != "ResourceNotFoundException":
                    raise AppSettingsError("AWS refused to delete the secret; try again") from None
            except BotoCoreError:
                raise AppSettingsError("AWS could not be reached to delete the secret") from None
        settings.secrets = [item for item in settings.secrets if item.get("name") != name]
        settings.updated_by_subject = principal.subject
        self.audit(  # type: ignore[attr-defined]
            principal, "project.app_secret_deleted", "project", project.id, {"secret_name": name},
        )
        self.db.commit()
        return self._app_settings_payload(project.id, settings)

    # --- plans ---------------------------------------------------------------------

    def _bind_app_settings(self, project_id: str, target: dict[str, Any], organization_id: str,
                           request_document: dict[str, Any]) -> None:
        """Bind the settings as they are now into a plan request (nothing when there are none)."""
        settings = self.db.get(ProjectAppSettings, project_id)
        if settings is None:
            return
        binding = AppSettingsBinding(
            tuple(sorted((settings.variables or {}).items())),
            tuple(AppSecretReference(item["name"], item["secret_arn"]) for item in settings.secrets or ()),
            settings.health_path,
        )
        if binding.empty:
            return
        try:
            binding.check_target(
                str(target.get("account_id") or ""), str(target.get("region") or ""),
                "davdeploy-" + blueprint_name_suffix(
                    str(target.get("account_id") or ""), str(target.get("region") or ""), organization_id,
                    project_id, target.get("environment_id"),
                ),
            )
        except AppSettingsError:
            # A teardown never waits on settings: it removes what was applied.
            if request_document.get("plan_mode") == "destroy":
                return
            raise
        request_document["app_settings"] = binding.document()

    # --- helpers -------------------------------------------------------------------

    def _app_settings_row(self, project: Any, principal: Any) -> ProjectAppSettings:
        settings = self.db.get(ProjectAppSettings, project.id)
        if settings is None:
            settings = ProjectAppSettings(
                project_id=project.id, organization_id=project.organization_id,
                variables={}, secrets=[], updated_by_subject=principal.subject,
            )
            self.db.add(settings)
        return settings

    def _app_secret_target(self, principal: Any, project: Any) -> tuple[CloudConnection, str, str, str]:
        """The project's newest plan target: its connection, account, region and workload name."""
        revisions = self.db.scalars(
            select(InfrastructurePlanRevision)
            .join(InfrastructurePlan, InfrastructurePlan.id == InfrastructurePlanRevision.infrastructure_plan_id)
            .where(
                InfrastructurePlan.project_id == project.id,
                InfrastructurePlan.organization_id == principal.organization_id,
            )
            .order_by(InfrastructurePlanRevision.created_at.desc())
        ).all()
        for revision in revisions:
            target = (revision.content or {}).get("target") or {}
            connection_id, account_id, region = (
                target.get("connection_id"), str(target.get("account_id") or ""), str(target.get("region") or ""))
            if not connection_id or not account_id or not region:
                continue
            connection = self.db.get(CloudConnection, connection_id)
            if connection is None or connection.organization_id != principal.organization_id:
                continue
            if not connection.external_id_secret_ref:
                break
            workload = "davdeploy-" + blueprint_name_suffix(
                account_id, region, principal.organization_id, project.id, target.get("environment_id"))
            return connection, account_id, region, workload
        raise AppSettingsError("choose the project's AWS account and region in a plan before adding secrets")

    def _secrets_client(self, connection: CloudConnection, account_id: str, region: str, workload: str) -> Any:
        """A Secrets Manager client from the deploy role, narrowed to this workload's application secrets."""
        factory = getattr(self, "secrets_client_factory", None)
        if factory is not None:
            return factory(connection, account_id, region, workload)
        external_id = self.connection_secrets.get_external_id(connection.external_id_secret_ref)
        assumed = boto3.client("sts").assume_role(
            RoleArn=deploy_role_arn(account_id, connection.id),
            RoleSessionName=f"{SECRETS_SESSION_PREFIX}{connection.id[:8]}",
            ExternalId=external_id,
            DurationSeconds=900,
            Policy=json.dumps(secrets_session_policy(account_id, region, workload), separators=(",", ":")),
        )["Credentials"]
        return boto3.Session(
            aws_access_key_id=assumed["AccessKeyId"],
            aws_secret_access_key=assumed["SecretAccessKey"],
            aws_session_token=assumed["SessionToken"],
        ).client("secretsmanager", region_name=region)

    @staticmethod
    def _app_settings_payload(project_id: str, settings: ProjectAppSettings | None) -> dict[str, Any]:
        return {
            "project_id": project_id,
            "variables": dict(sorted((settings.variables or {}).items())) if settings else {},
            "health_path": settings.health_path if settings else None,
            "secrets": [
                {key: item.get(key) for key in ("name", "secret_arn", "version_id", "account_id", "region", "updated_at")}
                for item in (settings.secrets or () if settings else ())
            ],
            "secret_values_stored_by_davdeploy": False,
            "how_workloads_read_secrets": {
                "containers": "ECS sets each secret as an environment variable of the same name.",
                "virtual_machines": "The boot script reads each secret and sets it as an environment variable.",
                "kubernetes": "The deploy step copies each secret into a Kubernetes Secret set as an environment variable.",
                "serverless": "Lambda gets NAME_SECRET_ARN; read the value with the AWS SDK.",
            },
        }
