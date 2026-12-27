"""The customer lifecycle, as the CLI and the MCP server drive it through the REST API.

Each function is one step the web app also takes, with the same requests:
project, plan, decision, packaging, the exact Terraform plan, its permission
preflight, approval, apply and teardown, plus settings and the spend limit.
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
    client.request("GET", f"/api/v1/projects/{_id(project_id)}/repository-discovery")
    constraints = (
        f"\n\nExplicit constraints: region={region}; data={data_classification}; monthly budget USD="
        f"{monthly_budget_usd}; environments={environment}; availability={availability}; workload={workload}; "
        f"average_rps={average_rps}; peak_rps={peak_rps}."
    )
    body: Json = {"project_id": project_id, "prompt": prompt.strip() + constraints,
                  "source_repository": repository_url, "cloud_connection_id": connection_id}
    intent = client.request("POST", "/api/v1/intents", body, idempotent=True)
    plan = client.request("POST", f"/api/v1/intents/{_id(intent['id'])}/plans")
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
    job = client.request("POST", f"{base}/aws-verify", {"region": region})
    for _ in range(polls):
        if job.get("state") == "SUCCEEDED":
            return
        if job.get("state") == "FAILED":
            raise RuntimeError(f"discovering {region} failed: {job.get('error') or 'check the role in AWS'}")
        (sleep or time.sleep)(5)
        job = client.request("GET", f"{base}/aws-verification-jobs/{_id(job['id'])}")
    raise RuntimeError(f"discovering {region} is still running; plan again in a minute")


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


def preflight(client: ProductApiClient, artifact_id: str) -> Json:
    """Check the customer's deploy role against this exact plan before it is approved."""
    # A read-only check of the role against the plan: safe to repeat.
    return client.request("POST", f"/api/v1/generated-plan-artifacts/{_id(artifact_id)}/permission-preflight",
                          retry_safe=True)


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


def write_one_stack_migration(client: ProductApiClient, connection_id: str, directory: str = ".") -> Json:
    """Save the connection's move-to-one-stack script, readable only by you; never print it.

    The script holds the connection's ExternalId, as its setup link does.
    """
    import os

    migration = client.request("POST", f"/api/v1/cloud-connections/{_id(connection_id)}/one-stack-migration")
    path = os.path.join(directory, os.path.basename(str(migration["filename"])))
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        handle.write(str(migration["script"]))
    return {"connection_id": migration["connection_id"], "stack_name": migration["stack_name"], "script_path": path,
            "next": "Upload it to AWS CloudShell in the connection's account, run `bash <file>`, delete it, then run "
                    "`davdeploy complete-connection-migration`."}


def complete_one_stack_migration(client: ProductApiClient, connection_id: str) -> Json:
    return client.request("POST", f"/api/v1/cloud-connections/{_id(connection_id)}/one-stack-migration/complete")


def get_spend_limit(client: ProductApiClient, project_id: str) -> Json:
    return client.request("GET", f"/api/v1/projects/{_id(project_id)}/spend-limit")


def set_spend_limit(client: ProductApiClient, project_id: str, monthly_limit_usd: int, alert_emails: list[str]) -> Json:
    return client.request("PUT", f"/api/v1/projects/{_id(project_id)}/spend-limit",
                          {"monthly_limit_usd": monthly_limit_usd, "alert_emails": alert_emails})
