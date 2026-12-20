"""Workspace invitations: creating, delivering, resending and cancelling them.

Only workspace administrators manage invitations. Raw invitation tokens are
returned only when delivery is simulated; the database keeps their digests.
"""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from davdeploy.audit_log import record_audit
from davdeploy.invitation_email import InvitationDeliveryUnavailable, InvitationEmailSender
from davdeploy.models import Organization, WorkspaceInvitation
from davdeploy.security import Principal


class WorkspaceInvitationService:
    def __init__(
        self,
        db: Session,
        sender: InvitationEmailSender,
        require_admin: Callable[[Principal], None],
    ) -> None:
        self.db = db
        self.sender = sender
        self._require_admin = require_admin

    def invite(
        self, principal: Principal, email: str, role: str
    ) -> dict[str, Any]:
        self._require_admin(principal)
        normalized_email = email.strip().lower()
        if "@" not in normalized_email:
            raise ValueError("a valid invitation email is required")
        existing = self.db.scalar(
            select(WorkspaceInvitation).where(
                WorkspaceInvitation.organization_id == principal.organization_id,
                WorkspaceInvitation.email == normalized_email,
                WorkspaceInvitation.state == "PENDING",
            )
        )
        if existing:
            raise ValueError("a pending invitation already exists for this email")
        raw_token = secrets.token_urlsafe(24)
        invitation = WorkspaceInvitation(
            organization_id=principal.organization_id,
            email=normalized_email,
            role=role,
            token_digest=hashlib.sha256(raw_token.encode()).hexdigest(),
            expires_at=datetime.now(UTC) + timedelta(days=7),
            invited_by_subject=principal.subject,
        )
        self.db.add(invitation)
        self.db.flush()
        record_audit(
            self.db,
            principal,
            "workspace.invitation_created",
            "workspace_invitation",
            invitation.id,
            {"email": invitation.email, "role": role},
        )
        self.db.commit()
        return self._deliver(principal, invitation, raw_token)

    @staticmethod
    def _payload(invitation: WorkspaceInvitation) -> dict[str, Any]:
        return {
            "id": invitation.id,
            "email": invitation.email,
            "role": invitation.role,
            "state": invitation.state,
            "delivery_state": invitation.delivery_state,
            "delivery_provider": invitation.delivery_provider,
            "send_count": invitation.send_count,
            "last_sent_at": invitation.last_sent_at,
            "expires_at": invitation.expires_at,
        }

    def _deliver(
        self, principal: Principal, invitation: WorkspaceInvitation, raw_token: str
    ) -> dict[str, Any]:
        organization = self.db.get(Organization, principal.organization_id)
        if not organization:
            raise PermissionError("workspace not found")
        try:
            delivery = self.sender.send(
                email=invitation.email,
                role=invitation.role,
                token=raw_token,
                workspace_name=organization.name,
                expires_at=invitation.expires_at,
            )
        except Exception as error:
            invitation.delivery_state = "FAILED"
            invitation.send_count += 1
            record_audit(
            self.db,
                principal,
                "workspace.invitation_delivery_failed",
                "workspace_invitation",
                invitation.id,
                {"provider": type(self.sender).__name__},
            )
            self.db.commit()
            if isinstance(error, InvitationDeliveryUnavailable):
                raise
            raise InvitationDeliveryUnavailable(
                "workspace invitation email delivery failed"
            ) from error

        invitation.delivery_state = "SENT"
        invitation.delivery_provider = delivery.provider
        invitation.provider_message_id = delivery.message_id
        invitation.send_count += 1
        invitation.last_sent_at = datetime.now(UTC)
        record_audit(
            self.db,
            principal,
            "workspace.invitation_sent",
            "workspace_invitation",
            invitation.id,
            {"provider": delivery.provider, "execution": delivery.execution},
        )
        self.db.commit()
        payload = self._payload(invitation)
        if delivery.execution == "SIMULATED":
            payload["invite_token"] = raw_token
        return payload

    def list_for_workspace(self, principal: Principal) -> list[dict[str, Any]]:
        self._require_admin(principal)
        invitations = self.db.scalars(
            select(WorkspaceInvitation)
            .where(WorkspaceInvitation.organization_id == principal.organization_id)
            .order_by(WorkspaceInvitation.created_at.desc())
        ).all()
        return [self._payload(invitation) for invitation in invitations]

    def resend(
        self, principal: Principal, invitation_id: str
    ) -> dict[str, Any]:
        self._require_admin(principal)
        invitation = self.db.scalar(
            select(WorkspaceInvitation).where(
                WorkspaceInvitation.id == invitation_id,
                WorkspaceInvitation.organization_id == principal.organization_id,
            )
        )
        if not invitation:
            raise KeyError("workspace invitation not found")
        if invitation.state != "PENDING":
            raise ValueError("only pending invitations can be resent")
        raw_token = secrets.token_urlsafe(24)
        invitation.token_digest = hashlib.sha256(raw_token.encode()).hexdigest()
        invitation.expires_at = datetime.now(UTC) + timedelta(days=7)
        invitation.delivery_state = "PENDING"
        self.db.commit()
        return self._deliver(principal, invitation, raw_token)

    def cancel(
        self, principal: Principal, invitation_id: str
    ) -> dict[str, Any]:
        self._require_admin(principal)
        invitation = self.db.scalar(
            select(WorkspaceInvitation).where(
                WorkspaceInvitation.id == invitation_id,
                WorkspaceInvitation.organization_id == principal.organization_id,
            )
        )
        if not invitation:
            raise KeyError("workspace invitation not found")
        if invitation.state != "PENDING":
            raise ValueError("only pending invitations can be cancelled")
        invitation.state = "CANCELLED"
        invitation.cancelled_at = datetime.now(UTC)
        record_audit(
            self.db,
            principal,
            "workspace.invitation_cancelled",
            "workspace_invitation",
            invitation.id,
            {"email": invitation.email},
        )
        self.db.commit()
        return self._payload(invitation)
