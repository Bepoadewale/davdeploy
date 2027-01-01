from __future__ import annotations

import io
import json
import re
from pathlib import Path

import pytest
from botocore.exceptions import ClientError
from davdeploy import db, edge_origin, executor, lambda_cognito_link, main, policy, security
from davdeploy.domain import PolicyResult
from davdeploy.lambda_policy import handler as policy_handler
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]


def test_database_url_requires_complete_data_api_configuration(monkeypatch):
    monkeypatch.setenv("DAVDEPLOY_AURORA_CLUSTER_ARN", "arn:cluster")
    monkeypatch.delenv("DAVDEPLOY_DATABASE_SECRET_ARN", raising=False)
    with pytest.raises(RuntimeError, match="both cluster and secret"):
        db.database_url()


def test_data_api_engine_uses_arn_connect_arguments(monkeypatch):
    captured = {}
    monkeypatch.setenv("DAVDEPLOY_AURORA_CLUSTER_ARN", "arn:cluster")
    monkeypatch.setenv("DAVDEPLOY_DATABASE_SECRET_ARN", "arn:secret")
    monkeypatch.setenv("DAVDEPLOY_DATABASE_NAME", "controlplane")

    def fake_create_engine(url, **kwargs):
        captured.update(url=url, **kwargs)
        return object()

    monkeypatch.setattr(db, "create_engine", fake_create_engine)
    db._make_engine()
    assert captured["url"] == "postgresql+auroradataapi://:@/controlplane"
    monkeypatch.setattr(db, "LazyTransactionConnection", lambda **arguments: arguments)
    assert captured["creator"]() == {
        "dbname": "controlplane",
        "aurora_cluster_arn": "arn:cluster",
        "secret_arn": "arn:secret",
    }
    assert captured["pool_pre_ping"] is False


def test_aurora_readiness_retries_a_resuming_database(monkeypatch):
    attempts = []
    sleeps = []

    class DataApi:
        def execute_statement(self, **kwargs):
            attempts.append(kwargs)
            if len(attempts) < 3:
                raise ClientError(
                    {"Error": {"Code": "DatabaseResumingException", "Message": "resuming"}},
                    "ExecuteStatement",
                )

    monkeypatch.setenv("DAVDEPLOY_AURORA_CLUSTER_ARN", "arn:cluster")
    monkeypatch.setenv("DAVDEPLOY_DATABASE_SECRET_ARN", "arn:secret")
    guard = db.AuroraReadinessGuard()
    guard.ensure_ready(
        client=DataApi(),
        sleeper=sleeps.append,
        clock=lambda: 100.0,
        delays=(2.0, 3.0),
    )

    assert len(attempts) == 3
    assert sleeps == [2.0, 3.0]
    assert attempts[-1]["sql"] == "SELECT 1"


def test_aurora_readiness_exhaustion_is_a_controlled_503(monkeypatch):
    class DataApi:
        def execute_statement(self, **kwargs):
            raise ClientError(
                {"Error": {"Code": "DatabaseResumingException", "Message": "resuming"}},
                "ExecuteStatement",
            )

    monkeypatch.setenv("DAVDEPLOY_AURORA_CLUSTER_ARN", "arn:cluster")
    monkeypatch.setenv("DAVDEPLOY_DATABASE_SECRET_ARN", "arn:secret")
    guard = db.AuroraReadinessGuard()
    with pytest.raises(db.AuroraDatabaseUnavailable, match="retry shortly"):
        guard.ensure_ready(
            client=DataApi(),
            sleeper=lambda delay: None,
            clock=lambda: 100.0,
            delays=(0.0,),
        )

    monkeypatch.setattr(
        main,
        "ensure_aurora_ready",
        lambda: (_ for _ in ()).throw(
            db.AuroraDatabaseUnavailable("database is resuming; retry shortly")
        ),
    )
    response = TestClient(main.app).get("/api/v1/me")

    assert response.status_code == 503
    assert response.json() == {"detail": "database is resuming; retry shortly"}
    assert response.headers["retry-after"] == "10"
    assert response.headers["x-davdeploy-api-version"] == "v1"


