"""Fixed CodeBuild entrypoint for exact approved Nova saved-plan apply."""

from __future__ import annotations

import base64
import dataclasses
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import boto3
from botocore.credentials import Credentials
from botocore.exceptions import BotoCoreError, ClientError

from davdeploy.generated_terraform_plan import (
    PINNED_TERRAFORM_VERSION,
)
from davdeploy.nova_apply_access import (
    NOVA_APPLY_HEALTH_POLICY_VERSION,
    NovaApplyAccessPolicyError,
    blueprint_health_session_policy,
)
from davdeploy.nova_apply_clients import (
    NovaApplyApiError,
    NovaApplyRoleCredentials,
    request_nova_apply_credentials,
    request_nova_apply_input,
)
from davdeploy.nova_apply_contract import (
    NovaApplyContractError,
    NovaApplyRequest,
    destroy_only_manifest,
    validate_nova_apply_request,
)
from davdeploy.nova_apply_workspace import (
    NovaApplyWorkspaceError,
    prepare_nova_apply_workspace,
)
from davdeploy.nova_health_probes import (
    NovaHealthProbeError,
    ProbeResult,
    blueprint_api_id,
    blueprint_endpoint,
    container_endpoint,
    health_document,
    public_content_sender,
    public_sender,
    run_blueprint_health,
    run_container_health,
    run_site_health,
    sigv4_sender,
    site_endpoint,
)
from davdeploy.nova_teardown import (
    BlueprintResources,
    NovaTeardownError,
    blueprint_resources,
    prepare_blueprint_teardown,
    verify_blueprint_teardown,
)
from davdeploy.nova_terraform_state_client import (
    TerraformHTTPBackend,
    TerraformStateBootstrapError,
    request_terraform_http_backend,
)
from davdeploy.teardown_sweep import merge_sweep, sweep_unrecorded, unrecorded_candidates

RUN_ID_ENV = "DAVDEPLOY_NOVA_APPLY_RUN_ID"
MAX_RESULT_BYTES = 64 * 1024
# An Aurora writer and cluster take well over ten minutes to delete (and close
# to that to create); the brokered customer and state credentials last an hour,
# so this bound leaves room for init before it and the gate after it.
APPLY_TIMEOUT_SECONDS = 2700


class NovaApplyBuildError(RuntimeError):
    """The fixed apply pipeline failed closed or needs outcome reconciliation."""

    def __init__(
        self, message: str, *, outcome_uncertain: bool = False, diagnostics: tuple[str, ...] = ()
    ):
        super().__init__(message)
        self.outcome_uncertain = outcome_uncertain
        self.diagnostics = diagnostics


_AWS_OPERATION_FAILURE = re.compile(
    r"operation error ([A-Za-z0-9 ]{1,40}): ([A-Za-z0-9]{1,64}), https response error "
    r"StatusCode: (\d{3})(?:.*?api error ([A-Za-z0-9]{1,64}))?"
)
_TERRAFORM_STATE_FAILURES = ("Failed to save state", "Failed to persist state", "Error saving state")
# Terraform's own error heading, up to the first name, colon or quote: "creating ECS Express Gateway Service".
_TERRAFORM_ERROR_PHRASE = re.compile(r"Error: ([A-Za-z][A-Za-z0-9-]*(?: [A-Za-z0-9-]+){0,7})")
# The failing block's address, which DavDeploy's blueprints generate: "with aws_lb.edge,".
_TERRAFORM_ERROR_ADDRESS = re.compile(r"^\W*with ([a-z][a-z0-9_]{1,63}\.[a-z][a-z0-9_]{0,63}(?:\[\d{1,3}\])?),", re.MULTILINE)


def _terraform_error_blocks(output: str) -> list[str]:
    """For errors without an AWS operation: "Terraform <address> <heading>", both fixed vocabulary."""
    found: list[str] = []
    blocks = output.split("Error: ")[1:]
    for block in blocks:
        heading = block.split("\n", 1)[0]
        if _AWS_OPERATION_FAILURE.search(heading) or any(phrase in heading for phrase in _TERRAFORM_STATE_FAILURES):
            continue
        phrase = _TERRAFORM_ERROR_PHRASE.match(f"Error: {heading}")
        address = _TERRAFORM_ERROR_ADDRESS.search("\n".join(block.split("\n")[1:8]))
        if phrase:
            found.append(" ".join(["Terraform", *([address.group(1)] if address else []), phrase.group(1)]))
    return found


def terraform_failure_diagnostics(output: str, *, limit: int = 8) -> tuple[str, ...]:
    """Reduce Terraform output to fixed-vocabulary facts that are safe to log.

    Only AWS service and operation names, HTTP status codes, AWS error codes and
    Terraform's own state-persistence phrases survive: no ARNs, names or messages.
    """
    found: list[str] = []
    for match in _AWS_OPERATION_FAILURE.finditer(output if isinstance(output, str) else ""):
        service, operation, status, code = match.groups()
        found.append(f"{service.strip()} {operation} {status} {code or 'unknown'}")
    found.extend(phrase for phrase in _TERRAFORM_STATE_FAILURES if phrase in (output or ""))
    found.extend(_terraform_error_blocks(output if isinstance(output, str) else ""))
    return tuple(dict.fromkeys(found))[:limit]


