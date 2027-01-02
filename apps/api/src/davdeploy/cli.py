"""The davdeploy command line. It forwards a caller's token to the governed API."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

from davdeploy import cli_auth
from davdeploy import lifecycle_client as lifecycle
from davdeploy.cli_auth import resolve_token
from davdeploy.client import ProductApiClient
from davdeploy.progress import terminal_progress

CLI_PROTOCOL_VERSION = "v1"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="davdeploy", description="Plan, approve and deploy with DavDeploy.")
    parser.add_argument("--api-url", default=os.getenv("DAVDEPLOY_API_URL", cli_auth.DEFAULT_API_URL))
    parser.add_argument("--token", default=os.getenv("DAVDEPLOY_TOKEN"))
    subparsers = parser.add_subparsers(dest="command", required=True)

    auth = subparsers.add_parser("auth", help="authenticate this CLI with DavDeploy")
    auth_subparsers = auth.add_subparsers(dest="auth_command", required=True)
    auth_login = auth_subparsers.add_parser("login", help="sign in through your browser")
    auth_login.add_argument(
        "--no-browser", action="store_true", help="print the address instead; use this over SSH"
    )
    auth_subparsers.add_parser("status", help="show who this CLI is signed in as")
    auth_subparsers.add_parser("logout", help="sign out and end this CLI's access")

    _lifecycle_parsers(subparsers)

    intent = subparsers.add_parser("analyze-workload")
    intent.add_argument("--project-id", required=True)
    intent.add_argument("--prompt", required=True)
    intent.add_argument("--idempotency-key", required=True)
    intent.add_argument("--repository")
    intent.add_argument("--cloud-connection-id")

    plan = subparsers.add_parser("plan-infrastructure")
    plan.add_argument("--intent-id", required=True)

    get_plan = subparsers.add_parser("get-plan")
    get_plan.add_argument("--plan-id", required=True)

    compare = subparsers.add_parser("compare-architectures")
    compare.add_argument("--plan-id", required=True)

    execute = subparsers.add_parser("execute-approved-plan")
    execute.add_argument("--plan-id", required=True)

    environment = subparsers.add_parser("get-environment-status")
    environment.add_argument("--environment-id", required=True)

    audit = subparsers.add_parser("get-audit-events", help="workspace activity, newest first, or one environment's")
    audit.add_argument("--environment-id")
    audit.add_argument("--limit", type=int, default=50, help="workspace events a page, 1 to 200 (default 50)")
    audit.add_argument("--cursor", help="next_cursor from the previous page")

    destroy = subparsers.add_parser("destroy-environment")
    destroy.add_argument("--environment-id", required=True)

    estimate = subparsers.add_parser("get-cost-estimate")
    estimate.add_argument("--plan-id", required=True)

    approval = subparsers.add_parser("get-approval-status")
    approval.add_argument("--plan-id", required=True)

    approve = subparsers.add_parser("approve-plan")
    approve.add_argument("--plan-id", required=True)
    approve.add_argument("--plan-hash", required=True)

    generated_artifact = subparsers.add_parser(
        "get-generated-plan-artifact",
        help="inspect safe evidence for one generated Terraform plan",
    )
    generated_artifact.add_argument("--artifact-id", required=True)

    approve_generated = subparsers.add_parser(
        "approve-generated-plan",
        help="approve one generated Terraform plan by its exact manifest digest",
    )
    approve_generated.add_argument("--artifact-id", required=True)
    approve_generated.add_argument("--manifest-sha256", required=True)

    customer_review = subparsers.add_parser("create-customer-review")
    customer_review.add_argument("--plan-id", required=True)

    customer_get = subparsers.add_parser("get-customer-review")
    customer_get.add_argument("--revision-id", required=True)

    customer_submit = subparsers.add_parser("submit-customer-review")
    customer_submit.add_argument("--revision-id", required=True)

    customer_execute = subparsers.add_parser("execute-customer-dry-run")
    customer_execute.add_argument("--revision-id", required=True)

    terraform_render = subparsers.add_parser("render-customer-terraform")
    terraform_render.add_argument("--revision-id", required=True)
    terraform_render.add_argument("--content-digest", required=True)

    cloud_preflight = subparsers.add_parser("preflight-customer-cloud")
    cloud_preflight.add_argument("--revision-id", required=True)
    cloud_preflight.add_argument("--content-digest", required=True)
    cloud_preflight.add_argument("--expected-account-id")
    cloud_preflight.add_argument("--region", required=True)
    cloud_preflight.add_argument("--budget-ceiling-usd", type=int)
    cloud_preflight.add_argument("--runtime-identity-configured", action="store_true")

    terraform_review = subparsers.add_parser("review-customer-terraform-plan")
    terraform_review.add_argument("--revision-id", required=True)
    terraform_review.add_argument("--content-digest", required=True)
    terraform_review.add_argument("--preflight-id")
    terraform_review.add_argument("--expected-account-id")
    terraform_review.add_argument("--region", required=True)
    terraform_review.add_argument("--authenticated", action="store_true")
    terraform_review.add_argument("--destroy", action="store_true")

    cloud_run = subparsers.add_parser("create-customer-cloud-run")
    cloud_run.add_argument("--revision-id", required=True)
    cloud_run.add_argument("--content-digest", required=True)
    cloud_run.add_argument("--terraform-render-id")
    cloud_run.add_argument("--preflight-id")
    cloud_run.add_argument("--terraform-plan-review-id")
    cloud_run.add_argument("--expected-account-id")
    cloud_run.add_argument("--region", required=True)
    cloud_run.add_argument("--confirmation")
    cloud_run.add_argument(
        "--serverless-operation",
        choices=(
            "build-artifact",
            "plan",
            "apply-saved-plan",
            "health",
            "destroy-plan",
            "destroy-saved-plan",
            "verify-cleanup",
        ),
    )
    cloud_run.add_argument("--prior-run-id")
    cloud_run.add_argument("--source-commit")
    cloud_run.add_argument("--destroy", action="store_true")

    image_build = subparsers.add_parser("build-customer-image")
    image_build.add_argument("--revision-id", required=True)
    image_build.add_argument("--content-digest", required=True)
    image_build.add_argument("--expected-account-id")
    image_build.add_argument("--region", required=True)
    image_build.add_argument("--confirmation", required=True)

    queue_cloud_run = subparsers.add_parser("queue-customer-cloud-run")
    queue_cloud_run.add_argument("--run-id", required=True)
    queue_cloud_run.add_argument("--content-digest", required=True)
    queue_cloud_run.add_argument("--confirmation", required=True)

    cloud_evidence = subparsers.add_parser("get-customer-cloud-run-evidence")
    cloud_evidence.add_argument("--run-id", required=True)

    reconcile_cloud_run = subparsers.add_parser("reconcile-customer-cloud-run-result")
    reconcile_cloud_run.add_argument("--run-id", required=True)

    customer_queue = subparsers.add_parser("list-customer-reviews")
    customer_queue.add_argument("--state")

    recommend = subparsers.add_parser("recommend-optimization")
    recommend.add_argument("--environment-id", required=True)

    change = subparsers.add_parser("create-change-plan")
    change.add_argument("--environment-id", required=True)

    incidents = subparsers.add_parser("get-incidents")
    incidents.add_argument("--environment-id", required=True)
    return parser


def _lifecycle_parsers(subparsers: Any) -> None:
    """The customer lifecycle, step by step, as the web app takes it."""
    add = subparsers.add_parser
    command = add("create-project", help="create a project for one repository")
    command.add_argument("--name", required=True)
    command.add_argument("--repository-url", required=True)
    command.add_argument("--branch", default="main")
    command = add("start-plan", help="plan an architecture for the project in a connected AWS account")
    command.add_argument("--project-id", required=True)
    command.add_argument("--connection-id", required=True)
    command.add_argument("--repository-url", required=True)
    command.add_argument("--prompt", required=True)
    command.add_argument("--region", default="us-east-1")
    command.add_argument("--monthly-budget-usd", type=int, default=250)
    command.add_argument(
        "--workload", default="Web application",
        choices=["AI API", "Web API", "Web application", "Static website", "Background worker", "Data pipeline"])
    command.add_argument("--availability", default="99.9%", choices=["99.5%", "99.9%", "99.95%", "99.99%"])
    command.add_argument("--data", default="restricted", choices=["restricted", "internal", "public"])
    command = add("get-revision", help="read a plan revision")
    command.add_argument("--revision-id", required=True)
    command = add("decide-revision", help="approve or reject a plan revision's architecture")
    command.add_argument("--revision-id", required=True)
    command.add_argument("--decision", choices=["APPROVED", "REJECTED"], required=True)
    command.add_argument("--reason")
    command = add("package-source", help="package the reviewed source (image, function or site)")
    command.add_argument("--revision-id", required=True)
    command = add("request-generated-plan", help="ask Nova for the exact Terraform plan, or a teardown plan")
    command.add_argument("--revision-id", required=True)
    command.add_argument("--destroy", action="store_true")
    command = add("replan", help="request a fresh plan for a plan run")
    command.add_argument("--plan-run-id", required=True)
    command = add("projects", help="your projects and their ids, newest first, ten at a time")
    command.add_argument("--offset", type=int, default=0, help="how many projects to skip")
    command = add("lifecycle-status", help="newest plan runs and apply runs of a project")
    command.add_argument("--project-id", required=True)
    command.add_argument("--revision-id")
    command = add("preflight-generated-plan", help="check the deploy role against one exact plan")
    command.add_argument("--artifact-id", required=True)
    command = add("apply-generated-plan", help="deploy or tear down one approved plan")
    command.add_argument("--artifact-id", required=True)
    command.add_argument("--manifest-sha256", required=True)
    command.add_argument("--database-final-snapshot", choices=["RETAIN", "DISCARD"])
    command = add("retry-apply-dispatch", help="dispatch an apply run again")
    command.add_argument("--apply-run-id", required=True)
    command = add("get-settings", help="a project's variables and secret names")
    command.add_argument("--project-id", required=True)
    command = add("set-variables", help="replace a project's variables (NAME=value ...)")
    command.add_argument("--project-id", required=True)
    command.add_argument("assignments", nargs="*", metavar="NAME=value")
    command = add("set-health-path", help="the path the load balancer probes; omit --path for the image's own")
    command.add_argument("--project-id", required=True)
    command.add_argument("--path")
    command = add("set-secret", help="store a secret, read from standard input, in the project's AWS account")
    command.add_argument("--project-id", required=True)
    command.add_argument("--name", required=True)
    command = add("delete-secret", help="delete a secret from the project's AWS account")
    command.add_argument("--project-id", required=True)
    command.add_argument("--name", required=True)
    command = add("connections", help="your cloud connections and whether their roles are verified")
    command = add("connect-account", help="connect an AWS account: save its one-stack setup link (mode 600)")
    command.add_argument("--account-id", required=True)
    command.add_argument("--acknowledge-deploy-role", action="store_true",
                         help="connecting creates a role that deploys only plans you approve")
    command.add_argument("--directory", default=".", help="where to save the link (mode 600)")
    command = add("connection-setup-link", help="save a connection's stack link again, or a role update's")
    command.add_argument("--connection-id", required=True)
    command.add_argument("--access-mode", choices=lifecycle.SETUP_ACCESS_MODES, default="connect")
    command.add_argument("--acknowledge-deploy-role", action="store_true")
    command.add_argument("--directory", default=".", help="where to save the link (mode 600)")
    command = add("verify-connection", help="verify a connection's roles and discover a region, read-only")
    command.add_argument("--connection-id", required=True)
    command.add_argument("--region", default="us-east-1")
    command = add("disconnect-connection", help="remove a connection from DavDeploy (its stack stays in AWS)")
    command.add_argument("--connection-id", required=True)
    command = add("revise-requirements", help="change a plan's budget, availability, data, access or custom domain")
    command.add_argument("--revision-id", required=True)
    command.add_argument("--monthly-budget-usd", type=int)
    command.add_argument("--availability", choices=["99.9%", "99.99%"])
    command.add_argument("--data", choices=["public", "internal", "restricted"])
    command.add_argument("--public-access", action=argparse.BooleanOptionalAction, default=None)
    command.add_argument("--custom-domain", help="the service's or static website's own hostname; \"\" removes it")
    command.add_argument("--model-access", help="a serverless API's Bedrock model; \"\" removes it")
    command = add("custom-domain", help="the service's or static website's own hostname: its stage and the DNS records to add")
    command.add_argument("--revision-id", required=True)
    command = add("migrate-connection", help="save the script that moves an earlier connection into one stack")
    command.add_argument("--connection-id", required=True)
    command.add_argument("--directory", default=".", help="where to save the script (mode 600)")
    command = add("complete-connection-migration", help="after the script ran: use the connection's one stack")
    command.add_argument("--connection-id", required=True)
    command = add("rollback", help="plan the previous healthy deploy again (approve it like any plan)")
    command.add_argument("--project-id", required=True)
    command = add("operations", help="the live service's health history, logs, requests and errors")
    command.add_argument("--project-id", required=True)
    command.add_argument("--hours", type=int, default=24, help="how far back, 1 to 168 (default 24)")
    command = add("push-deploy", help="deploy on push: its setting and the latest pushes")
    command.add_argument("--project-id", required=True)
    command = add("set-push-deploy", help="turn deploy on push on; saves a new webhook secret (mode 600)")
    command.add_argument("--project-id", required=True)
    command.add_argument("--auto-apply", action="store_true",
                         help="your standing approval: deploy plans that only replace the image or settings")
    command.add_argument("--rotate-secret", action="store_true", help="issue a new webhook URL and secret")
    command.add_argument("--directory", default=".", help="where to save the secret (mode 600)")
    command = add("disable-push-deploy", help="turn deploy on push off")
    command.add_argument("--project-id", required=True)
    command = add("get-spend-limit", help="a project's spend limit and this month's spend")
    command.add_argument("--project-id", required=True)
    command = add("set-spend-limit", help="set a project's monthly limit and the emails AWS alerts")
    command.add_argument("--project-id", required=True)
    command.add_argument("--monthly-limit-usd", type=int, required=True)
    command.add_argument("--alert-email", action="append", required=True)


def _assignments(values: list[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for item in values:
        name, separator, value = item.partition("=")
        if not separator or not name:
            raise SystemExit(f"write each variable as NAME=value, not {item!r}")
        result[name] = value
    return result


def _secret_from_stdin() -> str:
    """The secret's value, from standard input: never an argument, which shells and ps can show."""
    value = sys.stdin.read()
    value = value.removesuffix("\n")
    if not value:
        raise SystemExit("pipe the secret's value on standard input")
    return value