def test_edge_origin_guard_rejects_direct_requests_when_configured(monkeypatch):
    edge_origin.configured_origin_token.cache_clear()
    monkeypatch.setenv("DAVDEPLOY_EDGE_ORIGIN_TOKEN_SSM_PARAMETER", "/davdeploy/edge")

    class Ssm:
        def get_parameter(self, **kwargs):
            assert kwargs == {"Name": "/davdeploy/edge", "WithDecryption": True}
            return {"Parameter": {"Value": "edge-secret"}}

    monkeypatch.setattr(edge_origin.boto3, "client", lambda service: Ssm())
    assert edge_origin.edge_origin_is_authorized("edge-secret")
    assert not edge_origin.edge_origin_is_authorized("forged")
    response = TestClient(main.app).get("/healthz")
    assert response.status_code == 403
    assert "DavDeploy edge endpoint" in response.json()["detail"]
    edge_origin.configured_origin_token.cache_clear()


def test_edge_origin_guard_is_off_without_a_parameter(monkeypatch):
    edge_origin.configured_origin_token.cache_clear()
    monkeypatch.delenv("DAVDEPLOY_EDGE_ORIGIN_TOKEN_SSM_PARAMETER", raising=False)
    assert edge_origin.edge_origin_is_authorized(None)


def test_policy_lambda_preserves_approval_boundary():
    result = policy_handler(
        {
            "input": {
                "principal": {"subject": "u", "organization_id": "o"},
                "spec": {"environments": ["production"], "monthly_budget_usd": 100},
                "action": "DEPLOY",
            }
        },
        None,
    )
    assert result["result"]["result"] == PolicyResult.APPROVAL_REQUIRED


def test_policy_client_invokes_lambda_and_parses_decision(monkeypatch):
    class Lambda:
        def invoke(self, **kwargs):
            assert kwargs["FunctionName"] == "policy-arn"
            return {
                "Payload": io.BytesIO(
                    json.dumps(
                        {"result": {"result": "ALLOW", "reason": "tested"}}
                    ).encode()
                )
            }

    monkeypatch.setattr(policy.boto3, "client", lambda service: Lambda())
    client = policy.PolicyClient()
    client.function_arn = "policy-arn"
    decision = client._invoke_lambda({"safe": True})
    assert decision.result == PolicyResult.ALLOW


def test_cognito_linker_only_links_verified_google_identity(monkeypatch):
    calls = []

    class Cognito:
        def list_users(self, **kwargs):
            return {"Users": [{"Username": "native-user"}]}

        def admin_link_provider_for_user(self, **kwargs):
            calls.append(kwargs)

    monkeypatch.setattr(lambda_cognito_link.boto3, "client", lambda service: Cognito())
    event = {
        "triggerSource": "PreSignUp_ExternalProvider",
        "userPoolId": "pool",
        "userName": "Google_123",
        "request": {
            "userAttributes": {
                "email": "Person@example.com",
                "email_verified": "true",
            }
        },
        "response": {},
    }
    result = lambda_cognito_link.handler(event, None)
    assert calls[0]["DestinationUser"]["ProviderAttributeValue"] == "native-user"
    assert result["response"]["autoConfirmUser"] is True


def test_cognito_access_token_client_id_is_accepted_as_audience(monkeypatch):
    verifier = security.JwksIdentityVerifier("https://example.test/jwks", "issuer", "client")
    verifier.client = type(
        "Client", (), {"get_signing_key_from_jwt": lambda self, token: type("Key", (), {"key": "key"})()}
    )()
    monkeypatch.setattr(
        security.jwt,
        "decode",
        lambda *args, **kwargs: {
            "sub": "subject",
            "exp": 9999999999,
            "client_id": "client",
            "token_use": "id",
            "email": "person@example.com",
            "email_verified": True,
        },
    )
    claims = verifier.verify_claims("token")
    assert claims.email == "person@example.com"
    assert claims.email_verified is True


def test_hosted_requests_share_one_verifier_so_keys_are_not_downloaded_each_time(monkeypatch):
    monkeypatch.setenv("DAVDEPLOY_JWKS_URL", "https://example.test/shared/jwks")
    monkeypatch.setenv("DAVDEPLOY_OIDC_ISSUER", "issuer")
    monkeypatch.setenv("DAVDEPLOY_OIDC_AUDIENCE", "client")
    first = security.configured_verifier()
    assert security.configured_verifier() is first
    monkeypatch.setenv("DAVDEPLOY_OIDC_AUDIENCE", "other-client")
    assert security.configured_verifier() is not first


