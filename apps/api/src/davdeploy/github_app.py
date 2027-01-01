"""GitHub App connection: workspace-bound installations, webhooks and repository lookups.

One GitHub App serves every workspace, so a workspace sees an installation only after a
GitHub user who can reach it connects it: DavDeploy exchanges the user's OAuth code, reads
the installations of this App that user can reach (and the repositories they can reach in
each), and binds exactly those to the workspace that started the flow. Every repository
list, branch list, analysis, source token and webhook is then limited to those bindings.

DavDeploy never stores GitHub credentials: the user token is dropped after the exchange
and installation tokens are minted per request.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlencode

from httpx import HTTPError
from sqlalchemy import select
from sqlalchemy.orm import Session

from davdeploy.build_capacity import BuildCapacityError, require_trial_available
from davdeploy.integrations import (
    GitHubConnection,
    PublicGitHubRepositoryReader,
    verify_github_webhook_signature,
)
from davdeploy.models import (
    AuditEvent,
    GitHubAppInstallationState,
    GitHubWebhookDelivery,
    Organization,
)
from davdeploy.security import Principal

BLOCKED_STATES = {"REVOKED", "SUSPENDED", "MISSING_PERMISSION", "REPOSITORY_INACCESSIBLE"}
UNUSABLE_STATES = {"REVOKED", "SUSPENDED"}
STATE_LIFETIME_SECONDS = 1800
NOT_CONNECTED = "Connect this GitHub repository to your workspace first (Connections → GitHub)."


def repository_key(repository: str) -> str:
    """``owner/name`` in lower case, from a name or a github.com URL."""
    value = str(repository).strip()
    if "://" not in value:
        value = f"https://github.com/{value.removesuffix('.git').strip('/')}"
    return PublicGitHubRepositoryReader.repository_name(value).lower()


class GitHubAppService:
    def __init__(
        self,
        db: Session,
        github: GitHubConnection | Callable[[], GitHubConnection],
        public_github: PublicGitHubRepositoryReader,
        require_member: Callable[[Principal], object],
    ) -> None:
        self.db = db
        # A provider lets the owning service swap its connection (tests, reconfiguration).
        self._github = github
        self.public_github = public_github
        self._require_member = require_member

    @property
    def github(self) -> GitHubConnection:
        github = self._github
        return github() if callable(github) and not hasattr(github, "repositories") else github  # type: ignore[return-value]

    # ----- mode -------------------------------------------------------------------------

    @property
    def execution(self) -> str:
        return str(getattr(self.github, "execution", "SIMULATED"))

    @property
    def simulated(self) -> bool:
        """The offline fixture: one fixed installation every workspace may use."""
        return self.execution == "SIMULATED"

    # ----- bindings ---------------------------------------------------------------------

    def _bindings(self, organization_id: str) -> list[GitHubAppInstallationState]:
        return list(
            self.db.scalars(
                select(GitHubAppInstallationState)
                .where(GitHubAppInstallationState.organization_id == organization_id)
                .order_by(GitHubAppInstallationState.updated_at.desc())
            )
        )

    def _usable_binding(
        self, organization_id: str, installation_id: str
    ) -> GitHubAppInstallationState:
        binding = self.db.scalar(
            select(GitHubAppInstallationState).where(
                GitHubAppInstallationState.organization_id == organization_id,
                GitHubAppInstallationState.installation_id == str(installation_id),
            )
        )
        if binding is None or binding.state in UNUSABLE_STATES:
            raise PermissionError("GitHub installation is not connected to this workspace")
        return binding

    def installations(self, principal: Principal) -> list[dict[str, Any]]:
        """The installations this workspace may use."""
        if self.simulated:
            return [item.__dict__ for item in self.github.installations()]
        return [
            {
                "id": item.installation_id,
                "account_login": item.account_login,
                "account_type": item.account_type,
            }
            for item in self._bindings(principal.organization_id)
            if item.state not in UNUSABLE_STATES
        ]

    def installation_for_repository(self, organization_id: str, repository: str) -> str | None:
        """The bound installation through which this workspace may read ``repository``."""
        if self.simulated:
            installations = self.github.installations()
            return str(installations[0].id) if installations else None
        key = repository_key(repository)
        for binding in self._bindings(organization_id):
            if binding.state in UNUSABLE_STATES:
                continue
            if key in {str(name).lower() for name in binding.authorized_repositories or []}:
                return binding.installation_id
        return None

    def require_installation_for_repository(self, organization_id: str, repository: str) -> str:
        installation_id = self.installation_for_repository(organization_id, repository)
        if installation_id is None:
            raise PermissionError(NOT_CONNECTED)
        return installation_id

    def scoped_read_token(self, organization_id: str, repository: str) -> str:
        """A short-lived contents:read token for one repository the workspace has connected."""
        installation_id = self.require_installation_for_repository(organization_id, repository)
        token_factory = getattr(self.github, "scoped_read_token", None)
        if not callable(token_factory):
            raise PermissionError("GitHub source access is not configured")
        return str(token_factory(repository, installation_id=installation_id))

    # ----- connect flow -----------------------------------------------------------------

    def _state_key(self) -> bytes:
        key_factory = getattr(self.github, "state_signing_key", None)
        if callable(key_factory):
            key = key_factory()
            if isinstance(key, bytes):
                return key
        return hashlib.sha256(b"davdeploy-fixture-github-connect-state").digest()

    def _sign_state(self, organization_id: str, now: float | None = None) -> str:
        body = json.dumps(
            {
                "o": organization_id,
                "e": int((now or time.time()) + STATE_LIFETIME_SECONDS),
                "n": base64.urlsafe_b64encode(os.urandom(12)).decode(),
            },
            separators=(",", ":"),
        ).encode()
        mac = hmac.new(self._state_key(), body, hashlib.sha256).digest()
        return ".".join(base64.urlsafe_b64encode(part).decode().rstrip("=") for part in (body, mac))

    def _verify_state(self, principal: Principal, state: str, now: float | None = None) -> None:
        try:
            body_part, mac_part = state.split(".")
            body = base64.urlsafe_b64decode(body_part + "=" * (-len(body_part) % 4))
            mac = base64.urlsafe_b64decode(mac_part + "=" * (-len(mac_part) % 4))
            claims = json.loads(body)
        except (ValueError, TypeError) as error:
            raise PermissionError("GitHub connection request is invalid; start again") from error
        expected = hmac.new(self._state_key(), body, hashlib.sha256).digest()
        if not hmac.compare_digest(mac, expected):
            raise PermissionError("GitHub connection request is invalid; start again")
        if claims.get("o") != principal.organization_id:
            raise PermissionError("GitHub connection was started in another workspace")
        if int(claims.get("e") or 0) < (now or time.time()):
            raise PermissionError("GitHub connection request expired; start again")

    def connect_links(self, principal: Principal) -> dict[str, str | None]:
        """Where to send the browser to install the App, or to authorize an existing install."""
        self._require_member(principal)
        if self.simulated:
            return {"install_url": None, "authorize_url": None}
        state = self._sign_state(principal.organization_id)
        slug_factory = getattr(self.github, "app_slug", None)
        install_url = None
        if callable(slug_factory):
            try:
                install_url = (
                    f"https://github.com/apps/{slug_factory()}/installations/new?"
                    + urlencode({"state": state})
                )
            except HTTPError:
                install_url = None
        authorize_url = None
        client_id = getattr(self.github, "client_id", None)
        configured = getattr(self.github, "oauth_configured", None)
        if client_id and callable(configured) and configured():
            query = {"client_id": client_id, "state": state}
            origin = os.getenv("DAVDEPLOY_FRONTEND_ORIGIN", "").rstrip("/")
            callback = os.getenv("DAVDEPLOY_GITHUB_APP_CALLBACK_URL") or (
                f"{origin}/connections/github/callback" if origin else ""
            )
            if callback:
                query["redirect_uri"] = callback
            authorize_url = "https://github.com/login/oauth/authorize?" + urlencode(query)
        return {"install_url": install_url, "authorize_url": authorize_url}

    def complete_connection(self, principal: Principal, code: str, state: str) -> dict[str, Any]:
        """Bind the installations the authorizing GitHub user can reach to this workspace."""
        self._require_member(principal)
        if self.simulated:
            raise PermissionError("GitHub connection is not available in fixture mode")
        if not code or not state:
            raise ValueError("GitHub authorization code and state are required")
        self._verify_state(principal, state)
        exchange = getattr(self.github, "oauth_user_installations", None)
        if not callable(exchange):
            raise PermissionError("GitHub user authorization is not configured")
        try:
            result = exchange(code)
        except HTTPError as error:
            raise ValueError("GitHub authorization failed; start again") from error
        if not isinstance(result, tuple) or len(result) != 2:
            raise ValueError("GitHub authorization failed; start again")
        login, reachable = str(result[0]), dict(result[1])
        refused: str | None = None
        existing = {
            item.installation_id: item for item in self._bindings(principal.organization_id)
        }
        connected = []
        for installation_id, repositories in sorted(reachable.items()):
            try:
                installation = self.github.installation(installation_id)  # type: ignore[attr-defined]
            except HTTPError:
                continue
            try:
                # Two free trials per GitHub account: the user who authorizes, and the
                # account that owns the installation (build_capacity.py).
                require_trial_available(
                    self.db, principal.organization_id, {login, installation.account_login or ""}
                )
            except BuildCapacityError as error:
                refused = str(error)
                continue
            binding = existing.get(installation_id)
            if binding is None:
                binding = GitHubAppInstallationState(
                    organization_id=principal.organization_id, installation_id=installation_id
                )
                self.db.add(binding)
            binding.account_login = installation.account_login or "unknown-github-account"
            binding.account_type = installation.account_type or "Organization"
            binding.state = "CONNECTED"
            binding.repository_selection = binding.repository_selection or "selected"
            binding.permissions = binding.permissions or {}
            binding.authorized_repositories = sorted(repositories)
            binding.authorized_by = login
            binding.last_event = {"event": "user_authorization", "authorized_by": login}
            connected.append(binding)
        self.db.flush()
        for binding in connected:
            self.db.add(
                AuditEvent(
                    organization_id=principal.organization_id,
                    actor_subject=principal.subject,
                    action="github.installation.connected",
                    entity_type="github_app_installation",
                    entity_id=binding.id,
                    detail={
                        "installation_id": binding.installation_id,
                        "account_login": binding.account_login,
                        "authorized_by": login,
                        "repository_count": len(binding.authorized_repositories or []),
                    },
                )
            )
        self.db.commit()
        if not connected and refused:
            raise PermissionError(refused)
        if not connected:
            raise PermissionError(
                "Your GitHub account cannot reach any installation of the DavDeploy app yet; "
                "install it on the account that owns your repository first."
            )
        return self.connection_status(principal)

    # ----- status -----------------------------------------------------------------------

    def connection_status(self, principal: Principal) -> dict[str, Any]:
        states = self._bindings(principal.organization_id)
        recent_deliveries = list(
            self.db.scalars(
                select(GitHubWebhookDelivery)
                .where(GitHubWebhookDelivery.organization_id == principal.organization_id)
                .order_by(GitHubWebhookDelivery.received_at.desc())
                .limit(5)
            )
        )
        try:
            installations = self.installations(principal)
        except HTTPError as error:
            raise ValueError(
                "GitHub App connection is unavailable, expired, or missing permissions"
            ) from error
        links = (
            {"install_url": None, "authorize_url": None}
            if self.simulated
            else self.connect_links(principal)
        )
        return {
            "mode": "read-only",
            "execution": self.execution,
            "installations": installations,
            "install_url": links["install_url"] or os.getenv("DAVDEPLOY_GITHUB_APP_INSTALL_URL"),
            "authorize_url": links["authorize_url"],
            "writes_enabled": False,
            "credentials_stored": False,
            "webhooks_enabled": bool(
                os.getenv("DAVDEPLOY_GITHUB_WEBHOOK_SECRET") or getattr(self.github, "webhook_secret", "")
            )
            or self.simulated,
            "installation_states": [
                {
                    "installation_id": item.installation_id,
                    "account_login": item.account_login,
                    "account_type": item.account_type,
                    "state": item.state,
                    "repository_selection": item.repository_selection,
                    "permissions": item.permissions,
                    "authorized_by": item.authorized_by,
                    "authorized_repository_count": len(item.authorized_repositories or []),
                    "last_event": item.last_event,
                    "updated_at": item.updated_at,
                }
                for item in states
            ],
            "recent_webhook_deliveries": [
                {
                    "delivery_id": item.delivery_id,
                    "event": item.event,
                    "action": item.action,
                    "installation_id": item.installation_id,
                    "repository": item.repository,
                    "status": item.status,
                    "received_at": item.received_at,
                }
                for item in recent_deliveries
            ],
        }

    # ----- webhooks ---------------------------------------------------------------------

    def receive_webhook(
        self,
        *,
        event: str,
        delivery_id: str,
        signature: str,
        body: bytes,
    ) -> dict[str, Any]:
        """Process a signed GitHub App webhook for the workspaces bound to its installation.

        In local fixture mode, ``fixture-sha256=valid`` is accepted and the payload may name
        its workspace, so tests can exercise state transitions without a public callback URL.
        In configured mode the standard GitHub HMAC signature is required and the workspaces
        come only from installation bindings.
        """
        if not event or not delivery_id:
            raise ValueError("GitHub event and delivery ID are required")
        secret = os.getenv("DAVDEPLOY_GITHUB_WEBHOOK_SECRET") or str(
            getattr(self.github, "webhook_secret", "") or ""
        )
        fixture_signature = self.simulated and signature == "fixture-sha256=valid"
        if not fixture_signature and not verify_github_webhook_signature(secret, body, signature):
            raise PermissionError("GitHub webhook signature is invalid")
        duplicate = self.db.scalar(
            select(GitHubWebhookDelivery).where(GitHubWebhookDelivery.delivery_id == delivery_id)
        )
        if duplicate:
            return {
                "status": "DUPLICATE",
                "delivery_id": duplicate.delivery_id,
                "event": duplicate.event,
                "installation_id": duplicate.installation_id,
                "state": "UNCHANGED",
            }
        try:
            payload = json.loads(body.decode() or "{}")
        except json.JSONDecodeError as error:
            raise ValueError("GitHub webhook payload must be valid JSON") from error
        installation = payload.get("installation") or {}
        installation_id = str(installation.get("id") or "fixture-installation")
        action = payload.get("action")
        repository_name = (payload.get("repository") or {}).get("full_name")
        state = self._installation_state(event, action, payload)
        bindings = self._webhook_bindings(payload, installation_id)
        if not bindings:
            return {
                "status": "IGNORED",
                "delivery_id": delivery_id,
                "event": event,
                "installation_id": installation_id,
                "state": "NOT_CONNECTED",
            }
        last_event = {
            "event": event,
            "action": action,
            "repository": repository_name,
            "delivery_id": delivery_id,
            "execution": self.execution,
        }
        for binding in bindings:
            self._apply_webhook(binding, payload, state, last_event)
        self.db.add(
            GitHubWebhookDelivery(
                organization_id=bindings[0].organization_id,
                delivery_id=delivery_id,
                event=event,
                action=action,
                installation_id=installation_id,
                repository=repository_name,
                status="PROCESSED",
                detail=last_event | {"workspaces": len(bindings)},
            )
        )
        self.db.flush()
        for binding in bindings:
            self.db.add(
                AuditEvent(
                    organization_id=binding.organization_id,
                    actor_subject="github-app",
                    action=f"github.webhook.{event}",
                    entity_type="github_app_installation",
                    entity_id=binding.id,
                    detail=last_event | {"state": binding.state},
                )
            )
        self.db.commit()
        return {
            "status": "PROCESSED",
            "delivery_id": delivery_id,
            "event": event,
            "action": action,
            "installation_id": installation_id,
            "repository": repository_name,
            "state": state,
            "execution": self.execution,
        }

    def _webhook_bindings(
        self, payload: dict[str, Any], installation_id: str
    ) -> list[GitHubAppInstallationState]:
        bindings = list(
            self.db.scalars(
                select(GitHubAppInstallationState).where(
                    GitHubAppInstallationState.installation_id == installation_id
                )
            )
        )
        if bindings or not self.simulated:
            return bindings
        # Fixture mode only: the payload names the workspace the fixture installation joins.
        requested = (payload.get("davdeploy") or {}).get("organization_id")
        organization_id = str(requested or os.getenv("DAVDEPLOY_DEFAULT_WEBHOOK_ORG", "org-demo"))
        if not self.db.get(Organization, organization_id):
            raise PermissionError("GitHub webhook installation is not mapped to a workspace")
        binding = GitHubAppInstallationState(
            organization_id=organization_id,
            installation_id=installation_id,
            account_login="unknown-github-account",
            authorized_repositories=[],
        )
        self.db.add(binding)
        return [binding]

    @staticmethod
    def _apply_webhook(
        binding: GitHubAppInstallationState,
        payload: dict[str, Any],
        state: str,
        last_event: dict[str, Any],
    ) -> None:
        installation = payload.get("installation") or {}
        account = installation.get("account") or payload.get("sender") or {}
        binding.account_login = str(
            account.get("login") or binding.account_login or "unknown-github-account"
        )
        binding.account_type = str(account.get("type") or binding.account_type or "Organization")
        binding.state = state
        binding.repository_selection = str(
            installation.get("repository_selection") or binding.repository_selection or "selected"
        )
        binding.permissions = (
            installation.get("permissions")
            or payload.get("permissions")
            or binding.permissions
            or {}
        )
        binding.last_event = last_event
        authorized = {str(name).lower() for name in binding.authorized_repositories or []}
        if state == "REVOKED":
            authorized = set()
        removed = [item.get("full_name") for item in payload.get("repositories_removed") or []]
        if last_event["event"] == "repository" and last_event["action"] in {
            "deleted",
            "transferred",
        }:
            removed.append(last_event["repository"])
        authorized -= {str(name).lower() for name in removed if name}
        # Repositories added on GitHub join the workspace only when a user who can reach
        # them connects again: an installation token alone says nothing about the user.
        binding.authorized_repositories = sorted(authorized)

    @staticmethod
    def _installation_state(event: str, action: str | None, payload: dict[str, Any]) -> str:
        permissions = (
            (payload.get("installation") or {}).get("permissions")
            or payload.get("permissions")
            or {}
        )
        if permissions and permissions.get("metadata") not in {None, "read"}:
            return "MISSING_PERMISSION"
        if event == "installation" and action == "deleted":
            return "REVOKED"
        if event == "installation" and action == "suspend":
            return "SUSPENDED"
        if event == "repository" and action in {"deleted", "transferred"}:
            return "REPOSITORY_INACCESSIBLE"
        if event == "installation_repositories":
            return "REPOSITORY_ACCESS_CHANGED"
        if event == "push":
            return "BRANCH_UPDATED"
        return "CONNECTED"

    # ----- repository lookups -----------------------------------------------------------

    def _authorized_names(self, principal: Principal, installation_id: str) -> set[str] | None:
        """The repositories this workspace may see in the installation (None: all, fixture)."""
        if self.simulated:
            return None
        binding = self._usable_binding(principal.organization_id, installation_id)
        return {str(name).lower() for name in binding.authorized_repositories or []}

    def repositories(self, principal: Principal, installation_id: str) -> list[dict[str, Any]]:
        self._require_member(principal)
        authorized = self._authorized_names(principal, installation_id)
        try:
            repositories = self.github.repositories(installation_id)
        except HTTPError as error:
            raise ValueError(
                "GitHub repository list is unavailable, expired, or missing permissions"
            ) from error
        return [
            item.__dict__
            for item in repositories
            if authorized is None or item.full_name.lower() in authorized
        ]

    def branches(self, principal: Principal, installation_id: str, repository: str) -> list[str]:
        self._require_member(principal)
        authorized = self._authorized_names(principal, installation_id)
        if authorized is not None and repository_key(repository) not in authorized:
            raise PermissionError(NOT_CONNECTED)
        try:
            return self.github.branches(installation_id, repository)
        except HTTPError as error:
            raise ValueError(
                "GitHub branch list is unavailable, expired, or missing permissions"
            ) from error

    def public_repository(self, principal: Principal, repository_url: str) -> dict[str, Any]:
        self._require_member(principal)
        try:
            metadata = self.public_github.inspect_repository(repository_url)
            branches = self.public_github.branches(repository_url)
        except HTTPError as error:
            raise ValueError("public GitHub repository is unavailable") from error
        return {
            "full_name": metadata.repository,
            "html_url": f"https://github.com/{metadata.repository}",
            "default_branch": metadata.default_branch,
            "branches": branches,
            "execution": self.public_github.execution,
        }

    def assert_publishable(self, principal: Principal) -> None:
        state = self.db.scalar(
            select(GitHubAppInstallationState)
            .where(GitHubAppInstallationState.organization_id == principal.organization_id)
            .order_by(GitHubAppInstallationState.updated_at.desc())
            .limit(1)
        )
        if state and state.state in BLOCKED_STATES:
            raise PermissionError(f"GitHub App installation is not publishable: {state.state}")
