"""One GitHub App, many workspaces: each sees only the installations bound to it.

A workspace binds an installation by sending a GitHub user through OAuth; it then sees
only the repositories that user could reach. Repository lists, branches, analysis, source
tokens, publication and webhooks are all limited to those bindings.
"""

from __future__ import annotations

import hashlib
import hmac
import json

import pytest
from davdeploy.integrations import (
    GitHubInstallation,
    GitHubRepository,
    RepositoryAnalysis,
    RepositoryMetadata,
)
from davdeploy.models import GitHubAppInstallationState, Organization
from davdeploy.security import LOCAL_USERS, Principal
from test_product import founder, make_service

OWNER_REPO = "owner/private-app"
OTHER_OWNER_REPO = "owner/other-private"


def other_tenant() -> Principal:
    subject, organization_id, role = LOCAL_USERS["other-tenant"]
    return Principal(subject, organization_id, role)


class LiveGitHub:
    """The live adapter's surface, with the owner's one installation (id 700)."""

    execution = "EXECUTED_READ_ONLY"
    client_id = "Iv1.client"

    def __init__(self):
        self.tokens: list[tuple[str, str]] = []
        self.user_access = {"code-owner": ("owner", {"700": {OWNER_REPO}})}

    def oauth_configured(self):
        return True

    def app_slug(self):
        return "davdeploy"

    def state_signing_key(self):
        return b"k" * 32

    def installations(self):
        return []

    def installation(self, installation_id):
        assert installation_id == "700"
        return GitHubInstallation("700", "owner", "User")

    def oauth_user_installations(self, code):
        return self.user_access[code]

    def repositories(self, installation_id):
        assert installation_id == "700"
        return [
            GitHubRepository(OWNER_REPO, f"https://github.com/{OWNER_REPO}", "main"),
            GitHubRepository(OTHER_OWNER_REPO, f"https://github.com/{OTHER_OWNER_REPO}", "main"),
        ]

    def branches(self, installation_id, repository):
        return ["main"]

    def scoped_read_token(self, repository, *, installation_id):
        self.tokens.append((installation_id, repository))
        return "short-lived"

    def inspect_repository(self, installation_id, repository, ref=None):
        return RepositoryMetadata("github_app", installation_id, OWNER_REPO, "main")

    def analyze_repository(self, installation_id, repository, ref=None):
        return RepositoryAnalysis(
            provider="github_app",
            repository=OWNER_REPO,
            selected_branch="main",
            default_branch="main",
            manifests=("package.json",),
            runtime_hints=("node",),
            framework_hints=(),
            database_hints=(),
            secret_hints=(),
            deployment_hints=(),
            confidence=0.9,
            limitations=(),
            source_commit="a" * 40,
        )


@pytest.fixture
def live(monkeypatch):
    service, db = make_service()
    github = LiveGitHub()
    service.github = github
    if not db.get(Organization, "org-other"):
        db.add(Organization(id="org-other", name="Other"))
        db.commit()
    return service, db, github


def connect(service, principal, code="code-owner"):
    links = service.github_app.connect_links(principal)
    state = links["authorize_url"].split("state=")[1].split("&")[0]
    from urllib.parse import unquote

    return service.github_app.complete_connection(principal, code, unquote(state))


def test_a_new_workspace_sees_no_installation_and_cannot_reach_one_by_id(live):
    service, _, _ = live
    assert service.github_app.connection_status(other_tenant())["installations"] == []
    with pytest.raises(PermissionError):
        service.github_app.repositories(other_tenant(), "700")
    with pytest.raises(PermissionError):
        service.github_app.branches(other_tenant(), "700", OWNER_REPO)
    with pytest.raises(PermissionError):
        service.github_app.scoped_read_token("org-other", OWNER_REPO)


def test_connecting_binds_only_what_the_github_user_can_reach(live):
    service, _, github = live
    status = connect(service, founder())

    assert [item["id"] for item in status["installations"]] == ["700"]
    names = [item["full_name"] for item in service.github_app.repositories(founder(), "700")]
    assert names == [
        OWNER_REPO
    ]  # the installation also holds OTHER_OWNER_REPO; the user can't reach it
    with pytest.raises(PermissionError):
        service.github_app.branches(founder(), "700", OTHER_OWNER_REPO)
    assert service.github_app.scoped_read_token("org-demo", OWNER_REPO) == "short-lived"
    assert github.tokens == [("700", OWNER_REPO)]
    with pytest.raises(PermissionError):
        service.github_app.scoped_read_token("org-demo", OTHER_OWNER_REPO)
    # Still nothing for the other workspace.
    assert service.github_app.installations(other_tenant()) == []
    with pytest.raises(PermissionError):
        service.github_app.scoped_read_token("org-other", OWNER_REPO)