def test_hosted_principal_retains_verified_cognito_email(monkeypatch):
    verifier = security.JwksIdentityVerifier("https://example.test/jwks", "issuer", "client")
    verifier.client = type(
        "Client", (), {"get_signing_key_from_jwt": lambda self, token: type("Key", (), {"key": "key"})()}
    )()
    monkeypatch.setattr(
        security.jwt,
        "decode",
        lambda *args, **kwargs: {
            "sub": "subject",
            "exp": 9999999999,
            "aud": "client",
            "email": "writer@davdeploy.tech",
            "email_verified": True,
        },
    )
    class Db:
        def query(self, _model):
            return self

        def filter(self, _condition):
            return self

        def one_or_none(self):
            return type(
                "Membership",
                (),
                {"subject": "subject", "organization_id": "organization", "role": "developer"},
            )()

    class Session:
        def __enter__(self):
            return Db()

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(security, "SessionLocal", lambda: Session())

    principal = verifier.verify("token")

    assert principal.email == "writer@davdeploy.tech"
    assert principal.email_verified is True


def test_cognito_access_token_is_rejected_when_identity_token_is_required(monkeypatch):
    verifier = security.JwksIdentityVerifier(
        "https://example.test/jwks",
        "https://cognito-idp.us-east-1.amazonaws.com/pool",
        "client",
    )
    verifier.client = type(
        "Client",
        (),
        {
            "get_signing_key_from_jwt": lambda self, token: type(
                "Key", (), {"key": "key"}
            )()
        },
    )()
    monkeypatch.setattr(
        security.jwt,
        "decode",
        lambda *args, **kwargs: {
            "sub": "subject",
            "exp": 9999999999,
            "client_id": "client",
            "token_use": "access",
        },
    )
    with pytest.raises(security.HTTPException) as error:
        verifier.verify_claims("token")
    assert error.value.status_code == 401


def test_serverless_stack_has_no_nat_gateway_or_lambda_vpc_attachment():
    terraform = (ROOT / "infrastructure/terraform/serverless-control-plane/main.tf").read_text()
    assert 'resource "aws_nat_gateway"' not in terraform
    assert 'resource "aws_internet_gateway"' not in terraform
    assert "vpc_config" not in terraform
    assert "enable_http_endpoint            = true" in terraform


def test_cognito_cli_refresh_tokens_last_thirty_days():
    terraform = (
        ROOT / "infrastructure/terraform/serverless-control-plane/main.tf"
    ).read_text()
    client = terraform.split(
        'resource "aws_cognito_user_pool_client" "frontend"', 1
    )[1].split('\n}', 1)[0]

    assert "access_token_validity                = 15" in client
    assert "id_token_validity                    = 15" in client
    assert "refresh_token_validity               = 30" in client
    assert 'refresh_token = "days"' in client


def test_serverless_stack_keeps_google_secret_out_of_terraform_state():
    terraform_root = ROOT / "infrastructure/terraform/serverless-control-plane"
    contract = "\n".join(path.read_text() for path in terraform_root.glob("*.tf"))
    assert "google_client_secret" not in contract
    assert "aws_cognito_identity_provider" not in contract


def test_serverless_stack_pins_an_orderable_aurora_postgresql_version():
    variables = (
        ROOT / "infrastructure/terraform/serverless-control-plane/variables.tf"
    ).read_text()
    assert 'default     = "16.15"' in variables
    assert 'default     = "16.6"' not in variables


def test_serverless_database_terminates_idle_sessions_after_fifteen_minutes():
    terraform = (
        ROOT / "infrastructure/terraform/serverless-control-plane/main.tf"
    ).read_text()
    parameter_group = terraform.split(
        'resource "aws_rds_cluster_parameter_group" "control_plane"', 1
    )[1].split('resource "aws_security_group" "database"', 1)[0]
    cluster = terraform.split(
        'resource "aws_rds_cluster" "control_plane"', 1
    )[1].split('resource "aws_rds_cluster_instance" "control_plane"', 1)[0]

    assert 'name         = "idle_session_timeout"' in parameter_group
    assert 'value        = "900000"' in parameter_group
    assert "apply_method = \"immediate\"" in parameter_group
    assert (
        "db_cluster_parameter_group_name = aws_rds_cluster_parameter_group.control_plane.name"
        in cluster
    )
    assert "apply_immediately               = true" in cluster


