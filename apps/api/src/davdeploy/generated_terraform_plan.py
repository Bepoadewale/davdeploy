"""Create isolated Terraform plans for typed Nova proposals using trusted state."""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import os
import re
import stat
import subprocess
import tarfile
import tempfile
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from davdeploy.generated_deployment_contract import (
    GeneratedDeploymentProposal,
    terraform_resource_blocks,
)
from davdeploy.generated_plan_inspection import (
    TerraformPlanInspectionError,
    TerraformPlanSummary,
    inspect_terraform_plan,
)
from davdeploy.generated_plan_ownership import (
    PlanOwnershipError,
    PlanOwnershipScope,
    UntaggedResourceOwnershipRecord,
    inject_trusted_ownership_tags,
)
from davdeploy.generated_plan_policy import (
    GeneratedPlanPolicyResult,
    evaluate_generated_plan_policy,
)
from davdeploy.generated_plan_pricing import (
    AwsPriceListCatalog,
    GeneratedPlanPricingEvidence,
    PlanPricingError,
    TrustedPlanPricingContext,
    evaluate_generated_plan_pricing,
)
from davdeploy.generated_plan_static_site_policy import publishes_static_site
from davdeploy.generated_provider_validation import (
    GeneratedProviderSchemaError,
    provider_schema_provenance,
    validate_generated_proposal,
)
from davdeploy.nova_apply_access import (
    BlueprintApplyScope,
    NovaApplyAccessPolicyError,
    build_nova_apply_access_policy,
    proposal_blueprint_flags,
)
from davdeploy.nova_blueprints import blueprint_name_suffix
from davdeploy.nova_container_image_push import (
    container_image_push_block,
    kubernetes_workload_blocks,
    vm_user_data_block,
)
from davdeploy.nova_static_site_blueprint import PUBLISH_RESOURCE, static_site_publish_block
from davdeploy.nova_terraform_state_client import TerraformHTTPBackend
from davdeploy.plan_adoption import AdoptionConflict
from davdeploy.regions import (
    CERTIFICATE_PROVIDER_ALIAS,
    CERTIFICATE_RESOURCE_TYPES,
    CLOUDFRONT_CERTIFICATE_REGION,
)
from davdeploy.terraform_provider_pins import AWS_PROVIDER_V5, aws_provider_pin_for
from davdeploy.terraform_state import TerraformStateError, terraform_state_scope_digest

PINNED_TERRAFORM_VERSION = "1.14.7"
# The default pin; a proposal may need a newer one (see terraform_provider_pins).
PINNED_AWS_PROVIDER_VERSION = AWS_PROVIDER_V5.version
MAX_EXECUTION_WORKSPACE_BYTES = 512 * 1024 * 1024
MAX_EXECUTION_WORKSPACE_ENTRIES = 10_000
_BUNDLE_EXCLUDED_PROVIDER_DIRECTORY = ".terraform/providers"
LAMBDA_ARTIFACT_FILENAME = "customer-lambda.zip"
MAX_LAMBDA_ARTIFACT_BYTES = 50 * 1024 * 1024


class TerraformPlanExecutionError(RuntimeError):
    """A generated proposal could not safely produce a Terraform saved plan."""


@dataclass(frozen=True)
class LambdaSourceArtifact:
    """Artifact bytes and digest supplied by a trusted, revision-bound build.

    The caller must independently establish the build's source provenance and
    tenant binding; a model response is never sufficient evidence for this type.
    """

    revision_id: str
    source_commit: str
    sha256: str
    content: bytes
    repository: str = ""
    build_run_id: str = ""
    revision_sha256: str = ""


def _stage_lambda_source_artifact(
    workspace: Path,
    proposal: GeneratedDeploymentProposal,
    artifact: LambdaSourceArtifact | None,
) -> str | None:
    functions = [r for r in proposal.resources if r.resource_type == "aws_lambda_function"]
    if not functions:
        if artifact is not None:
            raise TerraformPlanExecutionError("Lambda artifact has no matching proposal function")
        return None
    if (
        not isinstance(artifact, LambdaSourceArtifact)
        or artifact.revision_id != proposal.source_revision
        or not isinstance(artifact.source_commit, str)
        or not re.fullmatch(r"[a-f0-9]{40}", artifact.source_commit)
        or not isinstance(artifact.repository, str)
        or not re.fullmatch(
            r"https://github\.com/[A-Za-z0-9_-][A-Za-z0-9_.-]*/[A-Za-z0-9_-][A-Za-z0-9_.-]*",
            artifact.repository,
        )
        or not isinstance(artifact.build_run_id, str)
        or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", artifact.build_run_id)
        or not isinstance(artifact.revision_sha256, str)
        or not re.fullmatch(r"[a-f0-9]{64}", artifact.revision_sha256)
        or not isinstance(artifact.sha256, str)
        or not re.fullmatch(r"[a-f0-9]{64}", artifact.sha256)
        or not isinstance(artifact.content, bytes)
        or not 0 < len(artifact.content) <= MAX_LAMBDA_ARTIFACT_BYTES
        or hashlib.sha256(artifact.content).hexdigest() != artifact.sha256
    ):
        raise TerraformPlanExecutionError("trusted Lambda source artifact is unavailable or invalid")
    expected_hash = base64.b64encode(bytes.fromhex(artifact.sha256)).decode("ascii")
    if any(
        r.arguments.get("filename") != LAMBDA_ARTIFACT_FILENAME
        or r.arguments.get("source_code_hash") != expected_hash
        for r in functions
    ):
        raise TerraformPlanExecutionError("Lambda proposal does not match the trusted source artifact")
    path = workspace / LAMBDA_ARTIFACT_FILENAME
    GeneratedTerraformPlanRunner._write_private(path, artifact.content)
    if not zipfile.is_zipfile(path):
        raise TerraformPlanExecutionError("trusted Lambda source artifact is not a ZIP file")
    return artifact.sha256