def run_nova_apply_build(
    run_id: str,
    *,
    environment: dict[str, str] | None = None,
    s3_client: Any | None = None,
    input_requester: Callable[..., NovaApplyRequest] | None = None,
    state_bootstrapper: Callable[..., TerraformHTTPBackend] | None = None,
    credential_requester: Callable[..., NovaApplyRoleCredentials] | None = None,
    terraform_runner: Callable[..., subprocess.CompletedProcess] | None = None,
    workspace_root: str | Path | None = None,
    command_timeout_seconds: int = APPLY_TIMEOUT_SECONDS,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    health_checker: Callable[..., dict[str, Any]] | None = None,
    teardown: tuple[Callable[..., Any], Callable[..., dict[str, Any]]] | None = None,
    service_events: Callable[..., tuple[str, ...]] | None = None,
) -> dict[str, Any]:
    """Restore the exact approved workspace, apply only its saved plan, then probe health."""
    env = dict(os.environ if environment is None else environment)
    run_id = _canonical_run_id(run_id)
    if env.get(RUN_ID_ENV) != run_id:
        raise NovaApplyBuildError("durable apply ID does not match CodeBuild environment")
    build_id = _required_value(env.get("CODEBUILD_BUILD_ID"), "CodeBuild build ID")
    project_name = _required_project(env.get("DAVDEPLOY_NOVA_APPLY_PROJECT_NAME"))
    build_arn = _required_build_arn(env.get("CODEBUILD_BUILD_ARN"), project_name, build_id)
    if not build_id.startswith(f"{project_name}:"):
        raise NovaApplyBuildError("CodeBuild build ID does not match the fixed project")
    bucket = _required_bucket(env.get("DAVDEPLOY_NOVA_APPLY_ARTIFACT_BUCKET"))
    owner = _required_account(env.get("DAVDEPLOY_NOVA_APPLY_BUCKET_OWNER"))
    kms_key = _required_kms_key(env.get("DAVDEPLOY_NOVA_APPLY_KMS_KEY_ARN"))
    input_url = _required_api_url(env.get("DAVDEPLOY_NOVA_APPLY_INPUT_URL"), "/api/v1/nova-apply/input")
    credential_url = _required_api_url(
        env.get("DAVDEPLOY_NOVA_APPLY_CREDENTIAL_BROKER_URL"),
        "/api/v1/nova-apply/credentials",
    )
    region = env.get("AWS_DEFAULT_REGION") or env.get("AWS_REGION")
    if not isinstance(region, str) or not re.fullmatch(r"[a-z]{2}(?:-[a-z0-9]+)+-\d", region):
        raise NovaApplyBuildError("trusted CodeBuild region is invalid")
    if command_timeout_seconds < 60 or command_timeout_seconds > APPLY_TIMEOUT_SECONDS:
        raise NovaApplyBuildError("Terraform apply timeout is outside the fixed bound")
    if any(key.startswith("AWS_ENDPOINT_URL") for key in env):
        raise NovaApplyBuildError("custom AWS endpoints are not allowed for exact apply")
    if env.get("DAVDEPLOY_TERRAFORM_STATE_ENABLED", "false").lower() != "true":
        raise NovaApplyBuildError("tenant-scoped Terraform state is not enabled")
    bootstrap_url = _required_api_url(
        env.get("DAVDEPLOY_TERRAFORM_STATE_BOOTSTRAP_URL"),
        "/api/v1/terraform-state/credentials",
    )
    state_api_url = env.get("DAVDEPLOY_TERRAFORM_STATE_API_URL", "").strip()
    if not _valid_https_origin(state_api_url):
        raise NovaApplyBuildError("trusted Terraform state API is not configured")

    # Capture CodeBuild credentials and create the artifact client before the
    # customer role credentials are requested. Artifact reads use only the
    # current build's staged prefix.
    base_credentials = boto3.Session().get_credentials()
    if base_credentials is None:
        raise NovaApplyBuildError("CodeBuild service-role credentials are unavailable")
    s3 = s3_client or boto3.client("s3", region_name=region)
    request = _fetch_apply_input(
        input_requester or request_nova_apply_input,
        input_url=input_url,
        run_id=run_id,
        codebuild_project=project_name,
        codebuild_build_arn=build_arn,
        artifact_bucket=bucket,
        credentials=base_credentials,
    )
    _revalidate_request(request, run_id, project_name, build_arn, bucket, clock())

    root = Path(workspace_root) if workspace_root else Path(tempfile.gettempdir())
    workspace_path = root / f"davdeploy-nova-apply-{run_id}"
    try:
        prepared = prepare_nova_apply_workspace(
            request,
            s3_client=s3,
            expected_bucket_owner=owner,
            expected_kms_key_arn=kms_key,
            workspace_root=workspace_path,
            expected_terraform_version=PINNED_TERRAFORM_VERSION,
            # A teardown never pushes or publishes, so it never needs a packaged archive.
            restore_packaged_archives=not _destroy_only(request.manifest),
        )
    except (NovaApplyWorkspaceError, OSError, TypeError, ValueError):
        raise NovaApplyBuildError("exact approved plan workspace could not be restored") from None

    try:
        _revalidate_request(request, run_id, project_name, build_arn, bucket, clock())
        backend = (state_bootstrapper or request_terraform_http_backend)(
            bootstrap_url=bootstrap_url,
            state_api_url=state_api_url,
            durable_run_id=run_id,
            region=request.region,
            credentials=base_credentials,
        )
    except (
        NovaApplyBuildError,
        TerraformStateBootstrapError,
        BotoCoreError,
        ClientError,
        OSError,
        TypeError,
        ValueError,
    ):
        raise NovaApplyBuildError("tenant-scoped Terraform state authorization failed") from None
    expected_state = request.manifest.get("remote_state")
    if (
        not isinstance(expected_state, dict)
        or backend.state_id != expected_state.get("state_id")
        or backend.scope_sha256 != expected_state.get("scope_sha256")
    ):
        raise NovaApplyBuildError("state service returned a different tenant state")

    terraform_binary = _trusted_terraform_binary()
    runner = terraform_runner or _run_terraform
    init_environment = _terraform_environment(env, backend, credentials=None, region=request.region)
    try:
        version_result = runner(
            terraform_binary,
            ["version", "-json"],
            cwd=prepared.root,
            env=init_environment,
            timeout=60,
        )
        if (
            version_result.returncode != 0
            or _terraform_version(version_result.stdout) != PINNED_TERRAFORM_VERSION
        ):
            raise NovaApplyBuildError("Terraform CLI does not match the approved toolchain")
        init_result = runner(
            terraform_binary,
            ["init", "-reconfigure", "-input=false", "-lockfile=readonly", "-no-color"],
            cwd=prepared.root,
            env=init_environment,
            timeout=min(command_timeout_seconds, 300),
        )
    except NovaApplyBuildError:
        raise
    except (OSError, subprocess.TimeoutExpired, TypeError, ValueError):
        raise NovaApplyBuildError("Terraform backend initialization failed") from None
    if init_result.returncode != 0:
        raise NovaApplyBuildError("Terraform backend initialization failed")

    _revalidate_request(request, run_id, project_name, build_arn, bucket, clock())
    credential_fetch = credential_requester or request_nova_apply_credentials
    apply_access = request.manifest.get("customer_apply_access")
    if not isinstance(apply_access, dict):
        raise NovaApplyBuildError("approved-plan apply permission scope is unavailable")
    try:
        customer_credentials = credential_fetch(
            broker_url=credential_url,
            run_id=run_id,
            expected_account_id=request.target_account_id,
            expected_region=request.region,
            expected_policy_version=apply_access.get("version"),
            expected_policy_sha256=apply_access.get("session_policy_sha256"),
            credentials=base_credentials,
        )
        if (
            customer_credentials.policy_version != apply_access.get("version")
            or customer_credentials.policy_sha256
            != apply_access.get("session_policy_sha256")
        ):
            raise NovaApplyBuildError("credential broker apply permission scope did not match")
        _verify_customer_identity(customer_credentials, request, run_id)
        _require_execution_credentials_lifetime(
            customer_credentials.expires_at,
            backend.expires_at,
            now=clock(),
            apply_timeout_seconds=command_timeout_seconds,
        )
    except NovaApplyBuildError:
        raise
    except NovaApplyApiError as error:
        # NovaApplyApiError carries only fixed text plus the API's status and refusal reason.
        raise NovaApplyBuildError(
            f"approved customer execution role could not be verified ({error})"
        ) from None
    except (BotoCoreError, ClientError, OSError, TypeError, ValueError, AttributeError):
        raise NovaApplyBuildError("approved customer execution role could not be verified") from None

    apply_environment = _terraform_environment(
        env,
        backend,
        credentials=customer_credentials.boto3_credentials(),
        region=request.region,
    )
    gate_kwargs = {
        "root": prepared.root,
        "runner": runner,
        "terraform_binary": terraform_binary,
        "env": apply_environment,
        "credentials": customer_credentials,
        "timeout": command_timeout_seconds,
    }
    prepare_teardown, verify_teardown = teardown or (_prepare_blueprint_teardown, _verify_blueprint_teardown)
    # Gate 6: a destroy-only plan first clears what Terraform cannot (deletion
    # protection, object versions) and records what must be gone afterwards.
    teardown_scope = prepare_teardown(request, **gate_kwargs) if _destroy_only(request.manifest) else None
    apply_timeout_seconds = _apply_bound(
        request, teardown_scope, customer_credentials.expires_at, backend.expires_at,
        now=clock(), bound=command_timeout_seconds,
    )
    started_at = clock().astimezone(UTC)
    try:
        result = runner(
            terraform_binary,
            ["apply", "-input=false", "-no-color", str(prepared.saved_plan_path)],
            cwd=prepared.root,
            env=apply_environment,
            timeout=apply_timeout_seconds,
        )
    except (OSError, subprocess.TimeoutExpired, TypeError, ValueError):
        raise NovaApplyBuildError(
            "saved-plan apply outcome requires reconciliation", outcome_uncertain=True
        ) from None
    finished_at = clock().astimezone(UTC)
    if result.returncode != 0:
        diagnostics = _apply_failure_diagnostics(result, request, customer_credentials,
                                                 service_events or _service_event_diagnostics)
        _record_failure(s3, request, build_arn, diagnostics, bucket=bucket, owner=owner, kms_key=kms_key)
        raise NovaApplyBuildError(
            "saved-plan apply outcome requires reconciliation",
            outcome_uncertain=True,
            diagnostics=diagnostics,
        )

    # Gate 5 (apply) or gate 6 (destroy): a failed check is a recorded outcome,
    # never a reason to hide what was applied.
    def health_credentials(api_id: str) -> NovaApplyRoleCredentials:
        # Gate 5 probes sign with a separate broker session bound to this one API.
        _, policy_sha256 = blueprint_health_session_policy(
            apply_access.get("session_policy"), account_id=request.target_account_id, api_id=api_id
        )
        issued = credential_fetch(
            broker_url=credential_url,
            run_id=run_id,
            expected_account_id=request.target_account_id,
            expected_region=request.region,
            expected_policy_version=NOVA_APPLY_HEALTH_POLICY_VERSION,
            expected_policy_sha256=policy_sha256,
            credentials=base_credentials,
            health_api_id=api_id,
        )
        _verify_customer_identity(issued, request, run_id, session_prefix="davdeploy-nova-health")
        return issued

    outcome_name, outcome, execution_status = _post_apply_outcome(
        request, teardown_scope, verify_teardown, health_checker or _blueprint_health_gate, gate_kwargs,
        health_credentials,
    )
    result_document = _result_document(
        request,
        project_name=project_name,
        build_arn=build_arn,
        execution_status=execution_status,
        outcome=(outcome_name, outcome),
        started_at=started_at,
        finished_at=finished_at,
        terraform_version=prepared.terraform_version,
        provider_version=prepared.aws_provider_version,
    )
    _put_result(
        s3,
        result_document,
        bucket=bucket,
        key=_result_key(build_arn),
        expected_bucket_owner=owner,
        kms_key_arn=kms_key,
    )
    return result_document