def _run_lifecycle(args: argparse.Namespace, client: ProductApiClient) -> Any:
    commands = {
        "create-project": lambda: lifecycle.create_project(
            client, name=args.name, repository_url=args.repository_url, branch=args.branch),
        "start-plan": lambda: lifecycle.start_plan(
            client, project_id=args.project_id, connection_id=args.connection_id,
            repository_url=args.repository_url, prompt=args.prompt, region=args.region,
            monthly_budget_usd=args.monthly_budget_usd, workload=args.workload,
            availability=args.availability, data_classification=args.data),
        "get-revision": lambda: lifecycle.get_revision(client, args.revision_id),
        "decide-revision": lambda: lifecycle.decide_revision(client, args.revision_id, args.decision, args.reason),
        "package-source": lambda: lifecycle.package_source(client, args.revision_id),
        "request-generated-plan": lambda: lifecycle.request_plan(
            client, args.revision_id, "destroy" if args.destroy else "apply"),
        "replan": lambda: lifecycle.replan(client, args.plan_run_id),
        "projects": lambda: lifecycle.list_projects(client, args.offset),
        "get-audit-events": lambda: lifecycle.activity(client, args.environment_id, args.limit, args.cursor),
        "lifecycle-status": lambda: lifecycle.lifecycle_status(client, args.project_id, args.revision_id),
        "preflight-generated-plan": lambda: lifecycle.preflight(client, args.artifact_id),
        "apply-generated-plan": lambda: lifecycle.apply_artifact(
            client, args.artifact_id, args.manifest_sha256, args.database_final_snapshot),
        "retry-apply-dispatch": lambda: lifecycle.retry_apply_dispatch(client, args.apply_run_id),
        "get-settings": lambda: lifecycle.get_settings(client, args.project_id),
        "set-variables": lambda: lifecycle.set_variables(client, args.project_id, _assignments(args.assignments)),
        "set-health-path": lambda: lifecycle.set_health_path(client, args.project_id, args.path),
        "set-secret": lambda: lifecycle.set_secret(client, args.project_id, args.name, _secret_from_stdin()),
        "delete-secret": lambda: lifecycle.delete_secret(client, args.project_id, args.name),
        "operations": lambda: lifecycle.operations(client, args.project_id, args.hours),
        "rollback": lambda: lifecycle.rollback(client, args.project_id),
        **_connection_commands(args, client),
        "migrate-connection": lambda: lifecycle.write_one_stack_migration(client, args.connection_id, args.directory),
        "complete-connection-migration": lambda: lifecycle.complete_one_stack_migration(client, args.connection_id),
        "push-deploy": lambda: lifecycle.push_deploy_status(client, args.project_id),
        "set-push-deploy": lambda: lifecycle.set_push_deploy(
            client, args.project_id, auto_apply=args.auto_apply, rotate_secret=args.rotate_secret,
            directory=args.directory),
        "disable-push-deploy": lambda: lifecycle.disable_push_deploy(client, args.project_id),
        "get-spend-limit": lambda: lifecycle.get_spend_limit(client, args.project_id),
        "set-spend-limit": lambda: lifecycle.set_spend_limit(
            client, args.project_id, args.monthly_limit_usd, args.alert_email),
    }
    return commands[args.command]() if args.command in commands else None