def _certificates_from_cloudfront_region(generated: dict[str, Any], region: str) -> None:
    """Outside us-east-1, ACM certificates come from a second, aliased us-east-1 provider,
    because CloudFront accepts only those. Everything else stays in the plan's region."""
    if region == CLOUDFRONT_CERTIFICATE_REGION:
        return
    blocks = [block for kind in CERTIFICATE_RESOURCE_TYPES
              for block in (generated["resource"].get(kind) or {}).values()]
    if not blocks:
        return
    generated["provider"] = {"aws": [
        {"region": region},
        {"alias": CERTIFICATE_PROVIDER_ALIAS, "region": CLOUDFRONT_CERTIFICATE_REGION},
    ]}
    for block in blocks:
        block["provider"] = f"aws.{CERTIFICATE_PROVIDER_ALIAS}"


@dataclass(frozen=True)
class GeneratedTerraformPlan:
    summary: TerraformPlanSummary
    policy: GeneratedPlanPolicyResult
    target_account_id: str
    region: str
    terraform_version: str
    aws_provider_version: str
    provider_lockfile_sha256: str
    provider_schema_format_version: str
    provider_schema_sha256: str
    proposal_sha256: str
    context_sha256: str
    configuration_sha256: str
    ownership_scope_sha256: str
    ownership_plan_id_sha256: str
    saved_plan_sha256: str
    saved_plan_path: str
    workspace_bundle_sha256: str = "0" * 64
    workspace_bundle_path: str = ""
    untagged_resource_ownership: tuple[UntaggedResourceOwnershipRecord, ...] = ()
    plan_access_policy_version: str = "NOT_APPLICABLE"
    plan_access_policy_sha256: str = "0" * 64
    apply_access_policy_version: str = "UNAVAILABLE"
    apply_access_policy_sha256: str = "0" * 64
    apply_access_policy_document: dict[str, Any] | None = None
    pricing: GeneratedPlanPricingEvidence | None = None
    source_artifact: dict[str, Any] | None = None
    # The exact verified image archive an ECS Express plan pushes at apply.
    container_image: dict[str, Any] | None = None
    # The exact verified site archive a static website plan publishes at apply.
    static_site: dict[str, Any] | None = None