def test_serverless_stack_selects_the_implemented_bedrock_gateway():
    terraform = (ROOT / "infrastructure/terraform/serverless-control-plane/main.tf").read_text()
    assert 'DAVDEPLOY_MODEL_PROVIDER="bedrock"' in terraform.replace(" ", "")
    assert "bedrock-nova" not in terraform


def test_serverless_stack_uses_network_independent_bounded_fixture_executor():
    terraform = (ROOT / "infrastructure/terraform/serverless-control-plane/main.tf").read_text()
    assert 'DAVDEPLOY_EXECUTOR_MODE="embedded_fixture"' in terraform.replace(" ", "")


def test_serverless_stack_delivers_minimal_worker_wakeups_through_sqs():
    terraform = (ROOT / "infrastructure/terraform/serverless-control-plane/main.tf").read_text()
    assert "DAVDEPLOY_WORKER_QUEUE_URL" in terraform
    assert '"sqs:SendMessage"' in terraform


def test_serverless_stack_keeps_customer_result_access_decrypt_only():
    terraform = (ROOT / "infrastructure/terraform/serverless-control-plane/main.tf").read_text()
    api_policy = terraform.split('resource "aws_iam_role_policy" "api"', 1)[1].split(
        'resource "aws_iam_role" "customer_executor"', 1
    )[0]
    customer_result_access = api_policy.split("var.enable_nova_plan_reviews ? [", 1)[0]
    assert 'Action   = ["kms:Decrypt"]' in customer_result_access
    assert "Resource = var.customer_execution_kms_key_arns" in customer_result_access
    assert "kms:Encrypt" not in customer_result_access
    assert "kms:GenerateDataKey" not in customer_result_access


def test_customer_data_lifecycle_grants_use_the_bootstrapped_managed_policy():
    terraform = (ROOT / "infrastructure/terraform/serverless-control-plane/main.tf").read_text()
    api_policy = terraform.split('resource "aws_iam_role_policy" "api"', 1)[1].split(
        'resource "aws_iam_role" "customer_executor"', 1
    )[0]
    managed_policy = terraform.split('data "aws_iam_policy" "api_customer_data_lifecycle"', 1)[1].split(
        'data "aws_iam_policy" "api_nova_exact_plan_apply_codebuild"', 1
    )[0]

    assert 'policy/davdeploy-api-customer-data-lifecycle' in managed_policy
    assert 'policy_arn = data.aws_iam_policy.api_customer_data_lifecycle.arn' in managed_policy
    assert 'secretsmanager:DeleteSecret' not in api_policy
    assert 's3:ListBucketVersions' not in api_policy
    assert 's3:DeleteObjectVersion' not in api_policy


def test_serverless_stack_scopes_invitation_email_to_the_verified_sender_or_resend_parameter():
    terraform = (ROOT / "infrastructure/terraform/serverless-control-plane/main.tf").read_text()
    assert 'Action   = ["ses:SendEmail"]' in terraform
    assert "Resource = var.ses_identity_arn" in terraform
    assert 'Action   = ["ssm:GetParameter"]' in terraform
    assert "parameter${var.resend_invitation_parameter_name}" in terraform
    assert (
        'DAVDEPLOY_EMAIL_PROVIDER=var.resend_invitation_parameter_name!='
        '""?"resend":(var.ses_identity_arn==""?"disabled":"ses")'
        in terraform.replace(" ", "")
    )
    assert "DAVDEPLOY_RESEND_API_KEY_SSM_PARAMETER" in terraform
    assert "DAVDEPLOY_FRONTEND_ORIGIN" in terraform


def test_serverless_stack_scopes_release_migration_invocation():
    terraform = (ROOT / "infrastructure/terraform/serverless-control-plane/main.tf").read_text()
    assert 'name = "davdeploy-terraform-apply-github"' in terraform
    assert 'name = "invoke-davdeploy-release-migrations"' in terraform
    assert 'Action   = ["lambda:InvokeFunction"]' in terraform
    assert "Resource = aws_lambda_function.migrate.arn" in terraform


