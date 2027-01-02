"""The customer lifecycle, as the CLI and the MCP server drive it through the REST API.

Each function is one step the web app also takes, with the same requests:
connecting an AWS account, project, plan, decision, packaging, the exact Terraform
plan, its permission preflight, approval, apply and teardown, changing a plan's
requirements (budget, custom domain, ...), plus settings and the spend limit.
The API stays the authority for every check. These helpers only shape requests.
"""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import quote

from davdeploy.client import ProductApiClient

Json = dict[str, Any]


def _id(value: str) -> str:
    return quote(str(value), safe="")


def create_project(client: ProductApiClient, *, name: str, repository_url: str, branch: str = "main") -> Json:
    return client.request("POST", "/api/v1/projects", {
        "name": name, "repository_url": repository_url, "repository_branch": branch,
    })


def start_plan(
    client: ProductApiClient, *, project_id: str, connection_id: str, repository_url: str, prompt: str,
    region: str = "us-east-1",
    monthly_budget_usd: int = 250, environment: str = "production", availability: str = "99.9%",
    workload: str = "Web application", data_classification: str = "restricted", average_rps: int = 5, peak_rps: int = 20,
) -> Json:
    """Repository evidence, intent, architecture plan and its customer review: the web app's New plan."""
    ensure_region_inventory(client, connection_id, region)
    intent = create_intent(
        client, project_id=project_id, connection_id=connection_id, repository_url=repository_url, prompt=prompt,
        region=region, monthly_budget_usd=monthly_budget_usd, environment=environment, availability=availability,
        workload=workload, data_classification=data_classification, average_rps=average_rps, peak_rps=peak_rps)
    return finish_plan(client, intent["id"])


def create_intent(
    client: ProductApiClient, *, project_id: str, connection_id: str, repository_url: str, prompt: str,
    region: str = "us-east-1",
    monthly_budget_usd: int = 250, environment: str = "production", availability: str = "99.9%",
    workload: str = "Web application", data_classification: str = "restricted", average_rps: int = 5, peak_rps: int = 20,
) -> Json:
    """The first half of a plan: read the repository and record what was asked for."""
    client.request("GET", f"/api/v1/projects/{_id(project_id)}/repository-discovery")
    constraints = (
        f"\n\nExplicit constraints: region={region}; data={data_classification}; monthly budget USD="
        f"{monthly_budget_usd}; environments={environment}; availability={availability}; workload={workload}; "
        f"average_rps={average_rps}; peak_rps={peak_rps}."
    )
    body: Json = {"project_id": project_id, "prompt": prompt.strip() + constraints,
                  "source_repository": repository_url, "cloud_connection_id": connection_id}
    return client.request("POST", "/api/v1/intents", body, idempotent=True)


def finish_plan(client: ProductApiClient, intent_id: str) -> Json:
    """The second half: choose the architecture and open it for review."""
    plan = client.request("POST", f"/api/v1/intents/{_id(intent_id)}/plans")
    return client.request("POST", f"/api/v1/deployment-plans/{_id(plan['id'])}/customer-review")


def ensure_region_inventory(
    client: ProductApiClient, connection_id: str, region: str, *, sleep: Any = None, polls: int = 60
) -> None:
    """Discover the plan's region in the connected account first, if DavDeploy has not yet.

    Planning reads a verified inventory of the region. Connecting verifies us-east-1, so
    the first plan in another region runs the same read-only discovery for it.
    """
    base = f"/api/v1/cloud-connections/{_id(connection_id)}"
    snapshots = client.request("GET", f"{base}/inventory-snapshots") or []
    if any(isinstance(item, dict) and item.get("region") == region for item in snapshots):
        return
    job = _verification(client, connection_id, region, sleep=sleep, polls=polls)
    if job.get("state") == "FAILED":
        raise RuntimeError(f"discovering {region} failed: {job.get('error') or 'check the role in AWS'}")
    if job.get("state") != "SUCCEEDED":
        raise RuntimeError(f"discovering {region} is still running; plan again in a minute")