class GeneratedTerraformPlanRunner:
    """Run only fixed Terraform validation and plan commands.

    The runner has no apply or destroy method. It requires an exact pinned CLI
    and provider lockfile, verifies the active AWS account, and writes all
    files into a private workspace. Remote-state configuration can be supplied
    only through a validated, server-issued HTTP backend.
    """

    def __init__(
        self,
        *,
        provider_lockfile: str | Path,
        expected_terraform_version: str,
        expected_aws_provider_version: str,
        terraform_binary: str = "terraform",
        command_timeout_seconds: int = 300,
        identity_provider: Callable[[], str] | None = None,
        pricing_catalog: AwsPriceListCatalog | None = None,
        adoption: Callable[..., list[dict[str, str]]] | None = None,
    ):
        if not re.fullmatch(r"\d+\.\d+\.\d+", expected_terraform_version):
            raise ValueError("expected Terraform version must be an exact semantic version")
        if not re.fullmatch(r"\d+\.\d+\.\d+", expected_aws_provider_version):
            raise ValueError("expected AWS provider version must be an exact semantic version")
        if command_timeout_seconds < 1 or command_timeout_seconds > 1_800:
            raise ValueError("Terraform command timeout must be between 1 and 1800 seconds")
        self.provider_lockfile = Path(provider_lockfile)
        self.expected_terraform_version = expected_terraform_version
        self.expected_aws_provider_version = expected_aws_provider_version
        self.terraform_binary = terraform_binary
        self.command_timeout_seconds = command_timeout_seconds
        self.identity_provider = identity_provider or self._aws_account_id
        self.pricing_catalog = pricing_catalog
        # Looks up planned creates a stopped apply may have left outside the state (plan_adoption).
        self.adoption = adoption

    def plan(
        self,
        proposal: GeneratedDeploymentProposal,
        *,
        expected_account_id: str,
        region: str,
        ownership_scope: PlanOwnershipScope,
        workspace: str | Path,
        trusted_pricing_context: TrustedPlanPricingContext | None = None,
        aws_credentials: dict[str, str] | None = None,
        remote_state: TerraformHTTPBackend | None = None,
        plan_access_policy_version: str = "NOT_APPLICABLE",
        plan_access_policy_sha256: str = "0" * 64,
        lambda_source_artifact: LambdaSourceArtifact | None = None,
        destroy: bool = False,
        container_image_artifact: dict[str, Any] | None = None,
        static_site_artifact: dict[str, Any] | None = None,
    ) -> GeneratedTerraformPlan:
        """Validate and plan; never apply, destroy, or return resource values.

        ``destroy`` saves a plan that removes what the isolated remote state
        records; it needs that state and is still only a plan.
        """
        if not isinstance(ownership_scope, PlanOwnershipScope):
            raise TerraformPlanExecutionError("trusted plan ownership scope is required")
        if not isinstance(trusted_pricing_context, TrustedPlanPricingContext):
            raise TerraformPlanExecutionError("trusted persisted pricing context is required")
        if not re.fullmatch(r"\d{12}", expected_account_id):
            raise TerraformPlanExecutionError("trusted AWS account ID is invalid")
        if not re.fullmatch(r"[a-z]{2}(?:-[a-z0-9]+)+-\d", region):
            raise TerraformPlanExecutionError("trusted AWS region is invalid")
        if proposal.requirements.region != region:
            raise TerraformPlanExecutionError("proposal region does not match trusted region")
        if trusted_pricing_context.region != region:
            raise TerraformPlanExecutionError("pricing region does not match trusted plan region")
        if any(key.startswith("AWS_ENDPOINT_URL") for key in os.environ):
            raise TerraformPlanExecutionError("custom AWS endpoints are not allowed for planning")

        actual_account_id = self.identity_provider()
        if actual_account_id != expected_account_id:
            raise TerraformPlanExecutionError("active AWS identity does not match trusted account")

        expected_remote_state_scope_sha256 = None
        if remote_state is not None:
            try:
                expected_remote_state_scope_sha256 = terraform_state_scope_digest(
                    organization_id=ownership_scope.organization_id,
                    project_id=ownership_scope.project_id,
                    environment_id=ownership_scope.environment_id,
                    target_account_id=expected_account_id,
                    region=region,
                )
            except TerraformStateError as error:
                raise TerraformPlanExecutionError(
                    "trusted remote-state tenant identity is incomplete"
                ) from error
            if remote_state.scope_sha256 != expected_remote_state_scope_sha256:
                raise TerraformPlanExecutionError(
                    "remote-state scope does not match trusted tenant identity"
                )

        pin = aws_provider_pin_for(resource.resource_type for resource in proposal.resources)
        # The runner's own lockfile serves the default pin; a newer pin always
        # uses its checked-in lockfile.
        lockfile_bytes = self._read_lockfile() if pin is AWS_PROVIDER_V5 else self._read_lockfile(pin.lockfile_path)
        expected_provider = self.expected_aws_provider_version if pin is AWS_PROVIDER_V5 else pin.version
        lockfile_version = self._provider_version(lockfile_bytes.decode("utf-8"))
        if lockfile_version != expected_provider:
            raise TerraformPlanExecutionError("AWS provider lockfile version does not match pin")
        lockfile_digest = hashlib.sha256(lockfile_bytes).hexdigest()
        proposal_bytes = json.dumps(
            proposal.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")

        working_root = self._secure_workspace(Path(workspace))
        lambda_artifact_sha256 = _stage_lambda_source_artifact(
            working_root, proposal, lambda_source_artifact
        )
        plan_path = working_root / "saved.tfplan"
        if plan_path.exists() or plan_path.is_symlink():
            raise TerraformPlanExecutionError("saved plan path already exists")

        config = self._trusted_configuration(
            proposal, region, expected_account_id, self.expected_terraform_version,
            provider_constraint=pin.constraint,
        )
        if remote_state is not None:
            config["terraform"]["backend"] = {"http": remote_state.backend_configuration()}
        terraform_environment = self._terraform_environment(
            aws_credentials,
            remote_state.environment() if remote_state is not None else None,
        )
        config_bytes = json.dumps(config, sort_keys=True, separators=(",", ":")).encode("utf-8")
        self._write_private(working_root / "main.tf.json", config_bytes)
        self._write_private(working_root / ".terraform.lock.hcl", lockfile_bytes)

        version_output = self._run(
            ["version", "-json"], working_root, env=terraform_environment
        )
        try:
            installed_version = json.loads(version_output.stdout)["terraform_version"]
        except (json.JSONDecodeError, KeyError, TypeError) as error:
            raise TerraformPlanExecutionError("Terraform did not report a valid version") from error
        if installed_version != self.expected_terraform_version:
            raise TerraformPlanExecutionError("Terraform CLI version does not match trusted pin")

        init_arguments = ["init", "-input=false", "-lockfile=readonly", "-no-color"]
        if remote_state is None:
            init_arguments.insert(1, "-backend=false")
        self._run(init_arguments, working_root, env=terraform_environment)
        schema_output = self._run(
            ["providers", "schema", "-json"], working_root, env=terraform_environment
        )
        try:
            schema = json.loads(schema_output.stdout)
            provider_schema_format, provider_schema_sha256 = provider_schema_provenance(schema)
            validate_generated_proposal(
                proposal,
                schema,
                expected_account_id=expected_account_id,
                region=region,
            )
            untagged_resource_ownership = inject_trusted_ownership_tags(
                config,
                schema,
                ownership_scope,
                remote_state_id=remote_state.state_id if remote_state is not None else None,
                remote_state_scope_sha256=(
                    remote_state.scope_sha256 if remote_state is not None else None
                ),
                expected_remote_state_scope_sha256=expected_remote_state_scope_sha256,
            )
        except (json.JSONDecodeError, GeneratedProviderSchemaError, PlanOwnershipError) as error:
            raise TerraformPlanExecutionError(
                "proposal failed pinned AWS provider schema validation or ownership validation"
            ) from error

        config_bytes = json.dumps(config, sort_keys=True, separators=(",", ":")).encode("utf-8")
        self._rewrite_private(working_root / "main.tf.json", config_bytes)
        config_digest = hashlib.sha256(config_bytes).hexdigest()

        self._run(["validate", "-no-color"], working_root, env=terraform_environment)
        plan_bytes, document, summary = self._plan_and_show(
            plan_path, working_root, terraform_environment, remote_state=remote_state is not None, destroy=destroy,
        )
        if not destroy and self.adoption is not None:
            # A stopped apply may have created resources it never recorded: adopt the
            # ones that are provably this deployment's instead of creating them again.
            creates = {
                item["address"] for item in document.get("resource_changes") or ()
                if isinstance(item, dict) and item.get("mode", "managed") == "managed"
                and isinstance(item.get("address"), str)
                and isinstance(item.get("change"), dict) and item["change"].get("actions") == ["create"]
            }
            try:
                imports = self.adoption(
                    config, creates=creates, aws_credentials=aws_credentials, region=region,
                    account_id=expected_account_id, project_tag=ownership_scope.tags()["DavDeployProject"],
                ) if creates else []
            except AdoptionConflict as error:
                raise TerraformPlanExecutionError(str(error)) from None
            if imports:
                config["import"] = imports
                config_bytes = json.dumps(config, sort_keys=True, separators=(",", ":")).encode("utf-8")
                self._rewrite_private(working_root / "main.tf.json", config_bytes)
                config_digest = hashlib.sha256(config_bytes).hexdigest()
                plan_path.unlink()
                plan_bytes, document, summary = self._plan_and_show(
                    plan_path, working_root, terraform_environment, remote_state=remote_state is not None,
                    destroy=destroy,
                )
        if summary.errored or (not summary.applyable and summary.create_count + summary.update_count + summary.delete_count + summary.replacement_count > 0):
            raise TerraformPlanExecutionError("Terraform produced an errored or non-applyable plan")
        policy = evaluate_generated_plan_policy(
            document,
            proposal,
            expected_account_id=expected_account_id,
            expected_region=region,
            ownership_scope=ownership_scope,
            trusted_configuration=config,
            untagged_resource_ownership=untagged_resource_ownership,
        )
        try:
            apply_access = build_nova_apply_access_policy(
                document, account_id=expected_account_id, region=region,
                blueprint_scope=BlueprintApplyScope(
                    name_suffix=blueprint_name_suffix(
                        expected_account_id, region, ownership_scope.organization_id,
                        ownership_scope.project_id, ownership_scope.environment_id,
                    ),
                    project_tag=ownership_scope.tags()["DavDeployProject"],
                    **proposal_blueprint_flags({item.resource_type for item in proposal.resources}),
                ),
            )
        except NovaApplyAccessPolicyError:
            apply_access = None
        try:
            pricing = evaluate_generated_plan_pricing(
                document,
                trusted_context=trusted_pricing_context,
                proposal_declared_budget_minor=proposal.requirements.monthly_budget_minor,
                proposal_declared_currency=proposal.requirements.currency,
                catalog=self.pricing_catalog,
            )
        except PlanPricingError:
            raise TerraformPlanExecutionError(
                "Terraform plan pricing evidence could not be safely evaluated"
            ) from None
        workspace_bundle_path, workspace_bundle_sha256 = create_execution_workspace_bundle(
            working_root,
            lambda_artifact_sha256=lambda_artifact_sha256,
            credential_values=(
                *(aws_credentials or {}).values(),
                *((remote_state.environment().values()) if remote_state is not None else ()),
            ),
        )

        return GeneratedTerraformPlan(
            summary=summary,
            policy=policy,
            target_account_id=expected_account_id,
            region=region,
            terraform_version=installed_version,
            aws_provider_version=lockfile_version,
            provider_lockfile_sha256=lockfile_digest,
            provider_schema_format_version=provider_schema_format,
            provider_schema_sha256=provider_schema_sha256,
            proposal_sha256=hashlib.sha256(proposal_bytes).hexdigest(),
            context_sha256=proposal.context_digest,
            configuration_sha256=config_digest,
            ownership_scope_sha256=ownership_scope.scope_sha256(),
            ownership_plan_id_sha256=ownership_scope.plan_id_sha256(),
            saved_plan_sha256=hashlib.sha256(plan_bytes).hexdigest(),
            saved_plan_path=str(plan_path),
            workspace_bundle_sha256=workspace_bundle_sha256,
            workspace_bundle_path=str(workspace_bundle_path),
            untagged_resource_ownership=untagged_resource_ownership,
            plan_access_policy_version=plan_access_policy_version,
            plan_access_policy_sha256=plan_access_policy_sha256,
            apply_access_policy_version=(
                apply_access.version if apply_access is not None else "UNAVAILABLE"
            ),
            apply_access_policy_sha256=(
                apply_access.sha256 if apply_access is not None else "0" * 64
            ),
            apply_access_policy_document=(
                apply_access.document if apply_access is not None else None
            ),
            pricing=pricing,
            source_artifact=(
                {
                    "build_run_id": lambda_source_artifact.build_run_id,
                    "repository": lambda_source_artifact.repository,
                    "source_commit": lambda_source_artifact.source_commit,
                    "revision_id": lambda_source_artifact.revision_id,
                    "revision_sha256": lambda_source_artifact.revision_sha256,
                    "artifact_sha256": lambda_source_artifact.sha256,
                    "artifact_size_bytes": len(lambda_source_artifact.content),
                }
                if lambda_source_artifact is not None
                else None
            ),
            container_image=container_image_artifact,
            static_site=static_site_artifact,
        )

    def _plan_and_show(
        self, plan_path: Path, working_root: Path, terraform_environment: dict[str, str], *,
        remote_state: bool, destroy: bool,
    ) -> tuple[bytes, dict[str, Any], Any]:
        self._run(
            _plan_arguments(plan_path, remote_state=remote_state, destroy=destroy),
            working_root,
            allowed_exit_codes=frozenset({0, 2}),
            env=terraform_environment,
        )
        if not plan_path.is_file() or plan_path.is_symlink():
            raise TerraformPlanExecutionError("Terraform did not produce a saved plan")
        os.chmod(plan_path, stat.S_IRUSR | stat.S_IWUSR)
        plan_size = plan_path.stat().st_size
        if plan_size <= 0 or plan_size > 128 * 1024 * 1024:
            raise TerraformPlanExecutionError("saved Terraform plan is empty or exceeds size limit")
        plan_bytes = plan_path.read_bytes()
        with tempfile.TemporaryFile(mode="w+b") as json_output:
            self._run(
                ["show", "-json", str(plan_path)],
                working_root,
                stdout_file=json_output,
                env=terraform_environment,
            )
            json_output.seek(0, os.SEEK_END)
            if json_output.tell() > 32 * 1024 * 1024:
                raise TerraformPlanExecutionError("Terraform JSON plan exceeds size limit")
            json_output.seek(0)
            try:
                document = json.loads(json_output.read())
                summary = inspect_terraform_plan(document)
            except (json.JSONDecodeError, TerraformPlanInspectionError, RecursionError) as error:
                raise TerraformPlanExecutionError("Terraform JSON plan could not be safely inspected") from error
        return plan_bytes, document, summary

    def _run(
        self,
        args: list[str],
        working_root: Path,
        *,
        allowed_exit_codes: frozenset[int] = frozenset({0}),
        stdout_file=None,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess:
        try:
            result = subprocess.run(
                [self.terraform_binary, *args],
                cwd=working_root,
                stdout=stdout_file if stdout_file is not None else subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=stdout_file is None,
                timeout=self.command_timeout_seconds,
                check=False,
                env=env if env is not None else self._terraform_environment(),
            )
        except (OSError, subprocess.TimeoutExpired):
            raise TerraformPlanExecutionError(
                f"Terraform {args[0]} failed to start or exceeded its timeout"
            ) from None
        if result.returncode not in allowed_exit_codes:
            raise TerraformPlanExecutionError(
                f"Terraform {args[0]} failed with exit code {result.returncode}"
            )
        return result

    @staticmethod
    def _trusted_configuration(
        proposal: GeneratedDeploymentProposal,
        region: str,
        expected_account_id: str,
        terraform_version: str,
        *,
        provider_constraint: str = AWS_PROVIDER_V5.constraint,
    ) -> dict[str, Any]:
        generated = {
            "terraform": {
                "required_version": f"= {terraform_version}",
                "required_providers": {
                    "aws": {"source": "hashicorp/aws", "version": provider_constraint}
                },
            },
            "provider": {"aws": {"region": region}},
            "data": {"aws_caller_identity": {"trusted": {}}},
            "resource": terraform_resource_blocks(
                proposal, expected_account_id=expected_account_id, region=region
            ),
        }
        if "terraform_data" in generated["resource"]:
            raise TerraformPlanExecutionError("proposal uses a reserved trusted Terraform resource address")
        _certificates_from_cloudfront_region(generated, region)
        generated["resource"]["terraform_data"] = {}
        # Only the runner talks to a cluster's Kubernetes API, with its own two fixed steps.
        generated["resource"]["terraform_data"].update(kubernetes_workload_blocks(proposal) or {})
        image_push = container_image_push_block(proposal)
        if image_push is not None:
            if "container_image_push" in generated["resource"]["terraform_data"]:
                raise TerraformPlanExecutionError("proposal uses a reserved trusted Terraform resource address")
            push_block, waiters = image_push
            generated["resource"]["terraform_data"]["container_image_push"] = push_block
            for waiter_type, waiter_name in waiters:
                waiter = generated["resource"][waiter_type][waiter_name]
                waiter["depends_on"] = sorted({*waiter.get("depends_on", []), "terraform_data.container_image_push"})
        boot = vm_user_data_block(proposal)
        if boot is not None:
            # Only the runner writes a boot script, and only DavDeploy's fixed one.
            instance_name, user_data = boot
            generated["resource"]["aws_instance"][instance_name]["user_data_base64"] = user_data
        site_publish = static_site_publish_block(proposal) if publishes_static_site(proposal) else None
        if site_publish is not None:
            generated["resource"]["terraform_data"][PUBLISH_RESOURCE] = site_publish
        generated["resource"].setdefault("terraform_data", {})["account_guard"] = {
            "lifecycle": {
                "precondition": {
                    "condition": "${data.aws_caller_identity.trusted.account_id == "
                    + json.dumps(expected_account_id)
                    + "}",
                    "error_message": "Terraform credentials do not match the approved AWS account.",
                }
            }
        }
        return generated

    def _read_lockfile(self, path: Path | None = None) -> bytes:
        path = path or self.provider_lockfile
        if path.is_symlink() or not path.is_file():
            raise TerraformPlanExecutionError("trusted Terraform provider lockfile is unavailable")
        return path.read_bytes()

    def _provider_version(self, lockfile: str) -> str:
        match = re.search(
            r'provider\s+"registry\.terraform\.io/hashicorp/aws"\s*\{(?P<body>[^}]*)\}',
            lockfile,
            flags=re.DOTALL,
        )
        version = re.search(r'^\s*version\s*=\s*"(\d+\.\d+\.\d+)"', match["body"], flags=re.MULTILINE) if match else None
        if version is None:
            raise TerraformPlanExecutionError("AWS provider version is missing from trusted lockfile")
        return version[1]

    @staticmethod
    def _secure_workspace(workspace: Path) -> Path:
        if workspace.is_symlink():
            raise TerraformPlanExecutionError("Terraform workspace cannot be a symbolic link")
        workspace.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not workspace.is_dir() or workspace.is_symlink():
            raise TerraformPlanExecutionError("Terraform workspace is not a private directory")
        if stat.S_IMODE(workspace.stat().st_mode) & 0o077:
            raise TerraformPlanExecutionError("Terraform workspace permissions must be private")
        return workspace.resolve()

    @staticmethod
    def _write_private(path: Path, content: bytes) -> None:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            descriptor = os.open(path, flags, 0o600)
            with os.fdopen(descriptor, "wb") as file:
                file.write(content)
        except FileExistsError as error:
            raise TerraformPlanExecutionError("Terraform workspace already contains generated files") from error

    @staticmethod
    def _rewrite_private(path: Path, content: bytes) -> None:
        flags = os.O_WRONLY | os.O_TRUNC
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            descriptor = os.open(path, flags)
            metadata = os.fstat(descriptor)
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_mode & 0o077:
                os.close(descriptor)
                raise TerraformPlanExecutionError("generated Terraform file is not private")
            with os.fdopen(descriptor, "wb") as file:
                file.write(content)
        except (FileNotFoundError, OSError) as error:
            raise TerraformPlanExecutionError("generated Terraform configuration is unavailable") from error

    @staticmethod
    def _terraform_environment(
        aws_credentials: dict[str, str] | None = None,
        http_credentials: dict[str, str] | None = None,
    ) -> dict[str, str]:
        allowed = {
            "PATH",
            "HOME",
            "TMPDIR",
            "LANG",
            "LC_ALL",
            "AWS_ACCESS_KEY_ID",
            "AWS_SECRET_ACCESS_KEY",
            "AWS_SESSION_TOKEN",
            "AWS_PROFILE",
            "AWS_DEFAULT_PROFILE",
            "AWS_CONFIG_FILE",
            "AWS_SHARED_CREDENTIALS_FILE",
            "AWS_ROLE_ARN",
            "AWS_WEB_IDENTITY_TOKEN_FILE",
        }
        environment = {key: value for key, value in os.environ.items() if key in allowed}
        if aws_credentials is not None:
            access_key = aws_credentials.get("AccessKeyId")
            secret_key = aws_credentials.get("SecretAccessKey")
            session_token = aws_credentials.get("SessionToken")
            if not all(
                isinstance(value, str) and value
                for value in (access_key, secret_key, session_token)
            ):
                raise TerraformPlanExecutionError(
                    "assumed AWS role returned incomplete temporary credentials"
                )
            for key in (
                "AWS_PROFILE",
                "AWS_DEFAULT_PROFILE",
                "AWS_CONFIG_FILE",
                "AWS_SHARED_CREDENTIALS_FILE",
                "AWS_ROLE_ARN",
                "AWS_WEB_IDENTITY_TOKEN_FILE",
            ):
                environment.pop(key, None)
            environment.update(
                {
                    "AWS_ACCESS_KEY_ID": access_key,
                    "AWS_SECRET_ACCESS_KEY": secret_key,
                    "AWS_SESSION_TOKEN": session_token,
                }
            )
        if http_credentials is not None:
            username = http_credentials.get("TF_HTTP_USERNAME")
            password = http_credentials.get("TF_HTTP_PASSWORD")
            if not all(isinstance(value, str) and value for value in (username, password)):
                raise TerraformPlanExecutionError("short-lived Terraform state credentials are invalid")
            environment.update(
                {"TF_HTTP_USERNAME": username, "TF_HTTP_PASSWORD": password}
            )
        return environment

    @staticmethod
    def _aws_account_id() -> str:
        try:
            response = boto3.client("sts").get_caller_identity()
        except (BotoCoreError, ClientError):
            raise TerraformPlanExecutionError(
                "could not verify the active AWS account identity"
            ) from None
        account = response.get("Account")
        if not isinstance(account, str):
            raise TerraformPlanExecutionError("AWS STS returned an invalid account identity")
        return account


def _plan_arguments(plan_path: Path, *, remote_state: bool, destroy: bool) -> list[str]:
    arguments = ["plan", "-input=false", "-no-color", f"-out={plan_path}"]
    if not remote_state:
        if destroy:
            raise TerraformPlanExecutionError("a destroy plan needs the isolated remote state")
        arguments.insert(2, "-lock=false")
    if destroy:
        arguments.append("-destroy")
    return arguments


def verify_saved_plan_artifact(path: str | Path, expected_sha256: str) -> None:
    """Verify a saved plan before any future transfer or use."""
    if not re.fullmatch(r"[a-f0-9]{64}", expected_sha256):
        raise TerraformPlanExecutionError("saved plan digest is invalid")
    plan_path = Path(path)
    if plan_path.is_symlink() or not plan_path.is_file():
        raise TerraformPlanExecutionError("saved plan artifact is unavailable")
    if stat.S_IMODE(plan_path.stat().st_mode) & 0o077:
        raise TerraformPlanExecutionError("saved plan artifact permissions are not private")
    digest = hashlib.sha256()
    with plan_path.open("rb") as plan_file:
        for chunk in iter(lambda: plan_file.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected_sha256:
        raise TerraformPlanExecutionError("saved plan artifact digest does not match")


def _workspace_lambda_entry(
    root: Path, digest: str | None
) -> tuple[list[tuple[Path, str, bool]], int]:
    if digest is None:
        return [], 0
    if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise TerraformPlanExecutionError("Lambda artifact digest is invalid")
    artifact = root / LAMBDA_ARTIFACT_FILENAME
    if artifact.is_symlink() or not artifact.is_file():
        raise TerraformPlanExecutionError("Lambda artifact is unavailable")
    artifact_stat = artifact.stat()
    if stat.S_IMODE(artifact_stat.st_mode) & 0o077:
        raise TerraformPlanExecutionError("Lambda artifact is not private")
    if not 0 < artifact_stat.st_size <= MAX_LAMBDA_ARTIFACT_BYTES:
        raise TerraformPlanExecutionError("Lambda artifact exceeds its size limit")
    if hashlib.sha256(artifact.read_bytes()).hexdigest() != digest:
        raise TerraformPlanExecutionError("Lambda artifact changed before workspace bundling")
    return [(artifact, LAMBDA_ARTIFACT_FILENAME, False)], artifact_stat.st_size


def _validate_lambda_archive_entry(name: str, member: tarfile.TarInfo) -> None:
    if name == LAMBDA_ARTIFACT_FILENAME and not member.isfile():
        raise TerraformPlanExecutionError("Lambda artifact archive entry is invalid")


def _bundle_children(directory: Path, archive_directory: str) -> list[Path]:
    """List one workspace directory for bundling, leaving out provider binaries.

    The pinned AWS provider unpacks to ~707 MB on linux_amd64, over the bundle
    cap. The apply runner reinstalls it with ``init -lockfile=readonly``, which
    verifies the lockfile hashes.
    """
    try:
        children = sorted(directory.iterdir(), key=lambda item: item.name)
    except OSError:
        raise TerraformPlanExecutionError("Terraform initialized workspace is unavailable") from None
    return [
        child for child in children
        if f"{archive_directory}/{child.name}" != _BUNDLE_EXCLUDED_PROVIDER_DIRECTORY
    ]


def create_execution_workspace_bundle(
    workspace: str | Path, *, credential_values: tuple[str, ...] = (),
    lambda_artifact_sha256: str | None = None,
) -> tuple[Path, str]:
    """Archive the exact plan-time configuration and initialized workspace.

    The saved plan stays in its own encrypted artifact. The archive contains
    only its generated configuration, provider lockfile and Terraform's
    initialized `.terraform` directory so a later apply can reuse the original
    working directory without regenerating configuration.
    """
    root = Path(workspace)
    if root.is_symlink() or not root.is_dir():
        raise TerraformPlanExecutionError("Terraform execution workspace is unavailable")
    if stat.S_IMODE(root.stat().st_mode) & 0o077:
        raise TerraformPlanExecutionError("Terraform execution workspace is not private")
    required = ("main.tf.json", ".terraform.lock.hcl", ".terraform")
    if any(not (root / name).exists() or (root / name).is_symlink() for name in required):
        raise TerraformPlanExecutionError("Terraform execution workspace is incomplete")
    saved_plan = root / "saved.tfplan"
    try:
        saved_metadata = saved_plan.lstat()
    except OSError:
        raise TerraformPlanExecutionError("Terraform saved plan is unavailable") from None
    if not stat.S_ISREG(saved_metadata.st_mode) or saved_metadata.st_mode & 0o077:
        raise TerraformPlanExecutionError("Terraform saved plan is not private")
    if (root / ".terraform").is_symlink() or not (root / ".terraform").is_dir():
        raise TerraformPlanExecutionError("Terraform initialized workspace is invalid")
    artifact_entries, artifact_size = _workspace_lambda_entry(root, lambda_artifact_sha256)
    allowed_top_level = {*required, "saved.tfplan", *(entry[1] for entry in artifact_entries)}
    try:
        unexpected = {item.name for item in root.iterdir()} - allowed_top_level
    except OSError:
        raise TerraformPlanExecutionError("Terraform execution workspace is unavailable") from None
    if unexpected:
        raise TerraformPlanExecutionError("Terraform execution workspace has unexpected files")

    entries: list[tuple[Path, str, bool]] = [
        (root / "main.tf.json", "main.tf.json", False),
        (root / ".terraform.lock.hcl", ".terraform.lock.hcl", False),
        *artifact_entries,
    ]
    terraform_dir = root / ".terraform"
    entries.append((terraform_dir, ".terraform", True))
    total_size = artifact_size
    pending = [(terraform_dir, ".terraform")]
    while pending:
        directory, archive_directory = pending.pop()
        for child in _bundle_children(directory, archive_directory):
            if child.name in {".", ".."} or "/" in child.name or "\\" in child.name:
                raise TerraformPlanExecutionError("Terraform workspace path is invalid")
            relative = f"{archive_directory}/{child.name}"
            metadata = child.lstat()
            if stat.S_ISLNK(metadata.st_mode):
                raise TerraformPlanExecutionError("Terraform workspace contains a symbolic link")
            if stat.S_ISDIR(metadata.st_mode):
                entries.append((child, relative, True))
                pending.append((child, relative))
            elif stat.S_ISREG(metadata.st_mode):
                total_size += metadata.st_size
                entries.append((child, relative, False))
            else:
                raise TerraformPlanExecutionError("Terraform workspace contains a special file")
            if len(entries) > MAX_EXECUTION_WORKSPACE_ENTRIES:
                raise TerraformPlanExecutionError("Terraform workspace has too many files")

    for name in ("main.tf.json", ".terraform.lock.hcl"):
        path = root / name
        metadata = path.lstat()
        if not stat.S_ISREG(metadata.st_mode):
            raise TerraformPlanExecutionError("generated Terraform configuration is invalid")
        total_size += metadata.st_size
    if total_size <= 0 or total_size > MAX_EXECUTION_WORKSPACE_BYTES:
        raise TerraformPlanExecutionError("Terraform execution workspace exceeds its size limit")

    entries.sort(key=lambda item: item[1])
    for source, _archive_name, is_directory in entries:
        if not is_directory and source.stat().st_size > 0 and _contains_credential_bytes(
            source, credential_values
        ):
            raise TerraformPlanExecutionError(
                "Terraform execution workspace contains credential data"
            )
    archive_path = root / "execution-workspace.tar.gz"
    if archive_path.exists() or archive_path.is_symlink():
        raise TerraformPlanExecutionError("Terraform workspace bundle path already exists")
    try:
        descriptor = os.open(
            archive_path,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
            0o600,
        )
        with os.fdopen(descriptor, "wb") as raw_output, gzip.GzipFile(
            filename="", fileobj=raw_output, mode="wb", mtime=0
        ) as compressed, tarfile.open(fileobj=compressed, mode="w") as archive:
            for source, archive_name, is_directory in entries:
                current = source.lstat()
                if is_directory:
                    info = tarfile.TarInfo(archive_name.rstrip("/") + "/")
                    info.type = tarfile.DIRTYPE
                    info.mode = 0o700
                    info.size = 0
                else:
                    if not stat.S_ISREG(current.st_mode) or stat.S_ISLNK(current.st_mode):
                        raise TerraformPlanExecutionError(
                            "Terraform workspace changed while being archived"
                        )
                    info = tarfile.TarInfo(archive_name)
                    info.type = tarfile.REGTYPE
                    info.mode = 0o700 if current.st_mode & 0o111 else 0o600
                    info.size = current.st_size
                info.uid = 0
                info.gid = 0
                info.uname = ""
                info.gname = ""
                info.mtime = 0
                info.pax_headers = {}
                if is_directory:
                    archive.addfile(info)
                else:
                    with source.open("rb") as input_file:
                        archive.addfile(info, input_file)
        size = archive_path.stat().st_size
        if size <= 0 or size > MAX_EXECUTION_WORKSPACE_BYTES:
            raise TerraformPlanExecutionError("Terraform workspace bundle exceeds its size limit")
        os.chmod(archive_path, stat.S_IRUSR | stat.S_IWUSR)
        with archive_path.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
    except TerraformPlanExecutionError:
        raise
    except (OSError, tarfile.TarError, ValueError):
        raise TerraformPlanExecutionError("Terraform workspace could not be archived safely") from None
    return archive_path, digest


def _contains_credential_bytes(path: Path, credential_values: tuple[str, ...]) -> bool:
    needles = tuple(
        value.encode("utf-8")
        for value in credential_values
        if isinstance(value, str) and len(value) >= 12
    )
    if not needles:
        return False
    overlap = max(map(len, needles)) - 1
    tail = b""
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            candidate = tail + chunk
            if any(needle in candidate for needle in needles):
                return True
            tail = candidate[-overlap:] if overlap else b""
    return False


def extract_execution_workspace_bundle(
    archive_path: str | Path,
    destination: str | Path,
    *,
    expected_sha256: str,
) -> Path:
    """Verify and safely extract a DavDeploy workspace bundle into an empty directory."""
    archive_path = Path(archive_path)
    destination = Path(destination)
    if archive_path.is_symlink() or not archive_path.is_file():
        raise TerraformPlanExecutionError("Terraform execution workspace bundle is unavailable")
    if not re.fullmatch(r"[a-f0-9]{64}", expected_sha256):
        raise TerraformPlanExecutionError("Terraform execution workspace digest is invalid")
    if stat.S_IMODE(archive_path.stat().st_mode) & 0o077:
        raise TerraformPlanExecutionError("Terraform execution workspace bundle is not private")
    digest = hashlib.sha256()
    with archive_path.open("rb") as compressed:
        for chunk in iter(lambda: compressed.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected_sha256:
        raise TerraformPlanExecutionError("Terraform execution workspace digest does not match")
    if destination.is_symlink():
        raise TerraformPlanExecutionError("Terraform extraction directory is invalid")
    destination.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not destination.is_dir() or stat.S_IMODE(destination.stat().st_mode) & 0o077:
        raise TerraformPlanExecutionError("Terraform extraction directory is not private")
    try:
        if any(destination.iterdir()):
            raise TerraformPlanExecutionError("Terraform extraction directory is not empty")
        with tarfile.open(archive_path, mode="r:gz") as archive:
            members = archive.getmembers()
            if not members or len(members) > MAX_EXECUTION_WORKSPACE_ENTRIES:
                raise TerraformPlanExecutionError("Terraform workspace archive entry limit exceeded")
            paths: set[str] = set()
            total_size = 0
            directories: list[tuple[tarfile.TarInfo, str]] = []
            files: list[tuple[tarfile.TarInfo, str]] = []
            for member in members:
                name = member.name.rstrip("/") if member.isdir() else member.name
                parts = name.split("/")
                if (
                    not name
                    or name.startswith("/")
                    or "\\" in name
                    or any(part in {"", ".", ".."} for part in parts)
                    or name in paths
                    or member.pax_headers
                ):
                    raise TerraformPlanExecutionError("Terraform workspace archive path is invalid")
                paths.add(name)
                allowed = name in {"main.tf.json", ".terraform.lock.hcl", LAMBDA_ARTIFACT_FILENAME} or name == ".terraform" or name.startswith(".terraform/")
                if not allowed:
                    raise TerraformPlanExecutionError("Terraform workspace archive has unexpected files")
                _validate_lambda_archive_entry(name, member)
                if member.isdir():
                    directories.append((member, name))
                elif member.isfile():
                    if member.size < 0:
                        raise TerraformPlanExecutionError("Terraform workspace member size is invalid")
                    total_size += member.size
                    files.append((member, name))
                else:
                    raise TerraformPlanExecutionError("Terraform workspace archive contains a link or special file")
                if total_size > MAX_EXECUTION_WORKSPACE_BYTES:
                    raise TerraformPlanExecutionError("Terraform workspace archive exceeds its size limit")
            if not {"main.tf.json", ".terraform.lock.hcl", ".terraform"} <= paths:
                raise TerraformPlanExecutionError("Terraform execution workspace is incomplete")
            for member, name in sorted(directories, key=lambda item: item[1].count("/")):
                target = destination.joinpath(*name.split("/"))
                target.mkdir(mode=0o700, exist_ok=True)
            for member, name in files:
                target = destination.joinpath(*name.split("/"))
                parent = target.parent
                if not parent.is_dir() or parent.is_symlink():
                    raise TerraformPlanExecutionError("Terraform workspace extraction path is unsafe")
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
                mode = 0o700 if member.mode & 0o111 else 0o600
                descriptor = os.open(target, flags, mode)
                source = archive.extractfile(member)
                if source is None:
                    os.close(descriptor)
                    raise TerraformPlanExecutionError("Terraform workspace archive is malformed")
                written = 0
                with source, os.fdopen(descriptor, "wb") as output:
                    while chunk := source.read(1024 * 1024):
                        written += len(chunk)
                        if written > member.size:
                            raise TerraformPlanExecutionError("Terraform workspace member is oversized")
                        output.write(chunk)
                if written != member.size:
                    raise TerraformPlanExecutionError("Terraform workspace member is truncated")
    except TerraformPlanExecutionError:
        raise
    except (OSError, tarfile.TarError, ValueError):
        raise TerraformPlanExecutionError("Terraform workspace archive could not be extracted safely") from None
    return destination
