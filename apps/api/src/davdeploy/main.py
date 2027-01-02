from __future__ import annotations

import json
import logging
import os
import re
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit
from uuid import uuid4

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from prometheus_client import Counter, generate_latest
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from davdeploy.agent_access import DATABASE_FREE_PATHS, agent_router
from davdeploy.app_settings_service import AppSettingsRoleUpdateRequired
from davdeploy.db import (
    AuroraDatabaseUnavailable,
    SessionLocal,
    ensure_aurora_ready,
    run_migrations,
    session,
)
from davdeploy.deep_health import DEEP_HEALTH
from davdeploy.domain import (
    ApiCredentialRequest,
    AppHealthPathRequest,
    ApprovalRequest,
    AppSecretRequest,
    AppVariablesRequest,
    AwsConnectionVerificationRequest,
    AwsExistingRoleRequest,
    AwsQuickCreateRequest,
    BlogCommentRequest,
    BlogPostRequest,
    CloudConnectionRequest,
    CloudExecutionExecuteRequest,
    CloudExecutionRunRequest,
    CloudInventorySnapshotRequest,
    CloudReadinessPreflightRequest,
    DataLifecycleDeleteConfirmationBody,
    DataLifecycleRequestBody,
    DesiredStatePublicationRequest,
    DesiredStatePublicationStateRequest,
    GeneratedPlanApplyRequest,
    GeneratedPlanArtifactApprovalRequest,
    GeneratedPlanGenerationReconciliationRequest,
    GeneratedPlanInputReconciliationRequest,
    GeneratedPlanRunRequest,
    InfrastructurePlanConstraintUpdateRequest,
    InfrastructurePlanDecisionRequest,
    InfrastructurePlanRevisionRequest,
    IntentRequest,
    InvitationRequest,
    LocalLoginRequest,
    MembershipRoleRequest,
    OnboardingRequest,
    PlanCommentRequest,
    ProjectRequest,
    PushDeployRequest,
    SpendLimitRequest,
    SubscriptionRequest,
    SupportTicketRequest,
    SupportTicketStateRequest,
    TerraformPlanRenderRequest,
    TerraformPlanReviewRequest,
)
from davdeploy.edge_origin import edge_origin_is_authorized
from davdeploy.intent import IntentOutOfScopeError
from davdeploy.invitation_email import InvitationDeliveryUnavailable
from davdeploy.model_gateway import ModelGatewayUnavailable
from davdeploy.models import (
    GeneratedPlanApplyRun,
    GeneratedPlanRun,
    TerraformStateLock,
)
from davdeploy.nova_plan_dispatch import NovaPlanDispatchError
from davdeploy.product_readiness import security_headers
from davdeploy.rate_limit import (
    OrganizationRateLimitExceeded,
    SlidingWindowRateLimiter,
)
from davdeploy.runner_credentials import (
    apply_build_may_still_save_state,
    terraform_state_authorization,
)
from davdeploy.runner_credentials import router as runner_credentials_router
from davdeploy.security import (
    IdentityClaims,
    Principal,
    delegated_principal,
    issue_local_token,
    require_local_fixture_auth,
    verify_identity_token,
    verify_token,
)
from davdeploy.service import ProductService, SubscriptionEntitlementExceeded
from davdeploy.telemetry import configure_tracing
from davdeploy.terraform_state import (
    MAX_TERRAFORM_STATE_BYTES,
    TerraformStateError,
    TerraformStateLocked,
    TerraformStateStorage,
    trusted_codebuild_role_matches,
    validate_terraform_state_lock_id,
)

REQUESTS = Counter("davdeploy_api_requests_total", "API requests by route", ["route"])
PLAN_RESULTS = Counter("davdeploy_plan_results_total", "Plans by policy outcome", ["outcome"])
EXECUTION_RESULTS = Counter(
    "davdeploy_execution_results_total", "Observed execution results", ["state"]
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    hosted = os.getenv("DAVDEPLOY_HOSTED_MODE", "false").lower() == "true"
    auto_migrate = os.getenv("DAVDEPLOY_AUTO_MIGRATE", "false").lower() == "true"
    if not hosted or auto_migrate:
        run_migrations()
    if not hosted:
        db = SessionLocal()
        try:
            ProductService(db).seed_local_identity()
        finally:
            db.close()
    yield


app = FastAPI(title="davdeploy", version="0.1.0", lifespan=lifespan)
configure_tracing()
FastAPIInstrumentor.instrument_app(app)
API_CONTRACT_VERSION = "v1"
RATE_LIMIT = SlidingWindowRateLimiter(int(os.getenv("DAVDEPLOY_RATE_LIMIT_PER_MINUTE", "0")))
GITHUB_WEBHOOK_MAX_BODY_BYTES = 1_000_000
TERRAFORM_HTTP_MAX_BODY_BYTES = 8 * 1024 * 1024
TERRAFORM_BASIC = HTTPBasic(auto_error=False)


def parse_frontend_origins(value: str | None) -> list[str]:
    """Return distinct, exact browser origins or fail closed."""
    origins: list[str] = []
    for candidate in (item.strip().rstrip("/") for item in (value or "").split(",")):
        if not candidate:
            continue
        if candidate == "*":
            raise RuntimeError("wildcard frontend origins are not permitted")
        parsed = urlsplit(candidate)
        localhost = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or parsed.username
            or parsed.password
            or parsed.path
            or parsed.query
            or parsed.fragment
            or (parsed.scheme != "https" and not localhost)
        ):
            raise RuntimeError(f"invalid frontend origin: {candidate}")
        if candidate not in origins:
            origins.append(candidate)
    return origins


def configure_frontend_cors(application: FastAPI, origins: list[str]) -> None:
    if not origins:
        return
    application.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
        expose_headers=[
            "X-davdeploy-API-Version",
            "X-Request-ID",
            "X-Correlation-ID",
        ],
        max_age=600,
    )


configure_frontend_cors(
    app,
    parse_frontend_origins(os.getenv("DAVDEPLOY_ALLOWED_FRONTEND_ORIGINS")),
)


_TERRAFORM_STATE_BACKEND_PATH = re.compile(
    r"/api/v1/terraform-state/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    r"(?P<action>/lock|/unlock)?"
)
_TERRAFORM_STATE_BACKEND_METHODS = {None: {"GET", "POST"}, "/lock": {"POST"}, "/unlock": {"DELETE"}}


def _is_terraform_state_backend_request(request: Request) -> bool:
    """Terraform's HTTP backend may reach the state routes without the edge.

    Cloudflare's bot protection challenges Terraform's Go client from AWS
    addresses (403 before the origin), so hosted runners use the API Gateway
    origin directly. Only the exact state routes and methods, carrying Basic
    credentials, skip the edge header; the handlers still verify the
    short-lived, per-state credentials and the rate limiter still applies.
    """
    if os.getenv("DAVDEPLOY_TERRAFORM_STATE_ENABLED", "false").lower() != "true":
        return False
    match = _TERRAFORM_STATE_BACKEND_PATH.fullmatch(request.url.path)
    if (
        match is None
        or request.method not in _TERRAFORM_STATE_BACKEND_METHODS[match.group("action")]
    ):
        return False
    return request.headers.get("authorization", "")[:6].lower() == "basic "


_NOVA_APPLY_RUNNER_PATHS = frozenset({"/api/v1/nova-apply/input", "/api/v1/nova-apply/credentials"})
_API_REQUEST_LOG = logging.getLogger("davdeploy.api.request")


def _log_request_failure(request: Request, request_id: str, status_code: int, route: str) -> None:
    _API_REQUEST_LOG.warning(
        "request_failed request_id=%s method=%s route=%s status=%d",
        request_id,
        request.method,
        route,
        status_code,
    )