def _verification(client: ProductApiClient, connection_id: str, region: str, *, sleep: Any, polls: int) -> Json:
    """Run the connection's read-only verification and discovery of a region; poll until it finishes."""
    base = f"/api/v1/cloud-connections/{_id(connection_id)}"
    job = client.request("POST", f"{base}/aws-verify", {"region": region})
    for _ in range(polls):
        if job.get("state") in ("SUCCEEDED", "FAILED"):
            return job
        (sleep or time.sleep)(5)
        job = client.request("GET", f"{base}/aws-verification-jobs/{_id(job['id'])}")
    return job


def get_revision(client: ProductApiClient, revision_id: str) -> Json:
    return client.request("GET", f"/api/v1/customer-plan-revisions/{_id(revision_id)}")


def decide_revision(client: ProductApiClient, revision_id: str, decision: str, reason: str | None = None) -> Json:
    """Approve or reject the architecture, for its current exact digest."""
    revision = get_revision(client, revision_id)
    body: Json = {"decision": decision, "content_digest": revision["content_digest"]}
    if reason:
        body["reason"] = reason
    return client.request("POST", f"/api/v1/customer-plan-revisions/{_id(revision_id)}/decisions", body)


def package_source(client: ProductApiClient, revision_id: str) -> Json:
    """Build the reviewed source into its deployable package (image, function or site)."""
    revision = get_revision(client, revision_id)
    target = (revision.get("content") or {}).get("target") or {}
    created = client.request("POST", f"/api/v1/customer-plan-revisions/{_id(revision_id)}/cloud-execution-runs", {
        "content_digest": revision["content_digest"], "expected_account_id": target.get("account_id"),
        "expected_region": target.get("region"), "mode": "AUTHENTICATED_SERVERLESS_CERTIFICATION",
        "serverless_operation": "build-artifact",
    })
    return client.request("POST", f"/api/v1/cloud-execution-runs/{_id(created['id'])}/execute", {
        "content_digest": revision["content_digest"], "confirmation": "RUN_SERVERLESS_CERTIFICATION_PHASE",
    })


def request_plan(client: ProductApiClient, revision_id: str, mode: str = "apply") -> Json:
    """Ask Nova for the exact Terraform plan (``apply``), or a teardown plan (``destroy``)."""
    revision = get_revision(client, revision_id)
    return client.request("POST", f"/api/v1/customer-plan-revisions/{_id(revision_id)}/generated-plan-runs",
                          {"content_digest": revision["content_digest"], "mode": mode}, idempotent=True)


def replan(client: ProductApiClient, plan_run_id: str) -> Json:
    return client.request("POST", f"/api/v1/generated-plan-runs/{_id(plan_run_id)}/replan", idempotent=True)


def _newest(page: Any, count: int = 3) -> Any:
    items = page.get("items") if isinstance(page, dict) else page
    return items[:count] if isinstance(items, list) else page


def list_projects(client: ProductApiClient, offset: int = 0) -> Json:
    """Ten projects, newest first, each with its newest revisions, plan runs and apply runs."""
    history = client.request("GET", f"/api/v1/workspace/plan-history?offset={max(0, offset)}&limit=10")
    return {
        "total_projects": history["total_projects"],
        "projects": [
            {
                **entry["project"],
                "newest_revisions": _newest(entry["revisions"]),
                "newest_plan_runs": _newest(entry["plan_runs"]),
                "newest_apply_runs": _newest(entry["apply_runs"]),
            }
            for entry in history["projects"]
        ],
    }


def activity(client: ProductApiClient, environment_id: str | None, limit: int, cursor: str | None) -> Any:
    """One environment's events, or one page of the workspace's, newest first."""
    if environment_id:
        return client.request("GET", f"/api/v1/audit-events?environment_id={_id(environment_id)}")
    after = f"&cursor={_id(cursor)}" if cursor else ""
    return client.request("GET", f"/api/v1/workspace/activity?limit={limit}{after}")


def lifecycle_status(client: ProductApiClient, project_id: str, revision_id: str | None = None) -> Json:
    """The newest plan runs and apply runs (and the revision), as the plan page shows them."""
    suffix = f"revision_id={_id(revision_id)}&limit=10" if revision_id else "limit=10"
    status: Json = {
        "plan_runs": client.request("GET", f"/api/v1/projects/{_id(project_id)}/generated-plan-runs?{suffix}"),
        "apply_runs": client.request("GET", f"/api/v1/projects/{_id(project_id)}/generated-plan-apply-runs?{suffix}"),
    }
    if revision_id:
        status["revision"] = get_revision(client, revision_id)
    return status


