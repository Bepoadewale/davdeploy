from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import threading
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote, urlencode

import boto3
import httpx
from botocore.exceptions import BotoCoreError, ClientError
from httpx import HTTPError
from opentelemetry import trace
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value

from davdeploy.app_settings import AppSettingsBinding, AppSettingsError, app_settings_binding
from davdeploy.app_settings_service import AppSettingsMixin
from davdeploy.audit_log import record_audit
from davdeploy.blog import BlogService
from davdeploy.build_capacity import (
    DAVDEPLOY_BUILD_BUDGET,
    BuildCapacityError,
    github_owner,
    require_trial_available,
    require_workspace_build_slot,
)
from davdeploy.cloud_execution import (
    CloudExecutionAdapter,
    CloudExecutionResult,
    CodeBuildCloudExecutionAdapter,
    configured_cloud_execution_adapter,
)
from davdeploy.composed_deployment import ModuleLifecycleOutcome
from davdeploy.connection_migration import migration_script
from davdeploy.connection_secrets import (
    ConnectionSecretStore,
    configured_connection_secret_store,
)
from davdeploy.contracts import EvidenceRef, TenantScope
from davdeploy.customer_builds import (
    MAX_POLL_ATTEMPTS,
    CustomerBuildError,
    build_region,
    enqueue_poll,
    is_customer_build,
)
from davdeploy.customer_data_deletion import (
    DeletionInventoryIncomplete,
    delete_organization_rows,
)
from davdeploy.customer_data_exports import (
    EXPORT_CLAIM_MINUTES,
    MAX_EXPORT_ATTEMPTS,
    ExportLimitExceeded,
    create_download_url,
    export_object_key,
    upload_organization_export,
)
from davdeploy.day2 import FixtureDay2Advisor
from davdeploy.domain import (
    ArchitectureModule,
    CloudInventorySnapshot,
    EnvironmentName,
    InfrastructurePlanDecision,
    InfrastructurePlanState,
    IntentScope,
    LifecycleState,
    PlanAction,
    PolicyResult,
    WorkloadSpec,
)
from davdeploy.execution_profiles import execution_profile
from davdeploy.executor import ExecutionAdapter, configured_executor
from davdeploy.generated_deployment_contract import (
    GeneratedDeploymentProposal,
    RecoveryRequirement,
    WorkloadRequirements,
)
from davdeploy.generated_plan_artifacts import (
    GeneratedPlanArtifactError,
    StoredPlanObject,
    canonical_json_digest,
    configured_generated_plan_artifact_store,
    generated_plan_manifest,
    generated_plan_manifest_version,
    has_complete_pricing_evidence,
    planning_boundary,
    policy_allows_human_review,
    policy_evidence,
)
from davdeploy.generated_plan_inspection import (
    TerraformPlanInspectionError,
    TerraformPlanSummary,
    verified_change_actions,
)
from davdeploy.generated_plan_ownership import (
    UNTAGGABLE_RESOURCE_TYPES_WITH_STATE_OWNERSHIP,
    PlanOwnershipScope,
    UntaggedResourceOwnershipRecord,
)
from davdeploy.generated_plan_policy import (
    GeneratedPlanPolicyResult,
    PlanPolicyFinding,
    PlanPolicyVerdict,
)
from davdeploy.generated_plan_pricing import (
    GeneratedPlanPricingEvidence,
    PlanPricingError,
    TrustedPlanPricingContext,
    pricing_evidence_document_is_valid,
    pricing_evidence_is_approval_eligible,
    pricing_evidence_safe_summary,
)
from davdeploy.generated_plan_static_site_policy import publishes_static_site
from davdeploy.generated_provider_validation import (
    GeneratedProviderSchemaError,
    validate_provider_schema_format_version,
)
from davdeploy.generated_terraform_plan import (
    PINNED_TERRAFORM_VERSION,
    GeneratedTerraformPlan,
)
from davdeploy.github_app import GitHubAppService
from davdeploy.integrations import (
    FixtureAwsDiscovery,
    GitHubConnection,
    PublicGitHubRepositoryReader,
    StsAwsDiscovery,
    configured_github_connection,
)
from davdeploy.intent import (
    IntentOutOfScopeError,
    IntentProvider,
    configured_intent_provider,
)
from davdeploy.invitation_email import (
    InvitationEmailSender,
    configured_invitation_sender,
)
from davdeploy.model_gateway import ModelGatewayUnavailable, NovaGatewayConfig
from davdeploy.model_generation_report import (
    GenerationRun,
    is_generation_prompt,
    summarize_generation_runs,
)
from davdeploy.models import (
    ApiCredential,
    Approval,
    AuditEvent,
    CloudConnection,
    CloudDiscoveryJob,
    CloudExecutionModuleInstance,
    CloudExecutionRun,
    CloudReadinessPreflight,
    DataLifecycleRequest,
    DeploymentPlan,
    DesiredStatePublication,
    Environment,
    EnvironmentOutput,
    ExecutionJob,
    GeneratedPlanApplyRun,
    GeneratedPlanApproval,
    GeneratedPlanArtifact,
    GeneratedPlanPermissionPreflight,
    GeneratedPlanRun,
    GeneratedPlanRunIdempotencyKey,
    Incident,
    InfrastructurePlan,
    InfrastructurePlanDecisionRecord,
    InfrastructurePlanRevision,
    ObservedResource,
    Organization,
    PlanComment,
    ProductUser,
    Project,
    Recommendation,
    RepositoryConnection,
    StoredArchitecturePlan,
    StoredCloudInventorySnapshot,
    StoredRepositoryAnalysis,
    SubscriptionOperationAdmission,
    SupportTicket,
    TerraformPlanRender,
    TerraformPlanReview,
    TerraformRemoteState,
    UsageRecord,
    WorkerDispatchState,
    WorkloadIntent,
    WorkspaceInvitation,
    WorkspaceSubscription,
)
from davdeploy.module_catalogue import known_capabilities
from davdeploy.module_ports import (
    normalize_renderer_outputs,
    validate_module_inputs,
    validate_module_outputs,
)
from davdeploy.nova_apply_access import (
    NOVA_APPLY_ACCESS_POLICY_VERSION,
    NOVA_APPLY_ROLE_PROFILE_VERSION,
    BlueprintApplyScope,
    NovaApplyAccessPolicyError,
    blueprint_apply_access_policy,
    proposal_blueprint_flags,
)
from davdeploy.nova_apply_contract import destroy_only_manifest
from davdeploy.nova_apply_dispatch import (
    NovaApplyDispatchError,
    NovaExactPlanApplyDispatcher,
    customer_teardown_outcome,
)
from davdeploy.nova_apply_failures import apply_failure_view
from davdeploy.nova_apply_role_profile import (
    NovaApplyPermissionGapError,
    NovaApplyRoleOutdatedError,
    NovaApplyRoleProfileError,
)
from davdeploy.nova_blueprint_selection import (
    NOVA_BLUEPRINT_SELECTION_PROMPT_VERSION,
    select_blueprint,
)
from davdeploy.nova_blueprints import BlueprintContext, blueprint_name_suffix
from davdeploy.nova_container_blueprint import is_container_revision, is_cpu_inference_revision
from davdeploy.nova_container_image_build import ARTIFACT_KIND as CONTAINER_IMAGE_ARTIFACT_KIND
from davdeploy.nova_container_image_build import IMAGE_ARCHIVE_NAME, verify_built_image
from davdeploy.nova_custom_domain import (
    CustomDomainBinding,
    CustomDomainState,
    DnsRecord,
    bound_custom_domain,
    custom_domain_of,
    custom_domain_stage,
    custom_domain_state,
    normalize_custom_domain,
    record_published,
    reported_certificate_status,
    serves_https,
)
from davdeploy.nova_eks_blueprint import is_eks_revision
from davdeploy.nova_health_probes import is_public_endpoint
from davdeploy.nova_model_access import model_access_of, normalize_model_id
from davdeploy.nova_plan_access import (
    PLAN_ACCESS_ARGUMENT_FIELDS,
    PLAN_ROLE_ACCESS_POLICY_VERSION,
    NovaPlanAccessError,
    build_nova_plan_access_policy,
    nova_plan_access_repair_code,
)
from davdeploy.nova_plan_dispatch import (
    NovaPlanBuild,
    NovaPlanDispatchError,
    NovaPlanOnlyDispatcher,
)
from davdeploy.nova_plan_role_profile import NOVA_PLAN_ROLE_PROFILE_VERSION
from davdeploy.nova_source_artifact import (
    ArtifactBuildBinding,
    check_bound_container_image,
    check_bound_static_site,
    container_image_binding,
    container_image_evidence,
    is_container_receipt,
    is_static_site_receipt,
    read_bound_source_artifact,
    source_artifact_document_parts,
    source_artifact_evidence,
    static_site_binding,
    static_site_evidence,
)
from davdeploy.nova_static_site_blueprint import is_static_site_revision, static_site_digest
from davdeploy.nova_static_site_build import ARTIFACT_KIND as STATIC_SITE_ARTIFACT_KIND
from davdeploy.nova_static_site_build import SITE_ARCHIVE_NAME, verify_built_site
from davdeploy.nova_vm_blueprint import is_gpu_revision, is_vm_revision
from davdeploy.operations_service import OperationsMixin
from davdeploy.packaging_failures import packaging_failure_reason, read_build_log_lines
from davdeploy.planner import AwsV1Planner
from davdeploy.policy import PolicyClient
from davdeploy.push_deploy import PushDeploys
from davdeploy.rate_limit import enforce_plan_generation_capacity
from davdeploy.repository_compatibility import assess_repository_compatibility
from davdeploy.security import IdentityClaims, Principal
from davdeploy.spend_limit_service import SpendLimitMixin
from davdeploy.state import require_transition
from davdeploy.terraform_generation import (
    HOSTED_SEMANTIC_ATTEMPTS,
    NOVA_TERRAFORM_PROMPT_VERSION,
    NovaTerraformGenerationFailed,
    NovaTerraformGenerator,
    ProposalValidationFeedback,
    generation_context_digest,
)
from davdeploy.terraform_provider_pins import aws_provider_pin_for
from davdeploy.terraform_state import (
    TerraformStateError,
    configured_terraform_state_reader,
    terraform_state_scope_digest,
)
from davdeploy.universal_execution import (
    compile_universal_execution_plan,
    lifecycle_work,
    next_dispatchable_work_item,
    resolve_lifecycle_work_inputs,
)
from davdeploy.workspace_invitations import WorkspaceInvitationService

# A passing preflight is trusted for approval this long; the broker re-verifies at apply.
NOVA_PERMISSION_PREFLIGHT_TTL = timedelta(hours=24)
# A queued or running permission check; one older than this was lost with its worker.
PERMISSION_PREFLIGHT_ACTIVE = frozenset({"QUEUED", "RUNNING"})
PERMISSION_PREFLIGHT_STALL = timedelta(minutes=10)

CLOUD_EXECUTION_WORKER_LEASE_SECONDS = 900
CLOUD_EXECUTION_WORKER_HEARTBEAT_SECONDS = 60
CLOUD_EXECUTION_LEASE_SCAN_SECONDS = 30
NOVA_PLAN_PREPARATION_LEASE_SECONDS = 180
NOVA_APPLY_WORKER_LEASE_SECONDS = 900
NOVA_PLAN_WORKER_HEARTBEAT_SECONDS = 30
NOVA_PLAN_MAX_EXPLICIT_RETRIES = 3
NOVA_PLAN_MAX_REPLANS = 20
ADMIN_PLAN_QUEUE_LIMIT = 200
ADMIN_PLAN_QUEUE_BATCH = 25
NOVA_PLAN_UNCERTAIN_ERROR_CODES = frozenset(
    {
        "DISPATCH_UNCERTAIN",
        "INPUT_STAGE_RECONCILIATION_REQUIRED",
        "PROPOSAL_GENERATION_RECONCILIATION_REQUIRED",
        "BUILD_START_RECONCILIATION_REQUIRED",
        "PREPARATION_OUTCOME_UNCERTAIN",
        "PREPARATION_LEASE_EXPIRED",
        "BUILD_STATUS_UNCONFIRMED",
    }
)
_last_cloud_execution_lease_scan = 0.0
_cloud_execution_lease_scan_lock = threading.Lock()


def plan_hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _model_evidence_summary(evidence: EvidenceRef) -> dict[str, Any]:
    """Persist only model evidence metadata, never request or response content."""
    return {
        "evidence_id": evidence.evidence_id,
        "kind": evidence.kind.value,
        "source": evidence.source,
        "content_digest": evidence.content_digest,
        "location": evidence.location,
    }


def _nova_plan_access_repair_code(
    proposal: GeneratedDeploymentProposal, *, account_id: str, region: str
) -> str | ProposalValidationFeedback | tuple[ProposalValidationFeedback, ...] | None:
    """Classify model-correctable profile failures without retaining raw details."""
    try:
        build_nova_plan_access_policy(proposal, account_id=account_id, region=region)
    except NovaPlanAccessError as error:
        if error.findings:
            return tuple(
                ProposalValidationFeedback(
                    code=finding.code,
                    unsupported_resource_types=finding.unsupported_resource_types,
                    plan_access_resource_type=finding.resource_type,
                    plan_access_argument_field=finding.argument_field,
                )
                for finding in error.findings
            )
        code = nova_plan_access_repair_code(error)
        if code is None:
            raise ValueError("trusted plan access validation failed") from None
        if code == "unsupported_resource_type":
            return ProposalValidationFeedback(
                code=code,
                unsupported_resource_types=error.unsupported_resource_types,
            )
        if code in {"unsafe_resource_scope", "unsafe_resource_reference"}:
            return ProposalValidationFeedback(
                code=code,
                plan_access_resource_type=error.resource_type,
                plan_access_argument_field=(
                    error.argument_field
                    if error.argument_field in PLAN_ACCESS_ARGUMENT_FIELDS
                    else None
                ),
            )
        return code
    return None



def _optional_int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


_DATABASE_CAPABILITIES = frozenset({"relational_data", "nosql_data"})


def _optional_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def served_custom_domain(
    custom_domain: CustomDomainBinding | None, revision_content: object, *, static_site: bool
) -> CustomDomainBinding | None:
    """The hostname, for a service served through CloudFront: the static website, the
    virtual machine, Kubernetes and a container service (in front of its own endpoint)."""
    if (static_site or is_vm_revision(revision_content) or is_eks_revision(revision_content)
            or is_container_revision(revision_content)):
        return custom_domain
    return None


def _nova_blueprint_context(
    principal: Principal,
    revision: InfrastructurePlanRevision,
    customer_plan: InfrastructurePlan,
    target: dict[str, Any],
    source_artifact_document: dict[str, Any] | None,
    plan_run_id: str | None = None,
    custom_domain: CustomDomainBinding | None = None,
    app_settings: AppSettingsBinding | None = None,
) -> BlueprintContext:
    """The trusted facts one blueprint compiles from (``model_access`` for serverless APIs only)."""
    revision_content = revision.content or {}
    architecture = revision_content.get("architecture") or {}
    capabilities = architecture.get("required_capabilities")
    container_image = _bound_container_image(source_artifact_document)
    static_site = _bound_static_site(source_artifact_document)
    if (
        not isinstance(capabilities, list)
        or (not capabilities and container_image is None and static_site is None)
        or not all(isinstance(value, str) for value in capabilities)
    ):
        raise ValueError("the approved revision must carry its normalized workload capabilities")
    pricing_context = TrustedPlanPricingContext.from_persisted_revision(
        revision_content, expected_sha256=revision.content_digest
    )
    application = revision_content.get("application_analysis") or {}
    workload_spec = application.get("workload_spec") if isinstance(application, dict) else None
    workload_spec = workload_spec if isinstance(workload_spec, dict) else {}
    recovery_document = workload_spec.get("recovery_requirements")
    if "backup_recovery" in capabilities and not isinstance(recovery_document, dict):
        raise ValueError(
            "backup_recovery requires typed recovery_requirements in the approved revision"
        )
    recovery = RecoveryRequirement.model_validate(
        recovery_document if isinstance(recovery_document, dict) else {}
    )
    if "backup_recovery" in capabilities and not recovery.backup_required:
        raise ValueError("backup_recovery requires backup_required=true in the approved revision")
    return BlueprintContext(
        connection_id=str(target.get("connection_id") or "") or None,
        account_id=str(target.get("account_id") or ""),
        region=str(target.get("region") or ""),
        project_id=customer_plan.project_id,
        revision_id=revision.id,
        context_sha256=generation_context_digest(revision_content, revision.id),
        artifact_sha256=(
            source_artifact_document["binding"]["artifact_sha256"]
            if source_artifact_document is not None
            else ""
        ),
        requirements=WorkloadRequirements(
            region=pricing_context.region,
            monthly_budget_minor=pricing_context.monthly_budget_minor,
            currency=pricing_context.currency,
        ),
        required_capabilities=tuple(capabilities),
        organization_id=principal.organization_id,
        environment_id=target.get("environment_id"),
        recovery=recovery,
        container_image=container_image,
        static_site=static_site,
        custom_domain=served_custom_domain(custom_domain, revision_content, static_site=static_site is not None),
        virtual_machine=is_vm_revision(revision_content),
        gpu=is_gpu_revision(revision_content),
        kubernetes=is_eks_revision(revision_content),
        cpu_inference=is_cpu_inference_revision(revision_content),
        model_access=(model_access_of(revision_content)
                      if container_image is None and static_site is None else None),
        plan_run_id=plan_run_id,
        # A static website has no runtime to configure.
        app_settings=app_settings if static_site is None else None,
    )


def _bound_static_site(source_artifact_document: dict[str, Any] | None) -> Any:
    """The verified site facts from a site build's receipt, else None."""
    if source_artifact_document is None or not is_static_site_receipt(source_artifact_document.get("receipt")):
        return None
    return static_site_binding(
        ArtifactBuildBinding(**source_artifact_document["binding"]), source_artifact_document["receipt"]
    )


def _bound_container_image(source_artifact_document: dict[str, Any] | None) -> Any:
    """The verified image facts from a container build's receipt, else None."""
    if source_artifact_document is None or not is_container_receipt(source_artifact_document.get("receipt")):
        return None
    return container_image_binding(
        ArtifactBuildBinding(**source_artifact_document["binding"]), source_artifact_document["receipt"]
    )


# Resource types that run the verified container image: the ECS Express service,
# or the virtual machine's launch template.
_IMAGE_RUNNER_TYPES = frozenset({"aws_ecs_express_gateway_service", "aws_launch_template", "aws_eks_cluster"})


def _proposal_runs_container(proposal: GeneratedDeploymentProposal) -> bool:
    return any(resource.resource_type in _IMAGE_RUNNER_TYPES for resource in proposal.resources)


def _validate_nova_blueprint_result(
    generated: Any,
    *,
    revision_id: str,
    region: Any,
    source_artifact_document: dict[str, Any] | None,
    source_artifact_content: bytes | None,
) -> tuple[GeneratedDeploymentProposal, bool]:
    proposal = generated.proposal
    if proposal.source_revision != revision_id or proposal.requirements.region != region:
        raise ValueError("Nova proposal did not match the trusted revision and region")
    proposal_has_lambda = any(
        resource.resource_type == "aws_lambda_function" for resource in proposal.resources
    )
    container_document = source_artifact_document is not None and is_container_receipt(
        source_artifact_document.get("receipt")
    )
    if _proposal_runs_container(proposal):
        if not container_document or proposal_has_lambda:
            raise ValueError("a container blueprint requires its verified container image")
        return proposal, True
    site_document = source_artifact_document is not None and is_static_site_receipt(
        source_artifact_document.get("receipt")
    )
    if publishes_static_site(proposal) or site_document:
        if not (publishes_static_site(proposal) and site_document) or proposal_has_lambda:
            raise ValueError("a static website blueprint requires its verified site")
        return proposal, True
    # The flag says the plan request carries its verified artifact document.
    if proposal_has_lambda and (
        source_artifact_document is None or source_artifact_content is None or container_document
    ):
        raise ValueError("a Lambda blueprint requires its verified source artifact")
    if not proposal_has_lambda and source_artifact_document is not None:
        raise ValueError("source artifact was supplied without a Lambda proposal")
    return proposal, proposal_has_lambda


def _nova_plan_request_payload(
    request_document: dict[str, Any],
    run: GeneratedPlanRun,
    runner_run_id: str,
    revision: InfrastructurePlanRevision,
    customer_plan: InfrastructurePlan,
    connection: CloudConnection,
    ownership_scope: PlanOwnershipScope,
    proposal: GeneratedDeploymentProposal,
    proposal_sha256: str,
    source_artifact_document: dict[str, Any] | None,
    carries_source_artifact: bool,
) -> dict[str, Any]:
    payload = {
        **request_document,
        "request_document": request_document,
        "request_sha256": run.request_sha256,
        "run_id": runner_run_id,
        "control_plane_run_id": run.id,
        "revision_id": revision.id,
        "revision_sha256": revision.content_digest,
        "customer_revision": revision.content,
        "plan_role": {"arn": connection.plan_role_arn},
        "proposal_sha256": proposal_sha256,
        "ownership_scope": {
            "organization_id": ownership_scope.organization_id,
            "workspace_id": ownership_scope.workspace_id,
            "project_id": ownership_scope.project_id,
            "plan_id": ownership_scope.plan_id,
            "revision_id": ownership_scope.revision_id,
            "environment_id": ownership_scope.environment_id,
            "scope_sha256": ownership_scope.scope_sha256(),
            "plan_id_sha256": ownership_scope.plan_id_sha256(),
            "tags": ownership_scope.tags(),
        },
        "proposal": proposal.model_dump(mode="json"),
        "created_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
    }
    if carries_source_artifact:
        payload["source_artifact"] = source_artifact_document
    return payload


def _verified_source_artifact_manifest_for_result(
    proposal: GeneratedDeploymentProposal,
    staged_input: dict[str, Any],
    manifest: dict[str, Any],
    run: GeneratedPlanRun,
    revision: InfrastructurePlanRevision,
    connection: CloudConnection,
) -> dict[str, Any] | None:
    has_lambda = any(
        resource.resource_type == "aws_lambda_function" for resource in proposal.resources
    )
    source_document = staged_input.get("source_artifact")
    if _proposal_runs_container(proposal) or publishes_static_site(proposal):
        if "source_artifact" in manifest:
            raise ValueError("Nova result contains Lambda source evidence for a packaged plan")
        return None
    if has_lambda:
        source_parts = source_artifact_document_parts(source_document)
        if source_parts is None:
            raise ValueError("durable Nova source-artifact evidence is invalid")
        binding_document, receipt = source_parts
        try:
            source_binding = ArtifactBuildBinding(**binding_document)
            if not all((
                source_binding.organization_id == run.organization_id,
                source_binding.project_id == run.project_id,
                source_binding.revision_id == revision.id,
                source_binding.revision_sha256 == revision.content_digest,
                source_binding.connection_id == connection.id,
            )):
                raise ValueError
            source_manifest = source_artifact_evidence(
                source_binding, receipt
            )
        except (TypeError, ValueError):
            raise ValueError("durable Nova source-artifact evidence is invalid") from None
        if manifest.get("source_artifact") != source_manifest:
            raise ValueError("Nova source-artifact manifest differs from its staged input")
        return source_manifest
    if source_document is not None or "source_artifact" in manifest:
        raise ValueError("Nova result contains source-artifact evidence without a Lambda")
    return None


def _verified_static_site_manifest_for_result(
    proposal: GeneratedDeploymentProposal,
    staged_input: dict[str, Any],
    manifest: dict[str, Any],
    run: GeneratedPlanRun,
    revision: InfrastructurePlanRevision,
    connection: CloudConnection,
) -> dict[str, Any] | None:
    """The approved site's identity, recomputed from the durable staged input."""
    if not publishes_static_site(proposal):
        if "static_site" in manifest:
            raise ValueError("Nova result contains static site evidence without a site")
        return None
    parts = source_artifact_document_parts(staged_input.get("source_artifact"))
    if parts is None or not is_static_site_receipt(parts[1]):
        raise ValueError("durable Nova static site evidence is invalid")
    try:
        binding = ArtifactBuildBinding(**parts[0])
        if (
            binding.organization_id != run.organization_id
            or binding.project_id != run.project_id
            or binding.revision_id != revision.id
            or binding.revision_sha256 != revision.content_digest
            or binding.connection_id != connection.id
        ):
            raise ValueError
        evidence = static_site_evidence(binding, parts[1])
    except (TypeError, ValueError):
        raise ValueError("durable Nova static site evidence is invalid") from None
    if evidence["manifest_digest"] != static_site_digest(proposal) or manifest.get("static_site") != evidence:
        raise ValueError("Nova static site manifest differs from its staged input")
    return evidence


def _verified_container_image_manifest_for_result(
    proposal: GeneratedDeploymentProposal,
    staged_input: dict[str, Any],
    manifest: dict[str, Any],
    run: GeneratedPlanRun,
    revision: InfrastructurePlanRevision,
    connection: CloudConnection,
) -> dict[str, Any] | None:
    """The approved image's identity, recomputed from the durable staged input."""
    if not _proposal_runs_container(proposal):
        if "container_image" in manifest:
            raise ValueError("Nova result contains container image evidence without a service")
        return None
    parts = source_artifact_document_parts(staged_input.get("source_artifact"))
    if parts is None or not is_container_receipt(parts[1]):
        raise ValueError("durable Nova container image evidence is invalid")
    try:
        binding = ArtifactBuildBinding(**parts[0])
        if (
            binding.organization_id != run.organization_id
            or binding.project_id != run.project_id
            or binding.revision_id != revision.id
            or binding.revision_sha256 != revision.content_digest
            or binding.connection_id != connection.id
        ):
            raise ValueError
        evidence = container_image_evidence(binding, parts[1])
    except (TypeError, ValueError):
        raise ValueError("durable Nova container image evidence is invalid") from None
    if manifest.get("container_image") != evidence:
        raise ValueError("Nova container image manifest differs from its staged input")
    return evidence


def _execution_result(run: CloudExecutionRun, evidence: dict[str, Any], result_uri: str) -> Any:
    """The runner's result document, or, for an image build, the control plane's own.

    The image builder reports nothing that is trusted: its one uploaded object
    is verified here and the result is written from that verification.
    """
    environment = evidence.get("execution_environment")
    kind = environment.get("DAVDEPLOY_ARTIFACT_KIND") if isinstance(environment, dict) else None
    if isinstance(environment, dict) and kind in {CONTAINER_IMAGE_ARTIFACT_KIND, STATIC_SITE_ARTIFACT_KIND}:
        uri = str(environment.get("DAVDEPLOY_SERVERLESS_ARTIFACT_S3_URI") or "")
        if not uri.startswith("s3://"):
            raise ValueError("packaged artifact URI is missing")
        bucket, key = uri[5:].split("/", 1)
        verify = verify_built_image if kind == CONTAINER_IMAGE_ARTIFACT_KIND else verify_built_site
        receipt = verify(boto3.client("s3"), bucket=bucket, key=key)
        return {
            "schema_version": "davdeploy.customer_execution_result.v1",
            "run_id": run.id,
            "status": "SUCCEEDED",
            "phase": "artifact-build",
            "plan_digest": run.content_digest,
            "connection_id": environment.get("DAVDEPLOY_CUSTOMER_CONNECTION_ID"),
            "project_id": environment.get("DAVDEPLOY_CUSTOMER_PROJECT_ID"),
            "detail": {
                **receipt,
                "source_repository": environment.get("DAVDEPLOY_CUSTOMER_SOURCE_REPOSITORY"),
                "source_commit": environment.get("DAVDEPLOY_CUSTOMER_SOURCE_COMMIT"),
            },
        }
    bucket, key = result_uri[5:].split("/", 1)
    payload = boto3.client("s3").get_object(Bucket=bucket, Key=key)["Body"].read()
    return json.loads(payload.decode("utf-8"))


def _packaging_failure(run: CloudExecutionRun, build: dict[str, Any], status: str, logs: Any = None) -> str | None:
    """Why a packaging build failed, from its own log; None for other runs or when unknown.

    ``logs`` reads the account the build ran in: the customer's, for their builds.
    """
    if (run.command or {}).get("operation") != "build-artifact":
        return None
    environment = (run.evidence or {}).get("execution_environment")
    kind = (environment.get("DAVDEPLOY_ARTIFACT_KIND") if isinstance(environment, dict) else None) or "lambda"
    lines = [] if status == "TIMED_OUT" else read_build_log_lines(logs or boto3.client("logs"), build)
    return packaging_failure_reason(str(kind), status, lines)


def _check_serverless_certification_connection(connection: CloudConnection, operation: str) -> None:
    """Infrastructure phases need the customer execution role; packaging does not.

    The artifact build only packages the pinned repository into the control
    plane's own bucket. Nova connections are discovery plus plan role (and a
    separate Nova apply role), so they never carry a broad execution role.
    """
    if connection.provider != "aws" or connection.setup_state != "VERIFIED" or not connection.account_id:
        raise ValueError("cloud connection is not verified for bounded execution")
    if operation != "build-artifact" and (
        not connection.execution_role_arn or not connection.external_id_secret_ref
    ):
        raise ValueError("cloud connection is not verified for bounded execution")


def _check_serverless_certification_modules(content: dict[str, Any], operation: str) -> None:
    """Building the source artifact only packages the pinned repository.

    It creates no infrastructure, so it accepts Nova blueprint revisions, which
    carry storage, data and job modules beside the Lambda API and need this
    artifact for their hosted plan. Infrastructure phases keep the one-module rule.
    """
    module_payload = (content.get("architecture") or {}).get("modules") or []
    module_ids = [module.get("identifier") for module in module_payload if isinstance(module, dict)]
    if operation == "build-artifact" and (
        is_container_revision(content) or is_vm_revision(content) or is_eks_revision(content)
        or is_static_site_revision(content)
    ):
        return  # an image or a site is built from the repository by its isolated builder
    if operation == "build-artifact":
        if "aws-serverless-api" not in module_ids:
            raise ValueError("a source-artifact build requires a Lambda API module")
    elif module_ids != ["aws-serverless-api"]:
        raise ValueError("serverless certification requires exactly one Lambda API module")



_RESULT_SUMMARY_COUNTS = frozenset(
    {
        "create_count",
        "update_count",
        "delete_count",
        "replacement_count",
        "read_count",
        "no_op_count",
        "drift_count",
    }
)


def _result_change_actions(result: dict[str, Any], summary_doc: Any) -> list[dict[str, Any]] | None:
    """The runner's change list, checked against its signed counts; None from an older runner."""
    if "resource_changes" not in result:
        return None
    try:
        return verified_change_actions(result["resource_changes"], summary_doc)
    except TerraformPlanInspectionError as error:
        raise ValueError(str(error)) from None


def _valid_result_summary(summary_doc: Any) -> bool:
    """Non-negative integer counts, a boolean sensitivity flag and a pricing object."""
    return (
        isinstance(summary_doc, dict)
        and set(summary_doc) == _RESULT_SUMMARY_COUNTS | {"contains_sensitive_changes", "pricing"}
        and all(
            type(summary_doc[key]) is int and summary_doc[key] >= 0
            for key in _RESULT_SUMMARY_COUNTS
        )
        and type(summary_doc["contains_sensitive_changes"]) is bool
        and isinstance(summary_doc["pricing"], dict)
    )


_SAFE_RESULT_CHECK = re.compile(r"[A-Za-z0-9 ,.'()_-]{1,200}")



def _trusted_apply_access_fields(
    reported: object, *, account_id: str, region: str, ownership_scope: PlanOwnershipScope,
    relational: bool = False,
    relational_table: bool = False,
    container: bool = False,
    static_site: bool = False,
    container_database: bool = False,
    container_worker: bool = False,
    container_cache: bool = False,
    container_identity: bool = False,
    container_file_storage: bool = False,
    vm: bool = False,
    kubernetes: bool = False,
    domain_certificate: bool = False,
) -> dict[str, Any]:
    """Apply access for the rebuilt manifest, recomputed from trusted inputs only.

    A runner-reported READY scope is kept only when it equals the prefix-mode
    policy for this tenant (ADR-015); anything else rebuilds as UNAVAILABLE, so
    the manifest comparison rejects it.
    """
    if not isinstance(reported, dict) or reported.get("status") != "READY":
        return {}
    try:
        trusted = blueprint_apply_access_policy(
            account_id=account_id,
            region=region,
            scope=BlueprintApplyScope(
                name_suffix=blueprint_name_suffix(
                    account_id, region, ownership_scope.organization_id,
                    ownership_scope.project_id, ownership_scope.environment_id,
                ),
                project_tag=ownership_scope.tags()["DavDeployProject"],
                relational=relational,
                relational_table=relational_table,
                container=container,
                static_site=static_site,
                container_database=container_database,
                container_worker=container_worker,
                container_cache=container_cache,
                container_identity=container_identity,
                container_file_storage=container_file_storage,
                domain_certificate=domain_certificate and (static_site or vm or kubernetes or container),
                vm=vm,
                kubernetes=kubernetes,
            ),
        )
    except NovaApplyAccessPolicyError:
        return {}
    if reported.get("session_policy") != trusted.document:
        return {}
    return {
        "apply_access_policy_version": trusted.version,
        "apply_access_policy_sha256": trusted.sha256,
        "apply_access_policy_document": trusted.document,
    }


def _trusted_blueprint_flags(proposal: GeneratedDeploymentProposal) -> dict[str, bool]:
    """Which blueprint scope the trusted proposal (never the runner) says this plan has."""
    return proposal_blueprint_flags({resource.resource_type for resource in proposal.resources})


# A finished apply that failed for good; its plan can be made again from the current state.
_FAILED_APPLY_STATES = frozenset({"RECONCILIATION_REQUIRED", "FAILED"})
# A build that failed, or one whose result DavDeploy could not match to its saved plan
# (a teardown that verified nothing, for instance): either way only a fresh plan can follow.
_REPLANNABLE_APPLY_ERRORS = frozenset({"APPLY_BUILD_FAILED", "APPLY_RESULT_NOT_VERIFIED"})


def _failed_for_good(apply_run: Any) -> bool:
    return apply_run.state in _FAILED_APPLY_STATES and apply_run.error_code in _REPLANNABLE_APPLY_ERRORS

_RETRYABLE_APPLY_DISPATCH_ERRORS = frozenset({"APPLY_BUILD_OUTCOME_UNCERTAIN", "APPLY_DISPATCH_LEASE_EXPIRED"})


class SubscriptionEntitlementExceeded(Exception):
    """The workspace's current subscription does not admit another operation."""

    def __init__(
        self,
        metric: str,
        reason: str,
        limit: int | None = None,
        used: int | None = None,
        status_code: int = 429,
    ) -> None:
        super().__init__(reason)
        self.metric = metric
        self.limit = limit
        self.used = used
        self.status_code = status_code


def as_aware_utc(value: datetime) -> datetime:
    """Database timestamps come back naive (stored as UTC); compare them as aware UTC."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _safe_plan_result_check(error: Exception) -> str:
    """Name the fixed verification check that rejected a plan result.

    Only DavDeploy's own exception types qualify, never subclasses such as
    pydantic or JSON decode errors, and only safe fixed text; anything else,
    including provider errors that may echo object contents, is ``unclassified``.
    """
    if type(error) not in {ValueError, GeneratedPlanArtifactError, NovaPlanDispatchError}:
        return "unclassified" + _unclassified_origin(error)
    message = str(error).strip().rstrip(".")
    return message if _SAFE_RESULT_CHECK.fullmatch(message) else "unclassified" + _unclassified_origin(error)


_SAFE_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9_.]{0,80}")


def _unclassified_origin(error: Exception) -> str:
    """Where an unclassified error came from, never what it said: its class, the AWS
    operation and error code of a client error, and the DavDeploy function and line
    that raised it. All are fixed identifiers."""
    import traceback

    parts = [type(error).__name__]
    if isinstance(error, ClientError):
        code = str((error.response.get("Error") or {}).get("Code") or "")
        operation = str(getattr(error, "operation_name", "") or "")
        parts += [token for token in (operation, code) if _SAFE_TOKEN.fullmatch(token)]
    package = os.path.dirname(os.path.abspath(__file__))
    frames = [frame for frame in traceback.extract_tb(error.__traceback__)
              if os.path.dirname(os.path.abspath(frame.filename)) == package]
    if frames:
        parts.append(f"in {frames[-1].name} line {frames[-1].lineno}")
    return " (" + ", ".join(part for part in parts if _SAFE_TOKEN.fullmatch(part.split(" ")[0])) + ")"


def revision_is_current(db: Session, revision: InfrastructurePlanRevision) -> bool:
    """Whether a customer revision still governs its plan.

    The newest revision governs, and so does the newest approved one until a
    newer revision is approved: a draft change to a deployed plan must not
    strand the live deployment, which stays plannable (for example, for a
    teardown) under its approved revision.
    """
    newest = db.scalar(
        select(InfrastructurePlanRevision.id)
        .where(
            InfrastructurePlanRevision.infrastructure_plan_id == revision.infrastructure_plan_id,
            InfrastructurePlanRevision.organization_id == revision.organization_id,
        )
        .order_by(InfrastructurePlanRevision.revision_number.desc())
        .limit(1)
    )
    if newest == revision.id:
        return True
    if revision.state != InfrastructurePlanState.APPROVED:
        return False
    newest_approved = db.scalar(
        select(InfrastructurePlanRevision.id)
        .where(
            InfrastructurePlanRevision.infrastructure_plan_id == revision.infrastructure_plan_id,
            InfrastructurePlanRevision.organization_id == revision.organization_id,
            InfrastructurePlanRevision.state == InfrastructurePlanState.APPROVED,
        )
        .order_by(InfrastructurePlanRevision.revision_number.desc())
        .limit(1)
    )
    return newest_approved == revision.id


def _aware(value: datetime | None) -> datetime | None:
    """Treat a stored naive timestamp as UTC."""
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


# A connection whose discovery, plan and deploy roles come from one customer stack.
ONE_STACK_CONNECTION_MODE = "byoc_one_stack"
# What a rollback takes from the earlier healthy deploy's plan request.
_ROLLBACK_KEYS = ("source_artifact_run_id", "app_settings")


def _pin_request(document: dict[str, Any], pinned: dict[str, Any] | None) -> None:
    """Replace bound values with pinned ones; a pinned None removes the key."""
    for key, value in (pinned or {}).items():
        if value is None:
            document.pop(key, None)
        else:
            document[key] = value


def _require_snapshot_choice(choice: str, *, teardown: bool | None = None) -> None:
    """Keep or discard a deleted database's final snapshot; only a teardown may discard."""
    if choice not in {"RETAIN", "DISCARD"}:
        raise ValueError("database final snapshot choice is invalid")
    if choice == "DISCARD" and teardown is False:
        raise ValueError("only a teardown can discard the database's final snapshot")


def _snapshot_choice_fields(choice: str) -> dict[str, str]:
    """Bound into the apply request only when chosen, so every earlier request keeps its digest."""
    return {"database_final_snapshot": "DISCARD"} if choice == "DISCARD" else {}

def _pricing_finished_incomplete(manifest: Any) -> bool:
    pricing = manifest.get("pricing_evidence") if isinstance(manifest, dict) else None
    return isinstance(pricing, dict) and pricing.get("status") != "COMPLETE"


# An apply in these states may still change the project's resources.
APPLY_IN_FLIGHT_STATES = ("QUEUED", "DISPATCHING", "BUILD_STARTED")


class ProductService(SpendLimitMixin, AppSettingsMixin, OperationsMixin):
    def __init__(
        self,
        db: Session,
        policy: PolicyClient | None = None,
        executor: ExecutionAdapter | None = None,
        intent_provider: IntentProvider | None = None,
        connection_secrets: ConnectionSecretStore | None = None,
        github: GitHubConnection | None = None,
        public_github: PublicGitHubRepositoryReader | None = None,
        cloud_execution: CloudExecutionAdapter | None = None,
        invitation_sender: InvitationEmailSender | None = None,
        terraform_generator: NovaTerraformGenerator | None = None,
        generated_plan_artifact_store: Any | None = None,
        nova_plan_dispatcher: NovaPlanOnlyDispatcher | None = None,
        nova_apply_dispatcher: NovaExactPlanApplyDispatcher | None = None,
        nova_blueprint_selector=select_blueprint,
    ):
        self.db = db
        self.intent_provider = intent_provider or configured_intent_provider()
        # Where hosted Nova planning runs, DavDeploy's blueprints build every plan.
        self.planner = AwsV1Planner(
            blueprints_only=os.getenv("DAVDEPLOY_NOVA_PLAN_RUNNER_READY", "false").lower() == "true"
        )
        self.cloud_discovery = FixtureAwsDiscovery()
        self.github = github or configured_github_connection()
        self.public_github = public_github or PublicGitHubRepositoryReader()
        self.day2_advisor = FixtureDay2Advisor()
        self.policy = policy or PolicyClient()
        self.executor = executor or configured_executor()
        self.connection_secrets = connection_secrets or configured_connection_secret_store()
        self.cloud_execution = cloud_execution or configured_cloud_execution_adapter()
        self.invitation_sender = invitation_sender or configured_invitation_sender()
        self.terraform_generator = terraform_generator or NovaTerraformGenerator(
            max_semantic_attempts=HOSTED_SEMANTIC_ATTEMPTS
        )
        self.generated_plan_artifact_store = generated_plan_artifact_store
        # Reads a deployment's stored Terraform state by ID (tests inject one).
        self.terraform_state_reader: Callable[[str], bytes | None] | None = None
        # Checks one DNS record in public DNS (tests inject one).
        self.dns_record_published: Callable[[DnsRecord], bool] = record_published
        self.domain_serves_https: Callable[[str], bool] = serves_https
        self.nova_plan_dispatcher = nova_plan_dispatcher
        self.nova_apply_dispatcher = nova_apply_dispatcher
        self.nova_blueprint_selector = nova_blueprint_selector
        self.blog = BlogService(db)
        self.github_app = GitHubAppService(
            db, lambda: self.github, self.public_github, self.workspace_profile
        )
        self.invitations = WorkspaceInvitationService(
            db, self.invitation_sender, self._require_workspace_admin
        )

    def _wake_worker(self, kind: str, job_id: str) -> None:
        """Send a non-sensitive wake-up after durable work has committed.

        PostgreSQL remains the source of truth. The SQS message is deliberately
        minimal: the worker claims the next scoped durable record itself and no
        tenant data, credentials, commands, or plan material travels in it.
        """
        queue_url = os.getenv("DAVDEPLOY_WORKER_QUEUE_URL", "").strip()
        if not queue_url:
            if os.getenv("DAVDEPLOY_HOSTED_MODE", "false").lower() == "true":
                raise RuntimeError("hosted worker wake-up queue is not configured")
            return
        try:
            boto3.client("sqs").send_message(
                QueueUrl=queue_url,
                MessageBody=json.dumps({"version": 1, "kind": kind, "job_id": job_id}),
            )
        except (BotoCoreError, ClientError) as error:
            raise RuntimeError("worker wake-up could not be queued") from error

    def _trace(self, name: str):
        return trace.get_tracer("davdeploy.product").start_as_current_span(name)

    def seed_local_identity(self) -> None:
        for org_id, name in (("org-demo", "Demo AI Startup"), ("org-other", "Other Tenant")):
            if not self.db.get(Organization, org_id):
                self.db.add(Organization(id=org_id, name=name))
        users = [
            ("user-founder", "org-demo", "developer"),
            ("user-administrator", "org-demo", "administrator"),
            ("user-operator", "org-demo", "operator"),
            ("user-other", "org-other", "developer"),
        ]
        for subject, org_id, role in users:
            if not self.db.scalar(select(ProductUser).where(ProductUser.subject == subject)):
                self.db.add(
                    ProductUser(id=subject, organization_id=org_id, subject=subject, role=role)
                )
        self.db.commit()

    def onboard_identity(
        self,
        identity: IdentityClaims,
        workspace_name: str,
        invitation_token: str | None = None,
    ) -> dict[str, Any]:
        """Create or join a tenant using only a provider-verified identity."""
        existing = self.db.scalar(
            select(ProductUser).where(ProductUser.subject == identity.subject)
        )
        if existing:
            return self.workspace_profile(
                Principal(existing.subject, existing.organization_id, existing.role)
            )
        if not identity.email or not identity.email_verified:
            raise PermissionError("a verified email is required to create or join a workspace")

        invitation = None
        if invitation_token:
            digest = hashlib.sha256(invitation_token.encode()).hexdigest()
            invitation = self.db.scalar(
                select(WorkspaceInvitation).where(
                    WorkspaceInvitation.token_digest == digest,
                    WorkspaceInvitation.state == "PENDING",
                )
            )
            expires_at = invitation.expires_at if invitation else None
            if expires_at and expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=UTC)
            if not invitation or not expires_at or expires_at < datetime.now(UTC):
                raise PermissionError("invitation is invalid or expired")
            if invitation.email.lower() != identity.email.lower():
                raise PermissionError("invitation email does not match the verified identity")
            organization_id = invitation.organization_id
            role = invitation.role
            invitation.state = "ACCEPTED"
        else:
            requested_name = workspace_name.strip()
            name_in_use = self.db.scalar(
                select(Organization.id).where(Organization.name == requested_name)
            )
            organization = Organization(
                name=(
                    requested_name
                    if name_in_use is None
                    else f"{requested_name} ({identity.subject[-8:]})"
                )
            )
            self.db.add(organization)
            self.db.flush()
            organization_id = organization.id
            role = "administrator"

        user = ProductUser(
            organization_id=organization_id,
            subject=identity.subject,
            role=role,
        )
        self.db.add(user)
        self.db.flush()
        principal = Principal(user.subject, user.organization_id, user.role)
        self.audit(
            principal,
            "workspace.identity_onboarded",
            "user",
            user.id,
            {"via_invitation": bool(invitation)},
        )
        self.db.commit()
        return self.workspace_profile(principal)

    def audit(
        self, principal: Principal, action: str, entity_type: str, entity_id: str, detail: dict
    ) -> None:
        record_audit(self.db, principal, action, entity_type, entity_id, detail)

    def workspace_profile(self, principal: Principal) -> dict[str, Any]:
        """Return only the current tenant's local identity and workspace metadata."""
        user = self.db.scalar(
            select(ProductUser).where(
                ProductUser.subject == principal.subject,
                ProductUser.organization_id == principal.organization_id,
            )
        )
        organization = self.db.get(Organization, principal.organization_id)
        if not user or not organization:
            raise PermissionError("current user is not a member of this workspace")
        role = "administrator" if self._is_workspace_administrator(principal) else "developer"
        return {
            "user": {"id": user.id, "subject": user.subject, "role": role},
            "workspace": {"id": organization.id, "name": organization.name},
        }

    def _require_workspace_admin(self, principal: Principal) -> None:
        if not self._is_workspace_administrator(principal):
            raise PermissionError("workspace administrator role required")

    def list_workspace_members(self, principal: Principal) -> list[dict[str, Any]]:
        self.workspace_profile(principal)
        users = self.db.scalars(
            select(ProductUser)
            .where(ProductUser.organization_id == principal.organization_id)
            .order_by(ProductUser.subject)
        ).all()
        return [{"subject": user.subject, "role": user.role, "state": "ACTIVE"} for user in users]

    def change_workspace_member_role(
        self, principal: Principal, subject: str, role: str
    ) -> dict[str, str]:
        self._require_workspace_admin(principal)
        if subject == principal.subject and role != principal.role:
            raise ValueError("administrators cannot change their own role")
        member = self.db.scalar(
            select(ProductUser).where(
                ProductUser.organization_id == principal.organization_id,
                ProductUser.subject == subject,
            )
        )
        if not member:
            raise KeyError("workspace member not found")
        member.role = role
        self.audit(
            principal,
            "workspace.member_role_changed",
            "user",
            member.id,
            {"subject": subject, "role": role},
        )
        self.db.commit()
        return {"subject": member.subject, "role": member.role}

    def subscription(self, principal: Principal) -> dict[str, Any]:
        self.workspace_profile(principal)
        subscription = self.db.scalar(
            select(WorkspaceSubscription).where(
                WorkspaceSubscription.organization_id == principal.organization_id
            )
        )
        if not subscription:
            subscription = WorkspaceSubscription(
                organization_id=principal.organization_id,
                limits={"plans_created": 25, "repository_analyses": 25, "execution_jobs": 10},
                trial_ends_at=datetime.now(UTC) + timedelta(days=14),
            )
            self.db.add(subscription)
            self.db.commit()
        return {
            "plan_name": subscription.plan_name,
            "state": subscription.state,
            "limits": subscription.limits,
            "trial_ends_at": subscription.trial_ends_at,
        }

    def _require_build_capacity(
        self, principal: Principal, *, in_davdeploy_account: bool = True, repository: str | None = None,
        teardown: bool = False,
    ) -> None:
        """Refuse a build over its workspace, GitHub-account or DavDeploy-wide limit (build_capacity.py).

        A teardown always runs: it stops spending, whatever the limits.
        """
        if teardown:
            return
        try:
            require_workspace_build_slot(self.db, principal.organization_id)
            owner = github_owner(repository or "")
            if owner:
                require_trial_available(self.db, principal.organization_id, {owner})
            if in_davdeploy_account:
                DAVDEPLOY_BUILD_BUDGET.require_capacity()
        except BuildCapacityError as error:
            raise SubscriptionEntitlementExceeded("build_capacity", str(error), status_code=429) from None

    def admit_subscription_operation(
        self,
        principal: Principal,
        metric: str,
        idempotency_key: str,
        *,
        quantity: int = 1,
    ) -> SubscriptionOperationAdmission:
        """Atomically enforce one workspace entitlement and claim its usage.

        The subscription row serializes claims for this organization in PostgreSQL. The
        operation's existing transaction commits the claim with its durable work, so a
        failed operation does not consume quota and a retry with the same key is free.
        Limits are cumulative from the latest subscription update; a billing/operator
        entitlement update starts the next usage window.
        """
        allowed_metrics = {"plans_created", "repository_analyses", "execution_jobs"}
        if metric not in allowed_metrics:
            raise ValueError("unknown subscription usage metric")
        if not re.fullmatch(r"[A-Za-z0-9._:-]{16,200}", idempotency_key):
            raise ValueError("subscription operation idempotency key is invalid")
        if quantity <= 0:
            raise ValueError("subscription operation quantity must be positive")

        self.workspace_profile(principal)
        subscription = self.db.scalar(
            select(WorkspaceSubscription)
            .where(WorkspaceSubscription.organization_id == principal.organization_id)
            .with_for_update()
        )
        if subscription is None:
            try:
                self.subscription(principal)
            except IntegrityError:
                # Another first request may have created the workspace's trial row.
                self.db.rollback()
            subscription = self.db.scalar(
                select(WorkspaceSubscription)
                .where(WorkspaceSubscription.organization_id == principal.organization_id)
                .with_for_update()
            )
        if subscription is None:
            raise SubscriptionEntitlementExceeded(metric, "workspace entitlement is unavailable")

        existing = self.db.scalar(
            select(SubscriptionOperationAdmission).where(
                SubscriptionOperationAdmission.organization_id == principal.organization_id,
                SubscriptionOperationAdmission.metric == metric,
                SubscriptionOperationAdmission.idempotency_key == idempotency_key,
            )
        )
        if existing is not None:
            return existing

        state = (subscription.state or "").upper()
        now = datetime.now(UTC)
        trial_ends_at = _aware(subscription.trial_ends_at)
        if state == "TRIAL":
            if trial_ends_at is None or trial_ends_at <= now:
                raise SubscriptionEntitlementExceeded(
                    metric, "workspace trial has expired", status_code=403
                )
        elif state != "ACTIVE":
            raise SubscriptionEntitlementExceeded(
                metric, "workspace subscription is not active", status_code=403
            )

        limits = subscription.limits if isinstance(subscription.limits, dict) else {}
        raw_limit = limits.get(metric)
        if isinstance(raw_limit, bool) or not isinstance(raw_limit, int) or raw_limit < 0:
            raise SubscriptionEntitlementExceeded(
                metric,
                "workspace subscription has no valid limit for this operation",
                status_code=403,
            )
        window_start = _aware(subscription.updated_at) or now
        used = self.db.scalar(
            select(func.coalesce(func.sum(SubscriptionOperationAdmission.quantity), 0)).where(
                SubscriptionOperationAdmission.organization_id == principal.organization_id,
                SubscriptionOperationAdmission.metric == metric,
                SubscriptionOperationAdmission.admitted_at >= window_start,
            )
        )
        if int(used or 0) + quantity > raw_limit:
            raise SubscriptionEntitlementExceeded(
                metric,
                "workspace "
                f"{metric.replace('_', ' ')} limit reached; update the subscription to continue",
                limit=raw_limit,
                used=int(used or 0),
            )

        admission = SubscriptionOperationAdmission(
            organization_id=principal.organization_id,
            metric=metric,
            idempotency_key=idempotency_key,
            quantity=quantity,
            admitted_at=now,
        )
        self.db.add(admission)
        self.db.flush()
        self.audit(
            principal,
            "subscription.operation_admitted",
            "workspace_subscription",
            subscription.id,
            {"metric": metric, "quantity": quantity, "limit": raw_limit},
        )
        return admission

    def set_subscription(
        self, principal: Principal, plan_name: str, state: str, limits: dict[str, int]
    ) -> dict[str, Any]:
        self._require_workspace_admin(principal)
        # A workspace must not grant itself a plan or limits. Writes are open
        # only where a deployment says so (local fixtures, a billing adapter).
        if os.getenv("DAVDEPLOY_SUBSCRIPTION_WRITES_ENABLED", "false").lower() != "true":
            raise PermissionError(
                "subscriptions are managed by DavDeploy billing, not by workspace administrators"
            )
        subscription = self.db.scalar(
            select(WorkspaceSubscription).where(
                WorkspaceSubscription.organization_id == principal.organization_id
            )
        )
        if not subscription:
            subscription = WorkspaceSubscription(organization_id=principal.organization_id)
            self.db.add(subscription)
        subscription.plan_name, subscription.state, subscription.limits = plan_name, state, limits
        self.db.flush()
        self.audit(
            principal,
            "billing.subscription_updated",
            "workspace_subscription",
            subscription.id,
            {"plan_name": plan_name, "state": state, "limits": limits},
        )
        self.db.commit()
        return self.subscription(principal)

    def create_api_credential(
        self, principal: Principal, name: str, scopes: list[str]
    ) -> dict[str, Any]:
        self._require_workspace_admin(principal)
        raw_token = f"ac_live_{secrets.token_urlsafe(32)}"
        credential = ApiCredential(
            organization_id=principal.organization_id,
            name=name,
            token_digest=hashlib.sha256(raw_token.encode()).hexdigest(),
            scopes={"items": sorted(set(scopes))},
            created_by_subject=principal.subject,
        )
        self.db.add(credential)
        self.db.flush()
        self.audit(
            principal,
            "api_credential.created",
            "api_credential",
            credential.id,
            {"name": name, "scopes": credential.scopes["items"]},
        )
        self.db.commit()
        return {
            "id": credential.id,
            "name": credential.name,
            "scopes": credential.scopes["items"],
            "token": raw_token,
            "created_at": credential.created_at,
        }

    def api_credentials(self, principal: Principal) -> list[dict[str, Any]]:
        """The workspace's API credentials, newest first; never their secrets."""
        self._require_workspace_admin(principal)
        credentials = self.db.scalars(
            select(ApiCredential)
            .where(ApiCredential.organization_id == principal.organization_id)
            .order_by(ApiCredential.created_at.desc(), ApiCredential.id.desc())
        )
        return [
            {
                "id": credential.id,
                "name": credential.name,
                "scopes": list((credential.scopes or {}).get("items", [])),
                "created_at": credential.created_at.isoformat() if credential.created_at else None,
                "revoked_at": credential.revoked_at.isoformat() if credential.revoked_at else None,
            }
            for credential in credentials
        ]

    def revoke_api_credential(self, principal: Principal, credential_id: str) -> None:
        self._require_workspace_admin(principal)
        credential = self.db.scalar(
            select(ApiCredential).where(
                ApiCredential.id == credential_id,
                ApiCredential.organization_id == principal.organization_id,
            )
        )
        if not credential:
            raise KeyError("API credential not found")
        credential.revoked_at = datetime.now(UTC)
        self.audit(principal, "api_credential.revoked", "api_credential", credential.id, {})
        self.db.commit()

    def record_usage(
        self, principal: Principal, metric: str, quantity: int = 1, source: str = "api"
    ) -> UsageRecord:
        record = UsageRecord(
            organization_id=principal.organization_id,
            metric=metric,
            quantity=quantity,
            source=source,
        )
        self.db.add(record)
        self.db.flush()
        return record

    def usage_summary(self, principal: Principal) -> list[dict[str, Any]]:
        self.workspace_profile(principal)
        records = self.db.scalars(
            select(UsageRecord)
            .where(UsageRecord.organization_id == principal.organization_id)
            .order_by(UsageRecord.created_at.desc())
            .limit(200)
        ).all()
        totals: dict[str, int] = {}
        for record in records:
            totals[record.metric] = totals.get(record.metric, 0) + record.quantity
        return [
            {"metric": metric, "quantity": quantity} for metric, quantity in sorted(totals.items())
        ]

    def model_generation_report(self, principal: Principal) -> list[dict[str, Any]]:
        """Nova plan generation success rate and cost per prompt version."""
        self.workspace_profile(principal)
        records = self.db.scalars(
            select(UsageRecord).where(
                UsageRecord.organization_id == principal.organization_id,
                UsageRecord.metric == "model_calls",
                UsageRecord.source == "model_gateway",
            )
        ).all()
        runs = []
        for record in records:
            detail = record.detail or {}
            prompt_version = detail.get("prompt_version")
            if not is_generation_prompt(prompt_version):
                continue
            runs.append(
                GenerationRun(
                    prompt_version=prompt_version,
                    succeeded="failure" not in detail,
                    attempts=_optional_int(detail.get("attempt_count")),
                    input_tokens=_optional_int(detail.get("input_tokens")),
                    output_tokens=_optional_int(detail.get("output_tokens")),
                    estimated_cost_usd=_optional_number(detail.get("estimated_cost_usd")),
                )
            )
        prices = NovaGatewayConfig.from_environment()
        return summarize_generation_runs(
            runs,
            input_price_per_million_usd=prices.input_price_per_million_usd,
            output_price_per_million_usd=prices.output_price_per_million_usd,
        )

    def add_plan_comment(self, principal: Principal, revision_id: str, body: str) -> PlanComment:
        revision = self._infrastructure_revision(principal, revision_id)
        comment = PlanComment(
            organization_id=principal.organization_id,
            revision_id=revision.id,
            author_subject=principal.subject,
            body=body,
        )
        self.db.add(comment)
        self.db.flush()
        self.audit(
            principal,
            "plan.comment_added",
            "infrastructure_plan_revision",
            revision.id,
            {"comment_id": comment.id},
        )
        self.db.commit()
        return comment

    def plan_comments(self, principal: Principal, revision_id: str) -> list[PlanComment]:
        self._infrastructure_revision(principal, revision_id)
        return list(
            self.db.scalars(
                select(PlanComment)
                .where(
                    PlanComment.organization_id == principal.organization_id,
                    PlanComment.revision_id == revision_id,
                )
                .order_by(PlanComment.created_at)
            ).all()
        )

    def create_support_ticket(
        self,
        principal: Principal,
        subject: str,
        body: str,
        deployment_reference: dict[str, str] | None = None,
    ) -> SupportTicket:
        safe_reference = None
        if deployment_reference is not None:
            reference_kind = deployment_reference.get("kind")
            reference_id = deployment_reference.get("id")
            reference_model = {
                "cloud_execution_run": CloudExecutionRun,
                "generated_plan_apply_run": GeneratedPlanApplyRun,
            }.get(reference_kind)
            if not reference_model or not reference_id:
                raise ValueError("deployment reference is invalid")
            exists = self.db.scalar(
                select(reference_model.id).where(
                    reference_model.id == reference_id,
                    reference_model.organization_id == principal.organization_id,
                )
            )
            if not exists:
                raise PermissionError("deployment reference not found in this workspace")
            safe_reference = {"kind": reference_kind, "id": reference_id}
            body = f"{body.rstrip()}\n\nDavDeploy deployment reference: {reference_kind}:{reference_id}"
        ticket = SupportTicket(
            organization_id=principal.organization_id,
            subject=subject,
            body=body,
            created_by_subject=principal.subject,
        )
        self.db.add(ticket)
        self.db.flush()
        self.audit(
            principal,
            "support.ticket_created",
            "support_ticket",
            ticket.id,
            {"subject": subject, "deployment_reference": safe_reference},
        )
        self.db.commit()
        return ticket

    @staticmethod
    def _support_ticket_response(ticket: SupportTicket) -> dict[str, Any]:
        return {
            "id": ticket.id,
            "subject": ticket.subject,
            "body": ticket.body,
            "state": ticket.state,
            "created_by_subject": ticket.created_by_subject,
            "created_at": ticket.created_at,
        }

    def support_tickets(self, principal: Principal) -> list[dict[str, Any]]:
        statement = select(SupportTicket).where(
            SupportTicket.organization_id == principal.organization_id
        )
        if not self._is_workspace_administrator(principal):
            statement = statement.where(SupportTicket.created_by_subject == principal.subject)
        return [
            self._support_ticket_response(ticket)
            for ticket in self.db.scalars(statement.order_by(SupportTicket.created_at.desc()))
        ]

    def update_support_ticket_state(
        self, principal: Principal, ticket_id: str, state: str
    ) -> dict[str, Any]:
        if not self._is_workspace_administrator(principal):
            raise PermissionError("workspace administrator required to update support tickets")
        ticket = self.db.scalar(
            select(SupportTicket).where(
                SupportTicket.id == ticket_id,
                SupportTicket.organization_id == principal.organization_id,
            )
        )
        if not ticket:
            raise KeyError("support ticket not found")
        ticket.state = state
        self.audit(
            principal,
            "support.ticket_state_updated",
            "support_ticket",
            ticket.id,
            {"state": state},
        )
        self.db.commit()
        return self._support_ticket_response(ticket)

    def request_data_lifecycle(self, principal: Principal, request_type: str) -> dict[str, Any]:
        self._require_workspace_admin(principal)
        if request_type not in {"EXPORT", "DELETE"}:
            raise ValueError("request type must be EXPORT or DELETE")
        request = DataLifecycleRequest(
            organization_id=principal.organization_id,
            request_type=request_type,
            requested_by_subject=principal.subject,
            state="AWAITING_CONFIRMATION" if request_type == "DELETE" else "REQUESTED",
            detail=(
                {"confirmation_phrase": f"DELETE {self._organization_name(principal)}"}
                if request_type == "DELETE"
                else {}
            ),
        )
        self.db.add(request)
        self.db.flush()
        self.audit(
            principal,
            "data_lifecycle.requested",
            "data_lifecycle_request",
            request.id,
            {"request_type": request_type},
        )
        self.db.commit()
        if request_type == "EXPORT":
            self._wake_worker("customer_data_export", request.id)
        return self._data_lifecycle_request_view(request)

    def _organization_name(self, principal: Principal) -> str:
        organization = self.db.get(Organization, principal.organization_id)
        if organization is None:
            raise KeyError("workspace not found")
        return organization.name

    def confirm_data_lifecycle_delete(
        self, principal: Principal, request_id: str, confirmation_phrase: str
    ) -> dict[str, Any]:
        self._require_workspace_admin(principal)
        request = self.db.scalar(
            select(DataLifecycleRequest).where(
                DataLifecycleRequest.id == request_id,
                DataLifecycleRequest.organization_id == principal.organization_id,
                DataLifecycleRequest.request_type == "DELETE",
            )
        )
        if request is None:
            raise KeyError("workspace deletion request not found")
        detail = request.detail if isinstance(request.detail, dict) else {}
        if request.state in {"CONFIRMED", "PROCESSING"}:
            self._wake_worker("customer_data_delete", request.id)
            return self._data_lifecycle_request_view(request)
        if request.state == "COMPLETED":
            return self._data_lifecycle_request_view(request)
        expected_phrase = detail.get("confirmation_phrase")
        if not isinstance(expected_phrase, str) or not secrets.compare_digest(
            confirmation_phrase.encode("utf-8"), expected_phrase.encode("utf-8")
        ):
            raise ValueError("workspace deletion confirmation did not match")
        if request.state != "AWAITING_CONFIRMATION":
            raise ValueError("workspace deletion request is no longer awaiting confirmation")
        request.state = "CONFIRMED"
        request.detail = {
            **detail,
            "confirmation_phrase": None,
            "confirmed_at": datetime.now(UTC).isoformat(),
            "confirmed_by_subject": principal.subject,
        }
        self.audit(
            principal,
            "data_lifecycle.delete_confirmed",
            "data_lifecycle_request",
            request.id,
            {"scope_version": 1},
        )
        self.db.commit()
        self._wake_worker("customer_data_delete", request.id)
        return self._data_lifecycle_request_view(request)

    def run_next_data_lifecycle_export(self) -> bool:
        """Build one bounded export and publish it to the private, expiring export bucket."""
        now = datetime.now(UTC)
        candidates = self.db.scalars(
            select(DataLifecycleRequest)
            .where(
                DataLifecycleRequest.request_type == "EXPORT",
                DataLifecycleRequest.state.in_(("REQUESTED", "PROCESSING")),
            )
            .order_by(DataLifecycleRequest.created_at, DataLifecycleRequest.id)
            .limit(25)
            .with_for_update(skip_locked=True)
        ).all()
        request = None
        for candidate in candidates:
            detail = candidate.detail if isinstance(candidate.detail, dict) else {}
            expiry_text = detail.get("claim_expires_at")
            try:
                expired = not expiry_text or datetime.fromisoformat(expiry_text) <= now
            except (TypeError, ValueError):
                expired = True
            if candidate.state == "REQUESTED" or expired:
                request = candidate
                break
        if request is None:
            self.db.rollback()
            return False

        claim_token = secrets.token_hex(24)
        request.state = "PROCESSING"
        request.detail = {
            **(request.detail if isinstance(request.detail, dict) else {}),
            "attempt": int((request.detail or {}).get("attempt", 0)) + 1
            if isinstance(request.detail, dict)
            else 1,
            "claim_token": claim_token,
            "claim_expires_at": (now + timedelta(minutes=EXPORT_CLAIM_MINUTES)).isoformat(),
        }
        request_id = request.id
        organization_id = request.organization_id
        self.db.commit()

        try:
            export = upload_organization_export(
                self.db,
                organization_id=organization_id,
                request_id=request_id,
            )
        except Exception as error:  # noqa: BLE001 - persist a redacted result for any provider error
            self.db.rollback()
            current = self.db.get(DataLifecycleRequest, request_id)
            if current is None:
                return True
            current_detail = current.detail if isinstance(current.detail, dict) else {}
            if current_detail.get("claim_token") == claim_token:
                failure_code = self._data_export_failure_code(error)
                attempt = int(current_detail.get("attempt", 1))
                permanent = failure_code in {
                    "EXPORT_SIZE_LIMIT_EXCEEDED",
                    "EXPORT_STORAGE_NOT_CONFIGURED",
                }
                should_retry = not permanent and attempt < MAX_EXPORT_ATTEMPTS
                current.state = "REQUESTED" if should_retry else "FAILED"
                current.detail = {
                    **current_detail,
                    "claim_token": None,
                    "claim_expires_at": None,
                    "failure_code": failure_code,
                }
                self.audit(
                    Principal("davdeploy-data-export-worker", organization_id, "operator"),
                    "data_lifecycle.export_retry_scheduled"
                    if should_retry
                    else "data_lifecycle.export_failed",
                    "data_lifecycle_request",
                    request_id,
                    {"failure_code": failure_code, "attempt": attempt},
                )
                self.db.commit()
                if should_retry:
                    raise RuntimeError(
                        f"customer data export {request_id} needs a retry"
                    ) from None
            return True

        current = self.db.get(DataLifecycleRequest, request_id)
        if current is None:
            return True
        current_detail = current.detail if isinstance(current.detail, dict) else {}
        if current_detail.get("claim_token") != claim_token:
            self.db.rollback()
            return True
        current.state = "READY"
        current.detail = {
            **current_detail,
            "claim_token": None,
            "claim_expires_at": None,
            "export": export,
        }
        self.audit(
            Principal("davdeploy-data-export-worker", organization_id, "operator"),
            "data_lifecycle.export_ready",
            "data_lifecycle_request",
            request_id,
            {"sha256": export["sha256"], "byte_count": export["byte_count"]},
        )
        self.db.commit()
        return True

    def run_next_data_lifecycle_delete(self) -> bool:
        """Delete one explicitly confirmed workspace using the recorded exact object inventory."""
        now = datetime.now(UTC)
        candidates = self.db.scalars(
            select(DataLifecycleRequest)
            .where(
                DataLifecycleRequest.request_type == "DELETE",
                DataLifecycleRequest.state.in_(("CONFIRMED", "PROCESSING")),
            )
            .order_by(DataLifecycleRequest.created_at, DataLifecycleRequest.id)
            .limit(25)
            .with_for_update(skip_locked=True)
        ).all()
        request = None
        for candidate in candidates:
            detail = candidate.detail if isinstance(candidate.detail, dict) else {}
            claim_expiry = detail.get("claim_expires_at")
            try:
                lease_expired = not claim_expiry or datetime.fromisoformat(claim_expiry) <= now
            except (TypeError, ValueError):
                lease_expired = True
            if candidate.state == "CONFIRMED" or (
                candidate.state == "PROCESSING" and lease_expired
            ):
                request = candidate
                break
        if request is None:
            self.db.rollback()
            return False

        now = datetime.now(UTC)
        claim_token = secrets.token_hex(24)
        detail = request.detail if isinstance(request.detail, dict) else {}
        attempt = int(detail.get("attempt", 0)) + 1
        request.state = "PROCESSING"
        request.detail = {
            **detail,
            "attempt": attempt,
            "claim_token": claim_token,
            "claim_expires_at": (now + timedelta(minutes=5)).isoformat(),
        }
        request_id = request.id
        organization_id = request.organization_id
        self.db.commit()

        try:
            delete_organization_rows(
                self.db,
                organization_id=organization_id,
                lifecycle_request_id=request_id,
                claim_token=claim_token,
            )
        except Exception as error:
            self.db.rollback()
            current = self.db.get(DataLifecycleRequest, request_id)
            if current is None:
                return True
            current_detail = current.detail if isinstance(current.detail, dict) else {}
            if current_detail.get("claim_token") != claim_token:
                self.db.rollback()
                return True
            permanent = isinstance(error, DeletionInventoryIncomplete)
            should_retry = not permanent and attempt < 3
            current.state = "CONFIRMED" if should_retry else "FAILED"
            current.detail = {
                **current_detail,
                "claim_token": None,
                "claim_expires_at": None,
                "failure_code": "DELETE_INVENTORY_INCOMPLETE"
                if permanent
                else "DELETE_PROCESSING_FAILED",
            }
            failure_code = (
                "DELETE_INVENTORY_INCOMPLETE"
                if permanent
                else "DELETE_PROCESSING_FAILED"
            )
            self.audit(
                Principal("davdeploy-data-delete-worker", organization_id, "operator"),
                "data_lifecycle.delete_retry_scheduled"
                if should_retry
                else "data_lifecycle.delete_failed",
                "data_lifecycle_request",
                request_id,
                {"attempt": attempt, "failure_code": failure_code},
            )
            self.db.commit()
            if should_retry:
                raise RuntimeError(f"workspace deletion {request_id} will be retried") from error
            return True
        return True

    @staticmethod
    def _data_export_failure_code(error: Exception) -> str:
        if isinstance(error, ExportLimitExceeded):
            return "EXPORT_SIZE_LIMIT_EXCEEDED"
        if isinstance(error, RuntimeError) and "not configured" in str(error):
            return "EXPORT_STORAGE_NOT_CONFIGURED"
        return "EXPORT_STORAGE_ERROR"

    def data_lifecycle_export_download(
        self, principal: Principal, request_id: str
    ) -> dict[str, Any]:
        self._require_workspace_admin(principal)
        request = self.db.scalar(
            select(DataLifecycleRequest).where(
                DataLifecycleRequest.id == request_id,
                DataLifecycleRequest.organization_id == principal.organization_id,
                DataLifecycleRequest.request_type == "EXPORT",
            )
        )
        if request is None:
            raise KeyError("data export request not found")
        detail = request.detail if isinstance(request.detail, dict) else {}
        export = detail.get("export") if isinstance(detail.get("export"), dict) else {}
        if request.state != "READY" or not export:
            raise ValueError("workspace export is not ready")
        try:
            expires_at = datetime.fromisoformat(export["expires_at"])
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError("workspace export has expired; submit a new request") from error
        if expires_at <= datetime.now(UTC):
            raise ValueError("workspace export has expired; submit a new request")
        bucket = os.getenv("DAVDEPLOY_CUSTOMER_DATA_EXPORT_BUCKET", "").strip()
        bucket_owner = os.getenv("DAVDEPLOY_CUSTOMER_DATA_EXPORT_BUCKET_OWNER", "").strip()
        expected_key = export_object_key(principal.organization_id, request.id)
        if not bucket or export.get("bucket") != bucket or export.get("key") != expected_key:
            raise ValueError("workspace export is unavailable; contact support")
        version_id = export.get("version_id")
        sha256 = export.get("sha256")
        byte_count = export.get("byte_count")
        if (
            not isinstance(version_id, str)
            or not version_id
            or not isinstance(sha256, str)
            or not isinstance(byte_count, int)
            or byte_count < 0
        ):
            raise ValueError("workspace export is unavailable; contact support")
        try:
            download = create_download_url(
                bucket=bucket,
                key=expected_key,
                sha256=sha256,
                byte_count=byte_count,
                version_id=version_id,
                expected_bucket_owner=bucket_owner,
            )
        except Exception as error:
            raise ValueError("workspace export is unavailable; contact support") from error
        self.audit(
            principal,
            "data_lifecycle.export_download_link_created",
            "data_lifecycle_request",
            request.id,
            {"expires_at": download["expires_at"]},
        )
        self.db.commit()
        return {"request_id": request.id, **download}

    def data_lifecycle_requests(self, principal: Principal) -> list[dict[str, Any]]:
        self._require_workspace_admin(principal)
        requests = self.db.scalars(
            select(DataLifecycleRequest)
            .where(DataLifecycleRequest.organization_id == principal.organization_id)
            .order_by(DataLifecycleRequest.created_at.desc(), DataLifecycleRequest.id.desc())
        ).all()
        return [self._data_lifecycle_request_view(request) for request in requests]

    @staticmethod
    def _data_lifecycle_request_view(request: DataLifecycleRequest) -> dict[str, Any]:
        detail = request.detail if isinstance(request.detail, dict) else {}
        export = detail.get("export") if isinstance(detail.get("export"), dict) else {}
        return {
            "id": request.id,
            "request_type": request.request_type,
            "state": request.state,
            "created_at": request.created_at.isoformat() if request.created_at else None,
            "failure_code": detail.get("failure_code"),
            "confirmation_phrase": detail.get("confirmation_phrase"),
            "deletion": (
                {
                    "completed_at": detail.get("completed_at"),
                    "rows_deleted": detail.get("rows_deleted"),
                    "object_versions_deleted": detail.get("object_versions_deleted"),
                    "secrets_deleted": detail.get("secrets_deleted"),
                    "retained_exceptions": detail.get("retained_exceptions", []),
                }
                if request.request_type == "DELETE" and detail.get("completed") is True
                else None
            ),
            **(
                {
                    "export": {
                        "sha256": export.get("sha256"),
                        "byte_count": export.get("byte_count"),
                        "expires_at": export.get("expires_at"),
                        "format_version": export.get("format_version"),
                    }
                }
                if export
                else {}
            ),
        }

    def workspace_dashboard(self, principal: Principal) -> dict[str, Any]:
        """Tenant-scoped dashboard data. Developers see their plans; admins see workspace plans."""
        profile = self.workspace_profile(principal)
        is_admin = self._is_workspace_administrator(principal)
        projects = self.db.scalars(
            select(Project)
            .where(Project.organization_id == principal.organization_id)
            .order_by(Project.created_at.desc())
        ).all()
        connections = self.db.scalars(
            select(CloudConnection)
            .where(CloudConnection.organization_id == principal.organization_id)
            .order_by(CloudConnection.created_at.desc())
        ).all()
        revisions_query = (
            select(InfrastructurePlanRevision, InfrastructurePlan)
            .join(
                InfrastructurePlan,
                InfrastructurePlan.id == InfrastructurePlanRevision.infrastructure_plan_id,
            )
            .where(InfrastructurePlanRevision.organization_id == principal.organization_id)
            .order_by(InfrastructurePlanRevision.created_at.desc())
        )
        if not is_admin:
            revisions_query = revisions_query.where(
                InfrastructurePlan.creator_subject == principal.subject
            )
        revisions = self.db.execute(revisions_query.limit(20)).all()
        project_names = {project.id: project.name for project in projects}
        activities = self.db.scalars(
            select(AuditEvent)
            .where(AuditEvent.organization_id == principal.organization_id)
            .order_by(AuditEvent.created_at.desc())
            .limit(12)
        ).all()
        pending_count = 0
        if is_admin:
            pending_count = len(
                self.db.scalars(
                    select(InfrastructurePlanRevision.id).where(
                        InfrastructurePlanRevision.organization_id == principal.organization_id,
                        InfrastructurePlanRevision.state == InfrastructurePlanState.SUBMITTED,
                    )
                ).all()
            )
        return {
            **profile,
            "projects": [
                {"id": project.id, "name": project.name, "repository_url": project.repository_url}
                for project in projects
            ],
            "cloud_connections": [
                {
                    "id": connection.id,
                    "display_name": connection.display_name,
                    "provider": connection.provider,
                    "account_id": connection.account_id,
                    "setup_state": connection.setup_state,
                }
                for connection in connections
            ],
            "plans": [
                {
                    "id": revision.id,
                    "plan_id": plan.id,
                    "project_id": plan.project_id,
                    "project_name": project_names.get(plan.project_id),
                    "title": plan.title,
                    "revision": revision.revision_number,
                    "state": revision.state,
                    "creator_subject": plan.creator_subject,
                    "created_at": revision.created_at.isoformat() if revision.created_at else None,
                }
                for revision, plan in revisions
            ],
            "pending_approval_count": pending_count,
            "recent_activity": [
                {
                    "id": event.id,
                    "action": event.action,
                    "entity_type": event.entity_type,
                    "entity_id": event.entity_id,
                    "at": event.created_at.isoformat() if event.created_at else None,
                }
                for event in activities
            ],
        }

    def workspace_settings(self, principal: Principal) -> dict[str, Any]:
        """Everything the Settings page shows, with the same rules as the separate lists.

        Six requests at once started several API instances, each about three seconds slow.
        """
        members = self.list_workspace_members(principal)
        administrator = self._is_workspace_administrator(principal)
        return {
            "members": members,
            "invitations": self.invitations.list_for_workspace(principal) if administrator else [],
            "credentials": self.api_credentials(principal) if administrator else [],
            "usage": self.usage_summary(principal),
            "data_lifecycle": self.data_lifecycle_requests(principal) if administrator else [],
            "support_tickets": self.support_tickets(principal),
        }

    def workspace_plan_history(
        self, principal: Principal, *, offset: int = 0, limit: int = 10
    ) -> dict[str, Any]:
        """One page of projects, newest first, each with its plans and their latest runs.

        The History page reads this in one request. Asking per project took three requests
        each, which passed the edge's per-address limit and the API's concurrency.
        """
        self.workspace_profile(principal)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 10:
            raise ValueError("plan history page size must be between 1 and 10 projects")
        if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
            raise ValueError("plan history offset must be zero or more")
        owned = Project.organization_id == principal.organization_id
        total = self.db.scalar(select(func.count()).select_from(Project).where(owned)) or 0
        projects = self.db.scalars(
            select(Project)
            .where(owned)
            .order_by(Project.created_at.desc(), Project.id.desc())
            .offset(offset)
            .limit(limit)
        ).all()
        return {
            "total_projects": total,
            "projects": [
                {
                    "project": {"id": project.id, "name": project.name},
                    "revisions": self.customer_plan_revision_history(principal, project.id),
                    "plan_runs": self.generated_plan_run_history(principal, project.id, limit=100),
                    "apply_runs": self.generated_plan_apply_run_history(
                        principal, project.id, limit=100
                    ),
                }
                for project in projects
            ],
        }

    def customer_plan_revision_history(
        self,
        principal: Principal,
        project_id: str,
        *,
        limit: int = 20,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        """List bounded, customer-safe plan revision summaries for one project."""
        project = self._project(principal, project_id)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValueError("plan history page size must be between 1 and 100")

        visible = [
            InfrastructurePlanRevision.organization_id == principal.organization_id,
            InfrastructurePlan.organization_id == principal.organization_id,
            InfrastructurePlan.project_id == project.id,
        ]
        if not self._is_workspace_administrator(principal):
            visible.append(InfrastructurePlan.creator_subject == principal.subject)

        query = (
            select(InfrastructurePlanRevision.id)
            .join(
                InfrastructurePlan,
                InfrastructurePlan.id == InfrastructurePlanRevision.infrastructure_plan_id,
            )
            .where(*visible)
        )
        if cursor is not None:
            try:
                canonical_cursor = str(uuid.UUID(cursor))
            except (AttributeError, TypeError, ValueError):
                raise ValueError("plan history cursor is invalid") from None
            anchor = self.db.execute(
                select(InfrastructurePlanRevision, InfrastructurePlan)
                .join(
                    InfrastructurePlan,
                    InfrastructurePlan.id == InfrastructurePlanRevision.infrastructure_plan_id,
                )
                .where(*visible, InfrastructurePlanRevision.id == canonical_cursor)
            ).first()
            if anchor is None:
                raise PermissionError("plan history cursor is not visible")
            anchor_revision = anchor[0]
            query = query.where(
                or_(
                    InfrastructurePlanRevision.created_at < anchor_revision.created_at,
                    and_(
                        InfrastructurePlanRevision.created_at == anchor_revision.created_at,
                        InfrastructurePlanRevision.id < anchor_revision.id,
                    ),
                )
            )

        selected_ids = list(
            self.db.scalars(
                query.order_by(
                    InfrastructurePlanRevision.created_at.desc(),
                    InfrastructurePlanRevision.id.desc(),
                ).limit(limit + 1)
            )
        )
        has_more = len(selected_ids) > limit
        page = self._revisions_with_plans(principal.organization_id, selected_ids[:limit])
        return {
            "project_id": project.id,
            "items": [
                {
                    "id": revision.id,
                    "plan_id": plan.id,
                    "project_id": plan.project_id,
                    "title": plan.title,
                    "revision": revision.revision_number,
                    "state": revision.state,
                    "content_digest": revision.content_digest,
                    "created_at": revision.created_at.isoformat() if revision.created_at else None,
                    "submitted_at": (
                        revision.submitted_at.isoformat() if revision.submitted_at else None
                    ),
                }
                for revision, plan in page
            ],
            "next_cursor": page[-1][0].id if has_more and page else None,
        }

    def pending_infrastructure_plan_revisions(self, principal: Principal) -> list[dict[str, Any]]:
        if not self._is_workspace_administrator(principal):
            raise PermissionError("workspace administrator role required for pending approvals")
        rows = self._admin_infrastructure_revision_rows(
            principal, InfrastructurePlanState.SUBMITTED
        )
        return self._admin_plan_queue_items(rows)

    def admin_infrastructure_plan_revisions(
        self, principal: Principal, state: str | None = None
    ) -> list[dict[str, Any]]:
        if not self._is_workspace_administrator(principal):
            raise PermissionError("workspace administrator role required for plan review")
        normalized: InfrastructurePlanState | None = None
        self_approved_only = False
        if state:
            state_key = state.upper()
            if state_key == "SELF_APPROVED":
                normalized = InfrastructurePlanState.APPROVED
                self_approved_only = True
            else:
                normalized = InfrastructurePlanState(state_key)
        rows = self._admin_infrastructure_revision_rows(principal, normalized)
        items = self._admin_plan_queue_items(rows)
        if self_approved_only:
            return [item for item in items if item["is_self_approval"]]
        return items

    def _admin_infrastructure_revision_rows(
        self, principal: Principal, state: InfrastructurePlanState | None
    ) -> list[tuple[InfrastructurePlanRevision, InfrastructurePlan]]:
        statement = (
            select(InfrastructurePlanRevision.id)
            .where(InfrastructurePlanRevision.organization_id == principal.organization_id)
            .order_by(
                InfrastructurePlanRevision.created_at.desc(), InfrastructurePlanRevision.id.desc()
            )
            .limit(ADMIN_PLAN_QUEUE_LIMIT)
        )
        if state:
            statement = statement.where(InfrastructurePlanRevision.state == state)
        return self._revisions_with_plans(
            principal.organization_id, list(self.db.scalars(statement))
        )

    def _revisions_with_plans(
        self, organization_id: str, revision_ids: list[str]
    ) -> list[tuple[InfrastructurePlanRevision, InfrastructurePlan]]:
        """Load revisions with their plans in id order, a few full rows per query.

        The hosted Aurora Data API refuses any single result over 1 MiB, and
        every revision carries its whole plan document.
        """
        rows: list[tuple[InfrastructurePlanRevision, InfrastructurePlan]] = []
        for start in range(0, len(revision_ids), ADMIN_PLAN_QUEUE_BATCH):
            batch = revision_ids[start : start + ADMIN_PLAN_QUEUE_BATCH]
            loaded = {
                revision.id: (revision, plan)
                for revision, plan in self.db.execute(
                    select(InfrastructurePlanRevision, InfrastructurePlan)
                    .join(
                        InfrastructurePlan,
                        InfrastructurePlan.id
                        == InfrastructurePlanRevision.infrastructure_plan_id,
                    )
                    .where(
                        InfrastructurePlanRevision.organization_id == organization_id,
                        InfrastructurePlanRevision.id.in_(batch),
                    )
                ).all()
            }
            rows.extend(loaded[revision_id] for revision_id in batch if revision_id in loaded)
        return rows

    def _admin_plan_queue_items(
        self, rows: list[tuple[InfrastructurePlanRevision, InfrastructurePlan]]
    ) -> list[dict[str, Any]]:
        """Describe a queue with one query for its decisions and one for its project names."""
        if not rows:
            return []
        decisions = {
            decision.revision_id: decision
            for decision in self.db.scalars(
                select(InfrastructurePlanDecisionRecord).where(
                    InfrastructurePlanDecisionRecord.revision_id.in_(
                        [revision.id for revision, _ in rows]
                    )
                )
            )
        }
        names = {
            project_id: name
            for project_id, name in self.db.execute(
                select(Project.id, Project.name).where(
                    Project.id.in_(sorted({plan.project_id for _, plan in rows}))
                )
            )
        }
        return [
            self._admin_plan_queue_item(
                revision, plan, decisions.get(revision.id), names.get(plan.project_id)
            )
            for revision, plan in rows
        ]

    @staticmethod
    def _admin_plan_queue_item(
        revision: InfrastructurePlanRevision,
        plan: InfrastructurePlan,
        decision: InfrastructurePlanDecisionRecord | None,
        project_name: str | None,
    ) -> dict[str, Any]:
        content = revision.content or {}
        target = content.get("target") or {}
        application = content.get("application_analysis") or {}
        policy = content.get("policy_findings") or {}
        return {
            "id": revision.id,
            "plan_id": plan.id,
            "project_id": plan.project_id,
            "project_name": project_name,
            "created_at": revision.created_at.isoformat() if revision.created_at else None,
            "title": plan.title,
            "revision": revision.revision_number,
            "state": revision.state,
            "creator_subject": plan.creator_subject,
            "repository": application.get("repository"),
            "branch": application.get("branch"),
            "aws_account_id": target.get("account_id"),
            "region": target.get("region"),
            "content_digest": revision.content_digest,
            "policy_result": policy.get("result"),
            "is_self_approval": bool(decision and decision.is_self_approval),
            "decision": decision.decision if decision else None,
            "submitted_at": revision.submitted_at.isoformat() if revision.submitted_at else None,
            "decided_at": decision.decided_at.isoformat()
            if decision and decision.decided_at
            else None,
            "not_deployed": True,
        }

    def create_project(
        self,
        principal: Principal,
        name: str,
        repository_url: str | None,
        repository_branch: str | None = None,
    ) -> Project:
        project = Project(
            organization_id=principal.organization_id, name=name, repository_url=repository_url
        )
        self.db.add(project)
        try:
            self.db.flush()
        except IntegrityError:
            # Names are unique per workspace (uq_project_org_name); say so instead of failing.
            self.db.rollback()
            raise ValueError("a project with this name already exists in this workspace") from None
        if repository_url:
            self.db.add(
                RepositoryConnection(
                    organization_id=principal.organization_id,
                    project_id=project.id,
                    provider="github",
                    repository_url=repository_url,
                    selected_branch=repository_branch,
                )
            )
        self.audit(principal, "project.created", "project", project.id, {"name": name})
        self.db.commit()
        return project

    @staticmethod
    def _is_workspace_administrator(principal: Principal) -> bool:
        # "operator" is the current local fixture name. "administrator" is the product role.
        return principal.role in {"operator", "administrator"}

    def create_infrastructure_plan(
        self,
        principal: Principal,
        project_id: str,
        title: str,
        content: dict[str, Any],
    ) -> InfrastructurePlanRevision:
        """Create a customer-facing DRAFT. It cannot deploy infrastructure."""
        project = self._project(principal, project_id)
        plan = InfrastructurePlan(
            organization_id=principal.organization_id,
            project_id=project.id,
            creator_subject=principal.subject,
            title=title,
        )
        self.db.add(plan)
        self.db.flush()
        revision = self._new_infrastructure_plan_revision(plan, principal, content, 1)
        self.audit(
            principal,
            "infrastructure_plan.draft_created",
            "infrastructure_plan_revision",
            revision.id,
            {
                "plan_id": plan.id,
                "revision": revision.revision_number,
                "digest": revision.content_digest,
            },
        )
        self.db.commit()
        return revision

    def revise_infrastructure_plan(
        self, principal: Principal, plan_id: str, content: dict[str, Any]
    ) -> InfrastructurePlanRevision:
        plan = self._infrastructure_plan(principal, plan_id)
        if plan.creator_subject != principal.subject:
            raise PermissionError("only the plan creator can create a revised draft")
        previous = self.db.scalar(
            select(InfrastructurePlanRevision)
            .where(InfrastructurePlanRevision.infrastructure_plan_id == plan.id)
            .order_by(InfrastructurePlanRevision.revision_number.desc())
            .limit(1)
        )
        if not previous or previous.state not in {
            InfrastructurePlanState.DRAFT,
            InfrastructurePlanState.REJECTED,
            InfrastructurePlanState.APPROVED,
        }:
            raise ValueError("a revision can be created only from a draft, rejected or approved plan")
        revision = self._new_infrastructure_plan_revision(
            plan, principal, content, previous.revision_number + 1
        )
        self.audit(
            principal,
            "infrastructure_plan.revised",
            "infrastructure_plan_revision",
            revision.id,
            {
                "plan_id": plan.id,
                "revision": revision.revision_number,
                "digest": revision.content_digest,
            },
        )
        self.db.commit()
        return revision

    def revise_infrastructure_plan_constraints(
        self,
        principal: Principal,
        plan_id: str,
        constraints: dict[str, Any],
    ) -> InfrastructurePlanRevision:
        plan = self._infrastructure_plan(principal, plan_id)
        if plan.creator_subject != principal.subject:
            raise PermissionError("only the plan creator can create a revised draft")
        previous = self.db.scalar(
            select(InfrastructurePlanRevision)
            .where(InfrastructurePlanRevision.infrastructure_plan_id == plan.id)
            .order_by(InfrastructurePlanRevision.revision_number.desc())
            .limit(1)
        )
        if not previous:
            raise ValueError("plan has no revision to update")
        if previous.state not in {
            InfrastructurePlanState.DRAFT,
            InfrastructurePlanState.REJECTED,
            InfrastructurePlanState.APPROVED,
        }:
            raise ValueError("a revision can be created only from a draft, rejected or approved plan")
        updated = self._content_with_constraint_updates(previous.content, constraints)
        revision = self.revise_infrastructure_plan(principal, plan_id, updated)
        self.audit(
            principal,
            "infrastructure_plan.constraints_updated",
            "infrastructure_plan_revision",
            revision.id,
            {
                "plan_id": plan.id,
                "revision": revision.revision_number,
                "changed": sorted(
                    key for key, value in constraints.items() if value not in (None, [], {})
                ),
            },
        )
        self.db.commit()
        return revision

    @staticmethod
    def _content_with_constraint_updates(
        content: dict[str, Any], constraints: dict[str, Any]
    ) -> dict[str, Any]:
        updated = json.loads(json.dumps(content))
        workload = updated.setdefault("application_analysis", {}).setdefault("workload_spec", {})
        target = updated.setdefault("target", {})
        summary = updated.setdefault("summary", {})
        previous_constraints = updated.get("user_constraints", {})
        next_constraints = {**previous_constraints}

        if constraints.get("monthly_budget_usd") is not None:
            workload["monthly_budget_usd"] = constraints["monthly_budget_usd"]
            next_constraints["monthly_budget_usd"] = constraints["monthly_budget_usd"]
        if "pricing_usage_assumptions" in constraints:
            usage_assumptions = constraints["pricing_usage_assumptions"]
            if usage_assumptions is None:
                workload.pop("pricing_usage_assumptions", None)
                next_constraints.pop("pricing_usage_assumptions", None)
            else:
                workload["pricing_usage_assumptions"] = usage_assumptions
                next_constraints["pricing_usage_assumptions"] = usage_assumptions
        if "sqs_pricing_usage_assumptions" in constraints:
            usage_assumptions = constraints["sqs_pricing_usage_assumptions"]
            if usage_assumptions is None:
                workload.pop("sqs_pricing_usage_assumptions", None)
                next_constraints.pop("sqs_pricing_usage_assumptions", None)
            else:
                workload["sqs_pricing_usage_assumptions"] = usage_assumptions
                next_constraints["sqs_pricing_usage_assumptions"] = usage_assumptions
        if "rds_pricing_usage_assumptions" in constraints:
            usage_assumptions = constraints["rds_pricing_usage_assumptions"]
            if usage_assumptions is None:
                workload.pop("rds_pricing_usage_assumptions", None)
                next_constraints.pop("rds_pricing_usage_assumptions", None)
            else:
                workload["rds_pricing_usage_assumptions"] = usage_assumptions
                next_constraints["rds_pricing_usage_assumptions"] = usage_assumptions
        if "serverless_pricing_usage_assumptions" in constraints:
            usage_assumptions = constraints["serverless_pricing_usage_assumptions"]
            if usage_assumptions is None:
                workload.pop("serverless_pricing_usage_assumptions", None)
                next_constraints.pop("serverless_pricing_usage_assumptions", None)
            else:
                workload["serverless_pricing_usage_assumptions"] = usage_assumptions
                next_constraints["serverless_pricing_usage_assumptions"] = usage_assumptions
        if "dynamodb_pricing_usage_assumptions" in constraints:
            usage_assumptions = constraints["dynamodb_pricing_usage_assumptions"]
            if usage_assumptions is None:
                workload.pop("dynamodb_pricing_usage_assumptions", None)
                next_constraints.pop("dynamodb_pricing_usage_assumptions", None)
            else:
                workload["dynamodb_pricing_usage_assumptions"] = usage_assumptions
                next_constraints["dynamodb_pricing_usage_assumptions"] = usage_assumptions
        if "vpc_pricing_usage_assumptions" in constraints:
            usage_assumptions = constraints["vpc_pricing_usage_assumptions"]
            if usage_assumptions is None:
                workload.pop("vpc_pricing_usage_assumptions", None)
                next_constraints.pop("vpc_pricing_usage_assumptions", None)
            else:
                workload["vpc_pricing_usage_assumptions"] = usage_assumptions
                next_constraints["vpc_pricing_usage_assumptions"] = usage_assumptions
        if "batch_pricing_usage_assumptions" in constraints:
            usage_assumptions = constraints["batch_pricing_usage_assumptions"]
            if usage_assumptions is None:
                workload.pop("batch_pricing_usage_assumptions", None)
                next_constraints.pop("batch_pricing_usage_assumptions", None)
            else:
                workload["batch_pricing_usage_assumptions"] = usage_assumptions
                next_constraints["batch_pricing_usage_assumptions"] = usage_assumptions
        if "ecr_pricing_usage_assumptions" in constraints:
            usage_assumptions = constraints["ecr_pricing_usage_assumptions"]
            if usage_assumptions is None:
                workload.pop("ecr_pricing_usage_assumptions", None)
                next_constraints.pop("ecr_pricing_usage_assumptions", None)
            else:
                workload["ecr_pricing_usage_assumptions"] = usage_assumptions
                next_constraints["ecr_pricing_usage_assumptions"] = usage_assumptions
        if "ecs_express_pricing_usage_assumptions" in constraints:
            usage_assumptions = constraints["ecs_express_pricing_usage_assumptions"]
            if usage_assumptions is None:
                workload.pop("ecs_express_pricing_usage_assumptions", None)
                next_constraints.pop("ecs_express_pricing_usage_assumptions", None)
            else:
                workload["ecs_express_pricing_usage_assumptions"] = usage_assumptions
                next_constraints["ecs_express_pricing_usage_assumptions"] = usage_assumptions
        ProductService._apply_custom_domain_constraint(constraints, target, next_constraints)
        ProductService._apply_model_access_constraint(constraints, content, target, next_constraints)
        if constraints.get("region"):
            workload["region_constraints"] = [constraints["region"]]
            target["region"] = constraints["region"]
            next_constraints["region"] = constraints["region"]
        if constraints.get("environment"):
            environments = [str(item) for item in constraints["environment"]]
            workload["environments"] = environments
            next_constraints["environment"] = environments
        if constraints.get("data_classification"):
            workload["data_classification"] = constraints["data_classification"]
            next_constraints["data_classification"] = constraints["data_classification"]
        if constraints.get("availability_target"):
            workload["availability_target"] = constraints["availability_target"]
            next_constraints["availability_target"] = constraints["availability_target"]
        if constraints.get("workload_type"):
            workload["workload_type"] = constraints["workload_type"]
            next_constraints["workload_type"] = constraints["workload_type"]
        if constraints.get("public_access") is not None:
            workload["requires_private_connectivity"] = not bool(constraints["public_access"])
            next_constraints["public_access"] = bool(constraints["public_access"])

        accepted = constraints.get("accepted_assumptions") or []
        rejected = constraints.get("rejected_assumptions") or []
        updated["assumption_decisions"] = {
            "accepted": accepted,
            "rejected": rejected,
            "note": "Assumption decisions are review inputs; they do not bypass policy or cloud permissions.",
        }
        updated["user_constraints"] = next_constraints
        updated["revision_diff"] = ProductService._revision_diff(content, updated)
        summary["status"] = "DRAFT - revised constraints; not submitted, approved, or deployed"
        return updated

    @staticmethod
    def _apply_custom_domain_constraint(
        constraints: dict[str, Any], target: dict[str, Any], next_constraints: dict[str, Any]
    ) -> None:
        """Set (or, with "", remove) the service's or static website's own hostname."""
        value = constraints.get("custom_domain")
        if value is None:
            return
        if value == "":
            target.pop("custom_domain", None)
            next_constraints.pop("custom_domain", None)
            return
        hostname = normalize_custom_domain(value)
        target["custom_domain"] = hostname
        next_constraints["custom_domain"] = hostname

    @staticmethod
    def _apply_model_access_constraint(
        constraints: dict[str, Any], content: dict[str, Any], target: dict[str, Any],
        next_constraints: dict[str, Any],
    ) -> None:
        """Set (or, with "", remove) the serverless API's Amazon Bedrock model."""
        value = constraints.get("model_access")
        if value is None:
            return
        if value == "":
            target.pop("model_access", None)
            next_constraints.pop("model_access", None)
            return
        if (content.get("summary") or {}).get("selected_profile") != "aws-lambda-api":
            raise ValueError("model access is offered for serverless API plans only")
        model = normalize_model_id(value)
        target["model_access"] = model
        next_constraints["model_access"] = model

    @staticmethod
    def _revision_diff(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
        before_spec = before.get("application_analysis", {}).get("workload_spec", {})
        after_spec = after.get("application_analysis", {}).get("workload_spec", {})
        before_target = before.get("target", {})
        after_target = after.get("target", {})
        fields = {
            "monthly_budget_usd": (
                before_spec.get("monthly_budget_usd"),
                after_spec.get("monthly_budget_usd"),
            ),
            "pricing_usage_assumptions": (
                before_spec.get("pricing_usage_assumptions"),
                after_spec.get("pricing_usage_assumptions"),
            ),
            "sqs_pricing_usage_assumptions": (
                before_spec.get("sqs_pricing_usage_assumptions"),
                after_spec.get("sqs_pricing_usage_assumptions"),
            ),
            "rds_pricing_usage_assumptions": (
                before_spec.get("rds_pricing_usage_assumptions"),
                after_spec.get("rds_pricing_usage_assumptions"),
            ),
            "serverless_pricing_usage_assumptions": (
                before_spec.get("serverless_pricing_usage_assumptions"),
                after_spec.get("serverless_pricing_usage_assumptions"),
            ),
            "dynamodb_pricing_usage_assumptions": (
                before_spec.get("dynamodb_pricing_usage_assumptions"),
                after_spec.get("dynamodb_pricing_usage_assumptions"),
            ),
            "vpc_pricing_usage_assumptions": (
                before_spec.get("vpc_pricing_usage_assumptions"),
                after_spec.get("vpc_pricing_usage_assumptions"),
            ),
            "batch_pricing_usage_assumptions": (
                before_spec.get("batch_pricing_usage_assumptions"),
                after_spec.get("batch_pricing_usage_assumptions"),
            ),
            "ecr_pricing_usage_assumptions": (
                before_spec.get("ecr_pricing_usage_assumptions"),
                after_spec.get("ecr_pricing_usage_assumptions"),
            ),
            "ecs_express_pricing_usage_assumptions": (
                before_spec.get("ecs_express_pricing_usage_assumptions"),
                after_spec.get("ecs_express_pricing_usage_assumptions"),
            ),
            "region": (before_target.get("region"), after_target.get("region")),
            "environments": (before_spec.get("environments"), after_spec.get("environments")),
            "data_classification": (
                before_spec.get("data_classification"),
                after_spec.get("data_classification"),
            ),
            "availability_target": (
                before_spec.get("availability_target"),
                after_spec.get("availability_target"),
            ),
            "workload_type": (before_spec.get("workload_type"), after_spec.get("workload_type")),
            "requires_private_connectivity": (
                before_spec.get("requires_private_connectivity"),
                after_spec.get("requires_private_connectivity"),
            ),
        }
        return {
            field: {"before": old, "after": new}
            for field, (old, new) in fields.items()
            if old != new
        }

    def _new_infrastructure_plan_revision(
        self,
        plan: InfrastructurePlan,
        principal: Principal,
        content: dict[str, Any],
        revision_number: int,
    ) -> InfrastructurePlanRevision:
        revision = InfrastructurePlanRevision(
            infrastructure_plan_id=plan.id,
            organization_id=principal.organization_id,
            revision_number=revision_number,
            state=InfrastructurePlanState.DRAFT,
            content=content,
            content_digest=plan_hash(content),
        )
        self.db.add(revision)
        self.db.flush()
        return revision

    def submit_infrastructure_plan(
        self, principal: Principal, revision_id: str
    ) -> InfrastructurePlanRevision:
        revision = self._locked_infrastructure_revision(principal, revision_id)
        plan = self._infrastructure_plan(principal, revision.infrastructure_plan_id)
        if plan.creator_subject != principal.subject:
            raise PermissionError("only the plan creator can submit a draft")
        if revision.state != InfrastructurePlanState.DRAFT:
            raise ValueError("only a draft revision can be submitted")
        if revision.content_digest != plan_hash(revision.content):
            raise ValueError("draft content integrity check failed")
        self._validate_infrastructure_plan_submission(principal, plan, revision)
        revision.state = InfrastructurePlanState.SUBMITTED
        revision.submitted_by_subject = principal.subject
        revision.submitted_at = datetime.now(UTC)
        self.audit(
            principal,
            "infrastructure_plan.submitted",
            "infrastructure_plan_revision",
            revision.id,
            {
                "plan_id": plan.id,
                "revision": revision.revision_number,
                "digest": revision.content_digest,
            },
        )
        self.db.commit()
        return revision

    def _validate_infrastructure_plan_submission(
        self,
        principal: Principal,
        plan: InfrastructurePlan,
        revision: InfrastructurePlanRevision,
    ) -> None:
        """Validate the review contract before it becomes an immutable submission.

        This is deliberately a planning gate, not an AWS preflight or deployment action.
        A local fixture target remains valid; selected real connections/repositories must
        still belong to the same workspace.
        """
        content = revision.content
        if content.get("kind") != "davdeploy.aws.infrastructure-plan.review.v1":
            raise ValueError("only a complete AWS customer-plan review can be submitted")
        target = content.get("target") or {}
        if target.get("provider") != "aws" or not target.get("region"):
            raise ValueError("submitted plan needs an AWS target and region")
        application = content.get("application_analysis") or {}
        if not application.get("repository"):
            raise ValueError("submitted plan needs a selected repository")
        observability = content.get("observability") or {}
        if not observability.get("metrics_backend") or not observability.get("dashboard"):
            raise ValueError("submitted plan needs its monitoring")
        policy = content.get("policy_findings") or {}
        if policy.get("result") == PolicyResult.DENY:
            raise ValueError("policy denied this infrastructure plan")
        connection_id = target.get("connection_id")
        if connection_id:
            self._cloud_connection(principal, str(connection_id))
        # Generated customer reviews carry their source deployment-plan ID. Those
        # reviews must still point at a live project repository before submission.
        # The lower-level lifecycle API remains usable for independently created
        # typed plan fixtures and migration data.
        if content.get("source_deployment_plan_id"):
            repository = self.db.scalar(
                select(RepositoryConnection).where(
                    RepositoryConnection.organization_id == principal.organization_id,
                    RepositoryConnection.project_id == plan.project_id,
                    RepositoryConnection.repository_url == application["repository"],
                )
            )
            if repository is None:
                raise ValueError("selected repository is no longer connected to this project")

    def custom_domain_detail(self, principal: Principal, revision_id: str) -> dict[str, Any]:
        """The revision's custom domain: its stage and the DNS records to add, checked in public DNS."""
        revision = self._infrastructure_revision(principal, revision_id)
        plan = self._infrastructure_plan(principal, revision.infrastructure_plan_id)
        if not self._is_workspace_administrator(principal) and plan.creator_subject != principal.subject:
            raise PermissionError("infrastructure plan revision is not visible to this user")
        status = self.custom_domain_status(principal, revision, plan.project_id)
        if status is None:
            return {"hostname": None, "stage": "NONE", "records": []}
        records = [{**record.as_dict(), "published": self.dns_record_published(record)}
                   for record in status.records()]
        validation = next((item for item in records if item["purpose"].startswith("Lets AWS")), None)
        stage = custom_domain_stage(
            status, None if validation is None else validation["published"], self.domain_serves_https
        )
        return {"hostname": status.hostname, "stage": stage,
                "certificate_status": reported_certificate_status(status, stage),
                "records": records}

    def infrastructure_plan_revision_detail(
        self, principal: Principal, revision_id: str
    ) -> dict[str, Any]:
        revision = self._infrastructure_revision(principal, revision_id)
        plan = self._infrastructure_plan(principal, revision.infrastructure_plan_id)
        if (
            not self._is_workspace_administrator(principal)
            and plan.creator_subject != principal.subject
        ):
            raise PermissionError("infrastructure plan revision is not visible to this user")
        decision = self.db.scalar(
            select(InfrastructurePlanDecisionRecord).where(
                InfrastructurePlanDecisionRecord.revision_id == revision.id
            )
        )
        content = revision.content or {}
        application = content.get("application_analysis") or {}
        target = content.get("target") or {}
        observability = content.get("observability") or {}
        cost = content.get("cost_estimate") or {}
        policy = content.get("policy_findings") or {}
        risks = content.get("risks_and_limitations") or []
        local_executions = self._customer_plan_environment_summaries(principal, revision.id)
        desired_state_publications = [
            self._desired_state_publication_payload(publication)
            for publication in self.db.scalars(
                select(DesiredStatePublication)
                .where(
                    DesiredStatePublication.organization_id == principal.organization_id,
                    DesiredStatePublication.revision_id == revision.id,
                )
                .order_by(DesiredStatePublication.created_at.desc())
            )
        ]
        terraform_plan_renders = [
            self._terraform_plan_render_payload(render)
            for render in self.db.scalars(
                select(TerraformPlanRender)
                .where(
                    TerraformPlanRender.organization_id == principal.organization_id,
                    TerraformPlanRender.revision_id == revision.id,
                )
                .order_by(TerraformPlanRender.created_at.desc())
            )
        ]
        cloud_preflights = [
            self._cloud_readiness_preflight_payload(preflight)
            for preflight in self.db.scalars(
                select(CloudReadinessPreflight)
                .where(
                    CloudReadinessPreflight.organization_id == principal.organization_id,
                    CloudReadinessPreflight.revision_id == revision.id,
                )
                .order_by(CloudReadinessPreflight.created_at.desc())
            )
        ]
        terraform_plan_reviews = [
            self._terraform_plan_review_payload(review)
            for review in self.db.scalars(
                select(TerraformPlanReview)
                .where(
                    TerraformPlanReview.organization_id == principal.organization_id,
                    TerraformPlanReview.revision_id == revision.id,
                )
                .order_by(TerraformPlanReview.created_at.desc())
            )
        ]
        cloud_execution_runs = [
            self._cloud_execution_run_payload(run)
            for run in self.db.scalars(
                select(CloudExecutionRun)
                .where(
                    CloudExecutionRun.organization_id == principal.organization_id,
                    CloudExecutionRun.revision_id == revision.id,
                )
                .order_by(CloudExecutionRun.created_at.desc())
            )
        ]
        return {
            "id": revision.id,
            "plan_id": plan.id,
            "project_id": plan.project_id,
            "title": plan.title,
            "creator_subject": plan.creator_subject,
            "revision": revision.revision_number,
            "state": revision.state,
            "content_digest": revision.content_digest,
            "content": content,
            "review_summary": {
                "requester": plan.creator_subject,
                "repository": application.get("repository"),
                "branch": application.get("branch"),
                "aws_account_id": target.get("account_id"),
                "region": target.get("region"),
                "policy_result": policy.get("result"),
                "prometheus": observability.get("metrics_backend"),
                "grafana": observability.get("dashboard"),
                "estimated_cost": cost.get("range"),
                "risks": risks,
                "approved_not_deployed": revision.state == InfrastructurePlanState.APPROVED,
                "execution_boundary": "Approval records a decision only. It does not deploy or mutate AWS resources.",
            },
            "local_executions": local_executions,
            "desired_state_publications": desired_state_publications,
            "terraform_plan_renders": terraform_plan_renders,
            "cloud_readiness_preflights": cloud_preflights,
            "terraform_plan_reviews": terraform_plan_reviews,
            "cloud_execution_runs": cloud_execution_runs,
            "governs_deployment": revision_is_current(self.db, revision),
            "plan_revisions": [
                {"id": item.id, "revision": item.revision_number, "state": item.state}
                for item in self.db.scalars(
                    select(InfrastructurePlanRevision)
                    .where(
                        InfrastructurePlanRevision.infrastructure_plan_id == plan.id,
                        InfrastructurePlanRevision.organization_id == principal.organization_id,
                    )
                    .order_by(InfrastructurePlanRevision.revision_number.desc())
                    .limit(20)
                )
            ],
            "submitted_by_subject": revision.submitted_by_subject,
            "submitted_at": revision.submitted_at.isoformat() if revision.submitted_at else None,
            "decision": None
            if not decision
            else {
                "decision": decision.decision,
                "approver_subject": decision.approver_subject,
                "creator_subject": decision.creator_subject,
                "is_self_approval": decision.is_self_approval,
                "approved_digest": decision.approved_digest,
                "authorization_policy": decision.authorization_policy,
                "reason": decision.reason,
                "decided_at": decision.decided_at.isoformat() if decision.decided_at else None,
            },
            "execution": "UNEXECUTED_APPROVAL_ONLY",
        }

    def execute_customer_plan_dry_run(
        self, principal: Principal, revision_id: str
    ) -> list[Environment]:
        """Queue a bounded local fixture run for an approved customer-plan revision.

        This is deliberately separate from approval and never assumes AWS credentials.
        """
        revision, plan, source_deployment = self._approved_customer_revision(principal, revision_id)
        if (
            not self._is_workspace_administrator(principal)
            and plan.creator_subject != principal.subject
        ):
            raise PermissionError(
                "only the plan creator or a workspace administrator can execute the local dry run"
            )
        existing = self._customer_plan_environments(principal, revision.id)
        active = [
            environment
            for environment in existing
            if LifecycleState(environment.state) != LifecycleState.DESTROYED
        ]
        if active:
            return active
        payload = {
            **source_deployment.payload,
            "execution_mode": "LOCAL_DRY_RUN",
            "customer_plan_revision_id": revision.id,
            "customer_plan_digest": revision.content_digest,
            "customer_plan_approved": True,
            "execution_boundary": "bounded local fixture execution only; no AWS resources are created",
        }
        digest = plan_hash(
            {
                "action": PlanAction.DEPLOY,
                "execution_mode": "LOCAL_DRY_RUN",
                "revision_id": revision.id,
                "digest": revision.content_digest,
                "payload": payload,
            }
        )
        dry_run = self.db.scalar(select(DeploymentPlan).where(DeploymentPlan.plan_hash == digest))
        if not dry_run:
            dry_run = DeploymentPlan(
                organization_id=principal.organization_id,
                intent_id=source_deployment.intent_id,
                requester_subject=principal.subject,
                action=PlanAction.DEPLOY,
                state=LifecycleState.PLANNED,
                plan_hash=digest,
                policy_result=PolicyResult.ALLOW,
                payload=payload,
            )
            self.db.add(dry_run)
            self.db.flush()
            self.audit(
                principal,
                "customer_plan.local_dry_run_plan_created",
                "deployment_plan",
                dry_run.id,
                {"revision_id": revision.id, "digest": revision.content_digest},
            )
        environments = self.execute(principal, dry_run.id)
        self.audit(
            principal,
            "customer_plan.local_dry_run_queued",
            "infrastructure_plan_revision",
            revision.id,
            {
                "deployment_plan_id": dry_run.id,
                "environment_ids": [environment.id for environment in environments],
                "digest": revision.content_digest,
            },
        )
        self.db.commit()
        return environments

    def customer_plan_destroy_plan(
        self, principal: Principal, revision_id: str, environment_id: str
    ) -> DeploymentPlan:
        revision, _, _ = self._approved_customer_revision(principal, revision_id)
        environment = self._environment(principal, environment_id)
        if environment.desired_state.get("customer_plan_revision_id") != revision.id:
            raise PermissionError("environment is not tied to this customer-plan revision")
        if LifecycleState(environment.state) not in {
            LifecycleState.READY,
            LifecycleState.FAILED,
            LifecycleState.DEGRADED,
        }:
            raise ValueError("environment cannot be destroyed in its current state")
        environment.state = LifecycleState.DESTROY_REQUESTED
        requires_approval = environment.environment_type == EnvironmentName.PRODUCTION
        payload = {
            "action": PlanAction.DESTROY,
            "environment_id": environment.id,
            "observed_state": environment.observed_state,
            "customer_plan_revision_id": revision.id,
            "customer_plan_digest": revision.content_digest,
            "execution_mode": "LOCAL_DRY_RUN_DESTROY",
        }
        digest = plan_hash(payload)
        plan = DeploymentPlan(
            organization_id=principal.organization_id,
            environment_id=environment.id,
            requester_subject=principal.subject,
            action=PlanAction.DESTROY,
            state=LifecycleState.DESTROY_APPROVAL_REQUIRED
            if requires_approval
            else LifecycleState.PLANNED,
            plan_hash=digest,
            policy_result=PolicyResult.APPROVAL_REQUIRED
            if requires_approval
            else PolicyResult.ALLOW,
            payload=payload,
        )
        self.db.add(plan)
        self.db.flush()
        self.audit(
            principal,
            "customer_plan.local_destroy_requested",
            "infrastructure_plan_revision",
            revision.id,
            {
                "environment_id": environment.id,
                "deployment_plan_id": plan.id,
                "hash": digest,
                "approval_required": requires_approval,
            },
        )
        self.db.commit()
        return plan

    def _approved_customer_revision(
        self, principal: Principal, revision_id: str
    ) -> tuple[InfrastructurePlanRevision, InfrastructurePlan, DeploymentPlan]:
        revision = self._infrastructure_revision(principal, revision_id)
        plan = self._infrastructure_plan(principal, revision.infrastructure_plan_id)
        if (
            not self._is_workspace_administrator(principal)
            and plan.creator_subject != principal.subject
        ):
            raise PermissionError("infrastructure plan revision is not visible to this user")
        if revision.state != InfrastructurePlanState.APPROVED:
            raise ValueError(
                "customer-plan revision must be approved before local dry-run execution"
            )
        decision = self.db.scalar(
            select(InfrastructurePlanDecisionRecord).where(
                InfrastructurePlanDecisionRecord.revision_id == revision.id
            )
        )
        if not decision or decision.decision != InfrastructurePlanDecision.APPROVED:
            raise ValueError("approved customer-plan revision has no durable approval decision")
        if decision.approved_digest != revision.content_digest:
            raise ValueError("approved customer-plan digest no longer matches the revision")
        source_id = revision.content.get("source_deployment_plan_id")
        if not source_id:
            raise ValueError("customer-plan revision has no source execution contract")
        source = self._plan(principal, str(source_id))
        return revision, plan, source

    def _customer_plan_environments(
        self, principal: Principal, revision_id: str
    ) -> list[Environment]:
        return [
            environment
            for environment in self.db.scalars(
                select(Environment)
                .where(Environment.organization_id == principal.organization_id)
                .order_by(Environment.created_at)
            )
            if environment.desired_state.get("customer_plan_revision_id") == revision_id
        ]

    def _customer_plan_environment_summaries(
        self, principal: Principal, revision_id: str
    ) -> list[dict[str, Any]]:
        return [
            {
                "id": environment.id,
                "name": environment.name,
                "type": environment.environment_type,
                "state": environment.state,
                "execution_mode": environment.desired_state.get("execution_mode"),
                "plan_hash": environment.desired_state.get("plan_hash"),
                "cost_estimate": environment.desired_state.get("cost_estimate"),
                "observed_state": environment.observed_state,
                "outputs": self._environment_outputs(environment.id),
                "resources": self._observed_resources(environment.id),
            }
            for environment in self._customer_plan_environments(principal, revision_id)
        ]

    def _record_environment_observation_assets(
        self, environment: Environment, observation: dict[str, Any]
    ) -> None:
        forced_status = "DESTROYED" if observation.get("state") == "DESTROYED" else None
        if forced_status:
            outputs = list(
                self.db.scalars(
                    select(EnvironmentOutput).where(
                        EnvironmentOutput.environment_id == environment.id
                    )
                )
            )
            resources = list(
                self.db.scalars(
                    select(ObservedResource).where(
                        ObservedResource.environment_id == environment.id
                    )
                )
            )
            for output in outputs:
                output.status = forced_status
            for resource in resources:
                resource.status = forced_status
        for item in observation.get("outputs", []):
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            output = self.db.scalar(
                select(EnvironmentOutput).where(
                    EnvironmentOutput.environment_id == environment.id,
                    EnvironmentOutput.name == name,
                )
            )
            if not output:
                output = EnvironmentOutput(
                    organization_id=environment.organization_id,
                    environment_id=environment.id,
                    name=name,
                    output_type=str(item.get("type") or "value"),
                    value=str(item.get("value") or ""),
                )
                self.db.add(output)
            output.output_type = str(item.get("type") or output.output_type)
            output.value = str(item.get("value") or output.value)
            output.visibility = str(item.get("visibility") or "customer")
            output.sensitive = str(bool(item.get("sensitive", False))).lower()
            output.source = str(item.get("source") or "fixture-observer")
            output.status = forced_status or str(item.get("status") or output.status)
            output.detail = {
                key: value
                for key, value in item.items()
                if key
                not in {
                    "name",
                    "type",
                    "value",
                    "visibility",
                    "sensitive",
                    "source",
                    "status",
                }
            }

        for item in observation.get("resources", []):
            provider = str(item.get("provider") or "unknown")
            resource_type = str(item.get("resource_type") or item.get("type") or "unknown")
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            resource = self.db.scalar(
                select(ObservedResource).where(
                    ObservedResource.environment_id == environment.id,
                    ObservedResource.provider == provider,
                    ObservedResource.resource_type == resource_type,
                    ObservedResource.name == name,
                )
            )
            if not resource:
                resource = ObservedResource(
                    organization_id=environment.organization_id,
                    environment_id=environment.id,
                    provider=provider,
                    resource_type=resource_type,
                    name=name,
                )
                self.db.add(resource)
            resource.external_id = item.get("external_id")
            resource.region = item.get("region")
            resource.status = forced_status or str(item.get("status") or resource.status)
            resource.tags = dict(item.get("tags") or {})
            resource.detail = {
                key: value
                for key, value in item.items()
                if key
                not in {
                    "provider",
                    "resource_type",
                    "type",
                    "name",
                    "external_id",
                    "region",
                    "status",
                    "tags",
                }
            }

    def _environment_outputs(self, environment_id: str) -> list[dict[str, Any]]:
        return [
            {
                "id": output.id,
                "name": output.name,
                "type": output.output_type,
                "value": "***" if output.sensitive == "true" else output.value,
                "visibility": output.visibility,
                "sensitive": output.sensitive == "true",
                "source": output.source,
                "status": output.status,
                "detail": output.detail,
                "updated_at": output.updated_at.isoformat() if output.updated_at else None,
            }
            for output in self.db.scalars(
                select(EnvironmentOutput)
                .where(EnvironmentOutput.environment_id == environment_id)
                .order_by(EnvironmentOutput.name)
            )
        ]

    def _observed_resources(self, environment_id: str) -> list[dict[str, Any]]:
        return [
            {
                "id": resource.id,
                "provider": resource.provider,
                "type": resource.resource_type,
                "name": resource.name,
                "external_id": resource.external_id,
                "region": resource.region,
                "status": resource.status,
                "tags": resource.tags,
                "detail": resource.detail,
                "updated_at": resource.updated_at.isoformat() if resource.updated_at else None,
            }
            for resource in self.db.scalars(
                select(ObservedResource)
                .where(ObservedResource.environment_id == environment_id)
                .order_by(
                    ObservedResource.provider,
                    ObservedResource.resource_type,
                    ObservedResource.name,
                )
            )
        ]

    def decide_infrastructure_plan(
        self,
        principal: Principal,
        revision_id: str,
        decision: InfrastructurePlanDecision,
        provided_digest: str,
        reason: str | None = None,
    ) -> InfrastructurePlanRevision:
        if not self._is_workspace_administrator(principal):
            raise PermissionError("workspace administrator role required for a plan decision")
        revision = self._locked_infrastructure_revision(principal, revision_id)
        plan = self._infrastructure_plan(principal, revision.infrastructure_plan_id)
        if revision.state != InfrastructurePlanState.SUBMITTED:
            raise ValueError("only a submitted revision can be decided")
        if (
            revision.content_digest != provided_digest
            or plan_hash(revision.content) != provided_digest
        ):
            raise ValueError("stale decision: submitted plan digest changed")
        if decision == InfrastructurePlanDecision.REJECTED and not (reason or "").strip():
            raise ValueError("a rejection reason is required")
        record = InfrastructurePlanDecisionRecord(
            revision_id=revision.id,
            organization_id=principal.organization_id,
            decision=decision,
            approver_subject=principal.subject,
            creator_subject=plan.creator_subject,
            is_self_approval=decision == InfrastructurePlanDecision.APPROVED
            and principal.subject == plan.creator_subject,
            approved_digest=provided_digest,
            authorization_policy="workspace-administrator-self-approval-allowed"
            if principal.subject == plan.creator_subject
            else "workspace-administrator",
            reason=reason.strip() if reason else None,
        )
        self.db.add(record)
        revision.state = (
            InfrastructurePlanState.APPROVED
            if decision == InfrastructurePlanDecision.APPROVED
            else InfrastructurePlanState.REJECTED
        )
        self.audit(
            principal,
            f"infrastructure_plan.{decision.lower()}",
            "infrastructure_plan_revision",
            revision.id,
            {
                "plan_id": plan.id,
                "revision": revision.revision_number,
                "digest": provided_digest,
                "is_self_approval": record.is_self_approval,
                "authorization_policy": record.authorization_policy,
                "reason": record.reason,
            },
        )
        self.db.commit()
        return revision

    def request_generated_plan_run(
        self,
        principal: Principal,
        revision_id: str,
        content_digest: str,
        idempotency_key: str,
        *,
        mode: str = "apply",
        pinned: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Persist one exact submitted revision and wake the isolated plan worker.

        ``pinned`` (a rollback) replaces the bound source build and settings with an
        earlier healthy deploy's.

        The route is disabled unless a later reviewed release explicitly marks
        the fixed runner ready. This API records QUEUED work and does not call
        Bedrock, upload runner input, or start CodeBuild.
        """
        dispatcher = self.nova_plan_dispatcher or NovaPlanOnlyDispatcher.from_environment()
        if dispatcher is None:
            raise ModelGatewayUnavailable("hosted Nova plan generation is not enabled")
        if not re.fullmatch(r"[A-Za-z0-9._:-]{16,200}", idempotency_key):
            raise ValueError("Idempotency-Key must contain 16-200 safe characters")

        revision = self._infrastructure_revision(principal, revision_id)
        customer_plan = self._infrastructure_plan(principal, revision.infrastructure_plan_id)
        if (
            not self._is_workspace_administrator(principal)
            and customer_plan.creator_subject != principal.subject
        ):
            raise PermissionError(
                "only the plan creator or a workspace administrator may request a plan"
            )
        if revision.state not in {
            InfrastructurePlanState.SUBMITTED,
            InfrastructurePlanState.APPROVED,
        }:
            raise ValueError("Nova plan generation requires a submitted customer revision")
        if (
            revision.content_digest != content_digest
            or plan_hash(revision.content) != content_digest
        ):
            raise ValueError("customer revision digest is stale or invalid")
        latest = self.db.scalar(
            select(InfrastructurePlanRevision)
            .where(
                InfrastructurePlanRevision.infrastructure_plan_id == customer_plan.id,
                InfrastructurePlanRevision.organization_id == principal.organization_id,
            )
            .order_by(InfrastructurePlanRevision.revision_number.desc())
            .limit(1)
        )
        if not latest or not revision_is_current(self.db, revision):
            raise ValueError("Nova plan request refers to a stale customer revision")
        if revision.state == InfrastructurePlanState.APPROVED:
            decision = self.db.scalar(
                select(InfrastructurePlanDecisionRecord).where(
                    InfrastructurePlanDecisionRecord.revision_id == revision.id,
                    InfrastructurePlanDecisionRecord.organization_id == principal.organization_id,
                )
            )
            if (
                not decision
                or decision.decision != InfrastructurePlanDecision.APPROVED
                or decision.approved_digest != content_digest
            ):
                raise ValueError("approved customer revision has no matching approval record")

        content = revision.content or {}
        target = content.get("target") or {}
        connection_id = target.get("connection_id")
        connection = self._cloud_connection(principal, str(connection_id or ""))
        account_id = str(target.get("account_id") or "")
        region = str(target.get("region") or "")
        if (
            connection.provider != "aws"
            or connection.setup_state != "VERIFIED"
            or not connection.account_id
            or account_id != connection.account_id
            or not re.fullmatch(r"\d{12}", account_id)
            or not re.fullmatch(r"[a-z]{2}(?:-[a-z0-9]+)+-\d", region)
        ):
            raise ValueError("plan target must match a verified AWS account and region")
        expected_plan_role_arn = f"arn:aws:iam::{account_id}:role/davdeployPlan-{connection.id}"
        if (
            connection.plan_role_setup_state != "PROFILE_VERIFIED"
            or connection.plan_role_arn != expected_plan_role_arn
            or not connection.external_id_secret_ref
        ):
            raise ValueError("plan target must have its exact customer plan-only role verified")
        project = self._project(principal, customer_plan.project_id)
        source_id = content.get("source_deployment_plan_id")
        if not source_id:
            raise ValueError("customer revision has no source deployment plan")
        self._plan(principal, str(source_id))
        request_document = {
            "contract": "davdeploy.nova-plan-request.v1",
            "organization_id": principal.organization_id,
            "project_id": project.id,
            "plan_id": customer_plan.id,
            "revision_id": revision.id,
            "revision_sha256": revision.content_digest,
            "source_deployment_plan_id": str(source_id),
            "connection_id": connection.id,
            "plan_role_arn": connection.plan_role_arn,
            "target_account_id": account_id,
            "region": region,
            "generator_model": self.terraform_generator.model_id,
            "runner_project": dispatcher.project_name,
            # A new apply scope or role profile version needs a fresh plan (and
            # a fresh preflight and approval); binding both keeps an approved
            # revision from returning a plan reviewed against older permissions.
            "apply_access_policy_version": NOVA_APPLY_ACCESS_POLICY_VERSION,
            "apply_role_profile_version": NOVA_APPLY_ROLE_PROFILE_VERSION,
            # Likewise for the plan role: a new read scope or profile means the
            # earlier plan (or its failure) no longer answers this request.
            "plan_access_policy_version": PLAN_ROLE_ACCESS_POLICY_VERSION,
            "plan_role_profile_version": NOVA_PLAN_ROLE_PROFILE_VERSION,
        }
        self._bind_source_build(principal, revision, customer_plan.project_id, request_document)
        self._bind_plan_mode(principal, revision.id, request_document, mode)
        self._bind_custom_domain(principal, revision, customer_plan, request_document)
        self._bind_app_settings(project.id, target, principal.organization_id, request_document)
        _pin_request(request_document, pinned)
        request_sha256 = canonical_json_digest(request_document)
        idempotency_sha256 = hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()
        existing = self._generated_plan_run_for_idempotency_key(
            principal.organization_id, idempotency_sha256
        )
        if existing:
            if existing.request_sha256 != request_sha256:
                raise ValueError("Idempotency-Key was already used for a different plan request")
            self._wake_generated_plan_run(existing)
            return self.generated_plan_run_detail(principal, existing.id)
        existing_request = self.db.scalar(
            select(GeneratedPlanRun).where(
                GeneratedPlanRun.organization_id == principal.organization_id,
                GeneratedPlanRun.revision_id == revision.id,
                GeneratedPlanRun.request_sha256 == request_sha256,
            )
        )
        if existing_request:
            return self._existing_plan_request(
                principal, existing_request, idempotency_key, idempotency_sha256, request_sha256)

        self._require_build_capacity(principal, teardown=mode == "destroy")
        self.admit_subscription_operation(
            principal,
            "plans_created",
            f"nova-plan:{idempotency_sha256}",
        )
        enforce_plan_generation_capacity(self.db, principal.organization_id)
        run_id = str(uuid.uuid4())
        run = GeneratedPlanRun(
            id=run_id,
            organization_id=principal.organization_id,
            project_id=project.id,
            revision_id=revision.id,
            requester_subject=principal.subject,
            idempotency_key_sha256=idempotency_sha256,
            request_sha256=request_sha256,
            request_document=request_document,
            runner_run_id=run_id,
            codebuild_idempotency_token=run_id,
            revision_sha256=revision.content_digest,
            state="QUEUED",
            codebuild_project=dispatcher.project_name,
            input_key=dispatcher.input_key(run_id),
            result_key=dispatcher.result_key(run_id),
        )
        self.db.add(run)
        self.db.add(
            GeneratedPlanRunIdempotencyKey(
                organization_id=principal.organization_id,
                idempotency_key_sha256=idempotency_sha256,
                request_sha256=request_sha256,
                run_id=run.id,
            )
        )
        self.audit(
            principal,
            "generated_plan_run.requested",
            "generated_plan_run",
            run.id,
            {
                "revision_id": revision.id,
                "revision_sha256": revision.content_digest,
                "request_sha256": request_sha256,
                "runner_project": dispatcher.project_name,
                "state": run.state,
            },
        )
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            existing = self._generated_plan_run_for_idempotency_key(
                principal.organization_id, idempotency_sha256
            )
            if existing:
                if existing.request_sha256 != request_sha256:
                    raise ValueError(
                        "Idempotency-Key was already used for a different plan request"
                    ) from None
            else:
                existing = self.db.scalar(
                    select(GeneratedPlanRun).where(
                        GeneratedPlanRun.organization_id == principal.organization_id,
                        GeneratedPlanRun.revision_id == revision.id,
                        GeneratedPlanRun.request_sha256 == request_sha256,
                    )
                )
            if not existing:
                raise ValueError("Nova plan request could not be recorded safely") from None
            if existing.request_sha256 != request_sha256:
                raise ValueError("Idempotency-Key was already used for a different plan request")
            existing = self._bind_generated_plan_run_idempotency_key(
                existing,
                principal.organization_id,
                idempotency_sha256,
                request_sha256,
            )
            self._wake_generated_plan_run(existing)
            return self.generated_plan_run_detail(principal, existing.id)

        self._wake_generated_plan_run(run)
        return self.generated_plan_run_detail(principal, run.id)

    def retry_generated_plan_run(
        self, principal: Principal, run_id: str, idempotency_key: str
    ) -> dict[str, Any]:
        """Explicitly requeue a confirmed failure with a fresh idempotency key.

        The original request remains bound to its run. Retry keys are separately
        recorded so replaying a retry request cannot start another attempt. Runs
        requiring reconciliation are never eligible for retry.
        """
        if not re.fullmatch(r"[A-Za-z0-9._:-]{16,200}", idempotency_key):
            raise ValueError("Idempotency-Key must contain 16-200 safe characters")
        run = self.db.scalar(
            select(GeneratedPlanRun)
            .where(
                GeneratedPlanRun.id == run_id,
                GeneratedPlanRun.organization_id == principal.organization_id,
            )
            .execution_options(populate_existing=True)
        )
        if not run:
            raise PermissionError("generated plan request not found in this organization")
        if (
            not self._is_workspace_administrator(principal)
            and run.requester_subject != principal.subject
        ):
            raise PermissionError("generated plan request is not visible to this user")

        retry_key_sha256 = hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()
        retry_events = self._generated_plan_run_retry_events(principal.organization_id, run.id)
        if any(
            (event.detail or {}).get("idempotency_key_sha256") == retry_key_sha256
            for event in retry_events
        ):
            if run.state == "QUEUED":
                self._wake_generated_plan_run(run)
            return self.generated_plan_run_detail(principal, run.id)

        if self._generated_plan_run_for_idempotency_key(
            principal.organization_id, retry_key_sha256
        ):
            raise ValueError("Idempotency-Key was already used for another request")
        if run.state != "FAILED" or run.error_code in NOVA_PLAN_UNCERTAIN_ERROR_CODES:
            raise ValueError(
                "only a confirmed failed plan request can be retried; reconcile uncertain work first"
            )
        if len(retry_events) >= NOVA_PLAN_MAX_EXPLICIT_RETRIES:
            raise ValueError("Nova plan retry limit reached")
        enforce_plan_generation_capacity(self.db, principal.organization_id)
        return self._requeue_generated_plan_run(
            principal,
            run,
            retry_key_sha256,
            expected_state="FAILED",
            action="generated_plan_run.retry_requested",
            attempt_number=len(retry_events) + 1,
        )

    def replan_generated_plan_run(
        self, principal: Principal, run_id: str, idempotency_key: str
    ) -> dict[str, Any]:
        """Create a fresh saved plan for a ready request whose plan no longer applies.

        Two cases only: its plan expired without being applied, or (for a
        deploy) the plan's deployment has since been torn down and verified
        gone, so the earlier plan no longer matches the Terraform state. The
        request is unchanged; the fresh plan needs its own review, preflight
        and approval.
        """
        if not re.fullmatch(r"[A-Za-z0-9._:-]{16,200}", idempotency_key):
            raise ValueError("Idempotency-Key must contain 16-200 safe characters")
        run = self.db.scalar(
            select(GeneratedPlanRun)
            .where(
                GeneratedPlanRun.id == run_id,
                GeneratedPlanRun.organization_id == principal.organization_id,
            )
            .execution_options(populate_existing=True)
        )
        if not run:
            raise PermissionError("generated plan request not found in this organization")
        if (
            not self._is_workspace_administrator(principal)
            and run.requester_subject != principal.subject
        ):
            raise PermissionError("generated plan request is not visible to this user")
        action = "generated_plan_run.replan_requested"
        key_sha256 = hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()
        events = self._generated_plan_run_retry_events(principal.organization_id, run.id, action)
        if any((event.detail or {}).get("idempotency_key_sha256") == key_sha256 for event in events):
            if run.state == "QUEUED":
                self._wake_generated_plan_run(run)
            return self.generated_plan_run_detail(principal, run.id)
        if self._generated_plan_run_for_idempotency_key(principal.organization_id, key_sha256):
            raise ValueError("Idempotency-Key was already used for another request")
        # A finished plan whose result the control plane refused is never
        # approvable, and planning only reads the customer's account, so it may
        # be planned again (for instance once the refusing check is fixed).
        rejected = run.state == "RECONCILIATION_REQUIRED" and run.error_code == "PLAN_RESULT_RECONCILIATION_REQUIRED"
        # A failed plan (a build or role error, since fixed) has no result either.
        rejected = rejected or run.state == "FAILED"
        if self._binds_older_permissions(run) or self._binds_older_settings(run):
            # The runner refuses a request bound to older permission versions, and a
            # request bound to older settings would roll out the old ones; planning
            # again is the same revision and mode as a new request.
            mode = "destroy" if (run.request_document or {}).get("plan_mode") == "destroy" else "apply"
            return self.request_generated_plan_run(
                principal, run.revision_id, run.revision_sha256, idempotency_key, mode=mode)
        if run.state != "PLAN_READY_REVIEW_ONLY" and not rejected:
            raise ValueError("only a ready plan, or one whose result was refused, can be planned again")
        reason = self._rejected_result_replan_reason(run) if rejected else self._replan_reason(run)
        if reason is None:
            raise ValueError(
                "this plan still applies; review, approve or apply it instead of planning again"
            )
        if len(events) >= NOVA_PLAN_MAX_REPLANS:
            raise ValueError("Nova re-plan limit reached for this request")
        enforce_plan_generation_capacity(self.db, principal.organization_id)
        return self._requeue_generated_plan_run(
            principal,
            run,
            key_sha256,
            expected_state=run.state,
            action=action,
            attempt_number=len(events) + 1,
            detail={"reason": reason},
        )

    def _existing_plan_request(
        self, principal: Principal, run: GeneratedPlanRun, idempotency_key: str,
        idempotency_sha256: str, request_sha256: str,
    ) -> dict[str, Any]:
        """The run for a request already made; planned again (it only reads) if it failed or no longer applies.

        A ready plan the control plane would itself plan again (its deployment was
        torn down, it expired, its apply failed, or it was granted no apply scope)
        must not be handed back for approval: asking to deploy is asking for a plan
        of the account as it is now.
        """
        if run.state == "FAILED" or (run.state == "PLAN_READY_REVIEW_ONLY" and self._replan_reason(run)):
            return self.replan_generated_plan_run(principal, run.id, idempotency_key)
        run = self._bind_generated_plan_run_idempotency_key(
            run, principal.organization_id, idempotency_sha256, request_sha256)
        self._wake_generated_plan_run(run)
        return self.generated_plan_run_detail(principal, run.id)

    def _binds_older_settings(self, run: GeneratedPlanRun) -> bool:
        """The project's application settings changed after this request bound them."""
        revision = self.db.get(InfrastructurePlanRevision, run.revision_id)
        plan = self.db.get(InfrastructurePlan, revision.infrastructure_plan_id) if revision is not None else None
        document = run.request_document if isinstance(run.request_document, dict) else {}
        # A rollback deploys an earlier deploy's settings on purpose.
        if plan is None or document.get("plan_mode") == "destroy" or document.get("rollback_of_apply_run_id"):
            return False
        current: dict[str, Any] = {}
        try:
            self._bind_app_settings(plan.project_id, (revision.content or {}).get("target") or {},
                                    run.organization_id, current)
        except AppSettingsError:
            return True  # a fresh request reports why the settings must be saved again
        return current.get("app_settings") != document.get("app_settings")

    @staticmethod
    def _binds_older_permissions(run: GeneratedPlanRun) -> bool:
        """The request names permission versions that are no longer current."""
        document = run.request_document if isinstance(run.request_document, dict) else {}
        current = {
            "apply_access_policy_version": NOVA_APPLY_ACCESS_POLICY_VERSION,
            "apply_role_profile_version": NOVA_APPLY_ROLE_PROFILE_VERSION,
            "plan_access_policy_version": PLAN_ROLE_ACCESS_POLICY_VERSION,
            "plan_role_profile_version": NOVA_PLAN_ROLE_PROFILE_VERSION,
        }
        return any(field in document and document[field] != value for field, value in current.items())

    def _environment_state(
        self, organization_id: str, project_id: str, target: dict[str, Any]
    ) -> bytes | None:
        """The deployment's latest Terraform state, which DavDeploy stores, or None."""
        environment_id = target.get("environment_id")
        if not all(isinstance(value, str) and value for value in (
            environment_id, target.get("account_id"), target.get("region")
        )):
            return None
        scope = terraform_state_scope_digest(
            organization_id=organization_id, project_id=project_id, environment_id=environment_id,
            target_account_id=target["account_id"], region=target["region"],
        )
        state = self.db.scalar(select(TerraformRemoteState).where(TerraformRemoteState.scope_sha256 == scope))
        if state is None:
            return None
        reader = self.terraform_state_reader or configured_terraform_state_reader(self.db)
        return reader(state.id) if reader else None

    def custom_domain_status(
        self, principal: Principal, revision: InfrastructurePlanRevision, project_id: str
    ) -> CustomDomainState | None:
        """Where the revision's custom domain stands, read from the stored deployment state."""
        hostname = custom_domain_of(revision.content)
        if hostname is None:
            return None
        target = (revision.content or {}).get("target") or {}
        try:
            raw = self._environment_state(principal.organization_id, project_id, target)
        except (TerraformStateError, ValueError):
            raw = None
        return custom_domain_state(raw, hostname)

    def _custom_domain_binding(
        self, principal: Principal, revision: InfrastructurePlanRevision, customer_plan: InfrastructurePlan,
        target: dict[str, Any],
    ) -> CustomDomainBinding | None:
        """Attach the hostname once it is attached, or once its validation record resolves."""
        status = self.custom_domain_status(principal, revision, customer_plan.project_id)
        if status is None:
            return None
        published = status.attached or (
            status.validation is not None and self.dns_record_published(status.validation)
        )
        return CustomDomainBinding(status.hostname, attach=published)

    def _rejected_result_replan_reason(self, run: GeneratedPlanRun) -> str | None:
        """A refused or failed plan is planned again only for the current revision, with no artifact."""
        revision = self.db.get(InfrastructurePlanRevision, run.revision_id)
        if revision is None or revision.organization_id != run.organization_id or not revision_is_current(
            self.db, revision
        ):
            return None
        metadata = run.result_metadata if isinstance(run.result_metadata, dict) else {}
        if metadata.get("artifact_id"):
            return None
        return "PLAN_FAILED" if run.state == "FAILED" else "PLAN_RESULT_REJECTED"

    def _replan_reason(self, run: GeneratedPlanRun) -> str | None:
        """Why a ready plan must be made again, or None while it still applies."""
        revision = self.db.get(InfrastructurePlanRevision, run.revision_id)
        if revision is None or revision.organization_id != run.organization_id:
            return None
        if not revision_is_current(self.db, revision):
            return None
        metadata = run.result_metadata if isinstance(run.result_metadata, dict) else {}
        artifact = (
            self.db.get(GeneratedPlanArtifact, metadata["artifact_id"])
            if isinstance(metadata.get("artifact_id"), str)
            else None
        )
        if artifact is None or artifact.organization_id != run.organization_id:
            return None
        applied = self.db.scalar(
            select(GeneratedPlanApplyRun).where(
                GeneratedPlanApplyRun.organization_id == run.organization_id,
                GeneratedPlanApplyRun.artifact_id == artifact.id,
            )
        )
        expires_at = artifact.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if applied is None and expires_at <= datetime.now(UTC):
            return "PLAN_EXPIRED"
        boundary = (artifact.manifest or {}).get("planning_boundary") if isinstance(artifact.manifest, dict) else None
        if applied is None and isinstance(boundary, dict) and boundary.get("mode") == "TENANT_ISOLATED_HTTP_STATE" \
                and boundary.get("approval_allowed") is not True:
            # The runner could grant this plan no apply scope (for instance, a
            # resource changed outside DavDeploy no longer matches the tenant's
            # scope). It can never be approved; once that is put right, only a
            # fresh plan can apply.
            return "APPLY_SCOPE_UNAVAILABLE"
        if applied is None and _pricing_finished_incomplete(artifact.manifest):
            # Pricing runs once, when the plan is saved; without complete cost evidence
            # the plan is never approvable. Once that is put right, only a fresh plan prices.
            return "COST_EVIDENCE_INCOMPLETE"
        newest = self._newest_apply_for_revision(run.organization_id, revision.id)
        if applied is not None and _failed_for_good(applied) and newest is not None and _failed_for_good(newest):
            # A saved plan applies once. After its apply failed, the account
            # holds whatever that apply created; only a fresh plan of the
            # current state (reviewed and approved again) can continue. That
            # holds while the revision's newest operation failed too: a deploy
            # that failed and then a teardown that did, for instance, leave
            # both plans to be made again.
            return "APPLY_FAILED"
        if self._plan_mode_fields(run)["plan_mode"] != "apply":
            return None
        latest_operation = self._latest_plan_apply_run(
            run.organization_id, revision.infrastructure_plan_id
        )
        if latest_operation is None or latest_operation.state != "DESTROYED_VERIFIED":
            return None
        torn_down_at = _aware(latest_operation.created_at)
        planned_at = _aware(artifact.created_at)
        if planned_at is None or torn_down_at is None or planned_at >= torn_down_at:
            return None
        if applied is not None and _aware(applied.created_at) >= torn_down_at:
            return None
        return "DEPLOYMENT_TORN_DOWN"

    def _newest_apply_for_revision(self, organization_id: str, revision_id: str) -> GeneratedPlanApplyRun | None:
        return self.db.scalar(
            select(GeneratedPlanApplyRun)
            .where(
                GeneratedPlanApplyRun.organization_id == organization_id,
                GeneratedPlanApplyRun.revision_id == revision_id,
            )
            .order_by(GeneratedPlanApplyRun.created_at.desc(), GeneratedPlanApplyRun.id.desc())
            .limit(1)
        )

    def _newest_reversible_apply_run(
        self, organization_id: str, infrastructure_plan_id: str
    ) -> GeneratedPlanApplyRun | None:
        """The newest apply that may have changed the account: applied, or failed with credentials.

        A failed build that never received customer credentials changed nothing,
        so it is passed over rather than hiding an earlier partial apply or teardown.
        """
        runs = self.db.scalars(
            select(GeneratedPlanApplyRun)
            .join(
                InfrastructurePlanRevision,
                InfrastructurePlanRevision.id == GeneratedPlanApplyRun.revision_id,
            )
            .where(
                GeneratedPlanApplyRun.organization_id == organization_id,
                InfrastructurePlanRevision.organization_id == organization_id,
                InfrastructurePlanRevision.infrastructure_plan_id == infrastructure_plan_id,
            )
            .order_by(GeneratedPlanApplyRun.created_at.desc(), GeneratedPlanApplyRun.id.desc())
            .limit(50)
        )
        for run in runs:
            if run.state.startswith("APPLIED_") or (
                run.state == "RECONCILIATION_REQUIRED"
                and run.error_code == "APPLY_BUILD_FAILED"
                and not self._apply_failed_before_customer_credentials(run)
            ):
                return run
        return None

    def _latest_plan_apply_run(
        self, organization_id: str, infrastructure_plan_id: str, *, state_like: str | None = None
    ) -> GeneratedPlanApplyRun | None:
        """The newest apply run of any revision of one customer plan."""
        query = (
            select(GeneratedPlanApplyRun)
            .join(
                InfrastructurePlanRevision,
                InfrastructurePlanRevision.id == GeneratedPlanApplyRun.revision_id,
            )
            .where(
                GeneratedPlanApplyRun.organization_id == organization_id,
                InfrastructurePlanRevision.organization_id == organization_id,
                InfrastructurePlanRevision.infrastructure_plan_id == infrastructure_plan_id,
            )
        )
        if state_like is not None:
            query = query.where(GeneratedPlanApplyRun.state.like(state_like))
        return self.db.scalar(
            query.order_by(
                GeneratedPlanApplyRun.created_at.desc(), GeneratedPlanApplyRun.id.desc()
            ).limit(1)
        )

    def _requeue_generated_plan_run(
        self,
        principal: Principal,
        run: GeneratedPlanRun,
        retry_key_sha256: str,
        *,
        expected_state: str,
        action: str,
        attempt_number: int,
        detail: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Give one plan request a new runner attempt under its unchanged request.

        The new runner id yields a new saved plan; earlier artifacts stay bound to
        their own runner ids and are never applied through this request again.
        """
        now = datetime.now(UTC)
        runner_run_id = str(uuid.uuid4())
        previous = {
            "state": run.state,
            "error_code": run.error_code,
            "codebuild_build_id": run.codebuild_build_id,
        }
        self.db.add(
            GeneratedPlanRunIdempotencyKey(
                organization_id=principal.organization_id,
                idempotency_key_sha256=retry_key_sha256,
                request_sha256=run.request_sha256,
                run_id=run.id,
            )
        )
        try:
            requeued = self.db.execute(
                update(GeneratedPlanRun)
                .where(
                    GeneratedPlanRun.id == run.id,
                    GeneratedPlanRun.organization_id == principal.organization_id,
                    GeneratedPlanRun.state == expected_state,
                )
                .values(
                    state="QUEUED",
                    proposal_sha256=None,
                    input_sha256=None,
                    input_version_id=None,
                    runner_run_id=runner_run_id,
                    codebuild_idempotency_token=runner_run_id,
                    input_key=NovaPlanOnlyDispatcher.input_key(runner_run_id),
                    result_key=NovaPlanOnlyDispatcher.result_key(runner_run_id),
                    result_metadata=None,
                    codebuild_build_id=None,
                    error_code=None,
                    error_summary=None,
                    preparation_phase=None,
                    preparation_lease_token=None,
                    preparation_lease_expires_at=None,
                    started_at=None,
                    finished_at=None,
                    updated_at=now,
                )
                .execution_options(synchronize_session=False)
            )
            if requeued.rowcount != 1:
                self.db.rollback()
                raise ValueError("plan request changed state; refresh and try again")
            self.audit(
                principal,
                action,
                "generated_plan_run",
                run.id,
                {
                    "idempotency_key_sha256": retry_key_sha256,
                    "request_sha256": run.request_sha256,
                    "retry_number": attempt_number,
                    "previous": previous,
                    "state": "QUEUED",
                    **(detail or {}),
                },
            )
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            retry_events = self._generated_plan_run_retry_events(
                principal.organization_id, run.id, action
            )
            if any(
                (event.detail or {}).get("idempotency_key_sha256") == retry_key_sha256
                for event in retry_events
            ):
                refreshed = self.db.scalar(
                    select(GeneratedPlanRun)
                    .where(GeneratedPlanRun.id == run.id)
                    .execution_options(populate_existing=True)
                )
                if refreshed and refreshed.state == "QUEUED":
                    self._wake_generated_plan_run(refreshed)
                return self.generated_plan_run_detail(principal, run.id)
            raise ValueError("Nova plan retry could not be recorded safely") from None

        requeued_run = self.db.scalar(
            select(GeneratedPlanRun)
            .where(GeneratedPlanRun.id == run.id)
            .execution_options(populate_existing=True)
        )
        if requeued_run is None:
            raise ValueError("Nova plan retry could not be recorded safely")
        self._wake_generated_plan_run(requeued_run)
        return self.generated_plan_run_detail(principal, run.id)

    def _generated_plan_run_retry_events(
        self,
        organization_id: str,
        run_id: str,
        action: str = "generated_plan_run.retry_requested",
    ) -> list[AuditEvent]:
        return list(
            self.db.scalars(
                select(AuditEvent)
                .where(
                    AuditEvent.organization_id == organization_id,
                    AuditEvent.action == action,
                    AuditEvent.entity_type == "generated_plan_run",
                    AuditEvent.entity_id == run_id,
                )
                .order_by(AuditEvent.created_at, AuditEvent.id)
            )
        )

    def next_worker_dispatch_queue_index(self, queue_count: int) -> int:
        """Atomically claim the next queue slot from durable shared state."""
        if not 1 <= queue_count <= 10:
            raise ValueError("worker queue count is invalid")
        cursor = self.db.scalar(
            select(WorkerDispatchState).where(WorkerDispatchState.id == 1).with_for_update()
        )
        if cursor is None:
            self.db.rollback()
            raise RuntimeError("worker dispatch scheduler is not initialized")
        selected_index = cursor.next_queue_index % queue_count
        cursor.next_queue_index = (selected_index + 1) % queue_count
        cursor.updated_at = datetime.now(UTC)
        self.db.commit()
        return selected_index

    def _bind_plan_mode(
        self, principal: Principal, revision_id: str, request_document: dict[str, Any], mode: str
    ) -> None:
        """Bind ``plan_mode`` only when destroying, so apply-plan digests are unchanged.

        A destroy plan needs an earlier protected apply of this customer plan,
        from this or an earlier revision: the plan's current revision governs
        its one deployment. It binds the newest one, the apply it reverses, so
        destroying again after a newer apply is a new request.

        An apply that failed after the broker issued customer credentials may
        have created resources, so it counts too: without it, a partial apply
        could neither be retried (its resources are no longer new) nor removed.
        """
        if mode == "apply":
            return
        if mode != "destroy":
            raise ValueError("plan mode must be apply or destroy")
        revision = self.db.get(InfrastructurePlanRevision, revision_id)
        applied = (
            self._newest_reversible_apply_run(principal.organization_id, revision.infrastructure_plan_id)
            if revision is not None
            else None
        )
        if applied is None:
            raise ValueError("a destroy plan needs an earlier completed apply of this plan")
        request_document["plan_mode"] = "destroy"
        request_document["destroys_apply_run_id"] = applied.id

    def _generated_plan_run_for_idempotency_key(
        self, organization_id: str, idempotency_key_sha256: str
    ) -> GeneratedPlanRun | None:
        alias = self.db.scalar(
            select(GeneratedPlanRunIdempotencyKey).where(
                GeneratedPlanRunIdempotencyKey.organization_id == organization_id,
                GeneratedPlanRunIdempotencyKey.idempotency_key_sha256 == idempotency_key_sha256,
            )
        )
        if alias:
            run = self.db.scalar(
                select(GeneratedPlanRun).where(GeneratedPlanRun.id == alias.run_id)
            )
            if (
                not run
                or run.organization_id != organization_id
                or run.request_sha256 != alias.request_sha256
            ):
                raise ValueError("Nova plan request could not be recorded safely")
            return run
        # The original key is stored directly on the run for compatibility with
        # records created before alias bindings were introduced.
        return self.db.scalar(
            select(GeneratedPlanRun).where(
                GeneratedPlanRun.organization_id == organization_id,
                GeneratedPlanRun.idempotency_key_sha256 == idempotency_key_sha256,
            )
        )

    def _bind_generated_plan_run_idempotency_key(
        self,
        run: GeneratedPlanRun,
        organization_id: str,
        idempotency_key_sha256: str,
        request_sha256: str,
    ) -> GeneratedPlanRun:
        existing = self._generated_plan_run_for_idempotency_key(
            organization_id, idempotency_key_sha256
        )
        if existing:
            if existing.request_sha256 != request_sha256:
                raise ValueError("Idempotency-Key was already used for a different plan request")
            return existing
        if run.organization_id != organization_id or run.request_sha256 != request_sha256:
            raise ValueError("Nova plan request could not be recorded safely")
        if run.idempotency_key_sha256 == idempotency_key_sha256:
            return run

        self.db.add(
            GeneratedPlanRunIdempotencyKey(
                organization_id=organization_id,
                idempotency_key_sha256=idempotency_key_sha256,
                request_sha256=request_sha256,
                run_id=run.id,
            )
        )
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            existing = self._generated_plan_run_for_idempotency_key(
                organization_id, idempotency_key_sha256
            )
            if existing and existing.request_sha256 == request_sha256:
                return existing
            if existing:
                raise ValueError(
                    "Idempotency-Key was already used for a different plan request"
                ) from None
            raise ValueError("Nova plan request could not be recorded safely") from None
        return run

    def reconcile_generated_plan_input(
        self, principal: Principal, run_id: str, *, abandon_attempt: bool = False
    ) -> dict[str, Any]:
        """Verify an ambiguous pre-build input or safely abandon its attempt."""
        run = self.db.scalar(
            select(GeneratedPlanRun)
            .where(
                GeneratedPlanRun.id == run_id,
                GeneratedPlanRun.organization_id == principal.organization_id,
            )
            .execution_options(populate_existing=True)
        )
        if not run:
            raise PermissionError("generated plan request not found in this organization")
        if (
            not self._is_workspace_administrator(principal)
            and run.requester_subject != principal.subject
        ):
            raise PermissionError("generated plan request is not visible to this user")
        if (
            run.state == "RECONCILIATION_REQUIRED"
            and run.error_code == "BUILD_INPUT_STAGE_RECONCILIATION_REQUIRED"
        ):
            if abandon_attempt:
                raise ValueError("a started CodeBuild attempt cannot be abandoned or replayed here")
            return self.reconcile_generated_plan_build_attempt(principal, run.id)
        if (
            run.state != "RECONCILIATION_REQUIRED"
            or run.error_code != "INPUT_STAGE_RECONCILIATION_REQUIRED"
            or run.codebuild_build_id is not None
            or not run.runner_run_id
            or not run.input_key
            or not run.input_sha256
            or not run.proposal_sha256
        ):
            raise ValueError("only an ambiguous pre-build input attempt can be reconciled here")

        # Keep the input identity from before the external inspection. A retry
        # can update these mutable run fields while this request is in flight.
        attempt_runner_run_id = run.runner_run_id
        attempt_input_key = run.input_key
        attempt_input_sha256 = run.input_sha256
        attempt_proposal_sha256 = run.proposal_sha256

        if abandon_attempt:
            now = datetime.now(UTC)
            abandoned = self.db.execute(
                update(GeneratedPlanRun)
                .where(
                    GeneratedPlanRun.id == run.id,
                    GeneratedPlanRun.organization_id == principal.organization_id,
                    GeneratedPlanRun.state == "RECONCILIATION_REQUIRED",
                    GeneratedPlanRun.error_code == "INPUT_STAGE_RECONCILIATION_REQUIRED",
                    GeneratedPlanRun.codebuild_build_id.is_(None),
                    GeneratedPlanRun.runner_run_id == attempt_runner_run_id,
                    GeneratedPlanRun.input_key == attempt_input_key,
                    GeneratedPlanRun.input_sha256 == attempt_input_sha256,
                    GeneratedPlanRun.proposal_sha256 == attempt_proposal_sha256,
                )
                .values(
                    state="FAILED",
                    error_code="INPUT_ATTEMPT_ABANDONED",
                    error_summary=(
                        "This pre-build input attempt was abandoned. A retry will use a fresh immutable key."
                    ),
                    preparation_phase=None,
                    finished_at=now,
                    updated_at=now,
                )
                .execution_options(synchronize_session=False)
            )
            if abandoned.rowcount != 1:
                self.db.rollback()
                return self.generated_plan_run_detail(principal, run.id)
            self.audit(
                principal,
                "generated_plan_run.input_attempt_abandoned",
                "generated_plan_run",
                run.id,
                {
                    "runner_run_id": attempt_runner_run_id,
                    "input_key": attempt_input_key,
                    "input_sha256": attempt_input_sha256,
                    "state": "FAILED",
                },
            )
            self.db.commit()
            return self.generated_plan_run_detail(principal, run.id)

        dispatcher = self.nova_plan_dispatcher
        if dispatcher is None:
            dispatcher = NovaPlanOnlyDispatcher.from_environment()
        if dispatcher is None:
            raise NovaPlanDispatchError("Nova plan runner is not enabled for input reconciliation")
        expected_key = dispatcher.input_key(attempt_runner_run_id)
        if attempt_input_key != expected_key:
            raise ValueError("stored Nova input key does not match its durable attempt")
        version_id = dispatcher.inspect_staged_input(
            attempt_runner_run_id, attempt_input_key, attempt_input_sha256
        )
        if version_id is None:
            now = datetime.now(UTC)
            absent = self.db.execute(
                update(GeneratedPlanRun)
                .where(
                    GeneratedPlanRun.id == run.id,
                    GeneratedPlanRun.organization_id == principal.organization_id,
                    GeneratedPlanRun.state == "RECONCILIATION_REQUIRED",
                    GeneratedPlanRun.error_code == "INPUT_STAGE_RECONCILIATION_REQUIRED",
                    GeneratedPlanRun.codebuild_build_id.is_(None),
                    GeneratedPlanRun.runner_run_id == attempt_runner_run_id,
                    GeneratedPlanRun.input_key == attempt_input_key,
                    GeneratedPlanRun.input_sha256 == attempt_input_sha256,
                    GeneratedPlanRun.proposal_sha256 == attempt_proposal_sha256,
                )
                .values(
                    state="FAILED",
                    error_code="INPUT_NOT_STAGED",
                    error_summary=(
                        "No input object exists for this attempt. Retry with a fresh idempotency key."
                    ),
                    preparation_phase=None,
                    finished_at=now,
                    updated_at=now,
                )
                .execution_options(synchronize_session=False)
            )
            if absent.rowcount != 1:
                self.db.rollback()
                return self.generated_plan_run_detail(principal, run.id)
            self.audit(
                principal,
                "generated_plan_run.input_confirmed_absent",
                "generated_plan_run",
                run.id,
                {
                    "runner_run_id": attempt_runner_run_id,
                    "input_key": attempt_input_key,
                    "input_sha256": attempt_input_sha256,
                    "state": "FAILED",
                },
            )
            self.db.commit()
            return self.generated_plan_run_detail(principal, run.id)

        now = datetime.now(UTC)
        resumed = self.db.execute(
            update(GeneratedPlanRun)
            .where(
                GeneratedPlanRun.id == run.id,
                GeneratedPlanRun.organization_id == principal.organization_id,
                GeneratedPlanRun.state == "RECONCILIATION_REQUIRED",
                GeneratedPlanRun.error_code == "INPUT_STAGE_RECONCILIATION_REQUIRED",
                GeneratedPlanRun.codebuild_build_id.is_(None),
                GeneratedPlanRun.runner_run_id == attempt_runner_run_id,
                GeneratedPlanRun.input_key == attempt_input_key,
                GeneratedPlanRun.input_sha256 == attempt_input_sha256,
                GeneratedPlanRun.proposal_sha256 == attempt_proposal_sha256,
            )
            .values(
                input_version_id=version_id,
                state="QUEUED",
                error_code=None,
                error_summary=None,
                preparation_phase=None,
                finished_at=None,
                updated_at=now,
            )
            .execution_options(synchronize_session=False)
        )
        if resumed.rowcount != 1:
            self.db.rollback()
            return self.generated_plan_run_detail(principal, run.id)
        self.audit(
            principal,
            "generated_plan_run.input_reconciled",
            "generated_plan_run",
            run.id,
            {
                "runner_run_id": attempt_runner_run_id,
                "input_key": attempt_input_key,
                "input_sha256": attempt_input_sha256,
                "input_version_id": version_id,
                "state": "QUEUED",
            },
        )
        self.db.commit()
        queued = self.db.scalar(
            select(GeneratedPlanRun)
            .where(GeneratedPlanRun.id == run.id)
            .execution_options(populate_existing=True)
        )
        if queued:
            self._wake_generated_plan_run(queued)
        return self.generated_plan_run_detail(principal, run.id)

    def abandon_generated_plan_generation_attempt(
        self, principal: Principal, run_id: str
    ) -> dict[str, Any]:
        """Mark an uncertain proposal call failed after explicit user confirmation."""
        run = self.db.scalar(
            select(GeneratedPlanRun)
            .where(
                GeneratedPlanRun.id == run_id,
                GeneratedPlanRun.organization_id == principal.organization_id,
            )
            .execution_options(populate_existing=True)
        )
        if not run:
            raise PermissionError("generated plan request not found in this organization")
        if (
            not self._is_workspace_administrator(principal)
            and run.requester_subject != principal.subject
        ):
            raise PermissionError("generated plan request is not visible to this user")
        uncertain_generation = (
            run.error_code == "PROPOSAL_GENERATION_RECONCILIATION_REQUIRED"
            and run.preparation_phase == "GENERATING_PROPOSAL"
        )
        expired_before_call = (
            run.error_code == "PREPARATION_LEASE_EXPIRED" and run.preparation_phase is None
        )
        if (
            run.state != "RECONCILIATION_REQUIRED"
            or not (uncertain_generation or expired_before_call)
            or run.proposal_sha256 is not None
            or run.input_sha256 is not None
            or run.input_version_id is not None
            or run.codebuild_build_id is not None
        ):
            raise ValueError("only an uncertain or pre-call expired attempt can be abandoned here")

        now = datetime.now(UTC)
        abandoned_error_code = (
            "GENERATION_ATTEMPT_ABANDONED"
            if uncertain_generation
            else "PREPARATION_ATTEMPT_ABANDONED"
        )
        abandoned_summary = (
            "The uncertain proposal-generation attempt was explicitly abandoned. "
            "Use the retry action with a fresh idempotency key to start a new attempt."
            if uncertain_generation
            else "The worker lease expired before proposal generation began. "
            "Use the retry action with a fresh idempotency key to start a new attempt."
        )
        abandoned = self.db.execute(
            update(GeneratedPlanRun)
            .where(
                GeneratedPlanRun.id == run.id,
                GeneratedPlanRun.organization_id == principal.organization_id,
                GeneratedPlanRun.state == "RECONCILIATION_REQUIRED",
                GeneratedPlanRun.error_code == run.error_code,
                GeneratedPlanRun.preparation_phase == run.preparation_phase,
                GeneratedPlanRun.runner_run_id == run.runner_run_id,
                GeneratedPlanRun.proposal_sha256.is_(None),
                GeneratedPlanRun.input_sha256.is_(None),
                GeneratedPlanRun.input_version_id.is_(None),
                GeneratedPlanRun.codebuild_build_id.is_(None),
            )
            .values(
                state="FAILED",
                error_code=abandoned_error_code,
                error_summary=abandoned_summary,
                preparation_phase=None,
                preparation_lease_token=None,
                preparation_lease_expires_at=None,
                finished_at=now,
                updated_at=now,
            )
            .execution_options(synchronize_session=False)
        )
        if abandoned.rowcount != 1:
            self.db.rollback()
            return self.generated_plan_run_detail(principal, run.id)
        self.audit(
            principal,
            "generated_plan_run.generation_attempt_abandoned"
            if uncertain_generation
            else "generated_plan_run.preparation_attempt_abandoned",
            "generated_plan_run",
            run.id,
            {
                "runner_run_id": run.runner_run_id,
                "request_sha256": run.request_sha256,
                "state": "FAILED",
                "error_code": abandoned_error_code,
            },
        )
        self.db.commit()
        return self.generated_plan_run_detail(principal, run.id)

    def reconcile_generated_plan_build_attempt(
        self, principal: Principal, run_id: str
    ) -> dict[str, Any]:
        """Find an exact build and finish its build-scoped input handoff safely."""
        run = self.db.scalar(
            select(GeneratedPlanRun)
            .where(
                GeneratedPlanRun.id == run_id,
                GeneratedPlanRun.organization_id == principal.organization_id,
            )
            .execution_options(populate_existing=True)
        )
        if not run:
            raise PermissionError("generated plan request not found in this organization")
        if (
            not self._is_workspace_administrator(principal)
            and run.requester_subject != principal.subject
        ):
            raise PermissionError("generated plan request is not visible to this user")
        uncertain_start = (
            run.state == "RECONCILIATION_REQUIRED"
            and run.error_code == "BUILD_START_RECONCILIATION_REQUIRED"
            and run.preparation_phase == "STARTING_BUILD"
            and bool(run.runner_run_id)
            and run.codebuild_idempotency_token == run.runner_run_id
        )
        uncertain_input_stage = (
            run.state == "RECONCILIATION_REQUIRED"
            and run.error_code == "BUILD_INPUT_STAGE_RECONCILIATION_REQUIRED"
            and run.preparation_phase == "STAGING_BUILD_INPUT"
            and bool(run.codebuild_build_id)
            and run.codebuild_idempotency_token == run.runner_run_id
            and bool(run.runner_run_id)
        )
        uncertain_result_read = (
            run.state == "RECONCILIATION_REQUIRED"
            and run.error_code == "PLAN_RESULT_RECONCILIATION_REQUIRED"
            and run.preparation_phase is None
            and bool(run.codebuild_build_id)
            and bool(run.runner_run_id)
            and run.codebuild_idempotency_token == run.runner_run_id
        )
        uncertain_status = (
            run.state == "RECONCILIATION_REQUIRED"
            and run.error_code in {"BUILD_STATUS_UNCONFIRMED", "RUNNER_CONFIGURATION_UNAVAILABLE"}
            and run.preparation_phase is None
            and bool(run.codebuild_build_id)
        )
        if not (
            uncertain_start or uncertain_input_stage or uncertain_result_read or uncertain_status
        ):
            raise ValueError(
                "only an ambiguous CodeBuild start, input stage, or result can be reconciled"
            )

        dispatcher = self.nova_plan_dispatcher or NovaPlanOnlyDispatcher.from_environment()
        if dispatcher is None or dispatcher.project_name != run.codebuild_project:
            raise NovaPlanDispatchError(
                "the exact Nova plan project is unavailable for build reconciliation",
                outcome_uncertain=True,
                phase="build_start",
            )
        if run.codebuild_build_id is not None:
            if not run.codebuild_build_id.startswith(f"{run.codebuild_project}:"):
                raise NovaPlanDispatchError(
                    "the stored Nova plan build ID does not match its durable project",
                    outcome_uncertain=True,
                    phase="build_start",
                )
            build = dispatcher.describe_build(run.codebuild_build_id)
        else:
            if run.error_code != "BUILD_START_RECONCILIATION_REQUIRED":
                raise ValueError("build input reconciliation requires a durable CodeBuild ID")
            # A failed or incomplete search is never evidence that StartBuild did
            # not create a build; leave the durable start-uncertain state intact.
            build = dispatcher.find_build_by_run_id(run.runner_run_id)
        if build is None:
            self.audit(
                principal,
                "generated_plan_run.build_start_lookup_no_match",
                "generated_plan_run",
                run.id,
                {
                    "codebuild_project": run.codebuild_project,
                    "runner_run_id": run.runner_run_id,
                    "state": "RECONCILIATION_REQUIRED",
                },
            )
            self.db.commit()
            return self.generated_plan_run_detail(principal, run.id)
        if (
            build.project_name != run.codebuild_project
            or not isinstance(build.build_id, str)
            or not build.build_id.startswith(f"{run.codebuild_project}:")
            or build.run_id != run.runner_run_id
            or not build.build_arn
        ):
            raise NovaPlanDispatchError(
                "the matched Nova plan build did not match its durable project",
                outcome_uncertain=True,
                phase="build_start",
            )

        if run.codebuild_build_id is None:
            now = datetime.now(UTC)
            try:
                bound = self.db.execute(
                    update(GeneratedPlanRun)
                    .where(
                        GeneratedPlanRun.id == run.id,
                        GeneratedPlanRun.organization_id == principal.organization_id,
                        GeneratedPlanRun.state == "RECONCILIATION_REQUIRED",
                        GeneratedPlanRun.error_code == "BUILD_START_RECONCILIATION_REQUIRED",
                        GeneratedPlanRun.preparation_phase == "STARTING_BUILD",
                        GeneratedPlanRun.codebuild_build_id.is_(None),
                        GeneratedPlanRun.runner_run_id == run.runner_run_id,
                        GeneratedPlanRun.codebuild_idempotency_token
                        == run.codebuild_idempotency_token,
                    )
                    .values(
                        codebuild_build_id=build.build_id,
                        result_metadata={"codebuild_build_arn": build.build_arn},
                        state="RECONCILIATION_REQUIRED",
                        error_code="BUILD_INPUT_STAGE_RECONCILIATION_REQUIRED",
                        error_summary=(
                            "The exact build was found; its build-scoped input handoff is being reconciled."
                        ),
                        preparation_phase="STAGING_BUILD_INPUT",
                        started_at=now,
                        updated_at=now,
                    )
                    .execution_options(synchronize_session=False)
                )
                if bound.rowcount != 1:
                    self.db.rollback()
                    return self.generated_plan_run_detail(principal, run.id)
                self.audit(
                    principal,
                    "generated_plan_run.build_id_recovered",
                    "generated_plan_run",
                    run.id,
                    {
                        "codebuild_project": run.codebuild_project,
                        "codebuild_build_id": build.build_id,
                        "codebuild_build_arn": build.build_arn,
                        "runner_run_id": run.runner_run_id,
                        "state": "RECONCILIATION_REQUIRED",
                    },
                )
                self.db.commit()
                run.codebuild_build_id = build.build_id
                run.result_metadata = {"codebuild_build_arn": build.build_arn}
                run.error_code = "BUILD_INPUT_STAGE_RECONCILIATION_REQUIRED"
                run.preparation_phase = "STAGING_BUILD_INPUT"
            except IntegrityError:
                self.db.rollback()
                raise NovaPlanDispatchError(
                    "the matched Nova plan build is already bound to another request",
                    outcome_uncertain=True,
                    phase="build_start",
                ) from None

        self._recover_build_scoped_input(principal, run, dispatcher, build)

        # A live build remains BUILD_STARTED. A terminal build is processed by
        # the existing exact-build reconciler before returning the request.
        self.reconcile_generated_plan_build(build.build_id)
        return self.generated_plan_run_detail(principal, run.id)

    def _wake_generated_plan_run(self, run: GeneratedPlanRun) -> None:
        """Wake the durable worker; repeated SQS notifications are safe."""
        if run.state != "QUEUED":
            return
        try:
            self._wake_worker("generated_plan_run", run.id)
        except RuntimeError as error:
            raise NovaPlanDispatchError(
                "Nova plan request is queued, but its worker wake-up could not be confirmed"
            ) from error

    def _persist_build_start_and_stage_scoped_input(
        self,
        run: GeneratedPlanRun,
        lease_token: str,
        dispatcher: NovaPlanOnlyDispatcher,
        build,
        *,
        request_payload: dict[str, Any] | None,
        source_artifact_content: bytes | None = None,
    ) -> None:
        """Bind the exact build before copying its input into build-scoped S3 access."""
        runner_run_id = run.runner_run_id or run.id
        build_arn = build.build_arn
        if (
            build.project_name != run.codebuild_project
            or build.run_id != runner_run_id
            or not isinstance(build_arn, str)
            or not run.input_key
            or not run.input_sha256
            or not run.input_version_id
        ):
            raise NovaPlanDispatchError(
                "Nova plan build or staged input did not match its durable attempt",
                outcome_uncertain=True,
                phase="build_start",
            )
        if request_payload is None:
            request_payload = dispatcher.read_staged_input_document(
                runner_run_id,
                run.input_key,
                run.input_version_id,
                run.input_sha256,
            )
        if canonical_json_digest(request_payload) != run.input_sha256:
            raise NovaPlanDispatchError(
                "Nova plan staged input failed its durable digest check",
                outcome_uncertain=True,
                phase="input_stage",
            )
        staged_source_artifact = self._stage_nova_source_artifact_for_build(
            run,
            dispatcher,
            build_arn,
            request_payload,
            source_artifact_content=source_artifact_content,
        )
        build_payload = {
            **request_payload,
            "codebuild_build_arn": build_arn,
        }
        if staged_source_artifact is not None:
            build_payload["staged_source_artifact"] = staged_source_artifact
        build_input_sha256 = canonical_json_digest(build_payload)
        build_input_key = dispatcher.build_input_key(build_arn)
        build_result_key = dispatcher.build_result_key(build_arn)
        now = datetime.now(UTC)
        metadata = {
            "codebuild_build_arn": build_arn,
            "build_input_key": build_input_key,
            "build_input_sha256": build_input_sha256,
            "build_result_key": build_result_key,
        }
        started = self.db.execute(
            update(GeneratedPlanRun)
            .where(
                GeneratedPlanRun.id == run.id,
                GeneratedPlanRun.state == "PREPARING",
                GeneratedPlanRun.preparation_lease_token == lease_token,
                GeneratedPlanRun.codebuild_build_id.is_(None),
            )
            .values(
                codebuild_build_id=build.build_id,
                result_metadata=metadata,
                preparation_phase="STAGING_BUILD_INPUT",
                started_at=now,
                updated_at=now,
            )
            .execution_options(synchronize_session=False)
        )
        if started.rowcount != 1:
            self.db.rollback()
            raise NovaPlanDispatchError(
                "Nova plan build started but could not be bound to its durable request",
                outcome_uncertain=True,
                phase="build_start",
            )
        self.audit(
            Principal("system-nova-plan-worker", run.organization_id, "operator"),
            "generated_plan_run.build_started",
            "generated_plan_run",
            run.id,
            {
                "codebuild_project": run.codebuild_project,
                "codebuild_build_id": build.build_id,
                "codebuild_build_arn": build_arn,
                "runner_run_id": runner_run_id,
                "request_sha256": run.request_sha256,
                "proposal_sha256": run.proposal_sha256,
                "input_sha256": run.input_sha256,
                "state": "PREPARING",
            },
        )
        self.db.commit()
        set_committed_value(run, "codebuild_build_id", build.build_id)
        set_committed_value(run, "result_metadata", metadata)
        set_committed_value(run, "preparation_phase", "STAGING_BUILD_INPUT")
        set_committed_value(run, "started_at", now)

        try:
            staged_key, staged_sha256, staged_version_id = dispatcher.stage_build_input(
                runner_run_id, build_arn, build_payload
            )
        except NovaPlanDispatchError as error:
            raise NovaPlanDispatchError(
                "build-scoped input could not be confirmed; reconcile the exact build input",
                outcome_uncertain=True,
                phase="build_input_stage",
            ) from error
        if staged_key != build_input_key or staged_sha256 != build_input_sha256:
            raise NovaPlanDispatchError(
                "build-scoped input did not match its durable digest",
                outcome_uncertain=True,
                phase="build_input_stage",
            )
        finished_at = datetime.now(UTC)
        published = self.db.execute(
            update(GeneratedPlanRun)
            .where(
                GeneratedPlanRun.id == run.id,
                GeneratedPlanRun.state == "PREPARING",
                GeneratedPlanRun.preparation_lease_token == lease_token,
                GeneratedPlanRun.preparation_phase == "STAGING_BUILD_INPUT",
                GeneratedPlanRun.codebuild_build_id == build.build_id,
            )
            .values(
                input_key=staged_key,
                input_sha256=staged_sha256,
                input_version_id=staged_version_id,
                result_key=build_result_key,
                result_metadata={"codebuild_build_arn": build_arn},
                state="BUILD_STARTED",
                preparation_phase=None,
                preparation_lease_token=None,
                preparation_lease_expires_at=None,
                error_code=None,
                error_summary=None,
                updated_at=finished_at,
            )
            .execution_options(synchronize_session=False)
        )
        if published.rowcount != 1:
            self.db.rollback()
            raise NovaPlanDispatchError(
                "build-scoped input was stored but could not be durably bound",
                outcome_uncertain=True,
                phase="build_input_stage",
            )
        self.audit(
            Principal("system-nova-plan-worker", run.organization_id, "operator"),
            "generated_plan_run.build_input_staged",
            "generated_plan_run",
            run.id,
            {
                "codebuild_build_arn": build_arn,
                "input_key": staged_key,
                "input_sha256": staged_sha256,
                "input_version_id": staged_version_id,
                "state": "BUILD_STARTED",
            },
        )
        self.db.commit()
        set_committed_value(run, "input_key", staged_key)
        set_committed_value(run, "input_sha256", staged_sha256)
        set_committed_value(run, "input_version_id", staged_version_id)
        set_committed_value(run, "result_key", build_result_key)
        set_committed_value(run, "result_metadata", {"codebuild_build_arn": build_arn})
        set_committed_value(run, "state", "BUILD_STARTED")
        set_committed_value(run, "preparation_phase", None)
        set_committed_value(run, "preparation_lease_token", None)
        set_committed_value(run, "preparation_lease_expires_at", None)
        set_committed_value(run, "error_code", None)
        set_committed_value(run, "error_summary", None)

    def _stage_nova_source_artifact_for_build(
        self,
        run: GeneratedPlanRun,
        dispatcher: NovaPlanOnlyDispatcher,
        build_arn: str,
        request_payload: dict[str, Any],
        *,
        source_artifact_content: bytes | None = None,
    ) -> dict[str, Any] | None:
        source_document = request_payload.get("source_artifact")
        proposal = request_payload.get("proposal")
        resources = proposal.get("resources") if isinstance(proposal, dict) else None
        has_lambda = isinstance(resources, list) and any(
            isinstance(resource, dict)
            and resource.get("resource_type") == "aws_lambda_function"
            for resource in resources
        )
        runs_container = isinstance(resources, list) and any(
            isinstance(resource, dict)
            and resource.get("resource_type") in _IMAGE_RUNNER_TYPES
            for resource in resources
        )
        if runs_container:
            # The plan needs only the image's verified identity; apply restores
            # the archive itself from its exact version.
            if not isinstance(source_document, dict) or not is_container_receipt(
                source_document.get("receipt")
            ):
                raise NovaPlanDispatchError("durable Nova container image evidence is unavailable")
            return None
        if isinstance(source_document, dict) and is_static_site_receipt(source_document.get("receipt")):
            # Likewise a site: only its identity is planned; apply restores the archive.
            if has_lambda:
                raise NovaPlanDispatchError("durable Nova static site evidence is unavailable")
            return None
        if not has_lambda:
            if source_document is not None:
                raise NovaPlanDispatchError(
                    "source artifact was supplied without a Lambda proposal"
                )
            return None
        if (
            not isinstance(source_document, dict)
            or set(source_document) != {"binding", "receipt"}
            or not isinstance(source_document.get("binding"), dict)
            or not isinstance(source_document.get("receipt"), dict)
        ):
            raise NovaPlanDispatchError("durable Nova source artifact evidence is unavailable")
        try:
            source_binding = ArtifactBuildBinding(**source_document["binding"])
        except (TypeError, ValueError):
            raise NovaPlanDispatchError("durable Nova source artifact binding is invalid") from None
        if (
            source_binding.organization_id != run.organization_id
            or source_binding.project_id != run.project_id
            or source_binding.revision_id != run.revision_id
            or source_binding.revision_sha256 != run.revision_sha256
        ):
            raise NovaPlanDispatchError("source artifact does not match the durable Nova run")
        if source_artifact_content is None:
            try:
                source_artifact_content = read_bound_source_artifact(
                    boto3.client("s3", region_name=os.getenv("AWS_REGION")),
                    source_binding,
                    source_document["receipt"],
                ).content
            except (BotoCoreError, ClientError, OSError, TypeError, ValueError):
                raise NovaPlanDispatchError(
                    "the exact source artifact could not be recovered for the plan build",
                    outcome_uncertain=True,
                    phase="source_artifact_stage",
                ) from None
        return dispatcher.stage_build_source_artifact(
            run.runner_run_id or run.id,
            build_arn,
            source_artifact_content,
            source_binding.artifact_sha256,
        )

    def _recover_build_scoped_input(
        self,
        principal: Principal,
        run: GeneratedPlanRun,
        dispatcher: NovaPlanOnlyDispatcher,
        build,
    ) -> bool:
        """Resume an exact build's input copy without exposing other run prefixes."""
        runner_run_id = run.runner_run_id or run.id
        build_arn = build.build_arn
        if (
            build.project_name != run.codebuild_project
            or build.build_id != run.codebuild_build_id
            or build.run_id != runner_run_id
            or not isinstance(build_arn, str)
        ):
            raise NovaPlanDispatchError(
                "recovered build did not match the durable run and project",
                outcome_uncertain=True,
                phase="build_input_stage",
            )
        expected_input_key = dispatcher.build_input_key(build_arn)
        expected_result_key = dispatcher.build_result_key(build_arn)
        if (
            run.input_key == expected_input_key
            and run.result_key == expected_result_key
            and run.input_version_id
            and run.input_sha256
        ):
            return True
        if (
            run.input_key != dispatcher.input_key(runner_run_id)
            or not run.input_sha256
            or not run.input_version_id
        ):
            raise NovaPlanDispatchError(
                "pending API-only input is not available for the recovered build",
                outcome_uncertain=True,
                phase="build_input_stage",
            )
        pending_document = dispatcher.read_staged_input_document(
            runner_run_id,
            run.input_key,
            run.input_version_id,
            run.input_sha256,
        )
        staged_source_artifact = self._stage_nova_source_artifact_for_build(
            run, dispatcher, build_arn, pending_document
        )
        build_document = {
            **pending_document,
            "codebuild_build_arn": build_arn,
        }
        if staged_source_artifact is not None:
            build_document["staged_source_artifact"] = staged_source_artifact
        expected_input_sha256 = canonical_json_digest(build_document)
        metadata = run.result_metadata if isinstance(run.result_metadata, dict) else {}
        if (
            metadata.get("codebuild_build_arn") not in {None, build_arn}
            or metadata.get("build_input_key") not in {None, expected_input_key}
            or metadata.get("build_input_sha256") not in {None, expected_input_sha256}
            or metadata.get("build_result_key") not in {None, expected_result_key}
        ):
            raise NovaPlanDispatchError(
                "durable build input binding did not match the exact CodeBuild ARN",
                outcome_uncertain=True,
                phase="build_input_stage",
            )
        try:
            input_version_id = dispatcher.inspect_staged_input(
                runner_run_id, expected_input_key, expected_input_sha256
            )
        except NovaPlanDispatchError:
            # The API role intentionally lacks bucket listing permission, so
            # HeadObject may return 403 for an absent object. A conditional
            # PutObject below can safely create the exact build key; if an
            # object already exists, staging still fails closed unless its
            # immutable version and content can be verified.
            input_version_id = None
        if input_version_id is None:
            if build.status not in {"IN_PROGRESS", "QUEUED"}:
                return False
            metadata = {
                "codebuild_build_arn": build_arn,
                "build_input_key": expected_input_key,
                "build_input_sha256": expected_input_sha256,
                "build_result_key": expected_result_key,
            }
            run.result_metadata = metadata
            self.db.commit()
            try:
                staged_key, staged_sha256, input_version_id = dispatcher.stage_build_input(
                    runner_run_id, build_arn, build_document
                )
            except NovaPlanDispatchError:
                raise NovaPlanDispatchError(
                    "build-scoped input could not be staged for the exact active build",
                    outcome_uncertain=True,
                    phase="build_input_stage",
                ) from None
            if staged_key != expected_input_key or staged_sha256 != expected_input_sha256:
                raise NovaPlanDispatchError(
                    "build-scoped input differed from its durable attempt digest",
                    outcome_uncertain=True,
                    phase="build_input_stage",
                )
        else:
            exact_document = dispatcher.read_staged_input_document(
                runner_run_id,
                expected_input_key,
                input_version_id,
                expected_input_sha256,
            )
            if exact_document != build_document:
                raise NovaPlanDispatchError(
                    "build-scoped input content did not match its durable request",
                    outcome_uncertain=True,
                    phase="build_input_stage",
                )

        now = datetime.now(UTC)
        recovered = self.db.execute(
            update(GeneratedPlanRun)
            .where(
                GeneratedPlanRun.id == run.id,
                GeneratedPlanRun.organization_id == principal.organization_id,
                GeneratedPlanRun.state == "RECONCILIATION_REQUIRED",
                GeneratedPlanRun.error_code.in_(
                    [
                        "BUILD_START_RECONCILIATION_REQUIRED",
                        "BUILD_INPUT_STAGE_RECONCILIATION_REQUIRED",
                    ]
                ),
                GeneratedPlanRun.codebuild_build_id == build.build_id,
                GeneratedPlanRun.runner_run_id == runner_run_id,
            )
            .values(
                input_key=expected_input_key,
                input_sha256=expected_input_sha256,
                input_version_id=input_version_id,
                result_key=expected_result_key,
                result_metadata={"codebuild_build_arn": build_arn},
                state="BUILD_STARTED",
                error_code=None,
                error_summary=None,
                preparation_phase=None,
                preparation_lease_token=None,
                preparation_lease_expires_at=None,
                updated_at=now,
            )
            .execution_options(synchronize_session=False)
        )
        if recovered.rowcount != 1:
            self.db.rollback()
            return False
        self.audit(
            principal,
            "generated_plan_run.build_input_reconciled",
            "generated_plan_run",
            run.id,
            {
                "codebuild_build_id": build.build_id,
                "codebuild_build_arn": build_arn,
                "input_key": expected_input_key,
                "input_sha256": expected_input_sha256,
                "input_version_id": input_version_id,
                "state": "BUILD_STARTED",
            },
        )
        self.db.commit()
        run.input_key = expected_input_key
        run.input_sha256 = expected_input_sha256
        run.input_version_id = input_version_id
        run.result_key = expected_result_key
        run.result_metadata = {"codebuild_build_arn": build_arn}
        run.state = "BUILD_STARTED"
        run.error_code = None
        run.error_summary = None
        run.preparation_phase = None
        run.preparation_lease_token = None
        run.preparation_lease_expires_at = None
        return True

    def run_next_generated_plan_run(self) -> bool:
        """Claim and prepare one durable Nova plan request from the SQS wake-up."""
        self._reconcile_expired_generated_plan_run_leases()
        claim = self._claim_next_generated_plan_run()
        if claim is None:
            return False
        run, lease_token = claim
        actor = Principal(run.requester_subject, run.organization_id, "operator")
        dispatcher = self.nova_plan_dispatcher
        if dispatcher is None:
            try:
                dispatcher = NovaPlanOnlyDispatcher.from_environment()
            except NovaPlanDispatchError as error:
                self._finish_generated_plan_run_claim(
                    run,
                    lease_token,
                    state="FAILED",
                    error_code="RUNNER_CONFIGURATION_INVALID",
                    error_summary=str(error),
                    action="generated_plan_run.worker_configuration_failed",
                )
                return True
        if dispatcher is None:
            self._finish_generated_plan_run_claim(
                run,
                lease_token,
                state="FAILED",
                error_code="RUNNER_CONFIGURATION_UNAVAILABLE",
                error_summary="Nova plan generation is not enabled for this worker.",
                action="generated_plan_run.worker_configuration_failed",
            )
            return True

        try:
            revision = self._infrastructure_revision(actor, run.revision_id)
            customer_plan = self._infrastructure_plan(actor, revision.infrastructure_plan_id)
            target = (revision.content or {}).get("target") or {}
            connection = self._cloud_connection(actor, str(target.get("connection_id") or ""))
            request_document = run.request_document
            if (
                not isinstance(request_document, dict)
                or canonical_json_digest(request_document) != run.request_sha256
                or request_document.get("organization_id") != run.organization_id
                or request_document.get("project_id") != run.project_id
                or request_document.get("plan_id") != customer_plan.id
                or request_document.get("revision_id") != revision.id
                or request_document.get("revision_sha256") != run.revision_sha256
                or request_document.get("runner_project") != run.codebuild_project
                or request_document.get("plan_role_arn") != connection.plan_role_arn
                or request_document.get("connection_id") != connection.id
            ):
                raise ValueError("durable Nova plan request did not match its stored digest")
            account_id = str(target.get("account_id") or "")
            region = str(target.get("region") or "")
            source_plan_id = (revision.content or {}).get("source_deployment_plan_id")
            latest = self.db.scalar(
                select(InfrastructurePlanRevision)
                .where(
                    InfrastructurePlanRevision.infrastructure_plan_id == customer_plan.id,
                    InfrastructurePlanRevision.organization_id == run.organization_id,
                )
                .order_by(InfrastructurePlanRevision.revision_number.desc())
                .limit(1)
            )
            if (
                customer_plan.project_id != run.project_id
                or revision.state
                not in {InfrastructurePlanState.SUBMITTED, InfrastructurePlanState.APPROVED}
                or not latest
                or not revision_is_current(self.db, revision)
                or revision.content_digest != run.revision_sha256
                or plan_hash(revision.content) != run.revision_sha256
                or connection.provider != "aws"
                or connection.setup_state != "VERIFIED"
                or connection.account_id != account_id
                or connection.plan_role_setup_state != "PROFILE_VERIFIED"
                or connection.plan_role_arn
                != f"arn:aws:iam::{account_id}:role/davdeployPlan-{connection.id}"
                or not connection.external_id_secret_ref
                or not re.fullmatch(r"\d{12}", account_id)
                or not re.fullmatch(r"[a-z]{2}(?:-[a-z0-9]+)+-\d", region)
                or request_document.get("target_account_id") != account_id
                or request_document.get("region") != region
                or request_document.get("generator_model") != self.terraform_generator.model_id
                or request_document.get("runner_project") != dispatcher.project_name
                or request_document.get("connection_id") != connection.id
                or request_document.get("plan_role_arn") != connection.plan_role_arn
                or request_document.get("source_deployment_plan_id") != str(source_plan_id)
                or not source_plan_id
            ):
                raise ValueError(
                    "durable Nova plan request no longer matches its submitted revision"
                )
            if revision.state == InfrastructurePlanState.APPROVED:
                decision = self.db.scalar(
                    select(InfrastructurePlanDecisionRecord).where(
                        InfrastructurePlanDecisionRecord.revision_id == revision.id,
                        InfrastructurePlanDecisionRecord.organization_id == run.organization_id,
                    )
                )
                if (
                    not decision
                    or decision.decision != InfrastructurePlanDecision.APPROVED
                    or decision.approved_digest != run.revision_sha256
                ):
                    raise ValueError("approved customer revision has no matching approval record")
            self._plan(actor, str(source_plan_id))
            self._project(actor, customer_plan.project_id)
        except (PermissionError, ValueError, KeyError) as error:
            self._finish_generated_plan_run_claim(
                run,
                lease_token,
                state="FAILED",
                error_code="DURABLE_REQUEST_INVALID",
                error_summary=str(error),
                action="generated_plan_run.worker_validation_failed",
            )
            return True

        heartbeat_stop = threading.Event()
        lease_lost = threading.Event()
        bind = self.db.get_bind()
        is_sqlite_memory = bind.dialect.name == "sqlite" and bind.url.database == ":memory:"
        heartbeat: threading.Thread | None = None
        if not is_sqlite_memory:
            heartbeat = threading.Thread(
                target=self._renew_generated_plan_run_lease,
                args=(run.id, lease_token, heartbeat_stop, lease_lost),
                daemon=True,
                name=f"davdeploy-nova-plan-lease-{run.id[:8]}",
            )
            heartbeat.start()
        try:
            self._prepare_generated_plan_run(
                actor,
                run,
                lease_token,
                revision=revision,
                customer_plan=customer_plan,
                request_document=request_document,
                dispatcher=dispatcher,
                lease_lost=lease_lost,
            )
        except Exception:  # noqa: BLE001 - worker failures require durable reconciliation
            self.db.rollback()
            phase = run.preparation_phase
            if phase in {"STAGING_INPUT", "VERIFYING_INPUT"}:
                error_code = "INPUT_STAGE_RECONCILIATION_REQUIRED"
                error_summary = (
                    "Input storage could not be confirmed. Verify the exact staged object or "
                    "abandon this attempt before retrying."
                )
            elif phase == "STAGING_BUILD_INPUT":
                error_code = "BUILD_INPUT_STAGE_RECONCILIATION_REQUIRED"
                error_summary = (
                    "CodeBuild has a durable build ID, but its build-scoped input may not have "
                    "been confirmed. Reconcile the exact build input before continuing."
                )
            elif phase == "GENERATING_PROPOSAL":
                error_code = "PROPOSAL_GENERATION_RECONCILIATION_REQUIRED"
                error_summary = (
                    "Proposal generation could not be confirmed. Explicitly abandon it with "
                    "reconcile-generation before retrying with a new key."
                )
            elif phase == "STARTING_BUILD":
                error_code = "BUILD_START_RECONCILIATION_REQUIRED"
                error_summary = (
                    "CodeBuild may have started without returning a build ID. Do not retry this run; "
                    "use reconcile-build to search for one exact build in the configured project."
                )
            else:
                error_code = "WORKER_OUTCOME_UNCERTAIN"
                error_summary = "The worker stopped before its outcome could be confirmed."
            self._finish_generated_plan_run_claim(
                run,
                lease_token,
                state="RECONCILIATION_REQUIRED",
                error_code=error_code,
                error_summary=error_summary,
                action="generated_plan_run.worker_outcome_uncertain",
            )
        finally:
            heartbeat_stop.set()
            if heartbeat:
                heartbeat.join(timeout=NOVA_PLAN_WORKER_HEARTBEAT_SECONDS + 1)
        return True

    def _claim_next_generated_plan_run(self) -> tuple[GeneratedPlanRun, str] | None:
        """Atomically claim one queued run and attach an expiring lease token."""
        candidate = self.db.scalar(
            select(GeneratedPlanRun)
            .where(GeneratedPlanRun.state == "QUEUED")
            .order_by(GeneratedPlanRun.created_at, GeneratedPlanRun.id)
            .limit(1)
        )
        if candidate is None:
            return None
        now = datetime.now(UTC)
        lease_token = secrets.token_hex(32)
        claimed = self.db.execute(
            update(GeneratedPlanRun)
            .where(
                GeneratedPlanRun.id == candidate.id,
                GeneratedPlanRun.organization_id == candidate.organization_id,
                GeneratedPlanRun.request_sha256 == candidate.request_sha256,
                GeneratedPlanRun.state == "QUEUED",
            )
            .values(
                state="PREPARING",
                preparation_lease_token=lease_token,
                preparation_lease_expires_at=now
                + timedelta(seconds=NOVA_PLAN_PREPARATION_LEASE_SECONDS),
                updated_at=now,
            )
            .execution_options(synchronize_session=False)
        )
        if claimed.rowcount != 1:
            self.db.rollback()
            return None
        self.db.commit()
        run = self.db.scalar(
            select(GeneratedPlanRun)
            .where(GeneratedPlanRun.id == candidate.id)
            .execution_options(populate_existing=True)
        )
        return (run, lease_token) if run is not None else None

    def _renew_generated_plan_run_lease(
        self, run_id: str, lease_token: str, stop: threading.Event, lease_lost: threading.Event
    ) -> None:
        """Extend the worker's claim from an independent database session."""
        bind = self.db.get_bind()
        while not stop.wait(NOVA_PLAN_WORKER_HEARTBEAT_SECONDS):
            now = datetime.now(UTC)
            try:
                with Session(bind=bind) as heartbeat_db:
                    renewed = heartbeat_db.execute(
                        update(GeneratedPlanRun)
                        .where(
                            GeneratedPlanRun.id == run_id,
                            GeneratedPlanRun.state == "PREPARING",
                            GeneratedPlanRun.preparation_lease_token == lease_token,
                            GeneratedPlanRun.preparation_lease_expires_at > now,
                        )
                        .values(
                            preparation_lease_expires_at=now
                            + timedelta(seconds=NOVA_PLAN_PREPARATION_LEASE_SECONDS),
                            updated_at=now,
                        )
                        .execution_options(synchronize_session=False)
                    )
                    heartbeat_db.commit()
                if renewed.rowcount != 1:
                    lease_lost.set()
                    return
            except SQLAlchemyError:
                lease_lost.set()
                return

    def _generated_plan_run_lease_is_current(self, run_id: str, lease_token: str) -> bool:
        return (
            self.db.scalar(
                select(GeneratedPlanRun.id).where(
                    GeneratedPlanRun.id == run_id,
                    GeneratedPlanRun.state == "PREPARING",
                    GeneratedPlanRun.preparation_lease_token == lease_token,
                    GeneratedPlanRun.preparation_lease_expires_at > datetime.now(UTC),
                )
            )
            is not None
        )

    def _set_generated_plan_run_phase(
        self, run: GeneratedPlanRun, lease_token: str, phase: str
    ) -> bool:
        """Persist the next external boundary before the worker calls it."""
        updated = self.db.execute(
            update(GeneratedPlanRun)
            .where(
                GeneratedPlanRun.id == run.id,
                GeneratedPlanRun.state == "PREPARING",
                GeneratedPlanRun.preparation_lease_token == lease_token,
                GeneratedPlanRun.preparation_lease_expires_at > datetime.now(UTC),
            )
            .values(preparation_phase=phase, updated_at=datetime.now(UTC))
            .execution_options(synchronize_session=False)
        )
        if updated.rowcount != 1:
            self.db.rollback()
            return False
        self.db.commit()
        # The Core update already committed this value. Mark it as committed in
        # the identity map so Session.commit() cannot flush it back over a later
        # compare-and-set update that clears the phase.
        set_committed_value(run, "preparation_phase", phase)
        return True

    def _finish_generated_plan_run_claim(
        self,
        run: GeneratedPlanRun,
        lease_token: str,
        *,
        state: str,
        error_code: str,
        error_summary: str,
        action: str,
        result_metadata: dict[str, Any] | None = None,
        codebuild_build_id: str | None = None,
        codebuild_build_arn: str | None = None,
        expected_runner_run_id: str | None = None,
        expected_idempotency_token: str | None = None,
    ) -> bool:
        """Finish only the claim still owned by this worker."""
        now = datetime.now(UTC)
        values: dict[str, Any] = {
            "state": state,
            "error_code": error_code,
            "error_summary": error_summary,
            "preparation_lease_token": None,
            "preparation_lease_expires_at": None,
            "finished_at": now if state == "FAILED" else None,
            "updated_at": now,
        }
        if result_metadata is not None:
            values["result_metadata"] = result_metadata
        if state != "RECONCILIATION_REQUIRED":
            values["preparation_phase"] = None
        if codebuild_build_id and codebuild_build_id.startswith(f"{run.codebuild_project}:"):
            values["codebuild_build_id"] = codebuild_build_id
            if codebuild_build_arn and state == "RECONCILIATION_REQUIRED":
                values["result_metadata"] = {"codebuild_build_arn": codebuild_build_arn}
                if run.preparation_phase == "STARTING_BUILD":
                    values["error_code"] = "BUILD_INPUT_STAGE_RECONCILIATION_REQUIRED"
                    values["error_summary"] = (
                        "CodeBuild has a durable build ID, but its build-scoped input may not "
                        "have been confirmed. Reconcile the exact build input before continuing."
                    )
                    values["preparation_phase"] = "STAGING_BUILD_INPUT"
                    values["started_at"] = now
        finished = self.db.execute(
            update(GeneratedPlanRun)
            .where(
                GeneratedPlanRun.id == run.id,
                GeneratedPlanRun.state == "PREPARING",
                GeneratedPlanRun.preparation_lease_token == lease_token,
            )
            .values(**values)
            .execution_options(synchronize_session=False)
        )
        if finished.rowcount != 1:
            self.db.rollback()
            if (
                state == "RECONCILIATION_REQUIRED"
                and codebuild_build_id
                and codebuild_build_id.startswith(f"{run.codebuild_project}:")
                and expected_runner_run_id
                and expected_idempotency_token
            ):
                recovered = self.db.execute(
                    update(GeneratedPlanRun)
                    .where(
                        GeneratedPlanRun.id == run.id,
                        GeneratedPlanRun.state == "RECONCILIATION_REQUIRED",
                        GeneratedPlanRun.error_code == "BUILD_START_RECONCILIATION_REQUIRED",
                        GeneratedPlanRun.preparation_phase == "STARTING_BUILD",
                        GeneratedPlanRun.codebuild_build_id.is_(None),
                        GeneratedPlanRun.runner_run_id == expected_runner_run_id,
                        GeneratedPlanRun.codebuild_idempotency_token == expected_idempotency_token,
                    )
                    .values(
                        state="RECONCILIATION_REQUIRED",
                        codebuild_build_id=codebuild_build_id,
                        result_metadata=(
                            {"codebuild_build_arn": codebuild_build_arn}
                            if codebuild_build_arn
                            else None
                        ),
                        error_code=(
                            "BUILD_INPUT_STAGE_RECONCILIATION_REQUIRED"
                            if codebuild_build_arn
                            else "BUILD_START_RECONCILIATION_REQUIRED"
                        ),
                        error_summary=(
                            "CodeBuild has a durable build ID, but its build-scoped input may not "
                            "have been confirmed. Reconcile the exact build input before continuing."
                            if codebuild_build_arn
                            else error_summary
                        ),
                        preparation_phase=(
                            "STAGING_BUILD_INPUT" if codebuild_build_arn else "STARTING_BUILD"
                        ),
                        preparation_lease_token=None,
                        preparation_lease_expires_at=None,
                        started_at=now,
                        updated_at=now,
                    )
                    .execution_options(synchronize_session=False)
                )
                if recovered.rowcount == 1:
                    self.audit(
                        Principal("system-nova-plan-worker", run.organization_id, "operator"),
                        "generated_plan_run.build_id_recovered",
                        "generated_plan_run",
                        run.id,
                        {
                            "codebuild_project": run.codebuild_project,
                            "codebuild_build_id": codebuild_build_id,
                            "codebuild_build_arn": codebuild_build_arn,
                            "state": "RECONCILIATION_REQUIRED",
                        },
                    )
                    self.db.commit()
                    return True
                self.db.rollback()
            return False
        self.audit(
            Principal("system-nova-plan-worker", run.organization_id, "operator"),
            action,
            "generated_plan_run",
            run.id,
            {
                "state": state,
                "error_code": error_code,
                "codebuild_build_id": codebuild_build_id,
            },
        )
        self.db.commit()
        return True

    def _reconcile_expired_generated_plan_run_leases(self) -> None:
        """Mark abandoned preparation as uncertain; never replay external work."""
        now = datetime.now(UTC)
        expired_runs = list(
            self.db.scalars(
                select(GeneratedPlanRun)
                .where(
                    GeneratedPlanRun.state == "PREPARING",
                    GeneratedPlanRun.preparation_lease_expires_at <= now,
                )
                .order_by(GeneratedPlanRun.preparation_lease_expires_at)
                .limit(100)
            )
        )
        for run in expired_runs:
            self._expire_generated_plan_run_lease(run, now)

    def _expire_generated_plan_run_lease(
        self, run: GeneratedPlanRun, now: datetime | None = None
    ) -> bool:
        """Fence an expired claim and make its uncertain outcome visible."""
        current_time = now or datetime.now(UTC)
        lease_token = run.preparation_lease_token
        if not lease_token:
            return False
        phase = run.preparation_phase
        if phase in {"STAGING_INPUT", "VERIFYING_INPUT"}:
            error_code = "INPUT_STAGE_RECONCILIATION_REQUIRED"
            error_summary = (
                "The worker stopped while staging or verifying input, before any build start. "
                "Verify the exact input object or abandon this attempt before retrying."
            )
        elif phase == "GENERATING_PROPOSAL":
            error_code = "PROPOSAL_GENERATION_RECONCILIATION_REQUIRED"
            error_summary = (
                "The proposal-generation result is uncertain and this request is blocked to avoid "
                "replay. Explicitly abandon it with reconcile-generation before retrying with a new key."
            )
        elif phase == "STARTING_BUILD":
            error_code = "BUILD_START_RECONCILIATION_REQUIRED"
            error_summary = (
                "CodeBuild may have started without returning a build ID. Do not retry this run; "
                "use reconcile-build to search for one exact build in the configured project."
            )
        elif phase == "STAGING_BUILD_INPUT":
            error_code = "BUILD_INPUT_STAGE_RECONCILIATION_REQUIRED"
            error_summary = (
                "CodeBuild has a durable build ID, but its build-scoped input may not have been "
                "confirmed. Reconcile the exact build input before continuing."
            )
        else:
            error_code = "PREPARATION_LEASE_EXPIRED"
            error_summary = (
                "The worker lease expired before its runner start could be confirmed. "
                "Reconcile the request before retrying."
            )
        expired = self.db.execute(
            update(GeneratedPlanRun)
            .where(
                GeneratedPlanRun.id == run.id,
                GeneratedPlanRun.state == "PREPARING",
                GeneratedPlanRun.preparation_lease_token == lease_token,
                GeneratedPlanRun.preparation_lease_expires_at <= current_time,
            )
            .values(
                state="RECONCILIATION_REQUIRED",
                error_code=error_code,
                error_summary=error_summary,
                preparation_lease_token=None,
                preparation_lease_expires_at=None,
                updated_at=current_time,
            )
            .execution_options(synchronize_session=False)
        )
        if expired.rowcount != 1:
            self.db.rollback()
            return False
        self.audit(
            Principal("system-nova-plan-reconcile", run.organization_id, "operator"),
            "generated_plan_run.preparation_expired",
            "generated_plan_run",
            run.id,
            {"state": "RECONCILIATION_REQUIRED", "error_code": error_code},
        )
        self.db.commit()
        return True

    def _resolve_public_commit(self, repository_url: str, ref: str) -> str:
        """The commit a branch (or full SHA) names in a public repository.

        GitHub's REST API comes first. Its unauthenticated quota is per IP, and Lambda's
        egress IPs are shared, so it can refuse with 403 or 429. Then git's smart-HTTP
        ref advertisement, which that quota does not cover, still names every branch head.
        """
        repository_name = self.public_github.repository_name(repository_url)
        try:
            response = httpx.get(
                f"https://api.github.com/repos/{repository_name}/commits/{quote(ref, safe='')}",
                headers=self.public_github._headers(),
                timeout=10,
            )
            response.raise_for_status()
            return str(response.json().get("sha") or "").lower()
        except HTTPError as error:
            refused = getattr(getattr(error, "response", None), "status_code", None) in {403, 429}
            if not refused:
                raise
        response = httpx.get(
            f"https://github.com/{repository_name}.git/info/refs",
            params={"service": "git-upload-pack"},
            headers={"User-Agent": "davdeploy-public-repository-reader"},
            timeout=10,
        )
        response.raise_for_status()
        heads = {
            name: sha
            for sha, name in re.findall(r"([0-9a-f]{40}) (refs/heads/[^\x00\n]+)", response.text)
        }
        if f"refs/heads/{ref}" in heads:
            return heads[f"refs/heads/{ref}"]
        if ref.lower() in heads.values():
            return ref.lower()
        raise ValueError("the source ref is not a branch head the repository advertises")

    def _bind_custom_domain(
        self, principal: Principal, revision: InfrastructurePlanRevision, customer_plan: InfrastructurePlan,
        request_document: dict[str, Any],
    ) -> None:
        """Whether the plan attaches the custom domain is decided now and bound into the request.

        So publishing the validation record makes the next plan a new request,
        and the plan compiles exactly the decision the request recorded. A
        teardown binds it too, so its proposal (and apply scope) still has the
        certificate it destroys.
        """
        binding = self._custom_domain_binding(principal, revision, customer_plan, {})
        if binding is not None:
            request_document["custom_domain"] = {"hostname": binding.hostname, "attach": binding.attach}

    def _bind_source_build(
        self,
        principal: Principal,
        revision: InfrastructurePlanRevision,
        project_id: str,
        request_document: dict[str, Any],
    ) -> None:
        """A new package of the source (a new commit) is a new plan request, planned from that build."""
        source_build = self._source_artifact_build(principal, revision, project_id)
        if source_build is not None:
            request_document["source_artifact_run_id"] = source_build.id

    def _source_artifact_build(
        self,
        principal: Principal,
        revision: InfrastructurePlanRevision,
        project_id: str,
        *,
        run_id: str | None = None,
    ) -> CloudExecutionRun | None:
        """This revision's newest successful packaging run, or the one named."""
        candidates = self.db.scalars(
            select(CloudExecutionRun)
            .where(
                CloudExecutionRun.organization_id == principal.organization_id,
                CloudExecutionRun.project_id == project_id,
                CloudExecutionRun.revision_id == revision.id,
                CloudExecutionRun.content_digest == revision.content_digest,
                CloudExecutionRun.profile == "aws-serverless-api",
                CloudExecutionRun.mode == "AUTHENTICATED_SERVERLESS_CERTIFICATION",
                CloudExecutionRun.state == "ARTIFACT_READY",
                *([CloudExecutionRun.id == run_id] if run_id is not None else []),
            )
            .order_by(CloudExecutionRun.created_at.desc())
            .limit(20)
        )
        return next(
            (candidate for candidate in candidates
             if (candidate.command or {}).get("operation") == "build-artifact"),
            None,
        )

    def _verified_nova_source_artifact(
        self,
        principal: Principal,
        revision: InfrastructurePlanRevision,
        customer_plan: InfrastructurePlan,
        connection: CloudConnection,
        target: dict[str, Any],
        source_artifact_document: dict[str, Any] | None = None,
        expected_run_id: str | None = None,
    ) -> tuple[dict[str, Any], bytes]:
        """Resolve the exact successful artifact build for this immutable revision."""
        expected_binding = None
        if source_artifact_document is not None:
            if (
                not isinstance(source_artifact_document, dict)
                or set(source_artifact_document) != {"binding", "receipt"}
                or not isinstance(source_artifact_document.get("binding"), dict)
                or not isinstance(source_artifact_document.get("receipt"), dict)
            ):
                raise ValueError("durable source-artifact request binding is invalid")
            try:
                expected_binding = ArtifactBuildBinding(**source_artifact_document["binding"])
            except (TypeError, ValueError):
                raise ValueError("durable source-artifact request binding is invalid") from None
        bound_run_id = expected_binding.run_id if expected_binding is not None else expected_run_id
        artifact_run = self._source_artifact_build(
            principal, revision, customer_plan.project_id, run_id=bound_run_id
        )
        if artifact_run is None:
            raise ValueError(
                "a successful pinned source-artifact build is required for this customer revision"
            )
        evidence = artifact_run.evidence if isinstance(artifact_run.evidence, dict) else {}
        environment = evidence.get("execution_environment")
        receipt = (artifact_run.outputs or {}).get("runner_artifact")
        detail = receipt.get("detail") if isinstance(receipt, dict) else None
        application = (revision.content or {}).get("application_analysis") or {}
        repository = application.get("repository") if isinstance(application, dict) else None
        if (
            not isinstance(environment, dict)
            or not isinstance(detail, dict)
            or not isinstance(repository, str)
            or environment.get("DAVDEPLOY_EXECUTION_OPERATION") != "build-artifact"
            or environment.get("DAVDEPLOY_CUSTOMER_CONNECTION_ID") != connection.id
            or environment.get("DAVDEPLOY_CUSTOMER_PROJECT_ID") != customer_plan.project_id
            or environment.get("EXPECTED_AWS_ACCOUNT_ID") != target.get("account_id")
            or environment.get("AWS_REGION") != target.get("region")
            or environment.get("DAVDEPLOY_CUSTOMER_SOURCE_REPOSITORY") != repository
        ):
            raise ValueError("the source-artifact build does not match the approved revision")
        bucket = os.getenv("DAVDEPLOY_CUSTOMER_EXECUTION_STATE_BUCKET", "").strip()
        bucket_owner = (
            os.getenv("DAVDEPLOY_CUSTOMER_EXECUTION_STATE_BUCKET_OWNER")
            or os.getenv("DAVDEPLOY_NOVA_PLAN_BUCKET_OWNER", "")
        ).strip()
        if not bucket or not re.fullmatch(r"[0-9]{12}", bucket_owner):
            raise ValueError("the trusted customer artifact bucket owner is not configured")
        # A virtual machine runs the same verified container image.
        container = (is_container_revision(revision.content or {}) or is_vm_revision(revision.content or {})
                     or is_eks_revision(revision.content or {}))
        static_site = is_static_site_revision(revision.content or {})
        if container != is_container_receipt(receipt) or static_site != is_static_site_receipt(receipt):
            raise ValueError("the source-artifact build does not match the approved revision")
        expected_key = (
            f"davdeploy/customer/{connection.id}/projects/{customer_plan.project_id}/"
            f"artifacts/{revision.content_digest}/{artifact_run.id}/"
            + (IMAGE_ARCHIVE_NAME if container else SITE_ARCHIVE_NAME if static_site else "lambda.zip")
        )
        expected_uri = f"s3://{bucket}/{expected_key}"
        source_commit = str(environment.get("DAVDEPLOY_CUSTOMER_SOURCE_COMMIT") or "")
        if (
            environment.get("DAVDEPLOY_EXECUTION_RESULT_S3_URI")
            != evidence.get("result_s3_uri")
            or detail.get("artifact_s3_uri") != expected_uri
            or detail.get("artifact_version_id") in {None, "", "null"}
            or not isinstance(detail.get("artifact_sha256"), str)
            or not re.fullmatch(r"[a-f0-9]{64}", detail["artifact_sha256"])
            or detail.get("source_repository") != repository
            or detail.get("source_commit") != source_commit
            or not re.fullmatch(r"[a-f0-9]{40}", source_commit)
        ):
            raise ValueError("the source-artifact receipt does not match its durable build")
        binding = ArtifactBuildBinding(
            organization_id=principal.organization_id,
            project_id=customer_plan.project_id,
            connection_id=connection.id,
            revision_id=revision.id,
            revision_sha256=revision.content_digest,
            run_id=artifact_run.id,
            repository=repository,
            source_commit=source_commit,
            bucket=bucket,
            bucket_owner=bucket_owner,
            version_id=str(detail.get("artifact_version_id") or ""),
            artifact_sha256=str(detail.get("artifact_sha256") or ""),
        )
        if expected_binding is not None and (
            asdict(binding) != asdict(expected_binding)
            or receipt != source_artifact_document.get("receipt")
        ):
            raise ValueError("source-artifact build changed after the request was recorded")
        s3 = boto3.client("s3", region_name=os.getenv("AWS_REGION") or str(target["region"]))
        if container:
            # The image is hundreds of MiB; its bytes were verified when the build
            # completed and are verified again where apply restores them.
            try:
                check_bound_container_image(s3, binding, receipt)
            except ValueError:
                raise ValueError("the exact container image could not be verified") from None
            return source_artifact_document or {"binding": asdict(binding), "receipt": receipt}, b""
        if static_site:
            try:
                check_bound_static_site(s3, binding, receipt)
            except ValueError:
                raise ValueError("the exact static site could not be verified") from None
            return source_artifact_document or {"binding": asdict(binding), "receipt": receipt}, b""
        try:
            source = read_bound_source_artifact(s3, binding, receipt)
        except (BotoCoreError, ClientError, OSError, TypeError, ValueError):
            raise ValueError("the exact source artifact could not be verified") from None
        return source_artifact_document or {"binding": asdict(binding), "receipt": receipt}, source.content

    def _prepare_generated_plan_run(
        self,
        principal: Principal,
        run: GeneratedPlanRun,
        lease_token: str,
        *,
        revision: InfrastructurePlanRevision,
        customer_plan: InfrastructurePlan,
        request_document: dict[str, Any],
        dispatcher: NovaPlanOnlyDispatcher,
        lease_lost: threading.Event,
    ) -> dict[str, Any]:
        if (
            run.organization_id != principal.organization_id
            or run.requester_subject != principal.subject
            or run.state != "PREPARING"
            or run.preparation_lease_token != lease_token
        ):
            return self.generated_plan_run_detail(principal, run.id)
        runner_run_id = run.runner_run_id or run.id
        idempotency_token = run.codebuild_idempotency_token
        expected_input_key = dispatcher.input_key(runner_run_id)
        if (
            run.input_key != expected_input_key
            or run.result_key != dispatcher.result_key(runner_run_id)
            or not isinstance(idempotency_token, str)
            or idempotency_token != runner_run_id
        ):
            raise ValueError("durable Nova plan attempt keys did not match the stored runner ID")
        target = (revision.content or {}).get("target") or {}
        connection = self._cloud_connection(principal, str(target.get("connection_id") or ""))
        ownership_scope = self._generated_plan_ownership_scope(
            principal,
            customer_plan.project_id,
            customer_plan.id,
            revision.id,
            target.get("environment_id"),
        )
        build = None
        generated = None
        proposal_sha256 = run.proposal_sha256
        input_sha256 = run.input_sha256
        input_version_id = run.input_version_id
        request_payload: dict[str, Any] | None = None
        source_artifact_content: bytes | None = None
        try:
            if lease_lost.is_set() or not self._generated_plan_run_lease_is_current(
                run.id, lease_token
            ):
                raise NovaPlanDispatchError(
                    "Nova plan worker lease was lost before generation", outcome_uncertain=True
                )

            if input_version_id:
                if not proposal_sha256 or not input_sha256:
                    raise ValueError("durable staged Nova input is missing its digest binding")
                if not self._set_generated_plan_run_phase(run, lease_token, "VERIFYING_INPUT"):
                    raise NovaPlanDispatchError(
                        "Nova plan worker lease was lost before input verification",
                        outcome_uncertain=True,
                        phase="input_stage",
                    )
                inspected_version = dispatcher.inspect_staged_input(
                    runner_run_id, run.input_key, input_sha256
                )
                if inspected_version != input_version_id:
                    raise NovaPlanDispatchError(
                        "Nova plan input version no longer matches the durable attempt",
                        outcome_uncertain=True,
                        phase="input_stage",
                    )
            else:
                if not self._set_generated_plan_run_phase(run, lease_token, "GENERATING_PROPOSAL"):
                    raise NovaPlanDispatchError(
                        "Nova plan worker lease was lost before generation",
                        outcome_uncertain=True,
                    )
                source_artifact_document, source_artifact_content = (
                    self._verified_nova_source_artifact(
                        principal,
                        revision,
                        customer_plan,
                        connection,
                        target,
                        expected_run_id=request_document.get("source_artifact_run_id"),
                    )
                )
                blueprint_context = _nova_blueprint_context(
                    principal,
                    revision,
                    customer_plan,
                    target,
                    source_artifact_document,
                    plan_run_id=run.id,
                    custom_domain=bound_custom_domain(request_document),
                    app_settings=app_settings_binding(request_document),
                )
                generated = self.nova_blueprint_selector(
                    gateway=getattr(self.terraform_generator, "gateway", None),
                    model_id=getattr(self.terraform_generator, "model_id", ""),
                    approved_plan=revision.content,
                    tenant=TenantScope(
                        organization_id=principal.organization_id,
                        workspace_id=principal.organization_id,
                        project_id=customer_plan.project_id,
                        actor_id=principal.subject,
                    ),
                    context=blueprint_context,
                    timeout_seconds=getattr(self.terraform_generator, "timeout_seconds", 60),
                )
                proposal, carries_source_artifact = _validate_nova_blueprint_result(
                    generated,
                    revision_id=revision.id,
                    region=target.get("region"),
                    source_artifact_document=source_artifact_document,
                    source_artifact_content=source_artifact_content,
                )
                proposal_sha256 = canonical_json_digest(proposal.model_dump(mode="json"))
                request_payload = _nova_plan_request_payload(
                    request_document,
                    run,
                    runner_run_id,
                    revision,
                    customer_plan,
                    connection,
                    ownership_scope,
                    proposal,
                    proposal_sha256,
                    source_artifact_document,
                    carries_source_artifact,
                )
                expected_input_sha256 = canonical_json_digest(request_payload)
                if lease_lost.is_set() or not self._generated_plan_run_lease_is_current(
                    run.id, lease_token
                ):
                    raise NovaPlanDispatchError(
                        "Nova plan worker lease was lost before input staging",
                        outcome_uncertain=True,
                    )
                prepared = self.db.execute(
                    update(GeneratedPlanRun)
                    .where(
                        GeneratedPlanRun.id == run.id,
                        GeneratedPlanRun.state == "PREPARING",
                        GeneratedPlanRun.preparation_lease_token == lease_token,
                    )
                    .values(
                        proposal_sha256=proposal_sha256,
                        input_sha256=expected_input_sha256,
                        input_version_id=None,
                        preparation_phase="STAGING_INPUT",
                        updated_at=datetime.now(UTC),
                    )
                    .execution_options(synchronize_session=False)
                )
                if prepared.rowcount != 1:
                    self.db.rollback()
                    raise NovaPlanDispatchError(
                        "Nova plan worker lease was lost before input staging",
                        outcome_uncertain=True,
                    )
                run.proposal_sha256 = proposal_sha256
                run.input_sha256 = expected_input_sha256
                run.input_version_id = None
                run.preparation_phase = "STAGING_INPUT"
                self.audit(
                    Principal("system-nova-plan-worker", run.organization_id, "operator"),
                    "generated_plan_run.input_stage_started",
                    "generated_plan_run",
                    run.id,
                    {
                        "runner_run_id": runner_run_id,
                        "input_key": run.input_key,
                        "input_sha256": expected_input_sha256,
                        "proposal_sha256": proposal_sha256,
                    },
                )
                self.db.commit()

                input_key, input_sha256, input_version_id = dispatcher.stage_input(
                    runner_run_id, request_payload
                )
                if input_key != run.input_key or input_sha256 != expected_input_sha256:
                    raise NovaPlanDispatchError(
                        "Nova plan input did not match its durable digest binding",
                        outcome_uncertain=True,
                        phase="input_stage",
                    )
                staged = self.db.execute(
                    update(GeneratedPlanRun)
                    .where(
                        GeneratedPlanRun.id == run.id,
                        GeneratedPlanRun.state == "PREPARING",
                        GeneratedPlanRun.preparation_lease_token == lease_token,
                    )
                    .values(
                        input_version_id=input_version_id,
                        updated_at=datetime.now(UTC),
                    )
                    .execution_options(synchronize_session=False)
                )
                if staged.rowcount != 1:
                    self.db.rollback()
                    raise NovaPlanDispatchError(
                        "Nova plan worker lease was lost after input staging",
                        outcome_uncertain=True,
                        phase="input_stage",
                    )
                run.input_version_id = input_version_id
                response_usage = generated.response.usage
                self._record_model_usage(
                    principal,
                    {
                        "request_id": generated.response.request.request_id,
                        "provider": generated.response.request.provider,
                        "model": generated.response.request.model,
                        "prompt_version": generated.response.request.prompt_version,
                        "usage": response_usage.model_dump(mode="json") if response_usage else {},
                        "attempt_count": (response_usage.retry_count + 1) if response_usage else 1,
                        "retry_count": response_usage.retry_count if response_usage else 0,
                        "latency_ms": response_usage.latency_ms if response_usage else None,
                        "measured_at": (
                            response_usage.measured_at.isoformat() if response_usage else None
                        ),
                        "estimated_cost_usd": (
                            response_usage.estimated_cost_usd if response_usage else None
                        ),
                    },
                )
                self.audit(
                    Principal("system-nova-plan-worker", run.organization_id, "operator"),
                    "generated_plan_run.input_staged",
                    "generated_plan_run",
                    run.id,
                    {
                        "input_sha256": input_sha256,
                        "input_version_id": input_version_id,
                        "proposal_sha256": proposal_sha256,
                        "state": run.state,
                    },
                )
                self.db.commit()

            if not proposal_sha256 or not input_sha256 or not input_version_id:
                raise ValueError("durable Nova input staging is incomplete")
            if lease_lost.is_set() or not self._generated_plan_run_lease_is_current(
                run.id, lease_token
            ):
                raise NovaPlanDispatchError(
                    "Nova plan worker lease was lost before the runner start",
                    outcome_uncertain=True,
                    phase="input_stage",
                )
            if not self._set_generated_plan_run_phase(run, lease_token, "STARTING_BUILD"):
                raise NovaPlanDispatchError(
                    "Nova plan worker lease was lost before the runner start",
                    outcome_uncertain=True,
                    phase="input_stage",
                )
            build = dispatcher.start_build(runner_run_id, idempotency_token)
            if (
                build.project_name != run.codebuild_project
                or build.run_id != runner_run_id
                or not build.build_arn
            ):
                raise NovaPlanDispatchError(
                    "Nova plan build identity did not match its durable request",
                    outcome_uncertain=True,
                    phase="build_start",
                )
            self._persist_build_start_and_stage_scoped_input(
                run,
                lease_token,
                dispatcher,
                build,
                request_payload=request_payload,
                source_artifact_content=source_artifact_content,
            )
        except NovaTerraformGenerationFailed as error:
            self.db.rollback()
            generation_uncertain = error.outcome_uncertain
            generation_diagnostics = {
                "failure_code": error.failure_code,
                "model": self.terraform_generator.model_id,
                "prompt_version": NOVA_BLUEPRINT_SELECTION_PROMPT_VERSION,
                "attempt_count": error.attempt_count,
                "retry_count": error.usage.retry_count,
                "input_tokens": error.usage.input_tokens,
                "output_tokens": error.usage.output_tokens,
                "latency_ms": error.usage.latency_ms,
                "estimated_cost_usd": error.usage.estimated_cost_usd,
                "validation_feedback": list(error.validation_feedback),
            }
            if error.provider_error_category is not None:
                generation_diagnostics["provider_error_category"] = (
                    error.provider_error_category
                )
            if error.structured_response_category is not None:
                generation_diagnostics["structured_response_category"] = (
                    error.structured_response_category
                )
            self._finish_generated_plan_run_claim(
                run,
                lease_token,
                state="RECONCILIATION_REQUIRED" if generation_uncertain else "FAILED",
                error_code=(
                    "PROPOSAL_GENERATION_RECONCILIATION_REQUIRED"
                    if generation_uncertain
                    else "NOVA_GENERATION_FAILED"
                ),
                error_summary=(
                    "The provider response was lost or could not be confirmed. Explicitly abandon "
                    "this attempt with reconcile-generation before retrying with a new key."
                    if generation_uncertain
                    else "Nova could not produce a validated proposal. Review the request and try again."
                ),
                action=(
                    "generated_plan_run.generation_uncertain"
                    if generation_uncertain
                    else "generated_plan_run.generation_failed"
                ),
                result_metadata={"generation_diagnostics": generation_diagnostics},
            )
            self._record_model_usage(
                Principal("system-nova-plan-worker", run.organization_id, "operator"),
                {
                    "provider": "bedrock",
                    "model": self.terraform_generator.model_id,
                    "prompt_version": NOVA_BLUEPRINT_SELECTION_PROMPT_VERSION,
                    "usage": error.usage.model_dump(mode="json"),
                    "attempt_count": error.attempt_count,
                    "retry_count": error.usage.retry_count,
                    "latency_ms": error.usage.latency_ms,
                    "measured_at": error.usage.measured_at.isoformat(),
                    "estimated_cost_usd": error.usage.estimated_cost_usd,
                    "failure": "generation_failed",
                    "evidence": [_model_evidence_summary(item) for item in error.evidence],
                },
            )
            self.db.commit()
        except NovaPlanDispatchError as error:
            self.db.rollback()
            uncertain = error.outcome_uncertain
            input_stage_failure = error.phase == "input_stage"
            build_input_stage_failure = error.phase == "build_input_stage"
            proposal_uncertain = uncertain and run.preparation_phase == "GENERATING_PROPOSAL"
            build_start_uncertain = uncertain and run.preparation_phase == "STARTING_BUILD"
            self._finish_generated_plan_run_claim(
                run,
                lease_token,
                state="RECONCILIATION_REQUIRED" if uncertain else "FAILED",
                error_code=(
                    "BUILD_INPUT_STAGE_RECONCILIATION_REQUIRED"
                    if build_input_stage_failure and uncertain
                    else "INPUT_STAGE_RECONCILIATION_REQUIRED"
                    if input_stage_failure and uncertain
                    else "INPUT_STAGE_FAILED"
                    if input_stage_failure
                    else "PROPOSAL_GENERATION_RECONCILIATION_REQUIRED"
                    if proposal_uncertain
                    else "BUILD_START_RECONCILIATION_REQUIRED"
                    if build_start_uncertain
                    else "DISPATCH_UNCERTAIN"
                    if uncertain
                    else "DISPATCH_FAILED"
                ),
                error_summary=(
                    "The build-scoped input could not be confirmed. Reconcile the exact build input before retrying."
                    if build_input_stage_failure and uncertain
                    else "Input storage could not be confirmed. Verify the exact staged object or "
                    "abandon this attempt before retrying."
                    if input_stage_failure and uncertain
                    else str(error)
                    if input_stage_failure
                    else "Proposal generation could not be confirmed. Explicitly abandon it with "
                    "reconcile-generation before retrying with a new key."
                    if proposal_uncertain
                    else "CodeBuild may have started without returning a build ID. Do not retry this run; "
                    "use reconcile-build to search for one exact build in the configured project."
                    if build_start_uncertain
                    else "The build start could not be confirmed. Check the run status before retrying."
                    if uncertain
                    else str(error)
                ),
                action="generated_plan_run.dispatch_failed",
                codebuild_build_id=build.build_id if build else None,
                codebuild_build_arn=build.build_arn if build else None,
                expected_runner_run_id=runner_run_id,
                expected_idempotency_token=idempotency_token,
            )
        except ModelGatewayUnavailable as error:
            self.db.rollback()
            generation_uncertain = error.outcome_uncertain
            self._finish_generated_plan_run_claim(
                run,
                lease_token,
                state="RECONCILIATION_REQUIRED" if generation_uncertain else "FAILED",
                error_code=(
                    "PROPOSAL_GENERATION_RECONCILIATION_REQUIRED"
                    if generation_uncertain
                    else "NOVA_GENERATION_UNAVAILABLE"
                ),
                error_summary=(
                    "The provider response was lost or could not be confirmed. Explicitly abandon "
                    "this attempt with reconcile-generation before retrying with a new key."
                    if generation_uncertain
                    else "Nova could not complete this plan request. Try again later."
                ),
                action=(
                    "generated_plan_run.generation_uncertain"
                    if generation_uncertain
                    else "generated_plan_run.generation_unavailable"
                ),
            )
        except ValueError as error:
            self.db.rollback()
            self._finish_generated_plan_run_claim(
                run,
                lease_token,
                state="FAILED",
                error_code="PREPARATION_REJECTED",
                error_summary=str(error),
                action="generated_plan_run.preparation_rejected",
            )
        except SQLAlchemyError:
            self.db.rollback()
            phase = run.preparation_phase
            if phase == "STAGING_BUILD_INPUT":
                error_code = "BUILD_INPUT_STAGE_RECONCILIATION_REQUIRED"
                error_summary = (
                    "CodeBuild has a durable build ID, but its build-scoped input may not have "
                    "been confirmed. Reconcile the exact build input before continuing."
                )
                action = "generated_plan_run.build_input_stage_uncertain"
            elif build or phase == "STARTING_BUILD":
                error_code = "BUILD_START_RECONCILIATION_REQUIRED"
                error_summary = (
                    "CodeBuild may have started without a durable completion record. Do not retry "
                    "this run; use reconcile-build or reconcile the recorded build ID."
                )
                action = "generated_plan_run.build_start_uncertain"
            elif phase in {"STAGING_INPUT", "VERIFYING_INPUT"}:
                error_code = "INPUT_STAGE_RECONCILIATION_REQUIRED"
                error_summary = (
                    "Input storage could not be confirmed. Verify the exact staged object or "
                    "abandon this attempt before retrying."
                )
                action = "generated_plan_run.input_stage_uncertain"
            elif phase == "GENERATING_PROPOSAL":
                error_code = "PROPOSAL_GENERATION_RECONCILIATION_REQUIRED"
                error_summary = (
                    "Proposal generation could not be confirmed. Explicitly abandon it with "
                    "reconcile-generation before retrying with a new key."
                )
                action = "generated_plan_run.generation_uncertain"
            else:
                error_code = "PREPARATION_OUTCOME_UNCERTAIN"
                error_summary = (
                    "The request could not be fully confirmed. Check its status before retrying."
                )
                action = "generated_plan_run.preparation_uncertain"
            self._finish_generated_plan_run_claim(
                run,
                lease_token,
                state="RECONCILIATION_REQUIRED",
                error_code=error_code,
                error_summary=error_summary,
                action=action,
                codebuild_build_id=build.build_id if build else None,
                codebuild_build_arn=build.build_arn if build else None,
                expected_runner_run_id=runner_run_id,
                expected_idempotency_token=idempotency_token,
            )
        return self.generated_plan_run_detail(principal, run.id)

    def generated_plan_run_detail(self, principal: Principal, run_id: str) -> dict[str, Any]:
        run = self.db.scalar(
            select(GeneratedPlanRun)
            .where(
                GeneratedPlanRun.id == run_id,
                GeneratedPlanRun.organization_id == principal.organization_id,
            )
            .execution_options(populate_existing=True)
        )
        if not run:
            raise PermissionError("generated plan request not found in this organization")
        if (
            not self._is_workspace_administrator(principal)
            and run.requester_subject != principal.subject
        ):
            raise PermissionError("generated plan request is not visible to this user")
        expiry = run.preparation_lease_expires_at
        if run.state == "PREPARING" and expiry:
            if expiry.tzinfo is None:
                expiry = expiry.replace(tzinfo=UTC)
            if expiry <= datetime.now(UTC):
                self._expire_generated_plan_run_lease(run)
                refreshed = self.db.scalar(
                    select(GeneratedPlanRun)
                    .where(GeneratedPlanRun.id == run_id)
                    .execution_options(populate_existing=True)
                )
                if refreshed is not None:
                    run = refreshed
        return self._generated_plan_run_payload(run)

    def generated_plan_run_history(
        self,
        principal: Principal,
        project_id: str,
        *,
        limit: int = 20,
        cursor: str | None = None,
        revision_id: str | None = None,
    ) -> dict[str, Any]:
        """List bounded, customer-safe plan status for one authorized project."""
        project = self._project(principal, project_id)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValueError("plan history page size must be between 1 and 100")

        visibility = [
            GeneratedPlanRun.organization_id == principal.organization_id,
            GeneratedPlanRun.project_id == project.id,
        ]
        if not self._is_workspace_administrator(principal):
            visibility.append(GeneratedPlanRun.requester_subject == principal.subject)
        if revision_id is not None:
            try:
                canonical_revision_id = str(uuid.UUID(revision_id))
            except (AttributeError, TypeError, ValueError):
                raise ValueError("plan history revision is invalid") from None
            revision_exists = self.db.scalar(
                select(InfrastructurePlanRevision.id)
                .join(
                    InfrastructurePlan,
                    InfrastructurePlanRevision.infrastructure_plan_id == InfrastructurePlan.id,
                )
                .where(
                    InfrastructurePlanRevision.id == canonical_revision_id,
                    InfrastructurePlanRevision.organization_id == principal.organization_id,
                    InfrastructurePlan.organization_id == principal.organization_id,
                    InfrastructurePlan.project_id == project.id,
                )
            )
            if revision_exists is None:
                raise PermissionError("plan revision not found for this project")
            visibility.append(GeneratedPlanRun.revision_id == canonical_revision_id)

        query = (
            select(
                GeneratedPlanRun,
                InfrastructurePlan.title,
                InfrastructurePlanRevision.revision_number,
            )
            .join(
                InfrastructurePlanRevision,
                GeneratedPlanRun.revision_id == InfrastructurePlanRevision.id,
            )
            .join(
                InfrastructurePlan,
                InfrastructurePlanRevision.infrastructure_plan_id == InfrastructurePlan.id,
            )
            .where(
                *visibility,
                InfrastructurePlan.organization_id == principal.organization_id,
                InfrastructurePlan.project_id == project.id,
                InfrastructurePlanRevision.organization_id == principal.organization_id,
            )
        )
        if cursor is not None:
            try:
                canonical_cursor = str(uuid.UUID(cursor))
            except (AttributeError, TypeError, ValueError):
                raise ValueError("plan history cursor is invalid") from None
            anchor = self.db.scalar(
                select(GeneratedPlanRun).where(
                    *visibility,
                    GeneratedPlanRun.id == canonical_cursor,
                )
            )
            if anchor is None:
                raise PermissionError("plan history cursor is not visible")
            query = query.where(
                or_(
                    GeneratedPlanRun.created_at < anchor.created_at,
                    and_(
                        GeneratedPlanRun.created_at == anchor.created_at,
                        GeneratedPlanRun.id < anchor.id,
                    ),
                )
            )

        selected = list(
            self.db.execute(
                query.order_by(
                    GeneratedPlanRun.created_at.desc(), GeneratedPlanRun.id.desc()
                ).limit(limit + 1)
            )
        )
        has_more = len(selected) > limit
        page = selected[:limit]
        now = datetime.now(UTC)
        for run, _, _ in page:
            expiry = run.preparation_lease_expires_at
            if run.state == "PREPARING" and expiry is not None:
                if expiry.tzinfo is None:
                    expiry = expiry.replace(tzinfo=UTC)
                if expiry <= now:
                    self._expire_generated_plan_run_lease(run, now)
                    self.db.refresh(run)

        return {
            "project_id": project.id,
            "items": [
                self._generated_plan_run_history_payload(run, title, revision_number)
                for run, title, revision_number in page
            ],
            "next_cursor": page[-1][0].id if has_more and page else None,
        }

    def _generated_plan_run_history_payload(
        self, run: GeneratedPlanRun, plan_title: str, revision_number: int
    ) -> dict[str, Any]:
        """Add customer labels to the established safe run-status projection."""
        return self._generated_plan_run_payload(run) | {
            "plan_title": plan_title,
            "revision_number": revision_number,
        }

    def _apply_source_runs(
        self, organization_id: str, apply_runs: list[GeneratedPlanApplyRun]
    ) -> dict[str, GeneratedPlanRun]:
        """Plan requests behind apply runs, keyed by the id each apply run records.

        An apply run records its artifact's run id, which is the request id or,
        after an explicit retry, the request's runner id.
        """
        ids = {apply_run.source_plan_run_id for apply_run in apply_runs}
        if not ids:
            return {}
        runs = self.db.scalars(
            select(GeneratedPlanRun).where(
                GeneratedPlanRun.organization_id == organization_id,
                or_(GeneratedPlanRun.id.in_(ids), GeneratedPlanRun.runner_run_id.in_(ids)),
            )
        )
        found: dict[str, GeneratedPlanRun] = {}
        for run in runs:
            for key in (run.id, run.runner_run_id):
                if key in ids:
                    found[key] = run
        return found

    def _artifact_source_run(self, artifact: GeneratedPlanArtifact) -> GeneratedPlanRun | None:
        """The plan request that produced an artifact.

        An artifact records the runner run id, which an apply run keeps as its
        ``source_plan_run_id``. It equals the request id on the first attempt;
        an explicit retry gives the same request a new runner id.
        """
        return self.db.scalar(
            select(GeneratedPlanRun).where(
                GeneratedPlanRun.organization_id == artifact.organization_id,
                or_(
                    GeneratedPlanRun.id == artifact.run_id,
                    GeneratedPlanRun.runner_run_id == artifact.run_id,
                ),
            )
        )

    def create_generated_plan_apply_run(
        self,
        principal: Principal,
        artifact_id: str,
        provided_manifest_sha256: str,
        idempotency_key: str,
        database_final_snapshot: str = "RETAIN",
    ) -> dict[str, Any]:
        """Queue one exact saved-plan apply request after its immutable approval.

        A teardown may discard its database's final snapshot; that choice is
        bound into the request, and so into its digest and idempotency.
        """
        _require_snapshot_choice(database_final_snapshot)
        if principal.role != "administrator":
            raise PermissionError("workspace administrator role required for exact-plan apply")
        if os.getenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_RUNNER_READY", "false").lower() != "true":
            raise ValueError("Nova exact-plan apply runner is not ready")
        project = os.getenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_PROJECT", "").strip()
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{1,254}", project):
            raise ValueError("Nova exact-plan apply project is not configured")
        if not isinstance(idempotency_key, str) or not re.fullmatch(
            r"[A-Za-z0-9._:-]{16,128}", idempotency_key
        ):
            raise ValueError("apply idempotency key is invalid")

        artifact = self.db.scalar(
            select(GeneratedPlanArtifact)
            .where(
                GeneratedPlanArtifact.id == artifact_id,
                GeneratedPlanArtifact.organization_id == principal.organization_id,
            )
            .with_for_update()
        )
        if artifact is None:
            raise PermissionError("generated plan artifact not found in this organization")
        if artifact.manifest_sha256 != provided_manifest_sha256:
            raise ValueError("generated plan apply digest does not match this artifact")
        manifest = artifact.manifest
        if canonical_json_digest(manifest) != artifact.manifest_sha256:
            raise ValueError("generated plan manifest failed integrity verification")
        approval = self.db.scalar(
            select(GeneratedPlanApproval)
            .where(
                GeneratedPlanApproval.artifact_id == artifact.id,
                GeneratedPlanApproval.organization_id == principal.organization_id,
            )
            .with_for_update()
        )
        source_run = self._artifact_source_run(artifact)
        revision = self.db.get(InfrastructurePlanRevision, artifact.revision_id)
        plan = self.db.get(InfrastructurePlan, revision.infrastructure_plan_id) if revision else None
        tenant = manifest.get("tenant") or {}
        target = manifest.get("target") or {}
        boundary = manifest.get("planning_boundary") or {}
        digests = manifest.get("digests") or {}
        if (
            approval is None
            or source_run is None
            or revision is None
            or plan is None
            or approval.approved_manifest_sha256 != artifact.manifest_sha256
            or approval.project_id != artifact.project_id
            or approval.revision_id != artifact.revision_id
            or approval.creator_subject != artifact.created_by_subject
            or source_run.organization_id != artifact.organization_id
            or source_run.project_id != artifact.project_id
            or source_run.revision_id != artifact.revision_id
            or revision.organization_id != artifact.organization_id
            or revision.state != "APPROVED"
            or revision.content_digest != digests.get("customer_revision_sha256")
            or revision.content_digest != plan_hash(revision.content)
            or plan.organization_id != artifact.organization_id
            or plan.project_id != artifact.project_id
            or tenant.get("organization_id") != artifact.organization_id
            or tenant.get("project_id") != artifact.project_id
            or tenant.get("revision_id") != artifact.revision_id
            or target.get("account_id") != artifact.target_account_id
            or target.get("region") != artifact.region
            or boundary.get("approval_allowed") is not True
            or boundary.get("execution_allowed") is not True
            or not has_complete_pricing_evidence(manifest)
        ):
            raise ValueError("current exact-plan approval and execution bindings are required")
        _require_snapshot_choice(
            database_final_snapshot,
            teardown=self._plan_mode_fields(source_run)["plan_mode"] == "destroy" and destroy_only_manifest(manifest),
        )
        if as_aware_utc(artifact.expires_at) <= datetime.now(UTC):
            raise ValueError("generated plan artifact has expired")
        if not all(
            (
                artifact.artifact_bucket,
                artifact.artifact_key,
                artifact.artifact_version_id,
                artifact.saved_plan_sha256,
                artifact.workspace_artifact_bucket,
                artifact.workspace_artifact_key,
                artifact.workspace_artifact_version_id,
                artifact.workspace_sha256,
            )
        ):
            raise ValueError("stored saved plan and execution workspace are required")

        request_document = {
            "contract_version": 1,
            "organization_id": artifact.organization_id,
            "project_id": artifact.project_id,
            "revision_id": artifact.revision_id,
            "revision_sha256": revision.content_digest,
            "source_plan_run_id": artifact.run_id,
            "artifact_id": artifact.id,
            "approval_id": approval.id,
            "manifest_sha256": artifact.manifest_sha256,
            "target": {
                "account_id": artifact.target_account_id,
                "region": artifact.region,
            },
            "digests": digests,
            "saved_plan": {
                "bucket": artifact.artifact_bucket,
                "key": artifact.artifact_key,
                "version_id": artifact.artifact_version_id,
                "size_bytes": artifact.artifact_size_bytes,
                "sha256": artifact.saved_plan_sha256,
            },
            "execution_workspace": {
                "bucket": artifact.workspace_artifact_bucket,
                "key": artifact.workspace_artifact_key,
                "version_id": artifact.workspace_artifact_version_id,
                "size_bytes": artifact.workspace_artifact_size_bytes,
                "sha256": artifact.workspace_sha256,
            },
            "requester_subject": principal.subject,
            **_snapshot_choice_fields(database_final_snapshot),
        }
        request_sha256 = canonical_json_digest(request_document)
        idempotency_sha256 = hashlib.sha256(idempotency_key.encode()).hexdigest()
        existing = self.db.scalar(
            select(GeneratedPlanApplyRun).where(
                GeneratedPlanApplyRun.organization_id == artifact.organization_id,
                GeneratedPlanApplyRun.idempotency_key_sha256 == idempotency_sha256,
            )
        )
        if existing is None:
            existing = self.db.scalar(
                select(GeneratedPlanApplyRun).where(
                    GeneratedPlanApplyRun.artifact_id == artifact.id
                )
            )
        if existing is not None:
            if existing.request_sha256 != request_sha256:
                raise ValueError("apply request conflicts with an existing exact-plan run")
            self._wake_generated_plan_apply_run(existing)
            return self.generated_plan_apply_run_detail(principal, existing.id)
        self._require_no_apply_in_flight(artifact)
        self._require_build_capacity(principal, teardown=self._plan_mode_fields(source_run)["plan_mode"] == "destroy")
        self.admit_subscription_operation(
            principal,
            "execution_jobs",
            f"exact-plan-apply:{idempotency_sha256}",
        )

        run_id = str(uuid.uuid4())
        run = GeneratedPlanApplyRun(
            id=run_id,
            organization_id=artifact.organization_id,
            project_id=artifact.project_id,
            revision_id=artifact.revision_id,
            source_plan_run_id=artifact.run_id,
            artifact_id=artifact.id,
            approval_id=approval.id,
            requester_subject=principal.subject,
            idempotency_key_sha256=idempotency_sha256,
            request_sha256=request_sha256,
            manifest_sha256=artifact.manifest_sha256,
            runner_run_id=run_id,
            codebuild_idempotency_token=hashlib.sha256(
                f"davdeploy:nova-exact-plan-apply:{run_id}".encode()
            ).hexdigest(),
            codebuild_project=project,
            state="QUEUED",
            request_document=request_document,
        )
        self.db.add(run)
        self.audit(
            principal,
            "generated_plan_apply.requested",
            "generated_plan_apply_run",
            run_id,
            {
                "artifact_id": artifact.id,
                "approval_id": approval.id,
                "manifest_sha256": artifact.manifest_sha256,
                "request_sha256": request_sha256,
                "target_account_id": artifact.target_account_id,
                "region": artifact.region,
                "database_final_snapshot": database_final_snapshot,
            },
        )
        try:
            self.db.commit()
        except IntegrityError as error:
            self.db.rollback()
            existing = self.db.scalar(
                select(GeneratedPlanApplyRun).where(
                    GeneratedPlanApplyRun.organization_id == artifact.organization_id,
                    GeneratedPlanApplyRun.artifact_id == artifact.id,
                )
            )
            if existing is None or existing.request_sha256 != request_sha256:
                raise ValueError("apply request could not be queued once") from error
            self._wake_generated_plan_apply_run(existing)
            return self.generated_plan_apply_run_detail(principal, existing.id)
        self._wake_generated_plan_apply_run(run)
        return self.generated_plan_apply_run_detail(principal, run.id)

    def _require_no_apply_in_flight(self, artifact: GeneratedPlanArtifact) -> None:
        """One deploy per project at a time. The project row is locked so two requests cannot both pass;
        Terraform's state lock and the saved plan's state serial remain the runner's own guards."""
        self.db.scalar(select(Project).where(Project.id == artifact.project_id).with_for_update())
        running = self.db.scalar(
            select(GeneratedPlanApplyRun.id).where(
                GeneratedPlanApplyRun.organization_id == artifact.organization_id,
                GeneratedPlanApplyRun.project_id == artifact.project_id,
                GeneratedPlanApplyRun.state.in_(APPLY_IN_FLIGHT_STATES),
            ).limit(1)
        )
        if running is not None:
            raise ValueError("another deploy of this project is running; wait for it to finish")

    def _wake_generated_plan_apply_run(self, run: GeneratedPlanApplyRun) -> None:
        """Wake the durable worker for queued runs, including safe idempotent retries."""
        if run.state == "QUEUED":
            self._wake_worker("generated_plan_apply_run", run.id)

    def retry_generated_plan_apply_dispatch(
        self, principal: Principal, apply_run_id: str
    ) -> dict[str, Any]:
        """Re-queue an apply that provably never ran Terraform against the customer.

        Two cases are safe:
        - The dispatch recorded no build. The worker looks up any build carrying
          this run's runner ID before it starts one, so a build that did start
          is adopted, never duplicated.
        - The build failed before the credential broker issued customer
          credentials. The broker commits ``nova_apply_credentials.issued``
          before returning credentials, so without that record the build could
          not have changed customer resources. The run gets a fresh runner ID
          and idempotency token, so the old failed build is not adopted.
        """
        if principal.role != "administrator":
            raise PermissionError("workspace administrator role required for exact-plan apply")
        if os.getenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_RUNNER_READY", "false").lower() != "true":
            raise ValueError("Nova exact-plan apply runner is not ready")
        try:
            canonical_id = str(uuid.UUID(apply_run_id))
        except (AttributeError, TypeError, ValueError):
            raise ValueError("apply run identifier is invalid") from None
        run = self.db.get(GeneratedPlanApplyRun, canonical_id)
        if run is None or run.organization_id != principal.organization_id:
            raise KeyError("apply run not found")
        artifact = self.db.get(GeneratedPlanArtifact, run.artifact_id)
        rotate_runner = self._apply_failed_before_customer_credentials(run)
        if run.state != "RECONCILIATION_REQUIRED" or not (
            rotate_runner
            or (
                run.error_code in _RETRYABLE_APPLY_DISPATCH_ERRORS
                and run.codebuild_build_id is None
            )
        ):
            raise ValueError(
                "only an apply whose dispatch recorded no build, or whose build failed "
                "before customer credentials were issued, can be retried"
            )
        if artifact is None or as_aware_utc(artifact.expires_at) <= datetime.now(UTC):
            raise ValueError("generated plan artifact has expired")
        now = datetime.now(UTC)
        changed = self.db.execute(
            update(GeneratedPlanApplyRun)
            .where(
                GeneratedPlanApplyRun.id == run.id,
                GeneratedPlanApplyRun.state == "RECONCILIATION_REQUIRED",
                GeneratedPlanApplyRun.codebuild_build_id == run.codebuild_build_id
                if run.codebuild_build_id is not None
                else GeneratedPlanApplyRun.codebuild_build_id.is_(None),
            )
            .values(
                state="QUEUED",
                error_code=None,
                error_summary=None,
                finished_at=None,
                updated_at=now,
                **(self._fresh_apply_runner_values() if rotate_runner else {}),
            )
            .execution_options(synchronize_session=False)
        )
        if changed.rowcount != 1:
            self.db.rollback()
            raise ValueError("apply run changed while it was being retried")
        self.audit(
            principal,
            "generated_plan_apply.dispatch_retried",
            "generated_plan_apply_run",
            run.id,
            {
                "previous_error_code": run.error_code,
                "previous_build_id": run.codebuild_build_id,
                "runner_rotated": rotate_runner,
            },
        )
        self.db.commit()
        self.db.refresh(run)
        self._wake_generated_plan_apply_run(run)
        return self.generated_plan_apply_run_detail(principal, run.id)

    def _apply_failed_before_customer_credentials(self, run: GeneratedPlanApplyRun) -> bool:
        if run.error_code != "APPLY_BUILD_FAILED" or run.codebuild_build_id is None:
            return False
        issued = self.db.scalar(
            select(AuditEvent.id).where(
                AuditEvent.entity_type == "generated_plan_apply_run",
                AuditEvent.entity_id == run.id,
                AuditEvent.action == "nova_apply_credentials.issued",
            )
        )
        return issued is None

    @staticmethod
    def _fresh_apply_runner_values() -> dict[str, Any]:
        runner_run_id = str(uuid.uuid4())
        return {
            "runner_run_id": runner_run_id,
            "codebuild_idempotency_token": hashlib.sha256(
                f"davdeploy:nova-exact-plan-apply:{runner_run_id}".encode()
            ).hexdigest(),
            "codebuild_build_id": None,
            "codebuild_build_arn": None,
            "result_metadata": None,
            "started_at": None,
        }

    def generated_plan_apply_run_detail(
        self, principal: Principal, apply_run_id: str
    ) -> dict[str, Any]:
        try:
            canonical_id = str(uuid.UUID(apply_run_id))
        except (AttributeError, TypeError, ValueError):
            raise ValueError("apply run identifier is invalid") from None
        row = self.db.execute(
            select(GeneratedPlanApplyRun, InfrastructurePlan.title,
                   InfrastructurePlanRevision.revision_number)
            .join(
                InfrastructurePlanRevision,
                GeneratedPlanApplyRun.revision_id == InfrastructurePlanRevision.id,
            )
            .join(
                InfrastructurePlan,
                InfrastructurePlanRevision.infrastructure_plan_id == InfrastructurePlan.id,
            )
            .where(
                GeneratedPlanApplyRun.id == canonical_id,
                GeneratedPlanApplyRun.organization_id == principal.organization_id,
                GeneratedPlanApplyRun.project_id == InfrastructurePlan.project_id,
                GeneratedPlanApplyRun.revision_id == InfrastructurePlanRevision.id,
                InfrastructurePlan.organization_id == principal.organization_id,
                InfrastructurePlanRevision.organization_id == principal.organization_id,
            )
        ).one_or_none()
        if row is None:
            raise PermissionError("apply run not found in this organization")
        apply_run, plan_title, revision_number = row
        if (
            not self._is_workspace_administrator(principal)
            and apply_run.requester_subject != principal.subject
        ):
            raise PermissionError("apply run is not visible to this user")
        source_runs = self._apply_source_runs(principal.organization_id, [apply_run])
        return self._generated_plan_apply_run_payload(
            apply_run, plan_title, revision_number, source_runs.get(apply_run.source_plan_run_id)
        )

    def generated_plan_apply_run_history(
        self,
        principal: Principal,
        project_id: str,
        *,
        limit: int = 20,
        cursor: str | None = None,
        revision_id: str | None = None,
    ) -> dict[str, Any]:
        """List bounded, tenant-scoped status for exact-plan apply requests."""
        project = self._project(principal, project_id)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValueError("apply history page size must be between 1 and 100")

        visibility = [
            GeneratedPlanApplyRun.organization_id == principal.organization_id,
            GeneratedPlanApplyRun.project_id == project.id,
        ]
        if not self._is_workspace_administrator(principal):
            visibility.append(GeneratedPlanApplyRun.requester_subject == principal.subject)
        if revision_id is not None:
            try:
                canonical_revision_id = str(uuid.UUID(revision_id))
            except (AttributeError, TypeError, ValueError):
                raise ValueError("apply history revision is invalid") from None
            revision_exists = self.db.scalar(
                select(InfrastructurePlanRevision.id)
                .join(
                    InfrastructurePlan,
                    InfrastructurePlanRevision.infrastructure_plan_id == InfrastructurePlan.id,
                )
                .where(
                    InfrastructurePlanRevision.id == canonical_revision_id,
                    InfrastructurePlanRevision.organization_id == principal.organization_id,
                    InfrastructurePlan.organization_id == principal.organization_id,
                    InfrastructurePlan.project_id == project.id,
                )
            )
            if revision_exists is None:
                raise PermissionError("plan revision not found for this project")
            visibility.append(GeneratedPlanApplyRun.revision_id == canonical_revision_id)

        query = (
            select(
                GeneratedPlanApplyRun,
                InfrastructurePlan.title,
                InfrastructurePlanRevision.revision_number,
            )
            .join(
                InfrastructurePlanRevision,
                GeneratedPlanApplyRun.revision_id == InfrastructurePlanRevision.id,
            )
            .join(
                InfrastructurePlan,
                InfrastructurePlanRevision.infrastructure_plan_id == InfrastructurePlan.id,
            )
            .where(
                *visibility,
                InfrastructurePlan.project_id == project.id,
                InfrastructurePlan.organization_id == principal.organization_id,
                InfrastructurePlanRevision.organization_id == principal.organization_id,
            )
        )
        if cursor is not None:
            try:
                canonical_cursor = str(uuid.UUID(cursor))
            except (AttributeError, TypeError, ValueError):
                raise ValueError("apply history cursor is invalid") from None
            anchor = self.db.scalar(
                select(GeneratedPlanApplyRun)
                .join(
                    InfrastructurePlanRevision,
                    GeneratedPlanApplyRun.revision_id == InfrastructurePlanRevision.id,
                )
                .join(
                    InfrastructurePlan,
                    InfrastructurePlanRevision.infrastructure_plan_id == InfrastructurePlan.id,
                )
                .where(
                    *visibility,
                    GeneratedPlanApplyRun.id == canonical_cursor,
                    GeneratedPlanApplyRun.project_id == InfrastructurePlan.project_id,
                    InfrastructurePlan.project_id == project.id,
                    InfrastructurePlan.organization_id == principal.organization_id,
                    InfrastructurePlanRevision.organization_id == principal.organization_id,
                )
            )
            if anchor is None:
                raise PermissionError("apply history cursor is not visible")
            query = query.where(
                or_(
                    GeneratedPlanApplyRun.created_at < anchor.created_at,
                    and_(
                        GeneratedPlanApplyRun.created_at == anchor.created_at,
                        GeneratedPlanApplyRun.id < anchor.id,
                    ),
                )
            )

        selected = list(
            self.db.execute(
                query.order_by(
                    GeneratedPlanApplyRun.created_at.desc(), GeneratedPlanApplyRun.id.desc()
                ).limit(limit + 1)
            )
        )
        has_more = len(selected) > limit
        page = selected[:limit]
        source_runs = self._apply_source_runs(
            principal.organization_id, [apply_run for apply_run, _, _ in page]
        )
        return {
            "project_id": project.id,
            "items": [
                self._generated_plan_apply_run_payload(
                    apply_run, title, revision_number, source_runs.get(apply_run.source_plan_run_id)
                )
                for apply_run, title, revision_number in page
            ],
            "next_cursor": page[-1][0].id if has_more and page else None,
        }

    @staticmethod
    def _generated_plan_apply_run_payload(
        apply_run: GeneratedPlanApplyRun,
        plan_title: str,
        revision_number: int,
        source_run: GeneratedPlanRun | None = None,
    ) -> dict[str, Any]:
        """Return customer-safe run status, never build inputs or artifact locations."""
        error_code = (
            apply_run.error_code
            if isinstance(apply_run.error_code, str)
            and re.fullmatch(r"[A-Z][A-Z0-9_]{0,79}", apply_run.error_code)
            else None
        )
        return {
            "id": apply_run.id,
            "project_id": apply_run.project_id,
            "plan_title": plan_title,
            "revision_id": apply_run.revision_id,
            "revision_number": revision_number,
            "source_plan_run_id": apply_run.source_plan_run_id,
            "artifact_id": apply_run.artifact_id,
            "plan_mode": ProductService._plan_mode_fields(source_run)["plan_mode"],
            "state": apply_run.state,
            "created_at": apply_run.created_at.isoformat() if apply_run.created_at else None,
            "started_at": apply_run.started_at.isoformat() if apply_run.started_at else None,
            "finished_at": apply_run.finished_at.isoformat() if apply_run.finished_at else None,
            "error_code": error_code,
            **(failure := apply_failure_view(apply_run.result_metadata if error_code else None)),
            # The first specific finding, so every client shows why, not only that, it failed.
            "error_summary": (
                (failure.get("failure_guidance") or [{}])[0].get("action")
                or "The apply did not complete successfully. Verify the run outcome before retrying."
                if error_code
                else None
            ),
            "endpoint": ProductService._deployment_endpoint(apply_run),
            "database_snapshots": ProductService._database_snapshots(apply_run),
            "teardown_outcome": customer_teardown_outcome(
                apply_run.state,
                (apply_run.result_metadata or {}).get("teardown")
                if isinstance(apply_run.result_metadata, dict)
                else None,
            ),
            "execution_boundary": (
                "An apply-run status does not establish application health or successful "
                "resource cleanup; those require separate observed lifecycle evidence."
            ),
        }

    @staticmethod
    def _teardown_deletes_database(manifest: Any, source_run: GeneratedPlanRun | None) -> bool:
        """A teardown whose approved session may act on the tenant's RDS resources deletes its database."""
        if (
            not isinstance(manifest, dict)
            or ProductService._plan_mode_fields(source_run)["plan_mode"] != "destroy"
            or not destroy_only_manifest(manifest)
        ):
            return False
        policy = (manifest.get("customer_apply_access") or {}).get("session_policy") or {}
        statements = policy.get("Statement") if isinstance(policy, dict) else None
        for statement in statements if isinstance(statements, list) else ():
            actions = statement.get("Action") if isinstance(statement, dict) else None
            actions = [actions] if isinstance(actions, str) else actions
            if (
                statement.get("Effect") == "Allow"
                and isinstance(actions, list)
                and any(isinstance(action, str) and action.startswith("rds:") for action in actions)
            ):
                return True
        return False

    @staticmethod
    def _database_snapshots(apply_run: GeneratedPlanApplyRun) -> list[dict[str, str]]:
        """What a finished teardown did with each database's final snapshot."""
        if apply_run.state not in {"DESTROYED_VERIFIED", "TEARDOWN_INCOMPLETE"}:
            return []
        metadata = apply_run.result_metadata if isinstance(apply_run.result_metadata, dict) else {}
        teardown = metadata.get("teardown")
        if not isinstance(teardown, dict):
            return []
        document = apply_run.request_document if isinstance(apply_run.request_document, dict) else {}
        region = (document.get("target") or {}).get("region")
        snapshots = []
        for key, status in (("retained", "RETAINED"), ("discarded", "DISCARDED")):
            for item in teardown.get(key) or ():
                name = item.get("name") if isinstance(item, dict) else None
                if (
                    isinstance(name, str)
                    and re.fullmatch(r"davdeploy-[a-z0-9-]{1,80}", name)
                    and item.get("kind") == "final_snapshot"
                    and isinstance(region, str)
                ):
                    snapshots.append({"name": name, "status": status, "region": region})
        return snapshots

    @staticmethod
    def _deployment_endpoint(apply_run: GeneratedPlanApplyRun) -> str | None:
        """The address the health probes called, once a verified apply recorded one."""
        if apply_run.state not in {"APPLIED_HEALTHY", "APPLIED_UNHEALTHY"}:
            return None
        metadata = apply_run.result_metadata if isinstance(apply_run.result_metadata, dict) else {}
        health = metadata.get("health")
        endpoint = health.get("endpoint") if isinstance(health, dict) else None
        return endpoint if is_public_endpoint(endpoint) else None

    @staticmethod
    def _plan_mode_fields(run: GeneratedPlanRun | None) -> dict[str, Any]:
        """Whether a plan request deploys or tears down, as bound into its request."""
        document = run.request_document if run is not None and isinstance(run.request_document, dict) else {}
        destroying = document.get("plan_mode") == "destroy"
        reversed_apply = document.get("destroys_apply_run_id") if destroying else None
        return {
            "plan_mode": "destroy" if destroying else "apply",
            "destroys_apply_run_id": reversed_apply if isinstance(reversed_apply, str) else None,
        }

    @staticmethod
    def _generated_plan_run_payload(run: GeneratedPlanRun) -> dict[str, Any]:
        result_metadata = run.result_metadata if isinstance(run.result_metadata, dict) else {}
        generation_diagnostics = result_metadata.get("generation_diagnostics")
        if not isinstance(generation_diagnostics, dict):
            generation_diagnostics = None
        raw_policy_codes = result_metadata.get("policy_finding_codes")
        policy_finding_codes = (
            sorted(
                {
                    code
                    for code in raw_policy_codes
                    if isinstance(code, str) and re.fullmatch(r"[a-z][a-z0-9_]{1,79}", code)
                }
            )[:20]
            if run.state == "FAILED"
            and run.error_code == "PLAN_POLICY_DENIED"
            and isinstance(raw_policy_codes, list)
            else []
        )
        source_artifact = result_metadata.get("source_artifact")
        if not isinstance(source_artifact, dict):
            source_artifact = None
        return {
            "id": run.id,
            "project_id": run.project_id,
            "revision_id": run.revision_id,
            "revision_sha256": run.revision_sha256,
            "proposal_sha256": run.proposal_sha256,
            **ProductService._plan_mode_fields(run),
            "state": run.state,
            "artifact_id": (
                run.result_metadata.get("artifact_id")
                if run.state == "PLAN_READY_REVIEW_ONLY"
                and isinstance(run.result_metadata, dict)
                and isinstance(run.result_metadata.get("artifact_id"), str)
                else None
            ),
            "created_at": run.created_at.isoformat() if run.created_at else None,
            "updated_at": run.updated_at.isoformat() if run.updated_at else None,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "finished_at": run.finished_at.isoformat() if run.finished_at else None,
            "error_code": run.error_code,
            "error_summary": run.error_summary,
            "policy_finding_codes": policy_finding_codes,
            "generation_diagnostics": generation_diagnostics,
            "source_artifact": source_artifact,
            "execution_boundary": (
                "A CodeBuild start is not a verified Terraform plan. A completed build remains "
                "unverified until its exact result and saved-plan artifact are validated. "
                "This run cannot apply or destroy resources."
            ),
        }

    def reconcile_generated_plan_build(self, build_id: str) -> bool:
        """Verify one exact CodeBuild result and persist its review-only artifact."""
        normalized_build_id = build_id.rsplit("/", 1)[-1]
        run = self.db.scalar(
            select(GeneratedPlanRun).where(
                GeneratedPlanRun.codebuild_build_id == normalized_build_id
            )
        )
        if not run:
            return False
        if run.state == "PLAN_READY_REVIEW_ONLY":
            return True
        if run.state not in {
            "BUILD_STARTED",
            "BUILD_SUCCEEDED_UNVERIFIED",
            "RECONCILIATION_REQUIRED",
        }:
            return False
        try:
            dispatcher = self.nova_plan_dispatcher or NovaPlanOnlyDispatcher.from_environment()
        except NovaPlanDispatchError:
            return self._mark_nova_plan_build_status_unconfirmed(
                run,
                normalized_build_id,
                "The configured runner could not be loaded. Retry status reconciliation after fixing its configuration.",
            )
        if dispatcher is None:
            return self._mark_nova_plan_build_status_unconfirmed(
                run,
                normalized_build_id,
                "The configured runner is unavailable. Retry status reconciliation after it is enabled.",
            )
        try:
            build = dispatcher.describe_build(normalized_build_id)
        except NovaPlanDispatchError:
            return self._mark_nova_plan_build_status_unconfirmed(
                run,
                normalized_build_id,
                "The runner result could not be confirmed. Retry status reconciliation.",
            )
        if (
            build.project_name != run.codebuild_project
            or build.build_id != normalized_build_id
            or build.run_id != run.runner_run_id
            or not build.build_arn
            or build.build_arn != (run.result_metadata or {}).get("codebuild_build_arn")
        ):
            return self._mark_nova_plan_build_status_unconfirmed(
                run,
                normalized_build_id,
                "The runner returned a build identity that does not match this plan request. Retry reconciliation after checking the runner.",
            )
        if build.status in {"IN_PROGRESS", "QUEUED"}:
            return False

        now = datetime.now(UTC)
        result_metadata: dict[str, Any] | None = None
        artifact_id: str | None = None
        if build.status == "SUCCEEDED":
            try:
                result, result_version_id, result_sha256 = dispatcher.read_result(
                    run.runner_run_id or run.id,
                    run.result_key,
                    normalized_build_id,
                    build.build_arn,
                )
                artifact = self._persist_verified_nova_plan_result(
                    run,
                    dispatcher,
                    result,
                    result_version_id,
                    result_sha256,
                )
                manifest_artifact = result["manifest"]["artifact"]
                result_metadata = {
                    "codebuild_build_arn": build.build_arn,
                    "result_key": run.result_key,
                    "result_version_id": result_version_id,
                    "result_sha256": result_sha256,
                    "manifest_sha256": result["manifest_sha256"],
                    "saved_plan_bucket": manifest_artifact["bucket"],
                    "saved_plan_key": manifest_artifact["key"],
                    "saved_plan_version_id": manifest_artifact["version_id"],
                    "saved_plan_sha256": result["manifest"]["digests"]["saved_plan_sha256"],
                    "artifact_id": artifact.id,
                    "planning_boundary": "INITIAL_PLAN_NO_REMOTE_STATE",
                    "source_artifact": result["manifest"].get("source_artifact"),
                }
                artifact_id = artifact.id
            except (
                BotoCoreError,
                ClientError,
                GeneratedPlanArtifactError,
                NovaPlanDispatchError,
                ValueError,
                TypeError,
                KeyError,
                OSError,
            ) as error:
                self.db.rollback()
                failed_check = _safe_plan_result_check(error)
                failed_read = self.db.execute(
                    update(GeneratedPlanRun)
                    .where(
                        GeneratedPlanRun.id == run.id,
                        GeneratedPlanRun.codebuild_project == run.codebuild_project,
                        GeneratedPlanRun.codebuild_build_id == normalized_build_id,
                        GeneratedPlanRun.runner_run_id == run.runner_run_id,
                        GeneratedPlanRun.codebuild_idempotency_token == run.runner_run_id,
                        GeneratedPlanRun.state.in_(
                            (
                                "BUILD_STARTED",
                                "BUILD_SUCCEEDED_UNVERIFIED",
                                "RECONCILIATION_REQUIRED",
                            )
                        ),
                    )
                    .values(
                        state="RECONCILIATION_REQUIRED",
                        error_code="PLAN_RESULT_RECONCILIATION_REQUIRED",
                        error_summary=(
                            "The successful build result or saved-plan object could not be matched to "
                            "the durable tenant, revision, account, input, and build. No plan is approvable."
                            + (f" Failed check: {failed_check}." if failed_check else "")
                        ),
                        preparation_phase=None,
                        updated_at=datetime.now(UTC),
                    )
                    .execution_options(synchronize_session=False)
                )
                if failed_read.rowcount == 1:
                    self.db.commit()
                else:
                    self.db.rollback()
                return True
            state = "PLAN_READY_REVIEW_ONLY"
            error_code = None
            error_summary = None
            audit_state = state
        else:
            state = "FAILED"
            audit_state = state
            error_code, error_summary, result_metadata = (
                self._generated_plan_build_failure_details(
                    dispatcher, run, build, normalized_build_id
                )
            )

        allowed_errors = (
            "BUILD_START_RECONCILIATION_REQUIRED",
            "BUILD_INPUT_STAGE_RECONCILIATION_REQUIRED",
            "BUILD_STATUS_UNCONFIRMED",
            "RUNNER_CONFIGURATION_UNAVAILABLE",
            "PREPARATION_LEASE_EXPIRED",
            "PLAN_RESULT_NOT_VERIFIED",
            "PLAN_RESULT_RECONCILIATION_REQUIRED",
        )
        reconciled = self.db.execute(
            update(GeneratedPlanRun)
            .where(
                GeneratedPlanRun.id == run.id,
                GeneratedPlanRun.codebuild_project == run.codebuild_project,
                GeneratedPlanRun.codebuild_build_id == normalized_build_id,
                GeneratedPlanRun.runner_run_id == run.runner_run_id,
                GeneratedPlanRun.codebuild_idempotency_token == run.runner_run_id,
                GeneratedPlanRun.state.in_(
                    ("BUILD_STARTED", "BUILD_SUCCEEDED_UNVERIFIED", "RECONCILIATION_REQUIRED")
                ),
                or_(
                    GeneratedPlanRun.error_code.is_(None),
                    GeneratedPlanRun.error_code.in_(allowed_errors),
                ),
            )
            .values(
                state=state,
                error_code=error_code,
                error_summary=error_summary,
                result_metadata=result_metadata or run.result_metadata,
                finished_at=now,
                preparation_phase=None,
                preparation_lease_token=None,
                preparation_lease_expires_at=None,
                updated_at=now,
            )
            .execution_options(synchronize_session=False)
        )
        if reconciled.rowcount != 1:
            self.db.rollback()
            return True
        self.audit(
            Principal("system-nova-plan-worker", run.organization_id, "operator"),
            "generated_plan_run.build_reconciled",
            "generated_plan_run",
            run.id,
            {
                "codebuild_project": run.codebuild_project,
                "codebuild_build_id": normalized_build_id,
                "build_status": build.status,
                "state": audit_state,
                "artifact_id": artifact_id,
                "error_code": error_code,
            },
        )
        self.db.commit()
        self.db.expire(run)
        if state == "PLAN_READY_REVIEW_ONLY" and artifact_id:
            self._auto_permission_preflight(run.organization_id, artifact_id)
        return True

    @staticmethod
    def _generated_plan_build_failure_details(
        dispatcher: NovaPlanOnlyDispatcher,
        run: GeneratedPlanRun,
        build: NovaPlanBuild,
        normalized_build_id: str,
    ) -> tuple[str, str, dict[str, Any] | None]:
        """Return safe customer failure details, enriching only verified policy denials."""
        if build.status == "FAILED":
            denial_metadata = ProductService._verified_policy_denial_metadata(
                dispatcher, run, build, normalized_build_id
            )
            if denial_metadata is not None:
                return (
                    "PLAN_POLICY_DENIED",
                    (
                        "The proposed infrastructure plan did not meet DavDeploy's safety policy. "
                        "Review the listed policy checks before changing the request."
                    ),
                    denial_metadata,
                )
        return (
            f"CODEBUILD_{build.status}",
            "Nova plan generation did not complete successfully.",
            None,
        )

    @staticmethod
    def _verified_policy_denial_metadata(
        dispatcher: NovaPlanOnlyDispatcher,
        run: GeneratedPlanRun,
        build: NovaPlanBuild,
        normalized_build_id: str,
    ) -> dict[str, Any] | None:
        """Return diagnostics only when the dispatcher verifies the exact encrypted result."""
        try:
            denial, version_id, digest = dispatcher.read_policy_denial_result(
                run.runner_run_id or run.id,
                run.result_key,
                normalized_build_id,
                build.build_arn,
            )
        except (
            BotoCoreError,
            ClientError,
            NovaPlanDispatchError,
            ValueError,
            TypeError,
            KeyError,
        ):
            return None
        failure = denial["failure"]
        return {
            **(run.result_metadata if isinstance(run.result_metadata, dict) else {}),
            "codebuild_build_arn": build.build_arn,
            "policy_denial_result_key": run.result_key,
            "policy_denial_result_version_id": version_id,
            "policy_denial_result_sha256": digest,
            "policy_finding_codes": failure["policy_finding_codes"],
        }

    def _auto_permission_preflight(self, organization_id: str, artifact_id: str) -> None:
        """Check the customer role as soon as a plan is ready, so the result is waiting at review.

        Best effort: a failure here records nothing and approval still requires
        a passing preflight, which the customer can run again.
        """
        if os.getenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_RUNNER_READY", "false").lower() != "true":
            return
        try:
            self.run_generated_plan_permission_preflight(
                Principal("system-nova-plan-worker", organization_id, "operator"), artifact_id
            )
        except Exception:  # noqa: BLE001 - never fail plan reconciliation on preflight
            self.db.rollback()

    def _mark_nova_plan_build_status_unconfirmed(
        self, run: GeneratedPlanRun, build_id: str, summary: str
    ) -> bool:
        """Preserve recovery for an exact bound build when status cannot be trusted."""
        status_uncertain = self.db.execute(
            update(GeneratedPlanRun)
            .where(
                GeneratedPlanRun.id == run.id,
                GeneratedPlanRun.codebuild_project == run.codebuild_project,
                GeneratedPlanRun.codebuild_build_id == build_id,
                GeneratedPlanRun.state.in_(("BUILD_STARTED", "RECONCILIATION_REQUIRED")),
                or_(
                    GeneratedPlanRun.error_code.is_(None),
                    GeneratedPlanRun.error_code.in_(
                        (
                            "BUILD_START_RECONCILIATION_REQUIRED",
                            "BUILD_STATUS_UNCONFIRMED",
                            "RUNNER_CONFIGURATION_UNAVAILABLE",
                            "PREPARATION_LEASE_EXPIRED",
                        )
                    ),
                ),
            )
            .values(
                state="RECONCILIATION_REQUIRED",
                error_code="BUILD_STATUS_UNCONFIRMED",
                error_summary=summary,
                preparation_phase=None,
                updated_at=datetime.now(UTC),
            )
            .execution_options(synchronize_session=False)
        )
        if status_uncertain.rowcount != 1:
            self.db.rollback()
            return True
        self.db.commit()
        self.db.expire(run)
        return True

    def _persist_verified_nova_plan_result(
        self,
        run: GeneratedPlanRun,
        dispatcher: NovaPlanOnlyDispatcher,
        result: dict[str, Any],
        result_version_id: str,
        result_sha256: str,
    ) -> GeneratedPlanArtifact:
        """Bind a secret-free runner result and exact saved-plan version to DB rows."""
        required_result_fields = {
            "contract",
            "run_id",
            "codebuild_project",
            "codebuild_build_id",
            "codebuild_build_arn",
            "input",
            "binding",
            "policy_evidence",
            "policy_sha256",
            "untagged_resource_ownership",
            "manifest",
            "manifest_sha256",
            "planning_boundary",
        }
        boundary_mode = result.get("planning_boundary")
        if boundary_mode not in {
            "INITIAL_PLAN_NO_REMOTE_STATE",
            "TENANT_ISOLATED_HTTP_STATE",
        }:
            raise ValueError("Nova plan result envelope shape is invalid")
        expected_result_fields = required_result_fields | (
            {"remote_state"} if boundary_mode == "TENANT_ISOLATED_HTTP_STATE" else set()
        )
        # A runner from before deploy on push reports no change list.
        if set(result) - {"resource_changes"} != expected_result_fields:
            raise ValueError("Nova plan result envelope shape is invalid")
        untagged_records_doc = result.get("untagged_resource_ownership")
        if not isinstance(untagged_records_doc, list) or len(untagged_records_doc) > 2_000:
            raise ValueError("Nova result ownership inventory is invalid")
        for item in untagged_records_doc:
            if (
                not isinstance(item, dict)
                or set(item) != {"address", "resource_type"}
                or not isinstance(item.get("address"), str)
                or item.get("resource_type") not in UNTAGGABLE_RESOURCE_TYPES_WITH_STATE_OWNERSHIP
            ):
                raise ValueError("Nova result ownership inventory is invalid")
        try:
            run_id = str(uuid.UUID(run.runner_run_id or run.id))
        except (AttributeError, ValueError):
            raise ValueError("durable Nova run ID is invalid") from None
        if (
            run_id != (run.runner_run_id or run.id)
            or result.get("run_id") != run_id
            or result.get("codebuild_project") != run.codebuild_project
            or result.get("codebuild_build_id") != run.codebuild_build_id
            or result.get("codebuild_build_arn")
            != (run.result_metadata or {}).get("codebuild_build_arn")
            or not re.fullmatch(r"[a-f0-9]{64}", result_sha256)
            or not result_version_id
            or result_version_id == "null"
            or canonical_json_digest(result.get("manifest")) != result.get("manifest_sha256")
        ):
            raise ValueError("Nova result did not match the exact durable CodeBuild run")
        request_document = run.request_document
        if (
            not isinstance(request_document, dict)
            or canonical_json_digest(request_document) != run.request_sha256
        ):
            raise ValueError("durable Nova request digest is invalid")
        actor = Principal(run.requester_subject, run.organization_id, "operator")
        revision = self._infrastructure_revision(actor, run.revision_id)
        customer_plan = self._infrastructure_plan(actor, revision.infrastructure_plan_id)
        self._project(actor, customer_plan.project_id)
        latest = self.db.scalar(
            select(InfrastructurePlanRevision)
            .where(
                InfrastructurePlanRevision.infrastructure_plan_id == customer_plan.id,
                InfrastructurePlanRevision.organization_id == run.organization_id,
            )
            .order_by(InfrastructurePlanRevision.revision_number.desc())
            .limit(1)
        )
        revision_content = revision.content or {}
        if (
            revision.organization_id != run.organization_id
            or customer_plan.project_id != run.project_id
            or revision.id != run.revision_id
            or revision.state
            not in {InfrastructurePlanState.SUBMITTED, InfrastructurePlanState.APPROVED}
            or not latest
            or not revision_is_current(self.db, revision)
            or revision.content_digest != run.revision_sha256
            or revision.content_digest != plan_hash(revision_content)
        ):
            raise ValueError("Nova result is stale or belongs to another revision")
        if revision.state == InfrastructurePlanState.APPROVED:
            decision = self.db.scalar(
                select(InfrastructurePlanDecisionRecord).where(
                    InfrastructurePlanDecisionRecord.revision_id == revision.id,
                    InfrastructurePlanDecisionRecord.organization_id == run.organization_id,
                )
            )
            if (
                not decision
                or decision.decision != InfrastructurePlanDecision.APPROVED
                or decision.approved_digest != revision.content_digest
            ):
                raise ValueError("approved Nova revision has no matching approval record")

        target = revision_content.get("target") or {}
        connection_id = str(target.get("connection_id") or "")
        connection = self._cloud_connection(actor, connection_id)
        account_id = str(target.get("account_id") or "")
        region = str(target.get("region") or "")
        exact_role_arn = f"arn:aws:iam::{account_id}:role/davdeployPlan-{connection.id}"
        if (
            request_document.get("organization_id") != run.organization_id
            or request_document.get("project_id") != run.project_id
            or request_document.get("plan_id") != customer_plan.id
            or request_document.get("revision_id") != revision.id
            or request_document.get("revision_sha256") != run.revision_sha256
            or request_document.get("connection_id") != connection.id
            or request_document.get("plan_role_arn") != exact_role_arn
            or connection.provider != "aws"
            or connection.setup_state != "VERIFIED"
            or connection.account_id != account_id
            or connection.plan_role_setup_state != "PROFILE_VERIFIED"
            or connection.plan_role_arn != exact_role_arn
            or not connection.external_id_secret_ref
            or request_document.get("target_account_id") != account_id
            or request_document.get("region") != region
            or request_document.get("runner_project") != run.codebuild_project
        ):
            raise ValueError("Nova result target or plan role no longer matches its tenant")
        external_id = self.connection_secrets.get_external_id(connection.external_id_secret_ref)
        staged_input = dispatcher.read_staged_input_document(
            run_id,
            run.input_key,
            run.input_version_id or "",
            run.input_sha256 or "",
        )
        if (
            staged_input.get("run_id") != run_id
            or staged_input.get("control_plane_run_id") != run.id
            or staged_input.get("request_document") != request_document
            or staged_input.get("request_sha256") != run.request_sha256
            or staged_input.get("revision_id") != revision.id
            or staged_input.get("revision_sha256") != revision.content_digest
            or staged_input.get("customer_revision") != revision_content
            or staged_input.get("proposal_sha256") != run.proposal_sha256
            or staged_input.get("plan_role") != {"arn": exact_role_arn}
        ):
            raise ValueError("exact staged Nova input no longer matches its durable row")

        proposal = GeneratedDeploymentProposal.model_validate(staged_input.get("proposal"))
        proposal_sha256 = canonical_json_digest(proposal.model_dump(mode="json"))
        expected_context_sha256 = generation_context_digest(revision_content, revision.id)
        if (
            proposal_sha256 != run.proposal_sha256
            or proposal.source_revision != revision.id
            or proposal.context_digest != expected_context_sha256
            or proposal.requirements.region != region
        ):
            raise ValueError("Nova result proposal or context digest is invalid")
        proposal_addresses = {
            f"{item.resource_type}.{item.name}": item.resource_type for item in proposal.resources
        }
        untagged_records: list[UntaggedResourceOwnershipRecord] = []
        seen_untaggable_addresses: set[str] = set()
        for item in untagged_records_doc:
            if (
                proposal_addresses.get(item["address"]) != item["resource_type"]
                or item["address"] in seen_untaggable_addresses
            ):
                raise ValueError("Nova result ownership inventory is invalid")
            seen_untaggable_addresses.add(item["address"])
            untagged_records.append(
                UntaggedResourceOwnershipRecord(
                    address=item["address"], resource_type=item["resource_type"]
                )
            )
        if untagged_records and boundary_mode != "TENANT_ISOLATED_HTTP_STATE":
            raise ValueError("untaggable Nova resources require tenant-scoped remote state")
        ownership_scope = self._generated_plan_ownership_scope(
            actor,
            customer_plan.project_id,
            customer_plan.id,
            revision.id,
            target.get("environment_id"),
        )
        result_input = result.get("input")
        if (
            not isinstance(result_input, dict)
            or result_input.get("key") != run.input_key
            or result_input.get("version_id") != run.input_version_id
            or result_input.get("sha256") != run.input_sha256
        ):
            raise ValueError("Nova result staged input version did not match the durable run")
        binding = {
            "organization_id": run.organization_id,
            "project_id": run.project_id,
            "plan_id": customer_plan.id,
            "revision_id": revision.id,
            "revision_sha256": revision.content_digest,
            "account_id": account_id,
            "region": region,
            "proposal_sha256": proposal_sha256,
            "context_sha256": expected_context_sha256,
        }
        if result.get("binding") != binding:
            raise ValueError("Nova result tenant, revision, or target binding failed")
        try:
            access_policy = build_nova_plan_access_policy(
                proposal,
                account_id=account_id,
                region=region,
            )
        except NovaPlanAccessError:
            raise ValueError("Nova proposal exceeds the trusted plan permission profile") from None
        rendered_result = json.dumps(
            result, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        )
        if external_id and external_id in rendered_result:
            raise ValueError("Nova result contains customer trust material")

        manifest = result.get("manifest")
        if not isinstance(manifest, dict):
            raise TypeError("Nova result manifest is invalid")
        toolchain = manifest.get("toolchain")
        # The proposal decides its provider; the result must use exactly that pin.
        pin = aws_provider_pin_for(resource.resource_type for resource in proposal.resources)
        if (
            not isinstance(toolchain, dict)
            or toolchain.get("terraform_version") != PINNED_TERRAFORM_VERSION
            or toolchain.get("aws_provider_version") != pin.version
            or toolchain.get("provider_lockfile_sha256") != pin.lockfile_sha256
            or not isinstance(toolchain.get("provider_schema_sha256"), str)
            or not re.fullmatch(r"[a-f0-9]{64}", toolchain["provider_schema_sha256"])
        ):
            raise ValueError("Nova result toolchain did not match the fixed runner")
        try:
            provider_schema_format_version = validate_provider_schema_format_version(
                toolchain.get("provider_schema_format_version")
            )
        except GeneratedProviderSchemaError:
            raise ValueError("Nova result provider schema format is unsupported") from None
        policy_doc = result.get("policy_evidence")
        if (
            not isinstance(policy_doc, dict)
            or set(policy_doc) != {"version", "verdict", "human_approval_required", "findings"}
            or type(policy_doc.get("human_approval_required")) is not bool
            or policy_doc.get("human_approval_required") is not True
            or not isinstance(policy_doc.get("findings"), list)
            or len(policy_doc["findings"]) > 5000
            or canonical_json_digest(policy_doc) != result.get("policy_sha256")
        ):
            raise ValueError("Nova result policy evidence is invalid")
        try:
            policy_verdict = PlanPolicyVerdict(policy_doc.get("verdict"))
            findings = tuple(
                PlanPolicyFinding(
                    code=item["code"],
                    severity=item["severity"],
                    address=item["address"],
                    message=item["message"],
                )
                for item in policy_doc["findings"]
                if isinstance(item, dict)
                and set(item) == {"code", "severity", "address", "message"}
                and all(
                    item.get(field) is None or isinstance(item.get(field), str)
                    for field in ("code", "severity", "address", "message")
                )
            )
        except (TypeError, ValueError, KeyError):
            raise ValueError("Nova result policy findings are invalid") from None
        if len(findings) != len(policy_doc["findings"]):
            raise ValueError("Nova result policy finding shape is invalid")
        policy = GeneratedPlanPolicyResult(
            verdict=policy_verdict,
            policy_version=str(policy_doc.get("version") or ""),
            findings=findings,
            human_approval_required=True,
        )
        if not policy_allows_human_review(policy):
            raise ValueError("strict Nova plan policy denied human review")

        summary_doc = manifest.get("summary")
        if not _valid_result_summary(summary_doc):
            raise ValueError("Nova result safe summary is invalid")
        change_actions = _result_change_actions(result, summary_doc)
        summary = TerraformPlanSummary(
            format_version="1.0",
            applyable=True,
            errored=False,
            resource_changes=(),
            create_count=summary_doc["create_count"],
            update_count=summary_doc["update_count"],
            delete_count=summary_doc["delete_count"],
            replacement_count=summary_doc["replacement_count"],
            read_count=summary_doc["read_count"],
            no_op_count=summary_doc["no_op_count"],
            drift_count=summary_doc["drift_count"],
            contains_sensitive_changes=summary_doc["contains_sensitive_changes"],
        )
        digests = manifest.get("digests")
        artifact_doc = manifest.get("artifact")
        if not isinstance(digests, dict) or not isinstance(artifact_doc, dict):
            raise TypeError("Nova result artifact binding is invalid")
        pricing_document = manifest.get("pricing_evidence")
        if (
            not pricing_evidence_document_is_valid(pricing_document)
            or pricing_evidence_safe_summary(pricing_document) != summary_doc["pricing"]
            or (manifest.get("pricing") or {}).get("evidence_sha256")
            != pricing_document.get("evidence_sha256")
            or digests.get("pricing_evidence_sha256") != pricing_document.get("evidence_sha256")
            or digests.get("pricing_context_sha256")
            != pricing_document.get("pricing_context_sha256")
            or digests.get("plan_json_sha256") != pricing_document.get("plan_json_sha256")
            or pricing_document.get("region") != region
        ):
            raise ValueError("Nova result pricing evidence is invalid or unbound")
        try:
            pricing = GeneratedPlanPricingEvidence.from_manifest_document(pricing_document)
            trusted_pricing_context = TrustedPlanPricingContext.from_persisted_revision(
                revision_content, expected_sha256=revision.content_digest
            )
        except PlanPricingError:
            raise ValueError("Nova result pricing context failed integrity verification") from None
        if (
            pricing.region != region
            or pricing.persisted_context_sha256 != revision.content_digest
            or pricing.pricing_context_sha256 != trusted_pricing_context.pricing_context_sha256
            or pricing.proposal_declared_budget_minor
            not in (None, trusted_pricing_context.monthly_budget_minor)
            or pricing.proposal_declared_currency not in (None, trusted_pricing_context.currency)
        ):
            raise ValueError("Nova result pricing context does not match the persisted revision")
        expected_boundary = planning_boundary(
            remote_state_isolated=boundary_mode == "TENANT_ISOLATED_HTTP_STATE",
            apply_access=manifest.get("customer_apply_access"),
        )
        remote_state = None
        if boundary_mode == "TENANT_ISOLATED_HTTP_STATE":
            remote_state = result.get("remote_state")
            try:
                state_id = remote_state.get("state_id") if isinstance(remote_state, dict) else None
                canonical_state_id = str(uuid.UUID(state_id))
            except (AttributeError, TypeError, ValueError):
                raise ValueError("Nova result remote-state evidence is malformed") from None
            if (
                not isinstance(remote_state, dict)
                or set(remote_state) != {"state_id", "scope_sha256"}
                or state_id != canonical_state_id
                or not isinstance(remote_state.get("scope_sha256"), str)
                or not re.fullmatch(r"[a-f0-9]{64}", remote_state.get("scope_sha256", ""))
                or manifest.get("remote_state") != remote_state
            ):
                raise ValueError("Nova result remote-state evidence is malformed")
            environment_id = target.get("environment_id")
            try:
                expected_scope_sha256 = terraform_state_scope_digest(
                    organization_id=run.organization_id,
                    project_id=run.project_id,
                    environment_id=environment_id,
                    target_account_id=account_id,
                    region=region,
                )
            except ValueError as error:
                raise ValueError("Nova revision has no stable remote-state scope") from error
            state = self.db.get(TerraformRemoteState, remote_state["state_id"])
            if (
                state is None
                or state.organization_id != run.organization_id
                or state.project_id != run.project_id
                or state.environment_id != environment_id
                or state.target_account_id != account_id
                or state.region != region
                or state.scope_sha256 != expected_scope_sha256
                or remote_state["scope_sha256"] != expected_scope_sha256
            ):
                raise ValueError("Nova result remote state does not match the trusted tenant scope")
        elif "remote_state" in manifest:
            raise ValueError("backend-free Nova result contains remote-state evidence")
        saved_plan_sha256 = digests.get("saved_plan_sha256")
        if not isinstance(saved_plan_sha256, str) or not re.fullmatch(
            r"[a-f0-9]{64}", saved_plan_sha256
        ):
            raise ValueError("Nova saved-plan digest is invalid")
        stored_plan = StoredPlanObject(
            bucket=artifact_doc.get("bucket"),
            key=artifact_doc.get("key"),
            version_id=artifact_doc.get("version_id"),
            size_bytes=artifact_doc.get("size_bytes"),
            sha256=saved_plan_sha256,
        )
        workspace_doc = manifest.get("execution_workspace")
        workspace_sha256 = digests.get("workspace_sha256")
        if (
            not isinstance(workspace_doc, dict)
            or set(workspace_doc) != {"bucket", "key", "version_id", "size_bytes", "sha256"}
            or not isinstance(workspace_sha256, str)
            or not re.fullmatch(r"[a-f0-9]{64}", workspace_sha256)
            or workspace_doc.get("sha256") != workspace_sha256
            or type(workspace_doc.get("size_bytes")) is not int
            or workspace_doc["size_bytes"] <= 0
            or workspace_doc["size_bytes"] > 512 * 1024 * 1024
        ):
            raise ValueError("Nova result execution workspace evidence is invalid")
        stored_workspace = StoredPlanObject(
            bucket=workspace_doc.get("bucket"),
            key=workspace_doc.get("key"),
            version_id=workspace_doc.get("version_id"),
            size_bytes=workspace_doc.get("size_bytes"),
            sha256=workspace_sha256,
        )
        if (
            digests.get("customer_revision_sha256") != revision.content_digest
            or digests.get("proposal_sha256") != proposal_sha256
            or digests.get("trusted_context_sha256") != expected_context_sha256
            or digests.get("ownership_scope_sha256") != ownership_scope.scope_sha256()
            or digests.get("ownership_plan_id_sha256") != ownership_scope.plan_id_sha256()
            or digests.get("policy_sha256") != result.get("policy_sha256")
            or manifest.get("planning_boundary") != expected_boundary
        ):
            raise ValueError("Nova result manifest digest binding is invalid")
        source_artifact_manifest = _verified_source_artifact_manifest_for_result(
            proposal, staged_input, manifest, run, revision, connection
        )
        container_image_manifest = _verified_container_image_manifest_for_result(
            proposal, staged_input, manifest, run, revision, connection
        )
        static_site_manifest = _verified_static_site_manifest_for_result(
            proposal, staged_input, manifest, run, revision, connection
        )
        expected_manifest_version = generated_plan_manifest_version(
            has_source_artifact=source_artifact_manifest is not None,
            has_untagged_resources=bool(untagged_records),
            has_remote_state=boundary_mode == "TENANT_ISOLATED_HTTP_STATE",
            has_pricing=pricing_document is not None,
            has_container_image=container_image_manifest is not None,
            has_static_site=static_site_manifest is not None,
        )
        if manifest.get("manifest_version") != expected_manifest_version:
            raise ValueError("Nova result manifest version does not match its artifact binding")
        generated_plan = GeneratedTerraformPlan(
            summary=summary,
            policy=policy,
            target_account_id=account_id,
            region=region,
            terraform_version=toolchain["terraform_version"],
            aws_provider_version=toolchain["aws_provider_version"],
            provider_lockfile_sha256=toolchain["provider_lockfile_sha256"],
            provider_schema_format_version=provider_schema_format_version,
            provider_schema_sha256=toolchain["provider_schema_sha256"],
            proposal_sha256=proposal_sha256,
            context_sha256=expected_context_sha256,
            configuration_sha256=digests.get("configuration_sha256"),
            ownership_scope_sha256=ownership_scope.scope_sha256(),
            ownership_plan_id_sha256=ownership_scope.plan_id_sha256(),
            saved_plan_sha256=saved_plan_sha256,
            saved_plan_path="",
            workspace_bundle_sha256=workspace_sha256,
            workspace_bundle_path="verified-result-workspace.tar.gz",
            untagged_resource_ownership=tuple(untagged_records),
            plan_access_policy_version=access_policy.version,
            plan_access_policy_sha256=access_policy.sha256,
            pricing=pricing,
            source_artifact=source_artifact_manifest,
            container_image=container_image_manifest,
            static_site=static_site_manifest,
            **_trusted_apply_access_fields(
                manifest.get("customer_apply_access"),
                account_id=account_id,
                region=region,
                ownership_scope=ownership_scope,
                # The trusted proposal, not the runner, says whether this is the
                # PostgreSQL blueprint's scope.
                **_trusted_blueprint_flags(proposal),
                static_site=publishes_static_site(proposal),
            ),
        )
        expected_manifest = generated_plan_manifest(
            organization_id=run.organization_id,
            project_id=run.project_id,
            revision_id=revision.id,
            revision_sha256=revision.content_digest,
            stored_object=stored_plan,
            workspace_object=stored_workspace,
            plan=generated_plan,
            proposal=proposal,
            policy_digest=result["policy_sha256"],
            created_at=manifest.get("created_at"),
            remote_state=remote_state,
        )
        if expected_manifest != manifest:
            raise ValueError("Nova result manifest differs from verified run evidence")

        artifact_store = (
            self.generated_plan_artifact_store or configured_generated_plan_artifact_store()
        )
        if artifact_store is None:
            raise ValueError("generated Terraform plan review storage is not enabled")
        artifact_store.verify_stored_plan(
            stored_plan,
            run_id=run_id,
            organization_id=run.organization_id,
            project_id=run.project_id,
            revision_id=revision.id,
            build_arn=(run.result_metadata or {}).get("codebuild_build_arn"),
        )
        artifact_store.verify_execution_workspace(
            stored_workspace,
            run_id=run_id,
            organization_id=run.organization_id,
            project_id=run.project_id,
            revision_id=revision.id,
            build_arn=(run.result_metadata or {}).get("codebuild_build_arn"),
        )
        existing = self.db.scalar(
            select(GeneratedPlanArtifact).where(
                GeneratedPlanArtifact.organization_id == run.organization_id,
                GeneratedPlanArtifact.run_id == run_id,
            )
        )
        manifest_sha256 = canonical_json_digest(manifest)
        if existing:
            if existing.manifest_sha256 != manifest_sha256:
                raise ValueError("another Nova artifact is already bound to this run")
            return existing
        policy_sha256 = result["policy_sha256"]
        artifact = GeneratedPlanArtifact(
            organization_id=run.organization_id,
            project_id=run.project_id,
            revision_id=revision.id,
            run_id=run_id,
            target_account_id=account_id,
            region=region,
            terraform_version=generated_plan.terraform_version,
            aws_provider_version=generated_plan.aws_provider_version,
            provider_lockfile_sha256=generated_plan.provider_lockfile_sha256,
            proposal_sha256=proposal_sha256,
            context_sha256=expected_context_sha256,
            configuration_sha256=generated_plan.configuration_sha256,
            saved_plan_sha256=saved_plan_sha256,
            policy_sha256=policy_sha256,
            manifest_sha256=manifest_sha256,
            manifest=manifest,
            policy_version=policy.policy_version,
            policy_verdict=policy.verdict.value,
            policy_human_approval_required=True,
            policy_findings=policy_doc["findings"],
            safe_summary=summary_doc,
            change_actions=change_actions,
            artifact_bucket=stored_plan.bucket,
            artifact_key=stored_plan.key,
            artifact_version_id=stored_plan.version_id,
            artifact_size_bytes=stored_plan.size_bytes,
            workspace_artifact_bucket=stored_workspace.bucket,
            workspace_artifact_key=stored_workspace.key,
            workspace_artifact_version_id=stored_workspace.version_id,
            workspace_artifact_size_bytes=stored_workspace.size_bytes,
            workspace_sha256=stored_workspace.sha256,
            created_by_subject=run.requester_subject,
            created_at=datetime.now(UTC),
            expires_at=datetime.now(UTC) + timedelta(days=30),
        )
        self.db.add(artifact)
        self.db.flush()
        return artifact

    def persist_generated_plan_artifact(
        self,
        principal: Principal,
        revision_id: str,
        run_id: str,
        proposal: GeneratedDeploymentProposal,
        generated_plan: GeneratedTerraformPlan,
    ) -> GeneratedPlanArtifact:
        """Persist trusted runner output; this method is deliberately not an HTTP endpoint.

        The current customer-facing revision must be submitted or explicitly
        approved. Only the trusted server runner can call this boundary with a
        typed proposal, its real saved plan, and bound pricing evidence. Incomplete
        estimates remain visible for review but cannot pass approval.
        """
        revision = self._infrastructure_revision(principal, revision_id)
        try:
            run_id = str(uuid.UUID(run_id))
        except (AttributeError, ValueError) as error:
            raise ValueError("generated-plan run identifier is invalid") from error
        customer_plan = self._infrastructure_plan(principal, revision.infrastructure_plan_id)
        self._project(principal, customer_plan.project_id)
        if revision.state not in {
            InfrastructurePlanState.SUBMITTED,
            InfrastructurePlanState.APPROVED,
        }:
            raise ValueError("generated Terraform plans require a submitted customer revision")
        latest = self.db.scalar(
            select(InfrastructurePlanRevision)
            .where(
                InfrastructurePlanRevision.infrastructure_plan_id == customer_plan.id,
                InfrastructurePlanRevision.organization_id == principal.organization_id,
            )
            .order_by(InfrastructurePlanRevision.revision_number.desc())
            .limit(1)
        )
        if not latest or not revision_is_current(self.db, revision):
            raise ValueError("generated Terraform plan is stale because a newer revision exists")
        if revision.content_digest != plan_hash(revision.content):
            raise ValueError("customer revision failed integrity verification")
        try:
            trusted_pricing_context = TrustedPlanPricingContext.from_persisted_revision(
                revision.content, expected_sha256=revision.content_digest
            )
            pricing = generated_plan.pricing
            pricing_document = pricing.as_manifest_document() if pricing is not None else None
        except (PlanPricingError, AttributeError):
            raise ValueError("generated plan pricing evidence failed validation") from None
        if (
            pricing is None
            or not pricing_evidence_document_is_valid(pricing_document)
            or pricing.region != trusted_pricing_context.region
            or pricing.persisted_context_sha256 != revision.content_digest
            or pricing.pricing_context_sha256 != trusted_pricing_context.pricing_context_sha256
            or pricing.proposal_declared_budget_minor
            not in (None, trusted_pricing_context.monthly_budget_minor)
            or pricing.proposal_declared_currency not in (None, trusted_pricing_context.currency)
        ):
            raise ValueError("generated plan pricing does not match the persisted customer context")

        target = (revision.content or {}).get("target") or {}
        ownership_scope = self._generated_plan_ownership_scope(
            principal,
            customer_plan.project_id,
            customer_plan.id,
            revision.id,
            target.get("environment_id"),
        )
        connection_id = target.get("connection_id")
        connection = self.db.get(CloudConnection, connection_id) if connection_id else None
        if (
            not connection
            or connection.organization_id != principal.organization_id
            or connection.provider != "aws"
            or connection.setup_state != "VERIFIED"
            or connection.account_id != generated_plan.target_account_id
            or target.get("account_id") != generated_plan.target_account_id
            or target.get("region") != generated_plan.region
            or proposal.requirements.region != generated_plan.region
        ):
            raise ValueError("generated plan target does not match the verified customer account")

        proposal_sha256 = canonical_json_digest(proposal.model_dump(mode="json"))
        expected_context_sha256 = generation_context_digest(revision.content, revision.id)
        try:
            with open(generated_plan.saved_plan_path, "rb") as saved_plan_file:
                saved_plan_sha256 = hashlib.file_digest(saved_plan_file, "sha256").hexdigest()
        except OSError as error:
            raise ValueError("generated Terraform plan file is unavailable") from error
        if (
            generated_plan.proposal_sha256 != proposal_sha256
            or proposal.source_revision != revision.id
            or proposal.context_digest != expected_context_sha256
            or generated_plan.context_sha256 != expected_context_sha256
            or generated_plan.ownership_scope_sha256 != ownership_scope.scope_sha256()
            or generated_plan.ownership_plan_id_sha256 != ownership_scope.plan_id_sha256()
            or generated_plan.saved_plan_sha256 != saved_plan_sha256
            or not policy_allows_human_review(generated_plan.policy)
        ):
            raise ValueError("generated Terraform plan failed trusted runner evidence checks")

        duplicate = self.db.scalar(
            select(GeneratedPlanArtifact).where(
                GeneratedPlanArtifact.organization_id == principal.organization_id,
                GeneratedPlanArtifact.run_id == run_id,
            )
        )
        if duplicate:
            raise ValueError("generated Terraform plan run identifier has already been recorded")

        artifact_store = (
            self.generated_plan_artifact_store or configured_generated_plan_artifact_store()
        )
        if artifact_store is None:
            raise ValueError("generated Terraform plan review storage is not enabled")
        try:
            stored_object = artifact_store.store_saved_plan(
                generated_plan.saved_plan_path,
                organization_id=principal.organization_id,
                project_id=customer_plan.project_id,
                revision_id=revision.id,
                run_id=run_id,
                expected_sha256=generated_plan.saved_plan_sha256,
            )
        except GeneratedPlanArtifactError as error:
            raise ValueError("generated Terraform plan could not be securely persisted") from error
        try:
            with open(generated_plan.workspace_bundle_path, "rb") as workspace_file:
                workspace_sha256 = hashlib.file_digest(workspace_file, "sha256").hexdigest()
            if workspace_sha256 != generated_plan.workspace_bundle_sha256:
                raise ValueError("generated Terraform workspace digest does not match")
            stored_workspace = artifact_store.store_execution_workspace(
                generated_plan.workspace_bundle_path,
                organization_id=principal.organization_id,
                project_id=customer_plan.project_id,
                revision_id=revision.id,
                run_id=run_id,
                expected_sha256=generated_plan.workspace_bundle_sha256,
            )
        except (GeneratedPlanArtifactError, OSError, ValueError) as error:
            raise ValueError(
                "Terraform execution workspace could not be securely persisted"
            ) from error

        now = datetime.now(UTC)
        policy_doc, policy_sha256 = policy_evidence(generated_plan.policy)
        manifest = generated_plan_manifest(
            organization_id=principal.organization_id,
            project_id=customer_plan.project_id,
            revision_id=revision.id,
            revision_sha256=revision.content_digest,
            stored_object=stored_object,
            workspace_object=stored_workspace,
            plan=generated_plan,
            proposal=proposal,
            policy_digest=policy_sha256,
            created_at=now.isoformat().replace("+00:00", "Z"),
        )
        artifact = GeneratedPlanArtifact(
            organization_id=principal.organization_id,
            project_id=customer_plan.project_id,
            revision_id=revision.id,
            run_id=run_id,
            target_account_id=generated_plan.target_account_id,
            region=generated_plan.region,
            terraform_version=generated_plan.terraform_version,
            aws_provider_version=generated_plan.aws_provider_version,
            provider_lockfile_sha256=generated_plan.provider_lockfile_sha256,
            proposal_sha256=generated_plan.proposal_sha256,
            context_sha256=generated_plan.context_sha256,
            configuration_sha256=generated_plan.configuration_sha256,
            saved_plan_sha256=stored_object.sha256,
            policy_sha256=policy_sha256,
            manifest_sha256=canonical_json_digest(manifest),
            manifest=manifest,
            policy_version=generated_plan.policy.policy_version,
            policy_verdict=generated_plan.policy.verdict.value,
            policy_human_approval_required=generated_plan.policy.human_approval_required,
            policy_findings=policy_doc["findings"],
            safe_summary={
                "create_count": generated_plan.summary.create_count,
                "update_count": generated_plan.summary.update_count,
                "delete_count": generated_plan.summary.delete_count,
                "replacement_count": generated_plan.summary.replacement_count,
                "read_count": generated_plan.summary.read_count,
                "no_op_count": generated_plan.summary.no_op_count,
                "drift_count": generated_plan.summary.drift_count,
                "contains_sensitive_changes": generated_plan.summary.contains_sensitive_changes,
                "pricing": pricing_evidence_safe_summary(pricing_document),
            },
            artifact_bucket=stored_object.bucket,
            artifact_key=stored_object.key,
            artifact_version_id=stored_object.version_id,
            artifact_size_bytes=stored_object.size_bytes,
            workspace_artifact_bucket=stored_workspace.bucket,
            workspace_artifact_key=stored_workspace.key,
            workspace_artifact_version_id=stored_workspace.version_id,
            workspace_artifact_size_bytes=stored_workspace.size_bytes,
            workspace_sha256=stored_workspace.sha256,
            created_by_subject=principal.subject,
            created_at=now,
            expires_at=now + timedelta(days=30),
        )
        self.db.add(artifact)
        self.db.flush()
        self.audit(
            principal,
            "generated_plan_artifact.persisted",
            "generated_plan_artifact",
            artifact.id,
            {
                "revision_id": revision.id,
                "manifest_sha256": artifact.manifest_sha256,
                "policy_verdict": artifact.policy_verdict,
                "pricing_status": (artifact.manifest.get("pricing") or {}).get("status"),
                "expires_at": artifact.expires_at.isoformat(),
            },
        )
        try:
            self.db.commit()
        except Exception:
            self.db.rollback()
            # The S3 object is intentionally retained for reconciliation. Never
            # delete an object after an uncertain database commit.
            raise
        return artifact

    def generated_plan_artifact_detail(
        self, principal: Principal, artifact_id: str
    ) -> dict[str, Any]:
        artifact = self.db.scalar(
            select(GeneratedPlanArtifact).where(
                GeneratedPlanArtifact.id == artifact_id,
                GeneratedPlanArtifact.organization_id == principal.organization_id,
            )
        )
        if not artifact:
            raise PermissionError("generated plan artifact not found in this organization")
        approval = self.db.scalar(
            select(GeneratedPlanApproval).where(
                GeneratedPlanApproval.artifact_id == artifact.id,
                GeneratedPlanApproval.organization_id == principal.organization_id,
            )
        )
        expires_at = artifact.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        expired = expires_at <= datetime.now(UTC)
        pricing_complete = has_complete_pricing_evidence(artifact.manifest)
        workspace_doc = artifact.manifest.get("execution_workspace")
        workspace_complete = bool(
            artifact.workspace_artifact_bucket
            and artifact.workspace_artifact_key
            and artifact.workspace_artifact_version_id
            and artifact.workspace_artifact_size_bytes
            and artifact.workspace_sha256
            and isinstance(workspace_doc, dict)
            and workspace_doc.get("bucket") == artifact.workspace_artifact_bucket
            and workspace_doc.get("key") == artifact.workspace_artifact_key
            and workspace_doc.get("version_id") == artifact.workspace_artifact_version_id
            and workspace_doc.get("size_bytes") == artifact.workspace_artifact_size_bytes
            and workspace_doc.get("sha256") == artifact.workspace_sha256
        )
        manifest_boundary = artifact.manifest.get("planning_boundary")
        planning_boundary = manifest_boundary if isinstance(manifest_boundary, dict) else {}
        boundary_mode = planning_boundary.get("mode", "INITIAL_PLAN_NO_REMOTE_STATE")
        boundary_allows_approval = (
            boundary_mode != "INITIAL_PLAN_NO_REMOTE_STATE"
            and planning_boundary.get("approval_allowed") is True
            and planning_boundary.get("execution_allowed") is True
        )
        approval_blockers = []
        if not boundary_allows_approval:
            approval_blockers.append(
                "DURABLE_REMOTE_STATE_UNAVAILABLE"
                if boundary_mode == "INITIAL_PLAN_NO_REMOTE_STATE"
                else "PLANNING_BOUNDARY_BLOCKED"
            )
        if not pricing_complete:
            approval_blockers.append("COST_EVIDENCE_INCOMPLETE")
        if not workspace_complete:
            approval_blockers.append("EXECUTION_WORKSPACE_UNAVAILABLE")
        if expired:
            approval_blockers.append("PLAN_EXPIRED")
        if approval:
            approval_blockers.append("ALREADY_APPROVED")
        preflight = self._permission_preflight_view(artifact)
        if preflight is not None and preflight["blocker"] and not approval:
            approval_blockers.append(preflight["blocker"])
        approval_allowed = not approval_blockers
        pricing_document = artifact.manifest.get("pricing_evidence")
        pricing_document_valid = pricing_evidence_document_is_valid(pricing_document)
        if pricing_document_valid:
            try:
                GeneratedPlanPricingEvidence.from_manifest_document(pricing_document)
            except PlanPricingError:
                pricing_document_valid = False
        manifest_pricing = artifact.manifest.get("pricing")
        manifest_pricing = manifest_pricing if isinstance(manifest_pricing, dict) else {}
        pricing_lines = (
            [
                {
                    key: line.get(key)
                    for key in (
                        "address",
                        "resource_type",
                        "description",
                        "quantity",
                        "unit",
                        "monthly_cost_minor",
                        "catalog_sku",
                        "catalog_published_at",
                        "catalog_effective_at",
                    )
                }
                for line in pricing_document.get("lines", [])
                if isinstance(line, dict)
            ]
            if pricing_document_valid and isinstance(pricing_document.get("lines"), list)
            else []
        )
        pricing_findings = (
            [item for item in pricing_document.get("findings", []) if isinstance(item, dict)]
            if pricing_document_valid and isinstance(pricing_document.get("findings"), list)
            else []
        )
        pricing = {
            "status": manifest_pricing.get("status", "UNAVAILABLE"),
            "region": manifest_pricing.get("region", artifact.region),
            "currency": manifest_pricing.get("currency"),
            "monthly_cost": manifest_pricing.get("monthly_cost"),
            "monthly_low_minor": manifest_pricing.get("monthly_low_minor"),
            "monthly_high_minor": manifest_pricing.get("monthly_high_minor"),
            "monthly_budget_minor": manifest_pricing.get("monthly_budget_minor"),
            "rate_type": manifest_pricing.get("rate_type"),
            "captured_at": manifest_pricing.get("captured_at"),
            "estimate_disclaimer": manifest_pricing.get("estimate_disclaimer"),
            "usage_assumptions": pricing_document.get("usage_assumptions")
            if pricing_document_valid
            else None,
            "sqs_usage_assumptions": pricing_document.get("sqs_usage_assumptions")
            if pricing_document_valid
            else None,
            "rds_usage_assumptions": pricing_document.get("rds_usage_assumptions")
            if pricing_document_valid
            else None,
            "serverless_usage_assumptions": pricing_document.get("serverless_usage_assumptions")
            if pricing_document_valid
            else None,
            "dynamodb_usage_assumptions": pricing_document.get("dynamodb_usage_assumptions")
            if pricing_document_valid
            else None,
            "vpc_usage_assumptions": pricing_document.get("vpc_usage_assumptions")
            if pricing_document_valid
            else None,
            "batch_usage_assumptions": pricing_document.get("batch_usage_assumptions")
            if pricing_document_valid
            else None,
            "lines": pricing_lines,
            "findings": pricing_findings,
            "reason_code": pricing_findings[0].get("code") if pricing_findings else None,
            "evidence_complete": pricing_complete,
        }
        if not pricing_complete:
            pricing["message"] = (
                "Material resource costs are unknown or incomplete; this plan cannot be approved."
                if pricing_findings
                else "Waiting for complete regional cost evidence."
            )
        state = (
            "BLOCKED_NO_REMOTE_STATE"
            if boundary_mode == "INITIAL_PLAN_NO_REMOTE_STATE"
            else "BLOCKED_PLANNING_BOUNDARY"
            if not boundary_allows_approval
            else "BLOCKED_EXECUTION_WORKSPACE_UNAVAILABLE"
            if not workspace_complete
            else "APPROVED_EXPIRED"
            if approval and expired
            else "APPROVED"
            if approval and pricing_complete
            else "APPROVED_COST_EVIDENCE_MISSING"
            if approval
            else "EXPIRED"
            if expired
            else "WAITING_FOR_COST_EVIDENCE"
            if not pricing_complete
            else "AWAITING_HUMAN_APPROVAL"
        )
        return {
            "id": artifact.id,
            "revision_id": artifact.revision_id,
            "plan_mode": self._plan_mode_fields(self._artifact_source_run(artifact))["plan_mode"],
            "manifest_sha256": artifact.manifest_sha256,
            "target": {"account_id": artifact.target_account_id, "region": artifact.region},
            "toolchain": {
                "terraform_version": artifact.terraform_version,
                "aws_provider_version": artifact.aws_provider_version,
            },
            "policy": {
                "version": artifact.policy_version,
                "verdict": artifact.policy_verdict,
                "human_approval_required": artifact.policy_human_approval_required,
                "findings": artifact.policy_findings,
            },
            "summary": artifact.safe_summary,
            "source_artifact": artifact.manifest.get("source_artifact"),
            "planning_boundary": planning_boundary
            or {
                "mode": "INITIAL_PLAN_NO_REMOTE_STATE",
                "approval_allowed": False,
                "execution_allowed": False,
            },
            "pricing": pricing,
            "execution_workspace": {"available": workspace_complete},
            "approval_allowed": approval_allowed,
            "approval_blockers": approval_blockers,
            "permission_preflight": preflight,
            # A teardown that deletes a database offers to discard its final snapshot.
            "database_final_snapshot_choice": self._teardown_deletes_database(
                artifact.manifest, self._artifact_source_run(artifact)
            ),
            "state": state,
            "approval": None
            if not approval
            else {
                "approved_manifest_sha256": approval.approved_manifest_sha256,
                "approver_subject": approval.approver_subject,
                "is_self_approval": approval.is_self_approval,
                "decided_at": approval.decided_at.isoformat() if approval.decided_at else None,
            },
            "created_at": artifact.created_at.isoformat() if artifact.created_at else None,
            "expires_at": expires_at.isoformat(),
            "execution": "NOT_APPLIED_REVIEW_ONLY",
        }

    @staticmethod
    def _artifact_apply_scope(artifact: GeneratedPlanArtifact) -> tuple[dict[str, Any], str] | None:
        """The artifact's per-run session policy and its digest, if it can be applied."""
        access = artifact.manifest.get("customer_apply_access") if isinstance(artifact.manifest, dict) else None
        policy = access.get("session_policy") if isinstance(access, dict) else None
        if not isinstance(access, dict) or access.get("status") != "READY" or not isinstance(policy, dict):
            return None
        digest = hashlib.sha256(
            json.dumps(policy, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        return policy, digest

    def _permission_preflight_view(self, artifact: GeneratedPlanArtifact) -> dict[str, Any] | None:
        """Latest preflight for this exact scope and current profile; None if not gated."""
        scope = self._artifact_apply_scope(artifact)
        if scope is None:
            return None
        _, digest = scope
        record = self.db.scalar(
            select(GeneratedPlanPermissionPreflight)
            .where(
                GeneratedPlanPermissionPreflight.artifact_id == artifact.id,
                GeneratedPlanPermissionPreflight.session_policy_sha256 == digest,
                GeneratedPlanPermissionPreflight.access_policy_version == NOVA_APPLY_ACCESS_POLICY_VERSION,
                GeneratedPlanPermissionPreflight.role_profile_version == NOVA_APPLY_ROLE_PROFILE_VERSION,
            )
            .order_by(GeneratedPlanPermissionPreflight.checked_at.desc())
            .limit(1)
        )
        checked_at = record.checked_at if record is not None else None
        if checked_at is not None and checked_at.tzinfo is None:
            checked_at = checked_at.replace(tzinfo=UTC)
        fresh = checked_at is not None and checked_at > datetime.now(UTC) - NOVA_PERMISSION_PREFLIGHT_TTL
        detail = record.detail if record is not None and fresh else None
        if record is None or not fresh:
            status, blocker = "REQUIRED", "PERMISSION_PREFLIGHT_REQUIRED"
        elif record.status == "PASSED":
            status, blocker = "PASSED", None
        elif record.status in PERMISSION_PREFLIGHT_ACTIVE:
            if checked_at <= datetime.now(UTC) - PERMISSION_PREFLIGHT_STALL:
                # The worker that took it stopped: say so, and let the customer run it again.
                status, blocker = "UNVERIFIABLE", "PERMISSION_PREFLIGHT_FAILED"
                detail = "the permission check did not finish; run it again"
            else:
                status, blocker = record.status, "PERMISSION_PREFLIGHT_RUNNING"
        else:
            status = record.status
            blocker = "ROLE_UPDATE_REQUIRED" if record.status == "ROLE_UPDATE_REQUIRED" else "PERMISSION_PREFLIGHT_FAILED"
        connection_id = self._artifact_connection_id(artifact)
        connection = self.db.get(CloudConnection, connection_id) if connection_id else None
        return {
            "status": status,
            "blocker": blocker,
            "role_profile_version": NOVA_APPLY_ROLE_PROFILE_VERSION,
            "access_policy_version": NOVA_APPLY_ACCESS_POLICY_VERSION,
            "checked_at": checked_at.isoformat() if checked_at and record is not None else None,
            "detail": detail,
            "missing_permissions": list(record.missing_permissions or []) if record is not None and fresh else [],
            "missing_role_actions": list(record.missing_role_actions or []) if record is not None and fresh else [],
            "role_update": (
                self._deploy_role_update(connection)
                if status == "ROLE_UPDATE_REQUIRED" and connection is not None
                else None
            ),
        }

    def request_rollback_plan(self, principal: Principal, project_id: str, idempotency_key: str) -> dict[str, Any]:
        """Plan the previous healthy deploy again: its source build and its settings.

        The plan goes through the same review, preflight and approval as any plan.
        """
        project = self._project(principal, project_id)
        runs = self.db.scalars(
            select(GeneratedPlanApplyRun)
            .where(GeneratedPlanApplyRun.project_id == project.id,
                   GeneratedPlanApplyRun.organization_id == principal.organization_id)
            .order_by(GeneratedPlanApplyRun.created_at.desc()).limit(50)
        ).all()
        if not runs or runs[0].state == "DESTROYED_VERIFIED":
            raise ValueError("nothing is deployed to roll back")
        latest = self._rollback_source(runs[0])
        for run in runs[1:]:
            if run.state == "DESTROYED_VERIFIED":
                break  # what ran before a teardown is not this deployment's past
            if run.state != "APPLIED_HEALTHY":
                continue
            earlier = self._rollback_source(run)
            if earlier is None or earlier.get("plan_mode") == "destroy":
                continue
            if latest is not None and runs[0].state == "APPLIED_HEALTHY" and all(
                earlier.get(key) == latest.get(key) for key in _ROLLBACK_KEYS):
                continue  # the same build and settings as what runs now
            revision = self._infrastructure_revision(principal, run.revision_id)
            pinned = {key: earlier[key] for key in _ROLLBACK_KEYS if key in earlier}
            pinned["rollback_of_apply_run_id"] = run.id
            for key in _ROLLBACK_KEYS:
                pinned.setdefault(key, None)
            return self.request_generated_plan_run(principal, revision.id, revision.content_digest, idempotency_key,
                                                   pinned=pinned)
        raise ValueError("there is no earlier healthy deploy to roll back to")

    def _rollback_source(self, run: GeneratedPlanApplyRun) -> dict[str, Any] | None:
        artifact = self.db.get(GeneratedPlanArtifact, run.artifact_id) if run.artifact_id else None
        source = self._artifact_source_run(artifact) if artifact is not None else None
        return source.request_document if source is not None and isinstance(source.request_document, dict) else None

    def one_stack_migration(self, principal: Principal, connection_id: str) -> dict[str, Any]:
        """The script that nests an earlier connection's three stacks in one connect stack.

        The roles, their ARNs and the ExternalId stay as they are (see
        :mod:`davdeploy.connection_migration`).
        """
        self._require_workspace_admin(principal)
        connection = self._cloud_connection(principal, connection_id)
        if connection.connection_mode == ONE_STACK_CONNECTION_MODE:
            raise ValueError("this connection is already one stack")
        if (connection.provider != "aws" or connection.setup_state != "VERIFIED" or not connection.account_id
                or not connection.external_id_secret_ref or not connection.plan_role_arn):
            raise ValueError("only a verified connection with its plan role can move to one stack")
        urls = {name: os.getenv(variable, "").strip() for name, variable in (
            ("connect", "DAVDEPLOY_AWS_CONNECT_TEMPLATE_URL"), ("connection", "DAVDEPLOY_AWS_CONNECTION_TEMPLATE_URL"),
            ("apply", "DAVDEPLOY_NOVA_APPLY_ROLE_TEMPLATE_URL"))}
        broker = os.getenv("DAVDEPLOY_NOVA_APPLY_BROKER_ROLE_ARN", "").strip()
        if not all(urls.values()) or not broker:
            raise RuntimeError("one-stack connection setup is not configured")
        script = migration_script(
            connection_id=connection.id, account_id=connection.account_id,
            external_id=self.connection_secrets.get_external_id(connection.external_id_secret_ref),
            broker_role_arn=broker, discovery_template_url=urls["connection"], apply_template_url=urls["apply"],
            connect_template_url=urls["connect"],
        )
        self.audit(principal, "cloud_connection.one_stack_migration_issued", "cloud_connection", connection.id,
                   {"account_id": connection.account_id})
        self.db.commit()
        return {"connection_id": connection.id, "stack_name": f"davdeploy-Connect-{connection.id}",
                "filename": f"davdeploy-one-stack-{connection.id[:8]}.sh", "script": script}

    def complete_one_stack_migration(self, principal: Principal, connection_id: str) -> dict[str, Any]:
        """The customer ran the script: stack updates now go to the connect stack."""
        self._require_workspace_admin(principal)
        connection = self._cloud_connection(principal, connection_id)
        if connection.connection_mode != ONE_STACK_CONNECTION_MODE:
            connection.connection_mode = ONE_STACK_CONNECTION_MODE
            self.audit(principal, "cloud_connection.one_stack_migration_completed", "cloud_connection", connection.id,
                       {"account_id": connection.account_id})
            self.db.commit()
        return {"connection_id": connection.id, "connection_mode": connection.connection_mode,
                "stack_name": f"davdeploy-Connect-{connection.id}"}

    def _deploy_role_update(self, connection: CloudConnection) -> dict[str, Any] | None:
        """The one stack update that brings a connection's deploy role to the current profile.

        A one-link connection updates its parent connect stack, which nests the deploy
        role, giving it the current deploy role template; an earlier connection updates
        its own deploy role stack. Every other parameter keeps its value.
        """
        apply_template = os.getenv("DAVDEPLOY_NOVA_APPLY_ROLE_TEMPLATE_URL", "").strip()
        if not apply_template:
            return None
        if connection.connection_mode == ONE_STACK_CONNECTION_MODE:
            connect_template = os.getenv("DAVDEPLOY_AWS_CONNECT_TEMPLATE_URL", "").strip()
            if not connect_template:
                return None
            return {
                "stack_name": f"davdeploy-Connect-{connection.id}",
                "template_url": connect_template,
                "parameters": {"ApplyTemplateUrl": apply_template},
            }
        return {"stack_name": f"davdeploy-NovaApply-{connection.id}", "template_url": apply_template, "parameters": {}}

    def _require_passing_permission_preflight(self, artifact: GeneratedPlanArtifact) -> None:
        preflight = self._permission_preflight_view(artifact)
        if preflight is not None and preflight["blocker"]:
            raise ValueError(
                "the customer apply role has not passed a current permission preflight for this "
                "exact plan; run the preflight (and any role update it names) before approval"
            )

    def _artifact_connection_id(self, artifact: GeneratedPlanArtifact) -> str | None:
        revision = self.db.get(InfrastructurePlanRevision, artifact.revision_id)
        content = revision.content if revision is not None and isinstance(revision.content, dict) else {}
        target = content.get("target") if isinstance(content.get("target"), dict) else {}
        connection_id = target.get("connection_id")
        return connection_id if isinstance(connection_id, str) else None

    def _permission_preflight_target(self, principal: Principal, artifact_id: str) -> tuple[Any, ...]:
        """The plan, its apply scope and its verified connection, or why it cannot be checked."""
        artifact = self.db.scalar(
            select(GeneratedPlanArtifact).where(
                GeneratedPlanArtifact.id == artifact_id,
                GeneratedPlanArtifact.organization_id == principal.organization_id,
            )
        )
        if artifact is None:
            raise PermissionError("generated plan artifact not found in this organization")
        scope = self._artifact_apply_scope(artifact)
        if scope is None:
            raise ValueError("this generated plan has no customer apply scope to preflight")
        session_policy, digest = scope
        connection_id = self._artifact_connection_id(artifact)
        connection = self.db.get(CloudConnection, connection_id) if connection_id else None
        if (
            connection is None
            or connection.organization_id != artifact.organization_id
            or connection.provider != "aws"
            or connection.setup_state != "VERIFIED"
            or connection.account_id != artifact.target_account_id
            or not connection.external_id_secret_ref
        ):
            raise ValueError("the plan's verified AWS connection is unavailable")
        return artifact, session_policy, digest, connection

    def _check_apply_role(
        self, artifact: GeneratedPlanArtifact, connection: CloudConnection, session_policy: Any,
        verifier: Any | None = None,
    ) -> tuple[str, list[str], list[str], str | None]:
        """Simulate the plan's whole apply scope against the customer's deploy role (read-only)."""
        role_arn = f"arn:aws:iam::{artifact.target_account_id}:role/davdeployNovaApply-{connection.id}"
        status, missing, missing_role_actions, detail = "PASSED", [], [], None
        try:
            external_id = self.connection_secrets.get_external_id(connection.external_id_secret_ref)
            profile = (verifier or StsAwsDiscovery()).verify_apply_role(
                connection.id, role_arn, external_id, artifact.region, session_policy
            )
            if profile.account_id != artifact.target_account_id or profile.role_arn != role_arn:
                status, detail = "UNVERIFIABLE", "customer apply role identity changed"
        except NovaApplyRoleOutdatedError as error:
            status, missing_role_actions, detail = "ROLE_UPDATE_REQUIRED", error.missing_actions, str(error)
        except NovaApplyPermissionGapError as error:
            status, missing, detail = "PERMISSION_GAP", error.missing, str(error)
        except NovaApplyRoleProfileError as error:
            status, detail = "UNVERIFIABLE", str(error)
        except Exception:  # noqa: BLE001 - AWS/STS failures are reported, never raised
            status, detail = "UNVERIFIABLE", "the customer apply role could not be assumed or inspected"
        return status, missing, missing_role_actions, detail

    def _record_permission_preflight(
        self, principal: Principal, record: GeneratedPlanPermissionPreflight,
        result: tuple[str, list[str], list[str], str | None],
    ) -> None:
        status, missing, missing_role_actions, detail = result
        record.status, record.missing_permissions, record.missing_role_actions = status, missing, missing_role_actions
        record.detail, record.checked_at = detail, datetime.now(UTC)
        self.audit(
            principal,
            "generated_plan_artifact.permission_preflight",
            "generated_plan_artifact",
            record.artifact_id,
            {"status": status, "missing_permissions": len(missing), "missing_role_actions": len(missing_role_actions),
             "role_profile_version": record.role_profile_version,
             "access_policy_version": record.access_policy_version},
        )
        self.db.commit()

    def _new_permission_preflight(
        self, principal: Principal, artifact: GeneratedPlanArtifact, digest: str, status: str
    ) -> GeneratedPlanPermissionPreflight:
        record = GeneratedPlanPermissionPreflight(
            organization_id=artifact.organization_id,
            artifact_id=artifact.id,
            session_policy_sha256=digest,
            access_policy_version=NOVA_APPLY_ACCESS_POLICY_VERSION,
            role_profile_version=NOVA_APPLY_ROLE_PROFILE_VERSION,
            status=status,
            missing_permissions=[],
            missing_role_actions=[],
            detail=None,
            checked_by_subject=principal.subject,
            checked_at=datetime.now(UTC),
        )
        self.db.add(record)
        return record

    def run_generated_plan_permission_preflight(
        self, principal: Principal, artifact_id: str, *, verifier: Any | None = None
    ) -> dict[str, Any]:
        """Check the customer apply role against this plan's whole scope now, before approval.

        Every missing permission is reported in one pass; an outdated role
        profile is reported as the single stack update that fixes it. The
        worker runs it this way; a customer's request queues it instead
        (``queue_generated_plan_permission_preflight``).
        """
        artifact, session_policy, digest, connection = self._permission_preflight_target(principal, artifact_id)
        record = self._new_permission_preflight(principal, artifact, digest, "RUNNING")
        self._record_permission_preflight(
            principal, record, self._check_apply_role(artifact, connection, session_policy, verifier)
        )
        view = self._permission_preflight_view(artifact)
        assert view is not None
        return view

    def queue_generated_plan_permission_preflight(
        self, principal: Principal, artifact_id: str
    ) -> dict[str, Any]:
        """Start the check as a worker job and return at once: no request waits on IAM's simulations.

        A check already queued or running for this exact scope is returned as it is.
        Without a worker queue (local runs), the check runs before this returns.
        """
        artifact, _, digest, _ = self._permission_preflight_target(principal, artifact_id)
        view = self._permission_preflight_view(artifact)
        if view is not None and view["status"] in PERMISSION_PREFLIGHT_ACTIVE:
            return view
        record = self._new_permission_preflight(principal, artifact, digest, "QUEUED")
        self.db.commit()
        if os.getenv("DAVDEPLOY_WORKER_QUEUE_URL", "").strip():
            try:
                self._wake_worker("permission_preflight", record.id)
            except RuntimeError:
                pass  # It stays queued for the next wake-up; after the stall bound it reads as unfinished.
        else:
            self.run_next_permission_preflight()
        view = self._permission_preflight_view(artifact)
        assert view is not None
        return view

    def permission_preflight_status(self, principal: Principal, artifact_id: str) -> dict[str, Any]:
        """The plan's latest permission check: QUEUED, RUNNING, or its result."""
        artifact, _, _, _ = self._permission_preflight_target(principal, artifact_id)
        view = self._permission_preflight_view(artifact)
        assert view is not None
        return view

    @property
    def push_deploys(self) -> PushDeploys:
        """Deploy on push for this service's session."""
        return PushDeploys(self)

    def run_next_push_deployment(self) -> bool:
        """Move one push on by a step; the worker calls this."""
        return self.push_deploys.advance_next()

    def run_next_permission_preflight(self, *, verifier: Any | None = None) -> bool:
        """Run one queued permission check; the worker calls this."""
        record = self.db.scalar(
            select(GeneratedPlanPermissionPreflight)
            .where(GeneratedPlanPermissionPreflight.status == "QUEUED")
            .order_by(GeneratedPlanPermissionPreflight.checked_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if record is None:
            return False
        record.status, record.checked_at = "RUNNING", datetime.now(UTC)
        self.db.commit()
        principal = Principal(record.checked_by_subject, record.organization_id, "operator")
        try:
            artifact, session_policy, digest, connection = self._permission_preflight_target(
                principal, record.artifact_id
            )
            if digest != record.session_policy_sha256:
                raise ValueError("the plan's apply scope changed after the check was requested")
            result = self._check_apply_role(artifact, connection, session_policy, verifier)
        except (PermissionError, ValueError) as error:
            result = ("UNVERIFIABLE", [], [], str(error)[:300])
        self._record_permission_preflight(principal, record, result)
        return True

    def approve_generated_plan_artifact(
        self, principal: Principal, artifact_id: str, provided_manifest_sha256: str
    ) -> dict[str, Any]:
        if principal.role != "administrator":
            raise PermissionError(
                "workspace administrator role required for a generated plan approval"
            )
        artifact = self.db.scalar(
            select(GeneratedPlanArtifact)
            .where(
                GeneratedPlanArtifact.id == artifact_id,
                GeneratedPlanArtifact.organization_id == principal.organization_id,
            )
            .with_for_update()
        )
        if not artifact:
            raise PermissionError("generated plan artifact not found in this organization")
        if artifact.manifest_sha256 != provided_manifest_sha256:
            raise ValueError("generated plan approval digest does not match this artifact")
        if canonical_json_digest(artifact.manifest) != artifact.manifest_sha256:
            raise ValueError("generated plan manifest failed integrity verification")
        manifest = artifact.manifest
        toolchain = manifest.get("toolchain")
        if not isinstance(toolchain, dict):
            raise TypeError("generated plan schema provenance is missing")
        try:
            validate_provider_schema_format_version(
                toolchain.get("provider_schema_format_version")
            )
        except GeneratedProviderSchemaError:
            raise ValueError("generated plan schema format evidence is invalid") from None
        if not isinstance(toolchain.get("provider_schema_sha256"), str) or not re.fullmatch(
            r"[a-f0-9]{64}", toolchain["provider_schema_sha256"]
        ):
            raise ValueError("generated plan schema digest evidence is invalid")
        if (manifest.get("planning_boundary") or {}).get("mode") == "INITIAL_PLAN_NO_REMOTE_STATE":
            raise ValueError(
                "durable remote Terraform state is unavailable; initial-state plans cannot be approved"
            )
        planning_boundary = manifest.get("planning_boundary")
        if (
            not isinstance(planning_boundary, dict)
            or planning_boundary.get("approval_allowed") is not True
            or planning_boundary.get("execution_allowed") is not True
        ):
            raise ValueError("the generated plan's execution boundary does not allow approval")
        if not has_complete_pricing_evidence(manifest):
            raise ValueError(
                "complete regional cost evidence is unavailable; generated plan cannot be approved"
            )
        self._require_passing_permission_preflight(artifact)
        tenant = manifest.get("tenant") or {}
        target = manifest.get("target") or {}
        digests = manifest.get("digests") or {}
        manifest_artifact = manifest.get("artifact") or {}
        workspace_artifact = manifest.get("execution_workspace") or {}
        if (
            tenant.get("organization_id") != artifact.organization_id
            or tenant.get("project_id") != artifact.project_id
            or tenant.get("revision_id") != artifact.revision_id
            or target.get("account_id") != artifact.target_account_id
            or target.get("region") != artifact.region
            or digests.get("proposal_sha256") != artifact.proposal_sha256
            or digests.get("trusted_context_sha256") != artifact.context_sha256
            or digests.get("configuration_sha256") != artifact.configuration_sha256
            or digests.get("saved_plan_sha256") != artifact.saved_plan_sha256
            or digests.get("policy_sha256") != artifact.policy_sha256
            or digests.get("pricing_evidence_sha256")
            != (manifest.get("pricing_evidence") or {}).get("evidence_sha256")
            or digests.get("pricing_context_sha256")
            != (manifest.get("pricing_evidence") or {}).get("pricing_context_sha256")
            or digests.get("plan_json_sha256")
            != (manifest.get("pricing_evidence") or {}).get("plan_json_sha256")
            or manifest.get("pricing")
            != pricing_evidence_safe_summary(manifest.get("pricing_evidence"))
            or (manifest.get("toolchain") or {}).get("terraform_version")
            != artifact.terraform_version
            or (manifest.get("toolchain") or {}).get("aws_provider_version")
            != artifact.aws_provider_version
            or (manifest.get("toolchain") or {}).get("provider_lockfile_sha256")
            != artifact.provider_lockfile_sha256
            or (manifest.get("policy") or {}).get("version") != artifact.policy_version
            or (manifest.get("policy") or {}).get("verdict") != artifact.policy_verdict
            or (manifest.get("policy") or {}).get("human_approval_required")
            != artifact.policy_human_approval_required
            or manifest.get("summary") != artifact.safe_summary
            or manifest_artifact.get("bucket") != artifact.artifact_bucket
            or manifest_artifact.get("key") != artifact.artifact_key
            or manifest_artifact.get("version_id") != artifact.artifact_version_id
            or manifest_artifact.get("size_bytes") != artifact.artifact_size_bytes
            or workspace_artifact.get("bucket") != artifact.workspace_artifact_bucket
            or workspace_artifact.get("key") != artifact.workspace_artifact_key
            or workspace_artifact.get("version_id") != artifact.workspace_artifact_version_id
            or workspace_artifact.get("size_bytes") != artifact.workspace_artifact_size_bytes
            or workspace_artifact.get("sha256") != artifact.workspace_sha256
            or digests.get("workspace_sha256") != artifact.workspace_sha256
        ):
            raise ValueError("generated plan manifest fields do not match their immutable record")
        policy_doc = {
            "version": artifact.policy_version,
            "verdict": artifact.policy_verdict,
            "human_approval_required": artifact.policy_human_approval_required,
            "findings": artifact.policy_findings,
        }
        if (
            canonical_json_digest(policy_doc) != artifact.policy_sha256
            or not artifact.policy_human_approval_required
            or artifact.policy_verdict not in {"REVIEW_REQUIRED", "ELIGIBLE_FOR_HUMAN_REVIEW"}
        ):
            raise ValueError("generated plan policy does not allow human approval")

        revision = self._locked_infrastructure_revision(principal, artifact.revision_id)
        customer_plan = self._infrastructure_plan(principal, revision.infrastructure_plan_id)
        if (
            customer_plan.project_id != artifact.project_id
            or revision.state != InfrastructurePlanState.APPROVED
            or revision.content_digest
            != manifest.get("digests", {}).get("customer_revision_sha256")
            or revision.content_digest != plan_hash(revision.content)
        ):
            raise ValueError("generated plan is no longer bound to the current approved revision")
        try:
            trusted_pricing_context = TrustedPlanPricingContext.from_persisted_revision(
                revision.content, expected_sha256=revision.content_digest
            )
        except PlanPricingError:
            raise ValueError(
                "generated plan pricing context failed integrity verification"
            ) from None
        approval_checked_at = datetime.now(UTC)
        if not pricing_evidence_is_approval_eligible(
            manifest.get("pricing_evidence"),
            trusted_context=trusted_pricing_context,
            now=approval_checked_at,
        ):
            raise ValueError(
                "generated plan pricing is stale, incomplete, over budget, or mismatched"
            )
        latest = self.db.scalar(
            select(InfrastructurePlanRevision)
            .where(
                InfrastructurePlanRevision.infrastructure_plan_id == customer_plan.id,
                InfrastructurePlanRevision.organization_id == principal.organization_id,
            )
            .order_by(InfrastructurePlanRevision.revision_number.desc())
            .limit(1)
        )
        if not latest or not revision_is_current(self.db, revision):
            raise ValueError("generated plan is stale because a newer revision exists")
        cloud_target = (revision.content or {}).get("target") or {}
        connection = self.db.get(CloudConnection, cloud_target.get("connection_id"))
        if (
            not connection
            or connection.organization_id != principal.organization_id
            or connection.provider != "aws"
            or connection.setup_state != "VERIFIED"
            or connection.account_id != artifact.target_account_id
            or cloud_target.get("region") != artifact.region
        ):
            raise ValueError("generated plan target no longer matches a verified customer account")
        ownership_scope = self._generated_plan_ownership_scope(
            principal,
            customer_plan.project_id,
            customer_plan.id,
            revision.id,
            cloud_target.get("environment_id"),
        )
        if (
            digests.get("ownership_scope_sha256") != ownership_scope.scope_sha256()
            or digests.get("ownership_plan_id_sha256") != ownership_scope.plan_id_sha256()
        ):
            raise ValueError("generated plan ownership scope no longer matches this workspace")

        expiry = artifact.expires_at
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=UTC)
        if expiry <= approval_checked_at:
            raise ValueError("generated plan artifact has expired")
        if self.db.scalar(
            select(GeneratedPlanApproval.id).where(GeneratedPlanApproval.artifact_id == artifact.id)
        ):
            raise ValueError("generated plan artifact has already been approved")

        artifact_store = (
            self.generated_plan_artifact_store or configured_generated_plan_artifact_store()
        )
        if artifact_store is None:
            raise ValueError("generated Terraform plan review storage is not enabled")
        try:
            artifact_store.verify_stored_plan(
                StoredPlanObject(
                    artifact.artifact_bucket,
                    artifact.artifact_key,
                    artifact.artifact_version_id,
                    artifact.artifact_size_bytes,
                    artifact.saved_plan_sha256,
                ),
                run_id=artifact.run_id,
                organization_id=artifact.organization_id,
                project_id=artifact.project_id,
                revision_id=artifact.revision_id,
            )
            if (
                not artifact.workspace_artifact_bucket
                or not artifact.workspace_artifact_key
                or not artifact.workspace_artifact_version_id
                or not artifact.workspace_artifact_size_bytes
                or not artifact.workspace_sha256
            ):
                raise GeneratedPlanArtifactError("stored execution workspace is unavailable")
            artifact_store.verify_execution_workspace(
                StoredPlanObject(
                    artifact.workspace_artifact_bucket,
                    artifact.workspace_artifact_key,
                    artifact.workspace_artifact_version_id,
                    artifact.workspace_artifact_size_bytes,
                    artifact.workspace_sha256,
                ),
                run_id=artifact.run_id,
                organization_id=artifact.organization_id,
                project_id=artifact.project_id,
                revision_id=artifact.revision_id,
            )
        except GeneratedPlanArtifactError as error:
            raise ValueError(
                "stored generated plan is missing or failed integrity verification"
            ) from error

        approval = GeneratedPlanApproval(
            artifact_id=artifact.id,
            organization_id=artifact.organization_id,
            project_id=artifact.project_id,
            revision_id=artifact.revision_id,
            approved_manifest_sha256=provided_manifest_sha256,
            approver_subject=principal.subject,
            creator_subject=artifact.created_by_subject,
            is_self_approval=principal.subject == artifact.created_by_subject,
            authorization_policy="workspace-administrator-self-approval-allowed"
            if principal.subject == artifact.created_by_subject
            else "workspace-administrator",
        )
        self.db.add(approval)
        self.audit(
            principal,
            "generated_plan_artifact.approved",
            "generated_plan_artifact",
            artifact.id,
            {
                "revision_id": artifact.revision_id,
                "manifest_sha256": provided_manifest_sha256,
                "is_self_approval": approval.is_self_approval,
                "authorization_policy": approval.authorization_policy,
            },
        )
        try:
            self.db.commit()
        except Exception as error:
            self.db.rollback()
            raise ValueError("generated plan artifact could not be approved once") from error
        return self.generated_plan_artifact_detail(principal, artifact.id)

    def _infrastructure_plan(self, principal: Principal, plan_id: str) -> InfrastructurePlan:
        plan = self.db.get(InfrastructurePlan, plan_id)
        if not plan or plan.organization_id != principal.organization_id:
            raise PermissionError("infrastructure plan not found in this organization")
        return plan

    def _infrastructure_revision(
        self, principal: Principal, revision_id: str
    ) -> InfrastructurePlanRevision:
        revision = self.db.get(InfrastructurePlanRevision, revision_id)
        if not revision or revision.organization_id != principal.organization_id:
            raise PermissionError("infrastructure plan revision not found in this organization")
        return revision

    def _locked_infrastructure_revision(
        self, principal: Principal, revision_id: str
    ) -> InfrastructurePlanRevision:
        """Use a row lock where supported so concurrent decisions cannot both win."""
        revision = self.db.scalar(
            select(InfrastructurePlanRevision)
            .where(
                InfrastructurePlanRevision.id == revision_id,
                InfrastructurePlanRevision.organization_id == principal.organization_id,
            )
            .with_for_update()
        )
        if not revision:
            raise PermissionError("infrastructure plan revision not found in this organization")
        return revision

    def create_cloud_connection(
        self, principal: Principal, display_name: str, provider: str, connection_mode: str
    ) -> CloudConnection:
        connection = CloudConnection(
            organization_id=principal.organization_id,
            display_name=display_name,
            provider=provider,
            connection_mode=connection_mode,
        )
        self.db.add(connection)
        self.db.flush()
        self.audit(
            principal,
            "cloud_connection.created",
            "cloud_connection",
            connection.id,
            {"provider": provider, "mode": connection_mode},
        )
        self.db.commit()
        return connection

    def cloud_connections(self, principal: Principal) -> list[CloudConnection]:
        return list(
            self.db.scalars(
                select(CloudConnection)
                .where(CloudConnection.organization_id == principal.organization_id)
                .order_by(CloudConnection.created_at)
            )
        )

    def cloud_connection_detail(self, principal: Principal, connection_id: str) -> dict[str, Any]:
        connection = self._cloud_connection(principal, connection_id)
        latest = self.db.scalar(
            select(StoredCloudInventorySnapshot)
            .where(
                StoredCloudInventorySnapshot.organization_id == principal.organization_id,
                StoredCloudInventorySnapshot.cloud_connection_id == connection.id,
            )
            .order_by(StoredCloudInventorySnapshot.captured_at.desc())
            .limit(1)
        )
        snapshot = latest.snapshot if latest else {}
        return {
            "id": connection.id,
            "display_name": connection.display_name,
            "provider": connection.provider,
            "account_id": connection.account_id,
            "role_arn": connection.discovery_role_arn,
            "execution_role_arn": connection.execution_role_arn,
            "plan_role_arn": connection.plan_role_arn,
            "plan_role_setup_state": connection.plan_role_setup_state,
            "setup_state": connection.setup_state,
            "authorized_regions": snapshot.get("approved_regions", []),
            "capabilities": [
                "read-only inventory discovery",
                "read-only Cost Explorer query when customer policy permits",
                *(
                    [
                        (
                            "Nova plan role trust and bounded policy profile verified; effective "
                            "AWS permissions and plan-runner readiness are not fully attested"
                        )
                    ]
                    if connection.plan_role_setup_state == "PROFILE_VERIFIED"
                    else []
                ),
            ],
            "verified_at": latest.captured_at.isoformat() if latest else None,
            "verification_provenance": latest.provenance if latest else None,
            "credentials_stored": False,
            "deployment_permission": (
                "customer-approved execution role pending verification"
                if connection.execution_role_arn
                else "not granted"
            ),
            "plan_role_policy": (
                "not configured"
                if not connection.plan_role_arn
                else (
                    "role trust verification failed; the expected template policy is not verified"
                    if connection.plan_role_setup_state == "VERIFICATION_FAILED"
                    else (
                        "role trust and current bounded policy profile were verified; the profile is rechecked before plan credentials are issued. This does not attest all effective AWS permissions, organization controls, resource policies, or plan-runner readiness"
                        if connection.plan_role_setup_state == "PROFILE_VERIFIED"
                        else (
                            "role trust and account identity were verified by an earlier version; reverify to check the current bounded policy profile"
                            if connection.plan_role_setup_state == "VERIFIED"
                            else "template is expected to install bounded Terraform metadata reads with an explicit deny outside the profile; setup is not yet verified"
                        )
                    )
                )
            ),
            "plan_role_policy_status": (self.plan_role_policy_status(connection)),
        }

    @staticmethod
    def plan_role_policy_status(connection: CloudConnection) -> str:
        """Report profile verification separately from full effective permissions."""
        if not connection.plan_role_arn:
            return "NOT_CONFIGURED"
        if connection.plan_role_setup_state == "PROFILE_VERIFIED":
            return "PROFILE_VERIFIED"
        if connection.plan_role_setup_state == "VERIFICATION_FAILED":
            return "VERIFICATION_FAILED"
        if connection.plan_role_setup_state == "VERIFIED":
            return "POLICY_UNATTESTED"
        return "EXPECTED_UNVERIFIED"

    @staticmethod
    def apply_role_setup_available(connection: CloudConnection) -> bool:
        """Display hint: the guarded deploy-role setup link can be offered.

        The role is verified for each exact plan by its permission preflight, so
        this cannot say whether it is installed; the setup call repeats every check.
        """
        return bool(
            connection.provider == "aws"
            and connection.connection_mode != ONE_STACK_CONNECTION_MODE
            and connection.setup_state == "VERIFIED"
            and connection.account_id
            and connection.discovery_role_arn
            and connection.external_id_secret_ref
            and not connection.execution_role_arn
            and connection.plan_role_arn
            == f"arn:aws:iam::{connection.account_id}:role/davdeployPlan-{connection.id}"
            and connection.plan_role_setup_state == "PROFILE_VERIFIED"
            and os.getenv("DAVDEPLOY_NOVA_APPLY_ROLE_SETUP_ENABLED", "false").lower() == "true"
            and os.getenv("DAVDEPLOY_NOVA_APPLY_BROKER_ROLE_ARN", "").strip()
            and os.getenv("DAVDEPLOY_NOVA_APPLY_ROLE_TEMPLATE_URL", "").strip()
        )

    @staticmethod
    def plan_role_setup_available(connection: CloudConnection) -> bool:
        """Tell the UI when the guarded plan-role setup action can be offered.

        This is only a customer-safe display hint. The setup operation repeats
        every check and remains the authorization boundary.
        """
        discovery_broker_role = os.getenv("DAVDEPLOY_DISCOVERY_BROKER_ROLE_ARN") or os.getenv(
            "DAVDEPLOY_CONTROL_PLANE_ROLE_ARN"
        )
        template_url = os.getenv("DAVDEPLOY_AWS_CONNECTION_TEMPLATE_URL", "").strip()
        return bool(
            connection.provider == "aws"
            and connection.setup_state == "VERIFIED"
            and connection.account_id
            and connection.discovery_role_arn
            and connection.external_id_secret_ref
            and not connection.execution_role_arn
            and not connection.plan_role_arn
            and connection.plan_role_setup_state == "NOT_CONFIGURED"
            and os.getenv("DAVDEPLOY_NOVA_PLAN_ROLE_VERIFY_ENABLED", "false").lower() == "true"
            and discovery_broker_role
            and template_url
        )

    def disconnect_cloud_connection(self, principal: Principal, connection_id: str) -> None:
        connection = self._cloud_connection(principal, connection_id)
        # Offboarding leaves DavDeploy holding nothing for the account: the ExternalId goes
        # first, so a failure keeps the connection and the disconnect can be repeated.
        secret_deleted = bool(connection.external_id_secret_ref)
        if connection.external_id_secret_ref:
            self.connection_secrets.delete_external_id(connection.external_id_secret_ref)
        self.db.query(CloudDiscoveryJob).filter(
            CloudDiscoveryJob.cloud_connection_id == connection.id
        ).delete(synchronize_session=False)
        self.db.query(StoredCloudInventorySnapshot).filter(
            StoredCloudInventorySnapshot.cloud_connection_id == connection.id
        ).delete(synchronize_session=False)
        self.db.delete(connection)
        self.audit(
            principal,
            "cloud_connection.disconnected",
            "cloud_connection",
            connection_id,
            {"credentials_stored": False, "external_id_deleted": secret_deleted},
        )
        self.db.commit()

    def _cloud_connection(self, principal: Principal, connection_id: str) -> CloudConnection:
        connection = self.db.get(CloudConnection, connection_id)
        if not connection or connection.organization_id != principal.organization_id:
            raise PermissionError("cloud connection not found in this organization")
        return connection

    def aws_quick_create_setup(
        self,
        principal: Principal,
        connection_id: str,
        account_id: str,
        access_mode: str = "discovery",
    ) -> dict[str, object]:
        """Generate a one-click AWS Console setup; it does not create AWS resources itself."""
        connection = self._cloud_connection(principal, connection_id)
        if access_mode == "nova-apply":
            return self._nova_apply_role_quick_create_setup(
                principal, connection, account_id
            )
        if access_mode == "connect":
            return self._connect_quick_create_setup(principal, connection, account_id)
        if access_mode == "plan-only":
            self._require_workspace_admin(principal)
            if connection.execution_role_arn:
                raise ValueError(
                    "plan-only setup requires a discovery-only connection without an execution role"
                )
            if os.getenv("DAVDEPLOY_NOVA_PLAN_ROLE_VERIFY_ENABLED", "false").lower() != "true":
                raise RuntimeError("Nova plan-role verification is disabled for this control plane")
        discovery_broker_role_arn = os.getenv("DAVDEPLOY_DISCOVERY_BROKER_ROLE_ARN")
        execution_broker_role_arn = os.getenv("DAVDEPLOY_EXECUTION_BROKER_ROLE_ARN")
        # Compatibility is intentionally temporary for pre-split hosted configurations.
        legacy_broker_role_arn = os.getenv("DAVDEPLOY_CONTROL_PLANE_ROLE_ARN")
        discovery_broker_role_arn = discovery_broker_role_arn or legacy_broker_role_arn
        execution_broker_role_arn = execution_broker_role_arn or legacy_broker_role_arn
        template_url = os.getenv("DAVDEPLOY_AWS_CONNECTION_TEMPLATE_URL")
        plan_role_arn = None
        if access_mode == "plan-only":
            if (
                connection.setup_state != "VERIFIED"
                or not connection.discovery_role_arn
                or not connection.external_id_secret_ref
                or connection.account_id != account_id
            ):
                raise ValueError(
                    "verify the existing discovery connection for this AWS account before adding a plan-only role"
                )
            if connection.plan_role_arn:
                raise ValueError(
                    "a plan-only setup has already been started for this connection; verify it or create a new connection"
                )
            external_id = self.connection_secrets.get_external_id(connection.external_id_secret_ref)
            plan_role_arn = f"arn:aws:iam::{account_id}:role/davdeployPlan-{connection.id}"
            stack_name = f"davdeploy-Plan-{connection.id}"
        else:
            if connection.plan_role_arn:
                raise ValueError(
                    "this connection has a plan-only role; create a new connection before rotating its ExternalId"
                )
            external_id = secrets.token_urlsafe(32)
            stack_name = f"davdeploy-Discovery-{connection.id[:8]}"
        if (
            not discovery_broker_role_arn
            or not template_url
            or (access_mode == "administrator-pilot" and not execution_broker_role_arn)
        ):
            raise RuntimeError(
                "AWS customer connection setup is not configured with a discovery broker role and hosted template"
            )
        discovery_role_arn = f"arn:aws:iam::{account_id}:role/davdeployDiscovery-{connection.id}"
        parameters = {
            "davdeployDiscoveryBrokerRoleArn": discovery_broker_role_arn,
            "davdeployExecutionBrokerRoleArn": execution_broker_role_arn or "unused",
            "AccessMode": access_mode,
            "ExternalId": external_id,
            "ConnectionId": connection.id,
        }
        quick_create_url = (
            "https://console.aws.amazon.com/cloudformation/home#/stacks/create/review?"
            + urlencode({"templateURL": template_url, "stackName": stack_name})
            + "&"
            + urlencode({f"param_{key}": value for key, value in parameters.items()})
        )
        if access_mode == "plan-only":
            connection.plan_role_arn = plan_role_arn
            connection.plan_role_setup_state = "SETUP_LINK_GENERATED"
        else:
            connection.account_id = account_id
            connection.discovery_role_arn = discovery_role_arn
            connection.execution_role_arn = (
                f"arn:aws:iam::{account_id}:role/davdeployExecution-{connection.id}"
                if access_mode == "administrator-pilot"
                else None
            )
            connection.external_id_secret_ref = self.connection_secrets.put_external_id(
                principal.organization_id, connection.id, external_id
            )
            # Do not retain a plaintext legacy value. Existing values require a new setup link.
            connection.external_id = None
            connection.setup_state = "SETUP_LINK_GENERATED"
        self.audit(
            principal,
            "cloud_connection.aws_quick_create_generated",
            "cloud_connection",
            connection.id,
            {
                "account_id": account_id,
                "stack_name": stack_name,
                "access_mode": access_mode,
                "template_published": bool(template_url),
            },
        )
        self.db.commit()
        return {
            "connection_id": connection.id,
            "account_id": account_id,
            "stack_name": stack_name,
            "template_path": "infrastructure/cloudformation/customer-discovery-role.yaml",
            "plan_role_arn": plan_role_arn,
            "plan_role_setup_state": connection.plan_role_setup_state,
            "quick_create_url": quick_create_url,
            "customer_steps": (
                [
                    "Open the AWS Quick Create link in the customer account already connected for discovery.",
                    "Review the template's bounded planning metadata reads. The control plane scopes each temporary plan session to the proposed resources and denies other actions.",
                    "Create the stack, then return to DavDeploy to verify plan-role trust, account identity, and the bounded policy profile; later profile changes are checked before plan credentials are issued, while full effective permissions remain outside this check.",
                ]
                if access_mode == "plan-only"
                else [
                    "Open the AWS Quick Create link.",
                    "Review the IAM roles and their permissions, then acknowledge IAM resource creation.",
                    "Create the stack, then return to davdeploy to verify the connection.",
                ]
            ),
            "boundary": (
                "This action only creates a setup link. The customer template grants bounded metadata reads, and each fixed Nova planner session adds a proposal-scoped explicit-deny policy. Profile verification checks current role trust and policy shape and repeats before plan credentials are issued; it does not attest every effective AWS permission layer."
                if access_mode == "plan-only"
                else "This action only creates a setup link. Discovery is read-only; administrator-pilot creates a separate execution role that can modify customer AWS resources after product approval."
            ),
        }

    def _connect_quick_create_setup(
        self, principal: Principal, connection: CloudConnection, account_id: str
    ) -> dict[str, object]:
        """One stack for a new connection: the discovery, plan and apply roles together.

        The customer opens one link and creates one stack; one verification then
        checks the discovery and plan roles, and the first plan's permission
        preflight checks the apply role. Each role comes from its own reviewed
        template, nested by URL, so the roles are the ones the separate links install.
        """
        self._require_workspace_admin(principal)
        if os.getenv("DAVDEPLOY_NOVA_PLAN_ROLE_VERIFY_ENABLED", "false").lower() != "true" or os.getenv(
            "DAVDEPLOY_NOVA_APPLY_ROLE_SETUP_ENABLED", "false"
        ).lower() != "true":
            raise RuntimeError("one-stack connection setup needs plan-role verification and apply-role onboarding")
        urls = {
            "connect": os.getenv("DAVDEPLOY_AWS_CONNECT_TEMPLATE_URL", "").strip(),
            "connection": os.getenv("DAVDEPLOY_AWS_CONNECTION_TEMPLATE_URL", "").strip(),
            "apply": os.getenv("DAVDEPLOY_NOVA_APPLY_ROLE_TEMPLATE_URL", "").strip(),
        }
        discovery_broker = (os.getenv("DAVDEPLOY_DISCOVERY_BROKER_ROLE_ARN") or os.getenv(
            "DAVDEPLOY_CONTROL_PLANE_ROLE_ARN") or "").strip()
        apply_broker = os.getenv("DAVDEPLOY_NOVA_APPLY_BROKER_ROLE_ARN", "").strip()
        if not all(urls.values()) or not discovery_broker or not apply_broker:
            raise RuntimeError("one-stack connection setup is not configured")
        if (
            connection.provider != "aws"
            or connection.setup_state == "VERIFIED"
            or connection.plan_role_arn
            or connection.execution_role_arn
        ):
            raise ValueError("one-stack setup is for a new connection; create a new connection for this account")
        external_id = secrets.token_urlsafe(32)
        stack_name = f"davdeploy-Connect-{connection.id}"
        parameters = {
            "davdeployDiscoveryBrokerRoleArn": discovery_broker,
            "davdeployApplyBrokerRoleArn": apply_broker,
            "ExternalId": external_id,
            "ConnectionId": connection.id,
            "ConnectionTemplateUrl": urls["connection"],
            "ApplyTemplateUrl": urls["apply"],
        }

        quick_create_url = (
            "https://console.aws.amazon.com/cloudformation/home#/stacks/create/review?"
            + urlencode({"templateURL": urls["connect"], "stackName": stack_name})
            + "&"
            + urlencode({f"param_{key}": value for key, value in parameters.items()})
        )
        plan_role_arn = f"arn:aws:iam::{account_id}:role/davdeployPlan-{connection.id}"
        connection.account_id = account_id
        connection.discovery_role_arn = f"arn:aws:iam::{account_id}:role/davdeployDiscovery-{connection.id}"
        connection.execution_role_arn = None
        connection.plan_role_arn = plan_role_arn
        connection.plan_role_setup_state = "SETUP_LINK_GENERATED"
        connection.external_id_secret_ref = self.connection_secrets.put_external_id(
            principal.organization_id, connection.id, external_id
        )
        connection.external_id = None
        connection.setup_state = "SETUP_LINK_GENERATED"
        # The deploy role is part of this stack: the separate deploy-role link would collide with it.
        connection.connection_mode = ONE_STACK_CONNECTION_MODE
        self.audit(
            principal,
            "cloud_connection.aws_quick_create_generated",
            "cloud_connection",
            connection.id,
            {"account_id": account_id, "stack_name": stack_name, "access_mode": "connect", "template_published": True},
        )
        self.db.commit()
        return {
            "connection_id": connection.id,
            "account_id": account_id,
            "stack_name": stack_name,
            "template_path": "infrastructure/cloudformation/customer-connect.yaml",
            "plan_role_arn": plan_role_arn,
            "plan_role_setup_state": connection.plan_role_setup_state,
            "apply_role_arn": f"arn:aws:iam::{account_id}:role/davdeployNovaApply-{connection.id}",
            "quick_create_url": quick_create_url,
            "customer_steps": [
                "Open the AWS Quick Create link in the account to connect, signed in with IAM permissions to create roles.",
                ("Review the three roles (read-only discovery, bounded planning reads, and the apply role limited "
                 "to DavDeploy-tagged resources and approved plans), acknowledge IAM resource creation, and create "
                 "the stack."),
                "Return to DavDeploy to verify the connection; the apply role is checked before each plan is approved.",
            ],
            "boundary": (
                "This action only creates a setup link. One stack installs the discovery, plan and apply roles from "
                "DavDeploy's reviewed templates; nothing deploys until a plan is reviewed and approved."
            ),
        }

    def _nova_apply_role_quick_create_setup(
        self, principal: Principal, connection: CloudConnection, account_id: str
    ) -> dict[str, object]:
        """Create a guarded setup link for a separate exact-plan apply role."""
        self._require_workspace_admin(principal)
        if os.getenv("DAVDEPLOY_NOVA_APPLY_ROLE_SETUP_ENABLED", "false").lower() != "true":
            raise RuntimeError("Nova apply-role onboarding is disabled for this control plane")
        broker_role_arn = os.getenv("DAVDEPLOY_NOVA_APPLY_BROKER_ROLE_ARN", "").strip()
        template_url = os.getenv("DAVDEPLOY_NOVA_APPLY_ROLE_TEMPLATE_URL", "").strip()
        if not broker_role_arn or not template_url:
            raise RuntimeError("Nova apply-role onboarding is not configured")
        if connection.connection_mode == ONE_STACK_CONNECTION_MODE:
            raise ValueError(
                "this connection's deploy role is part of its one-stack setup; update that stack instead"
            )
        if (
            connection.provider != "aws"
            or connection.setup_state != "VERIFIED"
            or connection.account_id != account_id
            or not connection.discovery_role_arn
            or not connection.external_id_secret_ref
            or connection.execution_role_arn
        ):
            raise ValueError(
                "Nova apply-role setup requires a verified discovery-only connection for this account"
            )
        expected_plan_role_arn = (
            f"arn:aws:iam::{account_id}:role/davdeployPlan-{connection.id}"
        )
        if (
            connection.plan_role_arn != expected_plan_role_arn
            or connection.plan_role_setup_state != "PROFILE_VERIFIED"
        ):
            raise ValueError(
                "verify the exact plan-only role profile before setting up the separate apply role"
            )
        external_id = self.connection_secrets.get_external_id(
            connection.external_id_secret_ref
        )
        if not isinstance(external_id, str) or not external_id:
            raise RuntimeError("the verified AWS connection external ID is unavailable")

        role_arn = f"arn:aws:iam::{account_id}:role/davdeployNovaApply-{connection.id}"
        stack_name = f"davdeploy-NovaApply-{connection.id}"
        parameters = {
            "davdeployApplyBrokerRoleArn": broker_role_arn,
            "ExternalId": external_id,
            "ConnectionId": connection.id,
        }
        quick_create_url = (
            "https://console.aws.amazon.com/cloudformation/home#/stacks/create/review?"
            + urlencode({"templateURL": template_url, "stackName": stack_name})
            + "&"
            + urlencode({f"param_{key}": value for key, value in parameters.items()})
        )
        self.audit(
            principal,
            "cloud_connection.nova_apply_role_setup_link_generated",
            "cloud_connection",
            connection.id,
            {"account_id": account_id, "stack_name": stack_name},
        )
        self.db.commit()
        return {
            "connection_id": connection.id,
            "account_id": account_id,
            "stack_name": stack_name,
            "template_path": "infrastructure/cloudformation/customer-nova-apply-role.yaml",
            "apply_role_arn": role_arn,
            "quick_create_url": quick_create_url,
            "customer_steps": [
                "Open the AWS Quick Create link for the already verified account.",
                "Review the dedicated exact-plan apply role and its fixed S3, SQS, and DynamoDB permission ceiling before acknowledging IAM resource creation.",
                "Create the stack, then return to DavDeploy; apply credentials remain unavailable until the role profile and each exact approved plan are verified.",
            ],
            "boundary": (
                "This action only creates a no-store setup link. The customer must review and create the role in AWS. The role is limited to the checked-in action ceiling and a per-plan STS session policy for supported resources; unsupported plans fail closed. This profile check is not complete effective-permissions attestation, and apply remains disabled by default."
            ),
        }

    def aws_existing_role_setup(
        self,
        principal: Principal,
        connection_id: str,
        account_id: str,
        discovery_role_arn: str,
        execution_role_arn: str | None = None,
    ) -> dict[str, object]:
        """Attach customer-managed roles; verification later proves the trust and permissions."""
        connection = self._cloud_connection(principal, connection_id)
        prefix = f"arn:aws:iam::{account_id}:role/"
        if not discovery_role_arn.startswith(prefix) or (
            execution_role_arn and not execution_role_arn.startswith(prefix)
        ):
            raise ValueError("role ARN must belong to the selected AWS account")
        external_id = secrets.token_urlsafe(32)
        connection.account_id = account_id
        connection.discovery_role_arn = discovery_role_arn
        connection.execution_role_arn = execution_role_arn
        # A manual role setup rotates the connection ExternalId. A prior
        # CloudFormation plan role would keep the old trust token, so stop
        # advertising it as usable rather than reusing stale trust metadata.
        connection.plan_role_arn = None
        connection.plan_role_setup_state = "NOT_CONFIGURED"
        connection.external_id_secret_ref = self.connection_secrets.put_external_id(
            principal.organization_id, connection.id, external_id
        )
        connection.external_id = None
        connection.setup_state = "EXISTING_ROLE_CONFIGURED"
        self.audit(
            principal,
            "cloud_connection.aws_existing_role_attached",
            "cloud_connection",
            connection.id,
            {"account_id": account_id, "execution_role_configured": bool(execution_role_arn)},
        )
        self.db.commit()
        return {
            "connection_id": connection.id,
            "external_id": external_id,
            "verification_required": True,
            "deployment_permission": "pending verification"
            if execution_role_arn
            else "not granted",
        }

    def queue_aws_connection_verification(
        self, principal: Principal, connection_id: str, region: str
    ) -> CloudDiscoveryJob:
        connection = self._cloud_connection(principal, connection_id)
        if not all(
            [
                connection.account_id,
                connection.discovery_role_arn,
                connection.external_id_secret_ref,
            ]
        ):
            raise ValueError("generate a new AWS setup link before verifying this connection")
        if os.getenv("DAVDEPLOY_AWS_LIVE_DISCOVERY_ENABLED", "false").lower() != "true":
            raise RuntimeError("live AWS discovery is not enabled for this control-plane process")
        job = CloudDiscoveryJob(
            organization_id=principal.organization_id,
            cloud_connection_id=connection.id,
            requester_subject=principal.subject,
            region=region,
            state="QUEUED",
            result={"operation": "READ_ONLY_AWS_DISCOVERY"},
        )
        self.db.add(job)
        self.db.flush()
        self.audit(
            principal,
            "cloud_connection.aws_verification_queued",
            "cloud_discovery_job",
            job.id,
            {"connection_id": connection.id, "region": region},
        )
        self.db.commit()
        self._wake_worker("aws_connection_verification", job.id)
        return job

    def cloud_discovery_job(
        self, principal: Principal, connection_id: str, job_id: str
    ) -> CloudDiscoveryJob:
        job = self.db.get(CloudDiscoveryJob, job_id)
        if (
            not job
            or job.organization_id != principal.organization_id
            or job.cloud_connection_id != connection_id
        ):
            raise PermissionError("cloud discovery job not found in this organization")
        return job

    def verify_aws_connection(
        self,
        principal: Principal,
        connection_id: str,
        region: str,
        discovery: StsAwsDiscovery | None = None,
    ) -> StoredCloudInventorySnapshot:
        """Assume only the per-customer read-only role and store no credentials."""
        connection = self._cloud_connection(principal, connection_id)
        if not all(
            [
                connection.account_id,
                connection.discovery_role_arn,
                connection.external_id_secret_ref,
            ]
        ):
            raise ValueError("generate a new AWS setup link before verifying this connection")
        if os.getenv("DAVDEPLOY_AWS_LIVE_DISCOVERY_ENABLED", "false").lower() != "true":
            raise RuntimeError("live AWS discovery is not enabled for this control-plane process")
        if (
            connection.plan_role_arn
            and os.getenv("DAVDEPLOY_NOVA_PLAN_ROLE_VERIFY_ENABLED", "false").lower() != "true"
        ):
            raise RuntimeError("Nova plan-role verification is disabled for this control plane")
        external_id = self.connection_secrets.get_external_id(connection.external_id_secret_ref)
        discovery = discovery or StsAwsDiscovery()
        snapshot = discovery.verify(
            connection.id, connection.discovery_role_arn, external_id, region
        )
        discovered_account = next(
            (
                item.removeprefix("aws-account:")
                for item in snapshot.approved_resources
                if item.startswith("aws-account:")
            ),
            None,
        )
        if discovered_account != connection.account_id:
            raise PermissionError("assumed AWS role belongs to a different account")
        execution_verified = False
        if connection.execution_role_arn:
            execution_account = discovery.verify_execution_role(
                connection.id, connection.execution_role_arn, external_id, region
            )
            if execution_account != connection.account_id:
                raise PermissionError("assumed execution role belongs to a different account")
            execution_verified = True
        plan_role_verified = False
        plan_role_profile: dict[str, str] | None = None
        if connection.plan_role_arn:
            try:
                plan_result = discovery.verify_plan_role(
                    connection.id, connection.plan_role_arn, external_id, region
                )
            except Exception:
                connection.plan_role_setup_state = "VERIFICATION_FAILED"
                self.db.commit()
                raise
            plan_account = getattr(plan_result, "account_id", None)
            if plan_account is None:
                plan_account = plan_result
            profile_version = getattr(plan_result, "version", None)
            profile_sha256 = getattr(plan_result, "sha256", None)
            if profile_version and profile_sha256:
                plan_role_profile = {
                    "version": str(profile_version),
                    "sha256": str(profile_sha256),
                }
            if not plan_role_profile:
                connection.plan_role_setup_state = "VERIFICATION_FAILED"
                self.db.commit()
                raise PermissionError("customer plan role profile was not verified")
            if plan_account != connection.account_id:
                connection.plan_role_setup_state = "VERIFICATION_FAILED"
                self.db.commit()
                raise PermissionError("assumed plan role belongs to a different account")
            connection.plan_role_setup_state = "PROFILE_VERIFIED"
            plan_role_verified = True
        connection.setup_state = "VERIFIED"
        self.audit(
            principal,
            "cloud_connection.aws_verified",
            "cloud_connection",
            connection.id,
            {
                "account_id": connection.account_id,
                "region": region,
                "provenance": snapshot.provenance,
                "execution_role_verified": execution_verified,
                "plan_role_verified": plan_role_verified,
                "plan_role_permissions_attested": False,
                "plan_role_policy_profile_verified": bool(plan_role_profile),
                "plan_role_policy_profile_version": (
                    plan_role_profile["version"] if plan_role_profile else None
                ),
                "plan_role_policy_profile_sha256": (
                    plan_role_profile["sha256"] if plan_role_profile else None
                ),
            },
        )
        self.db.commit()
        snapshot_document = snapshot.model_dump(mode="json")
        if plan_role_profile:
            snapshot_document["plan_role_policy_profile"] = plan_role_profile
        return self.record_cloud_inventory_snapshot(
            principal,
            connection.id,
            region,
            snapshot.provenance,
            snapshot.discovered_at,
            snapshot_document,
        )

    def run_next_discovery_job(self) -> bool:
        """Process one durable read-only discovery job; no cloud mutation occurs here."""
        job = self.db.scalar(
            select(CloudDiscoveryJob)
            .where(CloudDiscoveryJob.state == "QUEUED")
            .order_by(CloudDiscoveryJob.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if not job:
            return False
        job.state = "RUNNING"
        job.attempts += 1
        self.db.commit()
        principal = Principal(job.requester_subject, job.organization_id, "developer")
        try:
            snapshot = self.verify_aws_connection(principal, job.cloud_connection_id, job.region)
            job.state = "SUCCEEDED"
            job.result = {"snapshot_id": snapshot.id, "provenance": snapshot.provenance}
            job.error = None
            self.audit(
                principal,
                "cloud_connection.aws_verification_succeeded",
                "cloud_discovery_job",
                job.id,
                {"connection_id": job.cloud_connection_id, "snapshot_id": snapshot.id},
            )
        except Exception as error:  # noqa: BLE001 - worker records bounded provider failures safely.
            job.state = "FAILED"
            job.error = str(error)[:300]
            job.result = {}
            self.audit(
                principal,
                "cloud_connection.aws_verification_failed",
                "cloud_discovery_job",
                job.id,
                {"connection_id": job.cloud_connection_id, "reason": job.error},
            )
        self.db.commit()
        return True

    def record_cloud_inventory_snapshot(
        self,
        principal: Principal,
        connection_id: str,
        region: str,
        provenance: str,
        captured_at,
        snapshot: dict[str, Any],
    ) -> StoredCloudInventorySnapshot:
        """Persist metadata discovered through STS; credential material is never accepted."""
        connection = self._cloud_connection(principal, connection_id)
        stored = StoredCloudInventorySnapshot(
            organization_id=principal.organization_id,
            cloud_connection_id=connection.id,
            region=region,
            provenance=provenance,
            captured_at=captured_at,
            snapshot=snapshot,
        )
        self.db.add(stored)
        self.db.flush()
        self.audit(
            principal,
            "cloud_inventory.snapshot_recorded",
            "cloud_inventory_snapshot",
            stored.id,
            {"connection_id": connection.id, "region": region, "provenance": provenance},
        )
        self.db.commit()
        return stored

    def cloud_inventory_snapshots(
        self, principal: Principal, connection_id: str
    ) -> list[StoredCloudInventorySnapshot]:
        connection = self.db.get(CloudConnection, connection_id)
        if not connection or connection.organization_id != principal.organization_id:
            raise PermissionError("cloud connection not found in this organization")
        return list(
            self.db.scalars(
                select(StoredCloudInventorySnapshot)
                .where(
                    StoredCloudInventorySnapshot.organization_id == principal.organization_id,
                    StoredCloudInventorySnapshot.cloud_connection_id == connection_id,
                )
                .order_by(StoredCloudInventorySnapshot.captured_at.desc())
            )
        )

    def disconnect_project_repository(self, principal: Principal, project_id: str) -> None:
        project = self._project(principal, project_id)
        self.db.query(RepositoryConnection).filter(
            RepositoryConnection.project_id == project.id,
            RepositoryConnection.organization_id == principal.organization_id,
        ).delete(synchronize_session=False)
        project.repository_url = None
        self.audit(principal, "repository.disconnected", "project", project.id, {})
        self.db.commit()

    def repository_discovery(self, principal: Principal, project_id: str) -> dict[str, Any]:
        project = self._project(principal, project_id)
        if not project.repository_url:
            raise ValueError("project has no repository connection")
        installation_id = self.github_app.installation_for_repository(
            principal.organization_id, project.repository_url
        )
        connection = self.db.scalar(
            select(RepositoryConnection).where(RepositoryConnection.project_id == project.id)
        )
        selected_branch = connection.selected_branch if connection else None
        self.admit_subscription_operation(
            principal,
            "repository_analyses",
            f"repository-analysis:{uuid.uuid4()}",
        )
        repository_name = PublicGitHubRepositoryReader.repository_name(project.repository_url)
        if self.github_app.simulated:
            # The offline fixture installation holds only example/ repositories.
            authorized = repository_name.lower().startswith("example/") or repository_name.lower() in {
                item.full_name.lower() for item in self.github.repositories(str(installation_id))
            }
        else:
            # Only an installation this workspace connected, and only repositories its
            # authorizing GitHub user could reach; anything else is read as public.
            authorized = installation_id is not None
        if authorized and installation_id is not None:
            analysis = self.github.analyze_repository(
                installation_id, project.repository_url, selected_branch
            )
            metadata = self.github.inspect_repository(
                installation_id, project.repository_url, selected_branch
            )
            execution = getattr(self.github, "execution", "SIMULATED")
        else:
            try:
                analysis = self.public_github.analyze_repository(
                    project.repository_url, selected_branch
                )
                metadata = self.public_github.inspect_repository(project.repository_url)
            except HTTPError as error:
                raise ValueError("public GitHub repository is unavailable") from error
            execution = self.public_github.execution
        stored = StoredRepositoryAnalysis(
            organization_id=principal.organization_id,
            project_id=project.id,
            repository_url=project.repository_url,
            selected_branch=analysis.selected_branch,
            execution=execution,
            analysis=self._repository_analysis_payload(analysis),
        )
        stored.analysis["compatibility"] = assess_repository_compatibility(stored.analysis)
        self.db.add(stored)
        self.audit(
            principal,
            "repository.analyzed",
            "project",
            project.id,
            {
                "provider": metadata.provider,
                "repository": metadata.repository,
                "branch": analysis.selected_branch,
                "execution": execution,
                "manifests": list(analysis.manifests),
            },
        )
        self.db.commit()
        return metadata.__dict__ | {
            "execution": execution,
            "selected_branch": analysis.selected_branch,
            "compatibility": stored.analysis["compatibility"],
            "analysis": stored.analysis,
        }

    @staticmethod
    def _repository_analysis_payload(analysis: object) -> dict[str, Any]:
        payload = analysis.__dict__.copy()
        for key, value in payload.items():
            if isinstance(value, tuple):
                payload[key] = list(value)
        return payload

    def _require_supported_repository(
        self, principal: Principal, project: Project, repository_url: str | None
    ) -> StoredRepositoryAnalysis | None:
        analysis = self.latest_repository_analysis(principal, project.id)
        if (
            repository_url
            and analysis is None
            and project.repository_url == repository_url
            and getattr(self.github, "execution", None) == "SIMULATED"
        ):
            # Deterministic fixture mode remains convenient for offline API demos.
            self.repository_discovery(principal, project.id)
            analysis = self.latest_repository_analysis(principal, project.id)
        if not repository_url:
            return analysis
        if analysis is None or analysis.repository_url != repository_url:
            raise ValueError("Check the selected GitHub repository before creating a deployment plan.")
        compatibility = assess_repository_compatibility(analysis.analysis)
        if compatibility["status"] != "SUPPORTED_LAYOUT_FOUND":
            raise ValueError(
                "This repository does not match a supported root application layout. "
                "Use a root Dockerfile, index.py, index.html, or package.json with a build script."
            )
        return analysis

    def _verified_repository_commit(
        self,
        analysis: dict[str, Any],
        repository_url: str,
        branch: str,
        requested_commit: str | None = None,
        *,
        allow_new_commit: bool = False,
    ) -> str:
        approved_commit = analysis.get("source_commit")
        if approved_commit is not None:
            approved_commit = str(approved_commit).lower()
            if not re.fullmatch(r"[a-f0-9]{40}", approved_commit):
                raise ValueError("approved repository analysis has no immutable source commit")
            if (
                requested_commit is not None
                and requested_commit.lower() != approved_commit
                and not allow_new_commit
            ):
                raise ValueError("requested source commit differs from the approved repository analysis")
            if requested_commit is None:
                requested_commit = approved_commit
        if requested_commit is not None:
            candidate = requested_commit.lower()
        else:
            try:
                candidate = self._resolve_public_commit(repository_url, branch)
            except (HTTPError, ValueError) as error:
                raise ValueError(
                    "the selected source commit is not readable from the connected repository"
                ) from error
        if not re.fullmatch(r"[a-f0-9]{40}", candidate):
            raise ValueError("GitHub did not verify the requested source commit")
        return candidate

    def latest_repository_analysis(
        self, principal: Principal, project_id: str
    ) -> StoredRepositoryAnalysis | None:
        project = self._project(principal, project_id)
        return self.db.scalar(
            select(StoredRepositoryAnalysis)
            .where(
                StoredRepositoryAnalysis.organization_id == principal.organization_id,
                StoredRepositoryAnalysis.project_id == project.id,
            )
            .order_by(StoredRepositoryAnalysis.created_at.desc())
            .limit(1)
        )

    def desired_state_publication(
        self, principal: Principal, project_id: str, plan_id: str
    ) -> dict[str, object]:
        """Shape a reviewed desired-state PR without contacting GitHub."""
        project = self._project(principal, project_id)
        plan = self._plan(principal, plan_id)
        if plan.action != PlanAction.DEPLOY or plan.state != LifecycleState.APPROVED:
            raise ValueError("only an approved deployment plan can publish desired state")
        intent = self._intent(principal, plan.intent_id)
        if intent.project_id != project.id or not project.repository_url:
            raise PermissionError("plan does not belong to a repository-connected project")
        publication = self.github.publish_reviewed_desired_state(
            "fixture-installation",
            project.repository_url,
            f"davdeploy/{plan.id}.json",
            json.dumps(plan.payload, sort_keys=True),
        )
        self.audit(
            principal,
            "gitops.desired_state_contract_created",
            "deployment_plan",
            plan.id,
            {"profile": plan.payload["architecture"]["profile"]},
        )
        self.db.commit()
        return publication.__dict__ | {
            "execution": "SIMULATED",
            "profile": plan.payload["architecture"]["profile"],
        }

    def create_desired_state_publication_for_revision(
        self, principal: Principal, revision_id: str, provided_digest: str
    ) -> dict[str, Any]:
        """Create a fixture reviewed-PR publication for an approved customer plan.

        This is the product contract for later GitHub writes. It persists the
        package and PR state locally, but the current adapter still returns a
        fixture URL and never contacts GitHub.
        """
        revision, infrastructure_plan, source_deployment = self._approved_customer_revision(
            principal, revision_id
        )
        if (
            revision.content_digest != provided_digest
            or plan_hash(revision.content) != provided_digest
        ):
            raise ValueError("stale desired-state publication: approved digest changed")
        project = self._project(principal, infrastructure_plan.project_id)
        content = revision.content
        application = content.get("application_analysis") or {}
        repository_url = application.get("repository")
        branch = application.get("branch")
        if not repository_url or not branch:
            raise ValueError("approved plan has no selected repository and branch")
        repository_connection = self.db.scalar(
            select(RepositoryConnection).where(
                RepositoryConnection.organization_id == principal.organization_id,
                RepositoryConnection.project_id == project.id,
                RepositoryConnection.repository_url == repository_url,
            )
        )
        if repository_connection is None:
            raise ValueError("selected repository is no longer connected to this project")
        if (
            repository_connection.selected_branch
            and repository_connection.selected_branch != branch
        ):
            raise ValueError("selected repository branch changed after approval")
        self.github_app.assert_publishable(principal)
        existing = self.db.scalar(
            select(DesiredStatePublication).where(
                DesiredStatePublication.organization_id == principal.organization_id,
                DesiredStatePublication.revision_id == revision.id,
                DesiredStatePublication.content_digest == revision.content_digest,
            )
        )
        if existing:
            return self._desired_state_publication_payload(existing)
        package = self._desired_state_package(
            revision=revision,
            infrastructure_plan=infrastructure_plan,
            source_deployment=source_deployment,
            repository_url=str(repository_url),
            branch=str(branch),
        )
        installation_id = self.github_app.require_installation_for_repository(
            principal.organization_id, str(repository_url)
        )
        publication = self.github.publish_reviewed_desired_state(
            installation_id,
            str(repository_url),
            f"davdeploy/{revision.id}/desired-state-package.json",
            json.dumps(package, sort_keys=True),
        )
        stored = DesiredStatePublication(
            organization_id=principal.organization_id,
            revision_id=revision.id,
            project_id=project.id,
            repository_url=str(repository_url),
            branch=str(branch),
            state="PUBLISHED",
            publication_url=publication.pull_request_url,
            required_checks={"checks": list(publication.required_checks)},
            package=package,
            content_digest=revision.content_digest,
            created_by_subject=principal.subject,
        )
        self.db.add(stored)
        self.db.flush()
        self.audit(
            principal,
            "desired_state.fixture_pr_published",
            "desired_state_publication",
            stored.id,
            {
                "revision_id": revision.id,
                "digest": revision.content_digest,
                "profile": package["profile"],
                "state": stored.state,
                "boundary": (
                    "reviewed desired-state PR only; davdeploy cannot merge or deploy "
                    "from this publication"
                ),
            },
        )
        self.db.commit()
        return self._desired_state_publication_payload(stored)

    def update_desired_state_publication_state(
        self,
        principal: Principal,
        revision_id: str,
        publication_id: str,
        *,
        content_digest: str,
        state: str,
    ) -> dict[str, Any]:
        """Record local fixture PR/check state for the approved desired-state package.

        This models a human-reviewed PR/check result in local mode. It never
        writes GitHub, never merges, and never deploys.
        """
        if not self._is_workspace_administrator(principal):
            raise PermissionError(
                "only a workspace administrator can update fixture PR review state"
            )
        revision, _, _ = self._approved_customer_revision(principal, revision_id)
        if (
            revision.content_digest != content_digest
            or plan_hash(revision.content) != content_digest
        ):
            raise ValueError("stale desired-state state update: approved digest changed")
        publication = self.db.get(DesiredStatePublication, publication_id)
        if (
            publication is None
            or publication.organization_id != principal.organization_id
            or publication.revision_id != revision.id
            or publication.content_digest != revision.content_digest
        ):
            raise PermissionError("desired-state publication not found for this approved revision")
        allowed = {
            "PUBLISHED": {"CHECKS_PENDING", "CHECKS_PASSED", "CLOSED"},
            "CHECKS_PENDING": {"CHECKS_PASSED", "CLOSED"},
            "CHECKS_PASSED": {"CLOSED"},
            "CLOSED": set(),
            "MERGED": set(),
        }
        if state not in allowed.get(publication.state, set()):
            raise ValueError(f"cannot change fixture PR state from {publication.state} to {state}")
        publication.state = state
        self.audit(
            principal,
            "desired_state.fixture_pr_state_recorded",
            "desired_state_publication",
            publication.id,
            {
                "revision_id": revision.id,
                "digest": revision.content_digest,
                "state": publication.state,
                "boundary": "local fixture PR/check state only; no GitHub write, merge or deployment",
            },
        )
        self.db.commit()
        return self._desired_state_publication_payload(publication)

    def _desired_state_package(
        self,
        *,
        revision: InfrastructurePlanRevision,
        infrastructure_plan: InfrastructurePlan,
        source_deployment: DeploymentPlan,
        repository_url: str,
        branch: str,
    ) -> dict[str, Any]:
        content = revision.content
        profile_name = content["summary"]["selected_profile"]
        profile = execution_profile(profile_name)
        target = content.get("target") or {}
        observability = content.get("observability") or {}
        common = {
            "revision_id": revision.id,
            "plan_id": infrastructure_plan.id,
            "source_deployment_plan_id": source_deployment.id,
            "approved_digest": revision.content_digest,
            "profile": profile_name,
            "repository": repository_url,
            "branch": branch,
            "target": target,
            "required_tags": {
                "ManagedBy": "davdeploy",
                "davdeployPlanDigest": revision.content_digest,
                "davdeployProjectId": infrastructure_plan.project_id,
            },
            "observability": observability,
            "execution_boundary": (
                "Desired-state fixture only. It requires human PR review and does not apply "
                "Terraform, merge GitHub changes or deploy cloud resources."
            ),
        }
        contract = {
            "kind": "davdeploy.desired-state-package.v1",
            **common,
            "delivery": {
                "kind": profile.delivery_kind,
                "terraform_boundary": profile.terraform_boundary,
                "gitops_boundary": profile.gitops_boundary,
                "kubernetes_boundary": profile.kubernetes_boundary,
            },
            "files": [
                {
                    "path": "davdeploy/approved-plan.json",
                    "purpose": "Exact approved customer-plan revision and digest binding.",
                    "content": {
                        "revision_id": revision.id,
                        "digest": revision.content_digest,
                        "content": content,
                    },
                },
                {
                    "path": f"infrastructure/{profile_name}/contract.json",
                    "purpose": f"Profile-specific {profile.delivery_kind} deployment contract.",
                    "content": self._profile_desired_state_contract(profile_name, common),
                },
                {
                    "path": "davdeploy/README.md",
                    "purpose": "Human review note for the fixture PR.",
                    "content": (
                        "# davdeploy desired state\n\n"
                        "This fixture package is generated from an approved plan. "
                        "It is not applied, merged, or executed by davdeploy."
                    ),
                },
            ],
            "pr_state_model": [
                "NOT_CREATED",
                "READY_TO_PUBLISH",
                "PUBLISHED",
                "CHECKS_PENDING",
                "CHECKS_PASSED",
                "MERGED",
                "CLOSED",
            ],
            "merge_boundary": "davdeploy records PR state but never merges customer code or desired state.",
        }
        return contract

    @staticmethod
    def _profile_desired_state_contract(
        profile_name: str, common: dict[str, Any]
    ) -> dict[str, Any]:
        if profile_name == "aws-app-runner":
            return {
                "profile": profile_name,
                "resources": [
                    "aws_apprunner_service",
                    "aws_iam_role",
                    "aws_secretsmanager_secret_reference",
                ],
                "source": "container image or repository source resolved by a later reviewed pipeline",
                "networking": "managed HTTPS ingress with private data/service boundaries where supported",
                "monitoring": common["observability"],
                "tags": common["required_tags"],
            }
        if profile_name == "aws-ecs-fargate":
            return {
                "profile": profile_name,
                "resources": [
                    "aws_ecs_service",
                    "aws_ecs_task_definition",
                    "aws_lb",
                    "aws_iam_role",
                ],
                "source": "immutable image digest from an approved build",
                "networking": "private subnets with narrowly scoped load balancer ingress when required",
                "monitoring": common["observability"],
                "tags": common["required_tags"],
            }
        if profile_name == "aws-eks-governed":
            return {
                "profile": profile_name,
                "resources": ["helm_release", "kubernetes_namespace", "argocd_application"],
                "gitops": "reviewed desired state only; Argo observes after human merge",
                "kubernetes_required": True,
                "monitoring": common["observability"],
                "tags": common["required_tags"],
            }
        return {
            "profile": profile_name,
            "resources": ["profile_specific_contract_pending"],
            "monitoring": common["observability"],
            "tags": common["required_tags"],
            "boundary": "Profile is recognized by the planner but cloud rendering remains plan-only.",
        }

    @staticmethod
    def _desired_state_publication_payload(publication: DesiredStatePublication) -> dict[str, Any]:
        return {
            "id": publication.id,
            "revision_id": publication.revision_id,
            "repository_url": publication.repository_url,
            "branch": publication.branch,
            "state": publication.state,
            "publication_url": publication.publication_url,
            "required_checks": publication.required_checks.get("checks", []),
            "package": publication.package,
            "content_digest": publication.content_digest,
            "created_by_subject": publication.created_by_subject,
            "created_at": publication.created_at.isoformat() if publication.created_at else None,
            "execution": (
                "SIMULATED_FIXTURE_PR"
                if str(publication.publication_url or "").startswith("fixture-pr://")
                else "EXECUTED_GITHUB_PR_CREATED"
            ),
            "merge_boundary": "davdeploy never merges the desired-state PR itself.",
        }

    def create_terraform_plan_render_for_revision(
        self, principal: Principal, revision_id: str, provided_digest: str
    ) -> dict[str, Any]:
        """Generate a plan-only, revision-bound Terraform contract.

        This is a renderer, not an executor. It persists deterministic module
        inputs and file previews for human review and offline validation. It
        never returns an apply command and it never calls AWS.
        """
        revision, infrastructure_plan, source_deployment = self._approved_customer_revision(
            principal, revision_id
        )
        if (
            revision.content_digest != provided_digest
            or plan_hash(revision.content) != provided_digest
        ):
            raise ValueError("stale Terraform render request: approved digest changed")
        content = revision.content
        profile_name = str(content.get("summary", {}).get("selected_profile") or "")
        project = self._project(principal, infrastructure_plan.project_id)
        application = content.get("application_analysis") or {}
        target = content.get("target") or {}
        repository_url = application.get("repository")
        branch = application.get("branch")
        if not repository_url or not branch:
            raise ValueError("approved plan has no selected repository and branch")
        if target.get("provider") != "aws" or not target.get("region"):
            raise ValueError("approved plan has no AWS target region")
        repository_connection = self.db.scalar(
            select(RepositoryConnection).where(
                RepositoryConnection.organization_id == principal.organization_id,
                RepositoryConnection.project_id == project.id,
                RepositoryConnection.repository_url == repository_url,
            )
        )
        if repository_connection is None:
            raise ValueError("selected repository is no longer connected to this project")
        if (
            repository_connection.selected_branch
            and repository_connection.selected_branch != branch
        ):
            raise ValueError("selected repository branch changed after approval")
        existing = self.db.scalar(
            select(TerraformPlanRender).where(
                TerraformPlanRender.organization_id == principal.organization_id,
                TerraformPlanRender.revision_id == revision.id,
                TerraformPlanRender.content_digest == revision.content_digest,
                TerraformPlanRender.profile == profile_name,
            )
        )
        if existing:
            return self._terraform_plan_render_payload(existing)
        if profile_name == "aws-app-runner":
            render = self._app_runner_terraform_contract(
                revision=revision,
                infrastructure_plan=infrastructure_plan,
                source_deployment=source_deployment,
                repository_url=str(repository_url),
                branch=str(branch),
            )
        else:
            render = self._nova_terraform_contract(
                principal=principal,
                revision=revision,
                infrastructure_plan=infrastructure_plan,
                source_deployment=source_deployment,
                repository_url=str(repository_url),
                branch=str(branch),
            )
        stored = TerraformPlanRender(
            organization_id=principal.organization_id,
            revision_id=revision.id,
            project_id=project.id,
            profile=profile_name,
            state="PLAN_ONLY_NOT_APPLIED",
            terraform_root=render["terraform_root"],
            module_path=render["module_path"],
            render=render,
            content_digest=revision.content_digest,
            created_by_subject=principal.subject,
        )
        self.db.add(stored)
        self.db.flush()
        self.audit(
            principal,
            "terraform.plan_only_contract_rendered",
            "terraform_plan_render",
            stored.id,
            {
                "revision_id": revision.id,
                "digest": revision.content_digest,
                "profile": profile_name,
                "status": stored.state,
                "boundary": "plan-only Terraform contract; no plan/apply/destroy command executed",
            },
        )
        self.db.commit()
        return self._terraform_plan_render_payload(stored)

    def _nova_terraform_contract(
        self,
        *,
        principal: Principal,
        revision: InfrastructurePlanRevision,
        infrastructure_plan: InfrastructurePlan,
        source_deployment: DeploymentPlan,
        repository_url: str,
        branch: str,
    ) -> dict[str, Any]:
        """Render a Nova resource graph without making it executable.

        The generated JSON is deliberately stored only in the immutable render
        record.  No apply path accepts this render until a future runner adds
        provider-schema validation, policy evaluation and saved-plan binding.
        """
        target = revision.content.get("target") or {}
        profile_name = str(revision.content.get("summary", {}).get("selected_profile") or "")
        profile = execution_profile(profile_name)
        tenant = TenantScope(
            organization_id=principal.organization_id,
            workspace_id=principal.organization_id,
            project_id=infrastructure_plan.project_id,
            actor_id=principal.subject,
        )
        try:
            generated = self.terraform_generator.generate(
                approved_plan=revision.content,
                tenant=tenant,
                source_revision=revision.id,
            )
        except NovaTerraformGenerationFailed as error:
            self._record_model_usage(
                principal,
                {
                    "request_id": None,
                    "provider": "bedrock",
                    "model": self.terraform_generator.model_id,
                    "prompt_version": NOVA_TERRAFORM_PROMPT_VERSION,
                    "usage": error.usage.model_dump(mode="json"),
                    "attempt_count": error.attempt_count,
                    "retry_count": error.usage.retry_count,
                    "latency_ms": error.usage.latency_ms,
                    "measured_at": error.usage.measured_at.isoformat(),
                    "estimated_cost_usd": error.usage.estimated_cost_usd,
                    "failure": "generation_failed",
                    "evidence": [_model_evidence_summary(item) for item in error.evidence],
                },
            )
            self.db.commit()
            raise
        response = generated.response
        self._record_model_usage(
            principal,
            {
                "request_id": response.request.request_id,
                "provider": response.request.provider,
                "model": response.request.model,
                "prompt_version": response.request.prompt_version,
                "usage": response.usage.model_dump(mode="json") if response.usage else {},
                "attempt_count": (response.usage.retry_count + 1) if response.usage else 1,
                "retry_count": response.usage.retry_count if response.usage else 0,
                "latency_ms": response.usage.latency_ms if response.usage else None,
                "measured_at": (response.usage.measured_at.isoformat() if response.usage else None),
                "estimated_cost_usd": (
                    response.usage.estimated_cost_usd if response.usage else None
                ),
                "evidence": [_model_evidence_summary(item) for item in response.evidence],
            },
        )
        resource_addresses = [
            f"{resource.resource_type}.{resource.name}" for resource in generated.proposal.resources
        ]
        return {
            "kind": "davdeploy.terraform.nova-generated-plan-only-render.v1",
            "profile": profile.profile,
            "delivery_kind": profile.delivery_kind,
            "status": "PLAN_ONLY_NOT_APPLIED",
            "generation": {
                "provider": response.request.provider,
                "model": response.request.model,
                "prompt_version": response.request.prompt_version,
                "input_digest": response.request.input_digest,
                "resource_addresses": resource_addresses,
                "assumptions": generated.proposal.assumptions,
                "limitations": generated.proposal.limitations,
            },
            "execution_boundary": (
                "Nova generated a typed resource graph from an approved revision. This record is "
                "not provider-schema validation, a Terraform plan, apply, destroy, AWS API call, "
                "GitHub write, Kubernetes action or production deployment."
            ),
            "terraform_root": "generated/revision-bound",
            "module_path": "generated-by-nova-no-preexisting-module",
            "commands": [
                "terraform init -backend=false -input=false <reviewed-generated-root>",
                "terraform validate <reviewed-generated-root>",
            ],
            "apply_command_available": False,
            "module_inputs": {
                "project_id": infrastructure_plan.project_id,
                "revision_id": revision.id,
                "source_deployment_plan_id": source_deployment.id,
                "plan_digest": revision.content_digest,
                "profile": profile_name,
                "repository_url": repository_url,
                "repository_branch": branch,
                "aws_account_id": target.get("account_id")
                or "customer-account-selected-at-apply-time",
                "aws_region": target.get("region"),
                "tags": {
                    "ManagedBy": "davdeploy",
                    "davdeployPlanDigest": revision.content_digest,
                    "davdeployRevisionId": revision.id,
                },
            },
            "files": [
                {
                    "path": "main.tf.json",
                    "purpose": "Nova-generated, typed AWS resource graph for review and offline validation.",
                    "content": self.terraform_generator.terraform_json(
                        generated.proposal,
                        expected_account_id=target.get("account_id"),
                        region=target.get("region") or generated.proposal.requirements.region,
                    ),
                },
                {
                    "path": "README.md",
                    "purpose": "Human approval boundary.",
                    "content": (
                        "# davdeploy Nova-generated Terraform\n\n"
                        "Generated from one approved revision. Validate and plan only; do not apply directly."
                    ),
                },
            ],
        }

    def _app_runner_terraform_contract(
        self,
        *,
        revision: InfrastructurePlanRevision,
        infrastructure_plan: InfrastructurePlan,
        source_deployment: DeploymentPlan,
        repository_url: str,
        branch: str,
    ) -> dict[str, Any]:
        content = revision.content
        profile = execution_profile("aws-app-runner")
        target = content.get("target") or {}
        observability = content.get("observability") or {}
        workload = content.get("application_analysis", {}).get("workload_spec", {})
        resource_names = [
            resource.get("name", "") for resource in content.get("resource_breakdown", [])
        ]
        if any("eks" in name.lower() or "kubernetes" in name.lower() for name in resource_names):
            raise ValueError("unsupported resources for App Runner renderer")
        service_name = self._terraform_safe_name(infrastructure_plan.title)
        digest = revision.content_digest
        account_id = target.get("account_id") or "customer-account-selected-at-apply-time"
        module_inputs = {
            "project_id": infrastructure_plan.project_id,
            "revision_id": revision.id,
            "source_deployment_plan_id": source_deployment.id,
            "plan_digest": digest,
            "profile": "aws-app-runner",
            "service_name": service_name,
            "repository_url": repository_url,
            "repository_branch": branch,
            "aws_account_id": account_id,
            "aws_region": target["region"],
            "source_boundary": (
                "Plan-only contract expects a later reviewed build to publish an immutable image "
                "to ECR or an explicitly approved App Runner source. This renderer does not build, "
                "push, deploy or grant GitHub write access."
            ),
            "image_repository": f"{account_id}.dkr.ecr.{target['region']}.amazonaws.com/{service_name}",
            "environment_variables": {
                "DAVDEPLOY_PLAN_DIGEST": digest,
                "DAVDEPLOY_PROFILE": "aws-app-runner",
                "APP_ENVIRONMENTS": ",".join(workload.get("environments") or []),
            },
            "secret_references": {
                "application": "aws-secretsmanager://davdeploy/app-runner/application",
            },
            "https_access": {
                "ingress": "managed App Runner HTTPS endpoint",
                "custom_domain": "optional later Route 53/ACM contract",
                "private_data_boundary": "customer data remains in the selected AWS account",
            },
            "iam": {
                "runtime_role": "least-privilege App Runner instance role",
                "deployment_role": "future explicit execution role; unavailable in this local renderer",
            },
            "observability": {
                "metrics_backend": observability.get("metrics_backend"),
                "grafana": observability.get("dashboard"),
                "scrape_targets": observability.get("scrape_targets", []),
                "baseline_dashboard": observability.get("baseline_dashboard", {}),
                "access_boundary": observability.get("access_boundary"),
                "limitations": observability.get("limitations", []),
                "cost_assumption": observability.get("cost_assumption"),
            },
            "tags": {
                "ManagedBy": "davdeploy",
                "davdeployPlanDigest": digest,
                "davdeployProjectId": infrastructure_plan.project_id,
                "davdeployRevisionId": revision.id,
                "davdeployProfile": "aws-app-runner",
            },
        }
        return {
            "kind": "davdeploy.terraform.plan-only-render.v1",
            "profile": profile.profile,
            "delivery_kind": profile.delivery_kind,
            "status": "PLAN_ONLY_NOT_APPLIED",
            "execution_boundary": (
                "Generated deployment contract only. It is not a Terraform plan, apply, destroy, "
                "AWS API call, GitHub write, Kubernetes action or production deployment."
            ),
            "terraform_root": "infrastructure/terraform/renderers/app-runner-plan",
            "module_path": "infrastructure/terraform/modules/app-runner-plan-contract",
            "commands": [
                "terraform fmt -check -recursive infrastructure/terraform",
                "terraform -chdir=infrastructure/terraform/renderers/app-runner-plan init -backend=false -input=false",
                "terraform -chdir=infrastructure/terraform/renderers/app-runner-plan validate",
            ],
            "apply_command_available": False,
            "module_inputs": module_inputs,
            "files": [
                {
                    "path": "main.tf.json",
                    "purpose": "Root module wrapper for offline validation.",
                    "content": {
                        "module": {
                            "davdeploy_app_runner_plan_contract": {
                                "source": "../../modules/app-runner-plan-contract",
                                **module_inputs,
                            }
                        }
                    },
                },
                {
                    "path": "terraform.tfvars.json",
                    "purpose": "Human-readable exact inputs generated from the approved digest.",
                    "content": module_inputs,
                },
                {
                    "path": "README.md",
                    "purpose": "Operator boundary note.",
                    "content": (
                        "# davdeploy App Runner plan-only Terraform contract\n\n"
                        "Generated from an approved customer-plan revision. Validate only; do not apply."
                    ),
                },
            ],
        }

    @staticmethod
    def _terraform_safe_name(value: str) -> str:
        safe = "".join(character.lower() if character.isalnum() else "-" for character in value)
        safe = "-".join(part for part in safe.split("-") if part)
        return safe[:48] or "davdeploy-app"

    @staticmethod
    def _terraform_plan_render_payload(render: TerraformPlanRender) -> dict[str, Any]:
        return {
            "id": render.id,
            "revision_id": render.revision_id,
            "profile": render.profile,
            "state": render.state,
            "terraform_root": render.terraform_root,
            "module_path": render.module_path,
            "render": render.render,
            "content_digest": render.content_digest,
            "created_by_subject": render.created_by_subject,
            "created_at": render.created_at.isoformat() if render.created_at else None,
            "execution": "IMPLEMENTED_UNEXECUTED_PLAN_ONLY",
            "boundary": "No Terraform plan/apply/destroy or AWS mutation is reachable from this renderer.",
        }

    def create_cloud_readiness_preflight(
        self,
        principal: Principal,
        revision_id: str,
        *,
        content_digest: str,
        expected_account_id: str | None,
        allowed_regions: list[str],
        required_tags: dict[str, str],
        budget_ceiling_usd: int | None,
        execution_mode: str,
        require_reviewed_pr: bool,
        runtime_identity_configured: bool,
    ) -> dict[str, Any]:
        """Evaluate local guardrails before any future cloud action can be considered."""
        if not self._is_workspace_administrator(principal):
            raise PermissionError(
                "only a workspace administrator can run cloud-readiness preflight"
            )
        revision, infrastructure_plan, _ = self._approved_customer_revision(principal, revision_id)
        if (
            revision.content_digest != content_digest
            or plan_hash(revision.content) != content_digest
        ):
            raise ValueError("stale cloud preflight request: approved digest changed")
        content = revision.content
        target = content.get("target") or {}
        policy = content.get("policy_findings") or {}
        cost = content.get("cost_estimate", {}).get("range") or {}
        render = self.db.scalar(
            select(TerraformPlanRender)
            .where(
                TerraformPlanRender.organization_id == principal.organization_id,
                TerraformPlanRender.revision_id == revision.id,
                TerraformPlanRender.content_digest == revision.content_digest,
            )
            .order_by(TerraformPlanRender.created_at.desc())
            .limit(1)
        )
        publication = self.db.scalar(
            select(DesiredStatePublication)
            .where(
                DesiredStatePublication.organization_id == principal.organization_id,
                DesiredStatePublication.revision_id == revision.id,
                DesiredStatePublication.content_digest == revision.content_digest,
            )
            .order_by(DesiredStatePublication.created_at.desc())
            .limit(1)
        )
        module_inputs = (render.render.get("module_inputs") if render else {}) or {}
        render_tags = module_inputs.get("tags") or {}
        region = target.get("region")
        account_id = target.get("account_id")
        if not account_id and render:
            rendered_account = module_inputs.get("aws_account_id")
            account_id = (
                None
                if rendered_account == "customer-account-selected-at-apply-time"
                else rendered_account
            )
        checklist = [
            self._preflight_item(
                "approved_digest",
                "Exact approved digest",
                revision.content_digest == content_digest,
                f"approved digest {revision.content_digest}",
            ),
            self._preflight_item(
                "policy_result",
                "Policy allows future execution consideration",
                policy.get("result") != PolicyResult.DENY,
                f"policy result: {policy.get('result', 'unknown')}",
            ),
            self._preflight_item(
                "terraform_contract",
                "Generated Terraform contract",
                bool(render and render.state == "PLAN_ONLY_NOT_APPLIED"),
                "plan-only App Runner contract exists"
                if render
                else "no generated Terraform contract",
            ),
            self._preflight_item(
                "no_apply_command",
                "No apply command is reachable",
                bool(render and render.render.get("apply_command_available") is False),
                "renderer exposes validate-only commands" if render else "renderer missing",
            ),
            self._preflight_item(
                "expected_account",
                "Expected AWS account",
                expected_account_id is None or account_id == expected_account_id,
                f"expected {expected_account_id or 'not supplied'}; plan target {account_id or 'not connected'}",
            ),
            self._preflight_item(
                "allowed_region",
                "Allowed AWS region",
                bool(region and region in allowed_regions),
                f"region {region or 'missing'}; allowed {', '.join(allowed_regions)}",
            ),
            self._preflight_item(
                "required_tags",
                "Required ownership tags",
                all(render_tags.get(key) == value for key, value in required_tags.items()),
                f"required tags {required_tags or {'ManagedBy': 'davdeploy'}}",
            ),
            self._preflight_item(
                "budget_ceiling",
                "Budget ceiling",
                budget_ceiling_usd is None
                or int(cost.get("monthly_high", 0)) <= budget_ceiling_usd,
                f"estimated high ${cost.get('monthly_high', 'unknown')}; ceiling ${budget_ceiling_usd or 'not supplied'}",
            ),
            self._preflight_item(
                "reviewed_pr",
                "Reviewed desired-state PR",
                (not require_reviewed_pr)
                or bool(publication and publication.state in {"CHECKS_PASSED", "MERGED"}),
                f"state {publication.state if publication else 'not created'}",
            ),
            self._preflight_item(
                "runtime_identity",
                "davdeploy runtime identity",
                runtime_identity_configured,
                "not configured in local mode"
                if not runtime_identity_configured
                else "configured by operator",
            ),
            self._preflight_item(
                "execution_mode",
                "Dry-run/plan-only execution mode",
                execution_mode in {"DRY_RUN_ONLY", "PLAN_ONLY"},
                f"mode {execution_mode}; apply remains unavailable",
            ),
        ]
        failures = [item for item in checklist if item["status"] == "FAIL"]
        if not failures:
            state = "READY_FOR_AUTHORIZED_CLOUD_PLAN"
        elif all(item["id"] == "runtime_identity" for item in failures):
            state = "BLOCKED_CLOUD_RUNTIME_NOT_CONFIGURED"
        else:
            state = "BLOCKED_GUARDRAIL_FAILURE"
        guard = {
            "expected_account_id": expected_account_id,
            "allowed_regions": allowed_regions,
            "required_tags": required_tags,
            "budget_ceiling_usd": budget_ceiling_usd,
            "execution_mode": execution_mode,
            "require_reviewed_pr": require_reviewed_pr,
            "runtime_identity_configured": runtime_identity_configured,
        }
        would_deploy = {
            "profile": content.get("summary", {}).get("selected_profile"),
            "aws_account_id": account_id,
            "region": region,
            "terraform_root": render.terraform_root if render else None,
            "terraform_state": render.state if render else None,
            "desired_state_pr_state": publication.state if publication else None,
            "policy_result": policy.get("result"),
            "plan_digest": revision.content_digest,
            "not_deployed": True,
            "boundary": (
                "Preflight only. Cloud execution remains blocked unless a future explicit "
                "operator workflow performs an authenticated plan and a separately approved apply."
            ),
        }
        stored = CloudReadinessPreflight(
            organization_id=principal.organization_id,
            revision_id=revision.id,
            project_id=infrastructure_plan.project_id,
            state=state,
            guard=guard,
            checklist={"items": checklist},
            would_deploy=would_deploy,
            content_digest=revision.content_digest,
            created_by_subject=principal.subject,
        )
        self.db.add(stored)
        self.db.flush()
        self.audit(
            principal,
            "cloud_readiness.preflight_evaluated",
            "cloud_readiness_preflight",
            stored.id,
            {"revision_id": revision.id, "digest": revision.content_digest, "state": state},
        )
        self.db.commit()
        return self._cloud_readiness_preflight_payload(stored)

    @staticmethod
    def _preflight_item(check_id: str, label: str, passed: bool, detail: str) -> dict[str, str]:
        return {
            "id": check_id,
            "label": label,
            "status": "PASS" if passed else "FAIL",
            "detail": detail,
        }

    @staticmethod
    def _cloud_readiness_preflight_payload(preflight: CloudReadinessPreflight) -> dict[str, Any]:
        return {
            "id": preflight.id,
            "revision_id": preflight.revision_id,
            "state": preflight.state,
            "guard": preflight.guard,
            "checklist": preflight.checklist.get("items", []),
            "would_deploy": preflight.would_deploy,
            "content_digest": preflight.content_digest,
            "created_by_subject": preflight.created_by_subject,
            "created_at": preflight.created_at.isoformat() if preflight.created_at else None,
            "execution": "LOCAL_PREFLIGHT_ONLY",
            "boundary": "This preflight cannot run Terraform plan/apply/destroy or mutate AWS.",
        }

    def create_terraform_plan_review_for_revision(
        self,
        principal: Principal,
        revision_id: str,
        *,
        content_digest: str,
        preflight_id: str | None,
        expected_account_id: str | None,
        expected_region: str | None,
        mode: str,
        allow_cloud_plan: bool,
    ) -> dict[str, Any]:
        """Create plan-only Terraform review evidence.

        This is intentionally not an apply path. The default local mode records
        deterministic command evidence only. Authenticated plan mode is blocked
        unless both the request and process environment explicitly opt in.
        """
        if not self._is_workspace_administrator(principal):
            raise PermissionError(
                "only a workspace administrator can request a Terraform plan review"
            )
        revision, infrastructure_plan, _ = self._approved_customer_revision(principal, revision_id)
        if (
            revision.content_digest != content_digest
            or plan_hash(revision.content) != content_digest
        ):
            raise ValueError("stale Terraform plan review request: approved digest changed")
        render = self.db.scalar(
            select(TerraformPlanRender)
            .where(
                TerraformPlanRender.organization_id == principal.organization_id,
                TerraformPlanRender.revision_id == revision.id,
                TerraformPlanRender.content_digest == revision.content_digest,
                TerraformPlanRender.profile == "aws-app-runner",
            )
            .order_by(TerraformPlanRender.created_at.desc())
            .limit(1)
        )
        preflight_query = select(CloudReadinessPreflight).where(
            CloudReadinessPreflight.organization_id == principal.organization_id,
            CloudReadinessPreflight.revision_id == revision.id,
            CloudReadinessPreflight.content_digest == revision.content_digest,
        )
        if preflight_id:
            preflight_query = preflight_query.where(CloudReadinessPreflight.id == preflight_id)
        preflight = self.db.scalar(
            preflight_query.order_by(CloudReadinessPreflight.created_at.desc()).limit(1)
        )
        state = "PLAN_REVIEW_READY"
        blockers: list[str] = []
        authenticated_mode = mode in {
            "AUTHENTICATED_TERRAFORM_PLAN",
            "AUTHENTICATED_TERRAFORM_DESTROY_PLAN",
        }
        destroy_review = mode == "AUTHENTICATED_TERRAFORM_DESTROY_PLAN"
        evidence: dict[str, Any] = {
            "mode": mode,
            "profile": "aws-app-runner",
            "apply_available": False,
            "requested_authenticated_plan": authenticated_mode,
            "requested_destroy_plan": destroy_review,
            "execution_boundary": (
                "Plan-only review evidence. Terraform apply/destroy is unavailable and no AWS "
                "resource creation is reachable from this endpoint."
            ),
        }
        command = {
            "terraform_root": render.terraform_root if render else None,
            "commands": [],
            "apply_command_available": False,
            "executor": "fixture-plan-review",
        }
        if render is None:
            state = "BLOCKED_TERRAFORM_CONTRACT_REQUIRED"
            blockers.append(
                "Generate an App Runner Terraform contract for the approved digest first."
            )
        else:
            render_inputs = render.render.get("module_inputs", {})
            region = render_inputs.get("aws_region")
            account_id = render_inputs.get("aws_account_id")
            command["commands"] = [
                f"terraform -chdir={render.terraform_root} init -backend=false -input=false",
                f"terraform -chdir={render.terraform_root} plan -input=false -refresh=false -lock=false -no-color",
            ]
            evidence.update(
                {
                    "terraform_render_id": render.id,
                    "terraform_root": render.terraform_root,
                    "module_path": render.module_path,
                    "plan_digest_embedded": render_inputs.get("plan_digest")
                    == revision.content_digest,
                    "aws_account_id": account_id,
                    "aws_region": region,
                }
            )
            if expected_account_id and account_id not in {
                expected_account_id,
                "customer-account-selected-at-apply-time",
            }:
                state = "BLOCKED_ACCOUNT_GUARD"
                blockers.append(
                    f"Expected AWS account {expected_account_id}; render targets {account_id}."
                )
            if expected_region and region != expected_region:
                state = "BLOCKED_REGION_GUARD"
                blockers.append(f"Expected AWS region {expected_region}; render targets {region}.")
        if preflight is None:
            state = "BLOCKED_PREFLIGHT_REQUIRED"
            blockers.append("Run a cloud-readiness preflight for this approved digest first.")
        elif preflight.state != "READY_FOR_AUTHORIZED_CLOUD_PLAN":
            state = "BLOCKED_PREFLIGHT"
            blockers.append(f"Cloud-readiness preflight is {preflight.state}.")
            evidence["preflight"] = self._cloud_readiness_preflight_payload(preflight)
        else:
            evidence["preflight"] = self._cloud_readiness_preflight_payload(preflight)
        if authenticated_mode:
            env_allowed = os.getenv("ALLOW_CLOUD_PLAN", "").lower() == "true"
            if not allow_cloud_plan or not env_allowed:
                state = "BLOCKED_CLOUD_PLAN_NOT_ALLOWED"
                blockers.append(
                    "Authenticated Terraform plan requires request allow_cloud_plan=true and ALLOW_CLOUD_PLAN=true."
                )
            command["executor"] = "authenticated-terraform-plan-gated"
            evidence["allow_cloud_plan_request"] = allow_cloud_plan
            evidence["allow_cloud_plan_env"] = env_allowed
        else:
            evidence["fixture_plan_summary"] = (
                "Local contract review only. Commands are recorded as the only allowed plan-only "
                "shape; they are not an authenticated AWS plan and they never include apply."
            )
        if state == "PLAN_REVIEW_READY":
            state = (
                (
                    "AUTHENTICATED_DESTROY_PLAN_ALLOWED_NOT_EXECUTED"
                    if destroy_review
                    else "AUTHENTICATED_PLAN_ALLOWED_NOT_EXECUTED"
                )
                if authenticated_mode
                else "LOCAL_CONTRACT_PLAN_REVIEWED"
            )
            evidence["result"] = (
                "ready for operator-authenticated terraform plan command outside automated tests"
            )
        evidence["blockers"] = blockers
        stored = TerraformPlanReview(
            organization_id=principal.organization_id,
            revision_id=revision.id,
            project_id=infrastructure_plan.project_id,
            terraform_render_id=render.id if render else None,
            preflight_id=preflight.id if preflight else None,
            mode=mode,
            state=state,
            command=command,
            evidence=evidence,
            content_digest=revision.content_digest,
            created_by_subject=principal.subject,
        )
        self.db.add(stored)
        self.db.flush()
        if stored.state in {
            "AUTHENTICATED_PLAN_ALLOWED_NOT_EXECUTED",
            "AUTHENTICATED_DESTROY_PLAN_ALLOWED_NOT_EXECUTED",
        }:
            connection_id = str((revision.content.get("target") or {}).get("connection_id") or "")
            connection = self._cloud_connection(principal, connection_id) if connection_id else None
            runner_bucket = os.getenv("DAVDEPLOY_CUSTOMER_EXECUTION_STATE_BUCKET", "")
            runner_artifact = os.getenv("DAVDEPLOY_CUSTOMER_EXECUTION_ARTIFACT_S3_URI", "")
            runtime_enabled = (
                os.getenv("DAVDEPLOY_ENABLE_APP_RUNNER_EXECUTION", "").lower() == "true"
                and os.getenv("DAVDEPLOY_CLOUD_EXECUTION_COMMAND_ENABLED", "").lower() == "true"
            )
            if (
                not connection
                or connection.setup_state != "VERIFIED"
                or not connection.execution_role_arn
            ):
                stored.state = "BLOCKED_CLOUD_CONNECTION_NOT_VERIFIED"
                stored.evidence = {
                    **stored.evidence,
                    "blockers": [
                        "Authenticated Terraform plan requires a verified customer connection with an execution role."
                    ],
                }
            elif (
                not connection.external_id_secret_ref
                or not runner_bucket
                or not runner_artifact
                or not runtime_enabled
            ):
                stored.state = "BLOCKED_CLOUD_EXECUTION_RUNTIME_NOT_CONFIGURED"
                stored.evidence = {
                    **stored.evidence,
                    "blockers": [
                        "Authenticated Terraform plan runner configuration is incomplete or disabled."
                    ],
                }
            else:
                plan_lifecycle_work = [
                    {
                        "module_id": "aws-managed-application",
                        "operation": "plan",
                        "dependencies": [],
                        "resource_tags": {
                            "ManagedBy": "davdeploy",
                            "DavDeployWorkspace": principal.organization_id,
                            "DavDeployProject": infrastructure_plan.project_id,
                            "DavDeployPlan": revision.content_digest,
                        },
                    }
                ]
                plan_run = CloudExecutionRun(
                    organization_id=principal.organization_id,
                    revision_id=revision.id,
                    project_id=infrastructure_plan.project_id,
                    terraform_render_id=render.id if render else None,
                    preflight_id=preflight.id if preflight else None,
                    terraform_plan_review_id=stored.id,
                    profile="aws-app-runner",
                    state="SUBMITTING",
                    mode=mode,
                    command={
                        "operation": "destroy-plan" if destroy_review else "plan",
                        "artifact_bound_apply": True,
                        "universal_lifecycle_work": plan_lifecycle_work,
                    },
                    evidence={},
                    outputs={"status": "submitting", "resources_created": []},
                    content_digest=revision.content_digest,
                    requested_by_subject=principal.subject,
                )
                self.db.add(plan_run)
                self.db.flush()
                image_identifier = ""
                if not destroy_review:
                    image_build = self.db.scalar(
                        select(CloudExecutionRun)
                        .where(
                            CloudExecutionRun.organization_id == principal.organization_id,
                            CloudExecutionRun.revision_id == revision.id,
                            CloudExecutionRun.content_digest == revision.content_digest,
                            CloudExecutionRun.mode == "AUTHENTICATED_APP_RUNNER_IMAGE_BUILD",
                            CloudExecutionRun.state == "IMAGE_BUILT_AWAITING_SERVICE_PLAN",
                        )
                        .order_by(CloudExecutionRun.created_at.desc())
                        .limit(1)
                    )
                    image_identifier = str(
                        ((image_build.outputs or {}).get("image_build") or {}).get(
                            "image_identifier"
                        )
                        if image_build
                        else ""
                    )
                execution_environment = {
                    "AWS_REGION": str(region or connection.region),
                    "EXPECTED_AWS_ACCOUNT_ID": str(connection.account_id),
                    "TF_STATE_BUCKET": runner_bucket,
                    "TF_LOCK_TABLE": os.getenv("DAVDEPLOY_CUSTOMER_EXECUTION_LOCK_TABLE", ""),
                    "DAVDEPLOY_CUSTOMER_CONNECTION_ID": connection.id,
                    "DAVDEPLOY_CUSTOMER_EXECUTION_ROLE_ARN": connection.execution_role_arn,
                    "DAVDEPLOY_EXTERNAL_ID_SECRET_ARN": connection.external_id_secret_ref,
                    "DAVDEPLOY_CUSTOMER_APP_RUNNER_ECR_ROLE_ARN": f"arn:aws:iam::{connection.account_id}:role/davdeployAppRunnerEcr-{connection.id}",
                    "DAVDEPLOY_CUSTOMER_APP_RUNNER_RUNTIME_ROLE_ARN": f"arn:aws:iam::{connection.account_id}:role/davdeployAppRunnerRuntime-{connection.id}",
                    "DAVDEPLOY_EXECUTION_ARTIFACT_S3_URI": runner_artifact,
                    "DAVDEPLOY_EXECUTION_OPERATION": "destroy-plan" if destroy_review else "plan",
                    "DAVDEPLOY_EXECUTION_RUN_ID": plan_run.id,
                    "DAVDEPLOY_EXECUTION_RESULT_S3_URI": f"s3://{runner_bucket}/davdeploy/customer/{connection.id}/runs/{plan_run.id}/result.json",
                    "DAVDEPLOY_CUSTOMER_PLAN_DIGEST": revision.content_digest,
                    "DAVDEPLOY_CUSTOMER_APP_RUNNER_SERVICE_NAME": f"davdeploy-{connection.id[:8]}-workload",
                }
                if image_identifier:
                    execution_environment.update(
                        {
                            "DAVDEPLOY_CUSTOMER_IMAGE_IDENTIFIER": image_identifier,
                            "DAVDEPLOY_ENABLE_CUSTOMER_SERVICE": "true",
                        }
                    )
                if not execution_environment["TF_LOCK_TABLE"]:
                    stored.state = "BLOCKED_CLOUD_EXECUTION_RUNTIME_NOT_CONFIGURED"
                    stored.evidence = {
                        **stored.evidence,
                        "blockers": ["Customer execution lock table is not configured."],
                    }
                    plan_run.state = "BLOCKED_CLOUD_EXECUTION_RUNTIME_NOT_CONFIGURED"
                else:
                    plan_run.evidence = {
                        "execution_environment": execution_environment,
                        "result_s3_uri": execution_environment["DAVDEPLOY_EXECUTION_RESULT_S3_URI"],
                        "boundary": "A bounded runner may generate a Terraform plan artifact only. It cannot apply this request.",
                    }
                    result = self.cloud_execution.execute(
                        {
                            "run_id": plan_run.id,
                            "environment": execution_environment,
                            "lifecycle_work": plan_lifecycle_work,
                        }
                    )
                    plan_run.state = result.state
                    plan_run.outputs = {
                        **plan_run.outputs,
                        **result.outputs,
                        "operations": list(result.operations),
                        "failure_reason": result.failure_reason,
                    }
                    stored.state = (
                        "AUTHENTICATED_DESTROY_PLAN_SUBMITTED"
                        if destroy_review and result.state == "SUBMITTED"
                        else "AUTHENTICATED_PLAN_SUBMITTED"
                        if result.state == "SUBMITTED"
                        else "BLOCKED_CLOUD_EXECUTION_RUNTIME_NOT_CONFIGURED"
                    )
                    stored.evidence = {
                        **stored.evidence,
                        "execution_run_id": plan_run.id,
                        "runner_state": result.state,
                    }
        self.audit(
            principal,
            "terraform.plan_only_review_recorded",
            "terraform_plan_review",
            stored.id,
            {
                "revision_id": revision.id,
                "digest": revision.content_digest,
                "state": state,
                "mode": mode,
                "apply_available": False,
            },
        )
        self.db.commit()
        return self._terraform_plan_review_payload(stored)

    @staticmethod
    def _terraform_plan_review_payload(review: TerraformPlanReview) -> dict[str, Any]:
        return {
            "id": review.id,
            "revision_id": review.revision_id,
            "terraform_render_id": review.terraform_render_id,
            "preflight_id": review.preflight_id,
            "mode": review.mode,
            "state": review.state,
            "command": review.command,
            "evidence": review.evidence,
            "content_digest": review.content_digest,
            "created_by_subject": review.created_by_subject,
            "created_at": review.created_at.isoformat() if review.created_at else None,
            "apply_available": False,
            "execution": "PLAN_ONLY_REVIEW_NO_APPLY",
            "boundary": "Terraform apply/destroy is unavailable. This record does not create AWS resources.",
        }

    @staticmethod
    def _require_serverless_artifact_compatibility(revision: InfrastructurePlanRevision) -> None:
        content = revision.content or {}
        application = content.get("application_analysis") or {}
        repository_analysis = application.get("repository_analysis")
        analysis = repository_analysis if isinstance(repository_analysis, dict) else {}
        compatibility = assess_repository_compatibility(analysis)

        if is_container_revision(content) or is_vm_revision(content) or is_eks_revision(content):
            expected_path = "container"
            required_layout = "a root Dockerfile"
        elif is_static_site_revision(content):
            expected_path = "static-site"
            required_layout = "root index.html or package.json with a build script"
        else:
            expected_path = "python-lambda"
            required_layout = "a root index.py defining index.handler"

        if expected_path not in compatibility["supported_paths"]:
            raise ValueError(
                "the selected workload does not match a supported repository layout; "
                f"it requires {required_layout}"
            )

    def _serverless_certification_revision(
        self, principal: Principal, revision_id: str, operation: str
    ) -> tuple[InfrastructurePlanRevision, InfrastructurePlan, DeploymentPlan | None]:
        if operation != "build-artifact":
            revision, plan, source = self._approved_customer_revision(principal, revision_id)
            return revision, plan, source

        revision = self._infrastructure_revision(principal, revision_id)
        plan = self._infrastructure_plan(principal, revision.infrastructure_plan_id)
        if revision.state not in {
            InfrastructurePlanState.SUBMITTED,
            InfrastructurePlanState.APPROVED,
        }:
            raise ValueError("source-artifact build requires a submitted customer revision")
        self._require_serverless_artifact_compatibility(revision)
        return revision, plan, None

    def _create_serverless_certification_run(
        self,
        principal: Principal,
        revision_id: str,
        *,
        content_digest: str,
        operation: str | None,
        prior_run_id: str | None,
        source_commit: str | None,
        source_commit_from_verified_push: bool,
        expected_account_id: str | None,
        expected_region: str | None,
        confirmation: str | None,
    ) -> dict[str, Any]:
        """Create one hosted lifecycle phase (package, plan, apply, ...) for a workspace.

        Any workspace administrator may request one; starting it claims an
        ``execution_jobs`` entitlement. Private source is read only through a GitHub
        installation bound to this workspace. Each follow-on phase consumes a
        successful, digest-bound prior run; it cannot select an arbitrary repository,
        AWS role, Terraform root, or previous plan artifact.
        """
        if not self._is_workspace_administrator(principal):
            raise PermissionError("only a workspace administrator can request certification")
        if (
            os.getenv("DAVDEPLOY_ENABLE_SERVERLESS_API_HOSTED_CERTIFICATION", "false").lower()
            != "true"
        ):
            raise ValueError("hosted serverless certification is disabled for this environment")
        if operation not in {
            "build-artifact",
            "plan",
            "apply-saved-plan",
            "health",
            "destroy-plan",
            "destroy-saved-plan",
            "verify-cleanup",
        }:
            raise ValueError("a supported serverless certification phase is required")
        # Build the pinned source before plan approval; keep lifecycle changes
        # behind the normal durable customer-plan approval gate.
        revision, infrastructure_plan, _ = self._serverless_certification_revision(
            principal, revision_id, operation
        )
        if (
            revision.content_digest != content_digest
            or plan_hash(revision.content) != content_digest
        ):
            raise ValueError("stale serverless certification request: revision digest changed")
        content = revision.content
        container = is_container_revision(content) or is_vm_revision(content) or is_eks_revision(content)
        static_site = is_static_site_revision(content)
        if (content.get("summary") or {}).get("selected_profile") != "aws-lambda-api" and not (
            (container or static_site) and operation == "build-artifact"
        ):
            raise ValueError("serverless certification requires a Lambda API plan")
        _check_serverless_certification_modules(content, operation)
        connection_id = str((content.get("target") or {}).get("connection_id") or "")
        if not connection_id:
            raise ValueError("serverless certification requires a verified cloud connection")
        connection = self._cloud_connection(principal, connection_id)
        _check_serverless_certification_connection(connection, operation)
        account_id = str(connection.account_id)
        region = str((content.get("target") or {}).get("region") or "")
        if expected_account_id and expected_account_id != account_id:
            raise ValueError("expected AWS account does not match the verified connection")
        if expected_region and expected_region != region:
            raise ValueError("expected AWS region does not match the approved plan")
        if not region:
            raise ValueError("approved serverless plan has no AWS region")

        bucket = os.getenv("DAVDEPLOY_CUSTOMER_EXECUTION_STATE_BUCKET", "")
        lock_table = os.getenv("DAVDEPLOY_CUSTOMER_EXECUTION_LOCK_TABLE", "")
        executor_artifact_uri = os.getenv("DAVDEPLOY_CUSTOMER_EXECUTION_ARTIFACT_S3_URI", "")
        if not bucket or not lock_table or not executor_artifact_uri:
            raise ValueError("hosted customer execution runner configuration is incomplete")
        if not re.fullmatch(r"[A-Za-z0-9.-]{3,63}", bucket):
            raise ValueError("hosted customer execution state bucket is invalid")
        project_id = infrastructure_plan.project_id
        prefix = f"s3://{bucket}/davdeploy/customer/{connection.id}/projects/{project_id}/"
        digest_prefix = f"{prefix}{content_digest}/"

        application = content.get("application_analysis") or {}
        repository_url = str(application.get("repository") or "")
        branch = str(application.get("branch") or "")
        repository_connection = self.db.scalar(
            select(RepositoryConnection).where(
                RepositoryConnection.organization_id == principal.organization_id,
                RepositoryConnection.project_id == project_id,
                RepositoryConnection.repository_url == repository_url,
            )
        )
        if not repository_url or not branch or repository_connection is None:
            raise ValueError("submitted plan must use a repository connected to this project")
        if (
            repository_connection.selected_branch
            and repository_connection.selected_branch != branch
        ):
            raise ValueError("approved source branch no longer matches the project connection")

        prior: CloudExecutionRun | None = None
        prior_environment: dict[str, Any] = {}
        prior_detail: dict[str, Any] = {}
        required_prior = {
            "build-artifact": None,
            "plan": ({"build-artifact"}, {"ARTIFACT_READY"}),
            "apply-saved-plan": ({"plan"}, {"PLAN_READY_FOR_REVIEW"}),
            "health": ({"apply-saved-plan"}, {"SUCCEEDED_AWAITING_OBSERVATION"}),
            "destroy-plan": (
                {"apply-saved-plan", "health"},
                {"SUCCEEDED_AWAITING_OBSERVATION", "HEALTHY"},
            ),
            "destroy-saved-plan": ({"destroy-plan"}, {"DESTROY_PLAN_READY_FOR_REVIEW"}),
            "verify-cleanup": ({"destroy-saved-plan"}, {"DESTROYED_VERIFIED"}),
        }[operation]
        if required_prior is None:
            if prior_run_id:
                raise ValueError("artifact build must not reference a prior execution run")
        else:
            if not prior_run_id:
                raise ValueError("this lifecycle phase requires its successful prior run")
            prior = self.db.get(CloudExecutionRun, prior_run_id)
            expected_operations, expected_states = required_prior
            if (
                prior is None
                or prior.organization_id != principal.organization_id
                or prior.project_id != project_id
                or prior.revision_id != revision.id
                or prior.profile != "aws-serverless-api"
                or prior.mode != "AUTHENTICATED_SERVERLESS_CERTIFICATION"
                or prior.content_digest != content_digest
                or (prior.command or {}).get("operation") not in expected_operations
                or prior.state not in expected_states
            ):
                raise ValueError("prior lifecycle run is not eligible for this phase")
            if operation in {"apply-saved-plan", "destroy-saved-plan"}:
                prior_consumers = self.db.scalars(
                    select(CloudExecutionRun).where(
                        CloudExecutionRun.organization_id == principal.organization_id,
                        CloudExecutionRun.revision_id == revision.id,
                        CloudExecutionRun.profile == "aws-serverless-api",
                        CloudExecutionRun.mode == "AUTHENTICATED_SERVERLESS_CERTIFICATION",
                        CloudExecutionRun.content_digest == content_digest,
                    )
                )
                if any(
                    (candidate.command or {}).get("prior_run_id") == prior.id
                    and (candidate.command or {}).get("operation") == operation
                    for candidate in prior_consumers
                ):
                    raise ValueError("this saved plan has already been submitted for execution")
            prior_environment = (prior.evidence or {}).get("execution_environment") or {}
            artifact_result = (prior.outputs or {}).get("runner_artifact") or {}
            prior_detail = artifact_result.get("detail") or {}
            if (
                prior_environment.get("DAVDEPLOY_CUSTOMER_CONNECTION_ID") != connection.id
                or prior_environment.get("EXPECTED_AWS_ACCOUNT_ID") != account_id
                or prior_environment.get("AWS_REGION") != region
            ):
                raise ValueError("prior lifecycle run does not match this connection and target")

        confirmation_by_operation = {
            "apply-saved-plan": "APPLY_SERVERLESS_API_SAVED_PLAN",
            "destroy-saved-plan": "DESTROY_SERVERLESS_API_SAVED_PLAN",
        }
        expected_confirmation = confirmation_by_operation.get(operation)
        if expected_confirmation and confirmation != expected_confirmation:
            raise ValueError(f"explicit {expected_confirmation} confirmation is required")
        if not expected_confirmation and confirmation is not None:
            raise ValueError("this serverless lifecycle phase does not accept confirmation text")

        if operation == "build-artifact":
            if source_commit_from_verified_push and not source_commit:
                raise ValueError("a verified push build requires its immutable commit")
            repository_analysis = application.get("repository_analysis") or {}
            if not isinstance(repository_analysis, dict):
                repository_analysis = {}
            source_commit = self._verified_repository_commit(
                repository_analysis,
                repository_url,
                branch,
                source_commit,
                allow_new_commit=source_commit_from_verified_push,
            )
        else:
            if source_commit is not None or source_commit_from_verified_push:
                raise ValueError(
                    "follow-on phases inherit the commit from their prior artifact run"
                )
            source_commit = str(prior_environment.get("DAVDEPLOY_CUSTOMER_SOURCE_COMMIT") or "")
            if not re.fullmatch(r"[a-f0-9]{40}", source_commit):
                raise ValueError("prior artifact run has no verified immutable source commit")

        artifact_uri = (
            f"{prefix}artifacts/{content_digest}/{prior.id}/lambda.zip"
            if prior and operation != "build-artifact"
            else ""
        )
        artifact_sha256 = str(prior_environment.get("DAVDEPLOY_SERVERLESS_ARTIFACT_SHA256") or "")
        if operation == "plan":
            artifact_uri = str(prior_detail.get("artifact_s3_uri") or "")
            artifact_sha256 = str(prior_detail.get("artifact_sha256") or "")
        elif operation in {
            "apply-saved-plan",
            "health",
            "destroy-plan",
            "destroy-saved-plan",
            "verify-cleanup",
        }:
            artifact_uri = str(prior_environment.get("DAVDEPLOY_SERVERLESS_ARTIFACT_S3_URI") or "")
            artifact_sha256 = str(
                prior_environment.get("DAVDEPLOY_SERVERLESS_ARTIFACT_SHA256") or ""
            )
        if operation != "build-artifact" and (
            not artifact_uri.startswith(f"{prefix}artifacts/{content_digest}/")
            or not re.fullmatch(r"[a-f0-9]{64}", artifact_sha256)
        ):
            raise ValueError("prior phase has no valid project-scoped Lambda artifact")

        plan_kind = (
            "destroy"
            if operation in {"destroy-plan", "destroy-saved-plan", "verify-cleanup"}
            else "apply"
        )
        saved_plan_uri = (
            f"{digest_prefix}{plan_kind}/{prior.id}.tfplan"
            if operation in {"apply-saved-plan", "health", "destroy-saved-plan", "verify-cleanup"}
            and prior
            else f"{digest_prefix}{plan_kind}/pending.tfplan"
        )
        saved_plan_sha256 = ""
        if operation in {
            "apply-saved-plan",
            "health",
            "destroy-saved-plan",
        }:
            saved_plan_uri = str(
                prior_environment.get("DAVDEPLOY_EXECUTION_SAVED_PLAN_S3_URI") or ""
            )
            saved_plan_sha256 = str(
                prior_detail.get("saved_plan_sha256")
                or prior_environment.get("DAVDEPLOY_EXECUTION_SAVED_PLAN_SHA256")
                or ""
            )
        elif operation == "verify-cleanup":
            # The cleanup probe requires a syntactically valid apply-plan URI
            # but never downloads or executes this artifact.
            saved_plan_uri = f"{digest_prefix}apply/{prior.id}.tfplan"

        operation_script = {
            "build-artifact": "build-artifact",
            "plan": "plan",
            "apply-saved-plan": "apply-saved-plan",
            "health": "health",
            "destroy-plan": "destroy-plan",
            "destroy-saved-plan": "destroy-saved-plan",
            "verify-cleanup": "verify-cleanup",
        }[operation]
        # Results live under the project scope the phase scripts verify
        # (customer-serverless-artifact-build.py rejects any other key).
        bucket_base = f"davdeploy/customer/{connection.id}/projects/{project_id}/runs/"
        run = CloudExecutionRun(
            organization_id=principal.organization_id,
            revision_id=revision.id,
            project_id=project_id,
            profile="aws-serverless-api",
            state="READY_FOR_OPERATOR_SERVERLESS_CERTIFICATION",
            mode="AUTHENTICATED_SERVERLESS_CERTIFICATION",
            attempt=1,
            command={
                "operation": operation_script,
                "prior_run_id": prior.id if prior else None,
                "universal_lifecycle_work": [
                    {
                        "module_id": "aws-serverless-api",
                        "operation": {
                            "build-artifact": "build_artifact",
                            "plan": "plan",
                            "apply-saved-plan": "apply",
                            "health": "observe",
                            "destroy-plan": "destroy_plan",
                            "destroy-saved-plan": "destroy",
                            "verify-cleanup": "verify_cleanup",
                        }[operation],
                        "dependencies": [],
                        "resource_tags": {
                            "ManagedBy": "davdeploy",
                            "WorkspaceId": principal.organization_id,
                            "ProjectId": project_id,
                            "PlanDigest": content_digest,
                        },
                    }
                ],
            },
            evidence={},
            outputs={"status": "not_executed", "resources_created": []},
            content_digest=content_digest,
            requested_by_subject=principal.subject,
        )
        self.db.add(run)
        self.db.flush()
        if operation == "build-artifact":
            artifact_uri = f"{prefix}artifacts/{content_digest}/{run.id}/" + (
                IMAGE_ARCHIVE_NAME if container else SITE_ARCHIVE_NAME if static_site else "lambda.zip"
            )
        if operation in {"plan", "destroy-plan"}:
            saved_plan_uri = f"{digest_prefix}{plan_kind}/{run.id}.tfplan"
        environment = {
            "AWS_REGION": region,
            "EXPECTED_AWS_ACCOUNT_ID": account_id,
            "TF_STATE_BUCKET": bucket,
            "TF_LOCK_TABLE": lock_table,
            "DAVDEPLOY_CUSTOMER_CONNECTION_ID": connection.id,
            "DAVDEPLOY_CUSTOMER_PROJECT_ID": project_id,
            # Empty for an artifact build on a connection without an execution
            # role: packaging never assumes a customer role.
            "DAVDEPLOY_CUSTOMER_EXECUTION_ROLE_ARN": connection.execution_role_arn or "",
            "DAVDEPLOY_EXTERNAL_ID_SECRET_ARN": connection.external_id_secret_ref or "",
            "DAVDEPLOY_EXECUTION_ARTIFACT_S3_URI": executor_artifact_uri,
            "DAVDEPLOY_EXECUTION_OPERATION": operation_script,
            "DAVDEPLOY_EXECUTION_RUN_ID": run.id,
            "DAVDEPLOY_EXECUTION_RESULT_S3_URI": f"s3://{bucket}/{bucket_base}{run.id}/result.json",
            "DAVDEPLOY_EXECUTION_SAVED_PLAN_S3_URI": saved_plan_uri,
            "DAVDEPLOY_EXECUTION_SAVED_PLAN_SHA256": saved_plan_sha256,
            "DAVDEPLOY_SERVERLESS_ARTIFACT_S3_URI": artifact_uri,
            "DAVDEPLOY_SERVERLESS_ARTIFACT_SHA256": artifact_sha256,
            "DAVDEPLOY_CUSTOMER_PLAN_DIGEST": content_digest,
            "DAVDEPLOY_CUSTOMER_SOURCE_REPOSITORY": repository_url,
            "DAVDEPLOY_CUSTOMER_SOURCE_COMMIT": source_commit.lower(),
            "DAVDEPLOY_CUSTOMER_SOURCE_PROVIDER": str(
                (application.get("repository_analysis") or {}).get("provider") or "unknown"
            ),
        }
        if container or static_site:
            # The isolated image or site builder runs this, not the customer executor.
            environment["DAVDEPLOY_ARTIFACT_KIND"] = (
                CONTAINER_IMAGE_ARTIFACT_KIND if container else STATIC_SITE_ARTIFACT_KIND
            )
        run.evidence = {
            "result_s3_uri": environment["DAVDEPLOY_EXECUTION_RESULT_S3_URI"],
            "execution_environment": environment,
            "prior_run_id": prior.id if prior else None,
            "boundary": "One fixed Lambda/API certification phase runs against the approved revision and verified customer connection.",
        }
        self.db.add(
            CloudExecutionModuleInstance(
                organization_id=principal.organization_id,
                project_id=project_id,
                execution_run_id=run.id,
                instance_id="aws-serverless-api",
                module_id="aws-serverless-api",
                state="NOT_DISPATCHED",
                operation="destroy"
                if operation in {"destroy-plan", "destroy-saved-plan", "verify-cleanup"}
                else "apply",
                attempt=0,
                input_digest=content_digest,
                idempotency_key=f"{run.id}:aws-serverless-api",
                dependencies=[],
                outputs={},
                evidence={
                    "reason": "single typed certification phase persisted; dispatch awaits confirmation"
                },
                version=1,
            )
        )
        self.audit(
            principal,
            "cloud_execution.serverless_certification_requested",
            "cloud_execution_run",
            run.id,
            {
                "revision_id": revision.id,
                "digest": content_digest,
                "operation": operation_script,
                "prior_run_id": prior.id if prior else None,
            },
        )
        self.db.commit()
        return self._cloud_execution_run_payload(run)

    def create_cloud_execution_run_for_revision(
        self,
        principal: Principal,
        revision_id: str,
        *,
        content_digest: str,
        terraform_render_id: str | None,
        preflight_id: str | None,
        terraform_plan_review_id: str | None,
        expected_account_id: str | None,
        expected_region: str | None,
        mode: str,
        confirmation: str | None,
        serverless_operation: str | None = None,
        prior_run_id: str | None = None,
        source_commit: str | None = None,
        _source_commit_from_verified_push: bool = False,
    ) -> dict[str, Any]:
        """Record a guarded App Runner execution run request.

        Default/local mode cannot mutate AWS. Authenticated execution remains
        gated by explicit process environment and request confirmation.
        """
        if not self._is_workspace_administrator(principal):
            raise PermissionError("only a workspace administrator can request cloud execution")
        if mode == "AUTHENTICATED_SERVERLESS_CERTIFICATION":
            return self._create_serverless_certification_run(
                principal,
                revision_id,
                content_digest=content_digest,
                operation=serverless_operation,
                prior_run_id=prior_run_id,
                source_commit=source_commit,
                source_commit_from_verified_push=_source_commit_from_verified_push,
                expected_account_id=expected_account_id,
                expected_region=expected_region,
                confirmation=confirmation,
            )
        if serverless_operation or prior_run_id or source_commit or _source_commit_from_verified_push:
            raise ValueError("serverless lifecycle fields require certification mode")
        if mode == "AUTHENTICATED_APP_RUNNER_IMAGE_BUILD":
            raise ValueError("use the governed customer-image-build endpoint for image delivery")
        revision, infrastructure_plan, _ = self._approved_customer_revision(principal, revision_id)
        if (
            revision.content_digest != content_digest
            or plan_hash(revision.content) != content_digest
        ):
            raise ValueError("stale cloud execution request: approved digest changed")
        module_payload = revision.content.get("architecture", {}).get("modules", [])
        try:
            universal_plan = compile_universal_execution_plan(
                [ArchitectureModule.model_validate(module) for module in module_payload],
                workspace_id=principal.organization_id,
                project_id=infrastructure_plan.project_id,
                plan_digest=revision.content_digest,
            )
        except (TypeError, ValueError) as error:
            raise ValueError(
                "approved revision has an invalid universal execution graph"
            ) from error
        profile_name = revision.content.get("summary", {}).get("selected_profile")
        if profile_name != "aws-app-runner":
            raise ValueError(
                "cloud execution run currently supports approved aws-app-runner plans only"
            )

        render = self._latest_execution_dependency(
            TerraformPlanRender,
            principal.organization_id,
            revision.id,
            revision.content_digest,
            terraform_render_id,
        )
        preflight = self._latest_execution_dependency(
            CloudReadinessPreflight,
            principal.organization_id,
            revision.id,
            revision.content_digest,
            preflight_id,
        )
        plan_review = self._latest_execution_dependency(
            TerraformPlanReview,
            principal.organization_id,
            revision.id,
            revision.content_digest,
            terraform_plan_review_id,
        )

        blockers: list[str] = []
        state = "BLOCKED_CLOUD_EXECUTION_NOT_ENABLED"
        render_inputs = render.render.get("module_inputs", {}) if render else {}
        account_id = render_inputs.get("aws_account_id")
        region = render_inputs.get("aws_region")
        if render is None:
            blockers.append("Generate an App Runner Terraform contract first.")
            state = "BLOCKED_TERRAFORM_CONTRACT_REQUIRED"
        if preflight is None:
            blockers.append("Run cloud-readiness preflight first.")
            state = "BLOCKED_PREFLIGHT_REQUIRED"
        elif preflight.state != "READY_FOR_AUTHORIZED_CLOUD_PLAN":
            blockers.append(f"Cloud-readiness preflight is {preflight.state}.")
            state = "BLOCKED_PREFLIGHT"
        destroy_mode = mode == "AUTHENTICATED_APP_RUNNER_DESTROY"
        expected_review_state = (
            "AUTHENTICATED_DESTROY_PLAN_REVIEWED" if destroy_mode else "AUTHENTICATED_PLAN_REVIEWED"
        )
        if plan_review is None:
            blockers.append("Record Terraform plan-only review first.")
            state = "BLOCKED_TERRAFORM_PLAN_REVIEW_REQUIRED"
        elif plan_review.state not in (
            {expected_review_state}
            if destroy_mode
            else {"LOCAL_CONTRACT_PLAN_REVIEWED", "AUTHENTICATED_PLAN_REVIEWED"}
        ):
            blockers.append(f"Terraform plan review is {plan_review.state}.")
            state = "BLOCKED_TERRAFORM_PLAN_REVIEW"
        if expected_account_id and account_id not in {
            expected_account_id,
            "customer-account-selected-at-apply-time",
        }:
            blockers.append(
                f"Expected AWS account {expected_account_id}; render targets {account_id}."
            )
            state = "BLOCKED_ACCOUNT_GUARD"
        if expected_region and region != expected_region:
            blockers.append(f"Expected AWS region {expected_region}; render targets {region}.")
            state = "BLOCKED_REGION_GUARD"

        cloud_apply_env = os.getenv("ALLOW_CLOUD_APPLY", "").lower() == "true"
        runtime_enabled = os.getenv("DAVDEPLOY_ENABLE_APP_RUNNER_EXECUTION", "").lower() == "true"
        confirmation_ok = confirmation == (
            "DESTROY_APP_RUNNER_WORKLOAD" if destroy_mode else "EXECUTE_APP_RUNNER_WORKLOAD"
        )
        connection_id = str((revision.content.get("target") or {}).get("connection_id") or "")
        connection: CloudConnection | None = None
        if mode in {"AUTHENTICATED_APP_RUNNER_APPLY", "AUTHENTICATED_APP_RUNNER_DESTROY"}:
            if not connection_id:
                blockers.append(
                    "Authenticated execution requires a verified customer cloud connection."
                )
                state = "BLOCKED_CLOUD_CONNECTION_REQUIRED"
            else:
                connection = self._cloud_connection(principal, connection_id)
                if connection.setup_state != "VERIFIED":
                    blockers.append("Selected customer cloud connection is not verified.")
                    state = "BLOCKED_CLOUD_CONNECTION_NOT_VERIFIED"
                if not connection.execution_role_arn:
                    blockers.append(
                        "Selected customer cloud connection has no bounded execution role."
                    )
                    state = "BLOCKED_CLOUD_EXECUTION_ROLE_REQUIRED"
                if account_id in {None, "customer-account-selected-at-apply-time"}:
                    account_id = connection.account_id
                if connection.account_id and account_id != connection.account_id:
                    blockers.append(
                        "Terraform contract account does not match the verified customer connection."
                    )
                    state = "BLOCKED_ACCOUNT_GUARD"
                real_plan_artifact = (
                    (plan_review.evidence or {}).get("real_plan_artifact") if plan_review else {}
                ) or {}
                if not real_plan_artifact.get("saved_plan_s3_uri") or not real_plan_artifact.get(
                    "saved_plan_sha256"
                ):
                    blockers.append(
                        "Authenticated execution requires a reviewed saved Terraform plan artifact."
                    )
                    state = "BLOCKED_TERRAFORM_PLAN_ARTIFACT_REQUIRED"
        execution_environment: dict[str, str] = {}
        if connection and connection.execution_role_arn and connection.external_id_secret_ref:
            image_build: CloudExecutionRun | None = None
            if mode == "AUTHENTICATED_APP_RUNNER_APPLY":
                image_build = self.db.scalar(
                    select(CloudExecutionRun)
                    .where(
                        CloudExecutionRun.organization_id == principal.organization_id,
                        CloudExecutionRun.revision_id == revision.id,
                        CloudExecutionRun.content_digest == revision.content_digest,
                        CloudExecutionRun.mode == "AUTHENTICATED_APP_RUNNER_IMAGE_BUILD",
                        CloudExecutionRun.state == "IMAGE_BUILT_AWAITING_SERVICE_PLAN",
                    )
                    .order_by(CloudExecutionRun.created_at.desc())
                    .limit(1)
                )
            image_identifier = ""
            if image_build:
                image_identifier = str(
                    ((image_build.outputs or {}).get("image_build") or {}).get("image_identifier")
                    or ""
                )
            execution_environment = {
                "AWS_REGION": str(region or ""),
                "EXPECTED_AWS_ACCOUNT_ID": str(account_id or ""),
                "TF_STATE_BUCKET": os.getenv("DAVDEPLOY_CUSTOMER_EXECUTION_STATE_BUCKET", ""),
                "TF_LOCK_TABLE": os.getenv("DAVDEPLOY_CUSTOMER_EXECUTION_LOCK_TABLE", ""),
                "DAVDEPLOY_CUSTOMER_CONNECTION_ID": connection.id,
                "DAVDEPLOY_CUSTOMER_EXECUTION_ROLE_ARN": connection.execution_role_arn,
                "DAVDEPLOY_EXTERNAL_ID_SECRET_ARN": connection.external_id_secret_ref,
                "DAVDEPLOY_CUSTOMER_APP_RUNNER_ECR_ROLE_ARN": (
                    f"arn:aws:iam::{account_id}:role/davdeployAppRunnerEcr-{connection.id}"
                ),
                "DAVDEPLOY_CUSTOMER_APP_RUNNER_RUNTIME_ROLE_ARN": (
                    f"arn:aws:iam::{account_id}:role/davdeployAppRunnerRuntime-{connection.id}"
                ),
                "DAVDEPLOY_EXECUTION_ARTIFACT_S3_URI": os.getenv(
                    "DAVDEPLOY_CUSTOMER_EXECUTION_ARTIFACT_S3_URI", ""
                ),
                "DAVDEPLOY_EXECUTION_OPERATION": "destroy-saved-plan"
                if destroy_mode
                else "apply-saved-plan",
                "DAVDEPLOY_EXECUTION_SAVED_PLAN_S3_URI": str(
                    real_plan_artifact.get("saved_plan_s3_uri")
                    if mode
                    in {"AUTHENTICATED_APP_RUNNER_APPLY", "AUTHENTICATED_APP_RUNNER_DESTROY"}
                    else ""
                ),
                "DAVDEPLOY_EXECUTION_SAVED_PLAN_SHA256": str(
                    real_plan_artifact.get("saved_plan_sha256")
                    if mode
                    in {"AUTHENTICATED_APP_RUNNER_APPLY", "AUTHENTICATED_APP_RUNNER_DESTROY"}
                    else ""
                ),
                "DAVDEPLOY_CUSTOMER_PLAN_DIGEST": revision.content_digest,
                "DAVDEPLOY_CUSTOMER_APP_RUNNER_SERVICE_NAME": f"davdeploy-{connection.id[:8]}-workload",
            }
            if image_identifier:
                execution_environment.update(
                    {
                        "DAVDEPLOY_CUSTOMER_IMAGE_IDENTIFIER": image_identifier,
                        "DAVDEPLOY_ENABLE_CUSTOMER_SERVICE": "true",
                    }
                )
            required_runner_values = (
                "AWS_REGION",
                "EXPECTED_AWS_ACCOUNT_ID",
                "TF_STATE_BUCKET",
                "TF_LOCK_TABLE",
                "DAVDEPLOY_EXECUTION_ARTIFACT_S3_URI",
            )
            if not all(execution_environment[key] for key in required_runner_values):
                blockers.append("Customer execution runner configuration is incomplete.")
                state = "BLOCKED_CLOUD_EXECUTION_RUNTIME_NOT_CONFIGURED"
        if mode in {"AUTHENTICATED_APP_RUNNER_APPLY", "AUTHENTICATED_APP_RUNNER_DESTROY"}:
            if not cloud_apply_env or not runtime_enabled or not confirmation_ok:
                blockers.append(
                    "Authenticated App Runner execution requires ALLOW_CLOUD_APPLY=true, "
                    "DAVDEPLOY_ENABLE_APP_RUNNER_EXECUTION=true and the exact operation confirmation."
                )
                state = "BLOCKED_CLOUD_EXECUTION_NOT_ENABLED"
            elif not blockers:
                state = "READY_FOR_OPERATOR_APP_RUNNER_EXECUTION"
        elif not blockers:
            blockers.append(
                "Local/default mode records execution history only; cloud apply is disabled."
            )
            state = "BLOCKED_CLOUD_EXECUTION_NOT_ENABLED"

        previous = self.db.scalar(
            select(CloudExecutionRun)
            .where(
                CloudExecutionRun.organization_id == principal.organization_id,
                CloudExecutionRun.revision_id == revision.id,
            )
            .order_by(CloudExecutionRun.attempt.desc())
            .limit(1)
        )
        attempt_number = 1 if not previous else previous.attempt + 1
        lifecycle_operation = "destroy" if destroy_mode else "apply"
        command = {
            "profile": "aws-app-runner",
            "terraform_root": "infrastructure/terraform/customer-workload-app-runner-pilot",
            "script": "scripts/customer-workload-app-runner-pilot.sh",
            "steps": [
                "plan",
                "apply-foundation",
                "build-push-image",
                "apply-service",
                "wait-ready",
                "smoke",
                "destroy",
                "verify-absent",
            ],
            "apply_command_available": state == "READY_FOR_OPERATOR_APP_RUNNER_EXECUTION"
            and not destroy_mode,
            "destroy_command_available": state == "READY_FOR_OPERATOR_APP_RUNNER_EXECUTION"
            and destroy_mode,
            "destroy_required": True,
            "universal_lifecycle_work": list(lifecycle_work(universal_plan, lifecycle_operation)),
        }
        evidence = {
            "revision_id": revision.id,
            "digest": revision.content_digest,
            "profile": "aws-app-runner",
            "terraform_render_id": render.id if render else None,
            "preflight_id": preflight.id if preflight else None,
            "terraform_plan_review_id": plan_review.id if plan_review else None,
            "aws_account_id": account_id,
            "aws_region": region,
            "mode": mode,
            "runtime_enabled": runtime_enabled,
            "allow_cloud_apply_env": cloud_apply_env,
            "confirmation_ok": confirmation_ok,
            "operation": "destroy" if destroy_mode else "apply",
            "cloud_connection_id": connection_id or None,
            "execution_role_configured": bool(connection and connection.execution_role_arn),
            "execution_environment": execution_environment,
            "universal_execution": {
                "plan_digest": universal_plan.plan_digest,
                "operation": lifecycle_operation,
                "work": list(lifecycle_work(universal_plan, lifecycle_operation)),
                "modules": [
                    {
                        "id": module.instance_id,
                        "instance_id": module.instance_id,
                        "module_id": module.module_id,
                        "dependencies": list(module.dependencies),
                        "input_bindings": [
                            {
                                "input_name": input_name,
                                "source_instance_id": source_instance_id,
                                "source_output": source_output,
                            }
                            for input_name, source_instance_id, source_output in module.input_bindings
                        ],
                        "operations": list(module.operations),
                        "resource_tags": dict(module.resource_tags),
                    }
                    for module in universal_plan.modules
                ],
            },
            "blockers": blockers,
            "boundary": (
                "This run records a guarded execution request. It does not deploy unless the "
                "explicit cloud-apply gates are enabled and an operator proceeds with the "
                "App Runner execution profile."
            ),
        }
        run = CloudExecutionRun(
            organization_id=principal.organization_id,
            revision_id=revision.id,
            project_id=infrastructure_plan.project_id,
            terraform_render_id=render.id if render else None,
            preflight_id=preflight.id if preflight else None,
            terraform_plan_review_id=plan_review.id if plan_review else None,
            profile="aws-app-runner",
            state=state,
            mode=mode,
            attempt=attempt_number,
            command=command,
            evidence=evidence,
            outputs={"status": "not_executed", "resources_created": []},
            content_digest=revision.content_digest,
            requested_by_subject=principal.subject,
        )
        self.db.add(run)
        self.db.flush()
        if execution_environment:
            # Do not mutate the JSON value already assigned to the ORM row in
            # place. SQLAlchemy may not mark a nested JSON mutation dirty, and
            # the worker must receive these generated values after a restart.
            execution_environment = {
                **execution_environment,
                "DAVDEPLOY_EXECUTION_RUN_ID": run.id,
                "DAVDEPLOY_EXECUTION_RESULT_S3_URI": (
                    f"s3://{execution_environment['TF_STATE_BUCKET']}/davdeploy/customer/"
                    f"{execution_environment['DAVDEPLOY_CUSTOMER_CONNECTION_ID']}/runs/{run.id}/result.json"
                ),
            }
            run.evidence = {
                **run.evidence,
                "execution_environment": execution_environment,
                # Reconciliation deliberately reads this durable, top-level
                # immutable artifact location rather than trusting a later
                # worker environment reconstruction.
                "result_s3_uri": execution_environment["DAVDEPLOY_EXECUTION_RESULT_S3_URI"],
            }
        # Persist the approved typed graph as owner-scoped module-instance rows
        # at run creation. A queued or blocked run is not evidence that any node
        # was dispatched or applied.
        lifecycle_operation = "destroy" if destroy_mode else "apply"
        for module in universal_plan.modules:
            self.db.add(
                CloudExecutionModuleInstance(
                    organization_id=principal.organization_id,
                    project_id=infrastructure_plan.project_id,
                    execution_run_id=run.id,
                    instance_id=module.instance_id,
                    module_id=module.module_id,
                    state="NOT_DISPATCHED",
                    operation=lifecycle_operation,
                    attempt=0,
                    input_digest=universal_plan.plan_digest,
                    idempotency_key=f"{run.id}:{module.instance_id}",
                    dependencies=list(module.dependencies),
                    outputs={},
                    evidence={"reason": "run graph persisted; module dispatch is not enabled"},
                    version=1,
                )
            )
        self.audit(
            principal,
            "cloud_execution.run_requested",
            "cloud_execution_run",
            run.id,
            {
                "revision_id": revision.id,
                "digest": revision.content_digest,
                "state": state,
                "attempt": attempt_number,
                "profile": "aws-app-runner",
            },
        )
        self.db.commit()
        self._wake_worker("cloud_execution", run.id)
        return self._cloud_execution_run_payload(run)

    @staticmethod
    def _terraform_output_value(outputs: object, name: str) -> str:
        """Extract one non-secret Terraform output from a runner result artifact."""
        if not isinstance(outputs, dict):
            return ""
        value = outputs.get(name)
        if isinstance(value, dict):
            value = value.get("value")
        return value if isinstance(value, str) else ""

    def create_customer_image_build_for_revision(
        self,
        principal: Principal,
        revision_id: str,
        *,
        content_digest: str,
        expected_account_id: str | None,
        expected_region: str | None,
        confirmation: str | None,
    ) -> dict[str, Any]:
        """Queue a bounded, commit-pinned public repository image build.

        This deliberately does not create or update an App Runner service. The
        resulting image digest is evidence for a separate Terraform service plan.
        """
        if not self._is_workspace_administrator(principal):
            raise PermissionError("only a workspace administrator can build customer images")
        revision, infrastructure_plan, _ = self._approved_customer_revision(principal, revision_id)
        if (
            revision.content_digest != content_digest
            or plan_hash(revision.content) != content_digest
        ):
            raise ValueError("stale customer image build request: approved digest changed")
        content = revision.content
        application = content.get("application_analysis") or {}
        target = content.get("target") or {}
        repository_url = str(application.get("repository") or "")
        branch = str(application.get("branch") or "")
        connection_id = str(target.get("connection_id") or "")
        if not repository_url or not branch:
            raise ValueError("approved plan has no selected repository and branch")
        if not connection_id:
            raise ValueError(
                "authenticated image build requires a verified customer cloud connection"
            )
        connection = self._cloud_connection(principal, connection_id)
        if connection.setup_state != "VERIFIED" or not connection.execution_role_arn:
            raise ValueError(
                "selected customer cloud connection is not verified for bounded execution"
            )
        if expected_account_id and connection.account_id != expected_account_id:
            raise ValueError("expected AWS account does not match the verified customer connection")
        region = str(target.get("region") or connection.region or "")
        if expected_region and region != expected_region:
            raise ValueError("expected AWS region does not match the approved plan")
        if not region:
            raise ValueError("approved plan has no target region")
        if confirmation != "BUILD_CUSTOMER_IMAGE":
            raise ValueError("explicit BUILD_CUSTOMER_IMAGE confirmation is required")
        if (
            os.getenv("ALLOW_CLOUD_APPLY", "").lower() != "true"
            or os.getenv("DAVDEPLOY_ENABLE_APP_RUNNER_EXECUTION", "").lower() != "true"
        ):
            raise ValueError("customer image build runtime is disabled")

        repository_connection = self.db.scalar(
            select(RepositoryConnection).where(
                RepositoryConnection.organization_id == principal.organization_id,
                RepositoryConnection.project_id == infrastructure_plan.project_id,
                RepositoryConnection.repository_url == repository_url,
            )
        )
        if repository_connection is None or (
            repository_connection.selected_branch
            and repository_connection.selected_branch != branch
        ):
            raise ValueError("selected repository is no longer connected to the approved project")
        source_analysis = application.get("repository_analysis") or {}
        if not isinstance(source_analysis, dict):
            source_analysis = {}
        source_commit = self._verified_repository_commit(
            source_analysis, repository_url, branch
        )

        foundation = self.db.scalar(
            select(CloudExecutionRun)
            .where(
                CloudExecutionRun.organization_id == principal.organization_id,
                CloudExecutionRun.revision_id == revision.id,
                CloudExecutionRun.mode == "AUTHENTICATED_APP_RUNNER_APPLY",
                CloudExecutionRun.state == "SUCCEEDED_AWAITING_OBSERVATION",
            )
            .order_by(CloudExecutionRun.created_at.desc())
            .limit(1)
        )
        ecr_repository_url = self._terraform_output_value(
            (foundation.outputs or {}).get("terraform_outputs") if foundation else None,
            "ecr_repository_url",
        )
        if not ecr_repository_url:
            raise ValueError("a successful customer foundation with an ECR output is required")
        bucket = os.getenv("DAVDEPLOY_CUSTOMER_EXECUTION_STATE_BUCKET", "")
        lock_table = os.getenv("DAVDEPLOY_CUSTOMER_EXECUTION_LOCK_TABLE", "")
        artifact_uri = os.getenv("DAVDEPLOY_CUSTOMER_EXECUTION_ARTIFACT_S3_URI", "")
        if (
            not bucket
            or not lock_table
            or not artifact_uri
            or not connection.external_id_secret_ref
        ):
            raise ValueError("customer image build runner configuration is incomplete")
        previous = self.db.scalar(
            select(CloudExecutionRun)
            .where(
                CloudExecutionRun.organization_id == principal.organization_id,
                CloudExecutionRun.revision_id == revision.id,
            )
            .order_by(CloudExecutionRun.attempt.desc())
            .limit(1)
        )
        run = CloudExecutionRun(
            organization_id=principal.organization_id,
            revision_id=revision.id,
            project_id=infrastructure_plan.project_id,
            profile="aws-app-runner",
            state="READY_FOR_OPERATOR_APP_RUNNER_EXECUTION",
            mode="AUTHENTICATED_APP_RUNNER_IMAGE_BUILD",
            attempt=1 if not previous else previous.attempt + 1,
            command={"operation": "build-push-image", "source": "approved-repository-commit"},
            evidence={},
            outputs={"status": "submitting", "resources_created": []},
            content_digest=revision.content_digest,
            requested_by_subject=principal.subject,
        )
        self.db.add(run)
        self.db.flush()
        environment = {
            "AWS_REGION": region,
            "EXPECTED_AWS_ACCOUNT_ID": str(connection.account_id),
            "TF_STATE_BUCKET": bucket,
            "TF_LOCK_TABLE": lock_table,
            "DAVDEPLOY_CUSTOMER_CONNECTION_ID": connection.id,
            "DAVDEPLOY_CUSTOMER_EXECUTION_ROLE_ARN": connection.execution_role_arn,
            "DAVDEPLOY_EXTERNAL_ID_SECRET_ARN": connection.external_id_secret_ref,
            "DAVDEPLOY_CUSTOMER_APP_RUNNER_ECR_ROLE_ARN": f"arn:aws:iam::{connection.account_id}:role/davdeployAppRunnerEcr-{connection.id}",
            "DAVDEPLOY_CUSTOMER_APP_RUNNER_RUNTIME_ROLE_ARN": f"arn:aws:iam::{connection.account_id}:role/davdeployAppRunnerRuntime-{connection.id}",
            "DAVDEPLOY_EXECUTION_ARTIFACT_S3_URI": artifact_uri,
            "DAVDEPLOY_EXECUTION_OPERATION": "build-push-image",
            "DAVDEPLOY_EXECUTION_RUN_ID": run.id,
            "DAVDEPLOY_EXECUTION_RESULT_S3_URI": f"s3://{bucket}/davdeploy/customer/{connection.id}/runs/{run.id}/result.json",
            "DAVDEPLOY_CUSTOMER_PLAN_DIGEST": revision.content_digest,
            "DAVDEPLOY_CUSTOMER_SOURCE_REPOSITORY": repository_url,
            "DAVDEPLOY_CUSTOMER_SOURCE_COMMIT": source_commit,
            "DAVDEPLOY_CUSTOMER_SOURCE_PROVIDER": str(
                (source_analysis.get("provider") or "unknown")
                if isinstance(source_analysis, dict)
                else "unknown"
            ),
            "DAVDEPLOY_CUSTOMER_ECR_REPOSITORY_URL": ecr_repository_url,
            "DAVDEPLOY_CUSTOMER_IMAGE_TAG": f"sha-{source_commit}",
        }
        run.evidence = {
            "result_s3_uri": environment["DAVDEPLOY_EXECUTION_RESULT_S3_URI"],
            "execution_environment": environment,
            "source": {"repository": repository_url, "branch": branch, "commit": source_commit},
            "foundation_run_id": foundation.id,
            "boundary": "The runner may build and push one pinned repository commit to the connection-scoped ECR repository. It cannot create an App Runner service.",
        }
        self.audit(
            principal,
            "cloud_execution.image_build_requested",
            "cloud_execution_run",
            run.id,
            {
                "revision_id": revision.id,
                "digest": revision.content_digest,
                "source_commit": source_commit,
            },
        )
        self.db.commit()
        return self._cloud_execution_run_payload(run)

    def queue_cloud_execution_run(
        self,
        principal: Principal,
        run_id: str,
        content_digest: str,
        confirmation: str,
    ) -> dict[str, Any]:
        """Queue an already-ready run; the trusted worker performs execution."""
        if not self._is_workspace_administrator(principal):
            raise PermissionError("only a workspace administrator can execute cloud runs")
        run = self.db.get(CloudExecutionRun, run_id)
        if not run or run.organization_id != principal.organization_id:
            raise PermissionError("cloud execution run not found in this organization")
        if run.content_digest != content_digest:
            raise ValueError("stale cloud execution run digest")
        if run.state not in {
            "READY_FOR_OPERATOR_APP_RUNNER_EXECUTION",
            "READY_FOR_OPERATOR_SERVERLESS_CERTIFICATION",
        }:
            raise ValueError(f"cloud execution run is not ready: {run.state}")
        if (
            run.mode == "AUTHENTICATED_SERVERLESS_CERTIFICATION"
            and run.profile != "aws-serverless-api"
        ):
            raise ValueError("serverless certification mode requires its matching renderer")
        expected_confirmation = (
            "RUN_SERVERLESS_CERTIFICATION_PHASE"
            if run.mode == "AUTHENTICATED_SERVERLESS_CERTIFICATION"
            else {
                "AUTHENTICATED_APP_RUNNER_DESTROY": "DESTROY_APP_RUNNER_WORKLOAD",
                "AUTHENTICATED_APP_RUNNER_IMAGE_BUILD": "BUILD_CUSTOMER_IMAGE",
            }.get(run.mode, "EXECUTE_APP_RUNNER_WORKLOAD")
        )
        if confirmation != expected_confirmation:
            raise ValueError("explicit confirmation for this cloud execution run is required")
        environment = (run.evidence or {}).get("execution_environment") or {}
        operation = str((run.command or {}).get("operation") or environment.get("DAVDEPLOY_EXECUTION_OPERATION") or "")
        self._require_build_capacity(
            principal,
            teardown=operation in {"destroy-plan", "destroy-saved-plan", "verify-cleanup"},
            # A container or site build runs in the customer's own account (customer_builds.py).
            in_davdeploy_account=not (
                operation == "build-artifact"
                and environment.get("DAVDEPLOY_ARTIFACT_KIND") in {"container-image", "static-site"}
            ),
            repository=str(environment.get("DAVDEPLOY_CUSTOMER_SOURCE_REPOSITORY") or ""),
        )
        self.admit_subscription_operation(
            principal,
            "execution_jobs",
            f"cloud-execution:{run.id}",
        )
        run.state = "QUEUED"
        work = (run.command or {}).get("universal_lifecycle_work")
        if run.module_instances and isinstance(work, list):
            next_item = next_dispatchable_work_item(
                work, {item.instance_id: item.state for item in run.module_instances}
            )
            if next_item is None:
                raise ValueError("cloud execution graph has no dependency-ready module")
            self._advance_cloud_execution_module_instances(
                run,
                module_outcomes={
                    str(next_item["instance_id"]): ModuleLifecycleOutcome(state="QUEUED")
                },
            )
        else:
            self._advance_cloud_execution_module_instances(run, "QUEUED")
        run.evidence = {
            **(run.evidence or {}),
            "queued_by_subject": principal.subject,
            "queue_confirmation": expected_confirmation,
            "boundary": (
                "Queued for the fixed renderer selected by the persisted run profile and mode; "
                "no user-supplied command is accepted."
            ),
        }
        self.audit(
            principal,
            "cloud_execution.queued",
            "cloud_execution_run",
            run.id,
            {"digest": run.content_digest, "profile": run.profile},
        )
        self.db.commit()
        # A run is created before an administrator gives the final execution
        # confirmation. Wake again only after that durable state transition so
        # the bounded worker can claim the newly queued run without polling.
        self._wake_worker("cloud_execution", run.id)
        return self._cloud_execution_run_payload(run)

    def run_next_generated_plan_apply_run(self) -> bool:
        """Dispatch one approved saved plan through the fixed CodeBuild project."""
        if os.getenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_RUNNER_READY", "false").lower() != "true":
            return False
        dispatcher = self.nova_apply_dispatcher or NovaExactPlanApplyDispatcher.from_environment()
        if dispatcher is None:
            return False
        self._reconcile_expired_generated_plan_apply_leases()
        claim = self._claim_next_generated_plan_apply_run()
        if claim is None:
            return False
        run, lease_token = claim
        if (
            run.codebuild_project != dispatcher.project_name
            or run.request_sha256 != canonical_json_digest(run.request_document)
            or run.request_document.get("manifest_sha256") != run.manifest_sha256
            or run.request_document.get("artifact_id") != run.artifact_id
        ):
            self._finish_generated_plan_apply_dispatch(
                run.id,
                lease_token,
                None,
                error_code="APPLY_REQUEST_BINDING_INVALID",
                error_summary="durable apply request failed integrity validation",
            )
            return True
        try:
            build = dispatcher.find_build_by_run_id(run.runner_run_id)
            if build is None:
                build = dispatcher.start_build(
                    run.runner_run_id, run.codebuild_idempotency_token
                )
        except NovaApplyDispatchError as error:
            self._finish_generated_plan_apply_dispatch(
                run.id,
                lease_token,
                None,
                error_code="APPLY_BUILD_OUTCOME_UNCERTAIN",
                error_summary=f"CodeBuild {error.phase or 'dispatch'} outcome requires reconciliation",
            )
            return True
        if (
            build.project_name != run.codebuild_project
            or build.run_id != run.runner_run_id
        ):
            self._finish_generated_plan_apply_dispatch(
                run.id,
                lease_token,
                None,
                error_code="APPLY_BUILD_IDENTITY_UNCONFIRMED",
                error_summary="CodeBuild identity did not match the durable apply request",
            )
            return True
        self._finish_generated_plan_apply_dispatch(run.id, lease_token, build)
        if build.status == "SUCCEEDED":
            self.reconcile_generated_plan_apply_build(build.build_id)
        return True

    def _claim_next_generated_plan_apply_run(
        self,
    ) -> tuple[GeneratedPlanApplyRun, str] | None:
        """Atomically claim one queued apply and assign an expiring worker lease."""
        candidate = self.db.scalar(
            select(GeneratedPlanApplyRun)
            .where(GeneratedPlanApplyRun.state == "QUEUED")
            .order_by(GeneratedPlanApplyRun.created_at, GeneratedPlanApplyRun.id)
            .limit(1)
        )
        if candidate is None:
            return None
        now = datetime.now(UTC)
        lease_token = secrets.token_hex(32)
        claimed = self.db.execute(
            update(GeneratedPlanApplyRun)
            .where(
                GeneratedPlanApplyRun.id == candidate.id,
                GeneratedPlanApplyRun.organization_id == candidate.organization_id,
                GeneratedPlanApplyRun.project_id == candidate.project_id,
                GeneratedPlanApplyRun.request_sha256 == candidate.request_sha256,
                GeneratedPlanApplyRun.state == "QUEUED",
                GeneratedPlanApplyRun.worker_claim_version == candidate.worker_claim_version,
            )
            .values(
                state="DISPATCHING",
                worker_claim_version=GeneratedPlanApplyRun.worker_claim_version + 1,
                worker_lease_token=lease_token,
                worker_lease_expires_at=now
                + timedelta(seconds=NOVA_APPLY_WORKER_LEASE_SECONDS),
                updated_at=now,
            )
            .execution_options(synchronize_session=False)
        )
        if claimed.rowcount != 1:
            self.db.rollback()
            return None
        self.db.commit()
        run = self.db.scalar(
            select(GeneratedPlanApplyRun)
            .where(GeneratedPlanApplyRun.id == candidate.id)
            .execution_options(populate_existing=True)
        )
        return (run, lease_token) if run is not None else None

    def _reconcile_expired_generated_plan_apply_leases(self) -> None:
        now = datetime.now(UTC)
        expired_ids = self.db.scalars(
            select(GeneratedPlanApplyRun.id).where(
                GeneratedPlanApplyRun.state == "DISPATCHING",
                GeneratedPlanApplyRun.worker_lease_expires_at <= now,
            )
        ).all()
        for run_id in expired_ids:
            self.db.execute(
                update(GeneratedPlanApplyRun)
                .where(
                    GeneratedPlanApplyRun.id == run_id,
                    GeneratedPlanApplyRun.state == "DISPATCHING",
                    GeneratedPlanApplyRun.worker_lease_expires_at <= now,
                )
                .values(
                    state="RECONCILIATION_REQUIRED",
                    worker_lease_token=None,
                    worker_lease_expires_at=None,
                    error_code="APPLY_DISPATCH_LEASE_EXPIRED",
                    error_summary="worker lease expired; build outcome must be reconciled",
                    updated_at=now,
                )
                .execution_options(synchronize_session=False)
            )
        if expired_ids:
            self.db.commit()

    def _finish_generated_plan_apply_dispatch(
        self,
        run_id: str,
        lease_token: str,
        build,
        *,
        error_code: str | None = None,
        error_summary: str | None = None,
    ) -> None:
        now = datetime.now(UTC)
        state = "RECONCILIATION_REQUIRED"
        result_metadata = None
        finished_at = now
        if build is not None:
            result_metadata = {
                "codebuild_status": build.status,
                "codebuild_build_arn": build.build_arn,
            }
            finished_at = None
            if build.status == "SUCCEEDED":
                # A successful CodeBuild status is only transport evidence. The
                # durable state advances after the exact encrypted result object
                # has been read and matched against the approved manifest.
                state = "BUILD_STARTED"
                finished_at = None
                error_code = None
                error_summary = None
            elif build.status in {"FAILED", "FAULT", "STOPPED", "TIMED_OUT"}:
                error_code = "APPLY_BUILD_FAILED"
                error_summary = (
                    "Terraform apply build failed; inspect state before any repair or retry"
                )
                finished_at = now
            else:
                state = "BUILD_STARTED"
                error_code = None
                error_summary = None
        changed = self.db.execute(
            update(GeneratedPlanApplyRun)
            .where(
                GeneratedPlanApplyRun.id == run_id,
                GeneratedPlanApplyRun.state == "DISPATCHING",
                GeneratedPlanApplyRun.worker_lease_token == lease_token,
                GeneratedPlanApplyRun.worker_lease_expires_at > now,
            )
            .values(
                state=state,
                codebuild_build_id=build.build_id if build is not None else None,
                codebuild_build_arn=build.build_arn if build is not None else None,
                worker_lease_token=None,
                worker_lease_expires_at=None,
                result_metadata=result_metadata,
                error_code=error_code,
                error_summary=error_summary,
                started_at=now if build is not None else None,
                finished_at=finished_at,
                updated_at=now,
            )
            .execution_options(synchronize_session=False)
        )
        if changed.rowcount == 1:
            self.db.commit()
        else:
            self.db.rollback()

    @staticmethod
    def _apply_failure_diagnostics(dispatcher: Any, build: Any) -> tuple[str, ...]:
        reader = getattr(dispatcher, "read_failure", None)
        if reader is None:
            return ()
        try:
            return tuple(reader(build.run_id, build.build_id, build.build_arn))
        except (NovaApplyDispatchError, ValueError, TypeError):
            return ()

    def reconcile_generated_plan_apply_build(self, build_id: str) -> bool:
        """Reconcile an event by querying the fixed CodeBuild project, never its payload."""
        project = os.getenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_PROJECT", "").strip()
        if not project:
            return False
        # CodeBuild state-change events carry the build ARN
        # (arn:...:build/<project>:<uuid>); the dispatcher takes <project>:<uuid>.
        build_id = build_id.rsplit("/", 1)[-1]
        try:
            dispatcher = self.nova_apply_dispatcher or NovaExactPlanApplyDispatcher.from_environment()
            if dispatcher is None:
                return False
            build = dispatcher.describe_build(build_id)
        except (NovaApplyDispatchError, ValueError):
            return False
        run = self.db.scalar(
            select(GeneratedPlanApplyRun).where(
                GeneratedPlanApplyRun.runner_run_id == build.run_id
            )
        )
        if (
            run is None
            or run.codebuild_project != project
            or (run.codebuild_build_id and run.codebuild_build_id != build.build_id)
            or (run.codebuild_build_arn and run.codebuild_build_arn != build.build_arn)
            or run.state
            not in {"DISPATCHING", "BUILD_STARTED", "RECONCILIATION_REQUIRED"}
        ):
            return False
        now = datetime.now(UTC)
        state = "BUILD_STARTED"
        result_metadata: dict[str, Any] | None = None
        error_code = None
        error_summary = None
        finished_at = None
        if build.status == "SUCCEEDED":
            try:
                artifact = self.db.get(GeneratedPlanArtifact, run.artifact_id)
                manifest = artifact.manifest if artifact is not None else None
                request_document = run.request_document
                tenant = manifest.get("tenant") if isinstance(manifest, dict) else None
                remote_state = manifest.get("remote_state") if isinstance(manifest, dict) else None
                target = manifest.get("target") if isinstance(manifest, dict) else None
                saved_plan = request_document.get("saved_plan") if isinstance(request_document, dict) else None
                workspace = (
                    request_document.get("execution_workspace")
                    if isinstance(request_document, dict)
                    else None
                )
                if (
                    artifact is None
                    or not isinstance(manifest, dict)
                    or not isinstance(request_document, dict)
                    or canonical_json_digest(manifest) != run.manifest_sha256
                    or artifact.manifest_sha256 != run.manifest_sha256
                    or artifact.organization_id != run.organization_id
                    or artifact.project_id != run.project_id
                    or artifact.revision_id != run.revision_id
                    or run.source_plan_run_id
                    not in {
                        getattr(self._artifact_source_run(artifact), "id", None),
                        artifact.run_id,
                    }
                    or canonical_json_digest(request_document) != run.request_sha256
                    or request_document.get("manifest_sha256") != run.manifest_sha256
                    or request_document.get("artifact_id") != run.artifact_id
                    or request_document.get("source_plan_run_id") != run.source_plan_run_id
                    or request_document.get("organization_id") != run.organization_id
                    or request_document.get("project_id") != run.project_id
                    or request_document.get("revision_id") != run.revision_id
                    or request_document.get("digests") != manifest.get("digests")
                    or request_document.get("target") != manifest.get("target")
                    or not isinstance(tenant, dict)
                    or tenant.get("organization_id") != run.organization_id
                    or tenant.get("project_id") != run.project_id
                    or tenant.get("revision_id") != run.revision_id
                    or not isinstance(saved_plan, dict)
                    or saved_plan.get("bucket") != artifact.artifact_bucket
                    or saved_plan.get("key") != artifact.artifact_key
                    or saved_plan.get("version_id") != artifact.artifact_version_id
                    or saved_plan.get("size_bytes") != artifact.artifact_size_bytes
                    or saved_plan.get("sha256") != artifact.saved_plan_sha256
                    or not isinstance(workspace, dict)
                    or workspace.get("bucket") != artifact.workspace_artifact_bucket
                    or workspace.get("key") != artifact.workspace_artifact_key
                    or workspace.get("version_id") != artifact.workspace_artifact_version_id
                    or workspace.get("size_bytes") != artifact.workspace_artifact_size_bytes
                    or workspace.get("sha256") != artifact.workspace_sha256
                    or not isinstance(remote_state, dict)
                    or not isinstance(target, dict)
                    or target.get("account_id") != artifact.target_account_id
                    or target.get("region") != artifact.region
                    or not isinstance(remote_state.get("state_id"), str)
                    or not isinstance(remote_state.get("scope_sha256"), str)
                    or not isinstance(target.get("account_id"), str)
                    or not isinstance(target.get("region"), str)
                ):
                    raise ValueError
                result, result_version_id, result_sha256 = dispatcher.read_result(
                    run.runner_run_id,
                    request_document,
                    build.build_id,
                    build.build_arn,
                    expected_state_id=remote_state["state_id"],
                    expected_state_scope_sha256=remote_state["scope_sha256"],
                    expected_account_id=target["account_id"],
                    expected_region=target["region"],
                )
                if (
                    result["terraform_version"] != artifact.terraform_version
                    or result["aws_provider_version"] != artifact.aws_provider_version
                ):
                    raise ValueError
                state = result["execution_status"]
                finished_at = now
                result_metadata = {
                    "codebuild_status": build.status,
                    "codebuild_build_arn": build.build_arn,
                    "result_key": dispatcher.result_key(build.build_arn),
                    "result_version_id": result_version_id,
                    "result_sha256": result_sha256,
                    "manifest_sha256": run.manifest_sha256,
                    "execution_status": result["execution_status"],
                    **({"teardown": result["teardown"]} if "teardown" in result else {"health": result["health"]}),
                    "state_id": result["state_id"],
                    "state_scope_sha256": result["state_scope_sha256"],
                }
            except (
                BotoCoreError,
                ClientError,
                NovaApplyDispatchError,
                OSError,
                TypeError,
                ValueError,
                KeyError,
            ):
                state = "RECONCILIATION_REQUIRED"
                error_code = "APPLY_RESULT_NOT_VERIFIED"
                error_summary = (
                    "The successful build result could not be matched to the approved saved plan; reconcile before any retry."
                )
                finished_at = now
        elif build.status in {"FAILED", "FAULT", "STOPPED", "TIMED_OUT"}:
            state = "RECONCILIATION_REQUIRED"
            error_code = "APPLY_BUILD_FAILED"
            error_summary = "Terraform apply build failed; inspect state before any repair or retry"
            finished_at = now
            diagnostics = self._apply_failure_diagnostics(dispatcher, build)
            if diagnostics:
                result_metadata = {"codebuild_status": build.status, "codebuild_build_arn": build.build_arn,
                                   "failure_diagnostics": list(diagnostics)}
        changed = self.db.execute(
            update(GeneratedPlanApplyRun)
            .where(
                GeneratedPlanApplyRun.id == run.id,
                GeneratedPlanApplyRun.runner_run_id == build.run_id,
                GeneratedPlanApplyRun.state.in_(
                    {"DISPATCHING", "BUILD_STARTED", "RECONCILIATION_REQUIRED"}
                ),
                or_(
                    GeneratedPlanApplyRun.codebuild_build_id.is_(None),
                    GeneratedPlanApplyRun.codebuild_build_id == build.build_id,
                ),
            )
            .values(
                state=state,
                codebuild_build_id=build.build_id,
                codebuild_build_arn=build.build_arn,
                worker_lease_token=None,
                worker_lease_expires_at=None,
                result_metadata=result_metadata or {
                    "codebuild_status": build.status,
                    "codebuild_build_arn": build.build_arn,
                },
                error_code=error_code,
                error_summary=error_summary,
                started_at=run.started_at or now,
                finished_at=finished_at,
                updated_at=now,
            )
            .execution_options(synchronize_session=False)
        )
        if changed.rowcount == 1:
            self.audit(
                Principal("system-nova-apply-worker", run.organization_id, "operator"),
                "generated_plan_apply.build_reconciled",
                "generated_plan_apply_run",
                run.id,
                {
                    "codebuild_project": project,
                    "codebuild_build_id": build.build_id,
                    "build_status": build.status,
                    "state": state,
                    "result_sha256": result_metadata.get("result_sha256")
                    if result_metadata
                    else None,
                    "error_code": error_code,
                },
            )
            self.db.commit()
            # The project's AWS Budget follows its deployment: created, or removed after a teardown.
            self.sync_spend_limit_after_apply(run.id, state)
            # Its alarms too: created for a healthy deploy, removed after a teardown.
            self.sync_alarms_after_apply(run.id, state)
            return True
        self.db.rollback()
        return False

    def run_next_cloud_execution(self) -> bool:
        """Claim and process one queued run without permitting duplicate owners."""
        self._scan_expired_cloud_execution_leases()
        claim = self._claim_next_cloud_execution_run()
        if claim is None:
            return False
        run, lease_token = claim
        work = (run.command or {}).get("universal_lifecycle_work")
        selected_instance_id: str | None = None
        resolved_module_inputs: dict[str, str] = {}
        if run.module_instances and isinstance(work, list):
            selected = next_dispatchable_work_item(
                work, {item.instance_id: item.state for item in run.module_instances}
            )
            if selected is None:
                self._mark_cloud_execution_reconciliation_required(
                    run.id, lease_token, "no dependency-ready module remained for a queued run"
                )
                return True
            selected_instance_id = str(selected["instance_id"])
            try:
                resolved_module_inputs = validate_module_inputs(
                    str(selected["module_id"]),
                    resolve_lifecycle_work_inputs(
                        work,
                        selected_instance_id,
                        {item.instance_id: item.outputs or {} for item in run.module_instances},
                        {item.instance_id: item.state for item in run.module_instances},
                        plan_digest=run.content_digest,
                    ),
                )
            except (TypeError, ValueError):
                run.state = "BLOCKED_MODULE_INPUTS_UNSUPPORTED"
                run.worker_lease_token = None
                run.worker_lease_expires_at = None
                run.evidence = {
                    **(run.evidence or {}),
                    "blocked_module_instance_id": selected_instance_id,
                    "failure_reason": "typed dependency inputs failed validation",
                }
                self.audit(
                    Principal("system-cloud-worker", run.organization_id, "operator"),
                    "cloud_execution.module_inputs_blocked",
                    "cloud_execution_run",
                    run.id,
                    {
                        "module_instance_id": selected_instance_id,
                        "input_names": sorted(
                            str(binding["input_name"]) for binding in selected["input_bindings"]
                        ),
                    },
                )
                self.db.commit()
                return True
            self._advance_cloud_execution_module_instances(
                run,
                module_outcomes={selected_instance_id: ModuleLifecycleOutcome(state="RUNNING")},
            )
            run.evidence = {
                **(run.evidence or {}),
                "active_module_instance_id": selected_instance_id,
            }
        else:
            self._advance_cloud_execution_module_instances(run, "RUNNING")
        self.db.commit()
        context = {
            "run_id": run.id,
            "profile": run.profile,
            "mode": run.mode,
            "digest": run.content_digest,
            "environment": (run.evidence or {}).get("execution_environment", {}),
            "lifecycle_work": (run.command or {}).get("universal_lifecycle_work"),
            "dispatch_instance_id": selected_instance_id,
            "resolved_module_inputs": resolved_module_inputs,
        }
        environment = context["environment"]
        source_token_error = False
        if (
            isinstance(environment, dict)
            and environment.get("DAVDEPLOY_CUSTOMER_SOURCE_PROVIDER") == "github_app"
            and environment.get("DAVDEPLOY_EXECUTION_OPERATION")
            in {"build-artifact", "build-push-image"}
        ):
            repository = str(environment.get("DAVDEPLOY_CUSTOMER_SOURCE_REPOSITORY") or "")
            if not repository:
                source_token_error = True
            else:
                try:
                    # Only for a repository the run's own workspace connected. The token
                    # exists only in this worker's memory and direct build request; it is
                    # never written to the durable run evidence or result record.
                    context["source_access_token"] = self.github_app.scoped_read_token(
                        run.organization_id, repository
                    )
                except (HTTPError, PermissionError, ValueError):
                    source_token_error = True
        heartbeat_stop = threading.Event()
        heartbeat = threading.Thread(
            target=self._renew_cloud_execution_lease,
            args=(run.id, lease_token, heartbeat_stop),
            daemon=True,
            name=f"davdeploy-cloud-run-lease-{run.id[:8]}",
        )
        heartbeat.start()
        try:
            if source_token_error:
                result = CloudExecutionResult(
                    "FAILED",
                    (),
                    {},
                    "Private GitHub access could not be verified for this build.",
                )
            else:
                result = self.cloud_execution.execute(context)
        except Exception as error:  # noqa: BLE001 - adapter may already have side effects
            self._mark_cloud_execution_reconciliation_required(
                run.id, lease_token, f"adapter raised {type(error).__name__}"
            )
            return True
        finally:
            heartbeat_stop.set()
            heartbeat.join(timeout=CLOUD_EXECUTION_WORKER_HEARTBEAT_SECONDS + 1)
        self._complete_cloud_execution_claim(run.id, lease_token, result)
        return True

    def _claim_next_cloud_execution_run(
        self,
    ) -> tuple[CloudExecutionRun, str] | None:
        """Atomically move one queued run to RUNNING and assign an unguessable lease."""
        candidate = self.db.scalar(
            select(CloudExecutionRun)
            .where(CloudExecutionRun.state == "QUEUED")
            .order_by(CloudExecutionRun.created_at, CloudExecutionRun.id)
            .limit(1)
        )
        if candidate is None:
            return None
        now = datetime.now(UTC)
        lease_token = secrets.token_hex(32)
        claimed = self.db.execute(
            update(CloudExecutionRun)
            .where(
                CloudExecutionRun.id == candidate.id,
                CloudExecutionRun.organization_id == candidate.organization_id,
                CloudExecutionRun.project_id == candidate.project_id,
                CloudExecutionRun.content_digest == candidate.content_digest,
                CloudExecutionRun.state == "QUEUED",
                CloudExecutionRun.worker_claim_version == candidate.worker_claim_version,
            )
            .values(
                state="RUNNING",
                worker_claim_version=CloudExecutionRun.worker_claim_version + 1,
                worker_lease_token=lease_token,
                worker_lease_expires_at=now
                + timedelta(seconds=CLOUD_EXECUTION_WORKER_LEASE_SECONDS),
                updated_at=now,
            )
            .execution_options(synchronize_session=False)
        )
        if claimed.rowcount != 1:
            self.db.rollback()
            return None
        self.db.commit()
        run = self.db.scalar(
            select(CloudExecutionRun)
            .where(CloudExecutionRun.id == candidate.id)
            .execution_options(populate_existing=True)
        )
        return (run, lease_token) if run is not None else None

    def _renew_cloud_execution_lease(
        self, run_id: str, lease_token: str, stop: threading.Event
    ) -> None:
        """Extend a live claim using an independent database session."""
        interval = CLOUD_EXECUTION_WORKER_HEARTBEAT_SECONDS
        bind = self.db.get_bind()
        while not stop.wait(interval):
            now = datetime.now(UTC)
            with Session(bind=bind) as heartbeat_db:
                renewed = heartbeat_db.execute(
                    update(CloudExecutionRun)
                    .where(
                        CloudExecutionRun.id == run_id,
                        CloudExecutionRun.state == "RUNNING",
                        CloudExecutionRun.worker_lease_token == lease_token,
                        CloudExecutionRun.worker_lease_expires_at > now,
                    )
                    .values(
                        worker_lease_expires_at=now
                        + timedelta(seconds=CLOUD_EXECUTION_WORKER_LEASE_SECONDS),
                        updated_at=now,
                    )
                    .execution_options(synchronize_session=False)
                )
                heartbeat_db.commit()
            if renewed.rowcount != 1:
                return

    def _scan_expired_cloud_execution_leases(self) -> None:
        """Flag expired claims for reconciliation without replaying external work."""
        global _last_cloud_execution_lease_scan
        scan_now = time.monotonic()
        with _cloud_execution_lease_scan_lock:
            if scan_now - _last_cloud_execution_lease_scan < CLOUD_EXECUTION_LEASE_SCAN_SECONDS:
                return
            _last_cloud_execution_lease_scan = scan_now

        now = datetime.now(UTC)
        # Do not infer abandonment for pre-lease RUNNING records. They may still
        # be owned by an older worker during a rolling deploy.
        expired = list(
            self.db.scalars(
                select(CloudExecutionRun).where(
                    CloudExecutionRun.state == "RUNNING",
                    CloudExecutionRun.worker_lease_token.is_not(None),
                    CloudExecutionRun.worker_lease_expires_at <= now,
                )
            )
        )
        for run in expired:
            old_token = run.worker_lease_token
            changed = self.db.execute(
                update(CloudExecutionRun)
                .where(
                    CloudExecutionRun.id == run.id,
                    CloudExecutionRun.state == "RUNNING",
                    CloudExecutionRun.worker_lease_token == old_token,
                    CloudExecutionRun.worker_lease_expires_at <= now,
                )
                .values(
                    state="RECONCILIATION_REQUIRED",
                    worker_lease_token=None,
                    worker_lease_expires_at=None,
                    updated_at=now,
                )
                .execution_options(synchronize_session=False)
            )
            if changed.rowcount != 1:
                continue
            run.state = "RECONCILIATION_REQUIRED"
            run.worker_lease_token = None
            run.worker_lease_expires_at = None
            run.evidence = {
                **(run.evidence or {}),
                "worker_reconciliation": {
                    "reason": "worker lease expired before a durable outcome was recorded",
                    "detected_at": now.isoformat(),
                    "previous_lease_token_sha256": hashlib.sha256(
                        str(old_token).encode()
                    ).hexdigest(),
                    "automatic_replay": False,
                },
            }
            active_instance_id = (run.evidence or {}).get("active_module_instance_id")
            if active_instance_id and any(
                item.instance_id == active_instance_id for item in run.module_instances
            ):
                self._advance_cloud_execution_module_instances(
                    run,
                    module_outcomes={
                        str(active_instance_id): ModuleLifecycleOutcome(
                            state="RECONCILIATION_REQUIRED"
                        )
                    },
                )
            else:
                self._advance_cloud_execution_module_instances(run, "RECONCILIATION_REQUIRED")
            self.audit(
                Principal("system-cloud-worker", run.organization_id, "operator"),
                "cloud_execution.lease_expired_reconciliation_required",
                "cloud_execution_run",
                run.id,
                {"automatic_replay": False, "digest": run.content_digest},
            )
        if expired:
            self.db.commit()

    def _mark_cloud_execution_reconciliation_required(
        self, run_id: str, lease_token: str, reason: str
    ) -> None:
        run = self.db.scalar(
            select(CloudExecutionRun)
            .where(
                CloudExecutionRun.id == run_id,
                CloudExecutionRun.state == "RUNNING",
                CloudExecutionRun.worker_lease_token == lease_token,
            )
            .execution_options(populate_existing=True)
        )
        if run is None:
            self.db.rollback()
            return
        run.state = "RECONCILIATION_REQUIRED"
        run.worker_lease_token = None
        run.worker_lease_expires_at = None
        run.evidence = {
            **(run.evidence or {}),
            "worker_reconciliation": {
                "reason": reason,
                "detected_at": datetime.now(UTC).isoformat(),
                "automatic_replay": False,
            },
        }
        active_instance_id = (run.evidence or {}).get("active_module_instance_id")
        if active_instance_id and any(
            item.instance_id == active_instance_id for item in run.module_instances
        ):
            self._advance_cloud_execution_module_instances(
                run,
                module_outcomes={
                    str(active_instance_id): ModuleLifecycleOutcome(state="RECONCILIATION_REQUIRED")
                },
            )
        else:
            self._advance_cloud_execution_module_instances(run, "RECONCILIATION_REQUIRED")
        self.audit(
            Principal("system-cloud-worker", run.organization_id, "operator"),
            "cloud_execution.adapter_outcome_uncertain",
            "cloud_execution_run",
            run.id,
            {"automatic_replay": False},
        )
        self.db.commit()

    def _complete_cloud_execution_claim(self, run_id: str, lease_token: str, result) -> bool:
        now = datetime.now(UTC)
        updated = self.db.execute(
            update(CloudExecutionRun)
            .where(
                CloudExecutionRun.id == run_id,
                CloudExecutionRun.state == "RUNNING",
                CloudExecutionRun.worker_lease_token == lease_token,
                CloudExecutionRun.worker_lease_expires_at > now,
            )
            .values(
                state=result.state,
                worker_lease_token=None,
                worker_lease_expires_at=None,
                updated_at=now,
            )
            .execution_options(synchronize_session=False)
        )
        if updated.rowcount != 1:
            self.db.rollback()
            return False
        run = self.db.scalar(
            select(CloudExecutionRun)
            .where(CloudExecutionRun.id == run_id)
            .execution_options(populate_existing=True)
        )
        if run is None:
            self.db.rollback()
            return False
        raw_build_id = (result.outputs or {}).get("codebuild_build_id")
        raw_build_arn = (result.outputs or {}).get("codebuild_build_arn")
        active_instance_id = (run.evidence or {}).get("active_module_instance_id")
        target_instance = next(
            (item for item in run.module_instances if item.instance_id == active_instance_id),
            None,
        )
        if target_instance is None and len(run.module_instances) == 1:
            target_instance = run.module_instances[0]
        if raw_build_id is not None:
            build_id = str(raw_build_id).rsplit("/", 1)[-1]
            if (
                not build_id
                or len(build_id) > 255
                or re.fullmatch(r"[A-Za-z0-9._:-]+", build_id) is None
            ):
                self.db.rollback()
                return False
            if raw_build_arn is not None and str(raw_build_arn).rsplit("/", 1)[-1] != build_id:
                self.db.rollback()
                return False
            if len(run.module_instances) > 1 and target_instance is None:
                self.db.rollback()
                return False
            if target_instance is not None:
                if target_instance.runner_build_id not in {None, build_id}:
                    self.db.rollback()
                    return False
                target_instance.runner_build_id = build_id
                target_instance.evidence = {
                    **(target_instance.evidence or {}),
                    "runner_build_id": build_id,
                }
        run.state = result.state
        run.worker_lease_token = None
        run.worker_lease_expires_at = None
        if target_instance is not None:
            self._advance_cloud_execution_module_instances(
                run,
                module_outcomes={
                    target_instance.instance_id: ModuleLifecycleOutcome(state=result.state)
                },
            )
        elif run.module_instances:
            # Older single-renderer rows may not have stored an active instance
            # identity. Preserve compatibility only when the target is unique.
            if len(run.module_instances) != 1:
                self.db.rollback()
                return False
            self._advance_cloud_execution_module_instances(run, result.state)
        run.outputs = {
            **(run.outputs or {}),
            **result.outputs,
            "operations": list(result.operations),
            "failure_reason": result.failure_reason,
        }
        run.evidence = {
            **(run.evidence or {}),
            "observed_by": "trusted-cloud-execution-worker",
            "observed_state": result.state,
        }
        self.audit(
            Principal("system-cloud-worker", run.organization_id, "operator"),
            "cloud_execution.observed",
            "cloud_execution_run",
            run.id,
            {"state": result.state, "failure_reason": result.failure_reason},
        )
        self.db.commit()
        return True

    def _advance_cloud_execution_module_instances(
        self,
        run: CloudExecutionRun,
        state: str | None = None,
        *,
        module_outcomes: Mapping[str, ModuleLifecycleOutcome] | None = None,
    ) -> None:
        """Persist scoped run or per-module outcomes with optimistic locking."""
        allowed_targets = {
            "QUEUED",
            "SUBMITTED",
            "RUNNING",
            "FAILED",
            "BLOCKED_CLOUD_EXECUTION_NOT_ENABLED",
            "SUCCEEDED_AWAITING_OBSERVATION",
            "PLAN_READY_FOR_REVIEW",
            "DESTROY_PLAN_READY_FOR_REVIEW",
            "HEALTHY",
            "DESTROYED_VERIFIED",
            "CLEANUP_VERIFIED",
            "ARTIFACT_READY",
            "IMAGE_BUILT_AWAITING_SERVICE_PLAN",
            "RECONCILIATION_REQUIRED",
        }
        if (state is None) == (module_outcomes is None):
            raise ValueError("provide either one run state or per-module outcomes")
        if state is not None:
            if state not in allowed_targets:
                raise ValueError("cloud worker returned an unsupported module-instance state")
            outcomes = {
                item.instance_id: ModuleLifecycleOutcome(state=state)
                for item in run.module_instances
            }
        else:
            if not module_outcomes:
                raise ValueError("per-module outcomes are required")
            instance_ids = {item.instance_id for item in run.module_instances}
            if not set(module_outcomes).issubset(instance_ids):
                raise ValueError("module outcome is outside its execution run graph")
            outcomes = dict(module_outcomes)
            module_ids = {item.instance_id: item.module_id for item in run.module_instances}
            for instance_id, outcome in outcomes.items():
                if not isinstance(instance_id, str) or not isinstance(
                    outcome, ModuleLifecycleOutcome
                ):
                    raise TypeError("module outcome has an invalid shape")
                if outcome.state not in allowed_targets:
                    raise ValueError("module outcome has an unsupported state")
                if outcome.outputs is not None:
                    validate_module_outputs(module_ids[instance_id], dict(outcome.outputs))
                try:
                    if outcome.outputs is not None:
                        json.dumps(dict(outcome.outputs), sort_keys=True)
                    if outcome.evidence is not None:
                        json.dumps(dict(outcome.evidence), sort_keys=True)
                except (TypeError, ValueError) as error:
                    raise ValueError("module outcome must contain JSON-safe data") from error
        allowed_sources = {
            "NOT_DISPATCHED": {
                "QUEUED",
                "SUBMITTED",
                "RUNNING",
                "FAILED",
                "BLOCKED_CLOUD_EXECUTION_NOT_ENABLED",
                "RECONCILIATION_REQUIRED",
            },
            "QUEUED": {
                "SUBMITTED",
                "RUNNING",
                "FAILED",
                "BLOCKED_CLOUD_EXECUTION_NOT_ENABLED",
                "RECONCILIATION_REQUIRED",
            },
            "SUBMITTED": {"RUNNING", *allowed_targets - {"QUEUED", "SUBMITTED", "RUNNING"}},
            "RUNNING": allowed_targets - {"QUEUED", "RUNNING"},
        }
        now = datetime.now(UTC).isoformat()
        for item in run.module_instances:
            if (
                item.execution_run_id != run.id
                or item.organization_id != run.organization_id
                or item.project_id != run.project_id
                or item.input_digest != run.content_digest
            ):
                raise ValueError("module instance is outside its execution run scope")
            outcome = outcomes.get(item.instance_id)
            if outcome is None:
                continue
            if item.state == outcome.state:
                same_outputs = outcome.outputs is None or dict(outcome.outputs) == (
                    item.outputs or {}
                )
                same_evidence = outcome.evidence is None or dict(outcome.evidence) == (
                    (item.evidence or {}).get("module_outcome", {})
                )
                if same_outputs and same_evidence:
                    continue
                raise ValueError("module outcome cannot overwrite an existing result")
            if (
                item.state not in allowed_sources
                or outcome.state not in allowed_sources[item.state]
            ):
                raise ValueError("module instance state cannot be replayed or overwritten")
            event = {
                "from": item.state,
                "to": outcome.state,
                "run_id": run.id,
                "recorded_at": now,
            }
            evidence = {**(item.evidence or {})}
            if outcome.evidence is not None:
                evidence["module_outcome"] = dict(outcome.evidence)
            evidence["transitions"] = [*evidence.get("transitions", []), event]
            values = {
                "state": outcome.state,
                "attempt": item.attempt + (1 if outcome.state == "RUNNING" else 0),
                "version": item.version + 1,
                "evidence": evidence,
                "updated_at": datetime.now(UTC),
            }
            if outcome.outputs is not None:
                values["outputs"] = dict(outcome.outputs)
            result = self.db.execute(
                update(CloudExecutionModuleInstance)
                .where(
                    CloudExecutionModuleInstance.id == item.id,
                    CloudExecutionModuleInstance.execution_run_id == run.id,
                    CloudExecutionModuleInstance.organization_id == run.organization_id,
                    CloudExecutionModuleInstance.project_id == run.project_id,
                    CloudExecutionModuleInstance.input_digest == run.content_digest,
                    CloudExecutionModuleInstance.state == item.state,
                    CloudExecutionModuleInstance.version == item.version,
                )
                .values(**values)
                .execution_options(synchronize_session=False)
            )
            if result.rowcount != 1:
                raise ValueError("module instance changed concurrently; refusing stale outcome")
            item.state = outcome.state
            item.attempt += 1 if outcome.state == "RUNNING" else 0
            item.version += 1
            item.evidence = evidence
            if outcome.outputs is not None:
                item.outputs = dict(outcome.outputs)

    def _schedule_next_cloud_execution_module(self, run: CloudExecutionRun) -> str | None:
        """Queue one dependency-ready instance, or fail closed on unresolved inputs."""
        work = (run.command or {}).get("universal_lifecycle_work")
        if not isinstance(work, list) or len(run.module_instances) <= 1:
            return None
        next_item = next_dispatchable_work_item(
            work, {item.instance_id: item.state for item in run.module_instances}
        )
        if next_item is None:
            return None
        instance_id = str(next_item["instance_id"])
        self._advance_cloud_execution_module_instances(
            run,
            module_outcomes={instance_id: ModuleLifecycleOutcome(state="QUEUED")},
        )
        run.state = "QUEUED"
        run.evidence = {
            **(run.evidence or {}),
            "next_module_instance_id": instance_id,
        }
        return "queued"

    def poll_customer_build(self, build_id: str, attempt: int = 0) -> bool:
        """Read one build in a customer's account, and queue the next read while it runs.

        The customer's CodeBuild events stay on their own event bus, so the build that
        ``CodeBuildCloudExecutionAdapter`` started is read on a delay until it ends.
        """
        if not is_customer_build(build_id):
            return False
        normalized = build_id.rsplit("/", 1)[-1]
        try:
            if self.reconcile_cloud_execution_build(normalized):
                return True
        except (CustomerBuildError, BotoCoreError, ClientError, ValueError, KeyError):
            self.db.rollback()
        run = next(
            (item for item in self.db.scalars(
                select(CloudExecutionRun).where(CloudExecutionRun.state == "SUBMITTED"))
             if (item.outputs or {}).get("codebuild_build_id") == normalized),
            None,
        )
        if run is None:
            return False  # finished, or not a run of ours: stop reading it
        if attempt + 1 >= MAX_POLL_ATTEMPTS:
            run.state = "FAILED"
            run.outputs = {
                **(run.outputs or {}),
                "failure_reason": (
                    "DavDeploy could not read the build's result from your AWS account. "
                    "Check that your DavDeploy connection stack is in place, then try again."
                ),
            }
            self._advance_cloud_execution_module_instances(run, run.state)
            self.audit(
                Principal("system-cloud-worker", run.organization_id, "operator"),
                "cloud_execution.customer_build_unreadable", "cloud_execution_run", run.id,
                {"build_id": normalized, "attempts": attempt + 1},
            )
            self.db.commit()
            return True
        region = build_region({"arn": (run.outputs or {}).get("codebuild_build_arn")})
        enqueue_poll(normalized, region=region, attempt=attempt + 1)
        return False

    def _build_clients(self, run: CloudExecutionRun, build_id: str) -> tuple[Any, Any]:
        """CodeBuild and Logs clients for the account a run's build ran in.

        A customer's packaging build runs in their own account; DavDeploy reads it
        from a build-only session of the connection's deploy role.
        """
        if not is_customer_build(build_id):
            return boto3.client("codebuild"), boto3.client("logs")
        environment = (run.evidence or {}).get("execution_environment") or {}
        region = build_region({"arn": (run.outputs or {}).get("codebuild_build_arn")})
        factory = getattr(self, "customer_build_session_factory", None)
        session = (factory or CodeBuildCloudExecutionAdapter._customer_session)(environment)
        return session.client("codebuild", region_name=region), session.client("logs", region_name=region)

    def reconcile_cloud_execution_build(self, build_id: str) -> bool:
        """Persist one CodeBuild completion received through the SQS event bridge."""
        normalized_build_id = build_id.rsplit("/", 1)[-1]
        linked_instances = list(
            self.db.scalars(
                select(CloudExecutionModuleInstance).where(
                    CloudExecutionModuleInstance.runner_build_id == normalized_build_id
                )
            )
        )
        if len(linked_instances) > 1:
            return False
        linked_instance = linked_instances[0] if linked_instances else None
        run = (
            self.db.get(CloudExecutionRun, linked_instance.execution_run_id)
            if linked_instance is not None
            else next(
                (
                    item
                    for item in self.db.scalars(
                        select(CloudExecutionRun).where(
                            CloudExecutionRun.state.in_(("SUBMITTED", "FAILED"))
                        )
                    )
                    # A failed execution is replayable only when the exact bounded
                    # CodeBuild job succeeded but artifact decryption/reading failed.
                    # Other failures must remain immutable and require a new run.
                    if item.state == "SUBMITTED"
                    or (item.outputs or {}).get("failure_reason")
                    == "runner result artifact URI is missing"
                    if normalized_build_id == (item.outputs or {}).get("codebuild_build_id")
                    or build_id == (item.outputs or {}).get("codebuild_build_arn")
                ),
                None,
            )
        )
        if not run:
            return False
        if linked_instance is not None and (
            linked_instance.execution_run_id != run.id
            or linked_instance.organization_id != run.organization_id
            or linked_instance.project_id != run.project_id
            or linked_instance.input_digest != run.content_digest
            or linked_instance.runner_build_id != normalized_build_id
        ):
            return False
        if run.state not in {"SUBMITTED", "FAILED"}:
            return False
        if run.state == "FAILED" and (run.outputs or {}).get("failure_reason") != (
            "runner result artifact URI is missing"
        ):
            return False
        if linked_instance is not None and linked_instance.state != "SUBMITTED":
            return False
        if linked_instance is not None and (
            (run.outputs or {}).get("codebuild_build_id")
            and (run.outputs or {}).get("codebuild_build_id") != normalized_build_id
        ):
            return False
        codebuild, logs = self._build_clients(run, normalized_build_id)
        response = codebuild.batch_get_builds(ids=[normalized_build_id])
        builds = response.get("builds") or []
        if not builds:
            return False
        build = builds[0]
        status = str(build.get("buildStatus") or "IN_PROGRESS")
        if status in {"IN_PROGRESS", "QUEUED"}:
            return False
        artifact: dict[str, Any] = {}
        typed_module_outputs: dict[str, str] | None = None
        artifact_error: str | None = None
        evidence = run.evidence or {}
        # Runs created before ticket147 stored the generated URI only inside
        # the durable execution context. Accept that generated legacy value,
        # while preferring the current explicit reconciliation field.
        result_uri = str(
            evidence.get("result_s3_uri")
            or (evidence.get("execution_environment") or {}).get(
                "DAVDEPLOY_EXECUTION_RESULT_S3_URI"
            )
            or ""
        )
        if status == "SUCCEEDED":
            try:
                if not result_uri.startswith("s3://"):
                    raise ValueError("runner result artifact URI is missing")
                artifact = _execution_result(run, evidence, result_uri)
                if (
                    not isinstance(artifact, dict)
                    or artifact.get("run_id") != run.id
                    or artifact.get("status") != "SUCCEEDED"
                ):
                    raise ValueError("runner result artifact does not match the execution run")
                if run.profile == "aws-serverless-api":
                    environment = evidence.get("execution_environment")
                    command = run.command or {}
                    if not isinstance(environment, dict) or not isinstance(command, dict):
                        raise ValueError("serverless run context is malformed")
                    expected_connection = str(
                        environment.get("DAVDEPLOY_CUSTOMER_CONNECTION_ID") or ""
                    )
                    expected_project = str(environment.get("DAVDEPLOY_CUSTOMER_PROJECT_ID") or "")
                    expected_phase = {
                        "build-artifact": "artifact-build",
                        "plan": "plan",
                        "destroy-plan": "destroy-plan",
                        "apply-saved-plan": "apply",
                        "health": "health",
                        "destroy-saved-plan": "destroy",
                        "verify-cleanup": "verify-cleanup",
                    }.get(str(environment.get("DAVDEPLOY_EXECUTION_OPERATION") or ""))
                    if (
                        artifact.get("schema_version") != "davdeploy.customer_execution_result.v1"
                        or not re.fullmatch(r"[a-f0-9]{64}", run.content_digest)
                        or artifact.get("plan_digest") != run.content_digest
                        or not expected_connection
                        or artifact.get("connection_id") != expected_connection
                        or not expected_project
                        or artifact.get("project_id") != expected_project
                        or not expected_phase
                        or artifact.get("phase") != expected_phase
                        or command.get("operation")
                        != environment.get("DAVDEPLOY_EXECUTION_OPERATION")
                        or not isinstance(artifact.get("detail"), dict)
                    ):
                        raise ValueError(
                            "serverless result does not match the approved run, connection, digest, and operation"
                        )
                    detail = artifact["detail"]
                    artifact_digest = str(detail.get("artifact_sha256") or "")
                    expected_artifact_uri = str(
                        environment.get("DAVDEPLOY_SERVERLESS_ARTIFACT_S3_URI") or ""
                    )
                    expected_source_commit = str(
                        environment.get("DAVDEPLOY_CUSTOMER_SOURCE_COMMIT") or ""
                    )
                    if expected_phase == "artifact-build" and (
                        detail.get("artifact_s3_uri") != expected_artifact_uri
                        or not re.fullmatch(r"[a-f0-9]{64}", artifact_digest)
                        or not re.fullmatch(r"[a-f0-9]{40}", expected_source_commit)
                        or detail.get("source_commit") != expected_source_commit
                    ):
                        raise ValueError("serverless artifact result is incomplete or mismatched")
                    if expected_phase in {"plan", "destroy-plan"} and (
                        detail.get("saved_plan_s3_uri")
                        != environment.get("DAVDEPLOY_EXECUTION_SAVED_PLAN_S3_URI")
                        or not re.fullmatch(
                            r"[a-f0-9]{64}", str(detail.get("saved_plan_sha256") or "")
                        )
                        or not isinstance(detail.get("plan_summary"), dict)
                        or not re.fullmatch(r"[a-f0-9]{64}", artifact_digest)
                        or artifact_digest
                        != environment.get("DAVDEPLOY_SERVERLESS_ARTIFACT_SHA256")
                    ):
                        raise ValueError("serverless saved-plan result is incomplete or mismatched")
                    if expected_phase == "apply" and (
                        not re.fullmatch(
                            r"[a-f0-9]{64}", str(detail.get("saved_plan_sha256") or "")
                        )
                        or detail.get("saved_plan_sha256")
                        != environment.get("DAVDEPLOY_EXECUTION_SAVED_PLAN_SHA256")
                        or not re.fullmatch(r"[a-f0-9]{64}", artifact_digest)
                        or artifact_digest
                        != environment.get("DAVDEPLOY_SERVERLESS_ARTIFACT_SHA256")
                        or not isinstance(detail.get("outputs"), dict)
                    ):
                        raise ValueError("serverless apply result is incomplete")
                    if expected_phase == "apply":
                        typed_module_outputs = normalize_renderer_outputs(
                            "aws-serverless-api", detail["outputs"]
                        )
                    if expected_phase == "health" and (
                        not isinstance(detail.get("endpoint"), str)
                        or not detail["endpoint"].startswith("https://")
                        or not isinstance(detail.get("response"), str)
                    ):
                        raise ValueError("serverless health result is incomplete")
                    if expected_phase == "health":
                        prior_apply = self.db.scalar(
                            select(CloudExecutionRun)
                            .where(
                                CloudExecutionRun.organization_id == run.organization_id,
                                CloudExecutionRun.revision_id == run.revision_id,
                                CloudExecutionRun.profile == "aws-serverless-api",
                                CloudExecutionRun.state == "SUCCEEDED_AWAITING_OBSERVATION",
                                CloudExecutionRun.content_digest == run.content_digest,
                                CloudExecutionRun.id != run.id,
                            )
                            .order_by(CloudExecutionRun.created_at.desc())
                            .limit(1)
                        )
                        prior_outputs = (
                            ((prior_apply.outputs or {}).get("runner_artifact") or {})
                            .get("detail", {})
                            .get("outputs", {})
                            if prior_apply
                            else {}
                        )
                        applied_endpoint = prior_outputs.get("api_endpoint", {})
                        if isinstance(applied_endpoint, dict):
                            applied_endpoint = applied_endpoint.get("value")
                        if detail["endpoint"] != applied_endpoint:
                            raise ValueError(
                                "serverless health endpoint does not match the approved apply output"
                            )
                    if (
                        expected_phase in {"destroy", "verify-cleanup"}
                        and detail.get("cleanup") != "confirmed_absent"
                    ):
                        raise ValueError("serverless cleanup result did not confirm absence")
                    if expected_phase == "destroy" and detail.get(
                        "saved_plan_sha256"
                    ) != environment.get("DAVDEPLOY_EXECUTION_SAVED_PLAN_SHA256"):
                        raise ValueError(
                            "serverless destroy result does not match the approved plan"
                        )
            except (
                BotoCoreError,
                ClientError,
                UnicodeDecodeError,
                ValueError,
                json.JSONDecodeError,
            ) as error:
                # Artifact integrity failure must never become deployment success.
                artifact_error = str(error)
        if status != "SUCCEEDED" or artifact_error:
            run.state = "FAILED"
        elif run.mode in {
            "AUTHENTICATED_TERRAFORM_PLAN",
            "AUTHENTICATED_TERRAFORM_DESTROY_PLAN",
        }:
            review = self.db.get(TerraformPlanReview, run.terraform_plan_review_id)
            detail = artifact.get("detail") or {}
            if (
                not review
                or not detail.get("saved_plan_s3_uri")
                or not detail.get("saved_plan_sha256")
            ):
                run.state = "FAILED"
                artifact_error = (
                    "authenticated plan completion did not contain a saved plan artifact"
                )
            else:
                review.state = (
                    "AUTHENTICATED_DESTROY_PLAN_REVIEWED"
                    if run.mode == "AUTHENTICATED_TERRAFORM_DESTROY_PLAN"
                    else "AUTHENTICATED_PLAN_REVIEWED"
                )
                review.evidence = {
                    **(review.evidence or {}),
                    "real_plan_artifact": detail,
                    "runner_result_s3_uri": result_uri,
                    "reviewed_at": datetime.now(UTC).isoformat(),
                }
                run.state = review.state
        elif run.profile == "aws-serverless-api":
            phase = str(artifact.get("phase") or "")
            run.state = {
                "artifact-build": "ARTIFACT_READY",
                "plan": "PLAN_READY_FOR_REVIEW",
                "destroy-plan": "DESTROY_PLAN_READY_FOR_REVIEW",
                "apply": "SUCCEEDED_AWAITING_OBSERVATION",
                "health": "HEALTHY",
                "destroy": "DESTROYED_VERIFIED",
                "verify-cleanup": "CLEANUP_VERIFIED",
            }[phase]
        else:
            detail = artifact.get("detail") or {}
            if run.mode == "AUTHENTICATED_APP_RUNNER_DESTROY":
                run.state = (
                    "DESTROYED_VERIFIED"
                    if detail.get("destroy_proof") == "confirmed_absent"
                    else "FAILED"
                )
            elif run.mode == "AUTHENTICATED_APP_RUNNER_IMAGE_BUILD":
                run.state = (
                    "IMAGE_BUILT_AWAITING_SERVICE_PLAN"
                    if detail.get("image_identifier") and detail.get("source_commit")
                    else "FAILED"
                )
                if run.state == "FAILED":
                    artifact_error = (
                        "image build completion did not contain immutable image evidence"
                    )
            else:
                run.state = "SUCCEEDED_AWAITING_OBSERVATION"
        run.outputs = {
            **(run.outputs or {}),
            "codebuild_status": status,
            "codebuild_completed_at": str(build.get("buildComplete") or ""),
            "runner_artifact": (artifact or None) if artifact_error is None else None,
            "terraform_outputs": (artifact.get("detail") or {})
            if run.mode == "AUTHENTICATED_APP_RUNNER_APPLY"
            else (artifact.get("detail") or {}).get("outputs")
            if run.profile == "aws-serverless-api"
            and artifact.get("phase") == "apply"
            and artifact_error is None
            else None,
            "image_build": (artifact.get("detail") or {})
            if run.mode == "AUTHENTICATED_APP_RUNNER_IMAGE_BUILD"
            else None,
            "destroy_proof": (artifact.get("detail") or {}).get("destroy_proof")
            or (artifact.get("detail") or {}).get("cleanup"),
            "failure_reason": artifact_error
            or (None if status == "SUCCEEDED"
                else _packaging_failure(run, build, status, logs) or "Bounded CodeBuild runner failed."),
        }
        # A missing result object is the one replayable CodeBuild case. Keep
        # the graph node submitted until the exact same completed build can be
        # reconciled; do not make the provisional read failure terminal.
        should_wake_worker = False
        if artifact_error != "runner result artifact URI is missing":
            target_instance = linked_instance
            if (
                target_instance is None
                and len(run.module_instances) == 1
                and (run.outputs or {}).get("codebuild_build_id") == normalized_build_id
            ):
                # Legacy single-module runs can still bind the callback using
                # their unique run-level CodeBuild identity.
                target_instance = run.module_instances[0]
            if target_instance is None:
                # Compatibility for pre-migration single-renderer runs that
                # have only the old run-level build identity.
                self._advance_cloud_execution_module_instances(run, run.state)
            else:
                module_state = run.state
                if status == "SUCCEEDED" and artifact_error is None:
                    if run.mode == "AUTHENTICATED_TERRAFORM_PLAN":
                        module_state = "PLAN_READY_FOR_REVIEW"
                    elif run.mode == "AUTHENTICATED_TERRAFORM_DESTROY_PLAN":
                        module_state = "DESTROY_PLAN_READY_FOR_REVIEW"
                outcome = ModuleLifecycleOutcome(
                    state=module_state,
                    evidence={
                        "runner_build_id": normalized_build_id,
                        "runner_build_status": status,
                    },
                    outputs=typed_module_outputs,
                )
                self._advance_cloud_execution_module_instances(
                    run,
                    module_outcomes={target_instance.instance_id: outcome},
                )
                if status == "SUCCEEDED" and artifact_error is None:
                    should_wake_worker = self._schedule_next_cloud_execution_module(run) == "queued"
        self.audit(
            Principal("system-cloud-worker", run.organization_id, "operator"),
            "cloud_execution.codebuild_completed",
            "cloud_execution_run",
            run.id,
            {"build_id": build_id, "status": status},
        )
        self.db.commit()
        if should_wake_worker:
            self._wake_worker("cloud_execution", run.id)
        return True

    def reconcile_cloud_execution_run_result(
        self, principal: Principal, run_id: str
    ) -> dict[str, Any]:
        """Replay only a safely retryable completed CodeBuild result read."""
        if not self._is_workspace_administrator(principal):
            raise PermissionError("only a workspace administrator can reconcile cloud runs")
        run = self.db.get(CloudExecutionRun, run_id)
        if not run or run.organization_id != principal.organization_id:
            raise PermissionError("cloud execution run not found in this organization")
        if (run.outputs or {}).get("failure_reason") != "runner result artifact URI is missing":
            raise ValueError("cloud execution run is not eligible for result reconciliation")
        build_id = str((run.outputs or {}).get("codebuild_build_id") or "")
        if not build_id:
            raise ValueError("cloud execution run has no CodeBuild build identifier")
        if not self.reconcile_cloud_execution_build(build_id):
            raise ValueError("cloud execution result is not ready for reconciliation")
        refreshed = self.db.get(CloudExecutionRun, run_id)
        assert refreshed is not None
        self.audit(
            principal,
            "cloud_execution.result_reconciled",
            "cloud_execution_run",
            run_id,
            {"build_id": build_id, "state": refreshed.state},
        )
        self.db.commit()
        return self._cloud_execution_run_payload(refreshed)

    def _latest_execution_dependency(
        self,
        model: Any,
        organization_id: str,
        revision_id: str,
        content_digest: str,
        item_id: str | None,
    ) -> Any | None:
        query = select(model).where(
            model.organization_id == organization_id,
            model.revision_id == revision_id,
            model.content_digest == content_digest,
        )
        if item_id:
            query = query.where(model.id == item_id)
        return self.db.scalar(query.order_by(model.created_at.desc()).limit(1))

    @staticmethod
    def _cloud_execution_run_payload(run: CloudExecutionRun) -> dict[str, Any]:
        return {
            "id": run.id,
            "revision_id": run.revision_id,
            "project_id": run.project_id,
            "profile": run.profile,
            "state": run.state,
            "mode": run.mode,
            "attempt": run.attempt,
            "terraform_render_id": run.terraform_render_id,
            "preflight_id": run.preflight_id,
            "terraform_plan_review_id": run.terraform_plan_review_id,
            "command": run.command,
            "evidence": run.evidence,
            "outputs": run.outputs,
            "module_instances": [
                {
                    "project_id": item.project_id,
                    "instance_id": item.instance_id,
                    "module_id": item.module_id,
                    "state": item.state,
                    "operation": item.operation,
                    "attempt": item.attempt,
                    "input_digest": item.input_digest,
                    "dependencies": item.dependencies,
                    "outputs": item.outputs,
                    "evidence": item.evidence,
                    "version": item.version,
                }
                for item in run.module_instances
            ],
            "content_digest": run.content_digest,
            "requested_by_subject": run.requested_by_subject,
            "created_at": run.created_at.isoformat() if run.created_at else None,
            "execution": "CLOUD_EXECUTION_REQUEST_RECORD",
            "boundary": (
                "This is execution-history/governance evidence. It is not proof of AWS "
                "deployment unless a later run records observed AWS outputs/resources."
            ),
        }

    def cloud_execution_runs(self, principal: Principal) -> list[dict[str, Any]]:
        return [
            self._cloud_execution_run_payload(run)
            for run in self.db.scalars(
                select(CloudExecutionRun)
                .where(CloudExecutionRun.organization_id == principal.organization_id)
                .order_by(CloudExecutionRun.created_at.desc())
            )
        ]

    def cloud_execution_run_evidence(self, principal: Principal, run_id: str) -> dict[str, Any]:
        run = self.db.get(CloudExecutionRun, run_id)
        if not run or run.organization_id != principal.organization_id:
            raise PermissionError("cloud execution run not found in this organization")
        revision = self.db.get(InfrastructurePlanRevision, run.revision_id)
        if not revision or revision.organization_id != principal.organization_id:
            raise PermissionError("cloud execution revision not found in this organization")
        plan = self.db.get(InfrastructurePlan, revision.infrastructure_plan_id)
        if not plan or plan.organization_id != principal.organization_id:
            raise PermissionError("cloud execution plan not found in this organization")
        content = revision.content
        application = content.get("application_analysis", {})
        target = content.get("target", {})
        outputs = run.outputs or {}
        blockers = list((run.evidence or {}).get("blockers") or [])
        return {
            "kind": "davdeploy.cloud_execution_evidence.v1",
            "run": self._cloud_execution_run_payload(run),
            "project": {
                "id": plan.project_id,
                "title": plan.title,
                "creator_subject": plan.creator_subject,
            },
            "approved_plan": {
                "revision_id": revision.id,
                "revision": revision.revision_number,
                "digest": revision.content_digest,
                "state": revision.state,
                "submitted_by_subject": revision.submitted_by_subject,
                "submitted_at": revision.submitted_at.isoformat()
                if revision.submitted_at
                else None,
            },
            "source": {
                "repository": application.get("repository"),
                "branch": application.get("branch"),
                "commit": application.get("commit_sha") or "unresolved-local-fixture",
            },
            "target": {
                "provider": "aws",
                "account_id": target.get("account_id"),
                "region": target.get("region"),
                "profile": run.profile,
            },
            "terraform": {
                "render_id": run.terraform_render_id,
                "preflight_id": run.preflight_id,
                "plan_review_id": run.terraform_plan_review_id,
                "command": run.command,
                "state": run.state,
            },
            "observed": {
                "outputs": outputs,
                "resources": outputs.get("resources_created", []),
                "destroy_proof": outputs.get("destroy_proof") or "not_executed_no_destroy_proof",
                "failure_reason": "; ".join(blockers) if blockers else None,
            },
            "boundary": (
                "This evidence reflects davdeploy product records. It is not cloud execution "
                "proof unless the run contains observed AWS outputs/resources from an enabled apply path."
            ),
        }

    def cloud_role_contract(self, principal: Principal, connection_id: str) -> dict[str, str | int]:
        connection = self.db.get(CloudConnection, connection_id)
        if not connection or connection.organization_id != principal.organization_id:
            raise PermissionError("cloud connection not found in this organization")
        return self.cloud_discovery.role_contract(connection.id).__dict__ | {
            "execution": "SIMULATED"
        }

    def _project(self, principal: Principal, project_id: str) -> Project:
        project = self.db.get(Project, project_id)
        if not project or project.organization_id != principal.organization_id:
            raise PermissionError("project not found in this organization")
        return project

    @staticmethod
    def _generated_plan_ownership_scope(
        principal: Principal,
        project_id: str,
        plan_id: str,
        revision_id: str,
        environment_id: str | None,
    ) -> PlanOwnershipScope:
        """Bind plan tags to the currently authenticated tenant and revision."""
        # The current tenant model maps one workspace to the organization ID.
        return PlanOwnershipScope(
            organization_id=principal.organization_id,
            workspace_id=principal.organization_id,
            project_id=project_id,
            plan_id=plan_id,
            revision_id=revision_id,
            environment_id=environment_id,
        )

    def create_intent(
        self,
        principal: Principal,
        project_id: str,
        prompt: str,
        source_repository: str | None,
        cloud_connection_id: str | None,
        idempotency_key: str,
    ) -> WorkloadIntent:
        with self._trace("davdeploy.intent.interpret") as span:
            span.set_attribute("davdeploy.organization_id", principal.organization_id)
            return self._create_intent(
                principal,
                project_id,
                prompt,
                source_repository,
                cloud_connection_id,
                idempotency_key,
            )

    def _create_intent(
        self,
        principal: Principal,
        project_id: str,
        prompt: str,
        source_repository: str | None,
        cloud_connection_id: str | None,
        idempotency_key: str,
    ) -> WorkloadIntent:
        project = self._project(principal, project_id)
        if cloud_connection_id:
            connection = self.db.get(CloudConnection, cloud_connection_id)
            if not connection or connection.organization_id != principal.organization_id:
                raise PermissionError("cloud connection not found in this organization")
        existing = self.db.scalar(
            select(WorkloadIntent).where(
                WorkloadIntent.organization_id == principal.organization_id,
                WorkloadIntent.idempotency_key == idempotency_key,
            )
        )
        if existing:
            if existing.prompt != prompt or existing.project_id != project_id:
                raise ValueError("idempotency key conflicts with a different request")
            return existing
        selected_repository = source_repository or project.repository_url
        repository_analysis = self._require_supported_repository(
            principal, project, selected_repository
        )
        tenant = TenantScope(
            organization_id=principal.organization_id,
            workspace_id=principal.organization_id,
            project_id=project.id,
            actor_id=principal.subject,
        )
        interpretation = self.intent_provider.interpret(prompt, selected_repository, tenant)
        self._record_model_usage(principal, interpretation.model_metadata)
        if interpretation.request_scope == IntentScope.OUT_OF_SCOPE:
            # Keep model usage evidence even when scope validation rejects the
            # request; no workload intent or plan is stored in this path.
            self.db.commit()
            raise IntentOutOfScopeError()
        spec = interpretation.spec
        if spec is None:
            raise ModelGatewayUnavailable("intent provider returned no workload specification")
        spec_payload = spec.model_dump(mode="json")
        if repository_analysis:
            repository_runtime = self._runtime_from_repository(repository_analysis.analysis)
            spec_payload["repository_analysis"] = repository_analysis.analysis
            if repository_runtime and spec_payload.get("runtime") in {None, "containerized"}:
                spec_payload["runtime"] = repository_runtime
            spec_payload["containerized"] = bool(
                spec_payload.get("containerized")
                or "containerized" in repository_analysis.analysis.get("runtime_hints", [])
                or "Dockerfile" in repository_analysis.analysis.get("manifests", [])
            )
            requested = set(spec_payload.get("capability_requirements", []))
            repository_capabilities = self._capabilities_from_repository_analysis(
                repository_analysis.analysis
            )
            if requested & _DATABASE_CAPABILITIES:
                # The request names its database: a driver in the repository (often used by
                # another part of it, such as a container beside the function) adds no second one.
                repository_capabilities -= _DATABASE_CAPABILITIES
            if repository_capabilities & _DATABASE_CAPABILITIES:
                spec_payload["stateful"] = True
            if repository_capabilities:
                spec_payload["capability_requirements"] = sorted(requested | repository_capabilities)
        state = LifecycleState.NEEDS_INPUT if spec.unknowns else LifecycleState.PLANNED
        intent = WorkloadIntent(
            organization_id=principal.organization_id,
            project_id=project.id,
            requester_subject=principal.subject,
            prompt=prompt,
            idempotency_key=idempotency_key,
            state=state,
            spec={
                **spec_payload,
                "cloud_connection_id": cloud_connection_id,
                "questions": [question.model_dump() for question in interpretation.questions],
                "model_metadata": interpretation.model_metadata,
            },
        )
        self.db.add(intent)
        self.db.flush()
        self.audit(
            principal,
            "intent.interpreted",
            "workload_intent",
            intent.id,
            {
                "state": state,
                "unknowns": spec.unknowns,
                "model_call": interpretation.model_metadata,
            },
        )
        self.db.commit()
        return intent

    def _record_model_usage(self, principal: Principal, metadata: dict[str, Any] | None) -> None:
        if not metadata:
            return
        usage = metadata.get("usage") or {}
        detail = {
            "request_id": metadata.get("request_id"),
            "provider": metadata.get("provider"),
            "model": metadata.get("model"),
            "prompt_version": metadata.get("prompt_version"),
        }
        for field in (
            "attempt_count",
            "retry_count",
            "latency_ms",
            "measured_at",
            "estimated_cost_usd",
            "failure",
            "evidence",
        ):
            if field in metadata:
                detail[field] = metadata[field]
        detail["input_tokens"] = int(usage.get("input_tokens") or 0)
        detail["output_tokens"] = int(usage.get("output_tokens") or 0)
        for metric, quantity in (
            ("model_calls", 1),
            ("model_input_tokens", int(usage.get("input_tokens") or 0)),
            ("model_output_tokens", int(usage.get("output_tokens") or 0)),
        ):
            self.db.add(
                UsageRecord(
                    organization_id=principal.organization_id,
                    metric=metric,
                    quantity=quantity,
                    source="model_gateway",
                    detail=detail,
                )
            )

    @staticmethod
    def _runtime_from_repository(analysis: dict[str, Any]) -> str | None:
        hints = analysis.get("framework_hints", []) + analysis.get("runtime_hints", [])
        if "fastapi" in hints:
            return "python-fastapi"
        if "django" in hints:
            return "python-django"
        if "next" in hints:
            return "node-nextjs"
        if "node" in hints:
            return "node"
        if "python" in hints:
            return "python"
        return None

    @staticmethod
    def _capabilities_from_repository_analysis(analysis: dict[str, Any]) -> set[str]:
        """Map safe repository hints to customer needs, never cloud-service choices."""

        hints = " ".join(
            str(item).lower()
            for field in ("framework_hints", "runtime_hints", "data_hints", "deployment_hints")
            for item in analysis.get(field, [])
        )
        capabilities: set[str] = set()
        # A database driver in the manifests: a server database is relational data, MongoDB is
        # NoSQL and Redis is a cache; SQLite is a file inside the app and needs no service.
        databases = {str(item).lower() for item in analysis.get("database_hints", [])}
        if databases & {"postgresql", "mysql"}:
            capabilities.add("relational_data")
        if "mongodb" in databases:
            capabilities.add("nosql_data")
        if "redis" in databases:
            capabilities.add("cache")
        if any(token in hints for token in ("postgres", "mysql", "prisma", "sqlalchemy")):
            capabilities.add("relational_data")
        if any(token in hints for token in ("dynamodb", "mongodb")):
            capabilities.add("nosql_data")
        if any(token in hints for token in ("redis", "valkey", "memcached")):
            capabilities.add("cache")
        if any(token in hints for token in ("websocket", "socket.io", "graphql")):
            capabilities.add("realtime")
        if any(token in hints for token in ("celery", "bull", "rq", "worker")):
            capabilities.add("jobs")
        return capabilities

    def _intent(self, principal: Principal, intent_id: str) -> WorkloadIntent:
        intent = self.db.get(WorkloadIntent, intent_id)
        if not intent or intent.organization_id != principal.organization_id:
            raise PermissionError("intent not found in this organization")
        return intent

    def plan_intent(self, principal: Principal, intent_id: str) -> DeploymentPlan:
        with self._trace("davdeploy.architecture.plan"):
            return self._plan_intent(principal, intent_id)

    def _plan_intent(self, principal: Principal, intent_id: str) -> DeploymentPlan:
        intent = self._intent(principal, intent_id)
        spec = WorkloadSpec.model_validate(intent.spec)
        if spec.unknowns:
            raise ValueError(f"missing material requirements: {', '.join(spec.unknowns)}")
        connection_id = str(intent.spec.get("cloud_connection_id") or "local-aws-fixture")
        requested_region = spec.region_constraints[0] if spec.region_constraints else "us-east-1"
        inventory = self._planning_inventory(principal, connection_id, requested_region)
        architecture = self.planner.plan(spec, inventory)
        stored = self.db.scalar(
            select(StoredArchitecturePlan).where(StoredArchitecturePlan.intent_id == intent.id)
        )
        if not stored:
            stored = StoredArchitecturePlan(
                organization_id=principal.organization_id,
                intent_id=intent.id,
                plan=architecture.model_dump(mode="json"),
            )
            self.db.add(stored)
        with self._trace("davdeploy.policy.evaluate"):
            decision = self.policy.evaluate(principal, spec, PlanAction.DEPLOY)
        payload = {
            "action": PlanAction.DEPLOY,
            "intent_id": intent.id,
            "cloud_connection_id": intent.spec.get("cloud_connection_id"),
            "spec": spec.model_dump(mode="json"),
            "architecture": architecture.model_dump(mode="json"),
            "inventory": inventory.model_dump(mode="json"),
            "policy": {"result": decision.result, "reason": decision.reason},
        }
        digest = plan_hash(payload)
        existing = self.db.scalar(select(DeploymentPlan).where(DeploymentPlan.plan_hash == digest))
        if existing:
            return existing
        state = {
            PolicyResult.ALLOW: LifecycleState.PLANNED,
            PolicyResult.DENY: LifecycleState.POLICY_DENIED,
            PolicyResult.APPROVAL_REQUIRED: LifecycleState.APPROVAL_REQUIRED,
        }[decision.result]
        plan = DeploymentPlan(
            organization_id=principal.organization_id,
            intent_id=intent.id,
            requester_subject=principal.subject,
            action=PlanAction.DEPLOY,
            state=state,
            plan_hash=digest,
            policy_result=decision.result,
            payload=payload,
        )
        self.db.add(plan)
        intent.state = state
        self.db.flush()
        self.audit(
            principal,
            "deployment_plan.created",
            "deployment_plan",
            plan.id,
            {"hash": digest, "policy": decision.result, "reason": decision.reason},
        )
        self.db.commit()
        return plan

    def _planning_inventory(
        self, principal: Principal, connection_id: str, requested_region: str
    ) -> CloudInventorySnapshot:
        """Use the freshest verified customer discovery evidence when a connection is selected.

        The planner does not call AWS from a browser request. It consumes a durable,
        tenant-scoped snapshot produced by the trusted discovery worker. Fixture
        discovery remains the explicit fallback for local planning without a connection.
        """
        if connection_id == "local-aws-fixture":
            return self.cloud_discovery.inventory(connection_id, requested_region)
        connection = self._cloud_connection(principal, connection_id)
        if connection.setup_state != "VERIFIED":
            raise ValueError("selected cloud connection must be verified before planning")
        snapshot = self.db.scalar(
            select(StoredCloudInventorySnapshot)
            .where(
                StoredCloudInventorySnapshot.organization_id == principal.organization_id,
                StoredCloudInventorySnapshot.cloud_connection_id == connection.id,
                StoredCloudInventorySnapshot.region == requested_region,
            )
            .order_by(StoredCloudInventorySnapshot.captured_at.desc())
            .limit(1)
        )
        if not snapshot:
            raise ValueError("selected cloud connection has no verified inventory for this region")
        return CloudInventorySnapshot.model_validate(snapshot.snapshot)

    def _plan(self, principal: Principal, plan_id: str) -> DeploymentPlan:
        plan = self.db.get(DeploymentPlan, plan_id)
        if not plan or plan.organization_id != principal.organization_id:
            raise PermissionError("deployment plan not found in this organization")
        return plan

    def get_plan(self, principal: Principal, plan_id: str) -> DeploymentPlan:
        return self._plan(principal, plan_id)

    def _customer_target_environment(
        self,
        principal: Principal,
        project_id: str,
        connection_id: str,
        region: str,
        requested_environments: list[Any],
    ) -> Environment:
        """Bind a stable project environment for remote Terraform state.

        The state service scopes state by organization, project, environment,
        account and region, so every revision for the same project, connection,
        region and environment type reuses one environment. It is a binding, not
        fixture work: no execution job is queued and no worker selects by it.
        """
        environment_type = (
            EnvironmentName.PRODUCTION
            if EnvironmentName.PRODUCTION in requested_environments
            and EnvironmentName.STAGING not in requested_environments
            else EnvironmentName.STAGING
        )
        binding = {
            "kind": "customer-plan-target",
            "connection_id": connection_id,
            "region": region,
        }
        for environment in self.db.scalars(
            select(Environment)
            .where(
                Environment.organization_id == principal.organization_id,
                Environment.project_id == project_id,
                Environment.environment_type == environment_type,
            )
            .order_by(Environment.created_at)
        ):
            if environment.desired_state.get("state_binding") == binding:
                return environment
        environment = Environment(
            organization_id=principal.organization_id,
            project_id=project_id,
            name=f"{project_id[:8]}-{environment_type}-{region}",
            environment_type=environment_type,
            state=LifecycleState.PLANNED,
            desired_state={"state_binding": binding},
            observed_state={},
        )
        self.db.add(environment)
        self.db.flush()
        self.audit(
            principal,
            "environment.bound_for_customer_plan",
            "environment",
            environment.id,
            binding,
        )
        return environment

    def create_customer_plan_review(
        self, principal: Principal, deployment_plan_id: str
    ) -> InfrastructurePlanRevision:
        """Create the customer-facing DRAFT review from one validated AWS recommendation.

        The source deployment plan remains an execution contract. This separate business
        plan is intentionally DRAFT and cannot cause any cloud mutation.
        """
        deployment = self._plan(principal, deployment_plan_id)
        if deployment.action != PlanAction.DEPLOY:
            raise ValueError("only an AWS deployment recommendation can create a customer review")
        intent = self._intent(principal, str(deployment.intent_id))
        project = self._project(principal, intent.project_id)
        architecture = deployment.payload["architecture"]
        repository = self.db.scalar(
            select(RepositoryConnection).where(
                RepositoryConnection.organization_id == principal.organization_id,
                RepositoryConnection.project_id == project.id,
            )
        )
        repository_analysis = self.latest_repository_analysis(principal, project.id)
        connection_id = deployment.payload.get("cloud_connection_id")
        target: dict[str, Any] = {
            "provider": "aws",
            "region": architecture["region"],
            "connection_id": connection_id,
            "account_id": None,
            "connection_status": "local planning fixture" if not connection_id else "selected",
        }
        inventory_snapshot: dict[str, Any] | None = None
        if connection_id:
            connection = self._cloud_connection(principal, str(connection_id))
            target.update(
                {
                    "account_id": connection.account_id,
                    "connection_status": connection.setup_state,
                    "discovery_role": connection.discovery_role_arn,
                    "environment_id": self._customer_target_environment(
                        principal,
                        project.id,
                        connection.id,
                        str(architecture["region"]),
                        deployment.payload["spec"].get("environments") or [],
                    ).id,
                }
            )
            snapshot = self.db.scalar(
                select(StoredCloudInventorySnapshot)
                .where(
                    StoredCloudInventorySnapshot.organization_id == principal.organization_id,
                    StoredCloudInventorySnapshot.cloud_connection_id == connection.id,
                )
                .order_by(StoredCloudInventorySnapshot.captured_at.desc())
                .limit(1)
            )
            if snapshot:
                inventory_snapshot = {
                    "id": snapshot.id,
                    "captured_at": snapshot.captured_at.isoformat(),
                    "provenance": snapshot.provenance,
                    "resources": snapshot.snapshot.get("approved_resources", []),
                    "pricing_evidence": snapshot.snapshot.get("pricing_evidence"),
                }
        capability_allowlist = known_capabilities()
        required_capabilities = sorted(
            {
                capability
                for capability in deployment.payload["spec"].get(
                    "capability_requirements", []
                )
                if isinstance(capability, str) and capability in capability_allowlist
            }
        )
        content = {
            "kind": "davdeploy.aws.infrastructure-plan.review.v1",
            "source_deployment_plan_id": deployment.id,
            "summary": {
                "selected_profile": architecture["profile"],
                "why": architecture["recommendation_reason"],
                "status": "DRAFT: review only; not submitted, approved, or deployed",
            },
            "application_analysis": {
                "project": project.name,
                "repository": project.repository_url,
                "branch": repository.selected_branch if repository else None,
                "request": intent.prompt,
                "repository_analysis": repository_analysis.analysis
                if repository_analysis
                else deployment.payload["spec"].get("repository_analysis", {}),
                "workload_spec": deployment.payload["spec"],
            },
            "target": target,
            "inventory_snapshot": inventory_snapshot,
            "architecture": {
                "components": architecture["components"],
                # This is an internal dependency graph, not a cloud-service
                # picker. It is preserved in the immutable customer revision
                # so an execution request can compile the exact approved
                # module set against that revision's digest.
                "modules": architecture.get("modules", []),
                # Nova needs the selected module contracts to translate an
                # explicitly requested composition into resources and controls.
                # They are implementation guidance, not authority to deploy
                # every resource listed by a module.
                "module_contracts": architecture.get("module_contracts", []),
                "required_capabilities": required_capabilities,
                "dependencies": architecture["dependencies"],
                "capacity": architecture["estimated_capacity"],
                "operational_characteristics": architecture["operational_characteristics"],
                "existing_resources_reused": architecture["existing_resources_reused"],
                "new_resources_required": architecture["new_resources_required"],
            },
            "resource_breakdown": architecture["components"],
            "security": deployment.payload["architecture"]["security_controls"],
            "observability": architecture["observability"],
            "cost_estimate": {
                "range": architecture["cost_estimate"],
                "components": architecture["cost_components"],
                "label": "Estimated monthly AWS cost; not an actual AWS bill.",
            },
            "deployment_strategy": {
                "steps": architecture["execution_steps"],
                "rollback": architecture["rollback_strategy"],
                "boundary": "Submission and approval make this review eligible for a later explicit execution action. This review does not deploy AWS infrastructure.",
            },
            "risks_and_limitations": architecture["risks"],
            "policy_findings": deployment.payload["policy"],
            "evidence": {
                "planner": "deterministic estimate; not an AWS bill",
                "cloud": "read-only discovery snapshot when one is selected; no deployment permission",
                "pricing": (
                    inventory_snapshot.get("pricing_evidence")
                    if inventory_snapshot
                    else {"state": "NOT_AVAILABLE_NO_CLOUD_CONNECTION"}
                ),
                "execution": "unexecuted customer plan review",
            },
        }
        drafts = self.db.scalars(
            select(InfrastructurePlanRevision)
            .where(
                InfrastructurePlanRevision.organization_id == principal.organization_id,
                InfrastructurePlanRevision.state == InfrastructurePlanState.DRAFT,
            )
            .order_by(InfrastructurePlanRevision.created_at.desc())
        ).all()
        existing = next(
            (
                draft
                for draft in drafts
                if draft.content.get("source_deployment_plan_id") == deployment.id
            ),
            None,
        )
        if existing is not None:
            return existing
        return self.create_infrastructure_plan(
            principal, project.id, f"AWS plan for {project.name}", content
        )

    def approve(self, principal: Principal, plan_id: str, provided_hash: str) -> DeploymentPlan:
        with self._trace("davdeploy.plan.approve"):
            return self._approve(principal, plan_id, provided_hash)

    def _approve(self, principal: Principal, plan_id: str, provided_hash: str) -> DeploymentPlan:
        plan = self._plan(principal, plan_id)
        if not self._is_workspace_administrator(principal):
            raise PermissionError("workspace administrator role required for approval")
        if plan.requester_subject == principal.subject:
            raise PermissionError("requester cannot approve their own protected plan")
        if plan.plan_hash != provided_hash:
            raise ValueError("stale approval: plan hash changed")
        if plan.state not in {
            LifecycleState.APPROVAL_REQUIRED,
            LifecycleState.DESTROY_APPROVAL_REQUIRED,
        }:
            raise ValueError("plan does not need approval")
        plan.state = LifecycleState.APPROVED
        self.db.add(
            Approval(
                deployment_plan_id=plan.id,
                plan_hash=plan.plan_hash,
                approver_subject=principal.subject,
            )
        )
        self.audit(
            principal,
            "deployment_plan.approved",
            "deployment_plan",
            plan.id,
            {"hash": plan.plan_hash},
        )
        self.db.commit()
        return plan

    def execute(self, principal: Principal, plan_id: str) -> list[Environment]:
        """Queue bounded work. A separate worker observes the fixture result."""
        plan = self._plan(principal, plan_id)
        if plan.action == PlanAction.DESTROY:
            return [self._queue_destroy(principal, plan)]
        if plan.action == PlanAction.CHANGE:
            return [self._queue_change(principal, plan)]
        if plan.state not in {LifecycleState.PLANNED, LifecycleState.APPROVED}:
            raise ValueError("plan is not executable")
        if plan.state == LifecycleState.APPROVED and not self.db.scalar(
            select(Approval).where(
                Approval.deployment_plan_id == plan.id, Approval.plan_hash == plan.plan_hash
            )
        ):
            raise ValueError("approved plan has no matching durable approval")
        spec = WorkloadSpec.model_validate(plan.payload["spec"])
        environments: list[Environment] = []
        plan.state = LifecycleState.QUEUED
        intent = self._intent(principal, plan.intent_id)
        for environment_type in spec.environments:
            environment = Environment(
                organization_id=principal.organization_id,
                project_id=intent.project_id,
                name=f"{intent.id[:8]}-{environment_type}",
                environment_type=environment_type,
                state=LifecycleState.QUEUED,
                desired_state={
                    "profile": plan.payload["architecture"]["profile"],
                    "execution_profile": execution_profile(
                        plan.payload["architecture"]["profile"]
                    ).__dict__,
                    "plan_hash": plan.plan_hash,
                    "execution_mode": plan.payload.get("execution_mode", "LOCAL_FIXTURE"),
                    "customer_plan_revision_id": plan.payload.get("customer_plan_revision_id"),
                    "customer_plan_digest": plan.payload.get("customer_plan_digest"),
                    "cost_estimate": plan.payload["architecture"].get("cost_estimate"),
                    "should_fail": "force failure" in intent.prompt.lower(),
                    "should_degrade": "force degraded" in intent.prompt.lower(),
                    "spec": plan.payload["spec"],
                    "min_replicas": 1,
                },
                observed_state={},
            )
            self.db.add(environment)
            self.db.flush()
            self.db.add(
                ExecutionJob(
                    deployment_plan_id=plan.id,
                    environment_id=environment.id,
                    state="QUEUED",
                    result={"operation": "DEPLOY"},
                )
            )
            self.audit(
                principal,
                "execution.queued",
                "environment",
                environment.id,
                {"plan_hash": plan.plan_hash},
            )
            environments.append(environment)
        self.db.commit()
        return environments

    def run_next_job(self) -> bool:
        """Run one durable fixture job. This is called only by the trusted local worker."""
        job = self.db.scalar(
            select(ExecutionJob)
            .where(ExecutionJob.state == "QUEUED")
            .order_by(ExecutionJob.created_at)
            .limit(1)
        )
        if not job:
            return False
        environment = self.db.get(Environment, job.environment_id)
        plan = self.db.get(DeploymentPlan, job.deployment_plan_id)
        if not environment or not plan:
            job.state = "FAILED"
            job.result = {"reason": "missing durable plan or environment"}
            self.db.commit()
            return True
        with self._trace("davdeploy.execution.run"):
            job.state = "RUNNING"
            if plan.action == PlanAction.DESTROY:
                environment.state = LifecycleState.DESTROYING
                observation = self.executor.destroy(environment.id)
                environment.state = (
                    LifecycleState.DESTROYED
                    if observation.state == "DESTROYED"
                    else LifecycleState.FAILED
                )
                action = (
                    "environment.destroyed"
                    if environment.state == LifecycleState.DESTROYED
                    else "environment.destroy_failed"
                )
            elif plan.action == PlanAction.CHANGE:
                for state in (
                    LifecycleState.PROVISIONING,
                    LifecycleState.DEPLOYING,
                    LifecycleState.VERIFYING,
                ):
                    require_transition(LifecycleState(environment.state), state)
                    environment.state = state
                change = plan.payload["recommendation"]["proposed_change"]
                observation = self.executor.change(environment.id, int(change["to"]))
                environment.desired_state = {
                    **environment.desired_state,
                    "min_replicas": int(change["to"]),
                    "last_change_plan_hash": plan.plan_hash,
                }
                environment.state = (
                    LifecycleState.READY if observation.state == "READY" else LifecycleState.FAILED
                )
                action = "environment.change_observed"
                self._resolve_day2_records(plan, environment)
            else:
                for state in (
                    LifecycleState.PROVISIONING,
                    LifecycleState.DEPLOYING,
                    LifecycleState.VERIFYING,
                ):
                    require_transition(LifecycleState(environment.state), state)
                    environment.state = state
                observation = self.executor.deploy(
                    environment.id,
                    profile=environment.desired_state["profile"],
                    should_fail=bool(environment.desired_state.get("should_fail")),
                    should_degrade=bool(environment.desired_state.get("should_degrade")),
                )
                environment.state = {
                    "READY": LifecycleState.READY,
                    "DEGRADED": LifecycleState.DEGRADED,
                }.get(observation.state, LifecycleState.FAILED)
                action = (
                    "environment.degraded"
                    if environment.state == LifecycleState.DEGRADED
                    else "environment.observed"
                )
                if environment.state == LifecycleState.DEGRADED:
                    self._open_incident(
                        environment,
                        "Fixture observation detected degraded application health.",
                        observation.detail,
                    )
            observation_detail = {**observation.detail, "state": observation.state}
            environment.observed_state = observation_detail
            self._record_environment_observation_assets(environment, observation_detail)
            job.state = (
                "SUCCEEDED" if observation.state in {"READY", "DEGRADED", "DESTROYED"} else "FAILED"
            )
            job.result = {"observation": observation_detail, "state": environment.state}
            principal = Principal(
                subject="system-worker",
                organization_id=environment.organization_id,
                role="operator",
            )
            self.audit(
                principal,
                action,
                "environment",
                environment.id,
                {"state": environment.state, "observation": observation_detail},
            )
            self.db.commit()
        return True

    def destroy_plan(self, principal: Principal, environment_id: str) -> DeploymentPlan:
        with self._trace("davdeploy.destroy.plan"):
            return self._destroy_plan(principal, environment_id)

    def _destroy_plan(self, principal: Principal, environment_id: str) -> DeploymentPlan:
        environment = self._environment(principal, environment_id)
        if LifecycleState(environment.state) not in {
            LifecycleState.READY,
            LifecycleState.FAILED,
            LifecycleState.DEGRADED,
        }:
            raise ValueError("environment cannot be destroyed in its current state")
        environment.state = LifecycleState.DESTROY_REQUESTED
        requires_approval = environment.environment_type == EnvironmentName.PRODUCTION
        payload = {
            "action": PlanAction.DESTROY,
            "environment_id": environment.id,
            "observed_state": environment.observed_state,
        }
        digest = plan_hash(payload)
        plan = DeploymentPlan(
            organization_id=principal.organization_id,
            environment_id=environment.id,
            requester_subject=principal.subject,
            action=PlanAction.DESTROY,
            state=LifecycleState.DESTROY_APPROVAL_REQUIRED
            if requires_approval
            else LifecycleState.PLANNED,
            plan_hash=digest,
            policy_result=PolicyResult.APPROVAL_REQUIRED
            if requires_approval
            else PolicyResult.ALLOW,
            payload=payload,
        )
        self.db.add(plan)
        self.db.flush()
        self.audit(
            principal,
            "destroy_plan.created",
            "deployment_plan",
            plan.id,
            {"hash": digest, "approval_required": requires_approval},
        )
        self.db.commit()
        return plan

    def recommendation(self, principal: Principal, environment_id: str) -> dict[str, Any]:
        """Explain a bounded local Day-2 change; this does not mutate the environment."""
        with self._trace("davdeploy.day2.diagnose"):
            environment = self._environment(principal, environment_id)
            if LifecycleState(environment.state) not in {
                LifecycleState.READY,
                LifecycleState.DEGRADED,
            }:
                raise ValueError("environment must be ready or degraded before it can be diagnosed")
            record = self._recommendation_record(principal, environment)
            return self._recommendation_response(record)

    def change_plan(self, principal: Principal, environment_id: str) -> DeploymentPlan:
        with self._trace("davdeploy.day2.change_plan"):
            environment = self._environment(principal, environment_id)
            if LifecycleState(environment.state) == LifecycleState.CHANGE_PROPOSED:
                existing = self.db.scalar(
                    select(DeploymentPlan)
                    .where(
                        DeploymentPlan.environment_id == environment.id,
                        DeploymentPlan.action == PlanAction.CHANGE,
                        DeploymentPlan.state.in_(
                            [LifecycleState.PLANNED, LifecycleState.APPROVAL_REQUIRED]
                        ),
                    )
                    .order_by(DeploymentPlan.created_at.desc())
                )
                if existing:
                    return existing
            if LifecycleState(environment.state) not in {
                LifecycleState.READY,
                LifecycleState.DEGRADED,
            }:
                raise ValueError("environment cannot receive a change plan in its current state")
            record = self._recommendation_record(principal, environment)
            recommendation = record.recommendation
            spec = WorkloadSpec.model_validate(environment.desired_state["spec"])
            with self._trace("davdeploy.policy.evaluate"):
                decision = self.policy.evaluate(
                    principal,
                    spec,
                    PlanAction.CHANGE,
                    target_environment_type=environment.environment_type,
                )
            payload = {
                "action": PlanAction.CHANGE,
                "environment_id": environment.id,
                "spec": spec.model_dump(mode="json"),
                "recommendation": recommendation,
                "recommendation_record_id": record.id,
                "policy": {"result": decision.result, "reason": decision.reason},
            }
            digest = plan_hash(payload)
            existing = self.db.scalar(
                select(DeploymentPlan).where(DeploymentPlan.plan_hash == digest)
            )
            if existing:
                return existing
            state = {
                PolicyResult.ALLOW: LifecycleState.PLANNED,
                PolicyResult.DENY: LifecycleState.POLICY_DENIED,
                PolicyResult.APPROVAL_REQUIRED: LifecycleState.APPROVAL_REQUIRED,
            }[decision.result]
            plan = DeploymentPlan(
                organization_id=principal.organization_id,
                environment_id=environment.id,
                requester_subject=principal.subject,
                action=PlanAction.CHANGE,
                state=state,
                plan_hash=digest,
                policy_result=decision.result,
                payload=payload,
            )
            self.db.add(plan)
            self.db.flush()
            record.deployment_plan_id = plan.id
            if decision.result == PolicyResult.DENY:
                record.state = "DENIED"
            else:
                record.state = "PLANNED"
                require_transition(
                    LifecycleState(environment.state), LifecycleState.CHANGE_PROPOSED
                )
                environment.state = LifecycleState.CHANGE_PROPOSED
            self.audit(
                principal,
                "change_plan.created",
                "deployment_plan",
                plan.id,
                {
                    "hash": digest,
                    "policy": decision.result,
                    "recommendation": recommendation["diagnosis"],
                    "recommendation_id": record.id,
                },
            )
            self.db.commit()
            return plan

    def _queue_destroy(self, principal: Principal, plan: DeploymentPlan) -> Environment:
        if plan.state not in {LifecycleState.PLANNED, LifecycleState.APPROVED}:
            raise ValueError("destroy plan is not executable")
        environment = self._environment(principal, plan.environment_id)
        self.db.add(
            ExecutionJob(
                deployment_plan_id=plan.id,
                environment_id=environment.id,
                state="QUEUED",
                result={"operation": "DESTROY"},
            )
        )
        self.audit(
            principal,
            "execution.queued",
            "environment",
            environment.id,
            {"plan_hash": plan.plan_hash},
        )
        self.db.commit()
        return environment

    def _queue_change(self, principal: Principal, plan: DeploymentPlan) -> Environment:
        if plan.state not in {LifecycleState.PLANNED, LifecycleState.APPROVED}:
            raise ValueError("change plan is not executable")
        environment = self._environment(principal, plan.environment_id)
        if LifecycleState(environment.state) not in {LifecycleState.CHANGE_PROPOSED}:
            raise ValueError("environment cannot receive a change in its current state")
        if plan.state == LifecycleState.APPROVED and not self.db.scalar(
            select(Approval).where(
                Approval.deployment_plan_id == plan.id, Approval.plan_hash == plan.plan_hash
            )
        ):
            raise ValueError("approved plan has no matching durable approval")
        require_transition(LifecycleState(environment.state), LifecycleState.QUEUED)
        environment.state = LifecycleState.QUEUED
        self.db.add(
            ExecutionJob(
                deployment_plan_id=plan.id,
                environment_id=environment.id,
                state="QUEUED",
                result={"operation": "CHANGE"},
            )
        )
        self.audit(
            principal,
            "change.execution_queued",
            "environment",
            environment.id,
            {"plan_hash": plan.plan_hash},
        )
        self.db.commit()
        return environment

    def incidents(self, principal: Principal, environment_id: str) -> list[Incident]:
        environment = self._environment(principal, environment_id)
        return list(
            self.db.scalars(
                select(Incident)
                .where(Incident.environment_id == environment.id)
                .order_by(Incident.created_at.desc())
            )
        )

    def _open_incident(self, environment: Environment, summary: str, evidence: dict) -> Incident:
        incident = self.db.scalar(
            select(Incident).where(
                Incident.environment_id == environment.id, Incident.state == "OPEN"
            )
        )
        if incident:
            return incident
        incident = Incident(
            organization_id=environment.organization_id,
            environment_id=environment.id,
            summary=summary,
            evidence=evidence,
        )
        self.db.add(incident)
        return incident

    def _recommendation_record(
        self, principal: Principal, environment: Environment
    ) -> Recommendation:
        incident = self.db.scalar(
            select(Incident)
            .where(Incident.environment_id == environment.id, Incident.state == "OPEN")
            .order_by(Incident.created_at.desc())
        )
        if not incident:
            incident = self._open_incident(
                environment,
                "Latency and saturation need a bounded diagnostic recommendation.",
                self.day2_advisor.recommend(environment).evidence.model_dump(mode="json"),
            )
            self.db.flush()
        record = self.db.scalar(
            select(Recommendation)
            .where(
                Recommendation.environment_id == environment.id,
                Recommendation.incident_id == incident.id,
                Recommendation.state.in_(["PROPOSED", "PLANNED"]),
            )
            .order_by(Recommendation.created_at.desc())
        )
        if record:
            return record
        recommendation = self.day2_advisor.recommend(environment)
        record = Recommendation(
            organization_id=principal.organization_id,
            environment_id=environment.id,
            incident_id=incident.id,
            recommendation=recommendation.model_dump(mode="json"),
        )
        self.db.add(record)
        self.db.flush()
        self.audit(
            principal,
            "recommendation.created",
            "recommendation",
            record.id,
            {"environment_id": environment.id, "incident_id": incident.id},
        )
        self.db.commit()
        return record

    @staticmethod
    def _recommendation_response(record: Recommendation) -> dict[str, Any]:
        return {
            **record.recommendation,
            "record_id": record.id,
            "incident_id": record.incident_id,
            "record_state": record.state,
        }

    def _resolve_day2_records(self, plan: DeploymentPlan, environment: Environment) -> None:
        record_id = plan.payload.get("recommendation_record_id")
        if not record_id:
            return
        record = self.db.get(Recommendation, record_id)
        if record and record.organization_id == environment.organization_id:
            record.state = "APPLIED"
            if record.incident_id:
                incident = self.db.get(Incident, record.incident_id)
                if incident:
                    incident.state = "RESOLVED"

    def _environment(self, principal: Principal, environment_id: str) -> Environment:
        environment = self.db.get(Environment, environment_id)
        if not environment or environment.organization_id != principal.organization_id:
            raise PermissionError("environment not found in this organization")
        return environment

    def get_environment(self, principal: Principal, environment_id: str) -> Environment:
        return self._environment(principal, environment_id)

    def environment_payload(self, principal: Principal, environment_id: str) -> dict[str, Any]:
        environment = self._environment(principal, environment_id)
        return self._environment_payload(environment)

    def environment_payloads(self, principal: Principal) -> list[dict[str, Any]]:
        return [
            self._environment_payload(environment)
            for environment in self.db.scalars(
                select(Environment)
                .where(Environment.organization_id == principal.organization_id)
                .order_by(Environment.created_at)
            )
        ]

    def _environment_payload(self, environment: Environment) -> dict[str, Any]:
        return {
            "id": environment.id,
            "name": environment.name,
            "type": environment.environment_type,
            "state": environment.state,
            "execution_mode": environment.desired_state.get("execution_mode"),
            "customer_plan_revision_id": environment.desired_state.get("customer_plan_revision_id"),
            "cost_estimate": environment.desired_state.get("cost_estimate"),
            "desired_state": environment.desired_state,
            "observed_state": environment.observed_state,
            "outputs": self._environment_outputs(environment.id),
            "resources": self._observed_resources(environment.id),
        }

    def audits(self, principal: Principal, environment_id: str | None = None) -> list[AuditEvent]:
        statement = select(AuditEvent).where(
            AuditEvent.organization_id == principal.organization_id
        )
        if environment_id:
            self._environment(principal, environment_id)
            statement = statement.where(
                AuditEvent.entity_type == "environment", AuditEvent.entity_id == environment_id
            )
        return list(self.db.scalars(statement.order_by(AuditEvent.created_at)))

    def audit_evidence(
        self, principal: Principal, entity_id: str | None = None
    ) -> list[dict[str, Any]]:
        statement = select(AuditEvent).where(
            AuditEvent.organization_id == principal.organization_id
        )
        if entity_id:
            statement = statement.where(AuditEvent.entity_id == entity_id)
        events = self.db.scalars(statement.order_by(AuditEvent.created_at)).all()
        users = {
            user.subject: user.role
            for user in self.db.scalars(
                select(ProductUser).where(ProductUser.organization_id == principal.organization_id)
            )
        }
        return [self._audit_evidence_item(event, users) for event in events]

    def workspace_activity(
        self, principal: Principal, *, limit: int = 100, cursor: str | None = None
    ) -> dict[str, Any]:
        """One page of the workspace's audit events, newest first."""
        self.workspace_profile(principal)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 200:
            raise ValueError("activity page size must be between 1 and 200")
        owned = AuditEvent.organization_id == principal.organization_id
        total = self.db.scalar(select(func.count()).select_from(AuditEvent).where(owned)) or 0
        query = select(AuditEvent).where(owned)
        if cursor is not None:
            anchor = self.db.scalar(select(AuditEvent).where(owned, AuditEvent.id == cursor))
            if anchor is None:
                raise ValueError("activity cursor is invalid")
            query = query.where(
                or_(
                    AuditEvent.created_at < anchor.created_at,
                    and_(AuditEvent.created_at == anchor.created_at, AuditEvent.id < anchor.id),
                )
            )
        events = self.db.scalars(
            query.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()).limit(limit + 1)
        ).all()
        page = events[:limit]
        roles = {
            subject: role
            for subject, role in self.db.execute(
                select(ProductUser.subject, ProductUser.role).where(
                    ProductUser.organization_id == principal.organization_id
                )
            )
        }
        return {
            "total": total,
            "items": [self._audit_evidence_item(event, roles) for event in page],
            "next_cursor": page[-1].id if len(events) > limit else None,
        }

    @staticmethod
    def _audit_evidence_item(event: AuditEvent, roles: dict[str, str]) -> dict[str, Any]:
        detail = event.detail or {}
        labels = {
            "project.created": "Project created",
            "repository.analyzed": "Repository analyzed",
            "cloud_connection.created": "AWS connection metadata created",
            "intent.interpreted": "Intent interpreted",
            "deployment_plan.created": "Deployment plan created",
            "infrastructure_plan.draft_created": "Customer plan draft created",
            "infrastructure_plan.constraints_updated": "Draft constraints updated",
            "infrastructure_plan.submitted": "Plan submitted for approval",
            "infrastructure_plan.approved": "Plan approved",
            "infrastructure_plan.rejected": "Plan rejected",
            "infrastructure_plan.revised": "Plan revised",
            "customer_plan.local_dry_run_plan_created": "Local dry-run plan created",
            "customer_plan.local_dry_run_queued": "Local dry-run queued",
            "customer_plan.local_destroy_requested": "Local destroy requested",
            "environment.observed": "Environment observed",
            "environment.degraded": "Environment degraded",
            "environment.destroyed": "Environment destroyed",
        }
        return {
            "id": event.id,
            "label": labels.get(event.action, event.action.replace("_", " ").replace(".", " / ")),
            "action": event.action,
            "actor_subject": event.actor_subject,
            "actor_role": roles.get(event.actor_subject, "system"),
            "entity_type": event.entity_type,
            "entity_id": event.entity_id,
            "plan_digest": detail.get("digest") or detail.get("hash") or detail.get("plan_hash"),
            "revision": detail.get("revision"),
            "decision_reason": detail.get("reason"),
            "integration": detail.get("provider") or detail.get("execution"),
            "detail": detail,
            "at": event.created_at.isoformat() if event.created_at else None,
            "export_ready": True,
        }