def _revalidate_request(
    request: NovaApplyRequest,
    run_id: str,
    project_name: str,
    build_arn: str,
    bucket: str,
    now: datetime,
) -> None:
    try:
        validate_nova_apply_request(
            request.model_dump(mode="json"),
            expected_run_id=run_id,
            expected_codebuild_project=project_name,
            expected_codebuild_build_arn=build_arn,
            expected_artifact_bucket=bucket,
            now=now,
            require_staged_artifacts=True,
        )
    except NovaApplyContractError:
        raise NovaApplyBuildError("apply authorization expired or changed") from None


def _verify_customer_identity(
    credentials: NovaApplyRoleCredentials,
    request: NovaApplyRequest,
    run_id: str,
    *,
    session_prefix: str = "davdeploy-nova-apply",
) -> None:
    role_name = credentials.role_arn.rsplit("/", 1)[-1]
    expected_session = f"{session_prefix}-{run_id}"
    session = boto3.Session(
        aws_access_key_id=credentials.access_key_id,
        aws_secret_access_key=credentials.secret_access_key,
        aws_session_token=credentials.session_token,
        region_name=request.region,
    )
    identity = session.client("sts").get_caller_identity()
    expected_arn = (
        f"arn:aws:sts::{request.target_account_id}:assumed-role/"
        f"{role_name}/{expected_session}"
    )
    if (
        credentials.account_id != request.target_account_id
        or not role_name.startswith("davdeployNovaApply-")
        or not isinstance(identity, dict)
        or identity.get("Account") != request.target_account_id
        or identity.get("Arn") != expected_arn
    ):
        raise NovaApplyBuildError("customer execution role identity does not match the approved target")