def test_connect_state_is_bound_to_the_workspace_signed_and_short_lived(live):
    service, _, _ = live
    links = service.github_app.connect_links(founder())
    from urllib.parse import parse_qs, urlsplit

    state = parse_qs(urlsplit(links["authorize_url"]).query)["state"][0]
    assert parse_qs(urlsplit(links["install_url"]).query)["state"][0]
    assert links["install_url"].startswith("https://github.com/apps/davdeploy/installations/new?")

    with pytest.raises(PermissionError, match="another workspace"):
        service.github_app.complete_connection(other_tenant(), "code-owner", state)
    body, mac = state.split(".")
    with pytest.raises(PermissionError, match="invalid"):
        service.github_app.complete_connection(founder(), "code-owner", body + "." + mac[::-1])
    expired = service.github_app._sign_state("org-demo", now=1_000)
    with pytest.raises(PermissionError, match="expired"):
        service.github_app.complete_connection(founder(), "code-owner", expired)
    assert service.github_app.installations(founder()) == []


def test_a_user_with_no_reachable_installation_binds_nothing(live):
    service, _, github = live
    github.user_access["code-stranger"] = ("stranger", {})
    with pytest.raises(PermissionError, match="cannot reach any installation"):
        connect(service, other_tenant(), "code-stranger")
    assert service.github_app.installations(other_tenant()) == []


def test_packaging_mints_a_source_token_only_for_the_runs_workspace(live):
    service, _, _github = live
    connect(service, founder())
    assert (
        service.github_app.require_installation_for_repository(
            "org-demo", f"https://github.com/{OWNER_REPO}"
        )
        == "700"
    )
    with pytest.raises(PermissionError, match="Connect this GitHub repository"):
        service.github_app.require_installation_for_repository(
            "org-other", f"https://github.com/{OWNER_REPO}"
        )


def signed(body: dict, secret: str = "hook-secret") -> tuple[bytes, str]:
    raw = json.dumps(body).encode()
    return raw, "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()


def test_webhooks_reach_only_bound_workspaces_and_revoke_access(live, monkeypatch):
    service, db, _ = live
    monkeypatch.setenv("DAVDEPLOY_GITHUB_WEBHOOK_SECRET", "hook-secret")
    raw, signature = signed(
        {"action": "created", "installation": {"id": 999, "account": {"login": "x"}}}
    )
    ignored = service.github_app.receive_webhook(
        event="installation", delivery_id="d-unbound", signature=signature, body=raw
    )
    assert ignored["status"] == "IGNORED"
    assert db.query(GitHubAppInstallationState).count() == 0  # never lands in a default workspace

    connect(service, founder())
    raw, signature = signed(
        {
            "action": "removed",
            "installation": {"id": 700, "account": {"login": "owner"}},
            "repositories_removed": [{"full_name": OWNER_REPO}],
        }
    )
    service.github_app.receive_webhook(
        event="installation_repositories", delivery_id="d-removed", signature=signature, body=raw
    )
    with pytest.raises(PermissionError):
        service.github_app.scoped_read_token("org-demo", OWNER_REPO)

    connect(service, founder())
    raw, signature = signed(
        {"action": "deleted", "installation": {"id": 700, "account": {"login": "owner"}}}
    )
    service.github_app.receive_webhook(
        event="installation", delivery_id="d-deleted", signature=signature, body=raw
    )
    assert service.github_app.installations(founder()) == []
    with pytest.raises(PermissionError):
        service.github_app.repositories(founder(), "700")
    with pytest.raises(PermissionError):
        service.github_app.scoped_read_token("org-demo", OWNER_REPO)


def test_a_forged_workspace_hint_in_a_live_webhook_is_ignored(live, monkeypatch):
    service, _db, _ = live
    monkeypatch.setenv("DAVDEPLOY_GITHUB_WEBHOOK_SECRET", "hook-secret")
    raw, signature = signed(
        {
            "action": "created",
            "installation": {"id": 700},
            "davdeploy": {"organization_id": "org-other"},
        }
    )
    assert (
        service.github_app.receive_webhook(
            event="installation", delivery_id="d-hint", signature=signature, body=raw
        )["status"]
        == "IGNORED"
    )
    assert service.github_app.installations(other_tenant()) == []


def test_analysis_uses_the_app_only_for_the_workspace_that_connected_the_repository(live):
    import httpx

    service, _, github = live
    app_reads: list[str] = []
    original = github.analyze_repository

    def tracked(installation_id, repository, ref=None):
        app_reads.append(installation_id)
        return original(installation_id, repository, ref)

    github.analyze_repository = tracked

    class PrivateToThePublic:
        execution = "EXECUTED_PUBLIC_READ_ONLY"

        def analyze_repository(self, repository_url, ref=None):
            raise httpx.HTTPStatusError(
                "404", request=httpx.Request("GET", "https://x"), response=httpx.Response(404)
            )

        inspect_repository = analyze_repository

    service.public_github = PrivateToThePublic()
    stranger = service.create_project(
        other_tenant(), "stolen", f"https://github.com/{OWNER_REPO}", "main"
    )
    with pytest.raises(ValueError, match="public GitHub repository is unavailable"):
        service.repository_discovery(other_tenant(), stranger.id)
    assert app_reads == []

    connect(service, founder())
    mine = service.create_project(founder(), "mine", f"https://github.com/{OWNER_REPO}", "main")
    result = service.repository_discovery(founder(), mine.id)
    assert app_reads == ["700"]
    assert result["execution"] == "EXECUTED_READ_ONLY"