def _connection_commands(args: argparse.Namespace, client: ProductApiClient) -> dict[str, Any]:
    return {
        "connections": lambda: lifecycle.list_connections(client),
        "connect-account": lambda: lifecycle.connect_account(
            client, args.account_id, acknowledge_deploy_role=args.acknowledge_deploy_role, directory=args.directory),
        "connection-setup-link": lambda: lifecycle.connection_setup_link(
            client, args.connection_id, args.access_mode, acknowledge_deploy_role=args.acknowledge_deploy_role,
            directory=args.directory),
        "verify-connection": lambda: lifecycle.verify_connection(client, args.connection_id, args.region),
        "disconnect-connection": lambda: lifecycle.disconnect_connection(client, args.connection_id),
        "revise-requirements": lambda: lifecycle.revise_requirements(
            client, args.revision_id, monthly_budget_usd=args.monthly_budget_usd, availability_target=args.availability,
            data_classification=args.data, public_access=args.public_access, custom_domain=args.custom_domain,
            model_access=args.model_access),
        "custom-domain": lambda: lifecycle.custom_domain_status(client, args.revision_id),
    }


def run(args: argparse.Namespace, client: ProductApiClient) -> Any:
    result = _run_lifecycle(args, client)
    return result if result is not None else _run_request(args, client)