@app.exception_handler(RequestValidationError)
async def validation_error_without_input(
    _request: Request, error: RequestValidationError
) -> JSONResponse:
    """Say what was wrong and where, never echo what was sent: a request body can hold a secret."""
    detail = [
        {"type": item.get("type"), "loc": list(item.get("loc", ())), "msg": item.get("msg")}
        for item in error.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": detail})


@app.middleware("http")
async def apply_api_guardrails(request: Request, call_next):
    """Apply bounded abuse protection, contract metadata and security headers."""
    if delegated_principal(request) is not None:
        # agent_access already passed these checks for the outer request and is calling in-process.
        return await call_next(request)
    request_id = str(uuid4())
    bootstrap_principal = request.headers.get("x-davdeploy-bootstrap-principal")
    plan_role = os.getenv("DAVDEPLOY_NOVA_PLAN_ONLY_ROLE_ARN")
    trusted_plan_role = trusted_codebuild_role_matches(bootstrap_principal, plan_role)
    apply_runner_enabled = (
        os.getenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_RUNNER_READY", "false").lower() == "true"
    )
    apply_role = os.getenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_ROLE_ARN")
    trusted_apply_role = (
        request.method == "POST"
        and request.url.path == "/api/v1/terraform-state/credentials"
        and apply_runner_enabled
        and trusted_codebuild_role_matches(bootstrap_principal, apply_role)
    )
    is_terraform_state_bootstrap = (
        request.method == "POST"
        and request.url.path == "/api/v1/terraform-state/credentials"
        and (trusted_plan_role or trusted_apply_role)
    )
    is_nova_plan_credential_bootstrap = (
        request.method == "POST"
        and request.url.path == "/api/v1/nova-plan/credentials"
        and trusted_codebuild_role_matches(
            request.headers.get("x-davdeploy-bootstrap-principal"),
            os.getenv("DAVDEPLOY_NOVA_PLAN_ONLY_ROLE_ARN"),
        )
    )
    # The apply runner's input and credential routes are IAM-authorized in API
    # Gateway, which overwrites x-davdeploy-bootstrap-principal on them.
    is_nova_apply_runner_request = (
        request.method == "POST"
        and request.url.path in _NOVA_APPLY_RUNNER_PATHS
        and apply_runner_enabled
        and trusted_codebuild_role_matches(bootstrap_principal, apply_role)
    )
    if not (
        is_terraform_state_bootstrap
        or is_nova_plan_credential_bootstrap
        or is_nova_apply_runner_request
        or _is_terraform_state_backend_request(request)
    ) and not edge_origin_is_authorized(request.headers.get("x-davdeploy-edge")):
        _log_request_failure(request, request_id, 403, request.url.path)
        return JSONResponse(
            status_code=403,
            content={"detail": "This API is available through the DavDeploy edge endpoint."},
            headers={"X-Request-ID": request_id},
        )
    client = request.client.host if request.client else "unknown"
    if (
        RATE_LIMIT.limit
        and not request.url.path.startswith("/healthz")
        and not RATE_LIMIT.allow(client)
    ):
        _log_request_failure(request, request_id, 429, request.url.path)
        return Response(
            status_code=429,
            content='{"detail":"rate limit exceeded"}',
            media_type="application/json",
            headers={"Retry-After": "60", "X-Request-ID": request_id},
        )
    public_paths = {"/", "/healthz", "/healthz/deep", "/status", "/metrics", "/openapi.json"}
    public_paths |= DATABASE_FREE_PATHS
    if request.method != "OPTIONS" and request.url.path not in public_paths:
        try:
            await run_in_threadpool(ensure_aurora_ready)
        except AuroraDatabaseUnavailable as error:
            response = JSONResponse(
                status_code=503,
                content={"detail": str(error)},
                headers={"Retry-After": "10"},
            )
        else:
            response = await call_next(request)
    else:
        response = await call_next(request)
    response.headers["X-davdeploy-API-Version"] = API_CONTRACT_VERSION
    response.headers["X-Request-ID"] = request_id
    for name, value in security_headers().items():
        response.headers[name] = value
    if response.status_code >= 500 or response.status_code in {401, 403, 429}:
        route = request.scope.get("route")
        _log_request_failure(
            request,
            request_id,
            response.status_code,
            getattr(route, "path", request.url.path),
        )
    return response


def product_service(db: Session = Depends(session)) -> ProductService:
    return ProductService(db)


# Runner credential routes must stay registered before /api/v1/terraform-state/{state_id},
# which would otherwise capture POST /api/v1/terraform-state/credentials.
app.include_router(runner_credentials_router)
app.include_router(agent_router)


_STATE_LOG = logging.getLogger("davdeploy.terraform_state")


def _terraform_state_storage(db: Session) -> TerraformStateStorage:
    try:
        return TerraformStateStorage(
            db,
            s3_client=boto3.client("s3"),
            bucket=os.getenv("DAVDEPLOY_TERRAFORM_STATE_BUCKET", ""),
            kms_key_arn=os.getenv("DAVDEPLOY_TERRAFORM_STATE_KMS_KEY_ARN", ""),
            # State and plan buckets both belong to the control-plane account; one
            # variable keeps the Lambda environment under its 4 KiB limit.
            expected_bucket_owner=os.getenv("DAVDEPLOY_NOVA_PLAN_BUCKET_OWNER", ""),
        )
    except TerraformStateError as error:
        raise HTTPException(503, str(error)) from error


_TERMINAL_BUILD_STATUSES = frozenset({"SUCCEEDED", "FAILED", "FAULT", "STOPPED", "TIMED_OUT"})


def _reclaim_expired_terraform_lock(
    state_id: str, db: Session, storage: TerraformStateStorage
) -> None:
    """Release a lock whose holder has verifiably ended.

    An expired lock is released once its plan build is terminal, as before. A lock
    that has not expired is released only when CodeBuild reports that its plan
    build and every apply build of that plan have ended: an apply build that was
    stopped holds its plan's lock, and the recovery plan otherwise waits out the
    credential's hour-long expiry.
    """
    lock = db.get(TerraformStateLock, state_id)
    if lock is None:
        return
    expiry = lock.expires_at
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=UTC)
    expired = expiry <= datetime.now(UTC)
    run = db.get(GeneratedPlanRun, lock.run_id)
    # A plan run retried in place records its new build, so the lock's holder is the
    # lock's own build id, checked below against CodeBuild for the plan project.
    if run is None or run.codebuild_project != os.getenv("DAVDEPLOY_NOVA_PLAN_PROJECT"):
        if not expired:
            return
        raise HTTPException(409, "Expired Terraform lock has no matching durable build record")
    holders = {lock.codebuild_build_id: run.codebuild_project}
    if not expired:
        applies = db.scalars(
            select(GeneratedPlanApplyRun).where(
                GeneratedPlanApplyRun.organization_id == run.organization_id,
                GeneratedPlanApplyRun.source_plan_run_id.in_(
                    [value for value in (run.id, run.runner_run_id) if value]
                ),
            )
        ).all()
        if any(
            (apply.codebuild_build_id is None and apply.state == "DISPATCHING")
            or apply_build_may_still_save_state(apply)
            for apply in applies
        ):
            return
        holders.update(
            {
                apply.codebuild_build_id: apply.codebuild_project
                for apply in applies
                if apply.codebuild_build_id
            }
        )
    try:
        response = boto3.client("codebuild").batch_get_builds(ids=sorted(holders))
    except (BotoCoreError, ClientError, TypeError, ValueError):
        if not expired:
            return
        raise HTTPException(503, "Could not verify the expired lock owner") from None
    builds = response.get("builds", []) if isinstance(response, dict) else []
    observed = {
        build.get("id"): build
        for build in builds
        if isinstance(build, dict) and build.get("id") in holders
    }
    if expired:
        if len(builds) != 1 or not isinstance(builds[0], dict):
            raise HTTPException(409, "Expired Terraform lock owner could not be verified")
        build = builds[0]
    else:
        if set(observed) != set(holders) or any(
            held.get("projectName") != holders[build_id]
            or held.get("buildStatus") not in _TERMINAL_BUILD_STATUSES
            for build_id, held in observed.items()
        ):
            return
        build = observed[lock.codebuild_build_id]
    if (
        build.get("id") != lock.codebuild_build_id
        or build.get("projectName") != run.codebuild_project
    ):
        raise HTTPException(409, "Expired Terraform lock owner did not match the exact build")
    try:
        recovered = storage.reclaim_expired_lock(
            state_id=state_id,
            expected_lock_id=lock.lock_id,
            expected_run_id=lock.run_id,
            expected_build_id=lock.codebuild_build_id,
            observed_build_status=build.get("buildStatus", ""),
            holders_ended=not expired,
        )
    except TerraformStateError as error:
        raise HTTPException(409, str(error)) from error
    if not recovered:
        raise HTTPException(409, "Terraform lock expired while recovery was being checked")


async def _bounded_terraform_body(request: Request, maximum: int) -> bytes:
    content_length = request.headers.get("content-length")
    if content_length and (not content_length.isdecimal() or int(content_length) > maximum):
        raise HTTPException(413, "Terraform state request exceeds the size limit")
    body = await request.body()
    if not body or len(body) > maximum:
        raise HTTPException(413, "Terraform state request is empty or exceeds the size limit")
    return body


@app.get("/api/v1/terraform-state/{state_id}", include_in_schema=False)
def read_terraform_state(
    state_id: str,
    credentials: HTTPBasicCredentials | None = Depends(TERRAFORM_BASIC),
    db: Session = Depends(session),
):
    terraform_state_authorization(state_id, credentials, db)
    try:
        raw = _terraform_state_storage(db).read(state_id)
    except TerraformStateError as error:
        raise HTTPException(503, str(error)) from error
    if raw is None:
        return Response(status_code=404)
    return Response(content=raw, media_type="application/json")


@app.post("/api/v1/terraform-state/{state_id}", include_in_schema=False)
async def write_terraform_state(
    state_id: str,
    request: Request,
    credentials: HTTPBasicCredentials | None = Depends(TERRAFORM_BASIC),
    db: Session = Depends(session),
):
    _, run = terraform_state_authorization(state_id, credentials, db)
    try:
        raw = await _bounded_terraform_body(
            request, min(MAX_TERRAFORM_STATE_BYTES, TERRAFORM_HTTP_MAX_BODY_BYTES)
        )
        lock = db.get(TerraformStateLock, state_id)
        if lock is None:
            raise TerraformStateError("state write requires an active Terraform lock")
        validate_terraform_state_lock_id(request.query_params.get("ID"), lock.lock_id)
        metadata = _terraform_state_storage(db).write(
            state_id=state_id,
            run_id=run.id,
            build_id=run.codebuild_build_id or "",
            lock_id=lock.lock_id,
            raw=raw,
        )
    except TerraformStateLocked as error:
        raise HTTPException(423, error.lock_document) from error
    except TerraformStateError as error:
        # TerraformStateError messages are fixed strings (no state contents).
        _STATE_LOG.warning("terraform state write refused for %s: %s", state_id, error)
        raise HTTPException(409, str(error)) from error
    return {"serial": metadata.serial, "lineage": metadata.lineage}