def test_operations_apply_role_scopes_event_source_mapping_changes_to_worker():
    terraform = (
        ROOT / "infrastructure/terraform/terraform-operations-bootstrap/main.tf"
    ).read_text()
    compact = "".join(terraform.split())
    runtime_policy = compact.split('sid="Runtime"', 1)[1].split(
        'sid="RuntimeEventSources"', 1
    )[0]
    event_mapping_policy = compact.split('sid="RuntimeEventSources"', 1)[1].split(
        "statement{", 1
    )[0]

    assert "lambda:CreateEventSourceMapping" not in runtime_policy
    assert "lambda:UpdateEventSourceMapping" not in runtime_policy
    assert "lambda:DeleteEventSourceMapping" not in runtime_policy
    assert (
        'resources=["arn:${data.aws_partition.current.partition}:lambda:${var.region}:'
        '${data.aws_caller_identity.current.account_id}:function:davdeploy-*"]'
        in runtime_policy
    )
    assert "lambda:CreateEventSourceMapping" in event_mapping_policy
    assert "lambda:UpdateEventSourceMapping" in event_mapping_policy
    assert "lambda:DeleteEventSourceMapping" in event_mapping_policy
    assert 'resources=["*"]' in event_mapping_policy
    assert 'variable="lambda:FunctionArn"' in event_mapping_policy
    assert (
        'values=["arn:${data.aws_partition.current.partition}:lambda:${var.region}:'
        '${data.aws_caller_identity.current.account_id}:function:davdeploy-worker"]'
        in event_mapping_policy
    )


def test_embedded_fixture_executor_is_stateless_and_bounded(monkeypatch):
    monkeypatch.setenv("DAVDEPLOY_EXECUTOR_MODE", "embedded_fixture")
    adapter = executor.configured_executor()

    deployed = adapter.deploy("environment-1", "aws-lambda-api")
    destroyed = adapter.destroy("environment-1")

    assert deployed.state == "READY"
    assert deployed.detail["fixture"] == "bounded-embedded-executor"
    assert deployed.detail["outputs"][1]["name"] == "lambda_function_arn"
    assert deployed.detail["resources"][0]["resource_type"] == "lambda_function"
    assert "app_runner" not in str(deployed.detail)
    assert destroyed.state == "DESTROYED"
    assert destroyed.detail["cleanup_verified"] is True


@pytest.mark.parametrize(
    ("profile", "output_name", "resource_type"),
    [
        ("aws-lambda-api", "lambda_function_arn", "lambda_function"),
        ("aws-app-runner", "app_runner_service_arn", "apprunner_service"),
        ("aws-ecs-fargate", "ecs_service_arn", "ecs_service"),
        ("aws-eks-governed", "eks_cluster_arn", "eks_cluster"),
        ("future-provider", "simulated_resource_reference", "simulated_service"),
    ],
)
def test_embedded_fixture_reports_the_selected_resource_family(
    profile, output_name, resource_type
):
    deployed = executor.EmbeddedFixtureExecutor().deploy("environment-1", profile)

    assert deployed.detail["outputs"][1]["name"] == output_name
    assert deployed.detail["resources"][0]["resource_type"] == resource_type


def test_serverless_stack_authorizes_only_the_selected_nova_model_family():
    terraform = (ROOT / "infrastructure/terraform/serverless-control-plane/main.tf").read_text()
    assert "foundation-model/amazon.nova-2-lite-v1:0" in terraform
    assert "inference-profile/${var.nova_model_id}" in terraform
    assert re.search(r"DAVDEPLOY_BEDROCK_MODEL_ID\s*=\s*var\.nova_model_id", terraform)
    assert "DAVDEPLOY_ENABLE_NOVA_MODEL" not in terraform
    assert "foundation-model/*" not in terraform
    variables = (
        ROOT / "infrastructure/terraform/serverless-control-plane/variables.tf"
    ).read_text()
    assert "DAVDEPLOY_INTENT_SCHEMA_REPAIR_ATTEMPTS" in terraform
    assert 'variable "nova_intent_schema_repair_attempts"' in variables
    assert "<= 2" in variables


