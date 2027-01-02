"""A small stdio MCP server exposing only governed davdeploy operations."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from davdeploy import lifecycle_client as lifecycle
from davdeploy.cli_auth import request_url, resolve_token
from davdeploy.client import ProductApiClient
from davdeploy.progress import ticking

MCP_TOOL_SCHEMA_VERSION = "v1"
PROGRESS_INTERVAL_SECONDS = 1.0

TOOL_DEFINITIONS = [
    {
        "name": "analyze_workload",
        "description": "Turn a workload outcome into a typed request. It does not execute infrastructure.",
        "inputSchema": {
            "type": "object",
            "required": ["project_id", "prompt", "idempotency_key"],
            "properties": {
                "project_id": {"type": "string"},
                "prompt": {"type": "string"},
                "idempotency_key": {"type": "string"},
                "source_repository": {"type": "string"},
                "cloud_connection_id": {"type": "string"},
            },
        },
    },
    {
        "name": "plan_infrastructure",
        "description": "Create a policy-evaluated immutable plan from an interpreted workload.",
        "inputSchema": {
            "type": "object",
            "required": ["intent_id"],
            "properties": {"intent_id": {"type": "string"}},
        },
    },
    {
        "name": "compare_architectures",
        "description": "Return the selected architecture and alternatives from an existing immutable plan.",
        "inputSchema": {
            "type": "object",
            "required": ["plan_id"],
            "properties": {"plan_id": {"type": "string"}},
        },
    },
    {
        "name": "get_cost_estimate",
        "description": "Return the fixture cost estimate and assumptions from an existing plan. It is not actual AWS billing.",
        "inputSchema": {
            "type": "object",
            "required": ["plan_id"],
            "properties": {"plan_id": {"type": "string"}},
        },
    },
    {
        "name": "get_plan",
        "description": "Read a tenant-scoped immutable deployment plan.",
        "inputSchema": {
            "type": "object",
            "required": ["plan_id"],
            "properties": {"plan_id": {"type": "string"}},
        },
    },
    {
        "name": "get_approval_status",
        "description": "Read plan state and approval requirement. This server has no approval tool.",
        "inputSchema": {
            "type": "object",
            "required": ["plan_id"],
            "properties": {"plan_id": {"type": "string"}},
        },
    },
    {
        "name": "create_customer_plan_review",
        "description": "Create one customer-facing AWS review draft from an existing governed deployment plan. It does not submit, approve, or deploy.",
        "inputSchema": {
            "type": "object",
            "required": ["plan_id"],
            "properties": {"plan_id": {"type": "string"}},
        },
    },
    {
        "name": "get_customer_plan_review",
        "description": "Read a tenant-scoped customer-plan revision with its digest, status, cost, security, observability and audit context.",
        "inputSchema": {
            "type": "object",
            "required": ["revision_id"],
            "properties": {"revision_id": {"type": "string"}},
        },
    },
    {
        "name": "submit_customer_plan_review",
        "description": "Submit an exact customer-plan revision for human administrator review. It never approves or deploys.",
        "inputSchema": {
            "type": "object",
            "required": ["revision_id"],
            "properties": {"revision_id": {"type": "string"}},
        },
    },
    {
        "name": "decide_customer_plan_review",
        "description": "Record an administrator's explicit APPROVED or REJECTED decision for one exact submitted customer-plan digest. The API independently verifies the MCP caller's workspace role and tenant membership.",
        "inputSchema": {
            "type": "object",
            "required": ["revision_id", "decision", "content_digest"],
            "properties": {
                "revision_id": {"type": "string"},
                "decision": {"type": "string", "enum": ["APPROVED", "REJECTED"]},
                "content_digest": {"type": "string"},
                "reason": {"type": "string"},
            },
        },
    },
    {
        "name": "execute_approved_customer_dry_run",
        "description": "Request the local bounded dry-run executor for an already approved customer-plan revision. API policy remains authoritative; no cloud credentials are returned.",
        "inputSchema": {
            "type": "object",
            "required": ["revision_id"],
            "properties": {"revision_id": {"type": "string"}},
        },
    },
    {
        "name": "render_customer_terraform",
        "description": "Render a Terraform contract for an approved customer-plan digest. It cannot plan, apply, or destroy cloud resources.",
        "inputSchema": {
            "type": "object",
            "required": ["revision_id", "content_digest"],
            "properties": {"revision_id": {"type": "string"}, "content_digest": {"type": "string"}},
        },
    },
    {
        "name": "preflight_customer_cloud",
        "description": "Run the governed preflight for an approved digest. It only evaluates boundaries and never changes cloud resources.",
        "inputSchema": {
            "type": "object",
            "required": ["revision_id", "content_digest", "region"],
            "properties": {
                "revision_id": {"type": "string"}, "content_digest": {"type": "string"},
                "region": {"type": "string"}, "expected_account_id": {"type": "string"},
                "budget_ceiling_usd": {"type": "integer"}, "runtime_identity_configured": {"type": "boolean"},
            },
        },
    },
    {
        "name": "review_customer_terraform_plan",
        "description": "Record a Terraform plan review for an approved digest. Authenticated planning remains backend-gated and never applies infrastructure.",
        "inputSchema": {
            "type": "object",
            "required": ["revision_id", "content_digest", "region"],
            "properties": {
                "revision_id": {"type": "string"}, "content_digest": {"type": "string"},
                "preflight_id": {"type": "string"}, "expected_account_id": {"type": "string"},
                "region": {"type": "string"}, "authenticated": {"type": "boolean"},
                "destroy": {"type": "boolean", "description": "Generate a reviewed Terraform destroy plan only."},
            },
        },
    },
    {
        "name": "create_customer_cloud_run",
        "description": "Create an approval-gated cloud execution request. App Runner uses its existing mode. The optional serverless_operation is only for the administrator-controlled certification workspace and requires exact prior-run chaining and confirmation.",
        "inputSchema": {
            "type": "object",
            "required": ["revision_id", "content_digest", "region"],
            "properties": {
                "revision_id": {"type": "string"}, "content_digest": {"type": "string"},
                "terraform_render_id": {"type": "string"}, "preflight_id": {"type": "string"},
                "terraform_plan_review_id": {"type": "string"}, "expected_account_id": {"type": "string"},
                "region": {"type": "string"}, "confirmation": {"type": "string"},
                "destroy": {"type": "boolean", "description": "Execute only a reviewed saved Terraform destroy plan."},
                "serverless_operation": {
                    "type": "string",
                    "enum": ["build-artifact", "plan", "apply-saved-plan", "health", "destroy-plan", "destroy-saved-plan", "verify-cleanup"],
                },
                "prior_run_id": {"type": "string"},
                "source_commit": {"type": "string", "pattern": "^[a-fA-F0-9]{40}$"},
            },
        },
    },
    {
        "name": "build_customer_image",
        "description": "Build and push exactly one commit pinned from the repository already selected by an approved plan. This cannot create or update an App Runner service.",
        "inputSchema": {
            "type": "object",
            "required": ["revision_id", "content_digest", "region", "confirmation"],
            "properties": {
                "revision_id": {"type": "string"}, "content_digest": {"type": "string"},
                "expected_account_id": {"type": "string"}, "region": {"type": "string"},
                "confirmation": {"type": "string", "description": "Must be BUILD_CUSTOMER_IMAGE."},
            },
        },
    },
    {
        "name": "queue_customer_cloud_run",
        "description": "Queue an already-ready exact cloud execution request. The API independently verifies role, digest, policy, approval, and confirmation.",
        "inputSchema": {
            "type": "object",
            "required": ["run_id", "content_digest", "confirmation"],
            "properties": {"run_id": {"type": "string"}, "content_digest": {"type": "string"}, "confirmation": {"type": "string"}},
        },
    },
    {
        "name": "get_customer_cloud_run_evidence",
        "description": "Read tenant-scoped execution evidence, including observed outputs and destruction proof when available.",
        "inputSchema": {"type": "object", "required": ["run_id"], "properties": {"run_id": {"type": "string"}}},
    },
    {
        "name": "reconcile_customer_cloud_run_result",
        "description": "Replay only an administrator-authorized, completed runner result whose encrypted artifact could not previously be read. It never reruns Terraform.",
        "inputSchema": {"type": "object", "required": ["run_id"], "properties": {"run_id": {"type": "string"}}},
    },
    {
        "name": "execute_approved_plan",
        "description": "Ask the governed API to execute an already executable plan. API policy and exact-plan approval remain authoritative.",
        "inputSchema": {
            "type": "object",
            "required": ["plan_id"],
            "properties": {"plan_id": {"type": "string"}},
        },
    },
    {
        "name": "get_environment_status",
        "description": "Read independently observed environment state.",
        "inputSchema": {
            "type": "object",
            "required": ["environment_id"],
            "properties": {"environment_id": {"type": "string"}},
        },
    },
    {
        "name": "explain_environment",
        "description": "Read the tenant-scoped desired and independently observed state for an environment.",
        "inputSchema": {
            "type": "object",
            "required": ["environment_id"],
            "properties": {"environment_id": {"type": "string"}},
        },
    },
    {
        "name": "recommend_optimization",
        "description": "Return a non-mutating Day-2 recommendation from bounded local telemetry evidence.",
        "inputSchema": {
            "type": "object",
            "required": ["environment_id"],
            "properties": {"environment_id": {"type": "string"}},
        },
    },
    {
        "name": "create_change_plan",
        "description": "Create a governed immutable change plan. It does not approve or autonomously apply a protected change.",
        "inputSchema": {
            "type": "object",
            "required": ["environment_id"],
            "properties": {"environment_id": {"type": "string"}},
        },
    },
    {
        "name": "get_incidents",
        "description": "Read tenant-scoped Day-2 incident evidence for one environment.",
        "inputSchema": {
            "type": "object",
            "required": ["environment_id"],
            "properties": {"environment_id": {"type": "string"}},
        },
    },
    {
        "name": "get_audit_events",
        "description": "Read tenant-scoped audit events, optionally for one environment.",
        "inputSchema": {"type": "object", "properties": {"environment_id": {"type": "string"}}},
    },
    {
        "name": "destroy_environment",
        "description": "Create a governed destroy plan. It does not approve or execute protected deletion.",
        "inputSchema": {
            "type": "object",
            "required": ["environment_id"],
            "properties": {"environment_id": {"type": "string"}},
        },
    },
]


def _tool(name: str, description: str, required: list[str], properties: dict[str, Any]) -> dict[str, Any]:
    return {"name": name, "description": description,
            "inputSchema": {"type": "object", "required": required, "properties": properties}}


_S = {"type": "string"}
# The customer lifecycle. There is deliberately no tool to approve an exact Terraform plan,
# none that takes a secret's value, and none that disconnects an account: a person approves
# (in the web app or the CLI), types secret values, and decides to remove an account's access.
LIFECYCLE_TOOLS = [
    _tool("create_project", "Create a project for one repository.", ["name", "repository_url"],
          {"name": _S, "repository_url": _S, "branch": _S}),
    _tool("start_plan", "Plan an architecture for a project in a connected AWS account. Nothing changes in AWS.",
          ["project_id", "connection_id", "repository_url", "prompt"],
          {"project_id": _S, "connection_id": _S, "repository_url": _S, "prompt": _S, "region": _S,
           "monthly_budget_usd": {"type": "integer"},
           "workload": {"type": "string", "enum": ["AI API", "Web API", "Web application", "Static website",
                                                   "Background worker", "Data pipeline"]},
           "availability": {"type": "string", "enum": ["99.5%", "99.9%", "99.95%", "99.99%"]},
           "data": {"type": "string", "enum": ["restricted", "internal", "public"]}}),
    _tool("get_revision", "Read a plan revision: its architecture, target, state and digest.", ["revision_id"],
          {"revision_id": _S}),
    _tool("package_source", "Package the reviewed source into its image, function or site. Nothing is deployed.",
          ["revision_id"], {"revision_id": _S}),
    _tool("request_generated_plan", "Ask Nova for the exact Terraform plan (mode apply) or a teardown plan "
          "(mode destroy). A person must approve it before anything changes.", ["revision_id"],
          {"revision_id": _S, "mode": {"type": "string", "enum": ["apply", "destroy"]}}),
    _tool("replan", "Request a fresh exact plan for a plan run.", ["plan_run_id"], {"plan_run_id": _S}),
    _tool("lifecycle_status", "The newest plan runs and apply runs of a project.", ["project_id"],
          {"project_id": _S, "revision_id": _S}),
    _tool("get_generated_plan_artifact", "Read one exact plan: its resources, price, policy and approval state.",
          ["artifact_id"], {"artifact_id": _S}),
    _tool("preflight_generated_plan", "Check the customer's deploy role against one exact plan.",
          ["artifact_id"], {"artifact_id": _S}),
    _tool("apply_generated_plan", "Deploy (or tear down) an exact plan a person has already approved.",
          ["artifact_id", "manifest_sha256"],
          {"artifact_id": _S, "manifest_sha256": _S,
           "database_final_snapshot": {"type": "string", "enum": ["RETAIN", "DISCARD"]}}),
    _tool("retry_apply_dispatch", "Dispatch an apply run again.", ["apply_run_id"], {"apply_run_id": _S}),
    _tool("get_settings", "A project's environment variables and secret names (never secret values).",
          ["project_id"], {"project_id": _S}),
    _tool("set_variables", "Replace a project's plain environment variables. Never put secrets here.",
          ["project_id", "variables"],
          {"project_id": _S, "variables": {"type": "object", "additionalProperties": _S}}),
    _tool("set_health_path", "Set the path the load balancer's health check requests (for example /home), "
          "or null for the image's own. The next plan uses it.", ["project_id"],
          {"project_id": _S, "health_path": {"type": ["string", "null"]}}),
    _tool("rollback", "Plan the previous healthy deploy again (its build and settings). A person must approve it "
          "before anything changes.", ["project_id"], {"project_id": _S}),
    _tool("get_operations", "A live service's health history, newest log lines, and hourly requests, "
          "errors and latency.", ["project_id"],
          {"project_id": _S, "hours": {"type": "integer", "minimum": 1, "maximum": 168}}),
    _tool("get_push_deploy", "Deploy on push: whether it is on, its standing approval and the latest pushes.",
          ["project_id"], {"project_id": _S}),
    _tool("set_push_deploy", "Turn deploy on push on (an administrator). auto_apply is your standing approval of "
          "plans that only replace the image or settings; other plans wait for approval. A new webhook secret is "
          "saved to a file only you can read, never returned.", ["project_id", "auto_apply"],
          {"project_id": _S, "auto_apply": {"type": "boolean"}, "rotate_secret": {"type": "boolean"},
           "directory": _S}),
    _tool("disable_push_deploy", "Turn deploy on push off.", ["project_id"], {"project_id": _S}),
    _tool("get_spend_limit", "A project's monthly spend limit and this month's spend.", ["project_id"],
          {"project_id": _S}),
    _tool("set_spend_limit", "Set a project's monthly limit; AWS Budgets emails the addresses.",
          ["project_id", "monthly_limit_usd", "alert_emails"],
          {"project_id": _S, "monthly_limit_usd": {"type": "integer"},
           "alert_emails": {"type": "array", "items": _S}}),
    _tool("list_connections", "Your cloud connections: each account, and whether its roles are verified.", [], {}),
    _tool("connect_account", "Connect an AWS account with one stack. Saves its setup link to a file only you can "
          "read (the link holds the connection's ExternalId): a person opens it in AWS and creates the stack. "
          "An account keeps one connection.", ["account_id", "acknowledge_deploy_role"],
          {"account_id": _S, "acknowledge_deploy_role": {"type": "boolean"}, "directory": _S}),
    _tool("connection_setup_link", "Save a connection's stack link again (connect), or a role update's "
          "(plan-only, nova-apply), to a file only you can read.", ["connection_id"],
          {"connection_id": _S, "access_mode": {"type": "string", "enum": ["connect", "plan-only", "nova-apply"]},
           "acknowledge_deploy_role": {"type": "boolean"}, "directory": _S}),
    _tool("verify_connection", "Verify a connection's roles and discover a region, read-only.", ["connection_id"],
          {"connection_id": _S, "region": _S}),
    _tool("migrate_connection", "Save the script that moves an earlier connection into one stack, to a file only "
          "you can read. A person runs it in AWS CloudShell.", ["connection_id"], {"connection_id": _S, "directory": _S}),
    _tool("complete_connection_migration", "After the migration script ran: use the connection's one stack.",
          ["connection_id"], {"connection_id": _S}),
    _tool("revise_requirements", "Change a plan's requirements: a new draft revision to review. custom_domain is a "
          "service's or static website's own hostname and model_access a serverless API's Bedrock model (\"\" removes either).",
          ["revision_id"], {"revision_id": _S, "monthly_budget_usd": {"type": "integer"},
                            "availability_target": {"type": "string", "enum": ["99.9%", "99.99%"]},
                            "data_classification": {"type": "string", "enum": ["public", "internal", "restricted"]},
                            "public_access": {"type": "boolean"}, "custom_domain": _S, "model_access": _S}),
    _tool("get_custom_domain", "The service's or static website's own hostname: its stage and the DNS records to add.",
          ["revision_id"], {"revision_id": _S}),
]
TOOL_DEFINITIONS = [*TOOL_DEFINITIONS, *LIFECYCLE_TOOLS]


class davdeployMcp:
    def __init__(self, client: ProductApiClient):
        self.client = client

    def _lifecycle_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        calls = _lifecycle_calls(self.client, arguments)
        return calls[name]() if name in calls else None

    def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        result = self._lifecycle_tool(name, arguments)
        return result if result is not None else self._request_tool(name, arguments)

    def _request_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        if name == "analyze_workload":
            return self.client.request("POST", "/api/v1/intents", arguments)
        if name == "plan_infrastructure":
            return self.client.request("POST", f"/api/v1/intents/{arguments['intent_id']}/plans")
        if name in {
            "compare_architectures",
            "get_cost_estimate",
            "get_plan",
            "get_approval_status",
        }:
            plan = self.client.request("GET", f"/api/v1/deployment-plans/{arguments['plan_id']}")
            if name == "compare_architectures":
                return {
                    "selected": plan["payload"]["architecture"]["profile"],
                    "candidates": plan["payload"]["architecture"]["candidates"],
                }
            if name == "get_cost_estimate":
                return plan["payload"]["architecture"]["cost_estimate"]
            if name == "get_approval_status":
                return {key: plan[key] for key in ("id", "state", "plan_hash", "policy_result")}
            return plan
        if name == "create_customer_plan_review":
            return self.client.request(
                "POST", f"/api/v1/deployment-plans/{arguments['plan_id']}/customer-review"
            )
        if name == "get_customer_plan_review":
            return self.client.request(
                "GET", f"/api/v1/customer-plan-revisions/{arguments['revision_id']}"
            )
        if name == "submit_customer_plan_review":
            return self.client.request(
                "POST", f"/api/v1/customer-plan-revisions/{arguments['revision_id']}/submit"
            )
        if name == "decide_customer_plan_review":
            return self.client.request(
                "POST",
                f"/api/v1/customer-plan-revisions/{arguments['revision_id']}/decisions",
                {
                    "decision": arguments["decision"],
                    "content_digest": arguments["content_digest"],
                    "reason": arguments.get("reason"),
                },
            )
        if name == "execute_approved_customer_dry_run":
            return self.client.request(
                "POST", f"/api/v1/customer-plan-revisions/{arguments['revision_id']}/execute-dry-run"
            )
        if name == "render_customer_terraform":
            return self.client.request(
                "POST",
                f"/api/v1/customer-plan-revisions/{arguments['revision_id']}/terraform-plan-renders",
                {"content_digest": arguments["content_digest"]},
            )
        if name == "preflight_customer_cloud":
            return self.client.request(
                "POST",
                f"/api/v1/customer-plan-revisions/{arguments['revision_id']}/cloud-readiness-preflights",
                {
                    "content_digest": arguments["content_digest"],
                    "expected_account_id": arguments.get("expected_account_id"),
                    "allowed_regions": [arguments["region"]],
                    "required_tags": {"ManagedBy": "davdeploy"},
                    "budget_ceiling_usd": arguments.get("budget_ceiling_usd"),
                    "execution_mode": "PLAN_ONLY",
                    "require_reviewed_pr": False,
                    "runtime_identity_configured": bool(arguments.get("runtime_identity_configured")),
                },
            )
        if name == "review_customer_terraform_plan":
            authenticated = bool(arguments.get("authenticated"))
            return self.client.request(
                "POST",
                f"/api/v1/customer-plan-revisions/{arguments['revision_id']}/terraform-plan-reviews",
                {
                    "content_digest": arguments["content_digest"],
                    "preflight_id": arguments.get("preflight_id"),
                    "expected_account_id": arguments.get("expected_account_id"),
                    "expected_region": arguments["region"],
                    "mode": (
                        "AUTHENTICATED_TERRAFORM_DESTROY_PLAN"
                        if authenticated and bool(arguments.get("destroy"))
                        else "AUTHENTICATED_TERRAFORM_PLAN"
                        if authenticated
                        else "LOCAL_CONTRACT_ONLY"
                    ),
                    "allow_cloud_plan": authenticated,
                },
            )
        if name == "create_customer_cloud_run":
            serverless_operation = arguments.get("serverless_operation")
            return self.client.request(
                "POST",
                f"/api/v1/customer-plan-revisions/{arguments['revision_id']}/cloud-execution-runs",
                {
                    "content_digest": arguments["content_digest"],
                    "terraform_render_id": arguments.get("terraform_render_id"),
                    "preflight_id": arguments.get("preflight_id"),
                    "terraform_plan_review_id": arguments.get("terraform_plan_review_id"),
                    "expected_account_id": arguments.get("expected_account_id"),
                    "expected_region": arguments["region"],
                    "mode": (
                        "AUTHENTICATED_SERVERLESS_CERTIFICATION"
                        if serverless_operation
                        else "AUTHENTICATED_APP_RUNNER_DESTROY"
                        if bool(arguments.get("destroy"))
                        else "AUTHENTICATED_APP_RUNNER_APPLY"
                    ),
                    "confirmation": arguments.get("confirmation"),
                    "serverless_operation": serverless_operation,
                    "prior_run_id": arguments.get("prior_run_id"),
                    "source_commit": arguments.get("source_commit"),
                },
            )
        if name == "build_customer_image":
            return self.client.request(
                "POST",
                f"/api/v1/customer-plan-revisions/{arguments['revision_id']}/customer-image-builds",
                {
                    "content_digest": arguments["content_digest"],
                    "expected_account_id": arguments.get("expected_account_id"),
                    "expected_region": arguments["region"],
                    "confirmation": arguments["confirmation"],
                },
            )
        if name == "queue_customer_cloud_run":
            return self.client.request(
                "POST",
                f"/api/v1/cloud-execution-runs/{arguments['run_id']}/execute",
                {"content_digest": arguments["content_digest"], "confirmation": arguments["confirmation"]},
            )
        if name == "get_customer_cloud_run_evidence":
            return self.client.request("GET", f"/api/v1/cloud-execution-runs/{arguments['run_id']}/evidence")
        if name == "reconcile_customer_cloud_run_result":
            return self.client.request("POST", f"/api/v1/cloud-execution-runs/{arguments['run_id']}/reconcile-result")
        if name == "execute_approved_plan":
            return self.client.request(
                "POST", f"/api/v1/deployment-plans/{arguments['plan_id']}/execute"
            )
        if name in {"get_environment_status", "explain_environment"}:
            return self.client.request("GET", f"/api/v1/environments/{arguments['environment_id']}")
        if name == "recommend_optimization":
            return self.client.request(
                "GET", f"/api/v1/environments/{arguments['environment_id']}/recommendation"
            )
        if name == "create_change_plan":
            return self.client.request(
                "POST", f"/api/v1/environments/{arguments['environment_id']}/change-plan"
            )
        if name == "get_incidents":
            return self.client.request("GET", f"/api/v1/environments/{arguments['environment_id']}/incidents")
        if name == "get_audit_events":
            suffix = (
                f"?environment_id={arguments['environment_id']}"
                if arguments.get("environment_id")
                else ""
            )
            return self.client.request("GET", f"/api/v1/audit-events{suffix}")
        if name == "destroy_environment":
            return self.client.request(
                "POST", f"/api/v1/environments/{arguments['environment_id']}/destroy-plan"
            )
        raise ValueError(f"unknown MCP tool: {name}")


def _connection_calls(client: ProductApiClient, a: dict[str, Any]) -> dict[str, Any]:
    directory = a.get("directory") or "."
    return {
        "list_connections": lambda: lifecycle.list_connections(client),
        "connect_account": lambda: lifecycle.connect_account(
            client, a["account_id"], acknowledge_deploy_role=bool(a.get("acknowledge_deploy_role")), directory=directory),
        "connection_setup_link": lambda: lifecycle.connection_setup_link(
            client, a["connection_id"], a.get("access_mode") or "connect",
            acknowledge_deploy_role=bool(a.get("acknowledge_deploy_role")), directory=directory),
        "verify_connection": lambda: lifecycle.verify_connection(client, a["connection_id"], a.get("region") or "us-east-1"),
        "migrate_connection": lambda: lifecycle.write_one_stack_migration(client, a["connection_id"], directory),
        "complete_connection_migration": lambda: lifecycle.complete_one_stack_migration(client, a["connection_id"]),
        "revise_requirements": lambda: lifecycle.revise_requirements(
            client, a["revision_id"], **{name: a[name] for name in (
                "monthly_budget_usd", "availability_target", "data_classification", "public_access", "custom_domain",
                "model_access") if name in a}),
        "get_custom_domain": lambda: lifecycle.custom_domain_status(client, a["revision_id"]),
    }


def _lifecycle_calls(client: ProductApiClient, a: dict[str, Any]) -> dict[str, Any]:
    return {
        "create_project": lambda: lifecycle.create_project(
            client, name=a["name"], repository_url=a["repository_url"], branch=a.get("branch") or "main"),
        "start_plan": lambda: lifecycle.start_plan(
            client, project_id=a["project_id"], connection_id=a["connection_id"],
            repository_url=a["repository_url"], prompt=a["prompt"], region=a.get("region") or "us-east-1",
            monthly_budget_usd=int(a.get("monthly_budget_usd") or 250),
            workload=a.get("workload") or "Web application", availability=a.get("availability") or "99.9%",
            data_classification=a.get("data") or "restricted"),
        "get_revision": lambda: lifecycle.get_revision(client, a["revision_id"]),
        "package_source": lambda: lifecycle.package_source(client, a["revision_id"]),
        "request_generated_plan": lambda: lifecycle.request_plan(client, a["revision_id"], a.get("mode") or "apply"),
        "replan": lambda: lifecycle.replan(client, a["plan_run_id"]),
        "lifecycle_status": lambda: lifecycle.lifecycle_status(client, a["project_id"], a.get("revision_id")),
        "get_generated_plan_artifact": lambda: lifecycle.get_artifact(client, a["artifact_id"]),
        "preflight_generated_plan": lambda: lifecycle.preflight(client, a["artifact_id"]),
        "apply_generated_plan": lambda: lifecycle.apply_artifact(
            client, a["artifact_id"], a["manifest_sha256"], a.get("database_final_snapshot")),
        "retry_apply_dispatch": lambda: lifecycle.retry_apply_dispatch(client, a["apply_run_id"]),
        "get_settings": lambda: lifecycle.get_settings(client, a["project_id"]),
        "set_variables": lambda: lifecycle.set_variables(client, a["project_id"], dict(a["variables"])),
        "set_health_path": lambda: lifecycle.set_health_path(client, a["project_id"], a.get("health_path")),
        "rollback": lambda: lifecycle.rollback(client, a["project_id"]),
        "get_operations": lambda: lifecycle.operations(client, a["project_id"], a.get("hours", 24)),
        "get_push_deploy": lambda: lifecycle.push_deploy_status(client, a["project_id"]),
        "set_push_deploy": lambda: lifecycle.set_push_deploy(
            client, a["project_id"], auto_apply=bool(a["auto_apply"]), rotate_secret=bool(a.get("rotate_secret")),
            directory=a.get("directory", ".")),
        "disable_push_deploy": lambda: lifecycle.disable_push_deploy(client, a["project_id"]),
        "get_spend_limit": lambda: lifecycle.get_spend_limit(client, a["project_id"]),
        **_connection_calls(client, a),
        "set_spend_limit": lambda: lifecycle.set_spend_limit(
            client, a["project_id"], int(a["monthly_limit_usd"]), list(a["alert_emails"])),
    }


def _send(message: dict[str, Any]) -> None:
    print(json.dumps(message), flush=True)


@contextmanager
def _call_progress(params: dict[str, Any], notify: Callable[[dict[str, Any]], None]) -> Iterator[None]:
    """Send MCP progress notifications while a tool runs, if the client asked for them."""
    token = (params.get("_meta") or {}).get("progressToken")
    if token is None:
        yield
        return
    last = 0

    def report(percent: int) -> None:
        nonlocal last
        # The protocol requires each value to be higher than the one before.
        if percent <= last:
            return
        last = percent
        notify({"jsonrpc": "2.0", "method": "notifications/progress", "params": {
            "progressToken": token, "progress": percent, "total": 100,
            "message": f"{params.get('name')} is still running (estimate)"}})

    with ticking(report, PROGRESS_INTERVAL_SECONDS):
        yield


def handle_request(
    server: davdeployMcp, request: dict[str, Any], notify: Callable[[dict[str, Any]], None] = _send
) -> dict[str, Any] | None:
    method = request.get("method")
    request_id = request.get("id")
    if method == "notifications/initialized":
        return None
    if method == "initialize":
        result = {
            "protocolVersion": request.get("params", {}).get("protocolVersion", "2025-03-26"),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "davdeploy", "version": "0.1.0", "toolSchemaVersion": MCP_TOOL_SCHEMA_VERSION},
        }
    elif method == "tools/list":
        result = {"schemaVersion": MCP_TOOL_SCHEMA_VERSION, "tools": TOOL_DEFINITIONS}
    elif method == "tools/call":
        params = request.get("params", {})
        try:
            with _call_progress(params, notify):
                payload = server.call_tool(params["name"], params.get("arguments", {}))
            result = {"content": [{"type": "text", "text": json.dumps(payload, default=str)}]}
        except (KeyError, ValueError, RuntimeError) as error:
            result = {"content": [{"type": "text", "text": str(error)}], "isError": True}
    else:
        if request_id is None:
            return None
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": -32601, "message": "method not found"},
        }
    if request_id is None:
        return None
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def main() -> int:
    api_url = os.getenv("DAVDEPLOY_API_URL", "http://127.0.0.1:8080")
    token = os.getenv("DAVDEPLOY_TOKEN")
    if not token:
        # The CLI's signed-in session (`davdeploy auth login`), when there is one.
        try:
            token = resolve_token(None, api_url=api_url)
        except RuntimeError:
            token = None
    if not token:
        print(
            "DAVDEPLOY_TOKEN is required; MCP never obtains cloud credentials", file=sys.stderr
        )
        return 2
    # A signed-in session's token lasts an hour; the server asks for the current one each call.
    provider = token if os.getenv("DAVDEPLOY_TOKEN") else (lambda: resolve_token(None, api_url=api_url))
    server = davdeployMcp(ProductApiClient(request_url(os.getenv("DAVDEPLOY_TOKEN"), api_url), provider))
    for line in sys.stdin:
        if not line.strip():
            continue
        response = handle_request(server, json.loads(line))
        if response is not None:
            _send(response)
    return 0


if __name__ == "__main__":
    sys.exit(main())