# A teardown whose database is already deleted still removes its network and service.
MIN_APPLY_AFTER_DISCARD_SECONDS = 900


def _apply_bound(
    request: NovaApplyRequest, teardown_scope: Any, customer_expires_at: datetime, state_expires_at: datetime,
    *, now: datetime, bound: int,
) -> int:
    """Deleting the database used part of the session; what is left no longer waits on Aurora."""
    if teardown_scope is None or request.database_final_snapshot != "DISCARD":
        return bound
    return _remaining_apply_seconds(customer_expires_at, state_expires_at, now=now, bound=bound)


def _remaining_apply_seconds(
    customer_expires_at: datetime, state_expires_at: datetime, *, now: datetime, bound: int,
) -> int:
    """The apply bound once the database is gone: what both credentials still cover, less 30 s."""
    try:
        left = min(customer_expires_at, state_expires_at) - now.astimezone(UTC)
        seconds = min(bound, int(left.total_seconds()) - 30)
    except (TypeError, ValueError, AttributeError, OverflowError):
        seconds = 0
    if seconds < MIN_APPLY_AFTER_DISCARD_SECONDS:
        raise NovaApplyBuildError(
            "the database was deleted, but too little time is left to finish this teardown; plan it again"
        )
    return seconds


def _require_execution_credentials_lifetime(
    customer_expires_at: datetime,
    state_expires_at: datetime,
    *,
    now: datetime,
    apply_timeout_seconds: int,
) -> None:
    """Do not start a mutation unless both credentials cover its full bound."""
    try:
        cutoff = now.astimezone(UTC) + timedelta(seconds=apply_timeout_seconds + 30)
        if (
            customer_expires_at.tzinfo is None
            or state_expires_at.tzinfo is None
            or customer_expires_at.astimezone(UTC) < cutoff
            or state_expires_at.astimezone(UTC) < cutoff
        ):
            raise ValueError
    except (AttributeError, OverflowError, TypeError, ValueError):
        raise NovaApplyBuildError(
            "apply credentials do not remain valid for the bounded execution window"
        ) from None


def _terraform_environment(
    source: dict[str, str],
    backend: TerraformHTTPBackend,
    *,
    credentials: dict[str, str] | None,
    region: str,
) -> dict[str, str]:
    env = dict(source)
    for key in tuple(env):
        if key.startswith("TF_CLI_ARGS") or key in {
            "TF_CLI_CONFIG_FILE",
            "TF_WORKSPACE",
            "AWS_PROFILE",
            "AWS_SHARED_CREDENTIALS_FILE",
            "AWS_CONFIG_FILE",
            "AWS_ROLE_ARN",
            "AWS_WEB_IDENTITY_TOKEN_FILE",
        }:
            env.pop(key, None)
    for key in ("AWS_SHARED_CREDENTIALS_FILE", "AWS_CONFIG_FILE"):
        env[key] = os.devnull
    env.update(backend.environment())
    env["AWS_REGION"] = region
    env["AWS_DEFAULT_REGION"] = region
    env["TF_IN_AUTOMATION"] = "1"
    env["TF_INPUT"] = "0"
    env["TF_LOG"] = "OFF"
    if credentials is not None:
        env["AWS_ACCESS_KEY_ID"] = credentials["AccessKeyId"]
        env["AWS_SECRET_ACCESS_KEY"] = credentials["SecretAccessKey"]
        env["AWS_SESSION_TOKEN"] = credentials["SessionToken"]
    return env