def get_artifact(client: ProductApiClient, artifact_id: str) -> Json:
    return client.request("GET", f"/api/v1/generated-plan-artifacts/{_id(artifact_id)}")


PREFLIGHT_RUNNING = ("QUEUED", "RUNNING")


def preflight(client: ProductApiClient, artifact_id: str, *, sleep=time.sleep, polls: int = 200) -> Json:
    """Check the customer's deploy role against this exact plan before it is approved.

    The service runs the check as a job; this starts it and waits for its result
    (every 3 seconds, up to 10 minutes), as the website does.
    """
    path = f"/api/v1/generated-plan-artifacts/{_id(artifact_id)}/permission-preflight"
    # A read-only check of the role against the plan: safe to repeat, and one already running is reused.
    status = client.request("POST", path, retry_safe=True)
    for _ in range(polls):
        if status.get("status") not in PREFLIGHT_RUNNING:
            return status
        sleep(3)
        status = client.request("GET", path)
    return status


def approve_artifact(client: ProductApiClient, artifact_id: str, manifest_sha256: str) -> Json:
    """A person's approval of the exact plan they reviewed (its manifest digest)."""
    return client.request("POST", f"/api/v1/generated-plan-artifacts/{_id(artifact_id)}/approve",
                          {"manifest_sha256": manifest_sha256})


def apply_artifact(client: ProductApiClient, artifact_id: str, manifest_sha256: str,
                   database_final_snapshot: str | None = None) -> Json:
    """Deploy (or tear down) an approved plan; a teardown of a database says RETAIN or DISCARD."""
    body: Json = {"manifest_sha256": manifest_sha256}
    if database_final_snapshot:
        body["database_final_snapshot"] = database_final_snapshot
    return client.request("POST", f"/api/v1/generated-plan-artifacts/{_id(artifact_id)}/apply", body,
                          idempotent=True)


def retry_apply_dispatch(client: ProductApiClient, apply_run_id: str) -> Json:
    return client.request("POST", f"/api/v1/generated-plan-apply-runs/{_id(apply_run_id)}/retry-dispatch")


def get_settings(client: ProductApiClient, project_id: str) -> Json:
    return client.request("GET", f"/api/v1/projects/{_id(project_id)}/app-settings")


def set_variables(client: ProductApiClient, project_id: str, variables: dict[str, str]) -> Json:
    return client.request("PUT", f"/api/v1/projects/{_id(project_id)}/app-settings/variables",
                          {"variables": variables})


def set_health_path(client: ProductApiClient, project_id: str, health_path: str | None) -> Json:
    """The path the load balancer probes (for example /home); None returns to the image's own."""
    return client.request("PUT", f"/api/v1/projects/{_id(project_id)}/app-settings/health-path",
                          {"health_path": health_path})


def set_secret(client: ProductApiClient, project_id: str, name: str, value: str) -> Json:
    """Send a secret's value once, to the project's AWS Secrets Manager. The reply has no value."""
    return client.request("PUT", f"/api/v1/projects/{_id(project_id)}/app-settings/secrets/{_id(name)}",
                          {"value": value})


def delete_secret(client: ProductApiClient, project_id: str, name: str) -> Json:
    return client.request("DELETE", f"/api/v1/projects/{_id(project_id)}/app-settings/secrets/{_id(name)}")


def rollback(client: ProductApiClient, project_id: str) -> Json:
    """Plan the previous healthy deploy again; a person approves it like any plan."""
    return client.request("POST", f"/api/v1/projects/{_id(project_id)}/rollback", idempotent=True)


def operations(client: ProductApiClient, project_id: str, hours: int = 24) -> Json:
    """The live service's health history, newest logs, and hourly requests and errors."""
    return client.request("GET", f"/api/v1/projects/{_id(project_id)}/operations?hours={int(hours)}")


def _write_private(directory: str, filename: str, text: str) -> str:
    """Write a file only its owner can read: setup links and scripts hold a connection's ExternalId."""
    import os

    path = os.path.join(directory, os.path.basename(filename))
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        handle.write(text)
    return path