def _terraform_lock_expiry(credential_expires_at: datetime) -> datetime:
    """A build's lock lasts as long as its own state credential, at least 20 minutes.

    An apply that deletes an Aurora cluster runs past 20 minutes; a shorter lock
    let its final state write be refused after the resources were gone.
    """
    expiry = (
        credential_expires_at
        if credential_expires_at.tzinfo
        else credential_expires_at.replace(tzinfo=UTC)
    )
    return max(expiry, datetime.now(UTC) + timedelta(minutes=20))


@app.post("/api/v1/terraform-state/{state_id}/lock", include_in_schema=False)
async def lock_terraform_state(
    state_id: str,
    request: Request,
    credentials: HTTPBasicCredentials | None = Depends(TERRAFORM_BASIC),
    db: Session = Depends(session),
):
    credential, run = terraform_state_authorization(state_id, credentials, db)
    try:
        raw = await _bounded_terraform_body(request, 16 * 1024)
        storage = _terraform_state_storage(db)
        _reclaim_expired_terraform_lock(state_id, db, storage)
        document = storage.lock(
            state_id=state_id,
            run_id=run.id,
            build_id=run.codebuild_build_id or "",
            raw=raw,
            expires_at=_terraform_lock_expiry(credential.expires_at),
        )
    except TerraformStateLocked as error:
        return Response(
            content=json.dumps(error.lock_document),
            status_code=423,
            media_type="application/json",
        )
    except TerraformStateError as error:
        raise HTTPException(409, str(error)) from error
    return Response(content=json.dumps(document), media_type="application/json")


@app.delete("/api/v1/terraform-state/{state_id}/unlock", include_in_schema=False)
async def unlock_terraform_state(
    state_id: str,
    request: Request,
    credentials: HTTPBasicCredentials | None = Depends(TERRAFORM_BASIC),
    db: Session = Depends(session),
):
    _, run = terraform_state_authorization(state_id, credentials, db)
    try:
        raw = await _bounded_terraform_body(request, 16 * 1024)
        _terraform_state_storage(db).unlock(
            state_id=state_id,
            run_id=run.id,
            build_id=run.codebuild_build_id or "",
            raw=raw,
        )
    except TerraformStateError as error:
        raise HTTPException(409, str(error)) from error
    return Response(content="OK", media_type="text/plain")


def translate(error: Exception) -> None:
    if isinstance(error, SubscriptionEntitlementExceeded):
        raise HTTPException(
            status_code=error.status_code,
            detail={
                "code": "subscription_entitlement_denied",
                "metric": error.metric,
                "used": error.used,
                "limit": error.limit,
                "message": str(error),
            },
        ) from error
    if isinstance(error, OrganizationRateLimitExceeded):
        raise HTTPException(
            status_code=429,
            detail={
                "code": "organization_rate_limited",
                "message": "Plan generation is temporarily limited for this organization.",
                "retry_after_seconds": error.retry_after_seconds,
                "limit_per_minute": error.limit_per_minute,
                "burst_allowance": error.burst_allowance,
            },
            headers={"Retry-After": str(error.retry_after_seconds)},
        ) from error
    if isinstance(error, IntentOutOfScopeError):
        raise HTTPException(422, str(error)) from error
    if isinstance(error, PermissionError):
        raise HTTPException(403, str(error)) from error
    if isinstance(error, (ValueError, KeyError)):
        raise HTTPException(409, str(error)) from error
    if isinstance(error, ModelGatewayUnavailable):
        raise HTTPException(503, str(error)) from error
    if isinstance(error, NovaPlanDispatchError):
        raise HTTPException(503, str(error)) from error
    if isinstance(error, InvitationDeliveryUnavailable):
        raise HTTPException(503, str(error)) from error
    raise error


@app.get("/")
def api_root():
    return {
        "product": "davdeploy",
        "surface": "control-plane-api",
        "api_version": API_CONTRACT_VERSION,
        "openapi": "/openapi.json",
    }


@app.get("/healthz")
def healthz():
    return {"status": "ok", "product": "davdeploy"}


@app.get("/healthz/deep")
def deep_healthz():
    """Unauthenticated readiness: every configured secret, without the database.

    Returns 503 when any check fails. It names checks, never values or errors.
    The post-deploy rollback gate uses this; the uptime check uses /healthz.
    """
    healthy, checks = DEEP_HEALTH.run()
    return JSONResponse(
        status_code=200 if healthy else 503,
        content={"status": "ok" if healthy else "failed", "product": "davdeploy", "checks": checks},
        headers={"Cache-Control": "no-store"},
    )


@app.get("/status")
def public_status():
    """Unauthenticated, provider-neutral status surface for demos/self-hosting."""
    return {
        "status": "operational",
        "product": "davdeploy",
        "cloud_execution": "not enabled by default",
    }


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type="text/plain; version=0.0.4")


@app.get("/api/v1/blog/posts")
def list_public_blog_posts(service: ProductService = Depends(product_service)):
    """Published editorial posts are readable without a workspace account."""
    return service.blog.public_posts()


@app.get("/api/v1/blog/posts/{slug}")
def get_public_blog_post(slug: str, service: ProductService = Depends(product_service)):
    try:
        return service.blog.public_post(slug)
    except KeyError as error:
        translate(error)


@app.get("/api/v1/blog/posts/{slug}/comments")
def list_public_blog_comments(slug: str, service: ProductService = Depends(product_service)):
    try:
        return service.blog.comments(slug)
    except KeyError as error:
        translate(error)