def _run_terraform(
    binary: str,
    arguments: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    timeout: int,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        [binary, *arguments],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def _terraform_version(raw: str) -> str | None:
    try:
        version = json.loads(raw).get("terraform_version")
    except (AttributeError, json.JSONDecodeError, TypeError):
        return None
    return version if isinstance(version, str) else None


def _result_document(
    request: NovaApplyRequest,
    *,
    project_name: str,
    build_arn: str,
    execution_status: str,
    started_at: datetime,
    finished_at: datetime,
    terraform_version: str,
    provider_version: str,
    outcome: tuple[str, dict[str, Any]],
) -> dict[str, Any]:
    return {
        "contract": "davdeploy.nova-apply-result.v1",
        "run_id": request.run_id,
        "codebuild_project": project_name,
        "codebuild_build_id": build_arn.rsplit("/", 1)[-1],
        "codebuild_build_arn": build_arn,
        "source_plan_run_id": request.tenant.source_plan_run_id,
        "manifest_sha256": request.manifest_sha256,
        "saved_plan_sha256": request.saved_plan.sha256,
        "execution_workspace_sha256": request.execution_workspace.sha256,
        "state_id": request.manifest["remote_state"]["state_id"],
        "state_scope_sha256": request.manifest["remote_state"]["scope_sha256"],
        "account_id": request.target_account_id,
        "region": request.region,
        "execution_status": execution_status,
        "started_at": started_at.isoformat(),
        "finished_at": finished_at.isoformat(),
        "terraform_version": terraform_version,
        "aws_provider_version": provider_version,
        outcome[0]: outcome[1],
    }


def _post_apply_outcome(
    request: NovaApplyRequest,
    teardown_scope: Any,
    verify_teardown: Callable[..., dict[str, Any]],
    health_checker: Callable[..., dict[str, Any]],
    gate_kwargs: dict[str, Any],
    health_credentials: Callable[[str], NovaApplyRoleCredentials],
) -> tuple[str, dict[str, Any], str]:
    if teardown_scope is not None:
        outcome = verify_teardown(request, teardown_scope, credentials=gate_kwargs["credentials"])
        return "teardown", outcome, outcome["status"]
    outcome = health_checker(request, **gate_kwargs, health_credentials=health_credentials)
    return "health", outcome, "APPLIED_HEALTHY" if outcome["status"] == "HEALTHY" else "APPLIED_UNHEALTHY"


def _destroy_only(manifest: dict[str, Any]) -> bool:
    return destroy_only_manifest(manifest)


def _teardown_suffix(request: NovaApplyRequest) -> str:
    """The tenant suffix bound into the approved session policy (never read from state)."""
    policy = (request.manifest.get("customer_apply_access") or {}).get("session_policy") or {}
    account = request.target_account_id
    patterns = (
        # The data blueprints' bucket, or the container blueprint's ECS service.
        re.compile(rf"arn:aws:s3:::davdeploy-{account}-([a-f0-9]{{20}})\*"),
        re.compile(rf"arn:aws:ecs:[a-z0-9-]+:{account}:service\*/default/davdeploy-([a-f0-9]{{20}})\*"),
        # The container blueprint's tenant-named resources, as one pattern (apply scope v25 on).
        re.compile(rf"arn:aws:\*:[a-z0-9-]+:{account}:\*davdeploy-([a-f0-9]{{20}})\*"),
        # The virtual machine blueprint's image repository.
        re.compile(rf"arn:aws:ecr:[a-z0-9-]+:{account}:repository/davdeploy-([a-f0-9]{{20}})-\*"),
    )
    found = set()
    for statement in policy.get("Statement") or ():
        if not isinstance(statement, dict) or statement.get("Effect") != "Allow":
            continue
        resources = statement.get("Resource")
        for resource in resources if isinstance(resources, list) else [resources]:
            for pattern in patterns:
                match = pattern.fullmatch(resource) if isinstance(resource, str) else None
                if match:
                    found.add(match.group(1))
    if len(found) == 1:
        return found.pop()
    raise NovaApplyBuildError("approved destroy plan has no tenant-scoped apply session")


_CONTAINER_SERVICE_FAILURE = re.compile(r"Terraform aws_ecs_(?:express_gateway_)?service\.[a-z0-9_]+ ")
# ECS's own event text: "(service x) (port 8080) is unhealthy in (target-group ...) due to (reason ...)".
_UNHEALTHY_EVENT = re.compile(r"\(port (\d{1,5})\) is unhealthy in .*?\(reason ([^)]{0,200})\)")
_STATUS_CODES = re.compile(r"codes: \[([0-9, ]{1,40})\]")


def _apply_failure_diagnostics(
    result: subprocess.CompletedProcess, request: NovaApplyRequest, credentials: NovaApplyRoleCredentials,
    service_events: Callable[..., tuple[str, ...]],
) -> tuple[str, ...]:
    diagnostics = terraform_failure_diagnostics(f"{result.stdout or ''}\n{result.stderr or ''}")
    if any(_CONTAINER_SERVICE_FAILURE.match(line) for line in diagnostics):
        # Why the service never became healthy is in its own ECS events, not in Terraform's error.
        diagnostics = (*service_events(request, credentials), *diagnostics)[:8]
    return diagnostics


def _health_path(request: NovaApplyRequest) -> str | None:
    requirements = request.manifest.get("proposal_requirements") or {}
    for assertion in (requirements.get("health_assertions") or []) if isinstance(requirements, dict) else []:
        path = assertion.get("path") if isinstance(assertion, dict) else None
        if isinstance(path, str) and re.fullmatch(r"/[A-Za-z0-9._~/-]{0,127}", path):
            return path
    return None


def service_event_diagnostics(events: list[dict[str, Any]], health_path: str | None) -> tuple[str, ...]:
    """Reduce a failed service's ECS events to fixed-vocabulary facts: no names, ARNs or task IDs.

    "ECS service tasks failed health checks path=/healthz port=8080 codes=404", or that tasks
    failed to start. The path is the plan's own validated health path.
    """
    path = health_path or "unknown"
    for event in events:
        message = str(event.get("message") or "") if isinstance(event, dict) else ""
        unhealthy = _UNHEALTHY_EVENT.search(message)
        if unhealthy:
            port, reason = unhealthy.groups()
            codes = _STATUS_CODES.search(reason)
            result = (f"codes={','.join(code.strip() for code in codes.group(1).split(',') if code.strip())}"
                      if codes else "timeout" if "timed out" in reason.lower() else "unknown")
            return (f"ECS service tasks failed health checks path={path} port={port} {result}",)
    if any("failed container health checks" in str((event or {}).get("message") or "") for event in events):
        return (f"ECS service tasks failed health checks path={path} port=unknown container",)
    if any("unable to consistently start tasks successfully" in str((event or {}).get("message") or "")
           for event in events):
        return ("ECS service tasks failed to start",)
    return ()


def _service_event_diagnostics(request: NovaApplyRequest, credentials: NovaApplyRoleCredentials) -> tuple[str, ...]:
    """Best effort: the failed service's recent events, read with the apply session."""
    try:
        name = f"davdeploy-{_teardown_suffix(request)}"
        response = _customer_session(credentials, request.region).client("ecs").describe_services(
            cluster="default", services=[name])
        services = response.get("services") or []
        events = (services[0].get("events") or [])[:50] if services else []
    except (BotoCoreError, ClientError, NovaApplyBuildError, KeyError, TypeError, ValueError):
        return ()
    return service_event_diagnostics(events, _health_path(request))


def _customer_session(credentials: NovaApplyRoleCredentials, region: str) -> Any:
    session = credentials.boto3_credentials()
    return boto3.Session(
        aws_access_key_id=session["AccessKeyId"],
        aws_secret_access_key=session["SecretAccessKey"],
        aws_session_token=session["SessionToken"],
        region_name=region,
    )


def _prepare_blueprint_teardown(
    request: NovaApplyRequest,
    *,
    root: Path,
    runner: Callable[..., subprocess.CompletedProcess],
    terraform_binary: str,
    env: dict[str, str],
    credentials: NovaApplyRoleCredentials,
    timeout: int,
) -> BlueprintResources:
    try:
        shown = runner(terraform_binary, ["show", "-json", "-no-color"], cwd=root, env=env, timeout=timeout)
        if shown.returncode != 0:
            raise ValueError("terraform show failed")
        state, suffix = json.loads(shown.stdout), _teardown_suffix(request)
        resources = blueprint_resources(state, account_id=request.target_account_id, name_suffix=suffix)
        config = json.loads((root / "main.tf.json").read_text())
        resources = dataclasses.replace(
            resources, unrecorded=unrecorded_candidates(config, state, name_suffix=suffix))
        session = _customer_session(credentials, request.region)
        prepare_blueprint_teardown(
            resources,
            dynamodb=session.client("dynamodb"),
            s3=session.client("s3"),
            expected_bucket_owner=request.target_account_id,
            rds=session.client("rds"),
            discard_final_snapshot=request.database_final_snapshot == "DISCARD",
        )
    except NovaApplyBuildError:
        raise
    except (OSError, subprocess.TimeoutExpired, TypeError, ValueError, NovaTeardownError, BotoCoreError, ClientError):
        raise NovaApplyBuildError("blueprint teardown could not be prepared") from None
    return resources


def _verify_blueprint_teardown(
    request: NovaApplyRequest, resources: BlueprintResources, *, credentials: NovaApplyRoleCredentials
) -> dict[str, Any]:
    session = _customer_session(credentials, request.region)
    teardown = verify_blueprint_teardown(
        resources,
        dynamodb=session.client("dynamodb"),
        s3=session.client("s3"),
        sqs=session.client("sqs"),
        lambda_client=session.client("lambda"),
        iam=session.client("iam"),
        expected_bucket_owner=request.target_account_id,
        rds=session.client("rds"),
        ec2=session.client("ec2"),
        ecs=session.client("ecs"),
        ecr=session.client("ecr"),
        logs=session.client("logs"),
        cloudfront=session.client("cloudfront"),
        elasticache=session.client("elasticache"),
        ssm=session.client("ssm"),
        acm=session.client("acm"),
        eks=session.client("eks"),
        elbv2=session.client("elbv2"),
        cognito=session.client("cognito-idp"),
        discard_final_snapshot=request.database_final_snapshot == "DISCARD",
    )
    # What a stopped apply created but never recorded: the destroy plan cannot see it.
    sweep = sweep_unrecorded(resources.unrecorded, session=session, region=request.region,
                             account_id=request.target_account_id)
    return merge_sweep(teardown, resources.unrecorded, sweep)


def _state_holds(state: dict[str, Any], resource_type: str) -> bool:
    module = (state.get("values") or {}).get("root_module") or {}
    return any(isinstance(item, dict) and item.get("mode") == "managed" and item.get("type") == resource_type
               for item in module.get("resources") or ())


_EDGE_FRONTED_TYPES = frozenset({"aws_instance", "aws_eks_cluster"})


def _state_types(state: dict[str, Any]) -> set[str]:
    module = (state.get("values") or {}).get("root_module") or {}
    return {str(item.get("type")) for item in module.get("resources") or ()
            if isinstance(item, dict) and item.get("mode") == "managed"}


def _container_health_gate(
    request: NovaApplyRequest,
    assertions: list[Any],
    *,
    root: Path,
    runner: Callable[..., subprocess.CompletedProcess],
    terraform_binary: str,
    env: dict[str, str],
    timeout: int,
    send: Any = None,
) -> dict[str, Any]:
    """The container serves the public internet, so its probes need no credentials."""
    try:
        shown = runner(terraform_binary, ["show", "-json", "-no-color"], cwd=root, env=env, timeout=timeout)
        if shown.returncode != 0:
            raise ValueError("terraform show failed")
        state = json.loads(shown.stdout)
        # A virtual machine or a Kubernetes cluster is reached through its CloudFront distribution.
        endpoint = (site_endpoint(state) if _EDGE_FRONTED_TYPES & _state_types(state)
                    else container_endpoint(state, region=request.region))
    except (OSError, subprocess.TimeoutExpired, TypeError, ValueError, NovaHealthProbeError):
        return health_document([ProbeResult("endpoint", "service", False, "ENDPOINT_UNAVAILABLE")])
    return health_document(run_container_health(
        [item for item in assertions if isinstance(item, dict)], endpoint=endpoint, send=send or public_sender(),
    ), endpoint=endpoint)


def _static_site_health_gate(
    request: NovaApplyRequest,
    assertions: list[Any],
    *,
    root: Path,
    runner: Callable[..., subprocess.CompletedProcess],
    terraform_binary: str,
    env: dict[str, str],
    timeout: int,
    fetch: Any = None,
) -> dict[str, Any]:
    """The site is public: CloudFront must serve exactly the approved index page."""
    try:
        shown = runner(terraform_binary, ["show", "-json", "-no-color"], cwd=root, env=env, timeout=timeout)
        if shown.returncode != 0:
            raise ValueError("terraform show failed")
        endpoint = site_endpoint(json.loads(shown.stdout))
    except (OSError, subprocess.TimeoutExpired, TypeError, ValueError, NovaHealthProbeError):
        return health_document([ProbeResult("endpoint", "site", False, "ENDPOINT_UNAVAILABLE")])
    return health_document(run_site_health(
        [item for item in assertions if isinstance(item, dict)], endpoint=endpoint,
        index_sha256=str(request.manifest["static_site"].get("index_sha256")), fetch=fetch or public_content_sender(),
    ), endpoint=endpoint)


def _blueprint_health_gate(
    request: NovaApplyRequest,
    *,
    root: Path,
    runner: Callable[..., subprocess.CompletedProcess],
    terraform_binary: str,
    env: dict[str, str],
    credentials: NovaApplyRoleCredentials,
    timeout: int,
    health_credentials: Callable[[str], NovaApplyRoleCredentials],
) -> dict[str, Any]:
    """Read the applied stage URL from state and run the plan's health assertions.

    ``credentials`` (the apply session) read state; the probes sign with
    ``health_credentials(api_id)``, a session that can invoke only that API.
    """
    requirements = request.manifest.get("proposal_requirements") or {}
    assertions = requirements.get("health_assertions") if isinstance(requirements, dict) else None
    if not isinstance(assertions, list) or not assertions:
        return health_document([ProbeResult("declared", "plan", False, "NO_HEALTH_ASSERTIONS")])
    if request.manifest.get("container_image") is not None:
        return _container_health_gate(request, assertions, root=root, runner=runner,
                                      terraform_binary=terraform_binary, env=env, timeout=timeout)
    if request.manifest.get("static_site") is not None:
        return _static_site_health_gate(request, assertions, root=root, runner=runner,
                                        terraform_binary=terraform_binary, env=env, timeout=timeout)
    try:
        shown = runner(terraform_binary, ["show", "-json", "-no-color"], cwd=root, env=env, timeout=timeout)
        if shown.returncode != 0:
            raise ValueError("terraform show failed")
        endpoint = blueprint_endpoint(json.loads(shown.stdout), region=request.region)
    except (OSError, subprocess.TimeoutExpired, TypeError, ValueError, NovaHealthProbeError):
        return health_document([ProbeResult("endpoint", "stage", False, "ENDPOINT_UNAVAILABLE")])
    del credentials
    try:
        probe_credentials = health_credentials(blueprint_api_id(endpoint))
    except (NovaApplyApiError, NovaApplyBuildError, NovaApplyAccessPolicyError, NovaHealthProbeError,
            BotoCoreError, ClientError, OSError, TypeError, ValueError):
        return health_document([ProbeResult("credentials", "stage", False, "HEALTH_CREDENTIALS_UNAVAILABLE")])
    session = probe_credentials.boto3_credentials()
    signer_credentials = Credentials(
        session["AccessKeyId"], session["SecretAccessKey"], session["SessionToken"]
    )
    results = run_blueprint_health(
        [item for item in assertions if isinstance(item, dict)],
        endpoint=endpoint,
        send=sigv4_sender(signer_credentials, request.region),
        run_id=request.run_id,
    )
    return health_document(results, endpoint=endpoint)


def _put_result(
    s3_client: Any,
    document: dict[str, Any],
    *,
    bucket: str,
    key: str,
    expected_bucket_owner: str,
    kms_key_arn: str,
) -> None:
    raw = json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if len(raw) > MAX_RESULT_BYTES:
        raise NovaApplyBuildError("safe apply result exceeds its size limit", outcome_uncertain=True)
    checksum = hashlib.sha256(raw).digest()
    try:
        response = s3_client.put_object(
            Bucket=bucket,
            Key=key,
            Body=raw,
            ContentType="application/json",
            ServerSideEncryption="aws:kms",
            SSEKMSKeyId=kms_key_arn,
            BucketKeyEnabled=True,
            ChecksumSHA256=base64.b64encode(checksum).decode("ascii"),
            IfNoneMatch="*",
            ExpectedBucketOwner=expected_bucket_owner,
            Metadata={
                "davdeploy-run-id": document["run_id"],
                "davdeploy-build-id": document["codebuild_build_id"],
                "davdeploy-result-sha256": hashlib.sha256(raw).hexdigest(),
            },
        )
    except (BotoCoreError, ClientError, OSError, TypeError, ValueError):
        raise NovaApplyBuildError(
            "apply result could not be stored; outcome requires reconciliation",
            outcome_uncertain=True,
        ) from None
    version_id = response.get("VersionId") if isinstance(response, dict) else None
    if (
        not isinstance(version_id, str)
        or not version_id
        or version_id == "null"
        or response.get("ChecksumSHA256") != base64.b64encode(checksum).decode("ascii")
    ):
        raise NovaApplyBuildError(
            "apply result has no immutable object version; outcome requires reconciliation",
            outcome_uncertain=True,
        )


FAILURE_CONTRACT = "davdeploy.nova-apply-failure.v1"


def _record_failure(
    s3_client: Any, request: NovaApplyRequest, build_arn: str, diagnostics: tuple[str, ...], *,
    bucket: str, owner: str, kms_key: str,
) -> None:
    """Leave the failed apply's fixed-vocabulary diagnostics where the control plane reads results.

    A failed build writes no success result, so its one result object carries
    this failure record instead. Best effort: the build fails either way, and
    with no diagnostics there is nothing to record.
    """
    if not diagnostics:
        return
    document = {
        "contract": FAILURE_CONTRACT,
        "run_id": request.run_id,
        "codebuild_build_id": build_arn.rsplit("/", 1)[-1],
        "diagnostics": list(diagnostics),
    }
    try:
        _put_result(s3_client, document, bucket=bucket, key=_result_key(build_arn),
                    expected_bucket_owner=owner, kms_key_arn=kms_key)
    except NovaApplyBuildError:
        pass


def _result_key(build_arn: str) -> str:
    return f"plans/nova-generated/apply-builds/{build_arn}/result.json"


def _canonical_run_id(value: object) -> str:
    try:
        canonical = str(UUID(value))
    except (AttributeError, TypeError, ValueError):
        raise NovaApplyBuildError("durable apply run ID is invalid") from None
    if canonical != value:
        raise NovaApplyBuildError("durable apply run ID is not canonical")
    return canonical


def _required_value(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise NovaApplyBuildError(f"trusted {label} is invalid")
    return value.strip()


def _required_project(value: object) -> str:
    project = _required_value(value, "CodeBuild project")
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{1,254}", project) is None:
        raise NovaApplyBuildError("fixed CodeBuild project name is invalid")
    return project


def _required_build_arn(value: object, project_name: str, build_id: str) -> str:
    build_arn = _required_value(value, "CodeBuild build ARN")
    expected = re.fullmatch(
        rf"arn:aws(?:-us-gov|-cn)?:codebuild:[a-z0-9-]+:\d{{12}}:build/{re.escape(project_name)}:([A-Za-z0-9-]+)",
        build_arn,
    )
    if expected is None or build_id != f"{project_name}:{expected.group(1)}":
        raise NovaApplyBuildError("CodeBuild build ARN does not match its fixed project")
    return build_arn


def _required_bucket(value: object) -> str:
    bucket = _required_value(value, "Nova artifact bucket")
    if re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket) is None:
        raise NovaApplyBuildError("Nova artifact bucket name is invalid")
    return bucket


def _required_account(value: object) -> str:
    account = _required_value(value, "artifact bucket owner")
    if re.fullmatch(r"\d{12}", account) is None:
        raise NovaApplyBuildError("artifact bucket owner is invalid")
    return account


def _required_kms_key(value: object) -> str:
    key = _required_value(value, "artifact KMS key")
    if re.fullmatch(r"arn:aws:kms:[a-z0-9-]+:\d{12}:key/[a-f0-9-]+", key) is None:
        raise NovaApplyBuildError("artifact KMS key is invalid")
    return key


def _required_api_url(value: object, path: str) -> str:
    url = _required_value(value, "apply API URL")
    try:
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or parsed.path != path
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or parsed.port not in {None, 443}
            or parsed.hostname is None
            or re.fullmatch(
                r"[a-z0-9-]+\.execute-api\.[a-z]{2}(?:-[a-z0-9]+)+-\d\.amazonaws\.com(?:\.cn)?",
                parsed.hostname.lower(),
            ) is None
        ):
            raise ValueError
    except (TypeError, ValueError):
        raise NovaApplyBuildError("trusted apply API URL is invalid") from None
    return url