# Connections: what Connections in the web app does. Nothing here returns an ExternalId:
# setup links, which hold it, are saved to a file only you can read, never printed.
_CONNECTION_FIELDS = ("id", "display_name", "provider", "account_id", "mode", "setup_state",
                      "plan_role_setup_state", "plan_role_policy_status")
SETUP_ACCESS_MODES = ("connect", "plan-only", "nova-apply")


def list_connections(client: ProductApiClient) -> list[Json]:
    """Your cloud connections: the account, and whether its roles are verified."""
    return [{name: item.get(name) for name in _CONNECTION_FIELDS}
            for item in client.request("GET", "/api/v1/cloud-connections") or []]


def connect_account(client: ProductApiClient, account_id: str, *, acknowledge_deploy_role: bool,
                    directory: str = ".") -> Json:
    """Connect an AWS account with one stack: save its setup link, readable only by you.

    An account keeps one connection: a verified one is returned as it is, and an unfinished
    one gets a fresh link, rather than a second connection to choose between.
    """
    existing = [item for item in list_connections(client) if item["account_id"] == account_id]
    verified = [item for item in existing if item["setup_state"] == "VERIFIED"]
    # As New plan chooses: the connection whose plan role is verified, before a discovery-only one.
    verified.sort(key=lambda item: item["plan_role_setup_state"] != "PROFILE_VERIFIED")
    if verified:
        return {"connection_id": verified[0]["id"], "already_connected": True, "connection": verified[0]}
    connection_id = existing[0]["id"] if existing else client.request(
        "POST", "/api/v1/cloud-connections", {"display_name": f"AWS account {account_id}", "provider": "aws"})["id"]
    return connection_setup_link(client, connection_id, "connect", acknowledge_deploy_role=acknowledge_deploy_role,
                                 directory=directory, account_id=account_id)


def connection_setup_link(client: ProductApiClient, connection_id: str, access_mode: str = "connect", *,
                          acknowledge_deploy_role: bool = False, directory: str = ".",
                          account_id: str | None = None) -> Json:
    """Save the AWS link that creates (``connect``) or updates (``plan-only``, ``nova-apply``) its stack."""
    if access_mode not in SETUP_ACCESS_MODES:
        raise ValueError(f"access mode must be one of {', '.join(SETUP_ACCESS_MODES)}")
    if access_mode == "connect" and not acknowledge_deploy_role:
        # As in the web app: connecting also creates the role that deploys plans you approve.
        raise ValueError("connecting creates a deploy role for plans you approve; acknowledge it to continue")
    base = f"/api/v1/cloud-connections/{_id(connection_id)}"
    account_id = account_id or client.request("GET", base)["account_id"]
    setup = client.request("POST", f"{base}/aws-quick-create", {
        "account_id": account_id, "access_mode": access_mode, "acknowledge_administrator_access": False,
        "acknowledge_nova_apply_role_setup": access_mode != "plan-only",
    })
    path = _write_private(directory, f"davdeploy-{access_mode}-{connection_id}.url", f"{setup['quick_create_url']}\n")
    return {"connection_id": connection_id, "access_mode": access_mode, "setup_link_path": path,
            "next": "Signed in to that AWS account, open the link (macOS: open \"$(cat <file>)\"), create the stack, "
                    "delete the file, then run `davdeploy verify-connection`."}


def verify_connection(client: ProductApiClient, connection_id: str, region: str = "us-east-1", *,
                      sleep: Any = None, polls: int = 60) -> Json:
    """Verify the connection's roles and discover the region, read-only, as Verify in the web app does."""
    job = _verification(client, connection_id, region, sleep=sleep, polls=polls)
    connection = client.request("GET", f"/api/v1/cloud-connections/{_id(connection_id)}")
    return {"verification": {"state": job.get("state"), "error": job.get("error")},
            "connection": {name: connection.get(name) for name in _CONNECTION_FIELDS}}


def disconnect_connection(client: ProductApiClient, connection_id: str) -> Json:
    """Remove the connection from DavDeploy. Its roles stay in AWS until you delete its stack."""
    client.request("DELETE", f"/api/v1/cloud-connections/{_id(connection_id)}")
    return {"connection_id": connection_id, "disconnected": True,
            "next": "Delete this connection's CloudFormation stacks in the account (their names contain "
                    f"{str(connection_id)[:8]}) to remove its roles."}