@app.post("/api/v1/blog/posts/{slug}/comments", status_code=201)
def create_public_blog_comment(
    slug: str,
    request: BlogCommentRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    try:
        return service.blog.create_comment(principal, slug, request.body)
    except (PermissionError, KeyError, ValueError) as error:
        translate(error)


@app.patch("/api/v1/blog/comments/{comment_id}")
def edit_public_blog_comment(
    comment_id: str,
    request: BlogCommentRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    try:
        return service.blog.update_comment(principal, comment_id, request.body)
    except (PermissionError, KeyError, ValueError) as error:
        translate(error)


@app.get("/api/v1/blog/author-access")
def blog_author_access(
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    return {"can_publish": service.blog.can_author(principal)}


@app.get("/api/v1/blog/team/posts")
def list_team_blog_posts(
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    try:
        return service.blog.team_posts(principal)
    except PermissionError as error:
        translate(error)


@app.post("/api/v1/blog/team/posts", status_code=201)
def create_team_blog_post(
    request: BlogPostRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    try:
        return service.blog.create_post(principal, request.model_dump())
    except (PermissionError, ValueError) as error:
        translate(error)


@app.patch("/api/v1/blog/team/posts/{post_id}")
def edit_team_blog_post(
    post_id: str,
    request: BlogPostRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    try:
        return service.blog.update_post(principal, post_id, request.model_dump())
    except (PermissionError, KeyError, ValueError) as error:
        translate(error)


@app.post("/api/v1/auth/local-login")
def local_login(request: LocalLoginRequest):
    """Local fixture only, and only when DAVDEPLOY_LOCAL_FIXTURE_AUTH=true outside hosted mode.

    Production uses a trusted external OIDC issuer.
    """
    require_local_fixture_auth()
    return {
        "access_token": issue_local_token(request.username),
        "token_type": "bearer",
        "expires_in": 1800,
    }


@app.get("/api/v1/me")
def current_user(
    principal: Principal = Depends(verify_token), service: ProductService = Depends(product_service)
):
    REQUESTS.labels("identity.current").inc()
    try:
        return service.workspace_profile(principal)
    except PermissionError as error:
        translate(error)


@app.post("/api/v1/onboarding")
def onboard_current_identity(
    request: OnboardingRequest,
    identity: IdentityClaims = Depends(verify_identity_token),
    service: ProductService = Depends(product_service),
):
    """Create a personal workspace or accept a tenant-scoped invitation."""
    try:
        return service.onboard_identity(
            identity,
            request.workspace_name,
            request.invitation_token,
        )
    except (PermissionError, ValueError, InvitationDeliveryUnavailable) as error:
        translate(error)


@app.get("/api/v1/workspace/invitations")
def workspace_invitations(
    principal: Principal = Depends(verify_token), service: ProductService = Depends(product_service)
):
    try:
        return service.invitations.list_for_workspace(principal)
    except PermissionError as error:
        translate(error)


@app.post("/api/v1/workspace/invitations/{invitation_id}/resend")
def resend_workspace_invitation(
    invitation_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    try:
        return service.invitations.resend(principal, invitation_id)
    except (PermissionError, KeyError, ValueError, InvitationDeliveryUnavailable) as error:
        translate(error)


@app.post("/api/v1/workspace/invitations/{invitation_id}/cancel")
def cancel_workspace_invitation(
    invitation_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    try:
        return service.invitations.cancel(principal, invitation_id)
    except (PermissionError, KeyError, ValueError) as error:
        translate(error)


@app.get("/api/v1/workspace/members")
def workspace_members(
    principal: Principal = Depends(verify_token), service: ProductService = Depends(product_service)
):
    return service.list_workspace_members(principal)


@app.patch("/api/v1/workspace/members/{subject}")
def change_workspace_member_role(
    subject: str,
    request: MembershipRoleRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    try:
        return service.change_workspace_member_role(principal, subject, request.role)
    except (PermissionError, KeyError, ValueError) as error:
        translate(error)


@app.post(
    "/api/v1/workspace/invitations",
    status_code=201,
    responses={503: {"description": "Invitation email delivery is unavailable"}},
)
def invite_workspace_member(
    request: InvitationRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    try:
        return service.invitations.invite(principal, request.email, request.role)
    except (PermissionError, ValueError, InvitationDeliveryUnavailable) as error:
        translate(error)


@app.get("/api/v1/usage")
def usage_summary(
    principal: Principal = Depends(verify_token), service: ProductService = Depends(product_service)
):
    return service.usage_summary(principal)


@app.get("/api/v1/usage/model-generations")
def model_generation_report(
    principal: Principal = Depends(verify_token), service: ProductService = Depends(product_service)
):
    """Nova Terraform generation runs, success rate and cost per prompt version.

    Cost includes failed attempts and failed runs. It is an estimate from
    configured per-token prices, not an AWS bill.
    """
    try:
        return service.model_generation_report(principal)
    except PermissionError as error:
        translate(error)


@app.get("/api/v1/billing/subscription")
def get_subscription(
    principal: Principal = Depends(verify_token), service: ProductService = Depends(product_service)
):
    return service.subscription(principal)


@app.put("/api/v1/billing/subscription")
def set_subscription(
    request: SubscriptionRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    try:
        return service.set_subscription(principal, request.plan_name, request.state, request.limits)
    except (PermissionError, ValueError) as error:
        translate(error)


@app.post("/api/v1/api-credentials", status_code=201)
def create_api_credential(
    request: ApiCredentialRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    try:
        return service.create_api_credential(principal, request.name, request.scopes)
    except (PermissionError, ValueError) as error:
        translate(error)


@app.get("/api/v1/api-credentials")
def list_api_credentials(
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """List the workspace's API credentials without any secret material."""
    try:
        return service.api_credentials(principal)
    except (PermissionError, ValueError) as error:
        translate(error)


@app.delete("/api/v1/api-credentials/{credential_id}", status_code=204)
def revoke_api_credential(
    credential_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    try:
        service.revoke_api_credential(principal, credential_id)
    except (PermissionError, KeyError, ValueError) as error:
        translate(error)
    return Response(status_code=204)


@app.post("/api/v1/support/tickets", status_code=201)
def create_support_ticket(
    request: SupportTicketRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    try:
        ticket = service.create_support_ticket(
            principal,
            request.subject,
            request.body,
            request.deployment_reference.model_dump() if request.deployment_reference else None,
        )
        return service._support_ticket_response(ticket)
    except (PermissionError, ValueError) as error:
        translate(error)


@app.get("/api/v1/support/tickets")
def list_support_tickets(
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    return service.support_tickets(principal)


@app.patch("/api/v1/support/tickets/{ticket_id}")
def update_support_ticket(
    ticket_id: str,
    request: SupportTicketStateRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    try:
        return service.update_support_ticket_state(principal, ticket_id, request.state)
    except (PermissionError, KeyError, ValueError) as error:
        translate(error)


@app.post("/api/v1/data-lifecycle", status_code=202)
def request_data_lifecycle(
    request: DataLifecycleRequestBody,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    try:
        return service.request_data_lifecycle(principal, request.request_type)
    except (PermissionError, ValueError) as error:
        translate(error)


@app.post("/api/v1/data-lifecycle/{request_id}/confirm-delete", status_code=202)
def confirm_data_lifecycle_delete(
    request_id: str,
    request: DataLifecycleDeleteConfirmationBody,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    try:
        return service.confirm_data_lifecycle_delete(
            principal, request_id, request.confirmation_phrase
        )
    except (PermissionError, KeyError, ValueError) as error:
        translate(error)


@app.get("/api/v1/data-lifecycle")
def list_data_lifecycle_requests(
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    try:
        return service.data_lifecycle_requests(principal)
    except PermissionError as error:
        translate(error)


@app.get("/api/v1/data-lifecycle/{request_id}/download")
def download_data_lifecycle_export(
    request_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    try:
        return service.data_lifecycle_export_download(principal, request_id)
    except (PermissionError, KeyError, ValueError) as error:
        translate(error)


@app.get("/api/v1/dashboard")
def workspace_dashboard(
    principal: Principal = Depends(verify_token), service: ProductService = Depends(product_service)
):
    REQUESTS.labels("workspace.dashboard").inc()
    try:
        return service.workspace_dashboard(principal)
    except PermissionError as error:
        translate(error)


@app.get("/api/v1/workspace/plan-history")
def workspace_plan_history(
    offset: int = Query(default=0, ge=0, le=100_000),
    limit: int = Query(default=10, ge=1, le=10),
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """List one page of projects with their plan revisions, plan runs and apply runs."""
    REQUESTS.labels("workspace.plan_history").inc()
    try:
        return service.workspace_plan_history(principal, offset=offset, limit=limit)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.get("/api/v1/workspace/activity")
def workspace_activity(
    limit: int = Query(default=100, ge=1, le=200),
    cursor: str | None = Query(default=None, max_length=36),
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """List one page of the workspace's audit events, newest first."""
    REQUESTS.labels("workspace.activity").inc()
    try:
        return service.workspace_activity(principal, limit=limit, cursor=cursor)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.get("/api/v1/workspace/settings")
def workspace_settings(
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """Everything the Settings page shows, in one request."""
    REQUESTS.labels("workspace.settings").inc()
    try:
        return service.workspace_settings(principal)
    except PermissionError as error:
        translate(error)


@app.get("/api/v1/admin/pending-approvals")
def pending_approvals(
    principal: Principal = Depends(verify_token), service: ProductService = Depends(product_service)
):
    REQUESTS.labels("admin.pending_approvals").inc()
    try:
        return service.pending_infrastructure_plan_revisions(principal)
    except PermissionError as error:
        translate(error)


@app.get("/api/v1/admin/customer-plan-revisions")
def admin_customer_plan_revisions(
    state: str | None = None,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("admin.customer_plan_revisions").inc()
    try:
        return service.admin_infrastructure_plan_revisions(principal, state)
    except (PermissionError, ValueError) as error:
        translate(error)


@app.post("/api/v1/projects", status_code=201)
def create_project(
    request: ProjectRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("projects.create").inc()
    try:
        project = service.create_project(
            principal,
            request.name,
            str(request.repository_url) if request.repository_url else None,
            request.repository_branch,
        )
    except (PermissionError, ValueError, KeyError, ModelGatewayUnavailable) as error:
        translate(error)
    return {
        "id": project.id,
        "name": project.name,
        "repository_url": project.repository_url,
        "repository_branch": request.repository_branch,
    }


@app.get("/api/v1/github/connection")
def github_connection_status(
    principal: Principal = Depends(verify_token), service: ProductService = Depends(product_service)
):
    REQUESTS.labels("github.connection_status").inc()
    try:
        return service.github_app.connection_status(principal)
    except ValueError as error:
        translate(error)


class GitHubConnectRequest(BaseModel):
    code: str = Field(min_length=1, max_length=200)
    state: str = Field(min_length=1, max_length=600)


@app.get("/api/v1/github/connect")
def github_connect_links(
    principal: Principal = Depends(verify_token), service: ProductService = Depends(product_service)
):
    REQUESTS.labels("github.connect_links").inc()
    try:
        return service.github_app.connect_links(principal)
    except (PermissionError, ValueError) as error:
        translate(error)


@app.post("/api/v1/github/connect")
def github_connect(
    request: GitHubConnectRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """Bind the installations the authorizing GitHub user can reach to this workspace."""
    REQUESTS.labels("github.connect").inc()
    try:
        return service.github_app.complete_connection(principal, request.code, request.state)
    except (PermissionError, ValueError) as error:
        translate(error)


@app.post("/api/v1/github/webhooks")
async def github_webhook(
    request: Request,
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("github.webhook").inc()
    event = request.headers.get("X-GitHub-Event", "")
    delivery_id = request.headers.get("X-GitHub-Delivery", "")
    signature = request.headers.get("X-Hub-Signature-256", "")
    body = await request.body()
    try:
        if len(body) > GITHUB_WEBHOOK_MAX_BODY_BYTES:
            raise ValueError("GitHub webhook payload is too large")
        return service.github_app.receive_webhook(
            event=event,
            delivery_id=delivery_id,
            signature=signature,
            body=body,
        )
    except (PermissionError, ValueError) as error:
        translate(error)


@app.get("/api/v1/github/installations/{installation_id}/repositories")
def github_repositories(
    installation_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("github.repositories").inc()
    try:
        return service.github_app.repositories(principal, installation_id)
    except (PermissionError, ValueError) as error:
        translate(error)


@app.get("/api/v1/github/public-repository")
def public_github_repository(
    repository_url: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("github.public_repository").inc()
    try:
        return service.github_app.public_repository(principal, repository_url)
    except (PermissionError, ValueError) as error:
        translate(error)


@app.get("/api/v1/github/installations/{installation_id}/repositories/{repository:path}/branches")
def github_branches(
    installation_id: str,
    repository: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("github.branches").inc()
    try:
        return {"branches": service.github_app.branches(principal, installation_id, repository)}
    except (PermissionError, ValueError) as error:
        translate(error)


@app.post("/api/v1/cloud-connections", status_code=201)
def create_cloud_connection(
    request: CloudConnectionRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("cloud_connections.create").inc()
    connection = service.create_cloud_connection(
        principal, request.display_name, request.provider, request.connection_mode
    )
    return {
        "id": connection.id,
        "display_name": connection.display_name,
        "provider": connection.provider,
        "mode": connection.connection_mode,
        "executed": False,
        "setup_state": connection.setup_state,
    }


@app.get("/api/v1/cloud-connections")
def list_cloud_connections(
    principal: Principal = Depends(verify_token), service: ProductService = Depends(product_service)
):
    REQUESTS.labels("cloud_connections.list").inc()
    return [
        {
            "id": item.id,
            "display_name": item.display_name,
            "provider": item.provider,
            "mode": item.connection_mode,
            "executed": False,
            "account_id": item.account_id,
            "setup_state": item.setup_state,
            "plan_role_arn": item.plan_role_arn,
            "plan_role_setup_state": item.plan_role_setup_state,
            "plan_role_policy_status": service.plan_role_policy_status(item),
            "plan_role_setup_available": service.plan_role_setup_available(item),
            "apply_role_setup_available": service.apply_role_setup_available(item),
        }
        for item in service.cloud_connections(principal)
    ]


@app.get("/api/v1/cloud-connections/{connection_id}")
def get_cloud_connection(
    connection_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("cloud_connections.get").inc()
    try:
        return service.cloud_connection_detail(principal, connection_id)
    except PermissionError as error:
        translate(error)


@app.delete("/api/v1/cloud-connections/{connection_id}", status_code=204)
def disconnect_cloud_connection(
    connection_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("cloud_connections.disconnect").inc()
    try:
        service.disconnect_cloud_connection(principal, connection_id)
    except PermissionError as error:
        translate(error)
    return Response(status_code=204)


@app.get("/api/v1/cloud-connections/{connection_id}/role-contract")
def get_cloud_role_contract(
    connection_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("cloud_connections.role_contract").inc()
    try:
        return service.cloud_role_contract(principal, connection_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.post("/api/v1/cloud-connections/{connection_id}/one-stack-migration")
def create_one_stack_migration(
    connection_id: str,
    response: Response,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """The CloudShell script that moves an earlier three-stack connection into one stack.

    It holds the connection's ExternalId, like a setup link, so it is never cached.
    """
    REQUESTS.labels("cloud_connections.one_stack_migration").inc()
    try:
        migration = service.one_stack_migration(principal, connection_id)
    except (PermissionError, ValueError, KeyError, RuntimeError) as error:
        translate(error)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return migration


@app.post("/api/v1/cloud-connections/{connection_id}/one-stack-migration/complete")
def complete_one_stack_migration(
    connection_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """After the script ran: the connection's stack updates now go to its connect stack."""
    REQUESTS.labels("cloud_connections.one_stack_migration_complete").inc()
    try:
        return service.complete_one_stack_migration(principal, connection_id)
    except (PermissionError, ValueError, KeyError, RuntimeError) as error:
        translate(error)


@app.post("/api/v1/cloud-connections/{connection_id}/aws-quick-create")
def create_aws_quick_create_setup(
    connection_id: str,
    request: AwsQuickCreateRequest,
    response: Response,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("cloud_connections.aws_quick_create").inc()
    try:
        if (
            request.access_mode == "administrator-pilot"
            and not request.acknowledge_administrator_access
        ):
            raise ValueError(
                "acknowledge administrator access before enabling the deployment pilot"
            )
        if (
            request.access_mode in {"nova-apply", "connect"}
            and not request.acknowledge_nova_apply_role_setup
        ):
            raise ValueError(
                "acknowledge the dedicated Nova apply role setup before creating its link"
            )
        setup = service.aws_quick_create_setup(
            principal, connection_id, request.account_id, request.access_mode
        )
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
        return setup
    except (PermissionError, ValueError, KeyError, RuntimeError) as error:
        translate(error)


@app.get("/api/v1/projects/{project_id}/app-settings")
def get_project_app_settings(
    project_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """The project's environment variables and secret references; secret values are never returned."""
    REQUESTS.labels("projects.app_settings_get").inc()
    try:
        return service.app_settings_detail(principal, project_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.put("/api/v1/projects/{project_id}/app-settings/variables")
def put_project_app_variables(
    project_id: str,
    request: AppVariablesRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """Replace the plain variables; the next plan rolls them out."""
    REQUESTS.labels("projects.app_variables_put").inc()
    try:
        return service.set_app_variables(principal, project_id, request.variables)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.put("/api/v1/projects/{project_id}/app-settings/health-path")
def put_project_app_health_path(
    project_id: str,
    request: AppHealthPathRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """Set the path the load balancer probes; the next plan uses it."""
    REQUESTS.labels("projects.app_health_path_put").inc()
    try:
        return service.set_app_health_path(principal, project_id, request.health_path)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.get("/api/v1/projects/{project_id}/push-deploy")
def get_project_push_deploy(
    project_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """Deploy on push: whether it is on, its standing approval and the latest pushes."""
    REQUESTS.labels("projects.push_deploy_get").inc()
    try:
        return service.push_deploys.status(principal, project_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.put("/api/v1/projects/{project_id}/push-deploy")
def put_project_push_deploy(
    project_id: str,
    request: PushDeployRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """Turn deploy on push on, or change it; the webhook secret is returned only when issued."""
    REQUESTS.labels("projects.push_deploy_put").inc()
    try:
        return service.push_deploys.configure(
            principal,
            project_id,
            auto_apply=request.auto_apply,
            rotate_secret=request.rotate_secret,
        )
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.delete("/api/v1/projects/{project_id}/push-deploy")
def delete_project_push_deploy(
    project_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("projects.push_deploy_delete").inc()
    try:
        return service.push_deploys.disable(principal, project_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.post("/api/v1/push-webhooks/{hook_id}", include_in_schema=False)
async def receive_push_webhook(
    hook_id: str,
    request: Request,
    service: ProductService = Depends(product_service),
):
    """GitHub's push webhook: no sign-in; the project's own secret signs every delivery."""
    REQUESTS.labels("push_webhooks.receive").inc()
    body = await request.body()
    try:
        return service.push_deploys.receive(
            hook_id,
            event=request.headers.get("X-GitHub-Event", ""),
            delivery_id=request.headers.get("X-GitHub-Delivery", ""),
            signature=request.headers.get("X-Hub-Signature-256", ""),
            body=body,
        )
    except PermissionError:
        raise HTTPException(401, "the webhook signature is invalid") from None
    except (ValueError, KeyError) as error:
        translate(error)


@app.put("/api/v1/projects/{project_id}/app-settings/secrets/{name}")
def put_project_app_secret(
    project_id: str,
    name: str,
    request: AppSecretRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """Store a secret in the project's AWS Secrets Manager; DavDeploy keeps only its reference."""
    REQUESTS.labels("projects.app_secret_put").inc()
    try:
        return service.put_app_secret(principal, project_id, name, request.value)
    except AppSettingsRoleUpdateRequired as error:
        # The settings page names the update itself (``role_update`` in its GET).
        raise HTTPException(409, f"role_update_required: {error}") from error
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.delete("/api/v1/projects/{project_id}/app-settings/secrets/{name}")
def delete_project_app_secret(
    project_id: str,
    name: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """Delete the secret from the project's AWS account; the next plan stops using it."""
    REQUESTS.labels("projects.app_secret_delete").inc()
    try:
        return service.delete_app_secret(principal, project_id, name)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.post("/api/v1/projects/{project_id}/rollback", status_code=202)
def request_project_rollback(
    project_id: str,
    idempotency_key: str = Header(alias="Idempotency-Key", min_length=16, max_length=200),
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """Plan the previous healthy deploy again; it is reviewed and approved like any plan."""
    REQUESTS.labels("projects.rollback").inc()
    try:
        return service.request_rollback_plan(principal, project_id, idempotency_key)
    except (
        PermissionError,
        ValueError,
        KeyError,
        ModelGatewayUnavailable,
        NovaPlanDispatchError,
    ) as error:
        translate(error)


@app.get("/api/v1/projects/{project_id}/operations")
def get_project_operations(
    project_id: str,
    hours: int = 24,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """The live service's health history, newest log lines and hourly requests and errors."""
    REQUESTS.labels("projects.operations_get").inc()
    try:
        return service.operations_detail(principal, project_id, hours)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.get("/api/v1/projects/{project_id}/spend-limit")
def get_project_spend_limit(
    project_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """The project's monthly spend limit, its AWS Budget, and this month's spend as AWS reports it."""
    REQUESTS.labels("projects.spend_limit_get").inc()
    try:
        return service.spend_limit_detail(principal, project_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.put("/api/v1/projects/{project_id}/spend-limit")
def put_project_spend_limit(
    project_id: str,
    request: SpendLimitRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """Set the limit and alert emails; AWS Budgets in the customer's account sends every alert."""
    REQUESTS.labels("projects.spend_limit_put").inc()
    try:
        return service.set_spend_limit(
            principal, project_id, request.monthly_limit_usd, request.alert_emails
        )
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.post("/api/v1/cloud-connections/{connection_id}/aws-existing-role")
def attach_existing_aws_roles(
    connection_id: str,
    request: AwsExistingRoleRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    try:
        return service.aws_existing_role_setup(
            principal,
            connection_id,
            request.account_id,
            request.discovery_role_arn,
            request.execution_role_arn,
        )
    except (PermissionError, ValueError) as error:
        translate(error)


@app.post("/api/v1/cloud-connections/{connection_id}/aws-verify", status_code=202)
def verify_aws_connection(
    connection_id: str,
    request: AwsConnectionVerificationRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("cloud_connections.aws_verify").inc()
    try:
        job = service.queue_aws_connection_verification(principal, connection_id, request.region)
        if os.getenv("DAVDEPLOY_AWS_VERIFY_INLINE", "false").lower() == "true":
            service.run_next_discovery_job()
            job = service.cloud_discovery_job(principal, connection_id, job.id)
    except (PermissionError, ValueError, KeyError, RuntimeError) as error:
        translate(error)
    return {
        "id": job.id,
        "connection_id": job.cloud_connection_id,
        "region": job.region,
        "state": job.state,
        "credentials_stored": False,
    }


@app.get("/api/v1/cloud-connections/{connection_id}/aws-verification-jobs/{job_id}")
def get_aws_verification_job(
    connection_id: str,
    job_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("cloud_connections.aws_verify_status").inc()
    try:
        job = service.cloud_discovery_job(principal, connection_id, job_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)
    return {
        "id": job.id,
        "connection_id": job.cloud_connection_id,
        "region": job.region,
        "state": job.state,
        "attempts": job.attempts,
        "result": job.result,
        "error": job.error,
        "credentials_stored": False,
    }


@app.post("/api/v1/cloud-connections/{connection_id}/inventory-snapshots", status_code=201)
def record_cloud_inventory_snapshot(
    connection_id: str,
    request: CloudInventorySnapshotRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("cloud_inventory_snapshots.create").inc()
    try:
        stored = service.record_cloud_inventory_snapshot(
            principal,
            connection_id,
            request.region,
            request.provenance,
            request.captured_at,
            request.snapshot,
        )
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)
    return {
        "id": stored.id,
        "connection_id": stored.cloud_connection_id,
        "captured_at": stored.captured_at,
    }


@app.get("/api/v1/cloud-connections/{connection_id}/inventory-snapshots")
def list_cloud_inventory_snapshots(
    connection_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("cloud_inventory_snapshots.list").inc()
    try:
        snapshots = service.cloud_inventory_snapshots(principal, connection_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)
    return [
        {
            "id": snapshot.id,
            "connection_id": snapshot.cloud_connection_id,
            "region": snapshot.region,
            "provenance": snapshot.provenance,
            "captured_at": snapshot.captured_at,
            "snapshot": snapshot.snapshot,
        }
        for snapshot in snapshots
    ]


@app.get("/api/v1/projects/{project_id}/repository-discovery")
def get_repository_discovery(
    project_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("repositories.discovery").inc()
    try:
        return service.repository_discovery(principal, project_id)
    except (PermissionError, ValueError, KeyError, SubscriptionEntitlementExceeded) as error:
        translate(error)


@app.delete("/api/v1/projects/{project_id}/repository", status_code=204)
def disconnect_project_repository(
    project_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("repositories.disconnect").inc()
    try:
        service.disconnect_project_repository(principal, project_id)
    except PermissionError as error:
        translate(error)
    return Response(status_code=204)


@app.post("/api/v1/projects/{project_id}/desired-state-publications/{plan_id}")
def create_desired_state_publication(
    project_id: str,
    plan_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("gitops.desired_state_contract").inc()
    try:
        return service.desired_state_publication(principal, project_id, plan_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.post("/api/v1/customer-plan-revisions/{revision_id}/desired-state-publications")
def create_customer_plan_desired_state_publication(
    revision_id: str,
    request: DesiredStatePublicationRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("desired_state.customer_plan_fixture_pr").inc()
    try:
        return service.create_desired_state_publication_for_revision(
            principal, revision_id, request.content_digest
        )
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.post(
    "/api/v1/customer-plan-revisions/{revision_id}/desired-state-publications/{publication_id}/state"
)
def update_customer_plan_desired_state_publication_state(
    revision_id: str,
    publication_id: str,
    request: DesiredStatePublicationStateRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("desired_state.customer_plan_fixture_pr_state").inc()
    try:
        return service.update_desired_state_publication_state(
            principal,
            revision_id,
            publication_id,
            content_digest=request.content_digest,
            state=request.state,
        )
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.post("/api/v1/customer-plan-revisions/{revision_id}/terraform-plan-renders")
def create_customer_plan_terraform_render(
    revision_id: str,
    request: TerraformPlanRenderRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("terraform.customer_plan_render").inc()
    try:
        return service.create_terraform_plan_render_for_revision(
            principal, revision_id, request.content_digest
        )
    except (PermissionError, ValueError, KeyError, ModelGatewayUnavailable) as error:
        translate(error)


@app.post("/api/v1/customer-plan-revisions/{revision_id}/cloud-readiness-preflights")
def create_customer_plan_cloud_preflight(
    revision_id: str,
    request: CloudReadinessPreflightRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("cloud_readiness.preflight").inc()
    try:
        return service.create_cloud_readiness_preflight(
            principal,
            revision_id,
            content_digest=request.content_digest,
            expected_account_id=request.expected_account_id,
            allowed_regions=request.allowed_regions,
            required_tags=request.required_tags,
            budget_ceiling_usd=request.budget_ceiling_usd,
            execution_mode=request.execution_mode,
            require_reviewed_pr=request.require_reviewed_pr,
            runtime_identity_configured=request.runtime_identity_configured,
        )
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.post("/api/v1/customer-plan-revisions/{revision_id}/terraform-plan-reviews")
def create_customer_plan_terraform_plan_review(
    revision_id: str,
    request: TerraformPlanReviewRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("terraform.customer_plan_review").inc()
    try:
        return service.create_terraform_plan_review_for_revision(
            principal,
            revision_id,
            content_digest=request.content_digest,
            preflight_id=request.preflight_id,
            expected_account_id=request.expected_account_id,
            expected_region=request.expected_region,
            mode=request.mode,
            allow_cloud_plan=request.allow_cloud_plan,
        )
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.post("/api/v1/customer-plan-revisions/{revision_id}/cloud-execution-runs")
def create_customer_plan_cloud_execution_run(
    revision_id: str,
    request: CloudExecutionRunRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("cloud_execution.customer_plan_run").inc()
    try:
        return service.create_cloud_execution_run_for_revision(
            principal,
            revision_id,
            content_digest=request.content_digest,
            terraform_render_id=request.terraform_render_id,
            preflight_id=request.preflight_id,
            terraform_plan_review_id=request.terraform_plan_review_id,
            expected_account_id=request.expected_account_id,
            expected_region=request.expected_region,
            mode=request.mode,
            confirmation=request.confirmation,
            serverless_operation=request.serverless_operation,
            prior_run_id=request.prior_run_id,
            source_commit=request.source_commit,
        )
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.post("/api/v1/customer-plan-revisions/{revision_id}/customer-image-builds")
def create_customer_image_build(
    revision_id: str,
    request: CloudExecutionRunRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("cloud_execution.customer_image_build").inc()
    try:
        return service.create_customer_image_build_for_revision(
            principal,
            revision_id,
            content_digest=request.content_digest,
            expected_account_id=request.expected_account_id,
            expected_region=request.expected_region,
            confirmation=request.confirmation,
        )
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.get("/api/v1/cloud-execution-runs")
def list_cloud_execution_runs(
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("cloud_execution.runs_list").inc()
    try:
        return service.cloud_execution_runs(principal)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.post("/api/v1/cloud-execution-runs/{run_id}/execute")
def execute_cloud_execution_run(
    run_id: str,
    request: CloudExecutionExecuteRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("cloud_execution.queue").inc()
    try:
        return service.queue_cloud_execution_run(
            principal,
            run_id,
            content_digest=request.content_digest,
            confirmation=request.confirmation,
        )
    except (PermissionError, ValueError, KeyError, SubscriptionEntitlementExceeded) as error:
        translate(error)


@app.post("/api/v1/cloud-execution-runs/{run_id}/reconcile-result")
def reconcile_cloud_execution_run_result(
    run_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """Replay a decrypt/read failure for a completed immutable runner result."""
    REQUESTS.labels("cloud_execution.result_reconcile").inc()
    try:
        return service.reconcile_cloud_execution_run_result(principal, run_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.get("/api/v1/cloud-execution-runs/{run_id}/evidence")
def get_cloud_execution_run_evidence(
    run_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("cloud_execution.evidence").inc()
    try:
        return service.cloud_execution_run_evidence(principal, run_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.post("/api/v1/intents", status_code=201)
def create_intent(
    request: IntentRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("intents.create").inc()
    try:
        intent = service.create_intent(
            principal,
            request.project_id,
            request.prompt,
            request.source_repository,
            request.cloud_connection_id,
            request.idempotency_key,
        )
    except (
        PermissionError,
        ValueError,
        KeyError,
        ModelGatewayUnavailable,
        IntentOutOfScopeError,
    ) as error:
        translate(error)
    return {"id": intent.id, "state": intent.state, "spec": intent.spec}


@app.post("/api/v1/intents/{intent_id}/plans", status_code=201)
def create_plan(
    intent_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("plans.create").inc()
    try:
        plan = service.plan_intent(principal, intent_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)
    PLAN_RESULTS.labels(plan.policy_result).inc()
    return {
        "id": plan.id,
        "state": plan.state,
        "plan_hash": plan.plan_hash,
        "policy_result": plan.policy_result,
        "payload": plan.payload,
    }


@app.get("/api/v1/generated-plan-artifacts/{artifact_id}")
def get_generated_plan_artifact(
    artifact_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """Return safe review evidence only; never return saved-plan bytes or object references."""
    REQUESTS.labels("generated_plan_artifacts.get").inc()
    try:
        return service.generated_plan_artifact_detail(principal, artifact_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.post(
    "/api/v1/customer-plan-revisions/{revision_id}/generated-plan-runs",
    status_code=202,
)
def request_generated_plan_run(
    revision_id: str,
    request: GeneratedPlanRunRequest,
    idempotency_key: str = Header(alias="Idempotency-Key", min_length=16, max_length=200),
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """Queue one exact submitted revision through the separate plan-only project."""
    REQUESTS.labels("generated_plan_runs.create").inc()
    try:
        return service.request_generated_plan_run(
            principal,
            revision_id,
            request.content_digest,
            idempotency_key,
            mode=request.mode,
        )
    except (
        PermissionError,
        SubscriptionEntitlementExceeded,
        OrganizationRateLimitExceeded,
        ValueError,
        KeyError,
        ModelGatewayUnavailable,
        NovaPlanDispatchError,
    ) as error:
        translate(error)


@app.get("/api/v1/generated-plan-runs/{run_id}")
def get_generated_plan_run(
    run_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """Return safe status for one organization-owned Nova plan request."""
    REQUESTS.labels("generated_plan_runs.get").inc()
    try:
        return service.generated_plan_run_detail(principal, run_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.post("/api/v1/generated-plan-apply-runs/{apply_run_id}/retry-dispatch", status_code=202)
def retry_generated_plan_apply_dispatch(
    apply_run_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """Re-queue an exact-plan apply whose dispatch recorded no CodeBuild build."""
    REQUESTS.labels("generated_plan_apply_runs.retry_dispatch").inc()
    try:
        return service.retry_generated_plan_apply_dispatch(principal, apply_run_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.get("/api/v1/generated-plan-apply-runs/{apply_run_id}")
def get_generated_plan_apply_run(
    apply_run_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """Return safe status for one organization-owned exact-plan apply request."""
    REQUESTS.labels("generated_plan_apply_runs.get").inc()
    try:
        return service.generated_plan_apply_run_detail(principal, apply_run_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.get("/api/v1/projects/{project_id}/customer-plan-revisions")
def list_customer_plan_revisions(
    project_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, min_length=1, max_length=36),
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """List safe customer plan revision summaries for one authorized project."""
    REQUESTS.labels("customer_plans.history").inc()
    try:
        return service.customer_plan_revision_history(
            principal, project_id, limit=limit, cursor=cursor
        )
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.get("/api/v1/projects/{project_id}/generated-plan-runs")
def list_generated_plan_runs(
    project_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, min_length=1, max_length=36),
    revision_id: str | None = Query(default=None, min_length=1, max_length=36),
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """List safe Nova plan-run status for one organization-owned project."""
    REQUESTS.labels("generated_plan_runs.list").inc()
    try:
        return service.generated_plan_run_history(
            principal,
            project_id,
            limit=limit,
            cursor=cursor,
            revision_id=revision_id,
        )
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.get("/api/v1/projects/{project_id}/generated-plan-apply-runs")
def list_generated_plan_apply_runs(
    project_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None, min_length=1, max_length=36),
    revision_id: str | None = Query(default=None, min_length=1, max_length=36),
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """List safe exact-plan apply status for one authorized project."""
    REQUESTS.labels("generated_plan_apply_runs.list").inc()
    try:
        return service.generated_plan_apply_run_history(
            principal,
            project_id,
            limit=limit,
            cursor=cursor,
            revision_id=revision_id,
        )
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.post("/api/v1/generated-plan-runs/{run_id}/retry", status_code=202)
def retry_generated_plan_run(
    run_id: str,
    idempotency_key: str = Header(alias="Idempotency-Key", min_length=16, max_length=200),
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """Explicitly retry a confirmed failure with a new idempotency key."""
    REQUESTS.labels("generated_plan_runs.retry").inc()
    try:
        return service.retry_generated_plan_run(principal, run_id, idempotency_key)
    except (
        PermissionError,
        OrganizationRateLimitExceeded,
        ValueError,
        KeyError,
        NovaPlanDispatchError,
    ) as error:
        translate(error)


@app.post("/api/v1/generated-plan-runs/{run_id}/replan", status_code=202)
def replan_generated_plan_run(
    run_id: str,
    idempotency_key: str = Header(alias="Idempotency-Key", min_length=16, max_length=200),
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """Make a fresh plan for a request whose plan expired or whose deployment was torn down."""
    REQUESTS.labels("generated_plan_runs.replan").inc()
    try:
        return service.replan_generated_plan_run(principal, run_id, idempotency_key)
    except (
        PermissionError,
        OrganizationRateLimitExceeded,
        ValueError,
        KeyError,
        NovaPlanDispatchError,
    ) as error:
        translate(error)


@app.post("/api/v1/generated-plan-runs/{run_id}/reconcile-input", status_code=202)
def reconcile_generated_plan_input(
    run_id: str,
    request: GeneratedPlanInputReconciliationRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """Verify a staged input or explicitly abandon that pre-build attempt."""
    REQUESTS.labels("generated_plan_runs.reconcile_input").inc()
    try:
        return service.reconcile_generated_plan_input(
            principal, run_id, abandon_attempt=request.abandon_attempt
        )
    except (PermissionError, ValueError, KeyError, NovaPlanDispatchError) as error:
        translate(error)


@app.post("/api/v1/generated-plan-runs/{run_id}/reconcile-generation", status_code=202)
def abandon_generated_plan_generation_attempt(
    run_id: str,
    request: GeneratedPlanGenerationReconciliationRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """Explicitly abandon an uncertain or pre-call expired attempt for a fresh retry."""
    REQUESTS.labels("generated_plan_runs.reconcile_generation").inc()
    try:
        return service.abandon_generated_plan_generation_attempt(principal, run_id)
    except (PermissionError, ValueError, KeyError, NovaPlanDispatchError) as error:
        translate(error)


@app.post("/api/v1/generated-plan-runs/{run_id}/reconcile-build", status_code=202)
def reconcile_generated_plan_build_attempt(
    run_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """Find one exact CodeBuild attempt after its start response was lost."""
    REQUESTS.labels("generated_plan_runs.reconcile_build").inc()
    try:
        return service.reconcile_generated_plan_build_attempt(principal, run_id)
    except (PermissionError, ValueError, KeyError, NovaPlanDispatchError) as error:
        translate(error)


@app.post("/api/v1/generated-plan-artifacts/{artifact_id}/approve")
def approve_generated_plan_artifact(
    artifact_id: str,
    request: GeneratedPlanArtifactApprovalRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """Approve one immutable generated plan by its exact manifest digest."""
    REQUESTS.labels("generated_plan_artifacts.approve").inc()
    try:
        return service.approve_generated_plan_artifact(
            principal, artifact_id, request.manifest_sha256
        )
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.post("/api/v1/generated-plan-artifacts/{artifact_id}/permission-preflight", status_code=202)
def run_generated_plan_permission_preflight(
    artifact_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """Start a check of the customer apply role against this plan's whole apply scope.

    Read-only: the worker simulates every permission the plan needs and records all
    gaps, or the one role-stack update that closes them. Nothing is applied. The
    response is the check's status (QUEUED or RUNNING until it finishes); read it
    again with GET on the same path.
    """
    REQUESTS.labels("generated_plan_artifacts.permission_preflight").inc()
    try:
        return service.queue_generated_plan_permission_preflight(principal, artifact_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.get("/api/v1/generated-plan-artifacts/{artifact_id}/permission-preflight")
def get_generated_plan_permission_preflight(
    artifact_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """The plan's latest permission check: QUEUED, RUNNING, or its result."""
    REQUESTS.labels("generated_plan_artifacts.permission_preflight_status").inc()
    try:
        return service.permission_preflight_status(principal, artifact_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.post("/api/v1/generated-plan-artifacts/{artifact_id}/apply", status_code=202)
def create_generated_plan_apply_run(
    artifact_id: str,
    request: GeneratedPlanApplyRequest,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """Queue an exact-plan apply request tied to an existing admin approval."""
    REQUESTS.labels("generated_plan_artifacts.apply").inc()
    if principal.role != "administrator":
        raise HTTPException(403, "workspace administrator role required for exact-plan apply")
    if (
        os.getenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_RUNNER_READY", "false").lower() != "true"
        or not os.getenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_PROJECT", "").strip()
    ):
        raise HTTPException(503, "Nova exact-plan apply runner is not ready")
    try:
        return service.create_generated_plan_apply_run(
            principal,
            artifact_id,
            request.manifest_sha256,
            idempotency_key,
            database_final_snapshot=request.database_final_snapshot,
        )
    except (PermissionError, ValueError, KeyError, SubscriptionEntitlementExceeded) as error:
        translate(error)


@app.post("/api/v1/deployment-plans/{plan_id}/customer-review", status_code=201)
def create_customer_plan_review(
    plan_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("customer_plans.review_create").inc()
    try:
        revision = service.create_customer_plan_review(principal, plan_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)
    review = service.infrastructure_plan_revision_detail(principal, revision.id)
    review["execution"] = "UNEXECUTED_REVIEW_ONLY"
    return review


@app.get("/api/v1/customer-plan-revisions/{revision_id}")
def get_customer_plan_revision(
    revision_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("customer_plans.review_get").inc()
    try:
        return service.infrastructure_plan_revision_detail(principal, revision_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.get("/api/v1/customer-plan-revisions/{revision_id}/custom-domain")
def get_customer_plan_revision_custom_domain(
    revision_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    """The service's or static website's own hostname: its stage and the DNS records the customer adds."""
    REQUESTS.labels("customer_plans.custom_domain_get").inc()
    try:
        return service.custom_domain_detail(principal, revision_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.post("/api/v1/customer-plan-revisions/{revision_id}/submit")
def submit_customer_plan_revision(
    revision_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("customer_plans.submit").inc()
    try:
        revision = service.submit_infrastructure_plan(principal, revision_id)
        return service.infrastructure_plan_revision_detail(principal, revision.id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.post("/api/v1/customer-plan-revisions/{revision_id}/decisions")
def decide_customer_plan_revision(
    revision_id: str,
    request: InfrastructurePlanDecisionRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("customer_plans.decision").inc()
    try:
        revision = service.decide_infrastructure_plan(
            principal, revision_id, request.decision, request.content_digest, request.reason
        )
        return service.infrastructure_plan_revision_detail(principal, revision.id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.post("/api/v1/customer-plan-revisions/{revision_id}/execute-dry-run")
def execute_customer_plan_dry_run(
    revision_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("customer_plans.dry_run_execute").inc()
    try:
        environments = service.execute_customer_plan_dry_run(principal, revision_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)
    for environment in environments:
        EXECUTION_RESULTS.labels(environment.state).inc()
    payloads = [
        service.environment_payload(principal, environment.id) for environment in environments
    ]
    return {
        "execution": "LOCAL_DRY_RUN",
        "boundary": "Queued only against the bounded local fixture executor. No AWS resources are created.",
        "environments": [
            {
                "id": item["id"],
                "name": item["name"],
                "type": item["type"],
                "state": item["state"],
                "execution_mode": item["execution_mode"],
                "cost_estimate": item["cost_estimate"],
                "observed_state": item["observed_state"],
                "outputs": item["outputs"],
                "resources": item["resources"],
            }
            for item in payloads
        ],
    }


@app.post(
    "/api/v1/customer-plan-revisions/{revision_id}/environments/{environment_id}/destroy-dry-run"
)
def destroy_customer_plan_dry_run(
    revision_id: str,
    environment_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("customer_plans.dry_run_destroy").inc()
    try:
        plan = service.customer_plan_destroy_plan(principal, revision_id, environment_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)
    return {
        "id": plan.id,
        "state": plan.state,
        "plan_hash": plan.plan_hash,
        "policy_result": plan.policy_result,
        "action": plan.action,
        "boundary": "Destroy is a separate governed local dry-run action; no AWS resources are deleted.",
    }


@app.post("/api/v1/customer-plans/{plan_id}/revisions", status_code=201)
def revise_customer_plan(
    plan_id: str,
    request: InfrastructurePlanRevisionRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("customer_plans.revise").inc()
    try:
        revision = service.revise_infrastructure_plan(principal, plan_id, request.content)
        return service.infrastructure_plan_revision_detail(principal, revision.id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.post("/api/v1/customer-plans/{plan_id}/constraint-revisions", status_code=201)
def revise_customer_plan_constraints(
    plan_id: str,
    request: InfrastructurePlanConstraintUpdateRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("customer_plans.constraint_revise").inc()
    try:
        revision = service.revise_infrastructure_plan_constraints(
            principal,
            plan_id,
            request.model_dump(mode="json", exclude_unset=True),
        )
        return service.infrastructure_plan_revision_detail(principal, revision.id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.post("/api/v1/deployment-plans/{plan_id}/approve")
def approve_plan(
    plan_id: str,
    request: ApprovalRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("plans.approve").inc()
    try:
        plan = service.approve(principal, plan_id, request.plan_hash)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)
    return {"id": plan.id, "state": plan.state, "plan_hash": plan.plan_hash}


@app.get("/api/v1/deployment-plans/{plan_id}")
def get_plan(
    plan_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("plans.get").inc()
    try:
        plan = service.get_plan(principal, plan_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)
    return {
        "id": plan.id,
        "state": plan.state,
        "plan_hash": plan.plan_hash,
        "policy_result": plan.policy_result,
        "action": plan.action,
        "payload": plan.payload,
    }


@app.post("/api/v1/deployment-plans/{plan_id}/execute")
def execute_plan(
    plan_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("plans.execute").inc()
    try:
        environments = service.execute(principal, plan_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)
    for environment in environments:
        EXECUTION_RESULTS.labels(environment.state).inc()
    return {
        "environments": [
            {
                "id": item.id,
                "state": item.state,
                "type": item.environment_type,
                "observed_state": item.observed_state,
            }
            for item in environments
        ]
    }


@app.get("/api/v1/environments")
def list_environments(
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("environments.list").inc()
    return service.environment_payloads(principal)


@app.get("/api/v1/environments/{environment_id}")
def get_environment(
    environment_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("environments.get").inc()
    try:
        return service.environment_payload(principal, environment_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.get("/api/v1/environments/{environment_id}/recommendation")
def get_recommendation(
    environment_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("day2.recommendation").inc()
    try:
        return service.recommendation(principal, environment_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.get("/api/v1/environments/{environment_id}/incidents")
def get_incidents(
    environment_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("incidents.list").inc()
    try:
        return [
            {
                "id": incident.id,
                "state": incident.state,
                "summary": incident.summary,
                "evidence": incident.evidence,
                "at": incident.created_at,
            }
            for incident in service.incidents(principal, environment_id)
        ]
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)


@app.post("/api/v1/environments/{environment_id}/change-plan", status_code=201)
def create_change_plan(
    environment_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("day2.change_plan").inc()
    try:
        plan = service.change_plan(principal, environment_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)
    PLAN_RESULTS.labels(plan.policy_result).inc()
    return {
        "id": plan.id,
        "state": plan.state,
        "plan_hash": plan.plan_hash,
        "policy_result": plan.policy_result,
        "action": plan.action,
        "payload": plan.payload,
    }


@app.post("/api/v1/environments/{environment_id}/destroy-plan", status_code=201)
def create_destroy_plan(
    environment_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("destroy.plan").inc()
    try:
        plan = service.destroy_plan(principal, environment_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)
    return {
        "id": plan.id,
        "state": plan.state,
        "plan_hash": plan.plan_hash,
        "policy_result": plan.policy_result,
    }


@app.get("/api/v1/audit-events")
def audit_events(
    environment_id: str | None = None,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("audit.list").inc()
    return [
        {
            "actor_subject": item.actor_subject,
            "action": item.action,
            "entity_type": item.entity_type,
            "entity_id": item.entity_id,
            "detail": item.detail,
            "at": item.created_at,
        }
        for item in service.audits(principal, environment_id)
    ]


@app.get("/api/v1/customer-plans/revisions/{revision_id}/comments")
def list_plan_comments(
    revision_id: str,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    try:
        comments = service.plan_comments(principal, revision_id)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)
    return [
        {
            "id": item.id,
            "body": item.body,
            "author_subject": item.author_subject,
            "state": item.state,
            "created_at": item.created_at,
        }
        for item in comments
    ]


@app.post("/api/v1/customer-plans/revisions/{revision_id}/comments", status_code=201)
def add_plan_comment(
    revision_id: str,
    request: PlanCommentRequest,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    try:
        comment = service.add_plan_comment(principal, revision_id, request.body)
    except (PermissionError, ValueError, KeyError) as error:
        translate(error)
    return {
        "id": comment.id,
        "body": comment.body,
        "state": comment.state,
        "created_at": comment.created_at,
    }


@app.get("/api/v1/audit-evidence")
def audit_evidence(
    entity_id: str | None = None,
    principal: Principal = Depends(verify_token),
    service: ProductService = Depends(product_service),
):
    REQUESTS.labels("audit.evidence").inc()
    return service.audit_evidence(principal, entity_id)