def test_hosted_serverless_certification_is_off_by_default_with_no_workspace_allowlist():
    terraform = (ROOT / "infrastructure/terraform/serverless-control-plane/main.tf").read_text()
    variables = (
        ROOT / "infrastructure/terraform/serverless-control-plane/variables.tf"
    ).read_text()
    assert "DAVDEPLOY_ENABLE_SERVERLESS_API_HOSTED_CERTIFICATION" in terraform
    assert "var.enable_serverless_api_hosted_certification" in terraform
    assert "DAVDEPLOY_SERVERLESS_CERTIFICATION_WORKSPACE_IDS" not in terraform
    assert 'variable "enable_serverless_api_hosted_certification"' in variables
    assert 'variable "serverless_certification_workspace_ids"' not in variables
    assert "default     = false" in variables


def test_lambda_environments_leave_room_for_aws_size_limit():
    terraform = (ROOT / "infrastructure/terraform/serverless-control-plane/main.tf").read_text()
    runtime_environment = terraform.split(
        "  runtime_settings = merge(", 1
    )[1].split("  # Static, non-secret settings", 1)[0]
    runtime_config = terraform.split("  runtime_config = merge(", 1)[1].split(
        "  # AWS measures the JSON form", 1
    )[0]

    assert 'var.resend_invitation_parameter_name != "" ? {' in runtime_environment
    assert "var.enable_serverless_api_hosted_certification ? {" in runtime_environment
    assert 'DAVDEPLOY_ENABLE_NOVA_MODEL' not in runtime_environment
    assert 'condition     = local.runtime_environment_size_bytes <= 4000' in terraform
    assert 'DAVDEPLOY_SES_FROM_ADDRESS = var.ses_from_address' in runtime_environment
    assert 'variables = local.migration_environment' in terraform
    # AWS counts the JSON form; a key+value sum understated it by ~300 bytes and
    # let a 4,098-byte environment through (protected apply run 51528463243).
    assert "runtime_environment_size_bytes = length(jsonencode(local.runtime_environment))" in terraform
    assert "DAVDEPLOY_CUSTOMER_DATA_EXPORT_BUCKET" not in runtime_environment
    assert "DAVDEPLOY_CUSTOMER_DATA_EXPORT_BUCKET_OWNER" not in runtime_environment
    assert "DAVDEPLOY_CUSTOMER_DATA_EXPORT_BUCKET" in runtime_config
    assert "DAVDEPLOY_CUSTOMER_DATA_EXPORT_BUCKET_OWNER" in runtime_config
    for default_valued in ("DAVDEPLOY_AUTO_MIGRATE", "DAVDEPLOY_INTENT_SCHEMA_REPAIR_ATTEMPTS ", "DAVDEPLOY_DATABASE_NAME "):
        assert f"      {default_valued}" not in runtime_environment.split("    var.", 1)[0]
    assert 'var.database_name != "davdeploy" ? { DAVDEPLOY_DATABASE_NAME = var.database_name } : {}' in runtime_environment
    assert "var.nova_intent_schema_repair_attempts != 1 ? {" in runtime_environment


def test_terraform_plan_workflow_passes_disabled_certification_defaults():
    workflow = (ROOT / ".github/workflows/terraform-plan.yml").read_text()
    assert (
        "TF_VAR_enable_serverless_api_hosted_certification: ${{ vars.SERVERLESS_API_HOSTED_CERTIFICATION_ENABLED || 'false' }}"
        in workflow
    )
    assert "TF_VAR_serverless_certification_workspace_ids" not in workflow


def test_serverless_stack_manages_logs_and_actionable_alarms():
    terraform = (ROOT / "infrastructure/terraform/serverless-control-plane/main.tf").read_text()
    assert 'resource "aws_cloudwatch_log_group" "lambda"' in terraform
    assert 'resource "aws_cloudwatch_log_group" "api_gateway"' in terraform
    assert "retention_in_days = 14" in terraform
    assert "retention_in_days = 30" in terraform
    assert 'resource "aws_sns_topic" "operations"' in terraform
    for alarm in (
        "api_errors",
        "worker_errors",
        "api_gateway_5xx",
        "api_unauthorized_burst",
        "api_forbidden_burst",
        "api_throttled_burst",
        "cognito_failed_sign_in_burst",
        "cognito_sign_in_throttles",
        "worker_dead_letter",
        "database_capacity_high",
    ):
        assert f'resource "aws_cloudwatch_metric_alarm" "{alarm}"' in terraform