def revise_requirements(client: ProductApiClient, revision_id: str, *, monthly_budget_usd: int | None = None,
                        availability_target: str | None = None, data_classification: str | None = None,
                        public_access: bool | None = None, custom_domain: str | None = None,
                        model_access: str | None = None) -> Json:
    """Change a plan's requirements, as Change requirements does: a new draft revision to review.

    ``custom_domain`` is the service's or static website's own hostname and ``model_access`` a serverless API's
    Bedrock model; "" removes either. What is deployed stays until the new revision is deployed.
    """
    changes = {"monthly_budget_usd": monthly_budget_usd, "availability_target": availability_target,
               "data_classification": data_classification, "public_access": public_access,
               "custom_domain": custom_domain, "model_access": model_access}
    body = {name: value for name, value in changes.items() if value is not None}
    if not body:
        raise ValueError("name at least one requirement to change")
    revision = get_revision(client, revision_id)
    return client.request("POST", f"/api/v1/customer-plans/{_id(revision['plan_id'])}/constraint-revisions", body)


def custom_domain_status(client: ProductApiClient, revision_id: str) -> Json:
    """The service's or static website's own hostname: its stage and the DNS records to add."""
    return client.request("GET", f"/api/v1/customer-plan-revisions/{_id(revision_id)}/custom-domain")


def write_one_stack_migration(client: ProductApiClient, connection_id: str, directory: str = ".") -> Json:
    """Save the connection's move-to-one-stack script, readable only by you; never print it.

    The script holds the connection's ExternalId, as its setup link does.
    """
    migration = client.request("POST", f"/api/v1/cloud-connections/{_id(connection_id)}/one-stack-migration")
    path = _write_private(directory, str(migration["filename"]), str(migration["script"]))
    return {"connection_id": migration["connection_id"], "stack_name": migration["stack_name"], "script_path": path,
            "next": "Upload it to AWS CloudShell in the connection's account, run `bash <file>`, delete it, then run "
                    "`davdeploy complete-connection-migration`."}


def complete_one_stack_migration(client: ProductApiClient, connection_id: str) -> Json:
    return client.request("POST", f"/api/v1/cloud-connections/{_id(connection_id)}/one-stack-migration/complete")


def push_deploy_status(client: ProductApiClient, project_id: str) -> Json:
    """Deploy on push: whether it is on, its standing approval and the latest pushes."""
    return client.request("GET", f"/api/v1/projects/{_id(project_id)}/push-deploy")


def set_push_deploy(client: ProductApiClient, project_id: str, *, auto_apply: bool, rotate_secret: bool = False,
                    directory: str = ".") -> Json:
    """Turn deploy on push on (an administrator); ``auto_apply`` is your standing approval of plans
    that only replace the image or settings. A new webhook secret is saved to a file only you can read."""
    result = client.request("PUT", f"/api/v1/projects/{_id(project_id)}/push-deploy",
                            {"auto_apply": auto_apply, "rotate_secret": rotate_secret})
    secret = result.pop("secret", None)
    if secret:
        result["secret_path"] = _write_private(directory, f"davdeploy-push-secret-{project_id}.txt", f"{secret}\n")
        result["next"] = (f"In the GitHub repository: Settings, Webhooks, Add webhook. Payload URL "
                          f"{result['payload_url']}, content type application/json, the secret from the file, "
                          "and just the push event. Then delete the file.")
    return result


def disable_push_deploy(client: ProductApiClient, project_id: str) -> Json:
    return client.request("DELETE", f"/api/v1/projects/{_id(project_id)}/push-deploy")


def get_spend_limit(client: ProductApiClient, project_id: str) -> Json:
    return client.request("GET", f"/api/v1/projects/{_id(project_id)}/spend-limit")


def set_spend_limit(client: ProductApiClient, project_id: str, monthly_limit_usd: int, alert_emails: list[str]) -> Json:
    return client.request("PUT", f"/api/v1/projects/{_id(project_id)}/spend-limit",
                          {"monthly_limit_usd": monthly_limit_usd, "alert_emails": alert_emails})