def _valid_https_origin(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = urlsplit(value)
        return bool(
            parsed.scheme == "https"
            and parsed.hostname
            and parsed.username is None
            and parsed.password is None
            and parsed.path in {"", "/"}
            and not parsed.query
            and not parsed.fragment
            and parsed.port in {None, 443}
        )
    except ValueError:
        return False


def _trusted_terraform_binary() -> str:
    binary = shutil.which("terraform")
    if binary is None:
        raise NovaApplyBuildError("pinned Terraform binary is unavailable")
    return binary


def _fetch_apply_input(input_fetch: Callable[..., Any], **arguments: Any) -> NovaApplyRequest:
    try:
        request = input_fetch(**arguments)
    except NovaApplyApiError as error:
        # NovaApplyApiError carries only fixed text plus the API's status and refusal reason.
        raise NovaApplyBuildError(
            f"exact approved apply input could not be retrieved ({error})"
        ) from None
    except (BotoCoreError, ClientError, OSError, TypeError, ValueError):
        raise NovaApplyBuildError("exact approved apply input could not be retrieved") from None
    if not isinstance(request, NovaApplyRequest):
        raise NovaApplyBuildError("apply input did not produce a validated contract")
    return request


def main() -> int:
    run_id = os.getenv(RUN_ID_ENV, "")
    try:
        run_nova_apply_build(run_id)
    except NovaApplyBuildError as error:
        # Every NovaApplyBuildError message is a fixed string (no paths,
        # credentials or customer data), so the stage is safe to log.
        sys.stderr.write(
            f"DavDeploy exact-plan apply did not complete ({error}); inspect the durable run.\n"
        )
        for line in error.diagnostics:
            sys.stderr.write(f"DavDeploy terraform failure: {line}\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