def test_api_access_log_context_excludes_credentials_and_preserves_alarm_status():
    terraform = (ROOT / "infrastructure/terraform/serverless-control-plane/main.tf").read_text()
    log_settings = terraform.split("  access_log_settings {", 1)[1].split("\n  }", 1)[0]
    values = dict(re.findall(r'(\w+)\s*=\s*"(\$context\.[^"]+)"', log_settings))
    assert values == {
        "requestId": "$context.requestId",
        "routeKey": "$context.routeKey",
        "status": "$context.status",
        "integrationError": "$context.integrationErrorMessage",
        "sourceIp": "$context.identity.sourceIp",
        "httpMethod": "$context.httpMethod",
        "path": "$context.path",
        "userAgent": "$context.identity.userAgent",
    }
    for status in (401, 403, 429):
        assert f'pattern        = "{{ $.status = {status} }}"' in terraform


def test_serverless_stack_limits_sensitive_routes_before_application_work():
    terraform = (ROOT / "infrastructure/terraform/serverless-control-plane/main.tf").read_text()
    for route in (
        "POST /api/v1/workspace/invitations",
        "POST /api/v1/intents",
        "POST /api/v1/intents/{intent_id}/plans",
        "POST /api/v1/cloud-connections/{connection_id}/aws-verify",
        "POST /api/v1/support/tickets",
        "POST /api/v1/api-credentials",
    ):
        assert f'"{route}"' in terraform
    assert 'resource "aws_apigatewayv2_route" "sensitive"' in terraform
    assert "for_each = local.sensitive_api_route_limits" in terraform
    assert "aws_apigatewayv2_route.sensitive" in terraform
    assert "aws_apigatewayv2_route.terraform_state_bootstrap" in terraform
    assert "authorization_type = \"JWT\"" in terraform
    assert "DAVDEPLOY_RATE_LIMIT_PER_MINUTE" in terraform
    assert 'resource "aws_cloudwatch_log_metric_filter" "api_unauthorized"' in terraform
    assert 'resource "aws_cloudwatch_log_metric_filter" "api_forbidden"' in terraform
    assert 'resource "aws_cloudwatch_log_metric_filter" "api_throttled"' in terraform


def test_operations_apply_role_can_manage_scoped_davdeploy_logs():
    bootstrap = (
        ROOT / "infrastructure/terraform/terraform-operations-bootstrap/main.tf"
    ).read_text()

    assert '"logs:PutMetricFilter", "logs:DeleteMetricFilter"' in bootstrap
    assert "log-group:/aws/apigateway/davdeploy*" in bootstrap
    assert "log-group:/aws/lambda/davdeploy-*" in bootstrap
    assert 'sid    = "NovaPlanOnlyLogs"' in bootstrap
    assert "log-group:/aws/codebuild/davdeploy-nova-*" in bootstrap
    assert "log-group:/aws/codebuild/davdeploy-*" not in bootstrap
    assert 'sid    = "ApiGatewayAccessLogDelivery"' in bootstrap
    assert '"logs:CreateLogDelivery", "logs:GetLogDelivery", "logs:UpdateLogDelivery"' in bootstrap
    assert '"logs:DeleteLogDelivery", "logs:ListLogDeliveries"' in bootstrap
    assert '"logs:DescribeResourcePolicies", "logs:PutResourcePolicy"' in bootstrap
    assert "log-group:*" not in bootstrap


def test_serverless_stack_allows_only_preflight_without_jwt():
    terraform = (ROOT / "infrastructure/terraform/serverless-control-plane/main.tf").read_text()
    assert 'route_key = "OPTIONS /"' in terraform
    assert 'route_key = "OPTIONS /{proxy+}"' in terraform
    assert terraform.count('authorization_type = "JWT"') == 2
    assert terraform.count("authorizer_id      = aws_apigatewayv2_authorizer.cognito.id") == 2
    assert 'resource "aws_apigatewayv2_route" "authenticated"' in terraform
    assert 'resource "aws_apigatewayv2_route" "sensitive"' in terraform