def _run_request(
    args: argparse.Namespace, client: ProductApiClient
) -> dict[str, Any] | list[dict[str, Any]]:
    if args.command == "analyze-workload":
        return client.request(
            "POST",
            "/api/v1/intents",
            {
                "project_id": args.project_id,
                "prompt": args.prompt,
                "source_repository": args.repository,
                "cloud_connection_id": args.cloud_connection_id,
                "idempotency_key": args.idempotency_key,
            },
        )
    if args.command == "plan-infrastructure":
        return client.request("POST", f"/api/v1/intents/{args.intent_id}/plans")
    if args.command == "get-plan":
        return client.request("GET", f"/api/v1/deployment-plans/{args.plan_id}")
    if args.command == "compare-architectures":
        plan = client.request("GET", f"/api/v1/deployment-plans/{args.plan_id}")
        return plan["payload"]["architecture"]["candidates"]
    if args.command == "get-cost-estimate":
        plan = client.request("GET", f"/api/v1/deployment-plans/{args.plan_id}")
        return plan["payload"]["architecture"]["cost_estimate"]
    if args.command == "get-approval-status":
        plan = client.request("GET", f"/api/v1/deployment-plans/{args.plan_id}")
        return {key: plan[key] for key in ("id", "state", "plan_hash", "policy_result")}
    if args.command == "approve-plan":
        return client.request(
            "POST",
            f"/api/v1/deployment-plans/{args.plan_id}/approve",
            {"plan_hash": args.plan_hash},
        )
    if args.command == "get-generated-plan-artifact":
        return client.request(
            "GET", f"/api/v1/generated-plan-artifacts/{args.artifact_id}"
        )
    if args.command == "approve-generated-plan":
        return client.request(
            "POST",
            f"/api/v1/generated-plan-artifacts/{args.artifact_id}/approve",
            {"manifest_sha256": args.manifest_sha256},
        )
    if args.command == "create-customer-review":
        return client.request("POST", f"/api/v1/deployment-plans/{args.plan_id}/customer-review")
    if args.command == "get-customer-review":
        return client.request("GET", f"/api/v1/customer-plan-revisions/{args.revision_id}")
    if args.command == "submit-customer-review":
        return client.request("POST", f"/api/v1/customer-plan-revisions/{args.revision_id}/submit")
    if args.command == "execute-customer-dry-run":
        return client.request(
            "POST", f"/api/v1/customer-plan-revisions/{args.revision_id}/execute-dry-run"
        )
    if args.command == "render-customer-terraform":
        return client.request(
            "POST",
            f"/api/v1/customer-plan-revisions/{args.revision_id}/terraform-plan-renders",
            {"content_digest": args.content_digest},
        )
    if args.command == "preflight-customer-cloud":
        return client.request(
            "POST",
            f"/api/v1/customer-plan-revisions/{args.revision_id}/cloud-readiness-preflights",
            {
                "content_digest": args.content_digest,
                "expected_account_id": args.expected_account_id,
                "allowed_regions": [args.region],
                "required_tags": {"ManagedBy": "davdeploy"},
                "budget_ceiling_usd": args.budget_ceiling_usd,
                "execution_mode": "PLAN_ONLY",
                "require_reviewed_pr": False,
                "runtime_identity_configured": args.runtime_identity_configured,
            },
        )
    if args.command == "review-customer-terraform-plan":
        return client.request(
            "POST",
            f"/api/v1/customer-plan-revisions/{args.revision_id}/terraform-plan-reviews",
            {
                "content_digest": args.content_digest,
                "preflight_id": args.preflight_id,
                "expected_account_id": args.expected_account_id,
                "expected_region": args.region,
                "mode": (
                    "AUTHENTICATED_TERRAFORM_DESTROY_PLAN"
                    if args.authenticated and args.destroy
                    else "AUTHENTICATED_TERRAFORM_PLAN"
                    if args.authenticated
                    else "LOCAL_CONTRACT_ONLY"
                ),
                "allow_cloud_plan": args.authenticated,
            },
        )
    if args.command == "create-customer-cloud-run":
        return client.request(
            "POST",
            f"/api/v1/customer-plan-revisions/{args.revision_id}/cloud-execution-runs",
            {
                "content_digest": args.content_digest,
                "terraform_render_id": args.terraform_render_id,
                "preflight_id": args.preflight_id,
                "terraform_plan_review_id": args.terraform_plan_review_id,
                "expected_account_id": args.expected_account_id,
                "expected_region": args.region,
                "mode": (
                    "AUTHENTICATED_SERVERLESS_CERTIFICATION"
                    if args.serverless_operation
                    else "AUTHENTICATED_APP_RUNNER_DESTROY"
                    if args.destroy
                    else "AUTHENTICATED_APP_RUNNER_APPLY"
                ),
                "confirmation": args.confirmation,
                "serverless_operation": args.serverless_operation,
                "prior_run_id": args.prior_run_id,
                "source_commit": args.source_commit,
            },
        )
    if args.command == "build-customer-image":
        return client.request(
            "POST",
            f"/api/v1/customer-plan-revisions/{args.revision_id}/customer-image-builds",
            {
                "content_digest": args.content_digest,
                "expected_account_id": args.expected_account_id,
                "expected_region": args.region,
                "confirmation": args.confirmation,
            },
        )
    if args.command == "queue-customer-cloud-run":
        return client.request(
            "POST",
            f"/api/v1/cloud-execution-runs/{args.run_id}/execute",
            {"content_digest": args.content_digest, "confirmation": args.confirmation},
        )
    if args.command == "get-customer-cloud-run-evidence":
        return client.request("GET", f"/api/v1/cloud-execution-runs/{args.run_id}/evidence")
    if args.command == "reconcile-customer-cloud-run-result":
        return client.request("POST", f"/api/v1/cloud-execution-runs/{args.run_id}/reconcile-result")
    if args.command == "list-customer-reviews":
        suffix = f"?state={args.state}" if args.state else ""
        return client.request("GET", f"/api/v1/admin/customer-plan-revisions{suffix}")
    if args.command == "execute-approved-plan":
        return client.request("POST", f"/api/v1/deployment-plans/{args.plan_id}/execute")
    if args.command == "get-environment-status":
        return client.request("GET", f"/api/v1/environments/{args.environment_id}")
    if args.command == "destroy-environment":
        return client.request("POST", f"/api/v1/environments/{args.environment_id}/destroy-plan")
    if args.command == "recommend-optimization":
        return client.request("GET", f"/api/v1/environments/{args.environment_id}/recommendation")
    if args.command == "create-change-plan":
        return client.request("POST", f"/api/v1/environments/{args.environment_id}/change-plan")
    if args.command == "get-incidents":
        return client.request("GET", f"/api/v1/environments/{args.environment_id}/incidents")
    raise ValueError(f"unknown command: {args.command}")


def _auth(args: argparse.Namespace) -> int:
    try:
        if args.auth_command == "login":
            result = cli_auth.login(api_url=args.api_url, open_browser=not args.no_browser)
        elif args.auth_command == "status":
            result = cli_auth.status(api_url=args.api_url)
        else:
            result = cli_auth.logout()
    except RuntimeError as error:
        print(f"davdeploy auth: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("davdeploy auth: stopped", file=sys.stderr)
        return 130
    print(json.dumps(result, indent=2, default=str))
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "auth":
        return _auth(args)
    try:
        token = resolve_token(args.token, api_url=args.api_url)
    except RuntimeError as error:
        print(f"davdeploy auth: {error}", file=sys.stderr)
        return 1
    if not token:
        raise SystemExit("run `davdeploy auth login` or set DAVDEPLOY_TOKEN")
    api_url = cli_auth.request_url(args.token, args.api_url)
    try:
        with terminal_progress():
            result = run(args, ProductApiClient(api_url, token))
    except (RuntimeError, ValueError) as error:
        print(f"davdeploy: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