def test_edge_guard_admits_only_authenticated_terraform_state_backend_requests(monkeypatch):
    """Cloudflare challenges Terraform's Go client from AWS, so runners reach state directly."""
    edge_origin.configured_origin_token.cache_clear()
    monkeypatch.setenv("DAVDEPLOY_EDGE_ORIGIN_TOKEN_SSM_PARAMETER", "/davdeploy/edge")
    monkeypatch.setenv("DAVDEPLOY_TERRAFORM_STATE_ENABLED", "true")

    class Ssm:
        def get_parameter(self, **kwargs):
            return {"Parameter": {"Value": "edge-secret"}}

    monkeypatch.setattr(edge_origin.boto3, "client", lambda service: Ssm())
    client = TestClient(main.app)
    state = "/api/v1/terraform-state/00000000-0000-4000-8000-000000000000"
    basic = {"authorization": "Basic dXNlcjpwYXNz"}

    def edge_blocked(response):
        return response.status_code == 403 and "edge endpoint" in response.json().get("detail", "")

    assert not edge_blocked(client.get(state, headers=basic))
    assert not edge_blocked(client.post(f"{state}/lock", headers=basic, json={}))
    assert not edge_blocked(client.delete(f"{state}/unlock", headers=basic))
    assert edge_blocked(client.get(state))
    assert edge_blocked(client.get(state, headers={"authorization": "Bearer token"}))
    assert edge_blocked(client.delete(state, headers=basic))
    assert edge_blocked(client.get(f"{state}/lock", headers=basic))
    assert edge_blocked(client.get("/api/v1/terraform-state/not-a-uuid", headers=basic))
    assert edge_blocked(client.get("/api/v1/me", headers=basic))
    monkeypatch.setenv("DAVDEPLOY_TERRAFORM_STATE_ENABLED", "false")
    assert edge_blocked(client.get(state, headers=basic))
    edge_origin.configured_origin_token.cache_clear()


def test_edge_guard_admits_the_trusted_apply_role_only_on_its_runner_routes(monkeypatch):
    """The exact-plan apply build calls its input and credential routes directly via IAM auth."""
    edge_origin.configured_origin_token.cache_clear()
    monkeypatch.setenv("DAVDEPLOY_EDGE_ORIGIN_TOKEN_SSM_PARAMETER", "/davdeploy/edge")
    role = "arn:aws:iam::654654474502:role/davdeploy-nova-saved-plan-apply"
    monkeypatch.setenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_ROLE_ARN", role)
    monkeypatch.setenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_RUNNER_READY", "true")

    class Ssm:
        def get_parameter(self, **kwargs):
            return {"Parameter": {"Value": "edge-secret"}}

    monkeypatch.setattr(edge_origin.boto3, "client", lambda service: Ssm())
    client = TestClient(main.app)
    apply_build = {
        "x-davdeploy-bootstrap-principal": "arn:aws:sts::654654474502:assumed-role/"
        "davdeploy-nova-saved-plan-apply/AWSCodeBuild-6f0e0b1e-2c4f-4c55-9d1a-0c4c7a3f2b11"
    }
    other_role = {
        "x-davdeploy-bootstrap-principal": "arn:aws:sts::654654474502:assumed-role/"
        "davdeploy-nova-plan-only/AWSCodeBuild-6f0e0b1e-2c4f-4c55-9d1a-0c4c7a3f2b11"
    }

    def edge_blocked(response):
        return response.status_code == 403 and "edge endpoint" in response.json().get("detail", "")

    for path in ("/api/v1/nova-apply/input", "/api/v1/nova-apply/credentials"):
        assert not edge_blocked(client.post(path, headers=apply_build, json={}))
        assert edge_blocked(client.post(path, headers=other_role, json={}))
        assert edge_blocked(client.post(path, json={}))
        assert edge_blocked(client.get(path, headers=apply_build))
    assert edge_blocked(client.get("/api/v1/me", headers=apply_build))
    monkeypatch.setenv("DAVDEPLOY_NOVA_EXACT_PLAN_APPLY_RUNNER_READY", "false")
    assert edge_blocked(client.post("/api/v1/nova-apply/input", headers=apply_build, json={}))
    edge_origin.configured_origin_token.cache_clear()
